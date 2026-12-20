"""Capture generated answers and evidence for a manual faithfulness review."""
import argparse
from datetime import datetime
import os
from pathlib import Path
import re

from dotenv import load_dotenv
from openai import OpenAI
from pinecone import Pinecone

from evaluate_retrieval import CASES, document_key
from ingest import OPENROUTER_BASE_URL, connect
from query import DEFAULT_CHAT_MODEL, answer_question


TOP_K = 5


def run_answers(index, client, model, index_name, namespace):
    results_by_case = []
    for case in CASES:
        answer, results = answer_question(
            case.question,
            index,
            namespace,
            client,
            model,
            TOP_K,
            search_mode="hybrid",
            index_name=index_name,
        )
        citations = extract_citations(answer)
        evidence = [document_key(document) for document, _ in results]
        cited_sources = [
            evidence[number - 1]
            for number in citations
            if 1 <= number <= len(evidence)
        ]
        results_by_case.append(
            {
                "case": case,
                "answer": answer or "No matching evidence retrieved.",
                "evidence": evidence,
                "citations": citations,
                "cited_sources": cited_sources,
                "citation_numbers_valid": bool(citations)
                and all(1 <= number <= len(evidence) for number in citations),
            }
        )
    return results_by_case


def extract_citations(answer):
    groups = re.findall(r"\[([\d,\s]+)\]", answer or "")
    return [
        int(number)
        for group in groups
        for number in re.findall(r"\d+", group)
    ]


def _format_key(key):
    if key is None:
        return "missing source/page/chunk metadata"
    return f"{key[0]} p{key[1]} c{key[2]}"


def build_report(results, index_name, namespace, model):
    lines = [
        "# Answer Faithfulness Review",
        "",
        f"**Run:** {datetime.now().astimezone().isoformat(timespec='seconds')}",
        f"**Index / namespace:** `{index_name}` / `{namespace}`",
        f"**Mode:** Hybrid; **top-k:** {TOP_K}; **model:** `{model}`",
        f"**Questions:** {len(results)}",
        "",
        "## Method and rubric",
        "",
        "The same 15 questions from `evaluate_retrieval.py` were sent through the "
        "default Hybrid answer path once each, without metadata filters. Answers below "
        "are generated from the retrieved passages. A manual faithfulness pass checks "
        "whether every factual claim is supported by those passages and whether citations "
        "point to supporting retrieved chunks. No LLM judge is used.",
        "",
        "- **Pass:** all factual claims are supported by retrieved evidence and citations.",
        "- **Partial:** the main answer is supported, but a material factual detail is "
        "unsupported, incomplete, or not properly cited.",
        "- **Fail:** the answer includes a material unsupported or contradicted claim, "
        "or gives an answer when the evidence does not support one.",
        "- Citation-number validity only checks that cited numbers refer to retrieved "
        "results; it does not establish that the cited text supports the claim.",
        "",
        "## Generated answers and evidence",
        "",
    ]
    for result in results:
        case = result["case"]
        lines.extend(
            [
                f"### {case.case_id}: {case.question}",
                "",
                f"- Expected answer: {case.expected_answer}",
                f"- Retrieved chunks (ranked): "
                f"{', '.join(_format_key(key) for key in result['evidence']) or 'none'}",
                f"- Citations in answer: "
                f"{', '.join(f'[{number}]' for number in result['citations']) or 'none'}",
                f"- Citation numbers valid: "
                f"{'yes' if result['citation_numbers_valid'] else 'no'}",
                f"- Cited chunks: "
                f"{', '.join(_format_key(key) for key in result['cited_sources']) or 'none'}",
                "",
                "**Generated answer**",
                "",
                result["answer"],
                "",
            ]
        )
    lines.extend(
        [
            "## Manual ratings",
            "",
            "| ID | Faithfulness | Answer correctness | Notes |",
            "|---|---|---|---|",
        ]
    )
    for result in results:
        lines.append(f"| {result['case'].case_id} | Pending | Pending | Pending |")
    lines.extend(
        [
            "",
            "This is a 15-answer sample of the Hybrid mode, not a statistical guarantee "
            "for all questions or retrieval modes. The manual ratings must be completed "
            "against the retrieved evidence above.",
            "",
        ]
    )
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--output",
        type=Path,
        default=Path(__file__).with_name("FAITHFULNESS_CAPTURE.md"),
    )
    args = parser.parse_args()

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
    model = os.getenv("OPENROUTER_CHAT_MODEL") or DEFAULT_CHAT_MODEL
    index = connect(
        Pinecone(api_key=os.environ["PINECONE_API_KEY"]),
        index_name,
        create=False,
    )
    client = OpenAI(
        api_key=os.environ["OPENROUTER_API_KEY"],
        base_url=OPENROUTER_BASE_URL,
    )
    results = run_answers(index, client, model, index_name, namespace)
    args.output.write_text(
        build_report(results, index_name, namespace, model),
        encoding="utf-8",
    )
    print(f"Wrote {len(results)} answer reviews to {args.output}")


if __name__ == "__main__":
    main()
