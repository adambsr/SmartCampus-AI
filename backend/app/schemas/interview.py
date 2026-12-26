"""Candidate-safe SA-79 interview contracts."""

from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from app.schemas.interview_question import CandidateQuestion, Code


class InterviewModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class SingleChoiceSubmission(InterviewModel):
    type: Literal["single_choice"]
    option_id: Code


InterviewText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=10000)]


class FreeTextSubmission(InterviewModel):
    type: Literal["free_text"]
    text: InterviewText


InterviewAnswer = Annotated[SingleChoiceSubmission | FreeTextSubmission, Field(discriminator="type")]


class InterviewAnswerRequest(InterviewModel):
    # JSON clients necessarily send UUIDs as strings; keep the rest of the payload strict.
    turn_id: UUID = Field(strict=False)
    answer: InterviewAnswer


class InterviewTurn(InterviewModel):
    id: UUID
    sequence: int = Field(ge=1)
    question: CandidateQuestion


class InterviewState(InterviewModel):
    attempt_id: UUID
    application_id: int = Field(gt=0)
    status: Literal["in_progress", "completed"]
    answered_count: int = Field(ge=0)
    total_questions: int = Field(ge=1)
    current_turn_id: UUID | None
    current_turn_number: int | None = Field(default=None, ge=1)
    current_question: CandidateQuestion | None

