from datetime import date
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, HttpUrl, model_validator


class Strict(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)


class Lifecycle(Strict):
    publication_status: Literal['draft', 'published', 'withdrawn'] = 'draft'
    valid_from: date | None = None
    valid_until: date | None = None

    @model_validator(mode='after')
    def dates(self):
        if self.valid_from and self.valid_until and self.valid_until < self.valid_from:
            raise ValueError('La fin de validité précède son début.')
        return self


class ProgramFields(Lifecycle):
    name: str = Field(min_length=2, max_length=300)
    level: Literal['prepa', 'licence', 'ingenieur', 'mastere', 'mba', 'architecture']
    program_type: str | None = Field(default=None, max_length=120)
    field: str | None = Field(default=None, max_length=120)
    duration_years: int | None = Field(default=None, ge=1, le=7)
    credits: int | None = Field(default=None, ge=0, le=1000)
    teaching_language: str = Field(default='fr', pattern=r'^[a-z]{2,10}$')
    start_month: int | None = Field(default=None, ge=1, le=12)
    description: str | None = Field(default=None, max_length=10000)
    career_outcomes: list[str] = Field(default_factory=list, max_length=100)
    key_modules: list[str] = Field(default_factory=list, max_length=200)
    labels: list[str] = Field(default_factory=list, max_length=100)
    source_url: HttpUrl | None = None


class ProgramCreate(ProgramFields):
    code: str = Field(pattern=r'^[A-Z0-9-]{2,40}$')
    institution: Literal['IIT', 'ISB']


class ProgramEdit(ProgramFields):
    expected_revision: int = Field(ge=1)


class Background(Strict):
    kind: Literal['bac_section', 'prepa_track', 'licence_specialty', 'diploma']
    value: str = Field(min_length=1, max_length=120)


class AdmissionEdit(Lifecycle):
    expected_revision: int = Field(ge=1)
    entry_level: Literal['bac', 'bac+2', 'licence', 'master']
    min_average: Decimal | None = Field(default=None, ge=0, le=20, max_digits=4, decimal_places=2)
    selection_steps: list[str] = Field(default_factory=list, max_length=50)
    required_documents: list[str] = Field(default_factory=list, max_length=100)
    language_requirement: str | None = Field(default=None, max_length=500)
    notes: str | None = Field(default=None, max_length=5000)
    source_url: HttpUrl | None = None
    accepted_backgrounds: list[Background] = Field(default_factory=list, max_length=300)


class SpecializationEdit(Strict):
    expected_revision: int = Field(ge=1)
    id: int | None = Field(default=None, ge=1)
    name: str = Field(min_length=2, max_length=300)
    description: str | None = Field(default=None, max_length=5000)


class PathwayEdit(Strict):
    expected_revision: int = Field(ge=1)
    to_program_code: str = Field(pattern=r'^[A-Z0-9-]{2,40}$')
    condition: str | None = Field(default=None, max_length=2000)


class TariffEdit(Lifecycle):
    expected_revision: int = Field(ge=1)
    academic_year: str = Field(pattern=r'^\d{4}-\d{4}$')
    student_category: Literal['national', 'international']
    amount: Decimal = Field(ge=0, max_digits=10, decimal_places=2)
    currency: str = Field(pattern=r'^[A-Z]{3}$')
    period: Literal['month', 'year', 'total']
    installments: int | None = Field(default=None, ge=1, le=100)
    is_confirmed: bool = False
    notes: str | None = Field(default=None, max_length=5000)
    source_url: HttpUrl | None = None


class FeeRuleEdit(Lifecycle):
    expected_revision: int | None = Field(default=None, ge=1)
    rule: str = Field(min_length=3, max_length=5000)
    percent: Decimal | None = Field(default=None, ge=0, le=100, max_digits=5, decimal_places=2)
    source_url: HttpUrl | None = None


class CampaignEdit(Strict):
    expected_revision: int | None = Field(default=None, ge=1)
    source_url: HttpUrl | None = None
    academic_year: str = Field(pattern=r'^\d{4}-\d{4}$')
    opens_at: date | None = None
    closes_at: date | None = None
    status: Literal['planned', 'open', 'closed'] = 'planned'

    @model_validator(mode='after')
    def dates(self):
        if int(self.academic_year[5:]) != int(self.academic_year[:4]) + 1:
            raise ValueError('Années universitaires non consécutives.')
        if self.opens_at and self.closes_at and self.closes_at < self.opens_at:
            raise ValueError('La clôture précède l’ouverture.')
        return self
