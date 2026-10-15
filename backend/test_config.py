import pytest
from pydantic import SecretStr, ValidationError

from app.core.config import Settings
from app.repositories.report_repository import ReportRepository


def test_settings_resolve_storage_and_hide_secrets(tmp_path):
    settings = Settings(
        _env_file=None,
        upload_dir=tmp_path / "reports",
        llm_api_key=SecretStr("private-token"),
    )

    assert settings.upload_dir.is_absolute()
    assert "private-token" not in repr(settings)


def test_settings_reject_invalid_size_and_url_credentials():
    with pytest.raises(ValidationError):
        Settings(_env_file=None, max_upload_size_bytes=0)
    with pytest.raises(ValidationError):
        Settings(_env_file=None, llm_base_url="http://user:pass@example.com")
    with pytest.raises(ValidationError):
        Settings(
            _env_file=None,
            llm_api_key="test-secret",
            llm_base_url="http://llm.example.com",
        )


def test_readiness_detects_a_storage_path_that_cannot_be_created(tmp_path):
    not_a_directory = tmp_path / "file"
    not_a_directory.write_text("occupied", encoding="utf-8")
    repository = ReportRepository(not_a_directory / "reports", max_size_bytes=1024)

    assert repository.is_ready() is False
