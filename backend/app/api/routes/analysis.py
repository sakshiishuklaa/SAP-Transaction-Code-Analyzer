import asyncio
import json
import logging

from fastapi import APIRouter, Depends, HTTPException
from starlette.concurrency import run_in_threadpool
from starlette.responses import StreamingResponse

from app.api.dependencies import get_report_repository
from app.repositories.report_repository import (
    ReportRepository,
    is_valid_report_id,
)
from app.schemas.analysis import AnalysisResponse
from app.services.analysis import analyze_report
from app.services.llm_client import (
    LLMConfigurationError,
    LLMResponseError,
)

router = APIRouter(
    prefix="/api/reports",
    tags=["analysis"],
)
logger = logging.getLogger(__name__)


def _encode_sse_event(event: str, data: dict | str) -> str:
    if isinstance(data, str):
        payload = "".join(f"data: {line}\n" for line in data.splitlines())
        if data.endswith("\n"):
            payload += "data:\n"
    else:
        payload = (
            "data: "
            + json.dumps(data, ensure_ascii=False, separators=(",", ":"))
            + "\n"
        )
    return f"event: {event}\n{payload}\n"


@router.post(
    "/{report_id}/analyze",
    response_model=AnalysisResponse,
)
async def analyze_report_endpoint(
    report_id: str,
    repository: ReportRepository = Depends(get_report_repository),
) -> AnalysisResponse:

    # ---------------------------------------------------------
    # 1. Validate report ID
    # ---------------------------------------------------------

    if not is_valid_report_id(report_id):
        raise HTTPException(
            status_code=400,
            detail="Invalid report ID.",
        )

    # ---------------------------------------------------------
    # 2. Find uploaded report
    # ---------------------------------------------------------

    source = repository.get_path(report_id)

    if source is None:
        raise HTTPException(
            status_code=404,
            detail="Report not found.",
        )

    # ---------------------------------------------------------
    # 3. Run complete analysis
    #
    # analyze_report() internally handles:
    # - HTML extraction
    # - report ingestion
    # - report evidence retrieval
    # - built-in SAP knowledge retrieval
    # - bounded Ollama calls for step batches
    # - response validation
    # ---------------------------------------------------------

    try:
        analyses = await run_in_threadpool(
            analyze_report,
            source,
            report_id,
        )

    except LLMConfigurationError as exc:
        raise HTTPException(
            status_code=503,
            detail=str(exc),
        ) from exc

    except LLMResponseError as exc:
        raise HTTPException(
            status_code=502,
            detail=str(exc),
        ) from exc

    except ValueError as exc:
        raise HTTPException(
            status_code=400,
            detail=str(exc),
        ) from exc

    except OSError as exc:
        raise HTTPException(
            status_code=500,
            detail="The report could not be read.",
        ) from exc

    except Exception as exc:
        raise HTTPException(
            status_code=500,
            detail="An unexpected error occurred during report analysis.",
        ) from exc

    # ---------------------------------------------------------
    # 4. Return analysis response
    # ---------------------------------------------------------

    return AnalysisResponse(
        report_id=report_id,
        status="analyzed",
        analyses=analyses,
    )


@router.post(
    "/{report_id}/analyze/stream",
    response_class=StreamingResponse,
)
async def analyze_report_stream_endpoint(
    report_id: str,
    repository: ReportRepository = Depends(get_report_repository),
) -> StreamingResponse:
    if not is_valid_report_id(report_id):
        raise HTTPException(
            status_code=400,
            detail="Invalid report ID.",
        )

    source = repository.get_path(report_id)
    if source is None:
        raise HTTPException(
            status_code=404,
            detail="Report not found.",
        )

    async def event_stream():
        queue: asyncio.Queue[tuple[str, dict | str] | None] = asyncio.Queue()
        loop = asyncio.get_running_loop()

        def on_token(text: str) -> None:
            loop.call_soon_threadsafe(
                queue.put_nowait,
                ("token", text),
            )

        def on_progress(status: str) -> None:
            loop.call_soon_threadsafe(
                queue.put_nowait,
                ("status", {"status": status, "report_id": report_id}),
            )

        async def run_analysis() -> None:
            try:
                analyses = await run_in_threadpool(
                    analyze_report,
                    source,
                    report_id,
                    token_callback=on_token,
                    progress_callback=on_progress,
                )
                queue.put_nowait(
                    (
                        "done",
                        {
                            "report_id": report_id,
                            "status": "analyzed",
                        },
                    )
                )
            except LLMConfigurationError as exc:
                queue.put_nowait(("error", {"detail": str(exc)}))
            except LLMResponseError as exc:
                queue.put_nowait(("error", {"detail": str(exc)}))
            except ValueError as exc:
                queue.put_nowait(("error", {"detail": str(exc)}))
            except OSError:
                queue.put_nowait(
                    ("error", {"detail": "The report could not be read."})
                )
            except Exception:
                logger.exception(
                    "streaming_report_analysis_failed report_id=%s",
                    report_id,
                )
                queue.put_nowait(
                    (
                        "error",
                        {
                            "detail": (
                                "An unexpected error occurred during "
                                "report analysis."
                            )
                        },
                    )
                )
            finally:
                queue.put_nowait(None)

        yield _encode_sse_event(
            "status",
            {"status": "started", "report_id": report_id},
        )
        worker = asyncio.create_task(run_analysis())
        try:
            while True:
                try:
                    item = await asyncio.wait_for(queue.get(), timeout=15)
                except TimeoutError:
                    yield ": keep-alive\n\n"
                    continue
                if item is None:
                    break
                event, data = item
                yield _encode_sse_event(event, data)
                if event in {"done", "error"}:
                    break
        finally:
            if not worker.done():
                worker.cancel()

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache, no-transform",
            "Content-Encoding": "identity",
            "X-Accel-Buffering": "no",
        },
    )