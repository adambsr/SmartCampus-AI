from datetime import datetime
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Request, Response
from fastapi.security import HTTPAuthorizationCredentials
from psycopg import Connection
from psycopg_pool import ConnectionPool
from pydantic import BaseModel, Field

from app.api.v1.dependencies import account_bearer, authenticate_account, ensure_candidate, private_response, require_candidate
from app.core.config import Settings, get_settings
from app.core.openapi import ACTION_DECISION_RESPONSES, ERROR_RESPONSES, GROUNDED_MESSAGE_RESPONSES
from app.db.session import get_db, get_pool, require_idle_connection
from app.schemas.agent_actions import ActionDecision, ActorContext, LockMode
from app.schemas.guided_actions import ActionProposal
from app.schemas.conversation import CandidateConversationResponse, CandidateMessageExchange, VisitorTextMessageCreate
from app.schemas.error import ErrorResponse
from app.services import agent_actions, conversations, guest_link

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
    credentials: HTTPAuthorizationCredentials | None = Depends(account_bearer),
    pool: ConnectionPool = Depends(get_pool),
) -> dict:
    if body.consent is not True:
        from app.core.errors import AppError
        raise AppError(code="CONSENT_REQUIRED", message="Explicit consent is required.", status_code=422)
    with pool.connection() as db:
        require_idle_connection(db)
        with db.transaction():
            account = ensure_candidate(authenticate_account(credentials, db, write_lock=True))
            return guest_link.link_session(db, session_id=session_id, visitor_token=visitor_token, user_id=account["id"])


@router.get("/candidates/me/conversations", response_model=ConversationList)
def list_conversations(account: dict = Depends(require_candidate), db: Connection = Depends(get_db)) -> dict:
    return guest_link.list_candidate_conversations(db, user_id=account["id"])


@router.get("/candidates/me/conversations/{conversation_id}", response_model=CandidateConversationResponse)
def get_conversation(
    conversation_id: UUID, response: Response,
    credentials: HTTPAuthorizationCredentials | None = Depends(account_bearer),
    pool: ConnectionPool = Depends(get_pool),
    settings: Settings = Depends(get_settings),
) -> dict:
    private_response(response)
    with pool.connection() as db:
        require_idle_connection(db)
        with db.transaction():
            account = ensure_candidate(authenticate_account(credentials, db, lock=True))
            result = guest_link.get_candidate_conversation(db, user_id=account["id"], conversation_id=conversation_id)
            result["guided_actions_enabled"] = settings.guided_actions_enabled
            actor = ActorContext("candidate", account["id"], account["session_id"], conversation_id)
            metadata = agent_actions.message_metadata(db, actor, active=result["status"] == "active")
            for message in result["messages"]:
                if message["id"] in metadata:
                    message["protected_action"] = metadata[message["id"]]
            return result


def _candidate_authenticate(credentials, settings: Settings, conversation_id: UUID, request_id: str):
    def authenticate(db: Connection, lock: LockMode) -> ActorContext:
        account = ensure_candidate(authenticate_account(credentials, db, settings, lock=lock == "read",
                                                          write_lock=lock == "write"))
        return ActorContext("candidate", account["id"], account["session_id"], conversation_id, request_id)
    return authenticate


@router.post(
    "/candidates/me/conversations/{conversation_id}/messages",
    response_model=CandidateMessageExchange,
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
    request: Request, response: Response,
    credentials: HTTPAuthorizationCredentials | None = Depends(account_bearer),
    pool: ConnectionPool = Depends(get_pool),
    settings: Settings = Depends(get_settings),
) -> dict:
    private_response(response)
    return conversations.send_message(
        pool, authenticate=_candidate_authenticate(credentials, settings, conversation_id, request.state.request_id), conversation_id=conversation_id,
        content=body.content, language=body.language, settings=settings,
    )


@router.post("/candidates/me/conversations/{conversation_id}/actions/{confirmation_id}/decision",
             response_model=CandidateMessageExchange, status_code=201,
             responses=ACTION_DECISION_RESPONSES)
def decide_action(conversation_id: UUID, confirmation_id: UUID, body: ActionDecision,
                  request: Request, response: Response,
                  credentials: HTTPAuthorizationCredentials | None = Depends(account_bearer),
                  pool: ConnectionPool = Depends(get_pool), settings: Settings = Depends(get_settings)) -> dict:
    private_response(response)
    return agent_actions.decide(pool, _candidate_authenticate(credentials, settings, conversation_id, request.state.request_id),
                                confirmation_id, body.decision)


@router.post("/candidates/me/conversations/{conversation_id}/actions/proposals",
             response_model=CandidateMessageExchange, status_code=201,
             responses=ACTION_DECISION_RESPONSES)
def propose_action(conversation_id: UUID, body: ActionProposal,
                   request: Request, response: Response,
                   credentials: HTTPAuthorizationCredentials | None = Depends(account_bearer),
                   pool: ConnectionPool = Depends(get_pool), settings: Settings = Depends(get_settings)) -> dict:
    private_response(response)
    if not settings.guided_actions_enabled:
        from app.core.errors import AppError

        raise AppError("TOOL_DENIED", "Guided actions are unavailable.", 403)
    return agent_actions.propose(
        pool, _candidate_authenticate(credentials, settings, conversation_id, request.state.request_id),
        conversation_id, body,
    )
