"""Automatic, loopback-only PostgreSQL container for integration test fixtures."""

import re
import subprocess
import time
from uuid import uuid4

import psycopg
import pytest


def _docker(args: list[str], *, timeout: int = 60, check: bool = True) -> str:
    completed = subprocess.run(["docker", *args], capture_output=True, text=True, timeout=timeout)
    if check and completed.returncode:
        detail = (completed.stderr or completed.stdout).strip()
        raise RuntimeError(f"docker {' '.join(args[:2])} failed ({completed.returncode}): {detail}")
    return completed.stdout.strip()


def _remove_container(name: str) -> None:
    _docker(["rm", "--force", name], timeout=30, check=False)
    remaining = _docker(["ps", "--all", "--filter", f"name=^{name}$", "--format", "{{.Names}}"])
    if remaining:
        raise RuntimeError(f"Disposable PostgreSQL container {name} remained after teardown.")


@pytest.fixture(scope="session")
def disposable_postgres_url():
    """Start an ephemeral pgvector container, bound only to an OS loopback port."""
    try:
        _docker(["info", "--format", "{{.ServerVersion}}"])
    except (FileNotFoundError, subprocess.TimeoutExpired, RuntimeError) as error:
        pytest.fail(f"Docker Desktop is required for PostgreSQL integration tests: {error}")

    image = "pgvector/pgvector:pg18"
    container = f"smartcampus-sa80-pg-{uuid4().hex[:12]}"
    username = "smartcampus_test"
    password = uuid4().hex
    database = "smartcampus_test"
    started = False
    try:
        try:
            _docker(["image", "inspect", image, "--format", "{{.Id}}"])
        except RuntimeError:
            _docker(["pull", image], timeout=300)
        _docker([
            "run", "--detach", "--rm", "--name", container,
            "--publish", "127.0.0.1::5432",
            "--tmpfs", "/var/lib/postgresql:rw,noexec,nosuid,size=1g",
            "--env", f"POSTGRES_USER={username}",
            "--env", f"POSTGRES_PASSWORD={password}",
            "--env", f"POSTGRES_DB={database}",
            image,
        ], timeout=90)
        started = True
        binding = _docker(["port", container, "5432/tcp"])
        match = re.fullmatch(r"127\.0\.0\.1:(\d+)", binding)
        if not match:
            raise RuntimeError(f"Disposable PostgreSQL port is not loopback-only: {binding!r}")
        port = int(match.group(1))
        url = f"postgresql://{username}:{password}@127.0.0.1:{port}/{database}"

        last_error = None
        ready = False
        deadline = time.monotonic() + 45
        while time.monotonic() < deadline:
            try:
                with psycopg.connect(url, connect_timeout=2, autocommit=True) as conn:
                    conn.execute("CREATE EXTENSION IF NOT EXISTS vector")
                    extension = conn.execute(
                        "SELECT extname FROM pg_extension WHERE extname='vector'",
                    ).fetchone()
                    if extension is None:
                        raise RuntimeError("pgvector extension was not available in the disposable image")
                ready = True
                break
            except (psycopg.OperationalError, RuntimeError) as error:
                last_error = error
                time.sleep(0.5)
        if not ready:
            logs = _docker(["logs", "--tail", "80", container], check=False)
            raise RuntimeError(f"Disposable pgvector PostgreSQL did not become ready: {last_error}\n{logs}")
    except (FileNotFoundError, subprocess.TimeoutExpired, RuntimeError) as error:
        if started:
            _remove_container(container)
        pytest.fail(f"Could not start disposable loopback PostgreSQL container: {error}")
    try:
        yield url
    finally:
        if started:
            _remove_container(container)
