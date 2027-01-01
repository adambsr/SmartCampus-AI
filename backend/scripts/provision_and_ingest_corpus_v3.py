"""One-time, test-only Corpus V3 administrator provisioning and draft upload.

Run interactively from backend/ with DATABASE_URL set to smartcampus-test.
The password is entered through getpass, never printed or stored by this script.
Existing accounts are not changed. Uploads use the normal admin access token and
SA-41/42 service. No publication, indexer, or production writes are performed.
"""

import getpass
import os
import subprocess
import sys

import psycopg
from psycopg.rows import dict_row

from app.core.config import Settings
from app.services import accounts
from scripts.corpus_target import validate_target_url, verified_api_client, verify_target
from scripts.ingest_corpus_v3 import manifest


EMAIL = "corpus-admin@example.com"
NAME = "Corpus Test Administrator"
LOGIN_PATH = "/api/v1/auth/login"


def main() -> None:
    url = os.getenv("DATABASE_URL")
    settings = Settings()
    if not url or settings.database_url != url:
        raise SystemExit("Set DATABASE_URL explicitly to the authorized test endpoint")
    manifest()
    validate_target_url(url, "test")
    with psycopg.connect(url, row_factory=dict_row, autocommit=True) as conn:
        verify_target(conn, url, "test")
        existing = conn.execute(
            "SELECT id, role::text AS role, is_active, password_hash IS NOT NULL AS has_password "
            "FROM app_user WHERE lower(email) = %s", (EMAIL,)
        ).fetchone()
        if existing and (existing["role"] != "admin" or not existing["is_active"] or
                         not existing["has_password"]):
            raise SystemExit("Dedicated account exists in an unexpected state; no changes made")
        print("Test branch, migration, corpus and dedicated account state verified.")
        password = os.environ.pop("CORPUS_ADMIN_PASSWORD", None)
        prompted = password is None
        if prompted:
            password = getpass.getpass("Dedicated test admin password (16–128 characters): ")
        if not existing:
            confirmation = getpass.getpass("Confirm dedicated test admin password: ") if prompted else password
            if password != confirmation or not 16 <= len(password) <= 128:
                raise SystemExit("Passwords must match and contain 16–128 characters; no changes made")
            del confirmation
            with conn.transaction():
                created = accounts.create_staff(conn, email=EMAIL, full_name=NAME,
                                                role="admin", institution_id=None)
                invitation = accounts.issue_invitation(conn, actor_id=None,
                                                       target_id=created["id"], settings=settings)
                accounts.activate(conn, invitation_token=invitation["invitation_token"],
                                  password=password, settings=settings)
            user_id = created["id"]
            print(f"Created dedicated test administrator id={user_id} through account services.")
        else:
            user_id = existing["id"]
            print(f"Using existing dedicated test administrator id={user_id}; account unchanged.")
        with verified_api_client(conn, url) as client:
            response = client.post(LOGIN_PATH, json={"email": EMAIL, "password": password})
            response.raise_for_status()
            auth = response.json()
    del password
    if auth.get("user", {}).get("id") != user_id or auth["user"]["role"] != "admin":
        raise SystemExit("Login endpoint did not authenticate the dedicated test administrator")
    token = auth["access_token"]
    del auth
    child_env = {**os.environ, "CORPUS_ADMIN_TOKEN": token}
    del token
    try:
        print("Administrator login accepted; running guarded upload and verification.")
        subprocess.run([sys.executable, "-m", "scripts.ingest_corpus_v3", "--apply"],
                       env=child_env, check=True)
        subprocess.run([sys.executable, "-m", "scripts.ingest_corpus_v3"],
                       env=child_env, check=True)
    finally:
        child_env.pop("CORPUS_ADMIN_TOKEN", None)
    print("Completed. Documents remain drafts; no indexer was started.")


if __name__ == "__main__":
    main()
