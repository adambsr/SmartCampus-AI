"""Server-owned staff scope shared by dossier lookup and tracking queries."""
from app.core.errors import AppError


def application_scope(role, alias='a', owner_placeholder='%s'):
    if role == 'admin':
        return 'true'
    if role != 'interviewer':
        raise AppError('FORBIDDEN', 'Accès professionnel requis.', 403)
    return f"""({alias}.status = 'interview_scheduled' AND (
        NOT EXISTS (SELECT 1 FROM appointment scope_ap WHERE scope_ap.application_id={alias}.id)
        OR EXISTS (SELECT 1 FROM appointment scope_ap JOIN appointment_slot scope_slot ON scope_slot.id=scope_ap.slot_id
                   WHERE scope_ap.application_id={alias}.id AND scope_slot.interviewer_id={owner_placeholder})))"""


def candidate_scope(role, alias='u', owner_placeholder='%s'):
    if role == 'admin':
        return 'true'
    return f'EXISTS(SELECT 1 FROM application scoped_application WHERE scoped_application.user_id={alias}.id AND {application_scope(role, "scoped_application", owner_placeholder)})'
