from typing import Literal

from pydantic import BaseModel, Field


GroundedAnswerStatus = Literal["answered", "insufficient_evidence", "clarification_needed"]


class GroundedSource(BaseModel):
    reference: int
    chunk_id: int
    document_id: int
    document_version: int
    title: str
    heading_path: str | None
    page_start: int | None
    page_end: int | None
    source_url: str | None


class GroundedAnswer(BaseModel):
    status: GroundedAnswerStatus
    answer: str
    sources: list[GroundedSource] = Field(default_factory=list)
