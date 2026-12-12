"""SA-71 official study plans: load verified plans and read their target subjects.

Plans come from the files in database/curricula/ (one JSON file per programme, extracted
from the official PDF with the page of every subject). Unknown hours, credits, academic
year or credit system stay null: nothing is completed or guessed here.
"""
import json
from decimal import Decimal
from pathlib import Path
from typing import Any, Literal

from psycopg import Connection
from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.core.errors import AppError
from app.schemas.equivalence import CreditSystem

PLAN_FORMAT = "smartcampus-study-plan/1"
CURRICULA_DIR = Path(__file__).resolve().parents[3] / "database" / "curricula"


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class PlanSource(_Strict):
    file: str = Field(min_length=1)
    url: str | None = None
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    pages: int | None = Field(default=None, ge=1)
    collected_from: str | None = None


class PlanSubject(_Strict):
    key: str = Field(min_length=1)
    official_code: str | None = None
    year: int = Field(ge=1, le=6)
    semester: int = Field(ge=1, le=12)
    track: str | None = None
    option_group: str | None = None
    module: str | None = None
    name: str = Field(min_length=1)
    credits: float | None = Field(default=None, ge=0)
    hours: float | None = Field(default=None, ge=0)
    page: int = Field(ge=1)
    note: str | None = None


class StudyPlanFile(_Strict):
    format: Literal["smartcampus-study-plan/1"]
    program_code: str = Field(min_length=2, max_length=40)
    title: str = Field(min_length=1)
    status: Literal["draft", "verified"]
    review_note: str | None = None
    academic_year: str | None = Field(default=None, pattern=r"^\d{4}-\d{4}$")
    academic_year_note: str | None = None
    credit_system: CreditSystem | None = None
    credit_system_note: str | None = None
    source: PlanSource
    subjects: list[PlanSubject] = Field(min_length=1)

    @model_validator(mode="after")
    def unique_keys(self) -> "StudyPlanFile":
        keys = [s.key for s in self.subjects]
        if len(keys) != len(set(keys)):
            raise ValueError("subject keys must be unique")
        if any(s.credits is not None for s in self.subjects) and self.credit_system is None \
                and not self.credit_system_note:
            raise ValueError("credits without credit_system need a credit_system_note")
        return self


def read_plan_file(path: Path) -> StudyPlanFile:
    return StudyPlanFile.model_validate(json.loads(path.read_text(encoding="utf-8-sig")))


def plan_files(directory: Path = CURRICULA_DIR) -> list[Path]:
    return sorted(directory.glob("*.json"))


def load_study_plan(conn: Connection, plan: StudyPlanFile) -> dict[str, Any]:
    """Insert or refresh one plan and its subjects. Idempotent for the same source file.

    A verified plan replaces the programme's previous verified plan (marked superseded).
    Runs in one transaction; the caller commits (or uses an autocommit connection).
    """
    with conn.transaction():
        program = conn.execute("SELECT id FROM program WHERE code = %s", (plan.program_code,)).fetchone()
        if program is None:
            raise AppError("PROGRAM_NOT_FOUND", f"Programme inconnu : {plan.program_code}", 404)
        program_id = _value(program, "id")
        if plan.status == "verified":
            conn.execute(
                """UPDATE program_study_plan SET status = 'superseded', updated_at = now()
                   WHERE program_id = %s AND status = 'verified' AND source_sha256 <> %s""",
                (program_id, plan.source.sha256),
            )
        row = conn.execute(
            """INSERT INTO program_study_plan
                 (program_id, title, status, academic_year, academic_year_note, credit_system,
                  credit_system_note, review_note, source_file, source_url, source_sha256,
                  source_pages, collected_from, verified_at)
               VALUES (%(program_id)s, %(title)s, %(status)s, %(academic_year)s, %(academic_year_note)s,
                       %(credit_system)s, %(credit_system_note)s, %(review_note)s, %(file)s, %(url)s,
                       %(sha256)s, %(pages)s, %(collected_from)s,
                       CASE WHEN %(status)s = 'verified' THEN now() END)
               ON CONFLICT (program_id, source_sha256) DO UPDATE SET
                 title = EXCLUDED.title, status = EXCLUDED.status,
                 academic_year = EXCLUDED.academic_year, academic_year_note = EXCLUDED.academic_year_note,
                 credit_system = EXCLUDED.credit_system, credit_system_note = EXCLUDED.credit_system_note,
                 review_note = EXCLUDED.review_note, source_file = EXCLUDED.source_file,
                 source_url = EXCLUDED.source_url, source_pages = EXCLUDED.source_pages,
                 collected_from = EXCLUDED.collected_from,
                 verified_at = CASE WHEN EXCLUDED.status = 'verified'
                                    THEN COALESCE(program_study_plan.verified_at, now()) END,
                 updated_at = now()
               RETURNING id""",
            {
                "program_id": program_id, "title": plan.title, "status": plan.status,
                "academic_year": plan.academic_year, "academic_year_note": plan.academic_year_note,
                "credit_system": plan.credit_system, "credit_system_note": plan.credit_system_note,
                "review_note": plan.review_note, **plan.source.model_dump(),
            },
        ).fetchone()
        plan_id = _value(row, "id")
        conn.execute("DELETE FROM program_subject WHERE study_plan_id = %s", (plan_id,))
        with conn.cursor() as cur:
            cur.executemany(
                """INSERT INTO program_subject
                     (study_plan_id, subject_key, official_code, position, year_level, semester, track,
                      option_group, module, name, credits, hours, source_page, note)
                   VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)""",
                [
                    (plan_id, s.key, s.official_code, position, s.year, s.semester, s.track,
                     s.option_group, s.module, s.name, s.credits, s.hours, s.page, s.note)
                    for position, s in enumerate(plan.subjects, start=1)
                ],
            )
    return {"program_code": plan.program_code, "study_plan_id": plan_id, "status": plan.status,
            "subjects": len(plan.subjects)}


def get_verified_plan(conn: Connection, program_code: str) -> dict[str, Any] | None:
    """The programme's verified plan with its subjects in printed order, or None."""
    plan = conn.execute(
        """SELECT sp.id, sp.title, sp.academic_year, sp.academic_year_note, sp.credit_system,
                  sp.credit_system_note, sp.source_file, sp.source_url, sp.source_sha256
           FROM program_study_plan sp JOIN program p ON p.id = sp.program_id
           WHERE p.code = %s AND sp.status = 'verified'""",
        (program_code,),
    ).fetchone()
    if plan is None:
        return None
    plan = _as_dict(plan, ("id", "title", "academic_year", "academic_year_note", "credit_system",
                           "credit_system_note", "source_file", "source_url", "source_sha256"))
    rows = conn.execute(
        """SELECT subject_key, official_code, year_level, semester, track, option_group, module, name,
                  credits, hours, source_page, note
           FROM program_subject WHERE study_plan_id = %s ORDER BY position""",
        (plan["id"],),
    ).fetchall()
    columns = ("subject_key", "official_code", "year_level", "semester", "track", "option_group",
               "module", "name", "credits", "hours", "source_page", "note")
    subjects = []
    for row in rows:
        subject = _as_dict(row, columns)
        for field in ("credits", "hours"):
            if isinstance(subject[field], Decimal):
                subject[field] = float(subject[field])
        subjects.append(subject)
    plan["subjects"] = subjects
    return plan


def _value(row: Any, key: str) -> Any:
    return row[key] if isinstance(row, dict) else row[0]


def _as_dict(row: Any, columns: tuple[str, ...]) -> dict[str, Any]:
    return dict(row) if isinstance(row, dict) else dict(zip(columns, row))
