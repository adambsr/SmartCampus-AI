from datetime import date
from decimal import Decimal
from typing import Literal

from pydantic import Field, HttpUrl, model_validator
from app.schemas.catalogue_admin import Lifecycle, Strict

Money = Decimal


class Installment(Strict):
    number: int = Field(ge=1, le=100)
    amount: Money = Field(ge=0, max_digits=14, decimal_places=3)
    due_date: date | None = None
    due_event: str | None = Field(default=None, max_length=500)
    due_raw: str | None = Field(default=None, max_length=500)
    note: str | None = Field(default=None, max_length=2000)

    @model_validator(mode='after')
    def deadline(self):
        if self.due_date and self.due_event:
            raise ValueError('Une échéance est une date ou un événement.')
        return self


class PaymentPlan(Strict):
    name: str = Field(min_length=1, max_length=200)
    installments: list[Installment] = Field(min_length=1, max_length=100)

    @model_validator(mode='after')
    def numbers(self):
        if sorted(i.number for i in self.installments) != list(range(1, len(self.installments) + 1)):
            raise ValueError('Les tranches doivent être numérotées de 1 à N sans doublon.')
        return self


class PaymentEdit(Lifecycle):
    expected_revision: int | None = Field(default=None, ge=1)
    institution: Literal['IIT', 'ISB']
    academic_year: str = Field(pattern=r'^\d{4}-\d{4}$')
    year_of_study: int = Field(ge=1, le=7)
    student_category: Literal['national', 'international'] | None = None
    variant: str = Field(min_length=1, max_length=500)
    teaching_language: str | None = Field(default=None, max_length=10)
    registration: Money | None = Field(default=None, ge=0, max_digits=14, decimal_places=3)
    tuition: Money | None = Field(default=None, ge=0, max_digits=14, decimal_places=3)
    annual_total: Money | None = Field(default=None, ge=0, max_digits=14, decimal_places=3)
    currency: str | None = Field(default=None, pattern=r'^[A-Z]{3}$')
    currency_verified: bool = False
    verification_status: Literal['review', 'verified'] = 'review'
    program_codes: list[str] = Field(default_factory=list, max_length=100)
    conditions: str | None = Field(default=None, max_length=10000)
    payment_methods: list[str] | None = Field(default=None, max_length=50)
    source_title: str = Field(min_length=1, max_length=500)
    source_url: HttpUrl | None = None
    source_document_id: int | None = Field(default=None, ge=1)
    source_sha256: str = Field(pattern=r'^[0-9a-f]{64}$')
    source_page: int = Field(ge=1)
    review_note: str | None = Field(default=None, max_length=10000)
    plans: list[PaymentPlan] = Field(default_factory=list, max_length=30)

    @model_validator(mode='after')
    def year(self):
        if int(self.academic_year[5:]) != int(self.academic_year[:4]) + 1:
            raise ValueError('Années non consécutives.')
        return self


class PublicPayment(Strict):
    id: int
    academic_year: str
    year_of_study: int
    student_category: str
    variant: str
    teaching_language: str | None
    registration: Money
    tuition: Money
    annual_total: Money
    currency: str
    conditions: str | None
    payment_methods: list[str] | None
    source_title: str
    source_url: str | None
    source_page: int
    valid_from: date | None
    valid_until: date | None
    plans: list[PaymentPlan]
