"""Shared ingestion contracts. Only cleaned content is eligible for embedding."""
from datetime import date, datetime, timezone
from hashlib import sha256
from typing import Annotated, Literal

from pydantic import (
    AfterValidator, AwareDatetime, BaseModel, HttpUrl, StringConstraints,
    computed_field, field_validator,
)

FailureStage = Literal[
    "fetch",
    "raw",
    "extract",
    "language",
    "validate",
    "save",
    "duplicate",
]

VALID_CATEGORIES = frozenset(
    {
        "Config Errors",
        "Hardware/Power Failures",
        "Conflicts",
        "Time",
        "Database",
        "Uncategorized",
    }
)


def validate_url(value: str) -> str:
    # Check the URL without changing the spelling used by discovery.
    if any(c.isspace() for c in value) or "://" not in value:
        raise ValueError("Expected an absolute HTTP(S) URL without whitespace")
    HttpUrl(value)
    return value


WebURL = Annotated[str, AfterValidator(validate_url)]
NonBlank = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
ContentHash = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]


def document_id_for(url: str) -> str:
    return sha256(url.encode("utf-8")).hexdigest()


class Source(BaseModel):
    company: NonBlank
    url: WebURL
    category: str
    description: str

    @field_validator("category")
    @classmethod
    def known_category(cls, value: str) -> str:
        if value not in VALID_CATEGORIES:
            raise ValueError(f"Unsupported incident category: {value}")
        return value


class FetchMetadata(BaseModel):
    """Persist with the raw bytes so offline runs retain the redirect and time."""
    source: Source
    final_url: WebURL
    fetched_at: AwareDatetime

    @field_validator("fetched_at")
    @classmethod
    def normalize_time(cls, value: datetime) -> datetime:
        return value.astimezone(timezone.utc)

    @computed_field
    @property
    def document_id(self) -> str:
        return document_id_for(self.source.url)


class Document(FetchMetadata):
    """One report. Assign incident_id after checking for alternate write-ups."""
    title: NonBlank | None = None
    incident_date: date | None = None
    incident_id: NonBlank | None = None
    content: NonBlank
    language: Literal["en"]

    @computed_field
    @property
    def content_hash(self) -> ContentHash:
        return sha256(self.content.encode("utf-8")).hexdigest()

    @computed_field
    @property
    def word_count(self) -> int:
        return len(self.content.split())


class ExtractionFailure(BaseModel):
    url: WebURL
    stage: FailureStage
    reason: NonBlank
    content_hash: ContentHash | None = None

class Chunk(BaseModel):
    """A chunk of text extracted from a document."""
    chunk_id: str
    document_id: str
    chunk_index: int
    content: NonBlank
    token_count: int
    start_token: int
    end_token: int