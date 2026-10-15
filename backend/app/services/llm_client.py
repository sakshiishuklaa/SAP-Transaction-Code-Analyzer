
import json
import logging
import time
from collections.abc import Callable
from urllib import error, request

from app.core.config import get_settings
from pydantic import SecretStr

logger = logging.getLogger(__name__)


class LLMConfigurationError(RuntimeError):
    pass


class LLMResponseError(RuntimeError):
    pass


class OllamaClient:
    """Client for Ollama's local chat API."""

    def __init__(
        self,
        base_url: str,
        model: str,
        timeout: float = 120,
        api_key: SecretStr | str | None = None,
    ):
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.timeout = timeout

        if isinstance(api_key, str):
            self.api_key = SecretStr(api_key) if api_key else None
        else:
            self.api_key = api_key

    def complete_json(
        self,
        system_prompt: str,
        user_prompt: str,
    ) -> dict:

        started_at = time.perf_counter()

        payload = json.dumps(
            {
                "model": self.model,
                "stream": False,
                "format": "json",
                "keep_alive": "5m",
                "messages": [
                    {
                        "role": "system",
                        "content": system_prompt,
                    },
                    {
                        "role": "user",
                        "content": user_prompt,
                    },
                ],
            },
            ensure_ascii=False,
        ).encode("utf-8")

        http_request = request.Request(
            f"{self.base_url}/api/chat",
            data=payload,
            headers={"Content-Type": "application/json"},
            method="POST",
        )

        if self.api_key and self.api_key.get_secret_value():
            http_request.add_header(
                "Authorization",
                f"Bearer {self.api_key.get_secret_value()}",
            )

        try:
            with request.urlopen(
                http_request,
                timeout=self.timeout,
            ) as response:
                response_body = response.read().decode("utf-8")
                body = json.loads(response_body)

        except error.HTTPError as exc:
            logger.warning(
                "Ollama HTTP error: status=%s model=%s",
                exc.code,
                self.model,
            )
            exc.close()
            raise LLMResponseError(
                f"LLM service returned HTTP {exc.code}."
            ) from exc

        except error.URLError as exc:
            logger.warning(
                "Could not connect to Ollama: model=%s",
                self.model,
            )
            raise LLMResponseError(
                "Could not connect to the configured LLM service."
            ) from exc

        except TimeoutError as exc:
            logger.warning(
                "Ollama request timed out: model=%s timeout=%s",
                self.model,
                self.timeout,
            )
            raise LLMResponseError(
                "Ollama request timed out."
            ) from exc

        except json.JSONDecodeError as exc:
            raise LLMResponseError(
                "Ollama returned an invalid response."
            ) from exc

        try:
            content = body["message"]["content"]
            result = json.loads(content)

        except (KeyError, TypeError, json.JSONDecodeError) as exc:
            raise LLMResponseError(
                "Ollama returned invalid structured analysis."
            ) from exc

        if not isinstance(result, dict):
            raise LLMResponseError(
                "Ollama returned an invalid structured analysis."
            )

        elapsed = time.perf_counter() - started_at

        logger.info(
            "ollama_request_completed model=%s duration_seconds=%.2f",
            self.model,
            elapsed,
        )

        return result

    def stream_json(
        self,
        system_prompt: str,
        user_prompt: str,
        on_chunk: Callable[[str], None],
    ) -> dict:
        started_at = time.perf_counter()
        payload = json.dumps(
            {
                "model": self.model,
                "stream": True,
                "format": "json",
                "keep_alive": "5m",
                "messages": [
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
            },
            ensure_ascii=False,
        ).encode("utf-8")
        http_request = request.Request(
            f"{self.base_url}/api/chat",
            data=payload,
            headers={"Content-Type": "application/json"},
            method="POST",
        )

        if self.api_key and self.api_key.get_secret_value():
            http_request.add_header("Authorization", "******")

        content_parts: list[str] = []

        try:
            with request.urlopen(http_request, timeout=self.timeout) as response:
                for line in response:
                    if not line.strip():
                        continue
                    try:
                        message = json.loads(line)
                    except json.JSONDecodeError as exc:
                        raise LLMResponseError(
                            "Ollama returned an invalid streaming response."
                        ) from exc

                    if not isinstance(message, dict):
                        raise LLMResponseError(
                            "Ollama returned an invalid streaming response."
                        )
                    if message.get("error"):
                        raise LLMResponseError(
                            "Ollama could not generate the analysis."
                        )

                    message_data = message.get("message", {})
                    chunk = (
                        message_data.get("content", "")
                        if isinstance(message_data, dict)
                        else ""
                    )
                    if not isinstance(chunk, str):
                        raise LLMResponseError(
                            "Ollama returned an invalid streaming response."
                        )
                    if chunk:
                        content_parts.append(chunk)
                        on_chunk(chunk)

        except error.HTTPError as exc:
            logger.warning(
                "Ollama HTTP error: status=%s model=%s",
                exc.code,
                self.model,
            )
            exc.close()
            raise LLMResponseError(
                f"LLM service returned HTTP {exc.code}."
            ) from exc
        except error.URLError as exc:
            logger.warning(
                "Could not connect to Ollama: model=%s",
                self.model,
            )
            raise LLMResponseError(
                "Could not connect to the configured LLM service."
            ) from exc
        except TimeoutError as exc:
            logger.warning(
                "Ollama streaming request timed out: model=%s timeout=%s",
                self.model,
                self.timeout,
            )
            raise LLMResponseError("Ollama request timed out.") from exc

        try:
            result = json.loads("".join(content_parts))
        except json.JSONDecodeError as exc:
            raise LLMResponseError(
                "Ollama returned invalid structured analysis."
            ) from exc

        if not isinstance(result, dict):
            raise LLMResponseError(
                "Ollama returned invalid structured analysis."
            )

        logger.info(
            "ollama_stream_completed model=%s duration_seconds=%.2f",
            self.model,
            time.perf_counter() - started_at,
        )
        return result

    def stream_text(
        self,
        system_prompt: str,
        user_prompt: str,
        on_chunk: Callable[[str], None],
    ) -> str:
        started_at = time.perf_counter()
        payload = json.dumps(
            {
                "model": self.model,
                "stream": True,
                "keep_alive": "5m",
                "messages": [
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
            },
            ensure_ascii=False,
        ).encode("utf-8")
        http_request = request.Request(
            f"{self.base_url}/api/chat",
            data=payload,
            headers={"Content-Type": "application/json"},
            method="POST",
        )

        if self.api_key and self.api_key.get_secret_value():
            http_request.add_header("Authorization", "******")

        text_parts: list[str] = []
        try:
            with request.urlopen(http_request, timeout=self.timeout) as response:
                for line in response:
                    if not line.strip():
                        continue
                    try:
                        message = json.loads(line)
                    except json.JSONDecodeError as exc:
                        raise LLMResponseError(
                            "Ollama returned an invalid streaming response."
                        ) from exc

                    if not isinstance(message, dict):
                        raise LLMResponseError(
                            "Ollama returned an invalid streaming response."
                        )
                    if message.get("error"):
                        raise LLMResponseError(
                            "Ollama could not generate the analysis."
                        )

                    message_data = message.get("message", {})
                    chunk = (
                        message_data.get("content", "")
                        if isinstance(message_data, dict)
                        else ""
                    )
                    if not isinstance(chunk, str):
                        raise LLMResponseError(
                            "Ollama returned an invalid streaming response."
                        )
                    if chunk:
                        text_parts.append(chunk)
                        on_chunk(chunk)

        except error.HTTPError as exc:
            logger.warning(
                "Ollama HTTP error: status=%s model=%s",
                exc.code,
                self.model,
            )
            exc.close()
            raise LLMResponseError(
                f"LLM service returned HTTP {exc.code}."
            ) from exc
        except error.URLError as exc:
            logger.warning(
                "Could not connect to Ollama: model=%s",
                self.model,
            )
            raise LLMResponseError(
                "Could not connect to the configured LLM service."
            ) from exc
        except TimeoutError as exc:
            logger.warning(
                "Ollama streaming request timed out: model=%s timeout=%s",
                self.model,
                self.timeout,
            )
            raise LLMResponseError("Ollama request timed out.") from exc

        text = "".join(text_parts)
        if not text.strip():
            raise LLMResponseError(
                "Ollama returned an empty analysis."
            )

        logger.info(
            "ollama_text_stream_completed model=%s duration_seconds=%.2f",
            self.model,
            time.perf_counter() - started_at,
        )
        return text


def get_llm_client() -> OllamaClient:
    settings = get_settings()

    return OllamaClient(
        base_url=settings.llm_base_url,
        model=settings.llm_model,
        timeout=settings.llm_timeout_seconds,
        api_key=settings.llm_api_key,
    )


# Backward compatibility for existing AnalysisService imports.
OpenAICompatibleClient = OllamaClient