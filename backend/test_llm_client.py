import json

import pytest
from pydantic import SecretStr

from app.services import llm_client
from app.services.llm_client import LLMResponseError, OllamaClient


def test_llm_api_key_is_sent_as_authorization_header(monkeypatch):
    class FakeResponse:
        status = 200

        def __enter__(self):
            return self

        def __exit__(self, *_):
            return None

        def read(self):
            return b'{"message":{"content":"{}"}}'

    def fake_urlopen(http_request, timeout):
        assert http_request.get_header("Authorization") == "Bearer test-secret"
        assert timeout == 5
        return FakeResponse()

    monkeypatch.setattr(llm_client.request, "urlopen", fake_urlopen)
    client = OllamaClient(
        "http://localhost:11434",
        "test-model",
        timeout=5,
        api_key=SecretStr("test-secret"),
    )

    assert client.complete_json("system", "user") == {}


def test_stream_json_emits_chunks_and_collects_structured_result(monkeypatch):
    class FakeResponse:
        def __enter__(self):
            return self

        def __exit__(self, *_):
            return None

        def __iter__(self):
            yield b'{"message":{"content":"{\\"answer\\":"},"done":false}\n'
            yield b'{"message":{"content":"\\"ok\\"}"},"done":true}\n'

    def fake_urlopen(http_request, timeout):
        payload = json.loads(http_request.data)
        assert payload["stream"] is True
        assert timeout == 5
        return FakeResponse()

    monkeypatch.setattr(llm_client.request, "urlopen", fake_urlopen)
    chunks = []
    client = OllamaClient("http://localhost:11434", "test-model", timeout=5)

    result = client.stream_json("system", "user", chunks.append)

    assert chunks == ['{"answer":', '"ok"}']
    assert result == {"answer": "ok"}


def test_stream_text_emits_only_plain_text_chunks(monkeypatch):
    class FakeResponse:
        def __enter__(self):
            return self

        def __exit__(self, *_):
            return None

        def __iter__(self):
            yield b'{"message":{"content":"The step "},"done":false}\n'
            yield b'{"message":{"content":"completed."},"done":true}\n'

    def fake_urlopen(http_request, timeout):
        payload = json.loads(http_request.data)
        assert payload["stream"] is True
        assert "format" not in payload
        return FakeResponse()

    monkeypatch.setattr(llm_client.request, "urlopen", fake_urlopen)
    chunks = []
    client = OllamaClient("http://localhost:11434", "test-model", timeout=5)

    result = client.stream_text("system", "user", chunks.append)

    assert chunks == ["The step ", "completed."]
    assert result == "The step completed."


def test_stream_text_rejects_empty_response(monkeypatch):
    class FakeResponse:
        def __enter__(self):
            return self

        def __exit__(self, *_):
            return None

        def __iter__(self):
            return iter(())

    monkeypatch.setattr(
        llm_client.request,
        "urlopen",
        lambda *_args, **_kwargs: FakeResponse(),
    )
    client = OllamaClient("http://localhost:11434", "test-model", timeout=5)

    with pytest.raises(LLMResponseError, match="empty analysis"):
        client.stream_text("system", "user", lambda _: None)
