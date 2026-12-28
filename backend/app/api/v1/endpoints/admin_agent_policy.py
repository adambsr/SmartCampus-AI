"""SA-67 configuration of registered agent tools and official document retrieval."""

from typing import Annotated

from fastapi import APIRouter, Depends, Path, Query
from psycopg import Connection

from app.api.v1.dependencies import private_response, require_admin
from app.core.config import get_settings
from app.core.errors import AppError
from app.db.session import get_db
from app.schemas.agent_policy import (
    AgentPolicyUpdate,
    AgentSourcePolicies,
    AgentSourcePolicy,
    AgentToolPolicies,
    AgentToolPolicy,
)
from app.schemas.error import ErrorResponse
from app.services import agent_policy, agent_security

router = APIRouter(
    prefix="/admin/agent-policy",
    dependencies=[Depends(require_admin), Depends(private_response)],
    responses={
        401: {"model": ErrorResponse, "description": "Account authentication required"},
        403: {"model": ErrorResponse, "description": "Administrator role required"},
        503: {"model": ErrorResponse, "description": "Agent policy unavailable"},
    },
)
Database = Annotated[Connection, Depends(get_db)]


def _tool_policy(name: str, enabled: bool) -> AgentToolPolicy:
    return AgentToolPolicy(
        name=name,
        enabled=enabled,
        deployment_enabled=agent_security.tool_deployment_enabled(name, get_settings()),
    )


@router.get("/tools", response_model=AgentToolPolicies)
def list_tool_policies(db: Database):
    disabled = agent_policy.disabled_tool_names(db)
    return AgentToolPolicies(items=[
        _tool_policy(name, name not in disabled) for name in sorted(agent_security.registered_tool_names())
    ])


@router.put("/tools/{tool_name}", response_model=AgentToolPolicy)
def update_tool_policy(tool_name: str, body: AgentPolicyUpdate, db: Database):
    if tool_name not in agent_security.registered_tool_names():
        raise AppError("TOOL_NOT_FOUND", "The requested agent tool does not exist.", 404)
    agent_policy.set_tool_enabled(db, tool_name, enabled=body.enabled)
    return _tool_policy(tool_name, body.enabled)


@router.get("/sources", response_model=AgentSourcePolicies)
def list_source_policies(
    db: Database,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
):
    return {"items": agent_policy.list_sources(db, limit=limit, offset=offset)}


@router.put("/sources/{document_id}", response_model=AgentSourcePolicy)
def update_source_policy(
    document_id: Annotated[int, Path(ge=1, le=2**63 - 1)],
    body: AgentPolicyUpdate,
    db: Database,
    admin: Annotated[dict, Depends(require_admin)],
):
    return agent_policy.set_source_enabled(db, document_id, enabled=body.enabled, actor_id=admin["id"])
