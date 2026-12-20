import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace as Obj
from unittest.mock import Mock, patch

from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, NameObject, DictionaryObject
from bm25 import search_documents
from ingest import (
    DIMENSIONS,
    MODEL,
    OPENROUTER_BASE_URL,
    CheckedEmbeddings,
    Document,
    splitter,
    connect,
    extract,
    main,
    upload,
)
from query import build_metadata_filter, generate_answer, retrieve


class IngestionTests(unittest.TestCase):
    def test_pdf(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "sample.pdf"
            writer = PdfWriter()
            writer.add_blank_page(300, 300)
            writer.write(path)
            with self.assertRaisesRegex(ValueError, "OCR"):
                extract(path)
            page = writer.add_blank_page(300, 300)
            font = DictionaryObject({NameObject(k): NameObject(v) for k, v in
                                     [("/Type", "/Font"), ("/Subtype", "/Type1"),
                                      ("/BaseFont", "/Helvetica")]})
            page["/Resources"][NameObject("/Font")] = DictionaryObject({NameObject("/F1"): font})
            stream = DecodedStreamObject()
            stream.set_data(b"BT /F1 12 Tf 20 200 Td (Annual report) Tj ET")
            page[NameObject("/Contents")] = stream
            writer.write(path)
            metadata = {
                "company": "Apple Inc.",
                "ticker": "AAPL",
                "fiscal_year": 2025,
                "fiscal_quarter": 4,
                "period_end": "2025-09-27",
            }
            rows, skipped = extract(path, metadata)
            self.assertEqual(skipped, [1])
            self.assertEqual(rows[0].metadata["page"], 2)
            self.assertEqual(rows[0].page_content, "Annual report")
            self.assertEqual(
                {key: rows[0].metadata[key] for key in metadata},
                metadata,
            )
            self.assertEqual(extract(path, metadata)[0], rows)

    def test_overlap(self):
        parts = splitter.split_text("a" * 1600)
        self.assertEqual([len(part) for part in parts], [1500, 300])

    def test_openrouter_config(self):
        embeddings = CheckedEmbeddings(
            model=MODEL, dimensions=DIMENSIONS, api_key="offline-test",
            base_url=OPENROUTER_BASE_URL, check_embedding_ctx_length=False,
        )
        self.assertEqual(
            str(embeddings.client._client.base_url).rstrip("/"),
            OPENROUTER_BASE_URL,
        )

    @patch("openai.resources.embeddings.Embeddings.create")
    def test_query_embedding_dimension(self, create):
        create.return_value = {"data": [{"embedding": [0.0] * DIMENSIONS}]}
        embeddings = CheckedEmbeddings(
            model=MODEL, dimensions=DIMENSIONS, api_key="offline-test",
            base_url=OPENROUTER_BASE_URL, check_embedding_ctx_length=False,
        )
        self.assertEqual(len(embeddings.embed_query("revenue")), DIMENSIONS)
        create.return_value = {"data": [{"embedding": [0.0]}]}
        with self.assertRaisesRegex(ValueError, "embedding count or dimension"):
            embeddings.embed_query("revenue")

    def test_retrieve(self):
        index = Mock()
        matches = [(Document(page_content="Revenue grew.", metadata={"page": 2}), 0.9)]
        with patch("query.create_embeddings", return_value=Mock()) as embeddings:
            with patch("query.PineconeVectorStore") as vector_store_type:
                vector_store = vector_store_type.return_value
                vector_store.similarity_search_with_score.return_value = matches
                self.assertEqual(
                    retrieve("revenue", index, "reports", 3, search_mode="dense"),
                    matches,
                )
        vector_store_type.assert_called_once_with(
            index=index, embedding=embeddings.return_value, namespace="reports"
        )
        vector_store.similarity_search_with_score.assert_called_once_with("revenue", k=3)

    def test_metadata_filter(self):
        metadata_filter = build_metadata_filter(
            company=" Apple Inc. ",
            ticker="AAPL",
            fiscal_year="2025",
            fiscal_quarter=4,
            period_end="2025-09-27",
        )
        self.assertEqual(metadata_filter, {
            "company": {"$eq": "Apple Inc."},
            "ticker": {"$eq": "AAPL"},
            "fiscal_year": {"$eq": 2025},
            "fiscal_quarter": {"$eq": 4},
            "period_end": {"$eq": "2025-09-27"},
        })
        self.assertEqual(build_metadata_filter(), {})
        with self.assertRaisesRegex(ValueError, "Fiscal year"):
            build_metadata_filter(fiscal_year="FY2025")
        with self.assertRaisesRegex(ValueError, "Period end"):
            build_metadata_filter(period_end="2025/09/27")

    def test_retrieve_applies_metadata_filter(self):
        metadata_filter = {"ticker": {"$eq": "AAPL"}}
        with patch("query.create_embeddings", return_value=Mock()):
            with patch("query.PineconeVectorStore") as vector_store_type:
                retrieve(
                    "revenue", Mock(), "reports", 5, metadata_filter,
                    search_mode="dense",
                )
        vector_store_type.return_value.similarity_search_with_score.assert_called_once_with(
            "revenue", k=5, filter=metadata_filter
        )

    def test_generate_answer_uses_retrieved_context(self):
        client = Mock()
        client.chat.completions.create.return_value = Obj(
            choices=[Obj(message=Obj(content="Revenue grew [1]."))]
        )
        docs = [
            (Document(page_content="Revenue increased.", metadata={
                "source": "report.pdf", "page": 2, "chunk": 1,
            }), 0.9)
        ]
        answer = generate_answer("What happened to revenue?", docs, client, "test-model")
        self.assertEqual(answer, "Revenue grew [1].")
        request = client.chat.completions.create.call_args.kwargs
        self.assertEqual(request["model"], "test-model")
        self.assertIn("Revenue increased.", request["messages"][1]["content"])
        self.assertIn("[1]", request["messages"][1]["content"])

    def test_index(self):
        pc = Mock()
        pc.has_index.return_value = False
        pc.describe_index.return_value = Obj(dimension=512, metric="cosine",
                                              status={"ready": True}, host="example")
        with self.assertRaises(ValueError):
            connect(pc, "demo", False)
        pc.create_index.assert_not_called()
        connect(pc, "demo", True)
        self.assertEqual(pc.create_index.call_args.kwargs["dimension"], 512)
        pc.has_index.return_value = True
        pc.describe_index.return_value.dimension = 1536
        with self.assertRaises(ValueError):
            connect(pc, "demo", True)

    @patch.dict("os.environ", {"OPENROUTER_API_KEY": "offline-test"})
    @patch("openai.resources.embeddings.Embeddings.create")
    def test_upload(self, create):
        index = Mock()
        index.config = Obj(host="example", api_key="offline-test")
        docs = [Document(id=str(i), page_content=str(i)) for i in range(33)]

        def embed(**kwargs):
            self.assertEqual(kwargs["model"], "amazon/titan-embed-text-v2")
            self.assertEqual(kwargs["dimensions"], 512)
            return {"data": [{"embedding": [float(t)] * 512} for t in kwargs["input"]]}

        create.side_effect = embed
        index.upsert.side_effect = lambda vectors, **kw: Obj(upserted_count=len(vectors))
        with TemporaryDirectory() as folder:
            db_path = Path(folder) / "bm25.sqlite3"
            self.assertEqual(
                upload(docs, index, "reports", "test-index", db_path),
                33,
            )
            self.assertEqual(
                len(search_documents("1", "test-index", "reports", 5, path=db_path)),
                1,
            )
        self.assertEqual(index.upsert.call_count, 2)
        first = index.upsert.call_args_list[0].kwargs
        self.assertEqual(first["namespace"], "reports")
        self.assertEqual(first["vectors"][1], ("1", [1.0] * 512, {"text": "1"}))
        index.upsert.side_effect = lambda **kw: Obj(upserted_count=0)
        with self.assertRaises(RuntimeError):
            upload(docs[:1], index, "reports")
        create.side_effect = lambda **kw: {"data": [{"embedding": [0]}]}
        with self.assertRaises(ValueError):
            upload(docs[:1], index, "reports")
        self.assertEqual(index.upsert.call_count, 3)

    def test_bm25_only_does_not_require_api_keys(self):
        docs = [Document(id="chunk-1", page_content="Annual report")]
        with patch("ingest.load_dotenv"), \
             patch("ingest.extract", return_value=(docs, [])), \
             patch("ingest.index_documents") as indexer, \
             patch("sys.argv", ["ingest.py", "report.pdf", "--bm25-only"]), \
             patch.dict("os.environ", {}, clear=True):
            main()
        indexer.assert_called_once_with(docs, "company-reports", "reports")
