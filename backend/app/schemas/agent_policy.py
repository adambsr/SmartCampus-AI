"""SA-67 administrator policy request and response models."""

from pydantic import BaseModel, ConfigDict, StrictBool


class AgentPolicyUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    enabled: StrictBool


class AgentToolPolicy(BaseModel):
    name: str
    enabled: bool
    deployment_enabled: bool


class AgentToolPolicies(BaseModel):
    items: list[AgentToolPolicy]


class AgentSourcePolicy(BaseModel):
    document_id: int
    title: str
    published: bool
    enabled: bool


class AgentSourcePolicies(BaseModel):
    items: list[AgentSourcePolicy]
