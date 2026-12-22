"""Private confirmation state and the small public action receipt contract."""

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field
from app.schemas.account import ApplicationStatus


ActionStatus = Literal["pending", "executed", "cancelled", "expired", "failed"]
ActorRole = Literal["visitor", "candidate", "interviewer", "admin"]
LockMode = Literal["none", "read", "write"]


@dataclass(frozen=True)
class ActorContext:
    role: ActorRole
    owner_id: int | UUID
    session_id: UUID
    conversation_id: UUID
    request_id: str = ""

    @property
    def account(self) -> dict:
        return {"id": self.owner_id, "role": self.role}


@dataclass(frozen=True)
class ActionPreview:
    recap: str
    expected_state: dict[str, Any] = field(repr=False)


@dataclass(frozen=True)
class PreparedAction:
    actor: ActorContext
    tool_name: str
    tool_version: int
    arguments: dict[str, Any] = field(repr=False)
    preview: ActionPreview = field(repr=False)


class ActionDecision(BaseModel):
    model_config = ConfigDict(extra="forbid")
    decision: Literal["confirm", "cancel"]


class ActionOutcome(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    code: str = Field(pattern=r"^[A-Z][A-Z0-9_]{0,63}$")
    resource_kind: Literal["application", "appointment", "equivalence_request"]
    resource_id: int = Field(gt=0)
    effect: Literal["created", "updated", "existing"] | None = None
    application_status: ApplicationStatus | None = None
    appointment_confirmed_at: str | None = None


class ProtectedActionView(BaseModel):
    id: UUID
    tool_name: str
    status: ActionStatus
    expires_at: datetime
    recap: str
    can_decide: bool
    outcome_code: str | None = None
    outcome: ActionOutcome | None = None
