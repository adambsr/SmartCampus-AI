"""SA-96: administrator-only catalogue editors, using authoritative academic entities."""
from typing import Any, Literal

from fastapi import APIRouter, Depends, Query
from psycopg import Connection, IntegrityError
from pydantic import ConfigDict, Field

from app.api.v1.dependencies import private_response, require_admin
from app.core.errors import AppError
from app.core.openapi import ERROR_RESPONSES
from app.db.session import get_db
from app.schemas import catalogue_admin as models
from app.services import catalogue_admin as service
from app.services.study_plans import StudyPlanFile

router = APIRouter(prefix='/admin/catalogue', dependencies=[Depends(private_response)], responses=ERROR_RESPONSES)


class CatalogueDetail(models.ProgramFields):
    model_config = ConfigDict(extra='ignore')
    id: int
    code: str
    institution: str
    revision: int
    is_active: bool
    admission: dict[str, Any] | None = None
    specializations: list[dict[str, Any]] = []
    pathways: list[dict[str, Any]] = []
    tariffs: list[dict[str, Any]] = []
    study_plans: list[dict[str, Any]] = []


class CatalogueList(models.Strict):
    total: int
    items: list[CatalogueDetail]


class PlanEdit(models.Strict):
    expected_revision: int = Field(ge=1)
    plan: StudyPlanFile


def write(db, call):
    try:
        with db.transaction():
            result = call()
        db.commit()
        return result
    except IntegrityError as error:
        db.rollback()
        raise AppError('CATALOGUE_CONFLICT' if error.sqlstate == '23505' else 'CATALOGUE_VALIDATION_FAILED',
                       'La modification entre en conflit avec les données existantes.', 409 if error.sqlstate == '23505' else 422) from None


@router.get('/programs', response_model=CatalogueList)
def list_programs(q: str | None = Query(None, min_length=2, max_length=120), institution: Literal['IIT', 'ISB'] | None = None,
                  publication_status: Literal['draft', 'published', 'withdrawn'] | None = None,
                  limit: int = Query(20, ge=1, le=100), offset: int = Query(0, ge=0),
                  _: dict = Depends(require_admin), db: Connection = Depends(get_db)):
    return service.list_programs(db, q=q, institution=institution, publication_status=publication_status, limit=limit, offset=offset)


@router.get('/programs/{code}', response_model=CatalogueDetail)
def detail(code: str, _: dict = Depends(require_admin), db: Connection = Depends(get_db)):
    return service.detail(db, code)


@router.post('/programs', response_model=CatalogueDetail, status_code=201)
def create(request: models.ProgramCreate, actor: dict = Depends(require_admin), db: Connection = Depends(get_db)):
    return write(db, lambda: service.create_program(db, actor['id'], request))


@router.patch('/programs/{code}', response_model=CatalogueDetail)
def edit(code: str, request: models.ProgramEdit, actor: dict = Depends(require_admin), db: Connection = Depends(get_db)):
    return write(db, lambda: service.edit_program(db, code, actor['id'], request))


@router.post('/programs/{code}/admission', response_model=CatalogueDetail)
def admission(code: str, request: models.AdmissionEdit, actor: dict = Depends(require_admin), db: Connection = Depends(get_db)):
    return write(db, lambda: service.edit_admission(db, code, actor['id'], request))


@router.post('/programs/{code}/specializations', response_model=CatalogueDetail)
def specialization(code: str, request: models.SpecializationEdit, actor: dict = Depends(require_admin), db: Connection = Depends(get_db)):
    return write(db, lambda: service.edit_specialization(db, code, actor['id'], request))


@router.post('/programs/{code}/pathways', response_model=CatalogueDetail)
def pathway(code: str, request: models.PathwayEdit, actor: dict = Depends(require_admin), db: Connection = Depends(get_db)):
    return write(db, lambda: service.edit_pathway(db, code, actor['id'], request))


@router.post('/programs/{code}/tariffs', response_model=CatalogueDetail)
def tariff(code: str, request: models.TariffEdit, actor: dict = Depends(require_admin), db: Connection = Depends(get_db)):
    return write(db, lambda: service.edit_tariff(db, code, actor['id'], request))


@router.post('/programs/{code}/study-plans', response_model=CatalogueDetail)
def study_plan(code: str, request: PlanEdit, actor: dict = Depends(require_admin), db: Connection = Depends(get_db)):
    return write(db, lambda: service.save_study_plan(db, code, actor['id'], request.expected_revision, request.plan))


@router.get('/institutions/{institution}', response_model=dict[str, Any])
def institution_detail(institution: Literal['IIT', 'ISB'], _: dict = Depends(require_admin), db: Connection = Depends(get_db)):
    return service.institution_detail(db, institution)


@router.post('/institutions/{institution}/campaigns', response_model=dict[str, Any])
def campaign(institution: Literal['IIT', 'ISB'], request: models.CampaignEdit, actor: dict = Depends(require_admin), db: Connection = Depends(get_db)):
    return write(db, lambda: service.edit_campaign(db, institution, actor['id'], request))


@router.post('/institutions/{institution}/fee-rules', response_model=dict[str, Any])
def new_rule(institution: Literal['IIT', 'ISB'], request: models.FeeRuleEdit, actor: dict = Depends(require_admin), db: Connection = Depends(get_db)):
    return write(db, lambda: service.edit_fee_rule(db, institution, None, actor['id'], request))


@router.patch('/institutions/{institution}/fee-rules/{rule_id}', response_model=dict[str, Any])
def edit_rule(institution: Literal['IIT', 'ISB'], rule_id: int, request: models.FeeRuleEdit, actor: dict = Depends(require_admin), db: Connection = Depends(get_db)):
    return write(db, lambda: service.edit_fee_rule(db, institution, rule_id, actor['id'], request))
