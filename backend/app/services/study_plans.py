"""SA-71 official study plans: load verified plans and read their target subjects.

Plans come from the files in database/curricula/ (one JSON file per programme, extracted
from the official PDF with the page of every subject). Unknown hours, credits, academic
year or credit system stay null: nothing is completed or guessed here.

Two facts are kept apart:
- ``verification.status = "verified"``: the data was checked against the original PDF;
- ``applicability.confirmed_academic_year``: someone confirmed that the plan applies to
  that academic year. Checking the PDF never implies this confirmation.
"""
import hashlib
import json
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any, Literal

from psycopg import Connection
from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.core.errors import AppError
from app.schemas.equivalence import CreditSystem

CURRICULA_DIR = Path(__file__).resolve().parents[3] / "database" / "curricula"
_YEAR = r"^\d{4}-\d{4}$"


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class PlanSource(_Strict):
    file: str = Field(min_length=1)
    url: str | None = None
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    pages: int | None = Field(default=None, ge=1)
    collected_from: str | None = None


class PlanVerification(_Strict):
    """Check of the extracted data against the original PDF."""

    status: Literal["draft", "verified"]
    checked_against_source_on: date | None = None
    note: str | None = None

    @model_validator(mode="after")
    def verified_has_date(self) -> "PlanVerification":
        if self.status == "verified" and self.checked_against_source_on is None:
            raise ValueError("a verified plan needs checked_against_source_on")
        return self


class PlanApplicability(_Strict):
    """Confirmation that the plan applies to an academic year (null when unconfirmed)."""

    confirmed_academic_year: str | None = Field(default=None, pattern=_YEAR)
    confirmed_on: date | None = None
    note: str | None = None

    @model_validator(mode="after")
    def year_and_date_together(self) -> "PlanApplicability":
        if (self.confirmed_academic_year is None) != (self.confirmed_on is None):
            raise ValueError("confirmed_academic_year and confirmed_on go together")
        return self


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
    verification: PlanVerification
    source_academic_year: str | None = Field(default=None, pattern=_YEAR)
    source_academic_year_note: str | None = None
    applicability: PlanApplicability = Field(default_factory=PlanApplicability)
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

    def content_sha256(self) -> str:
        """Fingerprint of the plan content: unchanged files are skipped by the loader."""
        canonical = json.dumps(self.model_dump(mode="json"), ensure_ascii=False, sort_keys=True,
                               separators=(",", ":"))
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def read_plan_file(path: Path) -> StudyPlanFile:
    return StudyPlanFile.model_validate(json.loads(path.read_text(encoding="utf-8-sig")))


def plan_files(directory: Path = CURRICULA_DIR) -> list[Path]:
    return sorted(directory.glob("*.json"))


def load_study_plans(conn: Connection, plans: list[StudyPlanFile]) -> list[dict[str, Any]]:
    """Load several plans in one transaction: all of them are stored, or none."""
    codes = [plan.program_code for plan in plans]
    if len(codes) != len(set(codes)):
        raise AppError("DUPLICATE_STUDY_PLAN", "Un programme apparaît deux fois dans l'import.", 422)
    with conn.transaction():
        # Concurrent imports acquire program locks in the same order.
        results = {plan.program_code: load_study_plan(conn, plan)
                   for plan in sorted(plans, key=lambda item: item.program_code)}
        return [results[code] for code in codes]


def load_study_plan(conn: Connection, plan: StudyPlanFile) -> dict[str, Any]:
    """Insert or refresh one plan. Idempotent: an unchanged file writes nothing.

    A changed file updates only the rows that differ, keeping subject ids (matched by
    subject key) and their timestamps. A newly verified source file marks the programme's
    previous verified plan superseded.
    """
    content = plan.content_sha256()
    with conn.transaction():
        # SA-72 takes a shared lock on this row, including for programs without a plan.
        program = _row(conn.execute(
            "SELECT id FROM program WHERE code = %s FOR NO KEY UPDATE", (plan.program_code,),
        ).fetchone(), ("id",))
        if program is None:
            raise AppError("PROGRAM_NOT_FOUND", f"Programme inconnu : {plan.program_code}", 404)
        existing = _row(conn.execute(
            "SELECT id, content_sha256 FROM program_study_plan WHERE program_id = %s AND source_sha256 = %s",
            (program["id"], plan.source.sha256)).fetchone(), ("id", "content_sha256"))
        result = {"program_code": plan.program_code, "status": plan.verification.status,
                  "subjects": len(plan.subjects)}
        if existing and existing["content_sha256"] == content:
            return {**result, "study_plan_id": existing["id"], "action": "unchanged"}

        verified = plan.verification.status == "verified"
        if verified:
            conn.execute(
                """UPDATE program_study_plan SET status = 'superseded', updated_at = now()
                   WHERE program_id = %s AND status = 'verified' AND source_sha256 <> %s""",
                (program["id"], plan.source.sha256))
        params = {
            "program_id": program["id"], "title": plan.title, "status": plan.verification.status,
            "source_academic_year": plan.source_academic_year,
            "source_academic_year_note": plan.source_academic_year_note,
            "confirmed_academic_year": plan.applicability.confirmed_academic_year,
            "confirmed_on": plan.applicability.confirmed_on, "applicability_note": plan.applicability.note,
            "credit_system": plan.credit_system, "credit_system_note": plan.credit_system_note,
            "review_note": plan.verification.note, "checked_on": plan.verification.checked_against_source_on,
            "content": content, **plan.source.model_dump(),
        }
        row = _row(conn.execute(
            """INSERT INTO program_study_plan AS sp
                 (program_id, title, status, source_academic_year, source_academic_year_note,
                  confirmed_academic_year, applicability_confirmed_at, applicability_note, credit_system,
                  credit_system_note, review_note, source_file, source_url, source_sha256, source_pages,
                  collected_from, source_verified_at, content_sha256)
               VALUES (%(program_id)s, %(title)s, %(status)s, %(source_academic_year)s,
                       %(source_academic_year_note)s, %(confirmed_academic_year)s, %(confirmed_on)s::date,
                       %(applicability_note)s, %(credit_system)s, %(credit_system_note)s, %(review_note)s,
                       %(file)s, %(url)s, %(sha256)s, %(pages)s, %(collected_from)s,
                       CASE WHEN %(status)s = 'verified' THEN %(checked_on)s::date END, %(content)s)
               ON CONFLICT (program_id, source_sha256) DO UPDATE SET
                 title = EXCLUDED.title, status = EXCLUDED.status,
                 source_academic_year = EXCLUDED.source_academic_year,
                 source_academic_year_note = EXCLUDED.source_academic_year_note,
                 confirmed_academic_year = EXCLUDED.confirmed_academic_year,
                 applicability_confirmed_at = EXCLUDED.applicability_confirmed_at,
                 applicability_note = EXCLUDED.applicability_note,
                 credit_system = EXCLUDED.credit_system, credit_system_note = EXCLUDED.credit_system_note,
                 review_note = EXCLUDED.review_note, source_file = EXCLUDED.source_file,
                 source_url = EXCLUDED.source_url, source_pages = EXCLUDED.source_pages,
                 collected_from = EXCLUDED.collected_from, source_verified_at = EXCLUDED.source_verified_at,
                 content_sha256 = EXCLUDED.content_sha256, updated_at = clock_timestamp()
               RETURNING id""", params).fetchone(), ("id",))
        plan_id = row["id"]
        _sync_subjects(conn, plan_id, plan)
    return {**result, "study_plan_id": plan_id, "action": "updated" if existing else "created"}


_SUBJECT_COLUMNS = ("official_code", "position", "year_level", "semester", "track", "option_group", "module",
                    "name", "credits", "hours", "source_page", "note")


def _sync_subjects(conn: Connection, plan_id: int, plan: StudyPlanFile) -> None:
    """Upsert subjects by key; rows whose values are unchanged are not touched."""
    keys = [s.key for s in plan.subjects]
    conn.execute("DELETE FROM program_subject WHERE study_plan_id = %s AND NOT (subject_key = ANY(%s))",
                 (plan_id, keys))
    assignments = ", ".join(f"{c} = EXCLUDED.{c}" for c in _SUBJECT_COLUMNS)
    changed = " OR ".join(f"program_subject.{c} IS DISTINCT FROM EXCLUDED.{c}" for c in _SUBJECT_COLUMNS)
    with conn.cursor() as cur:
        cur.executemany(
            f"""INSERT INTO program_subject
                  (study_plan_id, subject_key, {", ".join(_SUBJECT_COLUMNS)})
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT (study_plan_id, subject_key) DO UPDATE SET {assignments}, updated_at = now()
                WHERE {changed}""",
            [
                (plan_id, s.key, s.official_code, position, s.year, s.semester, s.track, s.option_group,
                 s.module, s.name, s.credits, s.hours, s.page, s.note)
                for position, s in enumerate(plan.subjects, start=1)
            ],
        )


def get_verified_plan(conn: Connection, program_code: str) -> dict[str, Any] | None:
    """The programme's verified plan with its subjects in printed order, or None."""
    columns = ("id", "title", "source_academic_year", "confirmed_academic_year", "credit_system",
               "source_file", "source_url", "source_sha256", "source_verified_at",
               "applicability_confirmed_at", "content_sha256", "updated_at")
    plan = _row(conn.execute(
        f"""SELECT {", ".join("sp." + c for c in columns)}
            FROM program_study_plan sp JOIN program p ON p.id = sp.program_id
            WHERE p.code = %s AND sp.status = 'verified'""",
        (program_code,)).fetchone(), columns)
    if plan is None:
        return None
    subject_columns = ("subject_key", "official_code", "year_level", "semester", "track", "option_group",
                       "module", "name", "credits", "hours", "source_page", "note")
    rows = conn.execute(
        f"""SELECT {", ".join(subject_columns)} FROM program_subject
            WHERE study_plan_id = %s ORDER BY position""", (plan["id"],)).fetchall()
    subjects = []
    for row in rows:
        subject = _row(row, subject_columns)
        for field in ("credits", "hours"):
            if isinstance(subject[field], Decimal):
                subject[field] = float(subject[field])
        subjects.append(subject)
    plan["subjects"] = subjects
    return plan


def years_and_tracks(plan: dict[str, Any]) -> dict[int, set[str]]:
    years: dict[int, set[str]] = {}
    for subject in plan["subjects"]:
        tracks = years.setdefault(subject["year_level"], set())
        if subject["track"]:
            tracks.add(subject["track"])
    return years


def _row(row: Any, columns: tuple[str, ...]) -> dict[str, Any] | None:
    if row is None:
        return None
    return dict(row) if isinstance(row, dict) else dict(zip(columns, row))
