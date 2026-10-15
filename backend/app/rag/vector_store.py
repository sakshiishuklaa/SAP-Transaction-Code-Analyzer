from dataclasses import dataclass
from typing import Literal

from langchain_core.documents import Document as LangChainDocument
from langchain_core.vectorstores import (
    InMemoryVectorStore as LangChainInMemoryVectorStore,
)

from app.rag.embeddings import EmbeddingProvider
from app.rag.models import Chunk, RetrievedChunk


SearchScope = Literal["all", "report", "shared"]


@dataclass
class InMemoryVectorStore:
    chunks: dict[str, Chunk]

    def __init__(self, embedding_provider: EmbeddingProvider) -> None:
        self.chunks = {}
        self._store = LangChainInMemoryVectorStore(embedding_provider)

    def upsert(self, chunks: list[Chunk]) -> None:
        if not chunks:
            return

        self._store.add_documents(
            [
                LangChainDocument(
                    id=chunk.id,
                    page_content=chunk.text,
                    metadata=chunk.metadata,
                )
                for chunk in chunks
            ],
            ids=[chunk.id for chunk in chunks],
        )

        for chunk in chunks:
            self.chunks[chunk.id] = chunk

    def replace_report(self, chunks: list[Chunk], report_id: str) -> None:
        replacement_ids = {chunk.id for chunk in chunks}
        previous_ids = [
            chunk_id
            for chunk_id, chunk in self.chunks.items()
            if (
                chunk_id not in replacement_ids
                and chunk.metadata.get("report_id") == report_id
            )
        ]
        self.upsert(chunks)
        if previous_ids:
            self._store.delete(ids=previous_ids)
            for chunk_id in previous_ids:
                self.chunks.pop(chunk_id, None)

    def delete_by_report_id(self, report_id: str) -> None:
        """
        Delete only chunks belonging to the supplied uploaded report.

        Shared knowledge chunks have report_id=None and are preserved.
        """
        chunk_ids = [
            chunk_id
            for chunk_id, chunk in self.chunks.items()
            if chunk.metadata.get("report_id") == report_id
        ]
        if chunk_ids:
            self._store.delete(ids=chunk_ids)

        self.chunks = {
            chunk_id: chunk
            for chunk_id, chunk in self.chunks.items()
            if chunk.metadata.get("report_id") != report_id
        }

    def similarity_search(
        self,
        query_embedding: tuple[float, ...],
        top_k: int = 5,
        report_id: str | None = None,
        scope: SearchScope = "all",
    ) -> list[RetrievedChunk]:
        """
        Search the vector store.

        scope="all":
            Search shared SAP knowledge + current uploaded report.

        scope="report":
            Search only the current uploaded report.

        scope="shared":
            Search only application-owned shared SAP knowledge.
        """

        if top_k <= 0:
            raise ValueError(
                "top_k must be greater than zero"
            )

        if scope not in {"all", "report", "shared"}:
            raise ValueError(
                "scope must be one of: all, report, shared"
            )

        if scope == "report" and not report_id:
            raise ValueError(
                "report_id is required when scope='report'"
            )

        def matches_scope(document: LangChainDocument) -> bool:
            chunk_report_id = document.metadata.get("report_id")
            is_shared = chunk_report_id in (None, "")
            if scope == "shared":
                return is_shared
            if scope == "report":
                return chunk_report_id == report_id
            return (
                report_id is None
                or is_shared
                or chunk_report_id == report_id
            )

        matches = self._store.similarity_search_with_score_by_vector(
            list(query_embedding),
            k=top_k,
            filter=matches_scope,
        )
        return [
            RetrievedChunk(
                chunk=self.chunks[document.id],
                score=float(score),
            )
            for document, score in matches
            if document.id in self.chunks
        ]