"""Offline verification of the additive SA-67 migration."""

from io import StringIO
from pathlib import Path

from alembic import command
from alembic.config import Config


def test_agent_policy_migration_preserves_default_availability(monkeypatch):
    import dotenv

    monkeypatch.setattr(dotenv, "load_dotenv", lambda *args, **kwargs: False)
    monkeypatch.setenv("DATABASE_URL", "postgresql://offline:offline@invalid/offline")
    output = StringIO()
    config = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"), output_buffer=output)
    command.upgrade(config, "0023_interview_eval_history:0024_agent_policy", sql=True)
    sql = output.getvalue()
    assert "INSERT INTO agent_tool_policy DEFAULT VALUES" in sql
    assert "disabled_tools TEXT[] NOT NULL DEFAULT '{}'" in sql
    assert "ADD COLUMN agent_retrieval_enabled BOOLEAN NOT NULL DEFAULT true" in sql
