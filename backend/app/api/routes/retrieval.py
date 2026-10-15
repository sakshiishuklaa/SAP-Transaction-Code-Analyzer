from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from starlette.concurrency import run_in_threadpool

from app.api.dependencies import get_report_repository
from app.rag.retrieval import get_retrieval_service
from app.repositories.report_repository import ReportRepository, is_valid_report_id

router = APIRouter(prefix="/api/retrieval", tags=["retrieval"])


class RetrievalQuery(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    query: str = Field(min_length=1, max_length=4000)
    top_k: int = Field(default=5, ge=1, le=50)
    report_id: str | None = Field(default=None, pattern=r"^[0-9a-f]{32}$")


@router.post("/ingest/{report_id}")
async def ingest_report(
    report_id: str,
    repository: ReportRepository = Depends(get_report_repository),
) -> dict[str, int | str]:
    if not is_valid_report_id(report_id):
        raise HTTPException(status_code=400, detail="Invalid report ID.")
    source = repository.get_path(report_id)
    if source is None:
        raise HTTPException(status_code=404, detail="Report not found.")
    try:
        count = await run_in_threadpool(
            get_retrieval_service().ingest_report,
            source,
            report_id,
        )
    except OSError as exc:
        raise HTTPException(status_code=500, detail="The report could not be read.") from exc
    return {"report_id": report_id, "chunks_indexed": count, "status": "indexed"}


@router.post("/query")
async def query_retrieval(request: RetrievalQuery) -> dict:
    try:
        results = await run_in_threadpool(
            get_retrieval_service().retrieve,
            request.query,
            request.top_k,
            request.report_id,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {
        "query": request.query,
        "results": [
            {
                "id": result.chunk.id,
                "text": result.chunk.text,
                "score": result.score,
                "metadata": result.chunk.metadata,
            }
            for result in results
        ],
    }
