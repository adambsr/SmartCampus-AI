"""Authenticate through a locally verified FastAPI route, then stage Corpus V3."""

import getpass
import os
import subprocess
import sys

import psycopg
from psycopg.rows import dict_row

from app.core.config import Settings
from scripts.corpus_target import validate_target_url, verified_api_client, verify_target
from scripts.ingest_corpus_v3 import manifest


def main() -> None:
    url = os.getenv("DATABASE_URL")
    settings = Settings()
    if not url or settings.database_url != url:
        raise SystemExit("Set DATABASE_URL explicitly to the authorized test endpoint")
    manifest()
    validate_target_url(url, "test")
    email = os.environ.pop("CORPUS_ADMIN_EMAIL", None) or input("Administrator email: ")
    password = os.environ.pop("CORPUS_ADMIN_PASSWORD", None) or getpass.getpass("Administrator password: ")
    with psycopg.connect(url, row_factory=dict_row, autocommit=True) as conn:
        verify_target(conn, url, "test")
        with verified_api_client(conn, url) as client:
            response = client.post("/api/v1/auth/login", json={"email": email, "password": password})
            response.raise_for_status()
            auth = response.json()
    del password
    if auth.get("user", {}).get("role") != "admin" or not auth.get("access_token"):
        raise SystemExit("An active administrator account is required")
    child_env = {**os.environ, "CORPUS_ADMIN_TOKEN": auth["access_token"]}
    del auth
    try:
        for arguments in ((), ("--apply",), ()):
            subprocess.run([sys.executable, "-m", "scripts.ingest_corpus_v3", *arguments],
                           env=child_env, check=True)
    finally:
        child_env.pop("CORPUS_ADMIN_TOKEN", None)
    print("Corpus staging checked. No publication or indexing was requested.")


if __name__ == "__main__":
    main()
