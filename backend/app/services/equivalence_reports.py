"""Persist confirmed comparisons and append human decisions."""

from psycopg import Connection
from psycopg.types.json import Jsonb
from pydantic_core import to_jsonable_python

from app.core.errors import AppError
from app.schemas.equivalence import MatchingThresholds
from app.schemas.equivalence_report import ReportDecisionCreate, ReviewStatus
from app.services import equivalence_dossiers, equivalence_matching, study_plans

_REPORT_COLUMNS = """
    e.id, e.request_id, e.request_version, e.created_at,
    e.input_snapshot->>'target_program_code' AS target_program_code,
    (e.input_snapshot->>'target_year')::smallint AS target_year,
    e.input_snapshot->>'target_track' AS target_track,
    e.comparison_snapshot->>'status' AS comparison_status,
    COALESCE(d.outcome, 'pending_review') AS review_status,
    CASE
        WHEN r.confirmed_version IS DISTINCT FROM e.request_version
          OR e.input_snapshot->>'target_program_code' IS DISTINCT FROM target.code THEN 'dossier_changed'
        WHEN ROW(e.curriculum_plan_id, e.curriculum_content_sha256, e.curriculum_updated_at)
             IS DISTINCT FROM ROW(p.id, p.content_sha256, p.updated_at) THEN 'curriculum_changed'
        WHEN e.comparison_snapshot->>'method' IS DISTINCT FROM %(method)s
          OR e.comparison_snapshot->'thresholds' IS DISTINCT FROM %(thresholds)s THEN 'comparison_changed'
        WHEN EXISTS (SELECT 1 FROM equivalence_report newer
                     WHERE newer.request_id = e.request_id AND newer.id > e.id) THEN 'newer_report'
    END AS stale_reason
"""
_DETAIL_COLUMNS = """,
    e.input_snapshot AS input, e.comparison_snapshot AS comparison, e.document_references,
    CASE WHEN d.report_id IS NOT NULL THEN jsonb_build_object(
        'outcome', d.outcome, 'justification', d.justification,
        'decided_at', d.decided_at, 'reviewer_id', d.reviewer_id
    ) END AS decision
"""
_ADMIN_COLUMNS = ", r.candidate_id, u.full_name AS candidate_name"
_REPORT_FROM = """
    FROM equivalence_report e
    JOIN equivalence_request r ON r.id = e.request_id
    JOIN program target ON target.id = r.program_id
    JOIN app_user u ON u.id = r.candidate_id
    LEFT JOIN program_study_plan p ON p.program_id = r.program_id AND p.status = 'verified'
    LEFT JOIN equivalence_report_decision d ON d.report_id = e.id
"""


def _parameters(**params) -> dict:
    return {**params, "method": equivalence_matching.METHOD, "thresholds": Jsonb(MatchingThresholds().model_dump())}


def _missing() -> AppError:
    return AppError("EQUIVALENCE_REPORT_NOT_FOUND", "Ce rapport est introuvable.", 404)


def target_options(db: Connection, program_code: str) -> dict:
    program = db.execute(
        "SELECT code FROM program WHERE code = upper(%s) AND level = 'ingenieur' FOR SHARE",
        (program_code,),
    ).fetchone()
    if program is None:
        raise AppError("EQUIVALENCE_INVALID_PROGRAM", "Cette formation est introuvable.", 404)
    plan = study_plans.get_verified_plan(db, program["code"])
    years = study_plans.years_and_tracks(plan) if plan else {}
    return {
        "program_code": program["code"],
        "has_verified_plan": plan is not None,
        "years": [{"target_year": year, "tracks": sorted(tracks)} for year, tracks in sorted(years.items())],
    }


def _list(
    db: Connection, limit: int, offset: int, *, request_id: int | None = None,
    candidate_id: int | None = None, review_status: ReviewStatus = "pending_review",
    include_stale: bool = False,
) -> dict:
    if request_id is None:
        columns = _REPORT_COLUMNS + _ADMIN_COLUMNS
        where = "WHERE review_status = %(review_status)s AND (%(include_stale)s OR stale_reason IS NULL)"
        order = "created_at ASC, id ASC"
        scope = ""
    else:
        columns = _REPORT_COLUMNS
        scope = "WHERE e.request_id = %(request_id)s AND r.candidate_id = %(candidate_id)s"
        where = ""
        order = "id DESC"
    return db.execute(
        f"""WITH reports AS (SELECT {columns} {_REPORT_FROM} {scope}),
                 filtered AS (SELECT * FROM reports {where}),
                 page AS (SELECT * FROM filtered ORDER BY {order} LIMIT %(limit)s OFFSET %(offset)s)
            SELECT (SELECT count(*) FROM filtered) AS total,
                   COALESCE(jsonb_agg(to_jsonb(page) ORDER BY {order}), '[]'::jsonb) AS items
            FROM page""",
        _parameters(request_id=request_id, candidate_id=candidate_id, limit=limit, offset=offset,
                    review_status=review_status, include_stale=include_stale),
    ).fetchone()


def list_candidate(db: Connection, candidate_id: int, request_id: int, limit: int, offset: int) -> dict:
    equivalence_dossiers.get_owned_dossier(db, candidate_id, request_id)
    return _list(db, limit, offset, request_id=request_id, candidate_id=candidate_id)


def list_admin(db: Connection, limit: int, offset: int, review_status: ReviewStatus, include_stale: bool) -> dict:
    return _list(db, limit, offset, review_status=review_status, include_stale=include_stale)


def get_report(
    db: Connection, report_id: int, *, request_id: int | None = None, candidate_id: int | None = None,
) -> dict:
    admin = candidate_id is None
    columns = _REPORT_COLUMNS + _DETAIL_COLUMNS + (_ADMIN_COLUMNS if admin else "")
    scope = "" if admin else "AND e.request_id = %(request_id)s AND r.candidate_id = %(candidate_id)s"
    row = db.execute(
        f"SELECT {columns} {_REPORT_FROM} WHERE e.id = %(report_id)s {scope}",
        _parameters(report_id=report_id, request_id=request_id, candidate_id=candidate_id),
    ).fetchone()
    if row is None:
        raise _missing()
    return row


def _lock_curriculum(db: Connection, program_id: int) -> None:
    db.execute("SELECT id FROM program WHERE id = %s FOR SHARE", (program_id,)).fetchone()


def _document_references(db: Connection, request_id: int, document_ids: list[int]) -> list[dict]:
    if not document_ids:
        return []
    return db.execute(
        """SELECT id AS document_id, document_type, sha256 FROM equivalence_document
           WHERE request_id = %s AND id = ANY(%s) ORDER BY id""",
        (request_id, document_ids),
    ).fetchall()


def generate(db: Connection, candidate_id: int, request_id: int, expected_version: int) -> tuple[dict, bool]:
    dossier = equivalence_dossiers.get_owned_dossier(db, candidate_id, request_id, expected=expected_version)
    _lock_curriculum(db, dossier["program_id"])
    request = equivalence_dossiers.get_confirmed_equivalence_input(db, candidate_id=candidate_id, request_id=request_id)
    latest = db.execute(
        "SELECT id FROM equivalence_report WHERE request_id = %s ORDER BY id DESC LIMIT 1",
        (request_id,),
    ).fetchone()
    if latest is not None:
        existing = get_report(db, latest["id"], request_id=request_id, candidate_id=candidate_id)
        if existing["stale_reason"] is None:
            return existing, False

    plan = study_plans.get_verified_plan(db, request.target_program_code)
    comparison = equivalence_matching.compare(db, request)
    scope = comparison.scope
    if (scope is None or scope.study_plan_id != (plan["id"] if plan is not None else None)
            or (scope.target_year, scope.track) != (request.target_year, request.target_track)
            or (comparison.request_id, comparison.request_version, comparison.target_program_code)
            != (request.request_id, request.request_version, request.target_program_code)):
        raise AppError("EQUIVALENCE_COMPARISON_MISMATCH", "Le résultat de comparaison est incohérent.", 500)
    document_ids = sorted({source.document_id for subject in request.subjects for source in subject.sources})
    documents = _document_references(db, request_id, document_ids)
    report_id = db.execute(
        """INSERT INTO equivalence_report
               (request_id, request_version, generated_by, curriculum_plan_id, curriculum_content_sha256,
                curriculum_updated_at, input_snapshot, comparison_snapshot, document_references, curriculum_snapshot)
           VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id""",
        (request_id, request.request_version, candidate_id, plan["id"] if plan else None,
         plan["content_sha256"] if plan else None, plan["updated_at"] if plan else None,
         Jsonb(request.model_dump(mode="json")), Jsonb(comparison.model_dump(mode="json")), Jsonb(documents),
         Jsonb(to_jsonable_python(plan)) if plan else None),
    ).fetchone()["id"]
    return get_report(db, report_id, request_id=request_id, candidate_id=candidate_id), True


def decide(db: Connection, reviewer_id: int, report_id: int, body: ReportDecisionCreate) -> dict:
    dossier = db.execute(
        """SELECT r.program_id FROM equivalence_request r
           WHERE r.id = (SELECT e.request_id FROM equivalence_report e WHERE e.id = %s) FOR UPDATE""",
        (report_id,),
    ).fetchone()
    if dossier is None:
        raise _missing()
    _lock_curriculum(db, dossier["program_id"])
    report = get_report(db, report_id)
    if report["decision"] is not None:
        raise AppError("EQUIVALENCE_REPORT_DECIDED", "Une décision a déjà été enregistrée pour ce rapport.", 409)
    if report["stale_reason"] is not None:
        raise AppError("EQUIVALENCE_REPORT_STALE", "Ce rapport est obsolète. Consultez le rapport courant.", 409)
    inserted = db.execute(
        """INSERT INTO equivalence_report_decision (report_id, reviewer_id, outcome, justification)
           VALUES (%s, %s, %s, %s) ON CONFLICT (report_id) DO NOTHING RETURNING report_id""",
        (report_id, reviewer_id, body.outcome, body.justification),
    ).fetchone()
    if inserted is None:
        raise AppError("EQUIVALENCE_REPORT_DECIDED", "Une décision a déjà été enregistrée pour ce rapport.", 409)
    return get_report(db, report_id)
