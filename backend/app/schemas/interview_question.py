"""SA-78 bank, scoring rubric and candidate-facing question contract."""

from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, computed_field, model_validator

Difficulty = Literal["beginner", "intermediate", "advanced"]
AnswerType = Literal["single_choice", "free_text"]
Code = Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9_]{0,63}$")]
ProgramCode = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
QuestionText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4000)]
ShortText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1000)]
VersionNumber = Annotated[int, Field(ge=1, le=2_147_483_647)]


class BankModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class QuestionOption(BankModel):
    id: Code
    text: ShortText


class SingleChoiceAnswer(BankModel):
    type: Literal["single_choice"]
    options: Annotated[list[QuestionOption], Field(min_length=2, max_length=10)]
    correct_option_id: Code

    @model_validator(mode="after")
    def validate_correct_option(self):
        option_ids = {option.id for option in self.options}
        if len(option_ids) != len(self.options):
            raise ValueError("Option identifiers must be unique.")
        if self.correct_option_id not in option_ids:
            raise ValueError("The correct option must be one of the listed options.")
        return self


class FreeTextAnswer(BankModel):
    type: Literal["free_text"]
    reference_answer: QuestionText


Answer = Annotated[SingleChoiceAnswer | FreeTextAnswer, Field(discriminator="type")]


class ScoringCriterion(BankModel):
    code: Code
    competency_code: Code
    description: ShortText
    max_points: Annotated[int, Field(strict=True, ge=1, le=100)]


class QuestionContent(BankModel):
    prompt: QuestionText
    difficulty: Difficulty
    answer: Answer
    criteria: Annotated[list[ScoringCriterion], Field(min_length=1, max_length=10)]

    @model_validator(mode="after")
    def validate_criteria(self):
        if len({criterion.code for criterion in self.criteria}) != len(self.criteria):
            raise ValueError("Criterion codes must be unique within a version.")
        if isinstance(self.answer, SingleChoiceAnswer) and len(self.criteria) != 1:
            raise ValueError("A single-choice question must have one scoring criterion.")
        return self


class QuestionCreate(QuestionContent):
    program_code: ProgramCode


class QuestionRevision(QuestionContent):
    base_version: Annotated[VersionNumber, Field(strict=True)]


class CandidateQuestion(BankModel):
    question_id: UUID
    version: VersionNumber
    prompt: QuestionText
    answer_type: AnswerType
    options: list[QuestionOption] | None = None


class QuestionVersion(QuestionContent):
    question_id: UUID
    program_code: ProgramCode
    version: VersionNumber
    created_at: datetime

    @computed_field
    @property
    def max_points(self) -> int:
        return sum(criterion.max_points for criterion in self.criteria)

    def for_candidate(self) -> CandidateQuestion:
        return CandidateQuestion(
            question_id=self.question_id,
            version=self.version,
            prompt=self.prompt,
            answer_type=self.answer.type,
            options=self.answer.options if isinstance(self.answer, SingleChoiceAnswer) else None,
        )


class QuestionList(BankModel):
    items: list[QuestionVersion]
