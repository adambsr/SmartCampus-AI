from fastapi import APIRouter, Depends, Response, status
from psycopg import Connection

from app.api.v1.dependencies import get_current_account, require_candidate
from app.core.openapi import ERROR_RESPONSES
from app.db.session import get_db
from app.schemas.account import CandidateApplicationsResponse, CandidateProfileResponse
from app.schemas.error import ErrorResponse
from app.schemas.pre_registration import ApplicationCreate, ApplicationDetail, ApplicationDraftUpdate, ApplicationSubmit
from app.services import accounts, pre_registration
from app.schemas.agent_tools import RecommendArgs, ToolResult
from app.core.config import get_settings
from app.core.errors import AppError
from app.services import agent_policy, catalog_tools

router = APIRouter(prefix="/candidates", responses=ERROR_RESPONSES)
PRIVATE_ERRORS = {
    401: {"model": ErrorResponse, "description": "Account authentication required"},
    403: {"model": ErrorResponse, "description": "Role or resource scope denied"},
}
APPLICATION_ERRORS = {**PRIVATE_ERRORS, 409: {"model": ErrorResponse, "description": "Application conflict"}}


@router.post("/me/orientation", response_model=ToolResult, responses=PRIVATE_ERRORS,
             summary="Recommend programmes from a candidate-provided profile")
def orientation(request: RecommendArgs, _: dict = Depends(require_candidate),
                db: Connection = Depends(get_db)):
    if not get_settings().catalogue_tools_enabled or "recommend_programs" in agent_policy.disabled_tool_names(db):
        raise AppError("TOOL_DENIED", "L’orientation est momentanément indisponible.", 403)
    return catalog_tools.run_validated_tool(db, "recommend_programs", request)


@router.get("/me", response_model=CandidateProfileResponse, responses=PRIVATE_ERRORS,
            summary="Read the signed-in candidate profile")
def my_profile(
    account: dict = Depends(require_candidate), db: Connection = Depends(get_db),
) -> dict:
    return accounts.get_candidate_profile(db, candidate_id=account["id"], actor=account)


@router.get("/me/applications", response_model=CandidateApplicationsResponse,
            responses=PRIVATE_ERRORS, summary="Read the signed-in candidate application statuses")
def my_applications(
    account: dict = Depends(require_candidate), db: Connection = Depends(get_db),
) -> dict:
    return accounts.get_candidate_applications(db, user_id=account["id"])


@router.post("/me/applications", response_model=ApplicationDetail, status_code=status.HTTP_201_CREATED,
             responses={**APPLICATION_ERRORS, 200: {"model": ApplicationDetail, "description": "Existing application"}},
             summary="Create or resume a pre-registration draft")
def create_application(
    request: ApplicationCreate, response: Response,
    account: dict = Depends(require_candidate), db: Connection = Depends(get_db),
) -> ApplicationDetail:
    application, created = pre_registration.create_or_resume(db, actor=account, request=request)
    db.commit()
    if not created:
        response.status_code = status.HTTP_200_OK
    return application


@router.get("/me/applications/{application_id}", response_model=ApplicationDetail, responses=PRIVATE_ERRORS,
            summary="Read an owned pre-registration")
def application_detail(
    application_id: int, account: dict = Depends(require_candidate), db: Connection = Depends(get_db),
) -> ApplicationDetail:
    return pre_registration.get_application(db, actor=account, application_id=application_id)


@router.patch("/me/applications/{application_id}", response_model=ApplicationDetail, responses=APPLICATION_ERRORS,
              summary="Save an owned pre-registration draft")
def save_application(
    application_id: int, request: ApplicationDraftUpdate,
    account: dict = Depends(require_candidate), db: Connection = Depends(get_db),
) -> ApplicationDetail:
    application = pre_registration.update_draft(db, actor=account, application_id=application_id, request=request)
    db.commit()
    return application


@router.post("/me/applications/{application_id}/submit", response_model=ApplicationDetail, responses=APPLICATION_ERRORS,
             summary="Submit an owned pre-registration with explicit consent")
def submit_application(
    application_id: int, request: ApplicationSubmit,
    account: dict = Depends(require_candidate), db: Connection = Depends(get_db),
) -> ApplicationDetail:
    application = pre_registration.submit(db, actor=account, application_id=application_id, request=request)
    db.commit()
    return application


@router.get("/{candidate_id}", response_model=CandidateProfileResponse,
            responses=PRIVATE_ERRORS, summary="Read an authorized candidate dossier",
            description="Candidates read their own profile. Administrators can read candidate profiles. Interviewers require an interview_scheduled application and must own its slot when the application has a booking.")
def candidate_profile(
    candidate_id: int, account: dict = Depends(get_current_account),
    db: Connection = Depends(get_db),
) -> dict:
    return accounts.get_candidate_profile(db, candidate_id=candidate_id, actor=account)
