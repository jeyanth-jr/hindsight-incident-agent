"""Coordinate source fetching, extraction, validation, and local storage."""
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal

from .extract import detect_language, extract_content, fetch_html, load_sources
from .models import (
    ContentHash,
    Document,
    ExtractionFailure,
    FailureStage,
    FetchMetadata,
    Source,
    document_id_for,
)
from ..storage import (
    load_processed_hashes,
    save_document,
    save_failures,
    save_raw,
)


PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_SOURCE_PATH = PROJECT_ROOT / "data" / "sources.json"
DEFAULT_DATA_ROOT = PROJECT_ROOT / "data"
ACCEPTED_DOCUMENT_LIMIT = 20

ProcessOutcome = Literal["accepted", "duplicate", "skipped", "failed"]


@dataclass(frozen=True)
class ProcessResult:
    outcome: ProcessOutcome
    failure: ExtractionFailure | None = None


@dataclass(frozen=True)
class PipelineSummary:
    attempted: int
    accepted: int
    duplicates: int
    skipped: int
    failed: int


def _failure_result(
    source: Source,
    stage: FailureStage,
    error: Exception | str,
    outcome: ProcessOutcome = "failed",
    content_hash: ContentHash | None = None,
) -> ProcessResult:
    reason = str(error).strip() or f"{type(error).__name__} failed without details"
    failure = ExtractionFailure(
        url=source.url,
        stage=stage,
        reason=reason,
        content_hash=content_hash,
    )
    return ProcessResult(outcome, failure)


def process_source(
    source: Source,
    data_root: Path,
    hash_to_id: dict[ContentHash, str],
) -> ProcessResult:
    """Fetch, validate, deduplicate, and save one source."""
    stage: FailureStage = "fetch"
    try:
        response = fetch_html(source.url)

        stage = "validate"
        metadata = FetchMetadata(
            source=source,
            final_url=response.url,
            fetched_at=datetime.now(timezone.utc),
        )

        stage = "raw"
        save_raw(data_root, metadata, response.content)

        stage = "extract"
        content = extract_content(response.content, response.url)
        if not content or not content.strip():
            return _failure_result(
                source, "extract", "No content extracted", outcome="skipped"
            )

        stage = "language"
        language = detect_language(content)
        if language != "en":
            return _failure_result(
                source,
                "language",
                f"Skipped non-English content (detected {language})",
                outcome="skipped",
            )

        stage = "validate"
        document = Document(
            source=source,
            final_url=metadata.final_url,
            fetched_at=metadata.fetched_at,
            content=content,
            language="en",
        )

        content_hash = document.content_hash
        duplicate_id = hash_to_id.get(content_hash)
        if duplicate_id is not None:
            return _failure_result(
                source,
                "duplicate",
                f"Content matches already-processed document {duplicate_id}",
                outcome="duplicate",
                content_hash=content_hash,
            )

        stage = "save"
        save_document(data_root, document)
    except (OSError, RuntimeError, TypeError, ValueError) as exc:
        return _failure_result(source, stage, exc)

    hash_to_id[content_hash] = document.document_id
    return ProcessResult("accepted")


def run_pipeline(
    source_path: Path = DEFAULT_SOURCE_PATH,
    data_root: Path = DEFAULT_DATA_ROOT,
    accepted_limit: int = ACCEPTED_DOCUMENT_LIMIT,
) -> PipelineSummary:
    """Top up the stored corpus to accepted_limit unique reports.

    The summary counts only work done during this run. Previously saved URLs
    are never refreshed here, and lowering the limit never deletes files.
    """
    if accepted_limit < 1:
        raise ValueError("accepted_limit must be at least 1")

    sources = load_sources(str(source_path))
    saved = load_processed_hashes(data_root)
    saved_ids = set(saved)
    hash_to_id = {digest: doc_id for doc_id, digest in saved.items()}
    failures: list[ExtractionFailure] = []
    counts = {
        "attempted": 0,
        "accepted": 0,
        "duplicates": 0,
        "skipped": 0,
        "failed": 0,
    }

    for source in sources:
        if len(hash_to_id) >= accepted_limit:
            break

        source_id = document_id_for(source.url)
        if source_id in saved_ids:
            continue

        counts["attempted"] += 1
        result = process_source(source, data_root, hash_to_id)
        if result.outcome == "accepted":
            saved_ids.add(source_id)
        if result.failure is not None:
            failures.append(result.failure)
        outcome_key = "duplicates" if result.outcome == "duplicate" else result.outcome
        counts[outcome_key] += 1

    # Keep the previous report intact when there was no work to do.
    if counts["attempted"]:
        save_failures(data_root, failures)
    return PipelineSummary(**counts)


def main() -> None:
    """Run ingestion using the default local manifest and data directory."""
    summary = run_pipeline()
    print(
        f"Ingestion complete: {summary.attempted} attempted, "
        f"{summary.accepted} accepted, {summary.duplicates} duplicates, "
        f"{summary.skipped} skipped, {summary.failed} failed."
    )


if __name__ == "__main__":
    main()
