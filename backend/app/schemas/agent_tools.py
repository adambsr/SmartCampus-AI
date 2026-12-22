"""SA-65/66 agent tools: argument and result schemas.

Read-only catalogue and orientation tools that the SA-62 tool loop can register as they
are. Each tool takes one Pydantic argument model (its JSON schema is what the model sees)
and returns a ``ToolResult``. The result envelope follows the SA-61 proposal: ``status``,
``data``, ``sources``, plus a short French ``message`` and, when the profile is
incomplete, the ``questions`` to ask the candidate.
"""
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

ToolStatus = Literal["ok", "clarification_needed", "insufficient_evidence", "error"]
ProgramLevel = Literal["prepa", "licence", "ingenieur", "mastere", "mba", "architecture"]
BackgroundKind = Literal["bac_section", "prepa_track", "licence_specialty", "diploma"]
InstitutionCode = Literal["IIT", "ISB"]


class _Args(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class ToolSource(BaseModel):
    """Where a fact comes from: the institutional catalogue, with its official page when known."""

    kind: Literal["catalogue"] = "catalogue"
    label: str
    program_code: str | None = None
    url: str | None = None


class ToolResult(BaseModel):
    tool: str
    status: ToolStatus
    message: str = Field(description="Short French sentence the agent can rely on.")
    data: Any = None
    sources: list[ToolSource] = Field(default_factory=list)
    questions: list[str] = Field(default_factory=list, description="French questions when clarification is needed.")
    error_code: str | None = None


class ToolExecutionResult(BaseModel):
    call_id: str
    tool_name: str
    status: Literal["ok", "clarification_needed", "insufficient_evidence", "denied", "error"]
    message: str
    data: Any = None
    questions: list[str] = Field(default_factory=list)
    sources: list[ToolSource] = Field(default_factory=list)
    error_code: str | None = None


# SA-65 · catalogue consultation ---------------------------------------------------------

class SearchProgramsArgs(_Args):
    """Find programmes by institution, level, field or free text."""

    institution: InstitutionCode | None = None
    level: ProgramLevel | None = None
    field: str | None = Field(default=None, max_length=80, description="e.g. Informatique, Finance")
    query: str | None = Field(default=None, max_length=120, description="Words from the name or description")
    limit: int = Field(default=10, ge=1, le=20)


class ProgramCodeArgs(_Args):
    program_code: str = Field(min_length=2, max_length=40, pattern=r"^[A-Za-z0-9-]+$", examples=["IIT-ING-GI"])


class EligibilityArgs(ProgramCodeArgs):
    background_kind: BackgroundKind
    value: str = Field(min_length=1, max_length=120, examples=["Math", "MP", "Informatique de gestion"])


class TariffArgs(ProgramCodeArgs):
    academic_year: str | None = Field(default=None, pattern=r"^\d{4}-\d{4}$")


# SA-66 · personalised orientation -------------------------------------------------------

CurrentLevel = Literal["terminale", "bac", "prepa", "licence", "master", "autre"]


class CandidateProfile(_Args):
    """What the candidate told the agent. Unknown values stay null; never guessed."""

    current_level: CurrentLevel | None = Field(
        default=None,
        description="terminale (bac in progress), bac (bac obtained), prepa (2 years of prépa done), "
                    "licence, master, autre")
    bac_section: str | None = Field(default=None, max_length=80, examples=["Math", "Sciences", "Economie et Gestion"])
    bac_average: float | None = Field(default=None, ge=0, le=20)
    prepa_track: str | None = Field(default=None, max_length=20, examples=["MP", "PC", "PT"])
    licence_specialty: str | None = Field(default=None, max_length=120, examples=["Informatique de gestion"])
    field_of_interest: str | None = Field(default=None, max_length=200, examples=["informatique, intelligence artificielle"])
    goals: str | None = Field(default=None, max_length=500, examples=["devenir ingénieur en développement logiciel"])
    institution: InstitutionCode | None = None
    student_category: Literal["national", "international"] | None = None


class RecommendArgs(_Args):
    profile: CandidateProfile
    max_results: int = Field(default=5, ge=1, le=10)
