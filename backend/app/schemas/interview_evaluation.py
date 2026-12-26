"""SA-80 staff reports and candidate-safe assessment projections."""

from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from app.schemas.interview import InterviewAnswer
from app.schemas.interview_question import Code

EvaluationStatus = Literal["pending", "running", "completed", "failed"]
AnswerAssessment = Literal[
    "correct", "incorrect", "partially_correct", "incomplete", "irrelevant", "missing", "unassessable",
]
CriterionAssessment = Literal["met", "partially_met", "not_met", "unassessable"]
ShortExplanation = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1200)]


class EvaluationModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Evidence(EvaluationModel):
    turn_id: UUID
    quote: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1000)]


class CriterionResult(EvaluationModel):
    code: Code
    competency_code: Code
    description: str
    score: int | None
    max_points: int = Field(ge=1, le=100)
    assessment: CriterionAssessment
    explanation: ShortExplanation
    evidence: list[Evidence]

    @model_validator(mode="after")
    def score_matches_assessment(self):
        if self.assessment == "unassessable":
            if self.score is not None:
                raise ValueError("Unassessable criteria must not have a score.")
        elif self.score is None or not 0 <= self.score <= self.max_points:
            raise ValueError("Criterion score must be within its maximum.")
        return self


class QuestionResult(EvaluationModel):
    turn_id: UUID
    sequence: int = Field(ge=1)
    question_id: UUID
    question_version: int = Field(ge=1)
    prompt: str
    answer_type: Literal["single_choice", "free_text"]
    candidate_answer: InterviewAnswer | None
    reference_answer: str | None = None
    correct_option_id: Code | None = None
    answer_assessment: AnswerAssessment
    status: Literal["assessed", "unassessable"]
    earned_points: int | None
    max_points: int = Field(ge=1)
    feedback: ShortExplanation
    criteria: list[CriterionResult]

    @model_validator(mode="after")
    def validate_points_and_versioned_content(self):
        if self.answer_assessment == "missing" and self.candidate_answer is not None:
            raise ValueError("A missing answer cannot have answer content.")
        expected_max = sum(item.max_points for item in self.criteria)
        if self.max_points != expected_max:
            raise ValueError("Question maximum must equal its criterion maxima.")
        scores = [item.score for item in self.criteria]
        if self.status == "unassessable" or any(score is None for score in scores):
            if self.earned_points is not None:
                raise ValueError("An unassessable question must not have a total score.")
        elif self.earned_points != sum(score for score in scores if score is not None):
            raise ValueError("Question score must equal its criterion scores.")
        if self.answer_type == "free_text" and self.correct_option_id is not None:
            raise ValueError("Free-text questions cannot have an answer key option.")
        return self


class SummaryFinding(EvaluationModel):
    text: ShortExplanation
    evidence: list[Evidence] = Field(min_length=1)


class EvaluationSummary(EvaluationModel):
    level_summary: ShortExplanation
    strengths: list[SummaryFinding]
    difficulties: list[SummaryFinding]
    motivation_observations: list[SummaryFinding]
    support_suggestions: list[SummaryFinding]


class InterviewEvaluationReport(EvaluationModel):
    attempt_id: UUID
    application_id: int = Field(gt=0)
    generation: int = Field(ge=1)
    question_results: list[QuestionResult] = Field(min_length=1)
    summary: EvaluationSummary

    @model_validator(mode="after")
    def results_are_ordered_and_unique(self):
        if [result.sequence for result in self.question_results] != list(range(1, len(self.question_results) + 1)):
            raise ValueError("Question results must preserve interview order.")
        if len({result.turn_id for result in self.question_results}) != len(self.question_results):
            raise ValueError("Question result turns must be unique.")
        return self


class StaffEvaluation(EvaluationModel):
    evaluation_id: UUID
    attempt_id: UUID
    application_id: int = Field(gt=0)
    candidate_id: int = Field(gt=0)
    candidate_name: str
    institution_code: str
    generation: int = Field(ge=1)
    status: EvaluationStatus
    requested_at: datetime
    started_at: datetime | None
    completed_at: datetime | None
    requested_by: int = Field(gt=0)
    evaluator: Literal["ollama"]
    model: str
    evaluator_version: str
    failure_code: str | None = None
    reviewed_by: int | None = None
    reviewed_at: datetime | None = None
    report: InterviewEvaluationReport | None = None


class StaffEvaluationListItem(EvaluationModel):
    evaluation_id: UUID
    attempt_id: UUID
    application_id: int = Field(gt=0)
    candidate_id: int = Field(gt=0)
    candidate_name: str
    institution_code: str
    generation: int = Field(ge=1)
    status: EvaluationStatus
    requested_at: datetime
    completed_at: datetime | None
    reviewed_by: int | None = None
    reviewed_at: datetime | None = None


class CandidateQuestionResult(EvaluationModel):
    sequence: int = Field(ge=1)
    earned_points: int | None
    max_points: int = Field(ge=1)
    status: Literal["assessed", "unassessable"]
    feedback: ShortExplanation


class CandidateInterviewEvaluation(EvaluationModel):
    evaluation_id: UUID
    attempt_id: UUID
    application_id: int = Field(gt=0)
    generation: int = Field(ge=1)
    completed_at: datetime
    question_results: list[CandidateQuestionResult]
    level_summary: ShortExplanation
    strengths: list[ShortExplanation]
    difficulties: list[ShortExplanation]
    motivation_observations: list[ShortExplanation]
    support_suggestions: list[ShortExplanation]


class CriterionModelResult(EvaluationModel):
    code: Code
    score: int = Field(ge=0, le=100)
    assessment: Literal["met", "partially_met", "not_met", "unassessable"]
    explanation: ShortExplanation
    evidence: list[Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1000)]]


class FreeTextModelResult(EvaluationModel):
    answer_assessment: Literal["correct", "incorrect", "partially_correct", "incomplete", "irrelevant", "unassessable"]
    feedback: ShortExplanation
    criteria: list[CriterionModelResult]


class SummaryModelResult(EvaluationModel):
    level_summary: ShortExplanation
    strengths: list[SummaryFinding]
    difficulties: list[SummaryFinding]
    motivation_observations: list[SummaryFinding]
    support_suggestions: list[SummaryFinding]


class EvaluationRequest(EvaluationModel):
    pass


class EvaluationList(EvaluationModel):
    items: list[StaffEvaluationListItem]
    total: int = Field(ge=0)
