from typing import Any

from fastapi import Depends, Response
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from psycopg import Connection

from app.core.config import Settings, get_settings
from app.core.errors import AppError
from app.db.session import get_db
from app.services import accounts

account_bearer = HTTPBearer(
    auto_error=False,
    scheme_name="accountBearer",
    description="A 15-minute account access JWT; visitor JWTs are not accepted.",
)


def private_response(response: Response) -> None:
    response.headers["Cache-Control"] = "private, no-store"


def authenticate_account(
    credentials: HTTPAuthorizationCredentials | None,
    db: Connection,
    settings: Settings | None = None,
    *,
    lock: bool = False,
    write_lock: bool = False,
) -> dict[str, Any]:
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise AppError(code="AUTHENTICATION_REQUIRED", message="An account Bearer token is required.", status_code=401)
    settings = settings or get_settings()
    if write_lock:
        return accounts.authenticate_access(db, token=credentials.credentials, settings=settings, write_lock=True)
    if lock:
        return accounts.authenticate_access(db, token=credentials.credentials, settings=settings, lock=True)
    return accounts.authenticate_access(db, token=credentials.credentials, settings=settings)


def get_current_account(
    credentials: HTTPAuthorizationCredentials | None = Depends(account_bearer),
    db: Connection = Depends(get_db),
) -> dict[str, Any]:
    return authenticate_account(credentials, db)


def require_candidate(account: dict[str, Any] = Depends(get_current_account)) -> dict[str, Any]:
    return ensure_candidate(account)


def ensure_candidate(account: dict[str, Any]) -> dict[str, Any]:
    if account["role"] != "candidate":
        raise AppError(code="FORBIDDEN", message="Candidate access is required.", status_code=403)
    return account


def require_interviewer(account: dict[str, Any] = Depends(get_current_account)) -> dict[str, Any]:
    if account["role"] != "interviewer":
        raise AppError(code="FORBIDDEN", message="Interviewer access is required.", status_code=403)
    return account


def require_admin(account: dict[str, Any] = Depends(get_current_account)) -> dict[str, Any]:
    if account["role"] != "admin":
        raise AppError(code="FORBIDDEN", message="Administrator access is required.", status_code=403)
    return account
