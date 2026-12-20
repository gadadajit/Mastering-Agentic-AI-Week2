"""Evaluate dense, BM25, and hybrid retrieval against annotated report chunks."""
import argparse
from dataclasses import dataclass
from datetime import datetime
import os
from pathlib import Path
import statistics
import time

from dotenv import load_dotenv
from pinecone import Pinecone

from ingest import connect
from query import retrieve


ChunkKey = tuple[str, int, int]


@dataclass(frozen=True)
class EvaluationCase:
    case_id: str
    question: str
    expected_answer: str
    gold_chunks: tuple[ChunkKey, ...]


def _gold(source, page, *chunks):
    return tuple((source, page, chunk) for chunk in chunks)


CASES = (
    EvaluationCase(
        "A1",
        "For the three months ended September 27, 2025, what were Apple's iPhone net sales?",
        "$49,025 million",
        _gold("Apple-FY2025-Q4.pdf", 1, 2),
    ),
    EvaluationCase(
        "A2",
        "How much Services net sales did Apple report in the September 2025 quarter?",
        "$28,750 million",
        _gold("Apple-FY2025-Q4.pdf", 1, 1, 2),
    ),
    EvaluationCase(
        "A3",
        "What was Apple's total net sales for fiscal 2025?",
        "$416,161 million",
        _gold("Apple-FY2025-Q4.pdf", 1, 1, 2),
    ),
    EvaluationCase(
        "A4",
        "Which geographic segment had Apple's highest net sales in Q4 FY2025, and how much?",
        "Americas, $44,192 million",
        _gold("Apple-FY2025-Q4.pdf", 1, 2),
    ),
    EvaluationCase(
        "A5",
        "How much cash and cash equivalents did Apple report on September 27, 2025?",
        "$35,934 million",
        _gold("Apple-FY2025-Q4.pdf", 2, 1),
    ),
    EvaluationCase(
        "M1",
        "For Microsoft's quarter ended June 30, 2025, what was revenue and its year-over-year growth?",
        "$76.4 billion, up 18%",
        _gold("Microsoft FY2025 Q4 Earnings Release", 1, 1, 5),
    ),
    EvaluationCase(
        "M2",
        "How much operating income did Microsoft report in Q4 FY2025, and how much did it grow?",
        "$34.3 billion, up 23%",
        _gold("Microsoft FY2025 Q4 Earnings Release", 1, 1, 5),
    ),
    EvaluationCase(
        "M3",
        "What was the year-over-year growth in Azure and other cloud services revenue in Microsoft's Q4 FY2025?",
        "39%",
        _gold("Microsoft FY2025 Q4 Earnings Release", 1, 2, 6),
    ),
    EvaluationCase(
        "M4",
        "What were Microsoft's More Personal Computing revenue and year-over-year growth in Q4 FY2025?",
        "$13.5 billion, up 9%",
        _gold("Microsoft FY2025 Q4 Earnings Release", 1, 2, 6),
    ),
    EvaluationCase(
        "M5",
        "How much revenue did Microsoft report for fiscal 2025, and what was its growth?",
        "$281.7 billion, up 15%",
        _gold("Microsoft FY2025 Q4 Earnings Release", 1, 3),
    ),
    EvaluationCase(
        "N1",
        "What was NVIDIA's Q4 FY2025 revenue and year-over-year growth?",
        "$39.3 billion, up 78%",
        _gold("NVIDIA FY2025 Q4 Earnings Release", 1, 1, 2),
    ),
    EvaluationCase(
        "N2",
        "How much Data Center revenue did NVIDIA report in Q4 FY2025, and how much did it grow year over year?",
        "$35.6 billion, up 93%",
        _gold("NVIDIA FY2025 Q4 Earnings Release", 1, 1, 4),
    ),
    EvaluationCase(
        "N3",
        "What was NVIDIA's GAAP gross margin in Q4 FY2025, and how did it compare year over year?",
        "73.0%, down 3.0 percentage points",
        _gold("NVIDIA FY2025 Q4 Earnings Release", 1, 2, 13),
    ),
    EvaluationCase(
        "N4",
        "What were NVIDIA's Gaming revenues in Q4 FY2025 and the year-over-year change?",
        "$2.5 billion, down 11%",
        _gold("NVIDIA FY2025 Q4 Earnings Release", 1, 5),
    ),
    EvaluationCase(
        "N5",
        "What was NVIDIA's total fiscal 2025 revenue and year-over-year growth?",
        "$130.5 billion, up 114%",
        _gold("NVIDIA FY2025 Q4 Earnings Release", 1, 1, 3),
    ),
)

MODES = ("bm25", "dense", "hybrid")


def document_key(document):
    """Return a stable source/page/chunk key, or None if metadata is incomplete."""
    metadata = document.metadata
    try:
        return (
            metadata["source"],
            int(metadata["page"]),
            int(metadata["chunk"]),
        )
    except (KeyError, TypeError, ValueError):
        return None


def score_case(gold_chunks, retrieved_chunks, top_k):
    gold = set(gold_chunks)
    retrieved = retrieved_chunks[:top_k]
    relevant_ranks = [
        rank
        for rank, key in enumerate(retrieved, start=1)
        if key in gold
    ]
    relevant_count = len({key for key in retrieved if key is not None} & gold)
    first_rank = relevant_ranks[0] if relevant_ranks else None
    return {
        "hit": int(first_rank is not None),
        "reciprocal_rank": 1 / first_rank if first_rank else 0.0,
        "precision": relevant_count / top_k,
        "recall": relevant_count / len(gold),
        "first_rank": first_rank,
    }


def _metrics(case_scores):
    count = len(case_scores)
    return {
        metric: sum(score[metric] for score in case_scores) / count
        for metric in ("hit", "precision", "recall", "reciprocal_rank")
    }


def _format_key(key):
    if key is None:
        return "missing source/page/chunk metadata"
    return f"{key[0]} p{key[1]} c{key[2]}"


def build_report(results, timings, top_k, index_name, namespace):
    lines = [
        "# 15-Question Retrieval Evaluation",
        "",
        f"**Run:** {datetime.now().astimezone().isoformat(timespec='seconds')}",
        f"**Index / namespace:** `{index_name}` / `{namespace}`",
        f"**Questions:** {len(CASES)}; **top-k:** {top_k}; **modes:** BM25, semantic (dense), hybrid.",
        "",
        "## Method",
        "",
        "Each question has manually annotated answer-bearing source/page/chunk references. "
        "The same questions, top-k, corpus, and no metadata filters were used for all modes. "
        "Filters are omitted because older Apple Pinecone vectors lack the newer company "
        "metadata; this also exposes cross-company ranking behavior. No LLM judge or "
        "generated answer was used to score retrieval. The evaluation "
        "measures whether the annotated evidence chunk appears in the ranked results; it "
        "does not score answer fluency or factuality.",
        "",
        "- **Hit@k:** fraction of questions with at least one annotated chunk in the top-k.",
        "- **Precision@k:** average number of annotated chunks in the top-k divided by k.",
        "- **Recall@k:** average fraction of annotated chunks retrieved.",
        "- **MRR@k:** mean reciprocal rank of the first annotated chunk, with misses scored 0.",
        "- **Median retrieval ms:** median time for the retrieval call only. Dense/hybrid "
        "include embedding/Pinecone network time; answer generation is excluded.",
        "",
        "## Aggregate scores",
        "",
        "| Mode | Hit@k | Precision@k | Recall@k | MRR@k | Median retrieval (ms) |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    metrics_by_mode = {}
    for mode in MODES:
        scores = [results[mode][case.case_id]["scores"] for case in CASES]
        metrics = _metrics(scores)
        metrics_by_mode[mode] = metrics
        median_ms = statistics.median(timings[mode]) * 1000
        lines.append(
            f"| {mode} | {metrics['hit']:.1%} | {metrics['precision']:.1%} | "
            f"{metrics['recall']:.1%} | {metrics['reciprocal_rank']:.3f} | "
            f"{median_ms:.1f} |"
        )

    lines.extend(
        [
            "",
            "## Per-question results",
            "",
            "| ID | Question | Expected answer | BM25 rank | Semantic rank | Hybrid rank |",
            "|---|---|---|---:|---:|---:|",
        ]
    )
    for case in CASES:
        ranks = [
            str(results[mode][case.case_id]["scores"]["first_rank"] or "—")
            for mode in MODES
        ]
        question = case.question.replace("|", "\\|")
        lines.append(
            f"| {case.case_id} | {question} | {case.expected_answer} | "
            f"{ranks[0]} | {ranks[1]} | {ranks[2]} |"
        )

    misses = [
        (mode, case, results[mode][case.case_id])
        for mode in MODES
        for case in CASES
        if not results[mode][case.case_id]["scores"]["hit"]
    ]
    lines.extend(["", "## Misses and failure evidence", ""])
    if not misses:
        lines.append("All three modes retrieved annotated evidence for all 15 questions.")
    else:
        for mode, case, result in misses:
            top_results = ", ".join(
                _format_key(key) for key in result["keys"][:3]
            ) or "no results"
            gold = ", ".join(_format_key(key) for key in case.gold_chunks)
            lines.append(
                f"- **{mode} / {case.case_id}:** expected {gold}; top results were "
                f"{top_results}."
            )
        lines.extend(
            [
                "",
                "These are ranking misses at the selected cutoff, not proof that the "
                "source data is absent. The evaluation is unfiltered, so chunks from "
                "other companies can occupy top-k slots; where metadata is complete, "
                "a separate filtered run can distinguish ranking noise from missing "
                "or stale records.",
            ]
        )

    lines.extend(["", "## Ranked evidence by question", ""])
    for case in CASES:
        lines.append(f"### {case.case_id}: {case.question}")
        lines.append(f"- Expected answer: {case.expected_answer}")
        lines.append(
            "- Annotated evidence: "
            + ", ".join(_format_key(key) for key in case.gold_chunks)
        )
        for mode in MODES:
            result = results[mode][case.case_id]
            ranking = ", ".join(_format_key(key) for key in result["keys"][:top_k])
            lines.append(f"- {mode}: {ranking or 'no results'}")
        lines.append("")

    lines.extend(
        [
            "## Interpretation",
            "",
            "Treat these scores as a small, corpus-specific diagnostic rather than a "
            "general benchmark. Scores depend on the manually chosen gold chunks and "
            "the current contents/metadata of Pinecone and the local BM25 database. "
            "The latency sample is only 15 calls per mode and is not a production "
            "load test.",
            "",
        ]
    )
    return "\n".join(lines), metrics_by_mode


def run_evaluation(index, index_name, namespace, top_k):
    results = {mode: {} for mode in MODES}
    timings = {mode: [] for mode in MODES}
    for mode in MODES:
        for case in CASES:
            start = time.perf_counter()
            retrieved = retrieve(
                case.question,
                index,
                namespace,
                top_k,
                search_mode=mode,
                index_name=index_name,
            )
            timings[mode].append(time.perf_counter() - start)
            keys = [document_key(document) for document, _ in retrieved]
            results[mode][case.case_id] = {
                "keys": keys,
                "scores": score_case(case.gold_chunks, keys, top_k),
            }
    return results, timings


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--top-k", type=int, default=5)
    parser.add_argument(
        "--output",
        type=Path,
        default=Path(__file__).with_name("EVALUATION_REPORT.md"),
    )
    args = parser.parse_args()
    if args.top_k < 1:
        parser.error("--top-k must be at least 1")

    load_dotenv(Path(__file__).with_name(".env"))
    missing = [
        key
        for key in ("OPENROUTER_API_KEY", "PINECONE_API_KEY")
        if not os.getenv(key)
    ]
    if missing:
        raise ValueError("Set " + ", ".join(missing) + " in .env.")

    index_name = os.getenv("PINECONE_INDEX", "company-reports")
    namespace = os.getenv("PINECONE_NAMESPACE", "reports")
    pc = Pinecone(api_key=os.environ["PINECONE_API_KEY"])
    index = connect(pc, index_name, create=False)
    results, timings = run_evaluation(index, index_name, namespace, args.top_k)
    report, metrics = build_report(
        results, timings, args.top_k, index_name, namespace
    )
    args.output.write_text(report, encoding="utf-8")
    print(f"Wrote {len(CASES)}-question report to {args.output}")
    for mode in MODES:
        values = metrics[mode]
        median_ms = statistics.median(timings[mode]) * 1000
        print(
            f"{mode}: Hit@{args.top_k}={values['hit']:.1%}, "
            f"Recall@{args.top_k}={values['recall']:.1%}, "
            f"MRR@{args.top_k}={values['reciprocal_rank']:.3f}, "
            f"median retrieval={median_ms:.1f} ms"
        )


if __name__ == "__main__":
    main()
