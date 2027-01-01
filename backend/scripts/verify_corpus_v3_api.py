"""Verify Corpus V3 through admin routes bound to the verified test connection."""

import hashlib
import os

import psycopg
from psycopg.rows import dict_row

from app.core.config import Settings
from scripts.corpus_target import validate_target_url, verified_api_client, verify_target
from scripts.ingest_corpus_v3 import DOCX_MIME, FILES, manifest


def main() -> None:
    url = os.getenv("DATABASE_URL")
    settings = Settings()
    if not url or settings.database_url != url:
        raise SystemExit("Set DATABASE_URL explicitly to the authorized test endpoint")
    rows = manifest()
    validate_target_url(url, "test")
    password = os.environ.pop("CORPUS_ADMIN_PASSWORD", None)
    if not password:
        raise SystemExit("A secure dedicated administrator password is required")
    expected = {row["filename"]: row for row in rows}
    with psycopg.connect(url, row_factory=dict_row, autocommit=True) as conn:
        verify_target(conn, url, "test")
        with verified_api_client(conn, url) as client:
            login = client.post("/api/v1/auth/login", json={
                "email": "corpus-admin@example.com", "password": password,
            })
            login.raise_for_status()
            auth = login.json()
            del password
            if auth["user"]["role"] != "admin":
                raise ValueError("Dedicated account is not an administrator")
            headers = {"Authorization": f"Bearer {auth['access_token']}"}
            del auth
            listing = client.get("/api/v1/admin/documents?limit=100", headers=headers)
            listing.raise_for_status()
            inventory = listing.json()
            if inventory["total"] != 22 or len(inventory["items"]) != 22:
                raise ValueError("Expected exactly 22 documents in the admin API")
            seen = set()
            for item in inventory["items"]:
                detail_response = client.get(f"/api/v1/admin/documents/{item['id']}", headers=headers)
                detail_response.raise_for_status()
                detail = detail_response.json()
                file = next((f for f in detail["files"] if f["version"] == detail["version"]), None)
                row = expected.get(file["original_name"]) if file else None
                if not row or row["filename"] in seen:
                    raise ValueError(f"Missing or duplicate manifest file in document {item['id']}")
                seen.add(row["filename"])
                for field, value in {
                    "title": row["title"], "document_type": row["document_type"],
                    "institution": row["institution"], "language": row["language"],
                    "academic_year": row["academic_year"] or None,
                    "program_code": row["program_code"] or None,
                    "source_url": row["source_url"] or None, "format": "docx",
                    "publication_status": "draft" if row["filename"].startswith("IIT_REG_") else "published",
                }.items():
                    if detail[field] != value:
                        raise ValueError(f"Document {item['id']} metadata differs: {field}")
                for field, value in {
                    "sha256": row["sha256"], "mime_type": DOCX_MIME,
                    "size_bytes": (FILES / row["filename"]).stat().st_size,
                }.items():
                    if file[field] != value:
                        raise ValueError(f"Document {item['id']} file differs: {field}")
                download = client.get(f"/api/v1/admin/documents/{item['id']}/file", headers=headers)
                download.raise_for_status()
                if hashlib.sha256(download.content).hexdigest() != row["sha256"]:
                    raise ValueError(f"Document {item['id']} download checksum differs")
            if seen != expected.keys():
                raise ValueError("Admin API inventory differs from the complete manifest")
    print("Admin API verified all 22 document metadata records and downloadable binaries")


if __name__ == "__main__":
    main()
