from fastapi import APIRouter

from app.api.v1.endpoints.admission import router as admission_router
from app.api.v1.endpoints.admin_agent_policy import router as admin_agent_policy_router
from app.api.v1.endpoints.admin_documents import router as admin_documents_router
from app.api.v1.endpoints.admin_catalogue import router as admin_catalogue_router
from app.api.v1.endpoints.admin_payments import router as admin_payments_router
from app.api.v1.endpoints.admin_equivalence_reports import router as admin_equivalence_router
from app.api.v1.endpoints.admin_interview_questions import router as admin_interview_questions_router
from app.api.v1.endpoints.admin_users import router as admin_users_router
from app.api.v1.endpoints.appointments import router as appointments_router
from app.api.v1.endpoints.auth import router as auth_router
from app.api.v1.endpoints.candidates import router as candidates_router
from app.api.v1.endpoints.staff_candidates import router as staff_candidates_router
from app.api.v1.endpoints.conversations import router as conversations_router
from app.api.v1.endpoints.equivalence import router as equivalence_router
from app.api.v1.endpoints.health import router as health_router
from app.api.v1.endpoints.guest_link import router as guest_link_router
from app.api.v1.endpoints.interviews import router as interviews_router
from app.api.v1.endpoints.interview_evaluations import (
    admin_router as admin_interview_evaluations_router,
    candidate_router as candidate_interview_evaluations_router,
    interviewer_router as interviewer_interview_evaluations_router,
)
from app.api.v1.endpoints.programs import router as programs_router
from app.api.v1.endpoints.visitor_sessions import router as visitor_sessions_router
from app.core.openapi import ERROR_RESPONSES

api_router = APIRouter(responses=ERROR_RESPONSES)
api_router.include_router(health_router, tags=["Health"])
api_router.include_router(auth_router, tags=["Account authentication"])
api_router.include_router(candidates_router, tags=["Candidates"])
api_router.include_router(staff_candidates_router, tags=["Candidate tracking"])
api_router.include_router(equivalence_router, tags=["Candidate equivalence"])
api_router.include_router(admin_equivalence_router, tags=["Equivalence review"])
api_router.include_router(appointments_router, tags=["Appointments"])
api_router.include_router(admin_users_router, tags=["User administration"])
api_router.include_router(admin_documents_router, tags=["Official documents"])
api_router.include_router(admin_catalogue_router, tags=["Catalogue administration"])
api_router.include_router(admin_payments_router, tags=["Payment administration"])
api_router.include_router(admin_agent_policy_router, tags=["Agent policy"])
api_router.include_router(admin_interview_questions_router, tags=["Interview question bank"])
api_router.include_router(interviews_router, tags=["Candidate interviews"])
api_router.include_router(interviewer_interview_evaluations_router, tags=["Interview evaluation"])
api_router.include_router(admin_interview_evaluations_router, tags=["Interview evaluation"])
api_router.include_router(candidate_interview_evaluations_router, tags=["Candidate interview report"])
api_router.include_router(programs_router, tags=["Programs"])
api_router.include_router(admission_router, tags=["Admission & fees"])
api_router.include_router(conversations_router, tags=["Conversations"])
api_router.include_router(guest_link_router, tags=["Guest conversation transfer"])
api_router.include_router(visitor_sessions_router, tags=["Visitor sessions"])
