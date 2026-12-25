"""Shared filesystem storage for ingestion and chunking artifacts."""
import json
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import TypeVar

from pydantic import BaseModel, ValidationError

from src.chunking.models import ChunkManifest, ChunkedDocument

from .ingestion.models import ContentHash, Document, ExtractionFailure, FetchMetadata

ModelT = TypeVar("ModelT", bound=BaseModel)


def _write(path: Path, payload: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        temporary = Path(stream.name)
        try:
            stream.write(payload)
            stream.close()
            temporary.replace(path)
        finally:
            stream.close()
            temporary.unlink(missing_ok=True)


def _read_model(path: Path, model_type: type[ModelT], description: str) -> ModelT:
    try:
        payload = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise OSError(f"Could not read {description} {path}") from exc
    except UnicodeError as exc:
        raise ValueError(f"Invalid UTF-8 in {description} {path}") from exc

    try:
        return model_type.model_validate_json(payload)
    except ValidationError as exc:
        raise ValueError(f"Invalid {description} {path}: {exc}") from exc


def save_raw(root: Path, meta: FetchMetadata, html: bytes) -> None:
    base = root / "raw" / meta.document_id
    _write(base.with_suffix(".html"), html)
    _write(base.with_suffix(".json"), meta.model_dump_json(indent=2).encode("utf-8"))


def save_document(root: Path, doc: Document) -> None:
    path = root / "processed" / f"{doc.document_id}.json"
    _write(path, doc.model_dump_json(indent=2).encode("utf-8"))


def load_processed_hashes(root: Path) -> dict[str, ContentHash]:
    """Load saved content hashes for persistent duplicate detection."""
    processed_directory = root / "processed"
    if not processed_directory.exists():
        return {}
    if not processed_directory.is_dir():
        raise NotADirectoryError(
            f"Processed-document path is not a directory: {processed_directory}"
        )

    hashes: dict[str, ContentHash] = {}
    for path in processed_directory.glob("*.json"):
        try:
            document = Document.model_validate_json(path.read_bytes())
        except OSError as exc:
            raise OSError(f"Could not read processed document {path}") from exc
        except ValidationError as exc:
            raise ValueError(f"Invalid processed document {path}: {exc}") from exc

        if path.stem != document.document_id:
            raise ValueError(
                f"Processed document filename does not match its source URL: {path}"
            )
        hashes[document.document_id] = document.content_hash

    return hashes


def save_failures(root: Path, failures: list[ExtractionFailure]) -> None:
    rows = [failure.model_dump(mode="json") for failure in failures]
    _write(root / "failures.json", json.dumps(rows, indent=2, ensure_ascii=False).encode("utf-8"))


def save_chunked_document(
    run_dir: Path,
    document: ChunkedDocument,
) -> None:
    path = run_dir / f"{document.document_id}.json"
    payload = document.model_dump_json(indent=2).encode("utf-8")
    _write(path, payload)


def load_chunked_document(
    filepath: Path,
) -> ChunkedDocument:
    document = _read_model(filepath, ChunkedDocument, "chunked document")
    if filepath.name != f"{document.document_id}.json":
        raise ValueError(
            f"Chunked-document filename does not match document_id: {filepath}"
        )
    return document


def save_manifest(
    run_dir: Path,
    manifest: ChunkManifest,
) -> None:
    path = run_dir / "manifest.json"
    payload = manifest.model_dump_json(indent=2).encode("utf-8")
    _write(path, payload)


def load_manifest(
    filepath: Path,
) -> ChunkManifest:
    return _read_model(filepath, ChunkManifest, "chunk manifest")