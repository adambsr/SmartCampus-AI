"""Idempotently stage Corpus RAG V3 in the authorized Neon test database.

Run from backend/ with DATABASE_URL explicitly set to the test endpoint.
Default mode is a read-only database dry run. --apply requires an admin account
access token in CORPUS_ADMIN_TOKEN and uses the existing SA-41/42 service.
Neither mode publishes documents or runs the indexer.
"""

import argparse
import csv
import hashlib
import os
from pathlib import Path
from urllib.parse import urlsplit

import psycopg
from psycopg.rows import dict_row

from app.core.config import Settings
from app.schemas.document import DocumentCreate
from app.services import accounts, documents
from app.services.document_extraction import extract_text


CORPUS = Path(__file__).resolve().parents[3] / "Corpus-Rag-V3"
MANIFEST = CORPUS / "02_controle_hors_index" / "manifest_documents.csv"
FILES = CORPUS / "01_documents_a_indexer"
TARGET_HOSTS = {
    "test": {
        "ep-royal-cherry-bgk0edh9.c-9.eu-central-1.aws.neon.tech",
        "ep-royal-cherry-bgk0edh9-pooler.c-9.eu-central-1.aws.neon.tech",
    },
    "production": {
        "ep-raspy-surf-bgffta7o.c-9.eu-central-1.aws.neon.tech",
        "ep-raspy-surf-bgffta7o-pooler.c-9.eu-central-1.aws.neon.tech",
    },
}
EXPECTED_REVISION = "0026_payment_schedules"


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def manifest() -> list[dict[str, str]]:
    with MANIFEST.open(newline="", encoding="utf-8-sig") as stream:
        rows = list(csv.DictReader(stream))
    if len(rows) != 22 or len({row["filename"] for row in rows}) != 22:
        raise ValueError("Expected exactly 22 distinct manifest entries")
    if {path.name for path in FILES.glob("*.docx")} != {row["filename"] for row in rows}:
        raise ValueError("DOCX directory and manifest differ")
    for row in rows:
        path = FILES / row["filename"]
        if sha256(path) != row["sha256"]:
            raise ValueError(f"Checksum mismatch: {path.name}")
        extracted = extract_text(path)
        if extracted.status != "complete" or not extracted.text:
            raise ValueError(f"Unreadable DOCX: {path.name}")
        DocumentCreate(title=row["title"], institution=row["institution"],
                       document_type=row["document_type"],
                       academic_year=row["academic_year"] or None,
                       program_code=row["program_code"] or None,
                       language=row["language"] or None)
    return rows


def verify_target(conn: psycopg.Connection, url: str, target: str) -> None:
    parsed = urlsplit(url)
    if parsed.hostname not in TARGET_HOSTS[target] or parsed.path != "/neondb":
        raise ValueError(f"Refusing unexpected {target} Neon hostname or database")
    row = conn.execute("SELECT current_database() AS name, version_num AS revision "
                       "FROM alembic_version").fetchone()
    if row != {"name": "neondb", "revision": EXPECTED_REVISION}:
        raise ValueError("Refusing unexpected database or migration revision")


def existing_documents(conn: psycopg.Connection) -> dict[str, dict]:
    rows = conn.execute("SELECT d.id, d.title, d.checksum, d.version, "
                        "d.publication_status::text AS publication_status, "
                        "f.storage_key, f.sha256 AS file_sha256, f.original_name "
                        "FROM source_document d LEFT JOIN source_document_file f "
                        "ON f.document_id=d.id AND f.version=d.version").fetchall()
    by_checksum: dict[str, dict] = {}
    for row in rows:
        if row["checksum"] in by_checksum:
            raise ValueError("Duplicate document checksum already exists in database")
        by_checksum[row["checksum"]] = row
    return by_checksum


def stage_file(storage, path: Path, record: dict) -> str:
    if record["file_sha256"] != sha256(path) or not record["storage_key"]:
        raise ValueError(f"Database file checksum mismatch: {path.name}")
    destination = storage.path(record["storage_key"])
    if destination.exists():
        if sha256(destination) != record["file_sha256"]:
            raise ValueError(f"Local storage collision: {destination}")
        return "present"
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_bytes(path.read_bytes())
    return "restored-local-copy"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true", help="upload missing drafts using SA-41/42")
    parser.add_argument("--target", choices=("test", "production"), default="test")
    parser.add_argument("--confirm-production", action="store_true",
                        help="explicitly permit a future production run")
    parser.add_argument("--restore-local-storage", action="store_true",
                        help="copy checksum-matched existing binaries into local application storage")
    args = parser.parse_args()
    if args.target == "production" and not args.confirm_production:
        parser.error("Production requires --confirm-production, even for a dry run")
    rows = manifest()
    settings = Settings()
    url = os.getenv("DATABASE_URL")
    if not url or settings.database_url != url:
        parser.error("Set DATABASE_URL explicitly to the authorized test endpoint")
    storage = documents.storage_for(settings)
    with psycopg.connect(url, row_factory=dict_row, autocommit=True) as conn:
        verify_target(conn, url, args.target)
        existing = existing_documents(conn)
        missing = [row for row in rows if row["sha256"] not in existing]
        for row in missing:
            if any(record["title"] == row["title"] or record["original_name"] == row["filename"]
                   for record in existing.values()):
                raise ValueError(f"Existing title or filename has a different checksum; review versioning: {row['filename']}")
        print(f"{args.target} target verified; matched={len(rows)-len(missing)}; missing={len(missing)}")
        for row in rows:
            if row["sha256"] in existing:
                record = existing[row["sha256"]]
                print(f"MATCH {record['id']} {row['filename']} {record['publication_status']}")
            else:
                print(f"CREATE_DRAFT {row['filename']}")
        if args.restore_local_storage:
            for row in rows:
                if row["sha256"] in existing:
                    record = existing[row["sha256"]]
                    result = stage_file(storage, FILES / row["filename"], record)
                    print(f"STORAGE {record['id']} {result}")
        if not args.apply:
            return
        token = os.getenv("CORPUS_ADMIN_TOKEN")
        if not token:
            parser.error("CORPUS_ADMIN_TOKEN is required for --apply")
        actor = accounts.authenticate_access(conn, token=token, settings=settings)
        if actor["role"] != "admin":
            parser.error("Administrator account token required")
        for row in rows:
            path = FILES / row["filename"]
            if row["sha256"] in existing:
                record = existing[row["sha256"]]
                result = stage_file(storage, path, record)
                print(f"STORAGE {record['id']} {result}")
                continue
            data = DocumentCreate(title=row["title"], institution=row["institution"],
                                  document_type=row["document_type"],
                                  academic_year=row["academic_year"] or None,
                                  program_code=row["program_code"] or None,
                                  language=row["language"] or None)
            with path.open("rb") as stream:
                created = documents.create_document(conn, storage, actor_id=actor["id"],
                                                    data=data, stream=stream, filename=path.name)
            if created["publication_status"] != "draft" or created["files"][0]["sha256"] != row["sha256"]:
                raise ValueError(f"Created document failed verification: {path.name}")
            existing[row["sha256"]] = {"id": created["id"], "storage_key":
                                        f"{created['id']}/v1.docx", "file_sha256": row["sha256"]}
            print(f"CREATED {created['id']} {path.name}")
        print("Completed; rerun the dry run to verify idempotency")


if __name__ == "__main__":
    main()
