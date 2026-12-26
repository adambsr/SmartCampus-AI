"""SA-76 candidate business adapters on the SA-63 authorization boundary."""

import hashlib
import json
from datetime import date, datetime

from psycopg import Connection

from app.core.errors import AppError
from app.schemas.agent_actions import ActionOutcome, ActionPreview, ActorContext
from app.schemas.appointment import AppointmentConfirm
from app.schemas.interview import InterviewState
from app.schemas.guided_actions import (
    ApplicationArgs, ApplicationItem, ApplicationList, ApplicationPageArgs, ApplicationRead,
    AppointmentItem, AppointmentList, BookArgs, CreateDraftArgs, PageArgs, ProgramArgs,
    ProgramOptions, SlotItem, SlotList, SubmitArgs, UpdateDraftArgs,
)
from app.schemas.pre_registration import ApplicationCreate, ApplicationDraftUpdate, ApplicationSubmit
from app.services import accounts, admission, appointments, interviews, pre_registration, programs
from app.services.agent_security import ProtectedTool, ScopedReadTool


def _iso(value):
    return value.isoformat() if isinstance(value, (date, datetime)) else value


def _profile_fingerprint(row: dict) -> str:
    # Compare every value submitted to admissions, not only whether a field is populated.
    values = {name: _iso(row.get(name)) for name in (
        "full_name", "email", "current_level", "bac_section", "last_diploma", "last_diploma_specialty",
    )}
    return hashlib.sha256(json.dumps(values, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def _application_state(row: dict) -> dict:
    return {
        "id": row["id"], "program_id": row["program_id"], "campaign_id": row["campaign_id"],
        "status": row["status"], "consent_at": _iso(row["consent_at"]),
        "submitted_at": _iso(row["submitted_at"]), "program_active": row["program_active"],
        "campaign_status": row["campaign_status"], "opens_at": _iso(row["opens_at"]),
        "closes_at": _iso(row["closes_at"]), "profile_digest": _profile_fingerprint(row),
    }


def _list_applications(conn: Connection, actor: ActorContext, args: PageArgs) -> ApplicationList:
    rows = accounts.get_candidate_applications(conn, user_id=actor.owner_id)["items"]
    details = [pre_registration.get_application(conn, actor=actor.account, application_id=row["id"])
               for row in rows[args.offset:args.offset + args.limit]]
    return ApplicationList(items=[ApplicationItem(
        id=detail.id, program_code=detail.program_code, program_name=detail.program_name,
        institution_code=detail.institution_code, status=detail.status,
        campaign_academic_year=detail.campaign_academic_year,
    ) for detail in details])


def _options(conn: Connection, actor: ActorContext, args: ProgramArgs) -> ProgramOptions:
    program = programs.get_program(conn, args.program_code)
    campaigns = admission.list_campaigns(conn, program["institution"])
    today = conn.execute("SELECT (clock_timestamp() AT TIME ZONE 'Africa/Tunis')::date AS today").fetchone()["today"]
    open_years = [row["academic_year"] for row in campaigns if row["status"] == "open"
                  and (row["opens_at"] is None or row["opens_at"] <= today)
                  and (row["closes_at"] is None or row["closes_at"] >= today)]
    # The agent sees field names only. Private values stay in the candidate form.
    row = conn.execute(
        """SELECT u.full_name, u.email, cp.current_level FROM app_user u
           LEFT JOIN candidate_profile cp ON cp.user_id = u.id WHERE u.id = %s""",
        (actor.owner_id,),
    ).fetchone()
    required = []
    if not row or not (row["full_name"] or "").strip():
        required.append("profile.full_name")
    if not row or not row["email"]:
        required.append("profile.email")
    if not row or not (row["current_level"] or "").strip():
        required.append("profile.current_level")
    if campaigns and not open_years:
        required.append("campaign_academic_year:unavailable")
    return ProgramOptions(
        program_code=program["code"], program_name=program["name"], institution_code=program["institution"],
        open_campaign_years=open_years, campaign_required=bool(campaigns), required_fields=required,
    )


def _get_application(conn: Connection, actor: ActorContext, args: ApplicationArgs) -> ApplicationRead:
    detail = pre_registration.get_application(conn, actor=actor.account, application_id=args.application_id)
    return ApplicationRead(
        id=detail.id, program_code=detail.program_code, program_name=detail.program_name,
        institution_code=detail.institution_code, status=detail.status,
        campaign_academic_year=detail.campaign_academic_year,
        missing_fields=[issue.field for issue in detail.submission_issues],
        bookable=detail.status == "submitted" and detail.submitted_at is not None and detail.consent_at is not None,
    )


def _current_interview(conn: Connection, actor: ActorContext, args: ApplicationArgs) -> InterviewState:
    return interviews.get_current(conn, actor=actor.account, application_id=args.application_id)


def _slots(conn: Connection, actor: ActorContext, args: ApplicationPageArgs) -> SlotList:
    rows = appointments.list_available_slots(conn, actor=actor.account, application_id=args.application_id,
                                             limit=args.limit, offset=args.offset)["items"]
    return SlotList(items=[SlotItem(id=row["id"], institution_code=row["institution_code"],
                                    starts_at=row["starts_at"].isoformat(), ends_at=row["ends_at"].isoformat())
                           for row in rows])


def _appointments(conn: Connection, actor: ActorContext, args: PageArgs) -> AppointmentList:
    rows = appointments.list_candidate_appointments(conn, actor=actor.account,
                                                    limit=args.limit, offset=args.offset)["items"]
    return AppointmentList(items=[AppointmentItem(
        id=row["id"], application_id=row["application_id"], institution_code=row["institution_code"],
        starts_at=row["starts_at"].isoformat(), ends_at=row["ends_at"].isoformat(),
    ) for row in rows])


def _create_preview(conn: Connection, actor: ActorContext, args: CreateDraftArgs, lock: bool) -> ActionPreview:
    program = pre_registration._program(conn, args.program_code)
    pre_registration._require_active_program(program)
    campaign_id = pre_registration._campaign_id(conn, program["institution_id"], args.campaign_academic_year)
    selection = conn.execute(
        """SELECT a.id, a.status::text AS status FROM application a
           WHERE a.user_id = %s AND a.program_id = %s AND a.campaign_id IS NOT DISTINCT FROM %s::bigint"""
        + (" FOR UPDATE OF a" if lock else ""),
        (actor.owner_id, program["id"], campaign_id),
    ).fetchone()
    if selection is not None and selection["status"] != "draft":
        raise AppError("APPLICATION_NOT_EDITABLE", "This application has already been submitted.", 409)
    detail = programs.get_program(conn, args.program_code)
    campaign = conn.execute(
        "SELECT academic_year, status::text AS status, opens_at, closes_at FROM admission_campaign WHERE id = %s",
        (campaign_id,),
    ).fetchone() if campaign_id else None
    state = {"program_id": program["id"], "active": program["is_active"], "campaign_id": campaign_id,
             "campaign": {key: _iso(value) for key, value in campaign.items()} if campaign else None,
             "existing_id": selection["id"] if selection else None,
             "existing_status": selection["status"] if selection else None}
    recap = (f"Créer ou reprendre un brouillon pour {detail['name']} ({detail['code']}, "
             f"{detail['institution']}). Campagne : {args.campaign_academic_year or 'aucune sélectionnée'}. "
             "Aucune demande n'est soumise par cette opération.")
    return ActionPreview(recap, state)


def _update_preview(conn: Connection, actor: ActorContext, args: UpdateDraftArgs, lock: bool) -> ActionPreview:
    row = pre_registration._owned_application(conn, actor.owner_id, args.application_id, lock=lock)
    if row["status"] != "draft":
        raise AppError("APPLICATION_NOT_EDITABLE", "Only drafts can be edited.", 409)
    if args.program_code is not None:
        program = pre_registration._program(conn, args.program_code)
        pre_registration._require_active_program(program)
        target_program_id = program["id"]
    else:
        target_program_id = row["program_id"]
    target = conn.execute(
        """SELECT p.id AS program_id, p.code AS program_code, p.name AS program_name,
                  p.is_active AS program_active, i.id AS institution_id,
                  i.code AS institution_code, i.name AS institution_name
           FROM program p JOIN institution i ON i.id = p.institution_id WHERE p.id = %s"""
        + (" FOR SHARE OF p, i" if lock else ""),
        (target_program_id,),
    ).fetchone()
    if target is None or not target["program_active"]:
        raise AppError("PROGRAM_NOT_FOUND", "The program is unavailable.", 404)
    if "campaign_academic_year" in args.model_fields_set:
        campaign_id = pre_registration._campaign_id(conn, target["institution_id"], args.campaign_academic_year)
    elif target["institution_id"] != row["institution_id"]:
        campaign_id = None
    else:
        campaign_id = row["campaign_id"]
    campaign = conn.execute(
        """SELECT id, institution_id, academic_year, status::text AS status, opens_at, closes_at
           FROM admission_campaign WHERE id = %s""" + (" FOR SHARE" if lock else ""),
        (campaign_id,),
    ).fetchone() if campaign_id is not None else None
    if campaign_id is not None and (campaign is None or campaign["institution_id"] != target["institution_id"]):
        raise AppError("INVALID_CAMPAIGN", "The campaign is unavailable for this institution.", 422)
    selection = {
        **target,
        "campaign_id": campaign_id,
        "campaign": {key: _iso(value) for key, value in campaign.items()} if campaign else None,
    }
    campaign_label = campaign["academic_year"] if campaign else "aucune campagne sélectionnée"
    recap = (f"Modifier le brouillon n°{row['id']}. Après modification : formation "
             f"{target['program_name']} ({target['program_code']}), établissement "
             f"{target['institution_name']} ({target['institution_code']}), campagne : {campaign_label}.")
    if args.profile is not None:
        labels = {"full_name": "nom complet", "current_level": "niveau actuel",
                  "bac_section": "section du baccalauréat", "last_diploma": "dernier diplôme",
                  "last_diploma_specialty": "spécialité du dernier diplôme"}
        changes = args.profile.model_dump(mode="json", exclude_unset=True)
        if changes:
            values = ", ".join(f"{labels[field]} : {json.dumps(value, ensure_ascii=False)}"
                               for field, value in changes.items())
            recap += f"\nValeurs du profil à modifier : {values}."
    recap += "\nCette opération ne soumet pas la demande."
    return ActionPreview(recap, {"application": _application_state(row), "resulting_selection": selection})


def _submit_preview(conn: Connection, actor: ActorContext, args: SubmitArgs, lock: bool) -> ActionPreview:
    row = pre_registration._owned_application(conn, actor.owner_id, args.application_id, lock=lock)
    if row["status"] != "draft":
        raise AppError("APPLICATION_NOT_EDITABLE", "Only drafts can be submitted.", 409)
    issues = pre_registration._submission_issues(row)
    if issues:
        raise AppError("APPLICATION_VALIDATION_FAILED", "The application is not ready.", 422, issues)
    recap = (f"Soumettre la candidature {row['id']} pour {row['program_name']} "
             f"({row['program_code']}, {row['institution_code']}); campagne "
             f"{row['campaign_academic_year'] or 'sans campagne'}. "
             "Vous consentez à l'utilisation de vos informations pour cette demande.")
    return ActionPreview(recap, _application_state(row))


def _book_preview(conn: Connection, actor: ActorContext, args: BookArgs, lock: bool) -> ActionPreview:
    row = pre_registration._owned_application(conn, actor.owner_id, args.application_id, lock=lock)
    appointments._require_bookable(row)
    appointments._validate_slot(conn, slot_id=args.slot_id, institution_id=row["institution_id"],
                                candidate_id=actor.owner_id)
    slot = conn.execute(
        """SELECT s.id, s.institution_id, s.interviewer_id, s.starts_at, s.ends_at,
                  i.code AS institution_code FROM appointment_slot s
           JOIN institution i ON i.id = s.institution_id WHERE s.id = %s""", (args.slot_id,),
    ).fetchone()
    state = {"application": _application_state(row), "slot_id": slot["id"],
             "institution_id": slot["institution_id"], "interviewer_id": slot["interviewer_id"],
             "starts_at": slot["starts_at"].isoformat(), "ends_at": slot["ends_at"].isoformat()}
    local = conn.execute(
        "SELECT (%s::timestamptz AT TIME ZONE 'Africa/Tunis') AS start_local, "
        "(%s::timestamptz AT TIME ZONE 'Africa/Tunis') AS end_local",
        (slot["starts_at"], slot["ends_at"]),
    ).fetchone()
    recap = (f"Réserver pour la candidature {row['id']} ({row['program_name']}) le créneau "
             f"{slot['id']} à {slot['institution_code']}, le "
             f"{local['start_local']:%d/%m/%Y de %H:%M} à {local['end_local']:%H:%M} "
             "(heure de Tunis).")
    return ActionPreview(recap, state)


def _create(conn: Connection, actor: ActorContext, args: CreateDraftArgs) -> ActionOutcome:
    detail, created = pre_registration.create_or_resume(
        conn, actor=actor.account, request=ApplicationCreate(**args.model_dump()), source="chatbot",
    )
    return ActionOutcome(code="APPLICATION_DRAFT_READY", resource_kind="application", resource_id=detail.id,
                         effect="created" if created else "existing", application_status=detail.status)


def _update(conn: Connection, actor: ActorContext, args: UpdateDraftArgs) -> ActionOutcome:
    detail = pre_registration.update_draft(
        conn, actor=actor.account, application_id=args.application_id,
        request=ApplicationDraftUpdate.model_validate(args.model_dump(exclude={"application_id"}, exclude_unset=True)),
    )
    return ActionOutcome(code="APPLICATION_DRAFT_UPDATED", resource_kind="application", resource_id=detail.id,
                         effect="updated", application_status=detail.status)


def _submit(conn: Connection, actor: ActorContext, args: SubmitArgs) -> ActionOutcome:
    detail = pre_registration.submit(conn, actor=actor.account, application_id=args.application_id,
                                     request=ApplicationSubmit(consent=args.consent))
    return ActionOutcome(code="APPLICATION_SUBMITTED", resource_kind="application", resource_id=detail.id,
                         effect="updated", application_status=detail.status)


def _book(conn: Connection, actor: ActorContext, args: BookArgs) -> ActionOutcome:
    booking, created = appointments.confirm_appointment(
        conn, actor=actor.account, application_id=args.application_id,
        request=AppointmentConfirm(slot_id=args.slot_id, confirm=True),
    )
    detail = pre_registration.get_application(conn, actor=actor.account, application_id=args.application_id)
    return ActionOutcome(code="APPOINTMENT_CONFIRMED", resource_kind="appointment", resource_id=booking["id"],
                         effect="created" if created else "existing", application_status=detail.status,
                         appointment_confirmed_at=booking["confirmed_at"].isoformat())


_CANDIDATE = frozenset({"candidate"})
BUSINESS_TOOLS = {
    "list_my_applications": ScopedReadTool(PageArgs, _CANDIDATE, ApplicationList,
                                           "Candidatures du candidat consultées.", _list_applications),
    "get_pre_registration_options": ScopedReadTool(ProgramArgs, _CANDIDATE, ProgramOptions,
                                                    "Options de préinscription vérifiées.", _options),
    "get_my_application": ScopedReadTool(ApplicationArgs, _CANDIDATE, ApplicationRead,
                                          "État de candidature vérifié.", _get_application),
    "get_current_interview_question": ScopedReadTool(
        ApplicationArgs, _CANDIDATE, InterviewState,
        "Question actuelle de l’entretien consultée.", _current_interview,
    ),
    "list_available_appointment_slots": ScopedReadTool(ApplicationPageArgs, _CANDIDATE, SlotList,
                                                       "Créneaux actuellement disponibles.", _slots),
    "list_my_appointments": ScopedReadTool(PageArgs, _CANDIDATE, AppointmentList,
                                            "Rendez-vous du candidat consultés.", _appointments),
    "create_or_resume_draft": ProtectedTool(CreateDraftArgs, _CANDIDATE, 1, _create_preview, _create),
    "update_application_draft": ProtectedTool(UpdateDraftArgs, _CANDIDATE, 1, _update_preview, _update),
    "submit_application": ProtectedTool(SubmitArgs, _CANDIDATE, 1, _submit_preview, _submit),
    "reserve_appointment": ProtectedTool(BookArgs, _CANDIDATE, 1, _book_preview, _book),
}
