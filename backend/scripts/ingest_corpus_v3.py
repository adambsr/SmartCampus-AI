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

import psycopg
from psycopg.rows import dict_row

from app.core.config import Settings
from app.schemas.document import DocumentCreate
from app.services import accounts, documents
from app.services.document_extraction import extract_text
from scripts.corpus_target import validate_target_url, verify_target


CORPUS = Path(__file__).resolve().parents[3] / "Corpus-Rag-V3"
MANIFEST = CORPUS / "02_controle_hors_index" / "manifest_documents.csv"
FILES = CORPUS / "01_documents_a_indexer"
DOCX_MIME = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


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


def existing_documents(conn: psycopg.Connection) -> tuple[dict[str, dict], list[dict]]:
    rows = conn.execute(
        "SELECT d.id, d.title, d.checksum, d.version, d.document_type::text AS document_type, "
        "d.format::text AS format, d.language, d.academic_year, d.source_url, "
        "d.publication_status::text AS publication_status, i.code AS institution, "
        "p.code AS program_code, f.storage_key, f.sha256 AS file_sha256, "
        "f.original_name, f.mime_type, f.size_bytes "
        "FROM source_document d JOIN institution i ON i.id=d.institution_id "
        "LEFT JOIN program p ON p.id=d.program_id "
        "LEFT JOIN source_document_file f ON f.document_id=d.id AND f.version=d.version"
    ).fetchall()
    by_checksum: dict[str, dict] = {}
    legacy = []
    for row in rows:
        if row["checksum"] is None:
            legacy.append(row)
            continue
        if row["checksum"] in by_checksum:
            raise ValueError("Duplicate document checksum already exists in database")
        by_checksum[row["checksum"]] = row
    return by_checksum, legacy


def verify_existing_manifest(row: dict[str, str], record: dict) -> None:
    """A checksum match must also identify the intended current file and metadata."""
    path = FILES / row["filename"]
    expected = {
        "title": row["title"], "document_type": row["document_type"],
        "institution": row["institution"], "program_code": row["program_code"] or None,
        "language": row["language"] or None, "academic_year": row["academic_year"] or None,
        "source_url": row["source_url"] or None, "format": "docx",
        "original_name": row["filename"], "file_sha256": row["sha256"],
        "mime_type": DOCX_MIME, "size_bytes": path.stat().st_size,
    }
    for field, value in expected.items():
        if record.get(field) != value:
            raise ValueError(f"Existing document {record['id']} differs from manifest: {field}")
    if (record["checksum"] != row["sha256"] or record["version"] < 1 or
            record.get("storage_key") != f"{record['id']}/v{record['version']}.docx"):
        raise ValueError(f"Existing document {record['id']} has invalid current file or version")


def plan_manifest(rows: list[dict[str, str]], existing: dict[str, dict],
                  legacy: list[dict]) -> list[dict[str, str]]:
    """Verify every manifest entry before allowing any upload or local restore."""
    missing = [row for row in rows if row["sha256"] not in existing]
    for row in rows:
        if row["sha256"] in existing:
            verify_existing_manifest(row, existing[row["sha256"]])
    for row in missing:
        if any(record["title"] == row["title"] or record["original_name"] == row["filename"]
               for record in [*existing.values(), *legacy]):
            raise ValueError(f"Existing title or filename has a different checksum; review versioning: {row['filename']}")
    return missing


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
    parser.add_argument("--legacy-reviewed", action="store_true",
                        help="permit apply after separately reviewing legacy NULL-checksum sources")
    args = parser.parse_args()
    if args.target == "production" and not args.confirm_production:
        parser.error("Production requires --confirm-production, even for a dry run")
    rows = manifest()
    settings = Settings()
    url = os.getenv("DATABASE_URL")
    if not url or settings.database_url != url:
        parser.error("Set DATABASE_URL explicitly to the authorized test endpoint")
    validate_target_url(url, args.target)
    storage = documents.storage_for(settings)
    with psycopg.connect(url, row_factory=dict_row, autocommit=True) as conn:
        if not args.apply:
            conn.execute("SET default_transaction_read_only = on")
        verify_target(conn, url, args.target)
        existing, legacy = existing_documents(conn)
        missing = plan_manifest(rows, existing, legacy)
        print(f"{args.target} target verified; matched={len(rows)-len(missing)}; missing={len(missing)}")
        for record in legacy:
            print(f"LEGACY_REVIEW {record['id']} {record['title']}")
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
        if legacy and not args.legacy_reviewed:
            raise ValueError("Legacy NULL-checksum documents require manual review before apply")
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
