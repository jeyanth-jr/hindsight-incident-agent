# Hindsight | AI engineering interview FAQ

Hindsight explores a question an on-call engineer might ask during an outage. **Which historical incidents looked like this one, and what evidence explains them?** The project uses public postmortems.

This FAQ covers the ingestion code and a local retrieval prototype. The retrieval experiments described here go beyond the code published alongside this FAQ. Root-cause generation, evidence-based abstention and formal relevance evaluation are planned work.

[Architecture](#architecture) · [Chunking](#chunking) · [Embeddings](#embeddings) · [Search](#search) · [Evaluation](#evaluation) · [Scaling](#scaling)

## Architecture

### 1. How would you describe the system in a minute?

Offline, the pipeline discovers public reports, extracts the article text, filters and deduplicates it, then splits each report into passages. The local prototype embeds those passages once and stores them in PostgreSQL with pgvector. Online, it embeds the symptoms, searches one selected embedding run and returns the nearest passages with source URLs.

The first development index contained **20 reports and 149 chunks**. A separate NumPy implementation checked the database ranking. The next question is whether those results help an engineer identify the cause.

### 2. Why keep the original HTML and the cleaned text?

An extractor can return a redirect notice or navigation text even when the HTTP response is 200. Keeping the original bytes makes it possible to reproduce extraction failures, fix encoding issues and compare extractors on identical inputs. The cleaned JSON is the input to chunking.

### 3. Why collect 240 URLs but index only 20 reports?

The collection pass retained 178 English extractions. Of the 240 candidates, 47 failed fetching or media-type checks, nine failed the language filter, three yielded no text and three were exact duplicates. Passing those checks alone did not guarantee a useful postmortem.

The development split used 20 reports across 14 organizations so retrieval mistakes could be inspected by hand. Another 47 reports were reserved as evaluation candidates, four related accounts were excluded and 107 reports remained unassigned. The evaluation candidates still need ground-truth review.

### 4. How do you prevent duplicate evidence and evaluation leakage?

Use three distinct identifiers.

| Identifier | What it tracks | Example |
|---|---|---|
| Document ID | A source URL | Repeated downloads of the same page |
| Content hash | An exact version of the extracted text | Identical text on two URLs |
| Incident group | The underlying event | A provider outage and a customer's write-up |

Keep all accounts of a held-out incident out of the index. Removing a company name from a query cannot prevent leakage if the report describing the answer is still searchable.

## Chunking

### 5. Why choose 400 tokens with 60 tokens of overlap?

The development reports had a median length of 2,244 tokens under `cl100k_base`. A 400-token window can preserve several paragraphs of technical context. A 60-token overlap gives a causal explanation that crosses a boundary another chance to appear intact.

This was a **baseline choice**. The 48,811 original tokens became 56,558 tokens across the final chunk texts, about 15.9% overhead under the chunking tokenizer. A relevance benchmark is still needed to choose the best window.

### 6. Would 50-token chunks always improve precision?

No. Imagine one chunk says “API requests timed out” and the next explains that a connection leak exhausted the pool. The first may match the query closely while supplying no explanation. The second may never reach the top three. Short windows also create more vectors and more opportunities for near-duplicate results.

A useful experiment is to retrieve small chunks and then expand the best matches with adjacent text. Measure evidence coverage and the extra prompt tokens.

### 7. Why avoid 1,500-token chunks with this model?

A large passage can mix symptoms, unrelated timeline entries and remediation details. The encoder also has a 512-token input limit. If it truncates a report before the root cause, the stored passage can contain information that the vector never represented.

### 8. How did you check for silent truncation?

The chunker and BGE use different tokenizers. The prototype counted each final passage with BGE's native tokenizer, including special tokens and with truncation disabled. The 149 inputs ranged from 69 to 458 tokens. The median was 418 and the 95th percentile was 443. **None exceeded 512.** Repeat the audit if the model, corpus or input template changes.

### 9. What edge cases matter in a sliding window?

With size 400 and overlap 60, the nominal stride is 340. A 1,080-token document needs exactly three half-open spans, `[0,400)`, `[340,740)` and `[680,1080)`. Stop when the current window reaches the end. Another window would repeat existing text.

Preserve complete UTF-8 characters, enforce forward progress and count tokens again after trimming. In the pilot, trimming changed token counts enough to push five initial chunks over budget. The corrected implementation shortens the window or raises an error if a whole character cannot fit.

## Embeddings

### 10. Why BGE-small-en-v1.5?

It supports local CPU inference, English retrieval, 384-dimensional vectors and a 512-token input window. The local model avoided per-token API charges. The input audit supported its use for this corpus. No experiment has established that it outperforms other models here.

### 11. What happens when the model embeds a query?

The query receives BGE's retrieval instruction. The passages are encoded without that instruction. A transformer builds contextual token representations, CLS pooling selects a single sequence representation and L2 normalization scales it to unit length. The same compatible model and preprocessing conventions must be used for each side of the search.

### 12. Why does a dot product work for cosine search?

Cosine similarity divides the dot product by the product of the two vector lengths. Both lengths equal one after L2 normalization. For example, `[3,4]` and `[6,8]` both normalize to `[0.6,0.8]`. Their cosine similarity is 1 and their normalized Euclidean distance is 0.

For this corpus, multiplying a `(149, 384)` document matrix by a `(384,)` query produces 149 scores. Reject zero vectors and non-finite values before ranking.

### 13. What invalidates an embedding cache?

Changing the input text, chunk boundaries, tokenizer, embedding model or encoding procedure can change the vectors. The chunk run ID uses sorted document IDs and content hashes plus the chunking configuration. Reordering the input documents alone leaves it unchanged.

The embedding cache also binds ordered chunk metadata to the vector matrix. A row-count check alone missed a real failure in testing. Reversing the metadata silently attached the best score to the wrong citation.

## Search

### 14. How are the tables related?

The local prototype uses three tables. A document version is identified by document ID and content hash. Each chunk references that version. Each embedding references a chunk and belongs to an embedding run. Filtering by run prevents accidental mixing of experiments. Equal vector dimensions alone do not establish model compatibility.

### 15. How does pgvector rank results?

The `<=>` operator returns cosine distance. Sort ascending and convert each distance to similarity with `1 - distance`. A distance of 0.18 means a similarity of 0.82. The query joins each result to its source document so the reader can inspect the supporting passage.

### 16. Why did three results come from one postmortem?

The system ranks chunks. A connection-timeout query returned three adjacent passages from one incident.io report. They can supply useful context, but counting them as three independent incidents would overstate the evidence.

For incident discovery, retrieve more candidates, group them by incident and keep the best evidence per group. Compare unique relevant incidents retrieved with the ungrouped baseline.

## Evaluation

### 17. How did you verify the database implementation?

The local benchmark compared exact pgvector results with NumPy over nine outage queries and one unrelated query. All ten full rankings matched across 149 chunks each. The largest absolute difference across 1,490 score comparisons was about `1.97e-7`.

**100% ranking agreement measures implementation consistency.** Both implementations can agree on an irrelevant result. Labelled questions are needed to measure retrieval quality.

### 18. How would you measure retrieval quality separately from diagnosis quality?

- For retrieval, label relevant indexed incidents for each query. Recall@K is the fraction of relevant incidents found in the first K results. MRR averages the reciprocal rank of the first relevant result, assigning zero when none is retrieved.
- For diagnosis, hold entire incidents out of the index. Remove company names and root-cause clues from the symptom prompts. Compare top-three cause accuracy, cost and latency against an LLM-only baseline.
- For citations, check whether the quoted evidence supports the proposed cause. Track unsupported answers and unnecessary abstentions separately.

### 19. When should the system say “not enough evidence”?

An unrelated question about sourdough still returned a GitHub incident at about 0.493 similarity. Nearest-neighbor search returns the closest available item even when all candidates are irrelevant. A score of 0.8 also does not mean an 80% probability of a particular cause.

The planned evidence check should compare symptoms with the actual passages, look for contradictions and abstain when the evidence is insufficient. Calibrate any threshold on labelled development examples and keep final evaluation cases separate.

## Scaling

### 20. Where was the latency bottleneck?

The local CPU benchmark used four PyTorch threads, top three results, one warm-up round and 50 sequential measurements per operation. These paths include different work and their percentiles should not be added together.

| Measured path | P50 | P95 |
|---|---:|---:|
| NumPy ranking in memory | 0.33 ms | 0.41 ms |
| pgvector query with a reused connection | 1.43 ms | 1.81 ms |
| Query embedding | 19.78 ms | 26.77 ms |
| pgvector with a fresh connection, excluding embedding | 43.16 ms | 49.27 ms |
| Complete pgvector search including embedding | 61.38 ms | 71.39 ms |

The first optimization to test is connection pooling. The fresh path includes some additional client work, so the timing gap cannot all be attributed to authentication. Repeat the workload under concurrency and measure pool wait time, throughput and tail latency before claiming an improvement.

### 21. What would change at ten million vectors?

Exact search provides a useful reference at 149 vectors. Ten million 384-dimensional float32 vectors alone require about 15.36 GB before indexes and metadata. An exhaustive scan for every query may exceed the latency budget.

Benchmark HNSW and IVFFlat against exact search on representative queries. HNSW uses a graph and generally requires more memory and build time. IVFFlat partitions the space and searches selected lists, making the training sample and probe count important. Compare nearest-neighbor recall, P95 latency, build time and memory before choosing. Neither index was benchmarked in the pilot.
