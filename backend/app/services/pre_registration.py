"""Candidate-owned application operations shared by HTTP and future callers."""

from typing import Any, Literal

from psycopg import Connection
from psycopg.errors import UniqueViolation
from pydantic import EmailStr, TypeAdapter, ValidationError

from app.core.errors import AppError
from app.schemas.pre_registration import (
    ApplicationCreate,
    ApplicationDetail,
    ApplicationDraftUpdate,
    ApplicationProfileUpdate,
    ApplicationSubmit,
)
from app.services import admission
from app.services.catalogue_visibility import visible

_PROFILE_FIELDS = ("current_level", "bac_section", "last_diploma", "last_diploma_specialty")
_BACKGROUND_FIELDS = {
    "bac_section": "bac_section",
    "diploma": "last_diploma",
    "licence_specialty": "last_diploma_specialty",
}
_SELECTION_CONSTRAINTS = {
    "application_user_id_program_id_campaign_id_key",
    "application_user_program_without_campaign_idx",
}
_EMAIL = TypeAdapter(EmailStr)

_APPLICATION = f"""
    SELECT a.id, a.program_id, a.campaign_id, a.status::text AS status,
           a.consent_at, a.submitted_at, p.code AS program_code, p.name AS program_name,
           ({visible("p", active=True)}) AS program_active, p.institution_id, i.code AS institution_code,
           c.academic_year AS campaign_academic_year, c.institution_id AS campaign_institution_id,
           c.status::text AS campaign_status, c.opens_at, c.closes_at,
           EXISTS (SELECT 1 FROM admission_campaign WHERE institution_id = p.institution_id) AS has_campaigns,
           (statement_timestamp() AT TIME ZONE 'Africa/Tunis')::date AS today,
           u.email, u.full_name, cp.current_level, cp.bac_section, cp.last_diploma, cp.last_diploma_specialty
    FROM application a JOIN app_user u ON u.id = a.user_id
    JOIN program p ON p.id = a.program_id JOIN institution i ON i.id = p.institution_id
    LEFT JOIN admission_campaign c ON c.id = a.campaign_id
    LEFT JOIN candidate_profile cp ON cp.user_id = a.user_id
    WHERE a.id = %s AND a.user_id = %s
"""


def _candidate_id(actor: dict[str, Any]) -> int:
    if actor["role"] != "candidate":
        raise AppError("FORBIDDEN", "Candidate access is required.", 403)
    return actor["id"]


def lock_candidate(conn: Connection, candidate_id: int) -> None:
    row = conn.execute(
        "SELECT id FROM app_user WHERE id = %s AND role = 'candidate' AND is_active FOR UPDATE",
        (candidate_id,),
    ).fetchone()
    if row is None:
        raise AppError("ACCOUNT_SESSION_INACTIVE", "The candidate account is inactive.", 401)


def _owned_application(
    conn: Connection, candidate_id: int, application_id: int, *, lock: bool = False,
) -> dict[str, Any]:
    query = _APPLICATION + " FOR UPDATE OF a" if lock else _APPLICATION
    row = conn.execute(query, (application_id, candidate_id)).fetchone()
    if row is None:
        raise AppError("APPLICATION_NOT_FOUND", "The application was not found.", 404)
    return row


def _program(conn: Connection, code: str) -> dict[str, Any]:
    program = conn.execute(
        "SELECT id, institution_id, is_active, " + visible("") + " AS publication_available FROM program WHERE code = upper(%s)", (code,),
    ).fetchone()
    if program is None:
        raise AppError("PROGRAM_NOT_FOUND", "The program was not found.", 404)
    return program


def _require_active_program(program: dict[str, Any]) -> None:
    if not program["is_active"] or not program.get("publication_available", True):
        raise AppError("PROGRAM_NOT_FOUND", "The program is unavailable.", 404)


def _campaign_id(conn: Connection, institution_id: int, year: str | None) -> int | None:
    if year is None:
        return None
    campaign = conn.execute(
        "SELECT id FROM admission_campaign WHERE institution_id = %s AND academic_year = %s",
        (institution_id, year),
    ).fetchone()
    if campaign is None:
        raise AppError("INVALID_CAMPAIGN", "The campaign is unavailable for this institution.", 422,
                       [{"field": "campaign_academic_year", "reason": "invalid_campaign"}])
    return campaign["id"]


def _submission_issues(row: dict[str, Any]) -> list[dict[str, str]]:
    issues = []
    for field in ("full_name", "current_level"):
        if not (row[field] or "").strip():
            issues.append({"field": f"profile.{field}", "reason": "required"})
    try:
        _EMAIL.validate_python(row["email"])
    except ValidationError:
        issues.append({"field": "profile.email", "reason": "invalid_email"})
    if not row["program_active"]:
        issues.append({"field": "program_code", "reason": "program_unavailable"})
    campaign_issue = None
    if row["campaign_id"] is None and row["has_campaigns"]:
        campaign_issue = "campaign_required"
    elif row["campaign_id"] is not None:
        today = row["today"]
        if row["campaign_institution_id"] != row["institution_id"]:
            campaign_issue = "invalid_campaign"
        elif (row["campaign_status"] != "open"
              or (row["opens_at"] is not None and today < row["opens_at"])
              or (row["closes_at"] is not None and today > row["closes_at"])):
            campaign_issue = "campaign_unavailable"
    if campaign_issue:
        issues.append({"field": "campaign_academic_year", "reason": campaign_issue})
    return issues


def _eligibility_guidance(conn: Connection, row: dict[str, Any]) -> dict[str, Any] | None:
    requirements = admission.get_program_requirements(conn, row["program_id"])
    if not requirements or not requirements["source_url"]:
        return None
    comparisons = []
    for kind, field in _BACKGROUND_FIELDS.items():
        values = requirements["accepted_backgrounds"][kind]
        actual = row[field]
        if values and actual:
            listed = admission.normalize_background(actual) in {admission.normalize_background(v) for v in values}
            comparisons.append({"field": f"profile.{field}", "result": "listed" if listed else "not_listed"})
    return {
        "source_url": requirements["source_url"],
        "entry_level": requirements["entry_level"],
        "comparisons": comparisons,
    }


def _detail(conn: Connection, row: dict[str, Any]) -> ApplicationDetail:
    return ApplicationDetail.model_validate({
        **row,
        "profile": {field: row[field] for field in (*_PROFILE_FIELDS, "full_name", "email")},
        "submission_issues": _submission_issues(row) if row["status"] == "draft" else [],
        "eligibility_guidance": _eligibility_guidance(conn, row),
    })


def set_history_actor(conn: Connection, candidate_id: int) -> None:
    conn.execute("SELECT set_config('app.user_id', %s, true)", (str(candidate_id),))


def create_or_resume(
    conn: Connection, *, actor: dict[str, Any], request: ApplicationCreate,
    source: Literal["web_form", "chatbot"] = "web_form",
) -> tuple[ApplicationDetail, bool]:
    candidate_id = _candidate_id(actor)
    with conn.transaction():
        lock_candidate(conn, candidate_id)
        program = _program(conn, request.program_code)
        campaign_id = _campaign_id(conn, program["institution_id"], request.campaign_academic_year)
        key = (candidate_id, program["id"], campaign_id)
        lookup = """
            SELECT id FROM application WHERE user_id = %s AND program_id = %s
            AND campaign_id IS NOT DISTINCT FROM %s::bigint
        """
        application = conn.execute(lookup, key).fetchone()
        created = False
        if application is None:
            _require_active_program(program)
            set_history_actor(conn, candidate_id)
            application = conn.execute(
                """INSERT INTO application (user_id, program_id, campaign_id, source)
                   VALUES (%s, %s, %s, %s) ON CONFLICT DO NOTHING RETURNING id""",
                (*key, source),
            ).fetchone()
            created = application is not None
            if not created:
                application = conn.execute(lookup, key).fetchone()
                if application is None:
                    raise AppError("APPLICATION_CONFLICT", "The application selection changed. Try again.", 409)
        return _detail(conn, _owned_application(conn, candidate_id, application["id"])), created


def get_application(conn: Connection, *, actor: dict[str, Any], application_id: int) -> ApplicationDetail:
    return _detail(conn, _owned_application(conn, _candidate_id(actor), application_id))


def _update_profile(conn: Connection, candidate_id: int, profile: ApplicationProfileUpdate) -> None:
    fields = profile.model_fields_set
    if "full_name" in fields:
        conn.execute("UPDATE app_user SET full_name = %s, updated_at = now() WHERE id = %s",
                     (profile.full_name or "", candidate_id))
    columns = [field for field in _PROFILE_FIELDS if field in fields]
    if columns:
        names = ", ".join(columns)
        values = ", ".join(["%s"] * len(columns))
        updates = ", ".join(f"{field} = excluded.{field}" for field in columns)
        conn.execute(
            f"""INSERT INTO candidate_profile (user_id, {names}) VALUES (%s, {values})
                ON CONFLICT (user_id) DO UPDATE SET {updates}, updated_at = now()""",
            (candidate_id, *(getattr(profile, field) or None for field in columns)),
        )


def update_draft(
    conn: Connection, *, actor: dict[str, Any], application_id: int, request: ApplicationDraftUpdate,
) -> ApplicationDetail:
    candidate_id = _candidate_id(actor)
    try:
        with conn.transaction():
            lock_candidate(conn, candidate_id)
            row = _owned_application(conn, candidate_id, application_id, lock=True)
            if row["status"] != "draft":
                raise AppError("APPLICATION_NOT_EDITABLE", "Only draft applications can be edited.", 409)

            program_id, institution_id, campaign_id = row["program_id"], row["institution_id"], row["campaign_id"]
            if request.program_code is not None:
                program = _program(conn, request.program_code)
                if program["id"] != program_id:
                    _require_active_program(program)
                program_id, institution_id = program["id"], program["institution_id"]
            if "campaign_academic_year" in request.model_fields_set:
                campaign_id = _campaign_id(conn, institution_id, request.campaign_academic_year)
            elif institution_id != row["institution_id"]:
                campaign_id = None

            if (program_id, campaign_id) != (row["program_id"], row["campaign_id"]):
                conn.execute(
                    "UPDATE application SET program_id = %s, campaign_id = %s, updated_at = now() "
                    "WHERE id = %s AND user_id = %s",
                    (program_id, campaign_id, application_id, candidate_id),
                )
            if request.profile is not None:
                _update_profile(conn, candidate_id, request.profile)
            return _detail(conn, _owned_application(conn, candidate_id, application_id))
    except UniqueViolation as exc:
        if exc.diag.constraint_name not in _SELECTION_CONSTRAINTS:
            raise
        raise AppError("APPLICATION_SELECTION_EXISTS", "An application already exists for this selection.", 409) from exc


def submit(
    conn: Connection, *, actor: dict[str, Any], application_id: int, request: ApplicationSubmit,
) -> ApplicationDetail:
    candidate_id = _candidate_id(actor)
    with conn.transaction():
        lock_candidate(conn, candidate_id)
        row = _owned_application(conn, candidate_id, application_id, lock=True)
        if row["status"] != "draft" and request.consent:
            if row["submitted_at"] is not None and row["consent_at"] is not None:
                return _detail(conn, row)
            raise AppError("APPLICATION_NOT_EDITABLE", "The application cannot be submitted in this state.", 409)
        issues = _submission_issues(row) if row["status"] == "draft" else []
        if not request.consent:
            issues.append({"field": "consent", "reason": "consent_required"})
        if issues:
            raise AppError("APPLICATION_VALIDATION_FAILED", "The application is not ready to submit.", 422, issues)

        set_history_actor(conn, candidate_id)
        conn.execute(
            """UPDATE application SET status = 'submitted', submitted_at = statement_timestamp(),
                      consent_at = statement_timestamp(), updated_at = statement_timestamp()
               WHERE id = %s AND user_id = %s AND status = 'draft'""",
            (application_id, candidate_id),
        )
        return _detail(conn, _owned_application(conn, candidate_id, application_id))
