from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.grounded_answer import GroundedAnswerStatus, GroundedSource
from app.schemas.agent_actions import ProtectedActionView
from app.schemas.guided_actions import GuidedStep


VisitorLanguage = Literal["fr", "tn", "arabizi"]
ConversationChannel = Literal["text"]
MessageRole = Literal["user", "assistant", "system"]


class ConversationCreate(BaseModel):
    channel: ConversationChannel
    visitor_session_id: UUID | None = None
    language: VisitorLanguage | None = None


class VisitorTextMessageCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    content: str = Field(min_length=1)
    content_type: Literal["text"]
    language: VisitorLanguage | None = None


class GroundedMessageMetadata(BaseModel):
    status: GroundedAnswerStatus
    sources: list[GroundedSource]


class MessageResponse(BaseModel):
    id: UUID
    role: MessageRole
    content: str
    language: VisitorLanguage | None = None
    created_at: datetime
    grounding: GroundedMessageMetadata | None = None


class GroundedAssistantMessageResponse(MessageResponse):
    role: Literal["assistant"]
    grounding: GroundedMessageMetadata | None


class MessageExchange(BaseModel):
    user_message: MessageResponse
    assistant_message: GroundedAssistantMessageResponse


class ConversationResponse(BaseModel):
    id: UUID
    visitor_session_id: UUID
    channel: ConversationChannel
    status: Literal["active", "closed"]
    created_at: datetime
    messages: list[MessageResponse] = Field(default_factory=list)


class CandidateMessageResponse(MessageResponse):
    protected_action: ProtectedActionView | None = None
    guided_step: GuidedStep | None = None


class CandidateAssistantMessageResponse(GroundedAssistantMessageResponse):
    protected_action: ProtectedActionView | None = None
    guided_step: GuidedStep | None = None


class CandidateMessageExchange(MessageExchange):
    user_message: CandidateMessageResponse
    assistant_message: CandidateAssistantMessageResponse


class CandidateConversationResponse(ConversationResponse):
    messages: list[CandidateMessageResponse] = Field(default_factory=list)
    guided_actions_enabled: bool = False
