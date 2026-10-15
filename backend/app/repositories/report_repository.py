import os
import re
import tempfile
import uuid
from dataclasses import dataclass
from pathlib import Path

from fastapi import UploadFile

ALLOWED_EXTENSIONS = {".html", ".htm"}
ALLOWED_CONTENT_TYPES = {"text/html", "application/xhtml+xml"}
CHUNK_SIZE = 1024 * 1024
REPORT_ID_PATTERN = re.compile(r"[0-9a-f]{32}\Z")


class InvalidReportUpload(ValueError):
    pass


class ReportTooLarge(ValueError):
    pass


@dataclass(frozen=True)
class StoredReport:
    report_id: str
    filename: str
    size_bytes: int


class ReportRepository:
    def __init__(self, directory: Path, max_size_bytes: int):
        self.directory = directory.resolve()
        self.max_size_bytes = max_size_bytes

    async def save_upload(self, upload: UploadFile) -> StoredReport:
        destination: Path | None = None
        destination_created = False
        complete = False
        try:
            original_name = Path(upload.filename or "").name
            extension = Path(original_name).suffix.lower()
            if not original_name or extension not in ALLOWED_EXTENSIONS:
                raise InvalidReportUpload("Only .html and .htm files are supported.")
            content_type = upload.content_type.split(";", 1)[0].strip().lower() if upload.content_type else ""
            if content_type and content_type not in ALLOWED_CONTENT_TYPES:
                raise InvalidReportUpload("The uploaded file must be an HTML document.")

            report_id = uuid.uuid4().hex
            destination = self.directory / f"{report_id}{extension}"
            size = 0
            self.directory.mkdir(parents=True, exist_ok=True, mode=0o700)
            descriptor = os.open(
                destination,
                os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0),
                0o600,
            )
            destination_created = True
            with os.fdopen(descriptor, "wb") as output:
                while chunk := await upload.read(CHUNK_SIZE):
                    size += len(chunk)
                    if size > self.max_size_bytes:
                        raise ReportTooLarge
                    output.write(chunk)
            complete = True
            return StoredReport(report_id, original_name, size)
        finally:
            try:
                await upload.close()
            finally:
                if destination_created and destination is not None and not complete:
                    destination.unlink(missing_ok=True)

    def get_path(self, report_id: str) -> Path | None:
        if not is_valid_report_id(report_id):
            return None
        for extension in sorted(ALLOWED_EXTENSIONS):
            candidate = self.directory / f"{report_id}{extension}"
            try:
                resolved = candidate.resolve(strict=True)
            except FileNotFoundError:
                continue
            if resolved.parent == self.directory and resolved.is_file():
                return resolved
        return None

    def is_ready(self) -> bool:
        try:
            self.directory.mkdir(parents=True, exist_ok=True)
            with tempfile.TemporaryFile(dir=self.directory) as probe:
                probe.write(b"ready")
                probe.flush()
        except OSError:
            return False
        return self.directory.is_dir()


def is_valid_report_id(report_id: str) -> bool:
    return REPORT_ID_PATTERN.fullmatch(report_id) is not None
