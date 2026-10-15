from functools import lru_cache
from pathlib import Path
from typing import Self
from urllib.parse import urlsplit

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    app_name: str = "AI SAP VA01 Report Analysis & Troubleshooting Assistant"
    environment: str = "development"
    allowed_origins: list[str] = ["http://localhost:5173"]
    log_level: str = "INFO"
    upload_dir: Path = Path("uploads")
    max_upload_size_bytes: int = Field(default=10 * 1024 * 1024, gt=0)
    llm_api_key: SecretStr | None = Field(default=None, repr=False)
    llm_base_url: str = "http://localhost:11434"
    llm_model: str = "qwen2.5:14b"
    llm_timeout_seconds: float = Field(default=300, gt=0)

    embedding_model: str = "nomic-embed-text"
    embedding_timeout_seconds: float = Field(default=120, gt=0)
    rag_top_k: int = Field(default=5, ge=1, le=50)

    model_config = SettingsConfigDict(
        env_file=BACKEND_DIR / ".env",
        env_prefix="SAP_VA01_",
        extra="ignore",
    )

    @field_validator("llm_api_key", mode="before")
    @classmethod
    def empty_api_key_is_unset(cls, value: object) -> object:
        return None if value == "" else value

    @field_validator("llm_base_url")
    @classmethod
    def validate_llm_base_url(cls, value: str) -> str:
        parsed = urlsplit(value)
        if parsed.scheme not in {"http", "https"} or not parsed.hostname:
            raise ValueError("llm_base_url must be an absolute HTTP(S) URL")
        if parsed.username or parsed.password or parsed.query or parsed.fragment:
            raise ValueError("llm_base_url must not include credentials, query parameters, or fragments")
        return value.rstrip("/")

    @field_validator("log_level")
    @classmethod
    def validate_log_level(cls, value: str) -> str:
        normalized = value.upper()
        if normalized not in {"CRITICAL", "ERROR", "WARNING", "INFO", "DEBUG"}:
            raise ValueError("log_level must be a standard logging level")
        return normalized

    @field_validator("allowed_origins")
    @classmethod
    def validate_allowed_origins(cls, values: list[str]) -> list[str]:
        for value in values:
            parsed = urlsplit(value)
            if (
                value == "*"
                or parsed.scheme not in {"http", "https"}
                or not parsed.hostname
                or parsed.username
                or parsed.password
                or parsed.path not in {"", "/"}
                or parsed.query
                or parsed.fragment
            ):
                raise ValueError("allowed_origins must contain explicit HTTP(S) origins")
        return values

    @model_validator(mode="after")
    def resolve_upload_directory(self) -> Self:
        if not self.upload_dir.is_absolute():
            self.upload_dir = BACKEND_DIR / self.upload_dir
        if self.llm_api_key:
            llm_url = urlsplit(self.llm_base_url)
            local_hosts = {"localhost", "127.0.0.1", "::1"}
            if llm_url.scheme != "https" and llm_url.hostname not in local_hosts:
                raise ValueError("A remote LLM API key requires an HTTPS endpoint")
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
