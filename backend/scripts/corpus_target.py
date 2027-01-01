"""Shared target guard for Corpus V3 operator commands.

Reuse the secure libpq URL validation introduced for the SA-86 importer.
"""

import os
from contextlib import contextmanager
from urllib.parse import urlsplit

from fastapi.testclient import TestClient

from app.core.config import get_settings
from scripts.import_payment_schedules import validated_target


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


def validate_target_url(url: str, target: str = "test") -> str:
    """Reject libpq overrides or ambiguous/insecure URLs before any connection."""
    if target not in TARGET_HOSTS:
        raise ValueError("Unknown Corpus V3 database target")
    if any(name.startswith("PG") for name in os.environ):
        raise ValueError("Remove inherited PG connection overrides")
    digest = validated_target(url)
    parsed = urlsplit(url)
    if parsed.hostname not in TARGET_HOSTS[target] or parsed.path != "/neondb":
        raise ValueError(f"Refusing unexpected {target} Neon hostname or database")
    return digest


def verify_target(conn, url: str, target: str = "test") -> None:
    validate_target_url(url, target)
    row = conn.execute(
        "SELECT current_database() AS name, version_num AS revision FROM public.alembic_version"
    ).fetchone()
    if row != {"name": "neondb", "revision": EXPECTED_REVISION}:
        raise ValueError("Refusing unexpected database or migration revision")


@contextmanager
def verified_api_client(conn, url: str):
    """Run existing FastAPI routes against the already-verified test connection.

    This avoids trusting an unrelated server that happens to listen on localhost.
    The DB override applies to this private in-process app only.
    """
    verify_target(conn, url, "test")
    get_settings.cache_clear()
    if get_settings().database_url != url:
        raise ValueError("Local API settings do not match the verified test URL")
    from app.db.session import get_db
    from app.main import create_app

    app = create_app()

    def verified_db():
        yield conn

    app.dependency_overrides[get_db] = verified_db
    try:
        with TestClient(app) as client:
            yield client
    finally:
        app.dependency_overrides.clear()
