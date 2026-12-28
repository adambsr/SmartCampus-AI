"""Server-owned authorization for predefined agent tools. No model-owned identity."""

import json
import logging
import re
from collections.abc import Callable, Collection
from contextlib import nullcontext
from dataclasses import dataclass
from typing import Any

from psycopg import Connection
from pydantic import BaseModel, ValidationError

from app.core.errors import AppError
from app.db.session import require_idle_connection
from app.schemas.agent_actions import ActorContext, ActionOutcome, ActionPreview, LockMode, PreparedAction
from app.schemas.agent_tools import ToolExecutionResult, ToolResult
from app.services import agent_policy, catalog_tools
from app.core.config import Settings, get_settings

logger = logging.getLogger(__name__)
Authenticate = Callable[[Connection, LockMode], ActorContext]


@dataclass(frozen=True)
class TurnContext:
    actor: ActorContext
    authenticate: Authenticate


@dataclass(frozen=True)
class ScopedReadTool:
    args_model: type[BaseModel]
    roles: frozenset[str]
    result_model: type[BaseModel]
    message: str
    # The handler must use the existing ownership-scoped service and return an explicit projection.
    handler: Callable[[Connection, ActorContext, BaseModel], BaseModel]


@dataclass(frozen=True)
class ProtectedTool:
    args_model: type[BaseModel]
    roles: frozenset[str]
    version: int
    # Preview validates ownership, locks relevant resources when requested, and reads state.
    preview: Callable[[Connection, ActorContext, BaseModel, bool], ActionPreview]
    execute: Callable[[Connection, ActorContext, BaseModel], ActionOutcome]


# SA-76 registers explicit business adapters here. The production registry is empty in SA-63.
SCOPED_TOOLS: dict[str, ScopedReadTool | ProtectedTool] = {}
SA76_TOOL_NAMES = frozenset({
    "list_my_applications", "get_pre_registration_options", "get_my_application",
    "list_available_appointment_slots", "list_my_appointments", "create_or_resume_draft",
    "update_application_draft", "submit_application", "reserve_appointment",
})


GUIDED_TOOL_NAMES = SA76_TOOL_NAMES | {"get_current_interview_question"}


def registered_tool_names() -> frozenset[str]:
    return catalog_tools.PUBLIC_TOOL_NAMES | frozenset(SCOPED_TOOLS)


def tool_deployment_enabled(name: str, settings: Settings) -> bool:
    if name in catalog_tools.PUBLIC_TOOL_NAMES:
        return settings.catalogue_tools_enabled
    return name not in GUIDED_TOOL_NAMES or settings.guided_actions_enabled


def enabled_tool_names(conn: Connection | None = None, *, lock: bool = False) -> frozenset[str]:
    """Apply deployment restrictions and the current administrative policy."""
    private = frozenset(SCOPED_TOOLS)
    if not get_settings().guided_actions_enabled:
        private -= GUIDED_TOOL_NAMES
    configured = agent_policy.disabled_tool_names(conn, lock=lock) if conn is not None else frozenset()
    return (catalog_tools.PUBLIC_TOOL_NAMES | private) - configured


def audit(event: str, actor: ActorContext | None, name: str, code: str = "", action_id: Any = None) -> None:
    safe_name = name if name in catalog_tools.PUBLIC_TOOL_NAMES or name in SCOPED_TOOLS else "unknown"
    safe_code = code if re.fullmatch(r"[A-Z0-9_]{0,64}", code) else "ERROR"
    request_id = actor.request_id if actor and re.fullmatch(r"[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}", actor.request_id) else None
    logger.info("Agent action event=%s tool=%s code=%s actor=%s conversation=%s action=%s request_id=%s",
                event, safe_name, safe_code, actor.owner_id if actor else None,
                actor.conversation_id if actor else None, action_id, request_id)


def _denied(call_id: str, name: str, code: str = "TOOL_DENIED") -> ToolExecutionResult:
    return ToolExecutionResult(call_id=call_id, tool_name=name, status="denied", error_code=code,
                               message="Cet outil est indisponible.")


def _invalid(call_id: str, name: str, code: str = "INVALID_ARGUMENTS") -> ToolExecutionResult:
    return ToolExecutionResult(call_id=call_id, tool_name=name, status="error", error_code=code,
                               message="Arguments invalides ou appel répété.")


def check_context(conn: Connection, context: TurnContext, *, write: bool = False) -> ActorContext:
    from app.services.conversations import ensure_active_conversation

    actor = context.authenticate(conn, "write" if write else "read")
    if actor != context.actor:
        raise AppError("ACTOR_CHANGED", "The authenticated actor has changed.", 403)
    ensure_active_conversation(conn, conversation_id=actor.conversation_id, owner_id=actor.owner_id, lock=write)
    return actor


def _scoped_args(tool: ScopedReadTool | ProtectedTool, arguments: dict) -> BaseModel:
    if tool.args_model.model_config.get("extra") != "forbid":
        raise AppError("TOOL_CONFIGURATION_INVALID", "The tool is unavailable.", 503)
    return tool.args_model.model_validate_json(json.dumps(arguments), strict=True)


def protected_spec(conn: Connection, actor: ActorContext, name: str, version: int) -> ProtectedTool:
    tool = SCOPED_TOOLS.get(name)
    if (not isinstance(tool, ProtectedTool) or name in catalog_tools.PUBLIC_TOOL_NAMES
            or actor.role != "candidate" or actor.role not in tool.roles
            or name not in enabled_tool_names(conn, lock=True)):
        raise AppError("TOOL_DENIED", "The protected action is unavailable.", 403)
    if tool.version != version:
        raise AppError("ACTION_STATE_CHANGED", "The action contract has changed. Request a new proposal.", 409)
    return tool


def revalidate(conn: Connection, actor: ActorContext, name: str, version: int,
               arguments: dict, expected: ActionPreview) -> tuple[ProtectedTool, BaseModel]:
    tool = protected_spec(conn, actor, name, version)
    try:
        args = _scoped_args(tool, arguments)
    except (ValidationError, TypeError, ValueError):
        raise AppError("ACTION_STATE_CHANGED", "The action is no longer valid. Request a new proposal.", 409) from None
    current = tool.preview(conn, actor, args, True)
    if current != expected:
        raise AppError("ACTION_STATE_CHANGED", "The action details have changed. Request a new proposal.", 409)
    if protected_spec(conn, actor, name, version) is not tool:
        raise AppError("ACTION_STATE_CHANGED", "The action contract has changed. Request a new proposal.", 409)
    return tool, args


def dispatch(conn: Connection, context: TurnContext | None, name: str, arguments: dict,
             call_id: str, allowed: Collection[str], seen: set[tuple[str, str]]) -> ToolExecutionResult | PreparedAction:
    """One invocation, one short transaction. Protected handlers only prepare here."""
    public = catalog_tools.TOOLS.get(name) if name in catalog_tools.PUBLIC_TOOL_NAMES else None
    scoped = SCOPED_TOOLS.get(name) if public is None else None
    actor = context.actor if context else None
    if name not in allowed or name not in enabled_tool_names() or (public is None and scoped is None):
        audit("denied", actor, name, "TOOL_DENIED")
        return _denied(call_id, name)
    if scoped is not None and (actor is None or actor.role not in scoped.roles or
                               isinstance(scoped, ProtectedTool) and actor.role != "candidate"):
        audit("denied", actor, name, "TOOL_DENIED")
        return _denied(call_id, name)
    try:
        args = public.args_model.model_validate(arguments) if public else _scoped_args(scoped, arguments)
    except (ValidationError, TypeError, ValueError):
        audit("denied", actor, name, "INVALID_ARGUMENTS")
        return _invalid(call_id, name)
    normalized = args.model_dump(mode="json", exclude_unset=scoped is not None)
    if public and "program_code" in normalized:
        normalized["program_code"] = normalized["program_code"].upper()
        args = public.args_model.model_validate(normalized)
    key = (name, json.dumps(normalized, sort_keys=True, separators=(",", ":")))
    if key in seen:
        audit("denied", actor, name, "DUPLICATE_TOOL_CALL")
        return _invalid(call_id, name, "DUPLICATE_TOOL_CALL")
    seen.add(key)
    require_idle_connection(conn)
    try:
        with conn.transaction() if conn is not None else nullcontext():
            if context is not None:
                actor = check_context(conn, context, write=isinstance(scoped, ProtectedTool))
            if name not in enabled_tool_names(conn, lock=isinstance(scoped, ProtectedTool)):
                audit("denied", actor, name, "TOOL_DENIED")
                return _denied(call_id, name)
            if public is not None:
                result = catalog_tools.run_validated_tool(conn, name, args)
            elif isinstance(scoped, ProtectedTool):
                preview = scoped.preview(conn, actor, args, True)
                prepared = PreparedAction(actor, name, scoped.version, normalized, preview)
                audit("allowed", actor, name)
                return prepared
            else:
                projection = scoped.handler(conn, actor, args)
                if (scoped.result_model.model_config.get("extra") != "forbid"
                        or not isinstance(projection, scoped.result_model)):
                    raise AppError("TOOL_CONFIGURATION_INVALID", "The tool result is unavailable.", 503)
                safe_data = scoped.result_model.model_validate(projection.model_dump()).model_dump(mode="json")
                result = ToolResult(tool=name, status="ok", message=scoped.message, data=safe_data)
    except AppError as error:
        if scoped is None:
            raise
        audit("denied", actor, name, error.code)
        if error.status_code >= 500:
            raise AppError("TOOL_EXECUTION_FAILED", "The operation could not be completed.", error.status_code) from None
        return _denied(call_id, name) if error.status_code in (401, 403, 404) else _invalid(call_id, name)
    except Exception:
        if scoped is None:
            raise
        audit("failed", actor, name, "TOOL_EXECUTION_FAILED")
        raise AppError("TOOL_EXECUTION_FAILED", "The operation could not be completed.", 500) from None
    audit("allowed", actor, name)
    return ToolExecutionResult(call_id=call_id, tool_name=name, **result.model_dump(exclude={"tool"}))


# Static, server-owned adapters. The rollout switch restricts availability, not registration.
from app.services.guided_actions import BUSINESS_TOOLS  # noqa: E402
SCOPED_TOOLS.update(BUSINESS_TOOLS)
