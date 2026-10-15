import logging

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from starlette.concurrency import run_in_threadpool

from app.api.dependencies import get_report_repository
from app.repositories.report_repository import (
    InvalidReportUpload,
    ReportRepository,
    ReportTooLarge,
    is_valid_report_id,
)
from app.services.html_parser import parse_html_report
from app.services.step_extractor import extract_va01_steps

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/reports", tags=["reports"])


def _size_limit_label(size_bytes: int) -> str:
    size_mb = size_bytes / (1024 * 1024)
    return f"{size_mb:g} MB" if size_mb >= 1 else f"{size_bytes} bytes"


@router.post("/upload", status_code=201)
async def upload_report(
    file: UploadFile = File(...),
    repository: ReportRepository = Depends(get_report_repository),
) -> dict[str, str]:
    try:
        stored = await repository.save_upload(file)
    except InvalidReportUpload as exc:
        logger.warning("Rejected report upload: reason=%s", str(exc))
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except ReportTooLarge as exc:
        limit = repository.max_size_bytes
        logger.warning("Rejected oversized report upload: size_limit_bytes=%d", limit)
        raise HTTPException(
            status_code=413,
            detail=f"File exceeds the {_size_limit_label(limit)} size limit.",
        ) from exc
    except OSError as exc:
        logger.exception("Could not save report upload")
        raise HTTPException(status_code=500, detail="The report could not be saved.") from exc

    logger.info(
        "Report uploaded: report_id=%s size_bytes=%d",
        stored.report_id,
        stored.size_bytes,
    )
    return {
        "report_id": stored.report_id,
        "filename": stored.filename,
        "status": "uploaded",
    }


@router.post("/{report_id}/parse")
async def parse_report(
    report_id: str,
    repository: ReportRepository = Depends(get_report_repository),
) -> dict:
    if not is_valid_report_id(report_id):
        raise HTTPException(status_code=400, detail="Invalid report ID.")
    source = repository.get_path(report_id)
    if source is None:
        raise HTTPException(status_code=404, detail="Report not found.")

    def parse_source() -> dict:
        html = source.read_text(encoding="utf-8", errors="replace")
        parsed = parse_html_report(html)
        parsed["steps"] = extract_va01_steps(html)
        return parsed

    try:
        parsed = await run_in_threadpool(parse_source)
    except OSError as exc:
        logger.exception("Could not read report for parsing: report_id=%s", report_id)
        raise HTTPException(status_code=500, detail="The report could not be read.") from exc

    return {"report_id": report_id, "status": "parsed", "report": parsed}


@router.post("/{report_id}/steps")
async def extract_report_steps(
    report_id: str,
    repository: ReportRepository = Depends(get_report_repository),
) -> dict:
    if not is_valid_report_id(report_id):
        raise HTTPException(status_code=400, detail="Invalid report ID.")
    source = repository.get_path(report_id)
    if source is None:
        raise HTTPException(status_code=404, detail="Report not found.")

    try:
        html = await run_in_threadpool(
            source.read_text,
            encoding="utf-8",
            errors="replace",
        )
        steps = await run_in_threadpool(extract_va01_steps, html)
    except OSError as exc:
        logger.exception("Could not read report for step extraction: report_id=%s", report_id)
        raise HTTPException(status_code=500, detail="The report could not be read.") from exc

    return {"report_id": report_id, "status": "steps_extracted", "steps": steps}
