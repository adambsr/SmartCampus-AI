"""Interviewer availability and candidate-owned appointment reservations."""

from typing import Any

from psycopg import Connection

from app.core.errors import AppError
from app.schemas.appointment import AppointmentConfirm, SlotCreate
from app.services.pre_registration import lock_candidate, set_history_actor

_CONFIRMATIONS = """
    SELECT ap.id, ap.application_id, ap.slot_id, ap.confirmed_at,
           i.code AS institution_code, s.starts_at, s.ends_at
    FROM appointment ap JOIN appointment_slot s ON s.id = ap.slot_id
    JOIN institution i ON i.id = s.institution_id
"""
_INTERVIEWER_SLOTS = """
    SELECT s.id, i.code AS institution_code, s.starts_at, s.ends_at,
           CASE WHEN ap.id IS NOT NULL THEN json_build_object(
               'id', ap.id, 'candidate_id', a.user_id, 'application_id', ap.application_id,
               'confirmed_at', ap.confirmed_at
           ) END AS appointment
    FROM appointment_slot s JOIN institution i ON i.id = s.institution_id
    LEFT JOIN appointment ap ON ap.slot_id = s.id
    LEFT JOIN application a ON a.id = ap.application_id
"""


def _actor_id(actor: dict[str, Any], role: str) -> int:
    if actor["role"] != role:
        raise AppError("FORBIDDEN", f"{role.capitalize()} access is required.", 403)
    return actor["id"]


def _owned_application(
    conn: Connection, candidate_id: int, application_id: int, *, lock: bool = False,
) -> dict[str, Any]:
    query = """
        SELECT a.status::text AS status, a.submitted_at, a.consent_at, p.institution_id
        FROM application a JOIN program p ON p.id = a.program_id
        WHERE a.id = %s AND a.user_id = %s
    """
    row = conn.execute(query + (" FOR UPDATE OF a" if lock else ""), (application_id, candidate_id)).fetchone()
    if row is None:
        raise AppError("APPLICATION_NOT_FOUND", "The application was not found.", 404)
    return row


def _require_bookable(application: dict[str, Any]) -> None:
    if application["status"] != "submitted" or not application["submitted_at"] or not application["consent_at"]:
        raise AppError("APPLICATION_NOT_BOOKABLE", "A submitted application is required to book an appointment.", 409)


def _interviewer_slot(conn: Connection, slot_id: int) -> dict[str, Any]:
    return conn.execute(_INTERVIEWER_SLOTS + " WHERE s.id = %s", (slot_id,)).fetchone()


def create_slot(
    conn: Connection, *, actor: dict[str, Any], request: SlotCreate,
) -> tuple[dict[str, Any], bool]:
    interviewer_id = _actor_id(actor, "interviewer")
    with conn.transaction():
        active = conn.execute(
            """SELECT id FROM app_user WHERE id = %s AND role = 'interviewer' AND is_active FOR UPDATE""",
            (interviewer_id,),
        ).fetchone()
        if active is None:
            raise AppError("ACCOUNT_SESSION_INACTIVE", "The interviewer account is inactive.", 401)
        institution = conn.execute(
            "SELECT id FROM institution WHERE code = upper(%s)", (request.institution_code.strip(),),
        ).fetchone()
        if institution is None:
            raise AppError("INSTITUTION_NOT_FOUND", "The institution was not found.", 404)

        times = conn.execute(
            """SELECT %s::timestamp AT TIME ZONE 'Africa/Tunis' AS starts_at,
                      %s::timestamp AT TIME ZONE 'Africa/Tunis' AS ends_at,
                      statement_timestamp() AS as_of""",
            (request.starts_at_local, request.ends_at_local),
        ).fetchone()
        starts_at, ends_at = times["starts_at"], times["ends_at"]
        if ends_at <= starts_at:
            raise AppError("INVALID_SLOT_TIME", "The end must be after the start.", 422,
                           [{"field": "ends_at_local", "reason": "end_after_start"}])
        existing = conn.execute(
            """SELECT id, institution_id, starts_at, ends_at FROM appointment_slot
               WHERE interviewer_id = %s AND starts_at < %s AND ends_at > %s
               ORDER BY starts_at LIMIT 1""",
            (interviewer_id, ends_at, starts_at),
        ).fetchone()
        if existing and (existing["institution_id"], existing["starts_at"], existing["ends_at"]) == (
            institution["id"], starts_at, ends_at,
        ):
            return _interviewer_slot(conn, existing["id"]), False
        if starts_at <= times["as_of"]:
            raise AppError("INVALID_SLOT_TIME", "New slots must start in the future.", 422,
                           [{"field": "starts_at_local", "reason": "future_start_required"}])
        if existing:
            raise AppError("SLOT_OVERLAP", "The slot overlaps another slot for this interviewer.", 409)
        slot = conn.execute(
            """INSERT INTO appointment_slot (interviewer_id, institution_id, starts_at, ends_at)
               SELECT %s, %s, %s, %s WHERE %s > statement_timestamp() RETURNING id""",
            (interviewer_id, institution["id"], starts_at, ends_at, starts_at),
        ).fetchone()
        if slot is None:
            raise AppError("INVALID_SLOT_TIME", "New slots must start in the future.", 422,
                           [{"field": "starts_at_local", "reason": "future_start_required"}])
        return _interviewer_slot(conn, slot["id"]), True


def list_interviewer_slots(conn: Connection, *, actor: dict[str, Any], limit: int, offset: int) -> dict:
    interviewer_id = _actor_id(actor, "interviewer")
    rows = conn.execute(
        _INTERVIEWER_SLOTS + """
           WHERE s.interviewer_id = %s
           ORDER BY (s.ends_at <= statement_timestamp()), s.starts_at, s.id
           LIMIT %s OFFSET %s""",
        (interviewer_id, limit, offset),
    ).fetchall()
    return {"items": rows}


def list_available_slots(
    conn: Connection, *, actor: dict[str, Any], application_id: int, limit: int, offset: int,
) -> dict:
    application = _owned_application(conn, _actor_id(actor, "candidate"), application_id)
    _require_bookable(application)
    rows = conn.execute(
        """SELECT s.id, i.code AS institution_code, s.starts_at, s.ends_at
           FROM appointment_slot s JOIN institution i ON i.id = s.institution_id
           JOIN app_user u ON u.id = s.interviewer_id
           WHERE s.institution_id = %s AND s.starts_at > statement_timestamp()
             AND u.role = 'interviewer' AND u.is_active
             AND NOT EXISTS (SELECT 1 FROM appointment ap WHERE ap.slot_id = s.id)
           ORDER BY s.starts_at, s.id LIMIT %s OFFSET %s""",
        (application["institution_id"], limit, offset),
    ).fetchall()
    return {"items": rows}


def list_candidate_appointments(conn: Connection, *, actor: dict[str, Any], limit: int, offset: int) -> dict:
    rows = conn.execute(
        _CONFIRMATIONS + """ JOIN application a ON a.id = ap.application_id
           WHERE a.user_id = %s
           ORDER BY (s.ends_at <= statement_timestamp()), s.starts_at, ap.id
           LIMIT %s OFFSET %s""",
        (_actor_id(actor, "candidate"), limit, offset),
    ).fetchall()
    return {"items": rows}


def _validate_slot(
    conn: Connection, *, slot_id: int, institution_id: int, candidate_id: int,
) -> None:
    slot = conn.execute(
        """SELECT interviewer_id, starts_at, ends_at FROM appointment_slot
           WHERE id = %s AND institution_id = %s FOR UPDATE""",
        (slot_id, institution_id),
    ).fetchone()
    if slot is None:
        raise AppError("SLOT_NOT_FOUND", "The appointment slot was not found.", 404)
    active = conn.execute(
        """SELECT id FROM app_user WHERE id = %s AND role = 'interviewer' AND is_active FOR SHARE""",
        (slot["interviewer_id"],),
    ).fetchone()
    # Read availability again after taking the locks, including the current time.
    availability = conn.execute(
        """SELECT %s > statement_timestamp() AS future,
                  EXISTS (SELECT 1 FROM appointment WHERE slot_id = %s) AS reserved""",
        (slot["starts_at"], slot_id),
    ).fetchone()
    if active is None or not availability["future"] or availability["reserved"]:
        raise AppError("SLOT_UNAVAILABLE", "The selected slot is no longer available.", 409)
    overlap = conn.execute(
        """SELECT 1 FROM appointment ap JOIN application a ON a.id = ap.application_id
           JOIN appointment_slot s ON s.id = ap.slot_id
           WHERE a.user_id = %s AND s.starts_at < %s AND s.ends_at > %s LIMIT 1""",
        (candidate_id, slot["ends_at"], slot["starts_at"]),
    ).fetchone()
    if overlap:
        raise AppError("APPOINTMENT_OVERLAP", "The slot overlaps an existing appointment.", 409)


def confirm_appointment(
    conn: Connection, *, actor: dict[str, Any], application_id: int, request: AppointmentConfirm,
) -> tuple[dict[str, Any], bool]:
    candidate_id = _actor_id(actor, "candidate")
    if not request.confirm:
        raise AppError("CONFIRMATION_REQUIRED", "Explicit confirmation is required.", 422,
                       [{"field": "confirm", "reason": "required"}])
    with conn.transaction():
        lock_candidate(conn, candidate_id)
        application = _owned_application(conn, candidate_id, application_id, lock=True)
        current = conn.execute(
            _CONFIRMATIONS + " WHERE ap.application_id = %s", (application_id,),
        ).fetchone()
        if current:
            if current["slot_id"] == request.slot_id:
                return current, False
            raise AppError("APPLICATION_ALREADY_BOOKED", "The application already has an appointment.", 409)

        _require_bookable(application)
        _validate_slot(conn, slot_id=request.slot_id, institution_id=application["institution_id"],
                       candidate_id=candidate_id)
        appointment = conn.execute(
            """INSERT INTO appointment (slot_id, application_id)
               SELECT id, %s FROM appointment_slot WHERE id = %s AND starts_at > statement_timestamp()
               ON CONFLICT DO NOTHING RETURNING id, confirmed_at""",
            (application_id, request.slot_id),
        ).fetchone()
        if appointment is None:
            raise AppError("SLOT_UNAVAILABLE", "The selected slot is no longer available.", 409)
        set_history_actor(conn, candidate_id)
        conn.execute(
            """UPDATE application SET status = 'interview_scheduled', updated_at = %s
               WHERE id = %s AND user_id = %s""",
            (appointment["confirmed_at"], application_id, candidate_id),
        )
        return conn.execute(_CONFIRMATIONS + " WHERE ap.id = %s", (appointment["id"],)).fetchone(), True
