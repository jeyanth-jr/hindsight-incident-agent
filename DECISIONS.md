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
