# Hindsight: Incident Ingestion Prototype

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
  language.
- Saves raw responses, metadata, processed documents, and failures as local
  files using atomic writes.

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

## Project layout

- `src/ingestion/discover.py` discovers and validates source links.
- `src/ingestion/models.py` defines source, fetch, document, and failure
  contracts.
- `src/ingestion/extract.py` fetches pages, extracts content, and detects
  language.
- `src/ingestion/storage.py` writes raw and processed ingestion artifacts.
- `tests/` contains the ingestion tests.

## Current scope and data

This repository does not yet include a batch runner, search index, embeddings,
diagnosis API, or language-model agent. Those are future stages.

The source list and fetched postmortem content are generated locally and are
not committed. Use the linked original reports as the source of truth; their
content remains the property of their respective authors.
