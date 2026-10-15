import pytest

from app.rag.chunking import chunk_text
from app.rag.embeddings import EmbeddingProvider
from app.rag.ingestion import ingest_html_report
from app.rag.models import Chunk
from app.rag.retrieval import RetrievalService
from app.rag.vector_store import InMemoryVectorStore


class FakeEmbeddingProvider(EmbeddingProvider):
    terms = ("requested", "date", "va01", "order", "material", "sales")

    def embed(self, texts):
        return [
            tuple(
                [int(term in text.lower().split()) for term in self.terms]
                + [1]
            )
            for text in texts
        ]


def test_chunking_retains_overlap():
    chunks = chunk_text("one two three four five six", chunk_size=3, chunk_overlap=1)
    assert chunks == ["one two three", "three four five", "five six"]


def test_ingestion_retains_report_metadata():
    documents = ingest_html_report(
        "<html><body><h1>Order</h1><p>Material 100</p></body></html>",
        "report.html",
        "report-1",
    )
    assert documents
    assert documents[0].document_name == "report.html"
    assert documents[0].report_id == "report-1"


def test_retrieval_returns_relevant_metadata():
    service = RetrievalService(embedding_provider=FakeEmbeddingProvider())
    documents = ingest_html_report(
        "<html><body><h1>VA01 Order</h1><p>Requested date is in the past.</p></body></html>",
        "report.html",
        "report-1",
    )
    from app.rag.chunking import chunk_documents

    chunks = chunk_documents(documents, chunk_size=20, chunk_overlap=2)
    service.vector_store.upsert(chunks)
    results = service.retrieve("requested date", top_k=1)
    assert results
    assert results[0].chunk.metadata["report_id"] == "report-1"


def test_vector_store_preserves_report_scopes_and_deletion():
    store = InMemoryVectorStore(FakeEmbeddingProvider())
    store.upsert(
        [
            Chunk("shared", "shared knowledge", {"report_id": None}),
            Chunk("current", "current report", {"report_id": "current"}),
            Chunk("other", "other report", {"report_id": "other"}),
        ]
    )

    query_embedding = FakeEmbeddingProvider().embed(["shared knowledge"])[0]
    all_results = store.similarity_search(
        query_embedding,
        report_id="current",
    )
    assert {result.chunk.id for result in all_results} == {"shared", "current"}
    assert {
        result.chunk.id
        for result in store.similarity_search(
            query_embedding,
            report_id="current",
            scope="report",
        )
    } == {"current"}
    assert {
        result.chunk.id
        for result in store.similarity_search(
            query_embedding,
            scope="shared",
        )
    } == {"shared"}

    store.delete_by_report_id("current")
    assert set(store.chunks) == {"shared", "other"}


def test_report_replacement_removes_previous_chunks():
    store = InMemoryVectorStore(FakeEmbeddingProvider())
    store.upsert([Chunk("old", "old report", {"report_id": "report"})])

    store.replace_report(
        [Chunk("new", "new report", {"report_id": "report"})],
        "report",
    )

    assert set(store.chunks) == {"new"}
    assert [
        result.chunk.id
        for result in store.similarity_search(
            FakeEmbeddingProvider().embed(["report"])[0],
            report_id="report",
            scope="report",
        )
    ] == ["new"]


def test_report_replacement_keeps_old_chunks_if_embedding_fails():
    class FailingEmbeddingProvider(FakeEmbeddingProvider):
        def embed(self, texts):
            inputs = list(texts)
            if "cannot embed" in inputs:
                raise RuntimeError("embedding failed")
            return super().embed(inputs)

    store = InMemoryVectorStore(FailingEmbeddingProvider())
    existing = Chunk("old", "existing report", {"report_id": "report"})
    store.upsert([existing])

    with pytest.raises(RuntimeError, match="embedding failed"):
        store.replace_report(
            [Chunk("new", "cannot embed", {"report_id": "report"})],
            "report",
        )

    assert store.chunks == {"old": existing}
