import re
from uuid import uuid4

from app.rag.models import Chunk, Document


def chunk_text(text: str, chunk_size: int = 800, chunk_overlap: int = 120) -> list[str]:
    """Split text into word-boundary chunks while retaining a small context overlap."""
    if chunk_size <= 0:
        raise ValueError("chunk_size must be greater than zero")
    if chunk_overlap < 0 or chunk_overlap >= chunk_size:
        raise ValueError("chunk_overlap must be non-negative and smaller than chunk_size")

    words = re.findall(r"\S+", text)
    chunks: list[str] = []
    start = 0
    while start < len(words):
        end = min(start + chunk_size, len(words))
        chunks.append(" ".join(words[start:end]))
        if end == len(words):
            break
        start = end - chunk_overlap
    return chunks


def chunk_documents(
    documents: list[Document], chunk_size: int = 800, chunk_overlap: int = 120
) -> list[Chunk]:
    chunks: list[Chunk] = []
    for document in documents:
        for index, text in enumerate(chunk_text(document.text, chunk_size, chunk_overlap)):
            metadata = {
                "source": document.source,
                "document_name": document.document_name,
                "report_id": document.report_id,
                "section": document.section,
                "page": document.page,
                "step": document.step,
                "chunk_index": index,
                **document.metadata,
            }
            chunks.append(Chunk(id=uuid4().hex, text=text, metadata=metadata))
    return chunks
