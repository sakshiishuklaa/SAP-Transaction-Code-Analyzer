from app.core.config import get_settings
from app.repositories.report_repository import ReportRepository


def get_report_repository() -> ReportRepository:
    settings = get_settings()
    return ReportRepository(settings.upload_dir, settings.max_upload_size_bytes)
