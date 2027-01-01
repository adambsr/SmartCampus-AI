"""SA-41/SA-42 official document administration payloads."""
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

DocumentType = Literal[
    "academic_program", "study_plan", "registration", "tuition_fees", "scholarship",
    "regulation", "career", "student_services", "international", "research",
    "brochure", "university_info", "general_page", "pdf_document",
]
PublicationStatus = Literal["draft", "published", "withdrawn"]
def _academic_year():
    return Field(default=None, pattern=r"^\d{4}-\d{4}$", examples=["2026-2027"])


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    @field_validator("academic_year", check_fields=False)
    @classmethod
    def consecutive_years(cls, value: str | None) -> str | None:
        if value is not None and int(value[5:]) != int(value[:4]) + 1:
            raise ValueError("academic_year must be two consecutive years, e.g. 2026-2027")
        return value


class DocumentCreate(_Strict):
    """Form fields sent with the first file of a new document."""

    title: str = Field(min_length=3, max_length=300)
    document_type: DocumentType
    institution: str = Field(min_length=2, max_length=10, description="IIT or ISB")
    program_code: str | None = Field(default=None, max_length=40)
    language: str | None = Field(default=None, max_length=10, examples=["fr"])
    academic_year: str | None = _academic_year()


class DocumentUpdate(_Strict):
    """Metadata changes. The file itself changes through a new version."""

    title: str | None = Field(default=None, min_length=3, max_length=300)
    document_type: DocumentType | None = None
    program_code: str | None = Field(default=None, max_length=40,
                                     description="Send null to detach the document from its program.")
    language: str | None = Field(default=None, max_length=10)
    academic_year: str | None = _academic_year()

    @model_validator(mode="after")
    def not_empty(self) -> "DocumentUpdate":
        if not self.model_fields_set:
            raise ValueError("Send at least one field to change.")
        for name in ("title", "document_type"):
            if name in self.model_fields_set and getattr(self, name) is None:
                raise ValueError(f"{name} cannot be null")
        return self


class DocumentFileVersion(BaseModel):
    version: int
    original_name: str
    mime_type: str
    size_bytes: int
    sha256: str
    uploaded_at: datetime
    uploaded_by: int | None = None


class DocumentSummary(BaseModel):
    id: int
    external_id: str
    title: str
    document_type: DocumentType
    format: str
    institution: str
    program_code: str | None = None
    language: str | None = None
    academic_year: str | None = None
    version: int
    publication_status: PublicationStatus
    processing_status: str = Field(description="Crawler/extraction state: active, needs_ocr or archived.")
    source_url: str | None = None
    has_file: bool
    published_at: datetime | None = None
    updated_at: datetime
    indexing: "IndexingSummary | None" = None


class DocumentDetail(DocumentSummary):
    created_at: datetime
    created_by: int | None = None
    updated_by: int | None = None
    published_by: int | None = None
    withdrawn_at: datetime | None = None
    withdrawn_by: int | None = None
    files: list[DocumentFileVersion] = []


class DocumentList(BaseModel):
    total: int
    items: list[DocumentSummary]


class DocumentChange(BaseModel):
    """SA-48: one entry of a document's change history (written by a database trigger)."""

    id: int
    change_type: Literal["created", "updated", "new_version", "published", "withdrawn",
                         "archived", "deleted"]
    document_version: int
    previous_version: int | None = None
    publication_status: PublicationStatus
    processing_status: str
    changed_fields: list[str] = []
    changed_by: int | None = None
    changed_at: datetime


class DocumentChangeList(BaseModel):
    document_id: int
    items: list[DocumentChange]


class IndexJob(BaseModel):
    """SA-49: one automatic indexing job of a document."""

    id: int
    change_id: int
    change_type: str
    action: Literal["index", "remove"]
    status: Literal["pending", "running", "done", "failed"]
    attempts: int
    result: Literal["indexed", "removed", "superseded"] | None = None
    chunks_stored: int | None = None
    error_code: str | None = None
    error_message: str | None = None
    created_at: datetime
    started_at: datetime | None = None
    finished_at: datetime | None = None


class IndexJobList(BaseModel):
    document_id: int
    indexed_passages: int = Field(description="Passages of this document currently in the vector store.")
    items: list[IndexJob]


class IndexRetry(BaseModel):
    """SA-50: failed jobs put back in the queue."""

    document_id: int
    retried_job_ids: list[int]


class IndexingSummary(BaseModel):
    indexed_passages: int
    latest_job: IndexJob | None = None
