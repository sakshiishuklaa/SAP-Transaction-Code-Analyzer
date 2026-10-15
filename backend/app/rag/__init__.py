"""Retrieval-augmented generation infrastructure for report content."""

from app.rag.retrieval import RetrievalService, get_retrieval_service

__all__ = ["RetrievalService", "get_retrieval_service"]
