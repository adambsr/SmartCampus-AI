"""Offline verification of the additive SA-79 migration and version pin."""

from io import StringIO
from pathlib import Path

from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory


def test_interview_delivery_follows_the_question_bank(monkeypatch):
    import dotenv

    monkeypatch.setattr(dotenv, "load_dotenv", lambda *args, **kwargs: False)
    monkeypatch.setenv("DATABASE_URL", "postgresql://offline:offline@invalid/offline")
    output = StringIO()
    config = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"), output_buffer=output)
    scripts = ScriptDirectory.from_config(config)
    revision = scripts.get_revision("0021_interview_delivery")
    assert revision.down_revision == "0020_interview_question_bank"
    assert scripts.get_revision("0022_interview_evaluation").down_revision == "0021_interview_delivery"
    command.upgrade(config, "0020_interview_question_bank:0021_interview_delivery", sql=True)
    generated = output.getvalue()
    assert "CREATE TABLE interview_attempt" in generated
    assert "application_id BIGINT NOT NULL UNIQUE" in generated
    assert "CREATE TABLE interview_turn" in generated
    assert "UNIQUE (attempt_id, sequence_number)" in generated
    assert "UNIQUE (attempt_id, question_id)" in generated
    assert "FOREIGN KEY (question_id, question_version)" in generated
    assert "REFERENCES interview_question_version" in generated
    assert "DROP TABLE" not in generated
    schema = (Path(__file__).resolve().parents[1] / "schema/interview_delivery_schema.sql").read_text(encoding="utf-8")
    assert "FOREIGN KEY (question_id, question_version)" in schema
    assert "REFERENCES interview_question_version(question_id, version)" in schema
