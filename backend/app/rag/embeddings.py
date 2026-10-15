
import json
import logging
from collections.abc import Iterable
from urllib import error, request

from langchain_core.embeddings import Embeddings

from app.core.config import get_settings

logger = logging.getLogger(__name__)


class EmbeddingProvider(Embeddings):
    def embed(self, texts: Iterable[str]) -> list[tuple[float, ...]]:
        raise NotImplementedError

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        vectors = self.embed(texts)
        if len(vectors) != len(texts):
            raise ValueError("Each document must have exactly one embedding")
        return [list(vector) for vector in vectors]

    def embed_query(self, text: str) -> list[float]:
        return list(self.embed([text])[0])


class OllamaEmbeddingProvider(EmbeddingProvider):
    """Generate semantic embeddings using Ollama's local embedding API."""

    def __init__(
        self,
        base_url: str | None = None,
        model: str | None = None,
        timeout_seconds: float | None = None,
    ) -> None:
        settings = get_settings()

        self.base_url = (
            base_url or settings.llm_base_url
        ).rstrip("/")
        self.model = model or settings.embedding_model
        self.timeout_seconds = (
            timeout_seconds or settings.embedding_timeout_seconds
        )

    def embed(self, texts: Iterable[str]) -> list[tuple[float, ...]]:
        inputs = [text.strip() for text in texts]

        if not inputs:
            return []

        if any(not text for text in inputs):
            raise ValueError("Embedding input text must not be empty")

        payload = json.dumps(
            {
                "model": self.model,
                "input": inputs,
            }
        ).encode("utf-8")

        req = request.Request(
            f"{self.base_url}/api/embed",
            data=payload,
            headers={"Content-Type": "application/json"},
            method="POST",
        )

        try:
            with request.urlopen(
                req,
                timeout=self.timeout_seconds,
            ) as response:
                result = json.loads(response.read().decode("utf-8"))

        except error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")
            logger.error(
                "ollama_embedding_http_error status=%s detail=%s",
                exc.code,
                detail[:500],
            )
            raise RuntimeError(
                f"Ollama embedding request failed with HTTP {exc.code}"
            ) from exc

        except error.URLError as exc:
            logger.error("ollama_embedding_connection_error: %s", exc)
            raise RuntimeError(
                "Could not connect to Ollama for embeddings. "
                "Check that Ollama is running."
            ) from exc

        embeddings = result.get("embeddings")

        if not isinstance(embeddings, list) or len(embeddings) != len(inputs):
            raise RuntimeError(
                "Ollama returned an unexpected number of embeddings"
            )

        vectors: list[tuple[float, ...]] = []

        for embedding in embeddings:
            if not isinstance(embedding, list) or not embedding:
                raise RuntimeError(
                    "Ollama returned an empty or invalid embedding"
                )

            try:
                vector = tuple(float(value) for value in embedding)
            except (TypeError, ValueError) as exc:
                raise RuntimeError(
                    "Ollama returned a non-numeric embedding"
                ) from exc

            if not all(
                value == value
                and abs(value) != float("inf")
                for value in vector
            ):
                raise RuntimeError(
                    "Ollama returned a non-finite embedding value"
                )

            vectors.append(vector)

        dimensions = {len(vector) for vector in vectors}

        if len(dimensions) != 1:
            raise RuntimeError(
                "Ollama returned embeddings with inconsistent dimensions"
            )

        logger.debug(
            "ollama_embeddings_generated count=%s dimensions=%s model=%s",
            len(vectors),
            len(vectors[0]),
            self.model,
        )

        return vectors