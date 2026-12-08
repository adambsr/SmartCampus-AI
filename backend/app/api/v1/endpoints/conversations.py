from uuid import UUID

from fastapi import APIRouter, Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from psycopg import Connection
from psycopg_pool import ConnectionPool

from app.core.config import Settings, get_settings
from app.core.errors import AppError
from app.core.openapi import ERROR_RESPONSES
from app.db.session import get_db, get_pool
from app.schemas.conversation import (
    ConversationCreate,
    ConversationResponse,
    MessageExchange,
    VisitorTextMessageCreate,
)
from app.schemas.error import ErrorResponse
from app.services import conversations as service
from app.services import visitor_sessions
from app.services.chat_model import ChatModel, get_chat_model, get_system_prompt
from app.services.conversation_context import build_chat_messages


router = APIRouter(responses=ERROR_RESPONSES)
bearer = HTTPBearer(
    auto_error=False,
    scheme_name="visitorBearer",
    description="A visitor-session JWT; account JWTs are not accepted.",
)
AUTH_RESPONSES = {
    401: {"model": ErrorResponse, "description": "Visitor Bearer token required or invalid"},
    403: {"model": ErrorResponse, "description": "Visitor session ownership mismatch"},
    410: {"model": ErrorResponse, "description": "Visitor session expired"},
}


def _authenticated_session(
    credentials: HTTPAuthorizationCredentials | None,
    db: Connection,
) -> dict:
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise AppError(
            code="AUTHENTICATION_REQUIRED",
            message="A visitor session Bearer token is required.",
            status_code=401,
        )
    return visitor_sessions.get_visitor_session_from_token(
        db, token=credentials.credentials
    )


@router.post(
    "/conversations",
    response_model=ConversationResponse,
    status_code=201,
    summary="Create a text conversation for the authenticated visitor",
    responses={**AUTH_RESPONSES, 422: ERROR_RESPONSES[422]},
)
def create_conversation(
    body: ConversationCreate,
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer),
    db: Connection = Depends(get_db),
) -> dict:
    with db.transaction():
        session = _authenticated_session(credentials, db)
        session_id = session["id"]
        if body.visitor_session_id is not None and body.visitor_session_id != session_id:
            raise AppError(
                code="VISITOR_SESSION_OWNERSHIP_MISMATCH",
                message="The request session ID does not match the Bearer token.",
                status_code=403,
            )
        return service.create_conversation(
            db, visitor_session_id=session_id, channel=body.channel, language=body.language,
        )


@router.get(
    "/conversations/{conversation_id}",
    response_model=ConversationResponse,
    summary="Retrieve an owned conversation and its messages",
    responses={**AUTH_RESPONSES, 404: ERROR_RESPONSES[404]},
)
def get_conversation(
    conversation_id: UUID,
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer),
    db: Connection = Depends(get_db),
) -> dict:
    with db.transaction():
        session = _authenticated_session(credentials, db)
        return service.get_conversation(
            db, conversation_id=conversation_id, visitor_session_id=session["id"]
        )


@router.post(
    "/conversations/{conversation_id}/messages",
    response_model=MessageExchange,
    status_code=201,
    summary="Send a visitor message and receive an assistant reply",
    description=(
        "Generates a reply using recent conversation history and stores both messages on success."
    ),
    responses={
        **AUTH_RESPONSES,
        404: ERROR_RESPONSES[404],
        409: {"model": ErrorResponse, "description": "Conversation closed or changed during generation"},
        422: ERROR_RESPONSES[422],
        502: {"model": ErrorResponse, "description": "Invalid assistant response"},
        503: {"model": ErrorResponse, "description": "Assistant unavailable"},
        504: {"model": ErrorResponse, "description": "Assistant timed out"},
    },
)
def create_message(
    conversation_id: UUID,
    body: VisitorTextMessageCreate,
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer),
    pool: ConnectionPool = Depends(get_pool),
    model: ChatModel = Depends(get_chat_model),
    settings: Settings = Depends(get_settings),
) -> dict:
    with pool.connection() as db, db.transaction():
        session = _authenticated_session(credentials, db)
        service.ensure_active_conversation(
            db, conversation_id=conversation_id, visitor_session_id=session["id"],
        )
        history = service.recent_messages(
            db, conversation_id=conversation_id, limit=max(1, settings.llm_history_turns * 2),
        )

    messages = build_chat_messages(
        system_prompt=get_system_prompt(), content=body.content,
        history=reversed(history), settings=settings,
    )
    reply = model.generate(messages)

    with pool.connection() as db, db.transaction():
        session = _authenticated_session(credentials, db)
        return service.save_exchange(
            db, conversation_id=conversation_id, visitor_session_id=session["id"],
            content=body.content, language=body.language, reply=reply,
            expected_latest_message=history[0]["id"] if history else None,
        )
