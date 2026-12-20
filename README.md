# PDF to Pinecone with LangChain and OpenRouter

PDFPageLoader implements LangChain BaseLoader with pypdf. RecursiveCharacterTextSplitter splits page Documents and preserves metadata. PineconeVectorStore.add_documents calls OpenRouter's OpenAI-compatible embeddings API and writes each batch with deterministic IDs. The Pinecone SDK handles index setup.

When migrating from the earlier splitter, use a fresh namespace if you already indexed PDFs. Chunk boundaries can change and old IDs may remain.

Use Python 3.11+ from this directory. To set up a fresh copy, run

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
cp -n .env.example .env
```

## Preview locally

```sh
.venv/bin/python ingest.py "/path/to/report.pdf" --preview > chunks.jsonl
.venv/bin/python -m unittest -v
```

Preview writes one JSON record per chunk with no network calls. The file contains your document text. Tests use simulated API responses.

## Upload

Add OPENROUTER_API_KEY and PINECONE_API_KEY to the local .env file. Choose the index and namespace there. Keep keys private. Use a dedicated namespace for this model and dimension.

```sh
.venv/bin/python ingest.py "/path/to/report.pdf" --create-index
```

Omit --create-index for an existing index. The flag allows creating a missing 512-dimensional cosine index on AWS us-east-1. Upload sends chunk text to OpenRouter to create embeddings and stores vectors, text, file name, document hash, page and chunk numbers in Pinecone. Optional metadata flags add company, ticker, fiscal year, fiscal quarter, and period end to every chunk. Both services may charge for usage.

For the Apple report, pass its metadata explicitly:

```sh
.venv/bin/python ingest.py "/path/to/Apple-FY2025-Q4.pdf" \
  --company "Apple Inc." --ticker AAPL \
  --fiscal-year 2025 --fiscal-quarter 4 --period-end 2025-09-27
```

Metadata is not inferred from the PDF. Re-ingest an already stored document to add or update its metadata; this regenerates embeddings and may incur OpenRouter charges. Supply the appropriate flags for each future document to avoid assigning incorrect metadata.

The app extracts selectable PDF text page by page, normalizes whitespace and splits at up to 1,500 characters with roughly 200 characters of overlap. It skips blank or image-only pages. Run OCR separately for scans. Check previews for tables and columns.

Each batch contains up to 32 chunks. The app requests amazon/titan-embed-text-v2 through OpenRouter with dimensions=512, which matches the Pinecone index. After Pinecone upload succeeds, each chunk is also indexed in a local SQLite FTS5 database for BM25 search. The default path is `.bm25.sqlite3`; set `BM25_DB_PATH` to store it elsewhere. Keep this database persistent with the app and do not commit it. Reprocessing identical bytes in the same namespace updates the same local chunk IDs. A changed PDF creates new IDs and leaves previous versions in place. After partial failure, rerun the file to finish.

To add PDFs that are already in Pinecone to the local BM25 index without regenerating embeddings or calling either API, run:

```sh
.venv/bin/python ingest.py "/path/to/report.pdf" --bm25-only \
  --company "Apple Inc." --ticker AAPL \
  --fiscal-year 2025 --fiscal-quarter 4 --period-end 2025-09-27
```

Use the same metadata flags used when those chunks were uploaded. BM25-only indexing reads the PDF locally and does not change Pinecone.

## Ask questions

Run `query.py` with a question to retrieve relevant chunks and generate an answer grounded in those excerpts. The default hybrid mode merges Pinecone semantic results with local BM25 keyword results using reciprocal rank fusion:

```sh
.venv/bin/python query.py "What were the main revenue drivers?" --top-k 5
```

Choose `--search-mode dense` for Pinecone semantic search only, or `--search-mode bm25` for local BM25 keyword search only. The Streamlit sidebar provides the same choices. BM25 and hybrid modes require the PDFs to be present in the local BM25 database; use `--bm25-only` for PDFs already stored in Pinecone, or normal ingestion for new PDFs. Dense mode continues to work without the local database. Metadata filters are applied to both retrieval sources.

The query embedding uses the same Titan model as ingestion. The answer uses the OpenRouter chat model set in `OPENROUTER_CHAT_MODEL` (default: `google/gemini-3.8-flash`). The response includes source file, page, and chunk references. This sends the question and retrieved text to OpenRouter and may incur API charges.

Retrieval can be narrowed with exact-match metadata filters. For example:

```sh
.venv/bin/python query.py "What was net income?" \
  --company "Apple Inc." --ticker AAPL \
  --fiscal-year 2025 --fiscal-quarter 4 --period-end 2025-09-27
```

All filter flags are optional; omitted fields do not filter results. The Streamlit sidebar provides the same filters. Pinecone can only filter on metadata already stored with vectors, so re-ingest documents that were indexed before these metadata fields were added.

## Evaluate retrieval

Run the 15-question evaluation across BM25, semantic, and hybrid retrieval:

```sh
.venv/bin/python evaluate_retrieval.py
```

The evaluator uses manually annotated answer-bearing source/page/chunk references and reports Hit@5, Precision@5, Recall@5, MRR@5, median retrieval latency, and misses with their top results. It does not generate answers or use an LLM judge. Metadata filters are omitted so all modes face the same unfiltered corpus; this also makes cross-company ranking noise visible. Dense and hybrid runs use OpenRouter embeddings and Pinecone and may incur usage charges. The generated snapshot is saved as `EVALUATION_REPORT.md`.

To capture generated answers for a manual faithfulness review:

```sh
.venv/bin/python evaluate_faithfulness.py
```

This runs the same 15 questions through Hybrid retrieval and the configured answer model, then writes `FAITHFULNESS_CAPTURE.md` with answers, citations, and retrieved chunk references. Review factual claims against those passages; valid citation numbers alone do not prove faithfulness. This run makes embedding, Pinecone, and chat-model calls and may incur usage charges. The manually reviewed snapshot is saved separately as `FAITHFULNESS_REPORT.md`.

## Chat UI

Start the Streamlit chatbot from the project directory:

```sh
.venv/bin/streamlit run app.py
```

The UI keeps conversation history for the current browser session, offers suggested questions, and lets you choose hybrid, dense, or BM25 retrieval. Exact-match report filters are available in the sidebar. Answers show their source file, page, chunk, and links to original web sources when available. It uses the same Pinecone index, namespace, embeddings, and OpenRouter chat model as the CLI.
