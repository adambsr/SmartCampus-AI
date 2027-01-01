from typing import Any, Literal
from fastapi import APIRouter, Depends, Query
from psycopg import Connection
from pydantic import ConfigDict

from app.api.v1.dependencies import private_response, require_admin
from app.api.v1.endpoints.admin_catalogue import write
from app.core.openapi import ERROR_RESPONSES
from app.db.session import get_db
from app.schemas.payment import PaymentEdit
from app.schemas.catalogue_admin import Strict
from app.services import payments

router = APIRouter(prefix='/admin/payment-schedules', dependencies=[Depends(private_response)], responses=ERROR_RESPONSES)


class PaymentDetail(PaymentEdit):
    model_config = ConfigDict(extra='ignore')
    id: int
    external_key: str
    revision: int
    source_raw: dict[str, Any]
    review_issues: list[str]


class PaymentList(Strict):
    total: int
    items: list[PaymentDetail]


@router.get('', response_model=PaymentList)
def list_schedules(institution: Literal['IIT', 'ISB'] | None = None, publication_status: Literal['draft', 'published', 'withdrawn'] | None = None,
                   verification_status: Literal['review', 'verified'] | None = None, program_code: str | None = None,
                   q: str | None = Query(None, min_length=2, max_length=120), limit: int = Query(20, ge=1, le=100), offset: int = Query(0, ge=0),
                   _: dict = Depends(require_admin), db: Connection = Depends(get_db)):
    return payments.list_schedules(db, institution=institution, publication_status=publication_status, verification_status=verification_status, program_code=program_code, q=q, limit=limit, offset=offset)


@router.get('/{schedule_id}', response_model=PaymentDetail)
def detail(schedule_id: int, _: dict = Depends(require_admin), db: Connection = Depends(get_db)):
    return payments.detail(db, schedule_id)


@router.post('', response_model=PaymentDetail, status_code=201)
def create(request: PaymentEdit, actor: dict = Depends(require_admin), db: Connection = Depends(get_db)):
    return write(db, lambda: payments.save(db, actor['id'], request))


@router.patch('/{schedule_id}', response_model=PaymentDetail)
def edit(schedule_id: int, request: PaymentEdit, actor: dict = Depends(require_admin), db: Connection = Depends(get_db)):
    return write(db, lambda: payments.save(db, actor['id'], request, schedule_id))
