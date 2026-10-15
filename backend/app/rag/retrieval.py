import logging
from functools import lru_cache
from pathlib import Path
from typing import Any

from app.rag.chunking import chunk_documents
from app.rag.embeddings import (
    EmbeddingProvider,
    OllamaEmbeddingProvider,
)
from app.rag.ingestion import ingest_file
from app.rag.models import RetrievedChunk
from app.rag.sap_va01_knowledge import SAP_VA01_KNOWLEDGE
from app.rag.vector_store import InMemoryVectorStore

logger = logging.getLogger(__name__)


class RetrievalService:
    """
    Retrieval service for:

    1. Uploaded SAP VA01 reports
    2. Built-in SAP VA01 knowledge

    Report evidence and SAP knowledge are deliberately kept separate.
    """

    def __init__(
        self,
        embedding_provider: EmbeddingProvider | None = None,
        vector_store: InMemoryVectorStore | None = None,
    ) -> None:

        self.embedding_provider = (
            embedding_provider
            or OllamaEmbeddingProvider()
        )

        self.vector_store = (
            vector_store
            or InMemoryVectorStore(self.embedding_provider)
        )

        self._sap_knowledge_indexed = False

        self._index_builtin_sap_knowledge()

    # ================================================================
    # BUILT-IN SAP KNOWLEDGE
    # ================================================================

    def _index_builtin_sap_knowledge(self) -> None:
        """
        Index application-owned SAP VA01 knowledge once.

        Built-in SAP knowledge uses report_id=None and therefore
        remains shared across uploaded reports.
        """

        if self._sap_knowledge_indexed:
            return

        if not SAP_VA01_KNOWLEDGE:
            logger.warning(
                "sap_knowledge_base_empty"
            )

            self._sap_knowledge_indexed = True
            return

        chunks = chunk_documents(
            SAP_VA01_KNOWLEDGE,
            chunk_size=500,
            chunk_overlap=50,
        )

        if not chunks:
            logger.warning(
                "sap_knowledge_chunks_empty"
            )

            self._sap_knowledge_indexed = True
            return

        logger.info(
            "sap_knowledge_embedding_started chunks=%s",
            len(chunks),
        )

        self.vector_store.upsert(
            chunks
        )

        self._sap_knowledge_indexed = True

        logger.info(
            "sap_knowledge_indexed documents=%s chunks=%s",
            len(SAP_VA01_KNOWLEDGE),
            len(chunks),
        )

    # ================================================================
    # UPLOADED REPORT INGESTION
    # ================================================================

    def ingest_report(
        self,
        path: Path,
        report_id: str,
    ) -> int:

        logger.info(
            "report_ingestion_started report_id=%s file=%s",
            report_id,
            path.name,
        )

        documents = ingest_file(
            path,
            report_id,
        )

        chunks = chunk_documents(
            documents
        )

        if not chunks:

            self.vector_store.delete_by_report_id(
                report_id
            )

            logger.warning(
                "report_ingestion_empty report_id=%s",
                report_id,
            )

            return 0

        logger.info(
            "report_embedding_started "
            "report_id=%s chunks=%s",
            report_id,
            len(chunks),
        )
        self.vector_store.replace_report(chunks, report_id)

        logger.info(
            "report_ingestion_completed "
            "report_id=%s documents=%s chunks=%s",
            report_id,
            len(documents),
            len(chunks),
        )

        return len(chunks)

    # ================================================================
    # REPORT RETRIEVAL
    # ================================================================

    def retrieve_report_evidence(
        self,
        query: str,
        report_id: str,
        top_k: int = 5,
    ) -> list[RetrievedChunk]:

        if not query.strip():
            raise ValueError(
                "query must not be empty"
            )

        if not report_id:
            raise ValueError(
                "report_id must not be empty"
            )

        if top_k <= 0:
            raise ValueError(
                "top_k must be greater than zero"
            )

        query_embedding = (
            self.embedding_provider.embed(
                [query]
            )[0]
        )

        results = (
            self.vector_store.similarity_search(
                query_embedding=query_embedding,
                top_k=top_k,
                report_id=report_id,
                scope="report",
            )
        )

        logger.debug(
            "report_retrieval_completed "
            "report_id=%s top_k=%s results=%s",
            report_id,
            top_k,
            len(results),
        )

        return results

    # ================================================================
    # BATCH REPORT RETRIEVAL
    # ================================================================

    def retrieve_report_evidence_batch(
        self,
        queries: list[str],
        report_id: str,
        top_k: int = 5,
    ) -> list[list[RetrievedChunk]]:

        if not report_id:
            raise ValueError(
                "report_id must not be empty"
            )

        if top_k <= 0:
            raise ValueError(
                "top_k must be greater than zero"
            )

        cleaned_queries = [
            query.strip()
            for query in queries
            if query and query.strip()
        ]

        if not cleaned_queries:
            return []

        logger.info(
            "batch_report_embedding_started "
            "report_id=%s queries=%s",
            report_id,
            len(cleaned_queries),
        )

        query_embeddings = (
            self.embedding_provider.embed(
                cleaned_queries
            )
        )

        all_results: list[
            list[RetrievedChunk]
        ] = []

        for query_embedding in query_embeddings:

            results = (
                self.vector_store.similarity_search(
                    query_embedding=query_embedding,
                    top_k=top_k,
                    report_id=report_id,
                    scope="report",
                )
            )

            all_results.append(
                results
            )

        logger.info(
            "batch_report_retrieval_completed "
            "report_id=%s queries=%s",
            report_id,
            len(all_results),
        )

        return all_results

    # ================================================================
    # SAP KNOWLEDGE RETRIEVAL
    # ================================================================

    def retrieve_sap_knowledge(
        self,
        query: str,
        top_k: int = 3,
    ) -> list[RetrievedChunk]:

        if not query.strip():
            raise ValueError(
                "query must not be empty"
            )

        if top_k <= 0:
            raise ValueError(
                "top_k must be greater than zero"
            )

        query_embedding = (
            self.embedding_provider.embed(
                [query]
            )[0]
        )

        results = (
            self.vector_store.similarity_search(
                query_embedding=query_embedding,
                top_k=top_k,
                report_id=None,
                scope="shared",
            )
        )

        logger.debug(
            "sap_knowledge_retrieval_completed "
            "top_k=%s results=%s",
            top_k,
            len(results),
        )

        return results

    # ================================================================
    # BATCH SAP KNOWLEDGE RETRIEVAL
    # ================================================================

    def retrieve_sap_knowledge_batch(
        self,
        queries: list[str],
        top_k: int = 2,
    ) -> list[list[RetrievedChunk]]:

        if top_k <= 0:
            raise ValueError(
                "top_k must be greater than zero"
            )

        cleaned_queries = [
            query.strip()
            for query in queries
            if query and query.strip()
        ]

        if not cleaned_queries:
            return []

        logger.info(
            "batch_sap_knowledge_embedding_started "
            "queries=%s",
            len(cleaned_queries),
        )

        query_embeddings = (
            self.embedding_provider.embed(
                cleaned_queries
            )
        )

        all_results: list[
            list[RetrievedChunk]
        ] = []

        for query_embedding in query_embeddings:

            results = (
                self.vector_store.similarity_search(
                    query_embedding=query_embedding,
                    top_k=top_k,
                    report_id=None,
                    scope="shared",
                )
            )

            all_results.append(
                results
            )

        logger.info(
            "batch_sap_knowledge_retrieval_completed "
            "queries=%s",
            len(all_results),
        )

        return all_results

    # ================================================================
    # BACKWARD-COMPATIBLE GENERAL RETRIEVAL
    # ================================================================

    def retrieve(
        self,
        query: str,
        top_k: int = 5,
        report_id: str | None = None,
    ) -> list[RetrievedChunk]:

        if not query.strip():
            raise ValueError(
                "query must not be empty"
            )

        if top_k <= 0:
            raise ValueError(
                "top_k must be greater than zero"
            )

        query_embedding = (
            self.embedding_provider.embed(
                [query]
            )[0]
        )

        results = (
            self.vector_store.similarity_search(
                query_embedding=query_embedding,
                top_k=top_k,
                report_id=report_id,
                scope="all",
            )
        )

        logger.debug(
            "retrieval_completed "
            "report_id=%s top_k=%s results=%s",
            report_id,
            top_k,
            len(results),
        )

        return results


@lru_cache
def get_retrieval_service() -> RetrievalService:
    return RetrievalService()