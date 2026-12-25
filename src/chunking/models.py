from __future__ import annotations

import re
from typing import Annotated

from pydantic import (
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    model_validator,
)

from src.ingestion.models import Chunk, ContentHash

Identifier = Annotated[
    str,
    StringConstraints(pattern=r"^[0-9a-f]{64}$", strict=True),
]
NonBlank = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1),
]
PositiveInt = Annotated[int, Field(strict=True, gt=0)]
NonNegativeInt = Annotated[int, Field(strict=True, ge=0)]


class ChunkingModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ChunkingConfig(ChunkingModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    tokenizer: NonBlank = "cl100k_base"
    chunk_size: PositiveInt = 400
    overlap: NonNegativeInt = 60
    chunker_version: NonBlank = "1"

    @model_validator(mode="after")
    def validate_overlap(self) -> ChunkingConfig:
        if self.overlap >= self.chunk_size:
            raise ValueError("overlap must be less than chunk_size")
        return self


DEFAULT_CHUNKING_CONFIG = ChunkingConfig()


class ChunkedDocument(ChunkingModel):
    document_id: Identifier
    content_hash: ContentHash
    chunks: list[Chunk] = Field(min_length=1)

    @model_validator(mode="after")
    def validate_chunks(self) -> ChunkedDocument:
        chunk_ids: set[str] = set()
        for index, chunk in enumerate(self.chunks):
            if chunk.document_id != self.document_id:
                raise ValueError("all chunks must match the document_id")
            if chunk.chunk_index != index:
                raise ValueError("chunk_index values must be sequential from zero")
            if re.fullmatch(r"[0-9a-f]{64}", chunk.chunk_id) is None:
                raise ValueError("chunk_id must be a lowercase SHA-256 digest")
            if chunk.chunk_id in chunk_ids:
                raise ValueError("chunk_id values must be unique")
            chunk_ids.add(chunk.chunk_id)
            if chunk.token_count <= 0:
                raise ValueError("chunk token_count must be greater than zero")
            if chunk.start_token < 0:
                raise ValueError("chunk start_token must not be negative")
            if chunk.end_token <= chunk.start_token:
                raise ValueError("chunk end_token must be greater than start_token")
        return self


class ChunkManifestEntry(ChunkingModel):
    document_id: Identifier
    content_hash: ContentHash
    chunk_count: PositiveInt
    filename: NonBlank

    @model_validator(mode="after")
    def validate_filename(self) -> ChunkManifestEntry:
        if (
            self.filename in {".", ".."}
            or "/" in self.filename
            or "\\" in self.filename
        ):
            raise ValueError("filename must be a single path-free filename")
        if self.filename != f"{self.document_id}.json":
            raise ValueError(
                "Filename must match document_id"
            )
        return self


class ChunkManifest(ChunkingModel):
    run_id: Identifier
    split: NonBlank
    config: ChunkingConfig
    document_count: NonNegativeInt
    chunk_count: NonNegativeInt
    total_tokens: NonNegativeInt
    created_at: AwareDatetime
    documents: list[ChunkManifestEntry]

    @model_validator(mode="after")
    def validate_manifest_counts(self) -> ChunkManifest:
        if self.document_count != len(self.documents):
            raise ValueError("document_count must match the documents list")
        if self.chunk_count != sum(entry.chunk_count for entry in self.documents):
            raise ValueError("chunk_count must match the sum of document chunk counts")
        if self.total_tokens < self.chunk_count:
            raise ValueError("total_tokens cannot be less than chunk_count")
        if self.chunk_count == 0 and self.total_tokens != 0:
            raise ValueError("total_tokens must be zero when there are no chunks")

        document_ids = [entry.document_id for entry in self.documents]
        if len(document_ids) != len(set(document_ids)):
            raise ValueError("manifest documents must have unique document_id values")
        filenames = [entry.filename for entry in self.documents]
        if len(filenames) != len(set(filenames)):
            raise ValueError("manifest documents must have unique filenames")
        return self
