# Hindsight: Incident Ingestion Prototype

[AI engineering interview FAQ](FAQ.md)

Hindsight is an early-stage project exploring how public incident postmortems
could help engineers investigate outages. The current codebase implements the
ingestion foundation; retrieval, ranking, and diagnosis are planned work, not
implemented features.

## What is implemented

- Discovers postmortem links from the categorized
  [danluu/post-mortems](https://github.com/danluu/post-mortems) README.
- Validates source records and document metadata with Pydantic.
- Fetches HTML with timeouts, HTTP status checks, and content-type validation.
- Extracts Markdown with Trafilatura and detects the extracted content's
  language, accepting English reports.
- Splits validated documents into overlapping `cl100k_base` token chunks using
  a validated, immutable configuration.
- Provides atomic UTF-8 JSON storage for raw responses, processed documents,
  chunked documents, manifests, and failures.
- Processes sources independently until 20 English documents are accepted,
  recording attempts, accepted documents, duplicates, skips, and failures.
- Deduplicates extracted content by SHA-256, including against documents
  already saved by earlier runs.

## Setup and tests

Requires Python 3.10 or later.

```shell
python -m venv .venv
```

Activate the environment, then install dependencies and run the test suite:

```shell
python -m pip install -r requirements.txt
python -m unittest discover -s tests -v
```

On Windows PowerShell, activate the environment with:

```powershell
.\.venv\Scripts\Activate.ps1
```

## Run ingestion

The pipeline expects a validated source manifest at `data/sources.json`. Create
it with the discovery helpers:

```python
from pathlib import Path

from src.ingestion.discover import (
    README_URL,
    extract_sources,
    fetch_readme,
    save_sources,
)

Path("data").mkdir(parents=True, exist_ok=True)
sources = extract_sources(fetch_readme(README_URL))
save_sources(sources, "data/sources.json")
```

Then run the pipeline:

```shell
python -m src.ingestion.pipeline
```

The pipeline saves raw responses under `data/raw/`, accepted documents under
`data/processed/`, and per-source failures and skips in `data/failures.json`.
It stops after 20 accepted English documents or when the manifest is exhausted.
Each run skips source IDs already stored and processes remaining sources until
the corpus reaches the limit. Content matching an already-processed report is
excluded and recorded as a duplicate.

## Chunking and persistence

`ChunkingConfig` is the single source for tokenizer, chunk size, overlap, and
chunker version. Its defaults use `cl100k_base`, 400 tokens, and 60 tokens of
overlap. Pass a config to `chunk_document(document, config)` to create chunks.
Chunk IDs and run IDs are deterministic for the document content and
configuration; duplicate IDs and inconsistent manifests are rejected.

To persist a chunked document, call `save_chunked_document(run_dir, result)`.
It writes `<document_id>.json` in the run directory. Call
`save_manifest(run_dir, manifest)` to write `manifest.json` after all document
files have been written. Both helpers create missing directories and write
atomically. The matching load helpers validate UTF-8 JSON with Pydantic.

## Project layout

- `src/ingestion/discover.py` discovers and validates source links.
- `src/ingestion/models.py` defines source, fetch, document, and failure
  contracts.
- `src/ingestion/extract.py` fetches pages, extracts content, and detects
  language.
- `src/ingestion/pipeline.py` coordinates processing and applies the accepted
  document limit.
- `src/chunking/models.py` defines chunking configuration and persistence
  contracts.
- `src/chunking/chunker.py` splits documents into token-counted chunks.
- `src/storage.py` reads and writes ingestion and chunking artifacts.
- `tests/` covers ingestion, chunking, and storage.

## Current scope and data

Search, embeddings, a diagnosis API, and a language-model agent are future
stages.

The source list and fetched postmortem content are generated locally and are
not committed. Use the linked original reports as the source of truth; their
content remains the property of their respective authors.
