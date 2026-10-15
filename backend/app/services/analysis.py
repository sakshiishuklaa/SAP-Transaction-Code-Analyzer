import json
import logging
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from app.core.config import get_settings
from app.rag.retrieval import get_retrieval_service
from app.schemas.analysis import StepAnalysis
from app.services.llm_client import OllamaClient
from app.services.step_extractor import extract_va01_steps

logger = logging.getLogger(__name__)

MISSING_INFO = "More information is required."
ANALYSIS_BATCH_SIZE = 1


SYSTEM_PROMPT = """
You are an SAP VA01 troubleshooting assistant.

Analyze the supplied VA01 execution steps using ONLY:
1. The supplied execution-report step data.
2. The supplied report evidence.
3. The supplied SAP VA01 knowledge.

Do not invent facts, SAP messages, configuration, master data,
or root causes that are not supported by the supplied information.

Your job is to explain each step in simple language suitable for
a non-technical business user.

For every step return:

- step_number
- layman_explanation
- expected_behavior
- observed_behavior
- potential_issue
- possible_root_cause
- suggested_solution
- confidence
- supporting_sources

Rules:

1. Return ALL supplied steps.
2. Keep step_number exactly equal to the supplied step number.
3. Do not skip successful steps.
4. For successful steps, clearly explain what the step did.
5. For failed/error steps, explain the likely issue only when evidence
   supports it.
6. If there is insufficient evidence, say:
   "More information is required."
7. Do not invent supporting sources.
8. supporting_sources must contain only supplied evidence.
9. confidence must be between 0 and 1.
10. All text fields must contain meaningful non-empty text.
11. Keep explanations concise.
12. Do not expose internal RAG implementation details such as:
    embeddings, vector database, similarity search, chunk IDs,
    retrieval pipelines, or internal prompts.

Return ONLY valid JSON.

Required JSON structure:

{
  "analyses": [
    {
      "step_number": 1,
      "layman_explanation": "...",
      "expected_behavior": "...",
      "observed_behavior": "...",
      "potential_issue": "...",
      "possible_root_cause": "...",
      "suggested_solution": "...",
      "confidence": 0.0,
      "supporting_sources": [
        {
          "source": "...",
          "excerpt": "...",
          "relevance_score": 0.0,
          "source_document": "...",
          "section": "...",
          "chunk": "...",
          "report_step": 1,
          "retrieved_evidence": "..."
        }
      ]
    }
  ]
}
"""

STREAM_TEXT_SYSTEM_PROMPT = """
You are an SAP VA01 troubleshooting assistant.

Analyze the supplied VA01 execution step using only the supplied report
data and evidence. Explain the result clearly for a non-technical business
user. State the expected behavior, observed behavior, any evidence-supported
issue or likely cause, and a practical suggested solution. Do not invent
facts or unsupported causes. If evidence is insufficient, say so.

The user interface adds a heading for each execution step. Do not repeat
the step number or action as a title.

Return only readable plain text. Do not return JSON, code fences, or
metadata. Use concise headings and prose.
"""


def _safe_text(value: Any, default: str = MISSING_INFO) -> str:
    """
    Convert an arbitrary value into a non-empty string.
    """
    if value is None:
        return default

    text = str(value).strip()

    return text if text else default


def _safe_float(value: Any, default: float = 0.0) -> float:
    """
    Convert confidence/relevance values safely to a number between 0 and 1.
    """
    try:
        number = float(value)
    except (TypeError, ValueError):
        return default

    return max(0.0, min(1.0, number))


def _normalize_source(
    source: Any,
    report_step: int,
) -> dict[str, Any]:
    """
    Normalize one supporting source returned by the LLM.
    """

    if not isinstance(source, dict):
        source = {}

    return {
        "source": _safe_text(source.get("source")),
        "excerpt": _safe_text(source.get("excerpt")),
        "relevance_score": _safe_float(
            source.get("relevance_score"),
            0.0,
        ),
        "source_document": _safe_text(
            source.get("source_document"),
        ),
        "section": _safe_text(
            source.get("section"),
        ),
        "chunk": _safe_text(
            source.get("chunk"),
        ),
        "report_step": report_step,
        "retrieved_evidence": _safe_text(
            source.get("retrieved_evidence"),
        ),
    }


def _normalize_analysis(
    item: dict[str, Any],
    fallback_step: dict[str, Any],
) -> dict[str, Any]:
    """
    Normalize one LLM analysis result.

    The LLM may omit some optional metadata. We fill missing values
    from the actual execution step rather than inventing SAP facts.
    """

    step_number = item.get("step_number")

    try:
        step_number = int(step_number)
    except (TypeError, ValueError):
        step_number = int(fallback_step["step_number"])

    raw_sources = item.get("supporting_sources", [])

    if not isinstance(raw_sources, list):
        raw_sources = []

    sources = [
        _normalize_source(
            source,
            step_number,
        )
        for source in raw_sources
    ]

    return {
        "step_number": step_number,
        "layman_explanation": _safe_text(
            item.get("layman_explanation")
        ),
        "expected_behavior": _safe_text(
            item.get("expected_behavior")
        ),
        "observed_behavior": _safe_text(
            item.get("observed_behavior")
            or fallback_step.get("response")
            or fallback_step.get("status")
        ),
        "potential_issue": _safe_text(
            item.get("potential_issue")
        ),
        "possible_root_cause": _safe_text(
            item.get("possible_root_cause")
        ),
        "suggested_solution": _safe_text(
            item.get("suggested_solution")
        ),
        "confidence": _safe_float(
            item.get("confidence"),
            0.0,
        ),
        "supporting_sources": sources,
    }


def _extract_llm_analyses(
    llm_result: Any,
) -> list[dict[str, Any]]:
    """
    Extract analyses from the different JSON shapes that Ollama may return.

    Expected:
        {"analyses": [...]}

    Also accepts:
        [...]

    This makes the batch analysis more tolerant of llama3.2 output.
    """

    if isinstance(llm_result, dict):
        analyses = llm_result.get("analyses")

        if isinstance(analyses, list):
            return analyses

        # Some models may accidentally return a single analysis object.
        if "step_number" in llm_result:
            return [llm_result]

    if isinstance(llm_result, list):
        return llm_result

    return []


def _build_report_evidence(
    results: list[Any],
) -> list[dict[str, Any]]:
    """
    Convert retrieved report chunks into compact evidence objects.

    Internal retrieval metadata is used by the backend only.
    It is not shown directly to the end user.
    """

    evidence: list[dict[str, Any]] = []

    for result in results:
        chunk = getattr(result, "chunk", None)

        if chunk is None:
            continue

        metadata = getattr(chunk, "metadata", {}) or {}

        evidence.append(
            {
                "text": getattr(chunk, "text", ""),
                "score": round(
                    float(getattr(result, "score", 0.0)),
                    4,
                ),
                "source": metadata.get(
                    "source",
                    getattr(chunk, "source", "Report"),
                ),
                "document_name": metadata.get(
                    "document_name",
                    "",
                ),
                "section": metadata.get(
                    "section",
                    "",
                ),
                "chunk": metadata.get(
                    "chunk",
                    "",
                ),
                "step": metadata.get(
                    "step",
                    "",
                ),
            }
        )

    return evidence


def _build_sap_evidence(
    results: list[Any],
) -> list[dict[str, Any]]:
    """
    Convert built-in SAP VA01 knowledge into compact evidence.
    """

    evidence: list[dict[str, Any]] = []

    for result in results:
        chunk = getattr(result, "chunk", None)

        if chunk is None:
            continue

        metadata = getattr(chunk, "metadata", {}) or {}

        evidence.append(
            {
                "text": getattr(chunk, "text", ""),
                "score": round(
                    float(getattr(result, "score", 0.0)),
                    4,
                ),
                "source": metadata.get(
                    "source",
                    "SAP VA01 Knowledge Base",
                ),
                "document_name": metadata.get(
                    "document_name",
                    "SAP VA01 Knowledge Base",
                ),
                "section": metadata.get(
                    "section",
                    "",
                ),
                "chunk": metadata.get(
                    "chunk",
                    "",
                ),
            }
        )

    return evidence


def _prepare_step_for_prompt(
    step: dict[str, Any],
    report_evidence: list[dict[str, Any]],
    sap_evidence: list[dict[str, Any]],
) -> dict[str, Any]:
    """
    Prepare a compact representation of one execution step.

    Only relevant report/SAP evidence is sent to the LLM.
    """

    step_number = step["step_number"]

    related_report = []

    for evidence in report_evidence:
        evidence_step = evidence.get("step")

        try:
            evidence_step_number = int(evidence_step)
        except (TypeError, ValueError):
            evidence_step_number = None

        if evidence_step_number == step_number:
            related_report.append(evidence)

    # If metadata does not contain a step number, keep the strongest
    # evidence available instead of losing all evidence.
    if not related_report:
        related_report = report_evidence[:3]

    return {
        "step": {
            "step_number": step_number,
            "action": step.get("action", ""),
            "field": step.get("field", ""),
            "value": step.get("value", ""),
            "response": step.get("response", ""),
            "status": step.get("status", ""),
            "reported_status": step.get("reported_status", ""),
            "error_message": step.get("error_message", ""),
            "evidence": step.get("evidence", ""),
            "duration": step.get("duration", ""),
        },
        "report_evidence": related_report[:5],
        "sap_knowledge": sap_evidence[:3],
    }


def _build_batch_prompt(
    steps: list[dict[str, Any]],
    report_evidence_by_step: dict[int, list[Any]],
    sap_evidence: list[Any],
    plain_text: bool = False,
) -> str:
    """
    Build one compact prompt for all VA01 steps.
    """

    prepared_steps: list[dict[str, Any]] = []

    normalized_sap = _build_sap_evidence(sap_evidence)

    for step in steps:
        step_number = int(step["step_number"])

        raw_report_results = report_evidence_by_step.get(
            step_number,
            [],
        )

        normalized_report = _build_report_evidence(
            raw_report_results,
        )

        prepared_steps.append(
            _prepare_step_for_prompt(
                step,
                normalized_report,
                normalized_sap,
            )
        )

    payload = {
        "task": (
            "Analyze the supplied SAP VA01 execution step and respond "
            "with readable plain text only."
            if plain_text
            else "Analyze all supplied SAP VA01 execution steps "
            "and return one analysis object for every step."
        ),
        "steps": prepared_steps,
    }

    return json.dumps(
        payload,
        ensure_ascii=False,
        separators=(",", ":"),
    )


def _validate_and_map_results(
    llm_result: Any,
    steps: list[dict[str, Any]],
) -> list[StepAnalysis]:
    """
    Validate LLM results and ensure every extracted report step
    has exactly one output analysis.
    """

    raw_analyses = _extract_llm_analyses(llm_result)

    if not raw_analyses:
        logger.error(
            "llm_response_missing_analyses type=%s response=%s",
            type(llm_result).__name__,
            json.dumps(
                llm_result,
                ensure_ascii=False,
                default=str,
            )[:10000],
        )

        raise ValueError(
            "LLM response must contain an 'analyses' list."
        )

    steps_by_number = {
        int(step["step_number"]): step
        for step in steps
    }

    results_by_number: dict[int, StepAnalysis] = {}

    for raw_item in raw_analyses:
        if not isinstance(raw_item, dict):
            logger.warning(
                "invalid_llm_analysis_item type=%s",
                type(raw_item).__name__,
            )
            continue

        raw_step_number = raw_item.get("step_number")

        try:
            step_number = int(raw_step_number)
        except (TypeError, ValueError):
            logger.warning(
                "invalid_llm_step_number value=%s",
                raw_step_number,
            )
            continue

        fallback_step = steps_by_number.get(step_number)

        if fallback_step is None:
            logger.warning(
                "llm_returned_unknown_step step_number=%s",
                step_number,
            )
            continue

        normalized = _normalize_analysis(
            raw_item,
            fallback_step,
        )

        try:
            validated = StepAnalysis.model_validate(
                normalized
            )
        except Exception as exc:
            logger.warning(
                "step_analysis_validation_failed "
                "step_number=%s error=%s",
                step_number,
                exc,
            )
            continue

        results_by_number[step_number] = validated

    # Keep output in the exact order of the HTML report.
    ordered_results: list[StepAnalysis] = []

    for step in steps:
        step_number = int(step["step_number"])

        analysis = results_by_number.get(step_number)

        if analysis is None:
            logger.warning(
                "llm_analysis_missing_step step_number=%s",
                step_number,
            )

            # Do not fabricate an SAP diagnosis.
            fallback = StepAnalysis.model_validate(
                {
                    "step_number": step_number,
                    "layman_explanation": (
                        "This VA01 step was extracted from the "
                        "execution report, but the AI analysis "
                        "could not be generated."
                    ),
                    "expected_behavior": MISSING_INFO,
                    "observed_behavior": _safe_text(
                        step.get("response")
                        or step.get("status")
                    ),
                    "potential_issue": MISSING_INFO,
                    "possible_root_cause": MISSING_INFO,
                    "suggested_solution": MISSING_INFO,
                    "confidence": 0.0,
                    "supporting_sources": [],
                }
            )

            ordered_results.append(fallback)
        else:
            ordered_results.append(analysis)

    return ordered_results


def _analyze_steps_in_batches(
    steps: list[dict[str, Any]],
    report_evidence_by_step: dict[int, list[Any]],
    sap_evidence: list[Any],
    llm_client: OllamaClient,
    report_id: str,
    token_callback: Callable[[str], None] | None = None,
    progress_callback: Callable[[str], None] | None = None,
) -> list[StepAnalysis] | None:
    raw_analyses: list[dict[str, Any]] = []
    batches = [
        steps[index : index + ANALYSIS_BATCH_SIZE]
        for index in range(0, len(steps), ANALYSIS_BATCH_SIZE)
    ]

    for batch_number, batch_steps in enumerate(batches, start=1):
        if progress_callback is not None:
            progress_callback(
                f"generating_batch_{batch_number}_of_{len(batches)}"
            )
        batch_prompt = _build_batch_prompt(
            steps=batch_steps,
            report_evidence_by_step=report_evidence_by_step,
            sap_evidence=sap_evidence,
            plain_text=token_callback is not None,
        )
        logger.info(
            "analysis_prompt_prepared report_id=%s batch=%s/%s "
            "steps=%s chars=%s",
            report_id,
            batch_number,
            len(batches),
            len(batch_steps),
            len(batch_prompt),
        )

        llm_started = time.perf_counter()
        if token_callback is None:
            llm_result = llm_client.complete_json(
                system_prompt=SYSTEM_PROMPT,
                user_prompt=batch_prompt,
            )
        else:
            for step in batch_steps:
                step_number = step["step_number"]
                action = (
                    step.get("action")
                    or step.get("field")
                    or step.get("value")
                    or step.get("response")
                    or f"Execution step {step_number}"
                )
                token_callback(
                    f"\n\n**Step {step_number}: {action}**\n\n"
                )
            llm_client.stream_text(
                system_prompt=STREAM_TEXT_SYSTEM_PROMPT,
                user_prompt=batch_prompt,
                on_chunk=token_callback,
            )
            logger.info(
                "analysis_batch_completed report_id=%s batch=%s/%s "
                "steps=%s duration_seconds=%.2f",
                report_id,
                batch_number,
                len(batches),
                len(batch_steps),
                time.perf_counter() - llm_started,
            )
            continue
        batch_analyses = _extract_llm_analyses(llm_result)
        if not batch_analyses:
            logger.error(
                "llm_response_missing_analyses report_id=%s batch=%s/%s",
                report_id,
                batch_number,
                len(batches),
            )
            raise ValueError(
                f"LLM response for analysis batch {batch_number} "
                "must contain an 'analyses' list."
            )

        raw_analyses.extend(batch_analyses)
        logger.info(
            "analysis_batch_completed report_id=%s batch=%s/%s "
            "steps=%s duration_seconds=%.2f",
            report_id,
            batch_number,
            len(batches),
            len(batch_steps),
            time.perf_counter() - llm_started,
        )

    if token_callback is not None:
        return None

    return _validate_and_map_results(
        llm_result={"analyses": raw_analyses},
        steps=steps,
    )


def analyze_report(
    path: Path,
    report_id: str,
    token_callback: Callable[[str], None] | None = None,
    progress_callback: Callable[[str], None] | None = None,
) -> list[StepAnalysis] | None:
    """
    Analyze a complete SAP VA01 HTML report.

    Processing pipeline:

    1. Read HTML.
    2. Extract VA01 steps.
    3. Ingest report into RAG.
    4. Retrieve report evidence for all steps.
    5. Retrieve built-in SAP VA01 knowledge.
    6. Send bounded batches of steps to Ollama.
    7. Validate and return structured StepAnalysis objects.
    """

    started_at = time.perf_counter()

    logger.info(
        "analysis_started report_id=%s",
        report_id,
    )
    if progress_callback is not None:
        progress_callback("reading_report")

    # ---------------------------------------------------------
    # 1. Read HTML
    # ---------------------------------------------------------

    try:
        html = path.read_text(
            encoding="utf-8",
            errors="replace",
        )
    except OSError as exc:
        logger.exception(
            "report_read_failed report_id=%s",
            report_id,
        )
        raise ValueError(
            "The VA01 report could not be read."
        ) from exc

    # IMPORTANT:
    # extract_va01_steps expects HTML string, not Path.
    steps = extract_va01_steps(html)
    if progress_callback is not None:
        progress_callback("retrieving_evidence")

    logger.info(
        "steps_extracted report_id=%s count=%s",
        report_id,
        len(steps),
    )

    if not steps:
        raise ValueError(
            "No VA01 steps could be extracted from the report."
        )

    # ---------------------------------------------------------
    # 2. Get retrieval service
    # ---------------------------------------------------------

    retrieval_service = get_retrieval_service()

    # ---------------------------------------------------------
    # 3. Ingest uploaded report
    # ---------------------------------------------------------

    ingestion_started = time.perf_counter()

    retrieval_service.ingest_report(
        path,
        report_id,
    )
    if progress_callback is not None:
        progress_callback("report_indexed")

    logger.info(
        "report_ingestion_completed "
        "report_id=%s duration_seconds=%.2f",
        report_id,
        time.perf_counter() - ingestion_started,
    )

    # ---------------------------------------------------------
    # 4. Batch report retrieval
    # ---------------------------------------------------------

    report_retrieval_started = time.perf_counter()

    report_evidence_by_step: dict[int, list[Any]] = {}

    for step in steps:
        step_number = int(step["step_number"])

        query_parts = [
            step.get("action", ""),
            step.get("field", ""),
            step.get("value", ""),
            step.get("response", ""),
            step.get("error_message", ""),
        ]

        query = " ".join(
            part.strip()
            for part in query_parts
            if part and part.strip()
        )

        if not query:
            query = f"SAP VA01 step {step_number}"

        try:
            report_evidence_by_step[step_number] = (
                retrieval_service.retrieve_report_evidence(
                    query=query,
                    report_id=report_id,
                    top_k=3,
                )
            )
        except Exception:
            logger.exception(
                "report_retrieval_failed "
                "report_id=%s step=%s",
                report_id,
                step_number,
            )
            report_evidence_by_step[step_number] = []

    logger.info(
        "batch_report_retrieval_completed "
        "report_id=%s steps=%s duration_seconds=%.2f",
        report_id,
        len(steps),
        time.perf_counter() - report_retrieval_started,
    )

    # ---------------------------------------------------------
    # 5. Retrieve built-in SAP knowledge
    # ---------------------------------------------------------

    sap_started = time.perf_counter()

    # Use a small number of focused queries instead of one
    # SAP knowledge retrieval per execution step.
    sap_queries = [
        "SAP VA01 sales order creation process",
        "SAP VA01 order type sales organization distribution channel",
        "SAP VA01 material quantity plant availability",
        "SAP VA01 errors warnings validation troubleshooting",
    ]

    sap_evidence: list[Any] = []

    seen_ids: set[str] = set()

    for query in sap_queries:
        try:
            results = retrieval_service.retrieve_sap_knowledge(
                query=query,
                top_k=3,
            )
        except Exception:
            logger.exception(
                "sap_knowledge_retrieval_failed query=%s",
                query,
            )
            continue

        for result in results:
            chunk = getattr(result, "chunk", None)

            if chunk is None:
                continue

            chunk_id = str(
                getattr(
                    chunk,
                    "id",
                    id(chunk),
                )
            )

            if chunk_id in seen_ids:
                continue

            seen_ids.add(chunk_id)
            sap_evidence.append(result)

    logger.info(
        "batch_sap_knowledge_retrieval_completed "
        "queries=%s duration_seconds=%.2f",
        len(sap_queries),
        time.perf_counter() - sap_started,
    )

    logger.info(
        "all_evidence_prepared "
        "report_id=%s steps=%s duration_seconds=%.2f",
        report_id,
        len(steps),
        time.perf_counter() - report_retrieval_started,
    )
    if progress_callback is not None:
        progress_callback("evidence_ready")

    # ---------------------------------------------------------
    # 6. Analyze bounded batches of steps
    # ---------------------------------------------------------

    settings = get_settings()
    llm_client = OllamaClient(
        base_url=settings.llm_base_url,
        model=settings.llm_model,
        timeout=settings.llm_timeout_seconds,
        api_key=settings.llm_api_key,
    )

    logger.info(
        "ollama_analysis_started "
        "report_id=%s steps=%s batch_size=%s",
        report_id,
        len(steps),
        ANALYSIS_BATCH_SIZE,
    )

    llm_started = time.perf_counter()
    analyses = _analyze_steps_in_batches(
        steps=steps,
        report_evidence_by_step=report_evidence_by_step,
        sap_evidence=sap_evidence,
        llm_client=llm_client,
        report_id=report_id,
        token_callback=token_callback,
        progress_callback=progress_callback,
    )

    logger.info(
        "analysis_completed "
        "report_id=%s steps=%s llm_duration_seconds=%.2f "
        "total_duration_seconds=%.2f",
        report_id,
        len(analyses) if analyses is not None else len(steps),
        time.perf_counter() - llm_started,
        time.perf_counter() - started_at,
    )

    return analyses