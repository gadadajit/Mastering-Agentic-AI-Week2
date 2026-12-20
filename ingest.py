"""Ingest one text-based PDF into a Pinecone namespace."""
import argparse
from datetime import date
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import sys

from dotenv import load_dotenv
from bm25 import index_documents
from langchain_core.document_loaders import BaseLoader
from pypdf import PdfReader
from langchain_core.documents import Document
from langchain_openai import OpenAIEmbeddings
from langchain_pinecone import PineconeVectorStore
from langchain_text_splitters import RecursiveCharacterTextSplitter
from pinecone import Pinecone, ServerlessSpec


MODEL = "amazon/titan-embed-text-v2"
DIMENSIONS = 512
BATCH = 32
OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1"


splitter = RecursiveCharacterTextSplitter(chunk_size=1500, chunk_overlap=200,
                                           separators=[" ", ""])


class PDFPageLoader(BaseLoader):
    """Yield one LangChain document per physical page, including blank pages."""
    def __init__(self, path, metadata=None):
        self.path = path
        self.metadata = metadata or {}

    def lazy_load(self):
        with self.path.open("rb") as stream:
            digest = hashlib.file_digest(stream, "sha256").hexdigest()
            stream.seek(0)
            reader = PdfReader(stream)
            if reader.is_encrypted and not reader.decrypt(""):
                raise ValueError("Supply an unlocked PDF.")
            for page_no, page in enumerate(reader.pages, 1):
                text = " ".join(page.extract_text().replace("\x00", " ").split())
                yield Document(page_content=text, metadata={
                    **self.metadata,
                    "source": self.path.name, "document_id": digest, "page": page_no,
                })


def extract(path, metadata=None):
    docs, skipped = [], []
    for page in PDFPageLoader(path, metadata).lazy_load():
        page_no = page.metadata["page"]
        if not page.page_content:
            skipped.append(page_no)
            continue
        for number, doc in enumerate(splitter.split_documents([page]), 1):
            doc.metadata["chunk"] = number
            doc.id = f"{doc.metadata['document_id']}:{page_no}:{number}"
            docs.append(doc)
    if not docs:
        raise ValueError("No text found. Run OCR on scanned PDFs first.")
    return docs, skipped


def parse_period_end(value):
    try:
        parsed = date.fromisoformat(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("Use YYYY-MM-DD for --period-end.") from exc
    if parsed.isoformat() != value:
        raise argparse.ArgumentTypeError("Use YYYY-MM-DD for --period-end.")
    return parsed.isoformat()


def connect(pc, name, create):
    if not pc.has_index(name):
        if not create:
            raise ValueError(f"Index {name} is missing. Use --create-index to create it.")
        pc.create_index(name=name, dimension=DIMENSIONS, metric="cosine",
                        spec=ServerlessSpec(cloud="aws", region="us-east-1"), timeout=120)
    info = pc.describe_index(name)
    if info.dimension != DIMENSIONS or info.metric != "cosine":
        raise ValueError("Use a 512-dimensional cosine index. Existing index unchanged.")
    if not info.status["ready"]:
        raise ValueError("Index is still initializing. Retry shortly.")
    return pc.Index(host=info.host)


class CheckedEmbeddings(OpenAIEmbeddings):
    def embed_documents(self, texts, **kwargs):
        vectors = super().embed_documents(texts, **kwargs)
        if len(vectors) != len(texts) or any(len(v) != DIMENSIONS for v in vectors):
            raise ValueError("Unexpected embedding count or dimension.")
        return vectors

def create_embeddings():
    return CheckedEmbeddings(
        model=MODEL,
        dimensions=DIMENSIONS,
        timeout=60,
        chunk_size=BATCH,
        check_embedding_ctx_length=False,
        api_key=os.environ["OPENROUTER_API_KEY"],
        base_url=OPENROUTER_BASE_URL,
    )


class CheckedIndex:
    """Check the synchronous write count before LangChain discards the response."""
    def __init__(self, index):
        self.index = index
        self.config = index.config

    def upsert(self, *, vectors, **kwargs):
        result = self.index.upsert(vectors=vectors, **kwargs)
        if result.upserted_count != len(vectors):
            raise RuntimeError("Incomplete Pinecone write. Retry the same file.")
        return result


def upload(docs, index, namespace, index_name="company-reports", bm25_db_path=None):
    store = PineconeVectorStore(index=CheckedIndex(index), embedding=create_embeddings(),
                                namespace=namespace)
    total = 0
    for offset in range(0, len(docs), BATCH):
        batch = docs[offset:offset + BATCH]
        store.add_documents(batch, ids=[doc.id for doc in batch], async_req=False)
        total += len(batch)
        print(f"Stored {total}/{len(docs)} vectors in {namespace}", file=sys.stderr)
    index_documents(docs, index_name, namespace, bm25_db_path)
    return total


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pdf", type=Path)
    parser.add_argument("--preview", action="store_true", help="Print JSON lines locally and exit")
    parser.add_argument(
        "--bm25-only", action="store_true",
        help="Index locally for BM25 without calling OpenRouter or Pinecone",
    )
    parser.add_argument("--create-index", action="store_true", help="Create missing AWS us-east-1 index")
    parser.add_argument("--company", help="Company name to store as chunk metadata")
    parser.add_argument("--ticker", help="Stock ticker to store as chunk metadata")
    parser.add_argument("--fiscal-year", type=int, help="Fiscal year to store as chunk metadata")
    parser.add_argument("--fiscal-quarter", type=int, choices=range(1, 5),
                        help="Fiscal quarter (1-4) to store as chunk metadata")
    parser.add_argument("--period-end", type=parse_period_end,
                        help="Reporting period end date (YYYY-MM-DD)")
    args = parser.parse_args()
    metadata = {
        key: value for key, value in {
            "company": args.company,
            "ticker": args.ticker,
            "fiscal_year": args.fiscal_year,
            "fiscal_quarter": args.fiscal_quarter,
            "period_end": args.period_end,
        }.items() if value is not None
    }
    docs, skipped = extract(args.pdf, metadata)
    print(f"{len(docs)} chunks from {args.pdf.name}", file=sys.stderr)
    if skipped:
        print(f"Skipped pages without text: {skipped}", file=sys.stderr)
    if args.preview and args.bm25_only:
        parser.error("--preview and --bm25-only cannot be used together.")
    if args.preview:
        for doc in docs:
            row = {"id": doc.id, "metadata": dict(doc.metadata, text=doc.page_content)}
            print(json.dumps(row, ensure_ascii=False))
        return
    load_dotenv(Path(__file__).with_name(".env"))
    name = os.getenv("PINECONE_INDEX", "company-reports")
    namespace = os.getenv("PINECONE_NAMESPACE", "reports")
    if args.bm25_only:
        index_documents(docs, name, namespace)
        print(f"Indexed {len(docs)} chunks locally for BM25 in {namespace}", file=sys.stderr)
        return
    missing = [k for k in ("OPENROUTER_API_KEY", "PINECONE_API_KEY") if not os.getenv(k)]
    if missing:
        raise ValueError("Set " + ", ".join(missing) + " in .env or use --preview.")
    pc = Pinecone(api_key=os.environ["PINECONE_API_KEY"])
    index = connect(pc, name, args.create_index)
    upload(docs, index, namespace, name)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, RuntimeError, sqlite3.Error) as exc:
        sys.exit(str(exc))
    except Exception as exc:
        sys.exit(f"{type(exc).__name__}: check PDF, credentials, quotas and connectivity.")
