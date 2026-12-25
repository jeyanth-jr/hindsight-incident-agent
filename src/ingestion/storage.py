"""File I/O for a single-writer ingestion run."""
import json
from pathlib import Path
from tempfile import NamedTemporaryFile

from .models import Document, ExtractionFailure, FetchMetadata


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


def save_raw(root: Path, meta: FetchMetadata, html: bytes) -> None:
    base = root / "raw" / meta.document_id
    _write(base.with_suffix(".html"), html)
    _write(base.with_suffix(".json"), meta.model_dump_json(indent=2).encode("utf-8"))


def save_document(root: Path, doc: Document) -> None:
    path = root / "processed" / f"{doc.document_id}.json"
    _write(path, doc.model_dump_json(indent=2).encode("utf-8"))


def save_failures(root: Path, failures: list[ExtractionFailure]) -> None:
    rows = [failure.model_dump(mode="json") for failure in failures]
    _write(root / "failures.json", json.dumps(rows, indent=2, ensure_ascii=False).encode("utf-8"))
