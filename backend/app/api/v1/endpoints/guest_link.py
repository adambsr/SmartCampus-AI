from datetime import datetime
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Header
from fastapi.security import HTTPAuthorizationCredentials
from psycopg import Connection
from psycopg_pool import ConnectionPool
from pydantic import BaseModel, Field

from app.api.v1.dependencies import account_bearer, authenticate_account, ensure_candidate, require_candidate
from app.core.config import Settings, get_settings
from app.core.openapi import ERROR_RESPONSES, GROUNDED_MESSAGE_RESPONSES
from app.db.session import get_db, get_pool
from app.schemas.conversation import ConversationResponse, MessageExchange, VisitorTextMessageCreate
from app.schemas.error import ErrorResponse
from app.services import conversations, guest_link

router = APIRouter(responses=ERROR_RESPONSES)


class LinkConsent(BaseModel):
    consent: Literal[True] = Field(description="Transfer all conversations and end visitor access")


class LinkResult(BaseModel):
    session_id: UUID
    linked_at: datetime
    conversation_count: int


class ConversationSummary(BaseModel):
    id: UUID
    visitor_session_id: UUID
    channel: str
    status: str
    created_at: datetime


class ConversationList(BaseModel):
    items: list[ConversationSummary]


@router.post("/visitor-sessions/{session_id}/link", response_model=LinkResult)
def link_visitor_session(
    session_id: UUID, body: LinkConsent,
    visitor_token: str = Header(alias="X-Visitor-Session-Token"),
    account: dict = Depends(require_candidate), db: Connection = Depends(get_db),
) -> dict:
    if body.consent is not True:
        from app.core.errors import AppError
        raise AppError(code="CONSENT_REQUIRED", message="Explicit consent is required.", status_code=422)
    return guest_link.link_session(db, session_id=session_id, visitor_token=visitor_token, user_id=account["id"])


@router.get("/candidates/me/conversations", response_model=ConversationList)
def list_conversations(account: dict = Depends(require_candidate), db: Connection = Depends(get_db)) -> dict:
    return guest_link.list_candidate_conversations(db, user_id=account["id"])


@router.get("/candidates/me/conversations/{conversation_id}", response_model=ConversationResponse)
def get_conversation(
    conversation_id: UUID, account: dict = Depends(require_candidate), db: Connection = Depends(get_db),
) -> dict:
    return guest_link.get_candidate_conversation(db, user_id=account["id"], conversation_id=conversation_id)


@router.post(
    "/candidates/me/conversations/{conversation_id}/messages",
    response_model=MessageExchange,
    status_code=201,
    summary="Continue an owned candidate conversation and receive a grounded reply",
    responses={
        **GROUNDED_MESSAGE_RESPONSES,
        401: {"model": ErrorResponse, "description": "Account Bearer token required or invalid"},
        403: {"model": ErrorResponse, "description": "Candidate role required"},
    },
)
def add_message(
    conversation_id: UUID, body: VisitorTextMessageCreate,
    credentials: HTTPAuthorizationCredentials | None = Depends(account_bearer),
    pool: ConnectionPool = Depends(get_pool),
    settings: Settings = Depends(get_settings),
) -> dict:
    def authenticate(db: Connection, lock: bool) -> int:
        return ensure_candidate(authenticate_account(credentials, db, settings, lock=lock))["id"]

    return conversations.send_message(
        pool, authenticate=authenticate, conversation_id=conversation_id,
        content=body.content, language=body.language, settings=settings,
    )
