"""Offline verification of the additive SA-78 migration."""

from io import StringIO
from pathlib import Path

from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory


def test_question_bank_migration_follows_agent_confirmations(monkeypatch):
    import dotenv

    monkeypatch.setattr(dotenv, "load_dotenv", lambda *args, **kwargs: False)
    monkeypatch.setenv("DATABASE_URL", "postgresql://offline:offline@invalid/offline")
    output = StringIO()
    config = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"), output_buffer=output)
    revision = ScriptDirectory.from_config(config).get_revision("0020_interview_question_bank")
    assert revision.down_revision == "0019_agent_action_confirmation"
    command.upgrade(config, "0019_agent_action_confirmation:0020_interview_question_bank", sql=True)
    sql = output.getvalue()
    assert "CREATE TABLE interview_question (" in sql
    assert "CREATE TABLE interview_question_version (" in sql
    assert "REFERENCES program(id)" in sql
    assert "PRIMARY KEY (question_id, version)" in sql
    assert "DROP TABLE" not in sql
