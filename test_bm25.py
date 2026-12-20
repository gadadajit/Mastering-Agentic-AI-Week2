import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

from langchain_core.documents import Document

from bm25 import index_documents, search_documents
from query import _fuse_rankings, retrieve


class BM25Tests(unittest.TestCase):
    def test_bm25_search_filters_and_updates_chunks(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "bm25.sqlite3"
            docs = [
                Document(
                    id="apple",
                    page_content="Apple iPhone net sales reached 49,025 million.",
                    metadata={"ticker": "AAPL", "fiscal_year": 2025},
                ),
                Document(
                    id="other",
                    page_content="iPhone demand increased during the quarter.",
                    metadata={"ticker": "TSLA", "fiscal_year": 2025},
                ),
            ]
            index_documents(docs, "reports", "q4", path)

            results = search_documents(
                "iPhone net sales 49,025", "reports", "q4", 5, path=path
            )
            self.assertEqual(results[0][0].id, "apple")
            filtered = search_documents(
                "iPhone", "reports", "q4", 5,
                {"ticker": {"$eq": "AAPL"}}, path,
            )
            self.assertEqual([doc.id for doc, _ in filtered], ["apple"])

            index_documents(
                [Document(id="apple", page_content="Mac revenue grew.", metadata={"ticker": "AAPL"})],
                "reports", "q4", path,
            )
            updated = search_documents("49025", "reports", "q4", 5, path=path)
            self.assertEqual(updated, [])

    def test_bm25_requires_documents_for_namespace(self):
        with TemporaryDirectory() as folder:
            with self.assertRaisesRegex(RuntimeError, "Re-ingest"):
                search_documents(
                    "revenue", "reports", "empty", 5,
                    path=Path(folder) / "bm25.sqlite3",
                )

    def test_hybrid_fuses_and_deduplicates_rankings(self):
        common = Document(id="common", page_content="Exact revenue.", metadata={})
        dense_only = Document(id="dense", page_content="Semantic match.", metadata={})
        keyword_only = Document(id="keyword", page_content="Keyword match.", metadata={})
        results = _fuse_rankings(
            [(common, 0.9), (dense_only, 0.8)],
            [(common, -0.5), (keyword_only, -0.2)],
            3,
        )
        self.assertEqual([doc.id for doc, _ in results], ["common", "dense", "keyword"])
        self.assertEqual(results[0][1], 2 / 61)

    def test_hybrid_retrieval_uses_both_rankings_and_metadata_filter(self):
        dense = [(Document(id="dense", page_content="Semantic", metadata={}), 0.9)]
        bm25 = [(Document(id="keyword", page_content="Exact", metadata={}), -0.1)]
        metadata_filter = {"ticker": {"$eq": "AAPL"}}
        index = Mock()
        with patch("query._retrieve_dense", return_value=dense) as dense_search:
            with patch("query.search_documents", return_value=bm25) as bm25_search:
                results = retrieve(
                    "AAPL revenue", index, "reports", 2, metadata_filter,
                    "hybrid", "company-reports", "/tmp/bm25-test.sqlite3",
                )
        self.assertEqual([doc.id for doc, _ in results], ["dense", "keyword"])
        dense_search.assert_called_once_with(
            "AAPL revenue", index, "reports", 8, metadata_filter
        )
        bm25_search.assert_called_once_with(
            "AAPL revenue", "company-reports", "reports", 8,
            metadata_filter, "/tmp/bm25-test.sqlite3",
        )


if __name__ == "__main__":
    unittest.main()
