"""Offline checks for the additive SA-80 migration."""

from io import StringIO
from pathlib import Path

from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory


def test_interview_evaluation_migration_follows_interview_delivery(monkeypatch):
    import dotenv

    monkeypatch.setattr(dotenv, "load_dotenv", lambda *args, **kwargs: False)
    monkeypatch.setenv("DATABASE_URL", "postgresql://offline:offline@invalid/offline")
    root = Path(__file__).resolve().parents[1]
    output = StringIO()
    config = Config(str(root / "alembic.ini"), output_buffer=output)
    scripts = ScriptDirectory.from_config(config)
    revision = scripts.get_revision("0022_interview_evaluation")
    assert revision.down_revision == "0021_interview_delivery"
    assert scripts.get_current_head() == "0022_interview_evaluation"
    command.upgrade(config, "0021_interview_delivery:0022_interview_evaluation", sql=True)
    generated = output.getvalue()
    assert "CREATE TABLE interview_evaluation" in generated
    assert "UNIQUE (attempt_id, generation)" in generated
    assert "CREATE TABLE interview_evaluation_review" in generated
    assert "prevent_completed_interview_evaluation_change" in generated
    assert "DROP TABLE" not in generated
