# 15-Question Retrieval Evaluation

**Run:** 2026-12-20T13:01:14+05:30
**Index / namespace:** `company-reports` / `reports`
**Questions:** 15; **top-k:** 5; **modes:** BM25, semantic (dense), hybrid.

## Method

Each question has manually annotated answer-bearing source/page/chunk references. The same questions, top-k, corpus, and no metadata filters were used for all modes. Filters are omitted because older Apple Pinecone vectors lack the newer company metadata; this also exposes cross-company ranking behavior. No LLM judge or generated answer was used to score retrieval. The evaluation measures whether the annotated evidence chunk appears in the ranked results; it does not score answer fluency or factuality.

- **Hit@k:** fraction of questions with at least one annotated chunk in the top-k.
- **Precision@k:** average number of annotated chunks in the top-k divided by k.
- **Recall@k:** average fraction of annotated chunks retrieved.
- **MRR@k:** mean reciprocal rank of the first annotated chunk, with misses scored 0.
- **Median retrieval ms:** median time for the retrieval call only. Dense/hybrid include embedding/Pinecone network time; answer generation is excluded.

## Aggregate scores

| Mode | Hit@k | Precision@k | Recall@k | MRR@k | Median retrieval (ms) |
|---|---:|---:|---:|---:|---:|
| bm25 | 93.3% | 20.0% | 66.7% | 0.590 | 1.3 |
| dense | 86.7% | 28.0% | 83.3% | 0.767 | 1074.6 |
| hybrid | 100.0% | 32.0% | 96.7% | 0.783 | 1053.2 |

## Per-question results

| ID | Question | Expected answer | BM25 rank | Semantic rank | Hybrid rank |
|---|---|---|---:|---:|---:|
| A1 | For the three months ended September 27, 2025, what were Apple's iPhone net sales? | $49,025 million | 5 | 1 | 2 |
| A2 | How much Services net sales did Apple report in the September 2025 quarter? | $28,750 million | 1 | 1 | 1 |
| A3 | What was Apple's total net sales for fiscal 2025? | $416,161 million | 1 | 1 | 1 |
| A4 | Which geographic segment had Apple's highest net sales in Q4 FY2025, and how much? | Americas, $44,192 million | 4 | 1 | 2 |
| A5 | How much cash and cash equivalents did Apple report on September 27, 2025? | $35,934 million | 2 | 2 | 2 |
| M1 | For Microsoft's quarter ended June 30, 2025, what was revenue and its year-over-year growth? | $76.4 billion, up 18% | 1 | 2 | 2 |
| M2 | How much operating income did Microsoft report in Q4 FY2025, and how much did it grow? | $34.3 billion, up 23% | 1 | 1 | 1 |
| M3 | What was the year-over-year growth in Azure and other cloud services revenue in Microsoft's Q4 FY2025? | 39% | 2 | 1 | 1 |
| M4 | What were Microsoft's More Personal Computing revenue and year-over-year growth in Q4 FY2025? | $13.5 billion, up 9% | 2 | 1 | 1 |
| M5 | How much revenue did Microsoft report for fiscal 2025, and what was its growth? | $281.7 billion, up 15% | 2 | 2 | 2 |
| N1 | What was NVIDIA's Q4 FY2025 revenue and year-over-year growth? | $39.3 billion, up 78% | 5 | 1 | 1 |
| N2 | How much Data Center revenue did NVIDIA report in Q4 FY2025, and how much did it grow year over year? | $35.6 billion, up 93% | — | 1 | 1 |
| N3 | What was NVIDIA's GAAP gross margin in Q4 FY2025, and how did it compare year over year? | 73.0%, down 3.0 percentage points | 1 | — | 4 |
| N4 | What were NVIDIA's Gaming revenues in Q4 FY2025 and the year-over-year change? | $2.5 billion, down 11% | 1 | — | 1 |
| N5 | What was NVIDIA's total fiscal 2025 revenue and year-over-year growth? | $130.5 billion, up 114% | 5 | 1 | 1 |

## Misses and failure evidence

- **bm25 / N2:** expected NVIDIA FY2025 Q4 Earnings Release p1 c1, NVIDIA FY2025 Q4 Earnings Release p1 c4; top results were Microsoft FY2025 Q4 Earnings Release p1 c1, NVIDIA FY2025 Q4 Earnings Release p1 c5, Microsoft FY2025 Q4 Earnings Release p1 c3.
- **dense / N3:** expected NVIDIA FY2025 Q4 Earnings Release p1 c2, NVIDIA FY2025 Q4 Earnings Release p1 c13; top results were NVIDIA FY2025 Q4 Earnings Release p1 c3, NVIDIA FY2025 Q4 Earnings Release p1 c1, NVIDIA FY2025 Q4 Earnings Release p1 c9.
- **dense / N4:** expected NVIDIA FY2025 Q4 Earnings Release p1 c5; top results were NVIDIA FY2025 Q4 Earnings Release p1 c1, NVIDIA FY2025 Q4 Earnings Release p1 c3, NVIDIA FY2025 Q4 Earnings Release p1 c9.

## Failure analysis

- **Hybrid ranked best on this small test set.** It achieved 100% Hit@5 and 0.783 MRR@5, compared with dense at 86.7% and 0.767, and BM25 at 93.3% and 0.590. This is evidence for this corpus and these 15 annotated questions only, not a general accuracy guarantee.
- **Unfiltered BM25 can mix companies.** For N2, both annotated NVIDIA Data Center chunks were at ranks 7 and 9, outside the cutoff; unrelated Microsoft chunks occupied several top-five positions. A diagnostic rerun with the `NVDA` ticker filter moved the relevant chunks to ranks 2 and 3. The benchmark remained unfiltered to keep retrieval conditions consistent and expose this issue.
- **Dense retrieval missed narrowly scoped facts at the cutoff.** NVIDIA's Q4 GAAP gross-margin evidence ranked 12th and 18th, while the Gaming-revenue chunk ranked 6th. They were therefore absent from top five. BM25 and hybrid retrieved these facts within the cutoff (hybrid ranks 4 and 1, respectively).
- **Latency is retrieval-only and noisy.** This run measured median BM25 at 1.3 ms, dense at 1,074.6 ms, and hybrid at 1,053.2 ms. The near-equal dense/hybrid medians are not evidence that hybrid is faster; 15 calls are too small a sample to distinguish network variation. Answer-generation time was not included.
- **The web-import corpus contains page noise.** Inspection found site navigation/footer text in Microsoft chunk 16 and NVIDIA chunks 19–22, including an unrelated 2026 news snippet. These are not evidence for the FY2025 questions and should be excluded from a cleaned re-ingestion to reduce future retrieval noise.

These are ranking misses at the selected cutoff, not proof that source data is absent. The evaluation is unfiltered, so chunks from other companies can occupy top-k slots; a separate metadata-filtered run can help distinguish ranking noise from missing or stale records when metadata is complete.

## Ranked evidence by question

### A1: For the three months ended September 27, 2025, what were Apple's iPhone net sales?
- Expected answer: $49,025 million
- Annotated evidence: Apple-FY2025-Q4.pdf p1 c2
- bm25: Apple-FY2025-Q4.pdf p1 c1, Apple-FY2025-Q4.pdf p3 c1, Apple-FY2025-Q4.pdf p4 c1, Microsoft FY2025 Q4 Earnings Release p1 c10, Apple-FY2025-Q4.pdf p1 c2
- dense: Apple-FY2025-Q4.pdf p1 c2, Apple-FY2025-Q4.pdf p1 c1, Apple-FY2025-Q4.pdf p4 c1, Apple-FY2025-Q4.pdf p3 c1, Microsoft FY2025 Q4 Earnings Release p1 c3
- hybrid: Apple-FY2025-Q4.pdf p1 c1, Apple-FY2025-Q4.pdf p1 c2, Apple-FY2025-Q4.pdf p3 c1, Apple-FY2025-Q4.pdf p4 c1, Apple-FY2025-Q4.pdf p2 c1

### A2: How much Services net sales did Apple report in the September 2025 quarter?
- Expected answer: $28,750 million
- Annotated evidence: Apple-FY2025-Q4.pdf p1 c1, Apple-FY2025-Q4.pdf p1 c2
- bm25: Apple-FY2025-Q4.pdf p1 c1, Apple-FY2025-Q4.pdf p3 c1, Apple-FY2025-Q4.pdf p4 c2, Apple-FY2025-Q4.pdf p2 c1, Apple-FY2025-Q4.pdf p4 c1
- dense: Apple-FY2025-Q4.pdf p1 c1, Apple-FY2025-Q4.pdf p1 c2, Apple-FY2025-Q4.pdf p4 c1, Apple-FY2025-Q4.pdf p3 c1, Microsoft FY2025 Q4 Earnings Release p1 c14
- hybrid: Apple-FY2025-Q4.pdf p1 c1, Apple-FY2025-Q4.pdf p3 c1, Apple-FY2025-Q4.pdf p4 c1, Apple-FY2025-Q4.pdf p1 c2, Microsoft FY2025 Q4 Earnings Release p1 c3

### A3: What was Apple's total net sales for fiscal 2025?
- Expected answer: $416,161 million
- Annotated evidence: Apple-FY2025-Q4.pdf p1 c1, Apple-FY2025-Q4.pdf p1 c2
- bm25: Apple-FY2025-Q4.pdf p1 c1, NVIDIA FY2025 Q4 Earnings Release p1 c1, Microsoft FY2025 Q4 Earnings Release p1 c3, Apple-FY2025-Q4.pdf p2 c1, Microsoft FY2025 Q4 Earnings Release p1 c1
- dense: Apple-FY2025-Q4.pdf p1 c1, Apple-FY2025-Q4.pdf p1 c2, Apple-FY2025-Q4.pdf p3 c1, Apple-FY2025-Q4.pdf p4 c1, Apple-FY2025-Q4.pdf p2 c1
- hybrid: Apple-FY2025-Q4.pdf p1 c1, Apple-FY2025-Q4.pdf p1 c2, Microsoft FY2025 Q4 Earnings Release p1 c3, Apple-FY2025-Q4.pdf p2 c1, NVIDIA FY2025 Q4 Earnings Release p1 c1

### A4: Which geographic segment had Apple's highest net sales in Q4 FY2025, and how much?
- Expected answer: Americas, $44,192 million
- Annotated evidence: Apple-FY2025-Q4.pdf p1 c2
- bm25: Apple-FY2025-Q4.pdf p1 c1, NVIDIA FY2025 Q4 Earnings Release p1 c2, Apple-FY2025-Q4.pdf p4 c2, Apple-FY2025-Q4.pdf p1 c2, Apple-FY2025-Q4.pdf p4 c1
- dense: Apple-FY2025-Q4.pdf p1 c2, Apple-FY2025-Q4.pdf p1 c1, Apple-FY2025-Q4.pdf p4 c1, Microsoft FY2025 Q4 Earnings Release p1 c14, Apple-FY2025-Q4.pdf p3 c1
- hybrid: Apple-FY2025-Q4.pdf p1 c1, Apple-FY2025-Q4.pdf p1 c2, Apple-FY2025-Q4.pdf p4 c1, Apple-FY2025-Q4.pdf p3 c1, Microsoft FY2025 Q4 Earnings Release p1 c14

### A5: How much cash and cash equivalents did Apple report on September 27, 2025?
- Expected answer: $35,934 million
- Annotated evidence: Apple-FY2025-Q4.pdf p2 c1
- bm25: Apple-FY2025-Q4.pdf p3 c1, Apple-FY2025-Q4.pdf p2 c1, Apple-FY2025-Q4.pdf p1 c1, Apple-FY2025-Q4.pdf p4 c1, Apple-FY2025-Q4.pdf p3 c2
- dense: Apple-FY2025-Q4.pdf p3 c1, Apple-FY2025-Q4.pdf p2 c1, Apple-FY2025-Q4.pdf p1 c1, Apple-FY2025-Q4.pdf p4 c1, Microsoft FY2025 Q4 Earnings Release p1 c14
- hybrid: Apple-FY2025-Q4.pdf p3 c1, Apple-FY2025-Q4.pdf p2 c1, Apple-FY2025-Q4.pdf p1 c1, Apple-FY2025-Q4.pdf p4 c1, Microsoft FY2025 Q4 Earnings Release p1 c14

### M1: For Microsoft's quarter ended June 30, 2025, what was revenue and its year-over-year growth?
- Expected answer: $76.4 billion, up 18%
- Annotated evidence: Microsoft FY2025 Q4 Earnings Release p1 c1, Microsoft FY2025 Q4 Earnings Release p1 c5
- bm25: Microsoft FY2025 Q4 Earnings Release p1 c1, Microsoft FY2025 Q4 Earnings Release p1 c3, Microsoft FY2025 Q4 Earnings Release p1 c2, NVIDIA FY2025 Q4 Earnings Release p1 c5, NVIDIA FY2025 Q4 Earnings Release p1 c1
- dense: Microsoft FY2025 Q4 Earnings Release p1 c3, Microsoft FY2025 Q4 Earnings Release p1 c1, Microsoft FY2025 Q4 Earnings Release p1 c2, Microsoft FY2025 Q4 Earnings Release p1 c5, Microsoft FY2025 Q4 Earnings Release p1 c6
- hybrid: Microsoft FY2025 Q4 Earnings Release p1 c3, Microsoft FY2025 Q4 Earnings Release p1 c1, Microsoft FY2025 Q4 Earnings Release p1 c2, NVIDIA FY2025 Q4 Earnings Release p1 c1, Microsoft FY2025 Q4 Earnings Release p1 c5

### M2: How much operating income did Microsoft report in Q4 FY2025, and how much did it grow?
- Expected answer: $34.3 billion, up 23%
- Annotated evidence: Microsoft FY2025 Q4 Earnings Release p1 c1, Microsoft FY2025 Q4 Earnings Release p1 c5
- bm25: Microsoft FY2025 Q4 Earnings Release p1 c1, Microsoft FY2025 Q4 Earnings Release p1 c16, Microsoft FY2025 Q4 Earnings Release p1 c8, Microsoft FY2025 Q4 Earnings Release p1 c4, Microsoft FY2025 Q4 Earnings Release p1 c3
- dense: Microsoft FY2025 Q4 Earnings Release p1 c5, Microsoft FY2025 Q4 Earnings Release p1 c3, Microsoft FY2025 Q4 Earnings Release p1 c1, Microsoft FY2025 Q4 Earnings Release p1 c2, Microsoft FY2025 Q4 Earnings Release p1 c10
- hybrid: Microsoft FY2025 Q4 Earnings Release p1 c1, Microsoft FY2025 Q4 Earnings Release p1 c3, Microsoft FY2025 Q4 Earnings Release p1 c5, Microsoft FY2025 Q4 Earnings Release p1 c4, Microsoft FY2025 Q4 Earnings Release p1 c2

### M3: What was the year-over-year growth in Azure and other cloud services revenue in Microsoft's Q4 FY2025?
- Expected answer: 39%
- Annotated evidence: Microsoft FY2025 Q4 Earnings Release p1 c2, Microsoft FY2025 Q4 Earnings Release p1 c6
- bm25: Microsoft FY2025 Q4 Earnings Release p1 c1, Microsoft FY2025 Q4 Earnings Release p1 c2, Microsoft FY2025 Q4 Earnings Release p1 c3, NVIDIA FY2025 Q4 Earnings Release p1 c4, Microsoft FY2025 Q4 Earnings Release p1 c6
- dense: Microsoft FY2025 Q4 Earnings Release p1 c2, Microsoft FY2025 Q4 Earnings Release p1 c1, Microsoft FY2025 Q4 Earnings Release p1 c6, Microsoft FY2025 Q4 Earnings Release p1 c3, Microsoft FY2025 Q4 Earnings Release p1 c5
- hybrid: Microsoft FY2025 Q4 Earnings Release p1 c2, Microsoft FY2025 Q4 Earnings Release p1 c1, Microsoft FY2025 Q4 Earnings Release p1 c3, Microsoft FY2025 Q4 Earnings Release p1 c6, NVIDIA FY2025 Q4 Earnings Release p1 c4

### M4: What were Microsoft's More Personal Computing revenue and year-over-year growth in Q4 FY2025?
- Expected answer: $13.5 billion, up 9%
- Annotated evidence: Microsoft FY2025 Q4 Earnings Release p1 c2, Microsoft FY2025 Q4 Earnings Release p1 c6
- bm25: Microsoft FY2025 Q4 Earnings Release p1 c1, Microsoft FY2025 Q4 Earnings Release p1 c2, Microsoft FY2025 Q4 Earnings Release p1 c9, Microsoft FY2025 Q4 Earnings Release p1 c3, Microsoft FY2025 Q4 Earnings Release p1 c5
- dense: Microsoft FY2025 Q4 Earnings Release p1 c2, Microsoft FY2025 Q4 Earnings Release p1 c1, Microsoft FY2025 Q4 Earnings Release p1 c3, Microsoft FY2025 Q4 Earnings Release p1 c6, Microsoft FY2025 Q4 Earnings Release p1 c5
- hybrid: Microsoft FY2025 Q4 Earnings Release p1 c2, Microsoft FY2025 Q4 Earnings Release p1 c1, Microsoft FY2025 Q4 Earnings Release p1 c3, Microsoft FY2025 Q4 Earnings Release p1 c5, Microsoft FY2025 Q4 Earnings Release p1 c6

### M5: How much revenue did Microsoft report for fiscal 2025, and what was its growth?
- Expected answer: $281.7 billion, up 15%
- Annotated evidence: Microsoft FY2025 Q4 Earnings Release p1 c3
- bm25: Microsoft FY2025 Q4 Earnings Release p1 c2, Microsoft FY2025 Q4 Earnings Release p1 c3, Microsoft FY2025 Q4 Earnings Release p1 c1, Microsoft FY2025 Q4 Earnings Release p1 c4, NVIDIA FY2025 Q4 Earnings Release p1 c1
- dense: Microsoft FY2025 Q4 Earnings Release p1 c2, Microsoft FY2025 Q4 Earnings Release p1 c3, Microsoft FY2025 Q4 Earnings Release p1 c5, Microsoft FY2025 Q4 Earnings Release p1 c1, Microsoft FY2025 Q4 Earnings Release p1 c6
- hybrid: Microsoft FY2025 Q4 Earnings Release p1 c2, Microsoft FY2025 Q4 Earnings Release p1 c3, Microsoft FY2025 Q4 Earnings Release p1 c1, NVIDIA FY2025 Q4 Earnings Release p1 c1, Microsoft FY2025 Q4 Earnings Release p1 c15

### N1: What was NVIDIA's Q4 FY2025 revenue and year-over-year growth?
- Expected answer: $39.3 billion, up 78%
- Annotated evidence: NVIDIA FY2025 Q4 Earnings Release p1 c1, NVIDIA FY2025 Q4 Earnings Release p1 c2
- bm25: Microsoft FY2025 Q4 Earnings Release p1 c1, NVIDIA FY2025 Q4 Earnings Release p1 c5, Microsoft FY2025 Q4 Earnings Release p1 c2, Microsoft FY2025 Q4 Earnings Release p1 c3, NVIDIA FY2025 Q4 Earnings Release p1 c1
- dense: NVIDIA FY2025 Q4 Earnings Release p1 c1, NVIDIA FY2025 Q4 Earnings Release p1 c3, NVIDIA FY2025 Q4 Earnings Release p1 c9, NVIDIA FY2025 Q4 Earnings Release p1 c4, NVIDIA FY2025 Q4 Earnings Release p1 c6
- hybrid: NVIDIA FY2025 Q4 Earnings Release p1 c1, NVIDIA FY2025 Q4 Earnings Release p1 c5, NVIDIA FY2025 Q4 Earnings Release p1 c6, NVIDIA FY2025 Q4 Earnings Release p1 c4, NVIDIA FY2025 Q4 Earnings Release p1 c2

### N2: How much Data Center revenue did NVIDIA report in Q4 FY2025, and how much did it grow year over year?
- Expected answer: $35.6 billion, up 93%
- Annotated evidence: NVIDIA FY2025 Q4 Earnings Release p1 c1, NVIDIA FY2025 Q4 Earnings Release p1 c4
- bm25: Microsoft FY2025 Q4 Earnings Release p1 c1, NVIDIA FY2025 Q4 Earnings Release p1 c5, Microsoft FY2025 Q4 Earnings Release p1 c3, Microsoft FY2025 Q4 Earnings Release p1 c7, Microsoft FY2025 Q4 Earnings Release p1 c8
- dense: NVIDIA FY2025 Q4 Earnings Release p1 c1, NVIDIA FY2025 Q4 Earnings Release p1 c4, NVIDIA FY2025 Q4 Earnings Release p1 c3, NVIDIA FY2025 Q4 Earnings Release p1 c9, NVIDIA FY2025 Q4 Earnings Release p1 c6
- hybrid: NVIDIA FY2025 Q4 Earnings Release p1 c1, NVIDIA FY2025 Q4 Earnings Release p1 c5, NVIDIA FY2025 Q4 Earnings Release p1 c4, Microsoft FY2025 Q4 Earnings Release p1 c1, NVIDIA FY2025 Q4 Earnings Release p1 c3

### N3: What was NVIDIA's GAAP gross margin in Q4 FY2025, and how did it compare year over year?
- Expected answer: 73.0%, down 3.0 percentage points
- Annotated evidence: NVIDIA FY2025 Q4 Earnings Release p1 c2, NVIDIA FY2025 Q4 Earnings Release p1 c13
- bm25: NVIDIA FY2025 Q4 Earnings Release p1 c2, NVIDIA FY2025 Q4 Earnings Release p1 c5, Microsoft FY2025 Q4 Earnings Release p1 c1, NVIDIA FY2025 Q4 Earnings Release p1 c8, Microsoft FY2025 Q4 Earnings Release p1 c3
- dense: NVIDIA FY2025 Q4 Earnings Release p1 c3, NVIDIA FY2025 Q4 Earnings Release p1 c1, NVIDIA FY2025 Q4 Earnings Release p1 c9, NVIDIA FY2025 Q4 Earnings Release p1 c15, NVIDIA FY2025 Q4 Earnings Release p1 c12
- hybrid: NVIDIA FY2025 Q4 Earnings Release p1 c3, NVIDIA FY2025 Q4 Earnings Release p1 c1, NVIDIA FY2025 Q4 Earnings Release p1 c8, NVIDIA FY2025 Q4 Earnings Release p1 c2, NVIDIA FY2025 Q4 Earnings Release p1 c15

### N4: What were NVIDIA's Gaming revenues in Q4 FY2025 and the year-over-year change?
- Expected answer: $2.5 billion, down 11%
- Annotated evidence: NVIDIA FY2025 Q4 Earnings Release p1 c5
- bm25: NVIDIA FY2025 Q4 Earnings Release p1 c5, Microsoft FY2025 Q4 Earnings Release p1 c1, NVIDIA FY2025 Q4 Earnings Release p1 c2, Microsoft FY2025 Q4 Earnings Release p1 c3, Microsoft FY2025 Q4 Earnings Release p1 c5
- dense: NVIDIA FY2025 Q4 Earnings Release p1 c1, NVIDIA FY2025 Q4 Earnings Release p1 c3, NVIDIA FY2025 Q4 Earnings Release p1 c9, NVIDIA FY2025 Q4 Earnings Release p1 c4, NVIDIA FY2025 Q4 Earnings Release p1 c6
- hybrid: NVIDIA FY2025 Q4 Earnings Release p1 c5, NVIDIA FY2025 Q4 Earnings Release p1 c1, NVIDIA FY2025 Q4 Earnings Release p1 c2, NVIDIA FY2025 Q4 Earnings Release p1 c4, NVIDIA FY2025 Q4 Earnings Release p1 c6

### N5: What was NVIDIA's total fiscal 2025 revenue and year-over-year growth?
- Expected answer: $130.5 billion, up 114%
- Annotated evidence: NVIDIA FY2025 Q4 Earnings Release p1 c1, NVIDIA FY2025 Q4 Earnings Release p1 c3
- bm25: Microsoft FY2025 Q4 Earnings Release p1 c1, Microsoft FY2025 Q4 Earnings Release p1 c3, Microsoft FY2025 Q4 Earnings Release p1 c2, NVIDIA FY2025 Q4 Earnings Release p1 c5, NVIDIA FY2025 Q4 Earnings Release p1 c1
- dense: NVIDIA FY2025 Q4 Earnings Release p1 c1, NVIDIA FY2025 Q4 Earnings Release p1 c3, NVIDIA FY2025 Q4 Earnings Release p1 c9, NVIDIA FY2025 Q4 Earnings Release p1 c4, NVIDIA FY2025 Q4 Earnings Release p1 c6
- hybrid: NVIDIA FY2025 Q4 Earnings Release p1 c1, NVIDIA FY2025 Q4 Earnings Release p1 c6, NVIDIA FY2025 Q4 Earnings Release p1 c3, NVIDIA FY2025 Q4 Earnings Release p1 c4, NVIDIA FY2025 Q4 Earnings Release p1 c5

## Interpretation

Treat these scores as a small, corpus-specific diagnostic rather than a general benchmark. Scores depend on the manually chosen gold chunks and the current contents/metadata of Pinecone and the local BM25 database. The latency sample is only 15 calls per mode and is not a production load test.
