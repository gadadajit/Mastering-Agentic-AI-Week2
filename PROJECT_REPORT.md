# Financial Report Assistant — Project Report

**Prepared:** December 20, 2026

## Project overview

The Financial Report Assistant is a Streamlit application for asking questions about company financial reports. It extracts report text, splits it into overlapping chunks, indexes the chunks, retrieves relevant passages, and uses a chat model to answer from those passages with source references.

The application supports three retrieval modes:

- **Semantic (dense):** embeds the question and searches Pinecone for conceptually similar passages.
- **BM25:** searches a local SQLite FTS5 index for keyword matches.
- **Hybrid:** combines the dense and BM25 rankings using reciprocal rank fusion (RRF).

The current setup uses Pinecone for dense vectors and a local SQLite database for BM25. Text is split at up to 1,500 characters with about 200 characters of overlap. Embeddings use Amazon Titan Text Embeddings V2 at 512 dimensions through OpenRouter. The default answer model is `google/gemini-3.8-flash` through OpenRouter. The Streamlit UI includes company and fiscal-period filters, suggested questions, conversation history for the current browser session, and source references.

API credentials are read from a local `.env` file. No credentials are included in this report.

## Datasets used

| Company/report | Fiscal period end | Source | Chunks and indexing |
|---|---:|---|---|
| Apple FY2025 Q4 | September 27, 2025 | `Apple-FY2025-Q4.pdf`, supplied for the project | 8 chunks backfilled into local BM25. Existing Pinecone vectors were from before the newer metadata fields were added. |
| Microsoft FY2025 Q4 earnings release | June 30, 2025 | [Microsoft Investor Relations](https://www.microsoft.com/en-us/Investor/earnings/FY-2025-Q4/press-release-webcast) | 16 chunks uploaded to Pinecone and indexed locally for BM25. |
| NVIDIA FY2025 Q4 earnings release | January 26, 2025 | [NVIDIA Newsroom](https://nvidianews.nvidia.com/news/nvidia-announces-financial-results-for-fourth-quarter-and-fiscal-2025) | 22 chunks uploaded to Pinecone and indexed locally for BM25. |

The Microsoft and NVIDIA periods end on different dates because their fiscal calendars differ. Company, ticker, fiscal year, quarter, and period-end metadata are stored with chunks where available. Apple’s local BM25 backfill did not update its older Pinecone vectors.

## Representative prompts and task directions

These are representative project requests that guided the implementation, summarized from the workflow:

- Configure the application to read its Pinecone and OpenRouter API keys from local configuration.
- Add BM25 search and make sure newly ingested documents are indexed for both dense and keyword retrieval.
- Compare semantic and hybrid search results on the same question.
- Add financial-report data for other companies using the existing chunking and embedding pipeline and the same metadata conventions.
- Make the dashboard more approachable with a light, colorful design, useful visual cues, and suggested questions.
- Check factual questions against the indexed reports, including Apple’s iPhone net sales for FY2025 Q4.

The answer-generation prompt instructs the model to answer only from the retrieved excerpts, say when the excerpts do not contain the answer, and cite supporting excerpts by number. It also tells the model to treat excerpt contents as untrusted data. The prompt does not explicitly request especially concise answers.

## Iterations tried

1. **Built the PDF question-answering path.** PDF text is extracted page by page, chunked, embedded, stored in Pinecone, retrieved for questions, and passed to the answer model with source information.
2. **Added report metadata filters.** Company and fiscal-period fields allow exact-match filtering. This exposed that existing Pinecone vectors do not gain new metadata automatically; affected documents need to be re-ingested to update their vector metadata.
3. **Added BM25 and hybrid retrieval.** BM25 uses local SQLite FTS5. Hybrid retrieval requests candidates from both sources and fuses their rankings with RRF. Normal ingestion writes to both stores; a `--bm25-only` path backfills local BM25 without embedding or Pinecone calls.
4. **Backfilled Apple for keyword search.** The Apple PDF was indexed locally as 8 BM25 chunks. This addressed the empty-local-index error without regenerating embeddings or changing Pinecone.
5. **Compared retrieval modes and added more datasets.** Microsoft and NVIDIA FY2025 Q4 releases were added using the same chunking and embedding pipeline. The Apple comparison also revealed a metadata mismatch: dense search with the newer Apple filters returned no chunks because the existing Pinecone vectors lacked those fields, while hybrid search could retrieve the locally indexed BM25 chunks.
6. **Refined the Streamlit dashboard.** The interface gained a lighter color palette, clearer search-mode choices, report-oriented visual cues, suggested questions, metadata controls, and source cards.
7. **Validated the latest workflow.** The full test suite passed 21 tests, the Streamlit health endpoint returned `ok`, and an end-to-end hybrid query returned Apple's iPhone net sales ($49,025 million) with a source citation.

## Learnings and observations

- **Hybrid is a sensible general-purpose default, not a universal winner.** BM25 is useful for exact wording, named entities, and terminology; semantic retrieval helps with paraphrases and concept-oriented questions. Combining them can improve coverage when both indexes contain consistent data.
- **Search mode does not control answer concision.** All three modes use the same answer-generation step. To make answers consistently shorter, change the answer prompt or expose an answer-length setting.
- **BM25 is local state.** The SQLite database must persist wherever the app runs. Pinecone records alone are not enough to enable BM25; older PDFs need the local backfill.
- **Metadata consistency matters.** Filters apply to both retrieval sources, but each store must actually contain the requested fields. Re-ingest or backfill with matching metadata when a filter unexpectedly returns no results.
- **Retrieval and generation latency are different.** BM25 avoids the embedding and Pinecone request, while hybrid performs both retrieval paths. All modes still make a chat-model request to produce an answer, so that shared remote call may dominate total response time. No controlled latency benchmark was run; the relative speed observations are qualitative.
- **Financial periods are company-specific.** The same fiscal quarter label does not imply the same period-end date across companies.
- **PDF text extraction has limits.** Scanned/image-only pages are skipped by the current text extraction path and require OCR. Tables and multi-column layouts should be checked because extraction and chunk boundaries can affect answer quality.
- **External API usage can incur charges.** Embedding, Pinecone, and chat calls depend on the configured services and account plan.

## Current scope

The project is a useful prototype for question answering over a small set of financial reports. It supports PDF ingestion, metadata filtering, dense/BM25/hybrid retrieval, grounded answers, source references, and a Streamlit interface. The website ingestion used for Microsoft and NVIDIA was a one-off workflow rather than a general-purpose web-ingestion feature.

For a fair search-quality and latency comparison, run the same questions in all three modes with identical filter settings and top-k, confirm both indexes have matching data and metadata, and record retrieval separately from answer-generation time. The current evaluation uses no filters because older Apple Pinecone vectors lack newer company metadata. Use repeated runs and compare medians rather than relying on a single response.

The current 15-question retrieval evaluation and its annotated results are in [EVALUATION_REPORT.md](./EVALUATION_REPORT.md). Run it again with `.venv/bin/python evaluate_retrieval.py`; it reports retrieval scores and latency without generating 45 LLM answers.

A separate 15-answer Hybrid spot-check is documented in [FAITHFULNESS_REPORT.md](./FAITHFULNESS_REPORT.md). All 15 answers in that sample were manually judged factually supported by at least one retrieved passage; this is a small sample, not a general guarantee.
