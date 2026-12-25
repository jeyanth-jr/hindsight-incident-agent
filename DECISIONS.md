# Incident Memory Agent
## Stage 1
- Use pip and a project virtual environment for dependency isolation. No extra package manager needed.
- Automatically discover original public reports from danluu/post-mortems to make later expansion repeatable. Manual curation requires repeated work. Exclude employer materials.
- Allow six incident sections and keep the first occurrence of each exact URL. New sections require review. Keep README descriptions and categories for inspection, outside baseline embeddings because they may reveal causes.
- Use Trafilatura for main-text extraction across heterogeneous HTML. Maintaining site-specific BeautifulSoup selectors would add work. Defer a custom fallback until observed failures justify it. Test five distinct hosts before expanding to 20 usable incidents.
- Use pgvector. Reserve evaluation incidents and alternate accounts of the same events outside the index. Exact URL deduplication alone cannot enforce this split.

## Stage 1 ingestion
- Keep English reports for the first baseline. Multilingual retrieval would require a wider evaluation set. Translation adds cost and may change technical details. Detect language after extraction so empty and non-English pages have distinct outcomes. Review mixed-language cases during the pilot.
- Save raw HTML bytes and fetch metadata alongside each other, plus one processed JSON per accepted report. This costs disk space but supports offline reprocessing and individual retries. A single JSON array makes partial updates harder.
- Use the original source URL for a stable document ID and preserve the final URL for citation. Hash cleaned content separately for exact duplicates. Assign incident groups separately before splitting evaluation data.
- Keep errors local to each URL in the batch caller. Fetch raises exceptions with context. A malformed source manifest stops the run before fetching.

## Incremental ingestion
- Treat accepted_limit as the target number of unique stored content hashes. A per-run quota would grow the corpus on every restart. Lowering the target never deletes existing reports.
- Skip saved source IDs before downloading. This keeps a stable baseline but requires a separate refresh to pick up changed articles. Retry previously unsuccessful URLs when the corpus still needs reports.
- Use a reverse hash lookup for exact duplicate detection. Register content only after a successful save. Counters describe this run. failures.json describes the last run with actual attempts and survives a no-op.

## Corpus snapshot and split
- Ingest all 240 public candidates now. Use only data/splits/stage1.json for initial chunking. Paths resolve relative to data/. Check each content_hash against the current report before use. The processed directory contains held-out answers.
- Choose 20 reports across 14 organizations and six directory sections for development. Reserve 47 evaluation candidates and exclude four associated accounts. Keep the remaining 107 unassigned pending review. Do not treat all extracted text as usable incidents.
- Group likely accounts of the October 2025 AWS, October 2012 AWS and June 2025 Google Cloud disruptions. Text matching cannot detect every shared event. Verify incident identity, dates, ground truth and symptom sufficiency before freezing the Stage 3 evaluation. Strip company names and diagnoses from queries then.
- This snapshot used a temporary paced download driver with up to eight workers and the existing per-source pipeline. The default CLI still targets 20. No embeddings or index created.

## Chunking and persistence
- Start with cl100k_base, 400 tokens and 60 overlap. Keep half-open source offsets and count the actual trimmed text separately. If a complete character cannot fit, raise ValueError instead of emitting an oversized chunk or corrupting text.
- Cache chunks in JSON per report before loading PostgreSQL. JSON alone lacks vector search. Database-only storage makes offline inspection and repeatable preprocessing more difficult. The cost of using both is keeping versions consistent.
- Proposed layout: data/chunks/stage1/<run_id>/<document_id>.json plus manifest.json. Derive run_id from the sorted document IDs and content hashes, tokenizer, chunker version, size and overlap. Publish the manifest last after validation. Only import listed files. Use the active run and embedding model to scope retrieval. A change of embedding model alone can reuse the text cache if the token budget is compatible.
