"""Local SQLite FTS5 index for BM25 keyword retrieval."""
from contextlib import closing
import json
import os
from pathlib import Path
import re
import sqlite3

from langchain_core.documents import Document


DEFAULT_DB_PATH = Path(__file__).with_name(".bm25.sqlite3")
_TOKEN_PATTERN = re.compile(r"[^\W_]+", re.UNICODE)
_FILTER_FIELDS = {"company", "ticker", "fiscal_year", "fiscal_quarter", "period_end"}


def database_path(path=None):
    return Path(path or os.getenv("BM25_DB_PATH") or DEFAULT_DB_PATH)


def _connect(path=None):
    db_path = database_path(path)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(db_path)
    connection.row_factory = sqlite3.Row
    connection.executescript(
        """
        CREATE TABLE IF NOT EXISTS chunks (
            rowid INTEGER PRIMARY KEY,
            index_name TEXT NOT NULL,
            namespace TEXT NOT NULL,
            chunk_id TEXT NOT NULL,
            content TEXT NOT NULL,
            metadata TEXT NOT NULL,
            UNIQUE(index_name, namespace, chunk_id)
        );
        CREATE VIRTUAL TABLE IF NOT EXISTS chunks_fts USING fts5(
            content, content='chunks', content_rowid='rowid'
        );
        CREATE TRIGGER IF NOT EXISTS chunks_ai AFTER INSERT ON chunks BEGIN
            INSERT INTO chunks_fts(rowid, content) VALUES (new.rowid, new.content);
        END;
        CREATE TRIGGER IF NOT EXISTS chunks_ad AFTER DELETE ON chunks BEGIN
            INSERT INTO chunks_fts(chunks_fts, rowid, content)
            VALUES ('delete', old.rowid, old.content);
        END;
        CREATE TRIGGER IF NOT EXISTS chunks_au AFTER UPDATE ON chunks BEGIN
            INSERT INTO chunks_fts(chunks_fts, rowid, content)
            VALUES ('delete', old.rowid, old.content);
            INSERT INTO chunks_fts(rowid, content) VALUES (new.rowid, new.content);
        END;
        """
    )
    return connection


def index_documents(documents, index_name, namespace, path=None):
    """Idempotently add or update documents in the local lexical index."""
    with closing(_connect(path)) as connection, connection:
        connection.executemany(
            """
            INSERT INTO chunks(index_name, namespace, chunk_id, content, metadata)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(index_name, namespace, chunk_id) DO UPDATE SET
                content=excluded.content, metadata=excluded.metadata
            """,
            [
                (
                    index_name,
                    namespace,
                    doc.id,
                    doc.page_content,
                    json.dumps(doc.metadata, ensure_ascii=False),
                )
                for doc in documents
            ],
        )


def search_documents(question, index_name, namespace, top_k, metadata_filter=None,
                     path=None):
    """Return BM25-ranked documents and their native SQLite FTS5 scores."""
    if top_k < 1:
        raise ValueError("top_k must be at least 1.")

    terms = list(dict.fromkeys(_TOKEN_PATTERN.findall(question)))
    query = " OR ".join(f'"{term}"' for term in terms)

    with closing(_connect(path)) as connection:
        count = connection.execute(
            "SELECT count(*) FROM chunks WHERE index_name=? AND namespace=?",
            (index_name, namespace),
        ).fetchone()[0]
        if not count:
            raise RuntimeError(
                "The local BM25 index is empty for this Pinecone index/namespace. "
                "Re-ingest its PDFs to enable BM25 search."
            )
        if not query:
            return []

        clauses = ["chunks_fts MATCH ?", "chunks.index_name=?", "chunks.namespace=?"]
        parameters = [query, index_name, namespace]
        for field, condition in (metadata_filter or {}).items():
            if (
                field not in _FILTER_FIELDS
                or not isinstance(condition, dict)
                or set(condition) != {"$eq"}
            ):
                raise ValueError(f"Unsupported BM25 metadata filter: {field}")
            clauses.append(f"json_extract(chunks.metadata, '$.{field}') = ?")
            parameters.append(condition["$eq"])
        parameters.append(top_k)

        rows = connection.execute(
            f"""
            SELECT chunks.chunk_id, chunks.content, chunks.metadata,
                   bm25(chunks_fts) AS score
            FROM chunks_fts
            JOIN chunks ON chunks.rowid=chunks_fts.rowid
            WHERE {" AND ".join(clauses)}
            ORDER BY score
            LIMIT ?
            """,
            parameters,
        ).fetchall()

    return [
        (
            Document(
                id=row["chunk_id"],
                page_content=row["content"],
                metadata=json.loads(row["metadata"]),
            ),
            row["score"],
        )
        for row in rows
    ]
