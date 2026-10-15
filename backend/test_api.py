import re

import pytest
from fastapi.testclient import TestClient

from app.api.dependencies import get_report_repository
from app.api.routes import analysis as analysis_routes
from app.api.routes import reports as report_routes
from app.main import app
from app.repositories.report_repository import ReportRepository
from app.schemas.analysis import StepAnalysis


@pytest.fixture
def api_client(tmp_path):
    repository = ReportRepository(tmp_path / "reports", max_size_bytes=256)
    app.dependency_overrides[get_report_repository] = lambda: repository
    with TestClient(app, raise_server_exceptions=False) as client:
        yield client
    app.dependency_overrides.clear()


def test_health_and_readiness(api_client):
    health = api_client.get("/health")
    assert health.json() == {"status": "ok"}
    assert health.headers["x-request-id"]
    assert api_client.get("/ready").json() == {"status": "ready"}


def test_upload_and_parse_report_end_to_end(api_client):
    report_html = (
        "<html><head><title>Order</title></head><body>"
        '<section class="step"><div class="stephead">Step 1</div>'
        '<div class="gui-top">SAP Easy Access</div>'
        '<div class="stepbody"><p>Enter VA01</p></div>'
        '<span class="tcode">VA01</span></section>'
        "</body></html>"
    )
    uploaded = api_client.post(
        "/api/reports/upload",
        files={"file": ("report.html", report_html, "text/html")},
    )

    assert uploaded.status_code == 201
    report_id = uploaded.json()["report_id"]
    assert re.fullmatch(r"[0-9a-f]{32}", report_id)

    parsed = api_client.post(f"/api/reports/{report_id}/parse")
    assert parsed.status_code == 200
    assert parsed.json()["report"]["title"] == "Order"
    assert parsed.json()["report"]["steps"][0]["value"] == "VA01"


def test_upload_rejects_unsupported_type_and_oversized_content(api_client):
    unsupported = api_client.post(
        "/api/reports/upload",
        files={"file": ("report.html", b"<html></html>", "application/octet-stream")},
    )
    oversized = api_client.post(
        "/api/reports/upload",
        files={"file": ("report.html", b"x" * 257, "text/html")},
    )

    assert unsupported.status_code == 400
    assert oversized.status_code == 413
    assert list((api_client.app.dependency_overrides[get_report_repository]().directory).iterdir()) == []


def test_report_routes_validate_ids_and_query_parameters(api_client):
    invalid_id = api_client.post("/api/reports/not-a-valid-id/parse")
    invalid_query = api_client.post(
        "/api/retrieval/query",
        json={"query": "", "top_k": 100},
    )

    assert invalid_id.status_code == 400
    assert invalid_query.status_code == 422
    assert invalid_query.json()["detail"] == "Request validation failed."


def test_unhandled_errors_return_a_generic_api_response(api_client, monkeypatch):
    uploaded = api_client.post(
        "/api/reports/upload",
        files={"file": ("report.html", b"<html></html>", "text/html")},
    )
    report_id = uploaded.json()["report_id"]

    def fail_to_parse(_):
        raise RuntimeError("private implementation detail")

    monkeypatch.setattr(report_routes, "parse_html_report", fail_to_parse)
    response = api_client.post(f"/api/reports/{report_id}/parse")

    assert response.status_code == 500
    assert response.json() == {"detail": "Internal server error."}
    assert "private implementation detail" not in response.text
    assert response.headers["x-request-id"]


def test_streaming_analysis_emits_tokens_and_final_analysis(
    api_client,
    monkeypatch,
):
    uploaded = api_client.post(
        "/api/reports/upload",
        files={"file": ("report.html", b"<html></html>", "text/html")},
    )
    report_id = uploaded.json()["report_id"]

    def fake_analyze_report(
        path,
        requested_report_id,
        token_callback,
        progress_callback,
    ):
        assert requested_report_id == report_id
        progress_callback("evidence_ready")
        token_callback("Analysis text")
        return None

    monkeypatch.setattr(
        analysis_routes,
        "analyze_report",
        fake_analyze_report,
    )

    response = api_client.post(
        f"/api/reports/{report_id}/analyze/stream"
    )

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")
    assert response.headers["cache-control"] == "no-cache, no-transform"
    assert response.headers["content-encoding"] == "identity"
    assert 'event: status\ndata: {"status":"started"' in response.text
    assert '"status":"evidence_ready"' in response.text
    assert "event: token\ndata: Analysis text\n\n" in response.text
    assert 'event: done\ndata: {"report_id":"' in response.text
    assert '"analyses"' not in response.text


def test_structured_analysis_endpoint_returns_analysis_payload(
    api_client,
    monkeypatch,
):
    uploaded = api_client.post(
        "/api/reports/upload",
        files={"file": ("report.html", b"<html></html>", "text/html")},
    )
    report_id = uploaded.json()["report_id"]

    def fake_analyze_report(*_args):
        return [
            StepAnalysis(
                step_number=1,
                layman_explanation="The order was created.",
                expected_behavior="The order is saved.",
                observed_behavior="The save completed.",
                potential_issue="More information is required.",
                possible_root_cause="More information is required.",
                suggested_solution="More information is required.",
                confidence=0.5,
                supporting_sources=[],
            )
        ]

    monkeypatch.setattr(
        analysis_routes,
        "analyze_report",
        fake_analyze_report,
    )
    response = api_client.post(
        f"/api/reports/{report_id}/analyze"
    )

    assert response.status_code == 200
    assert response.json()["analyses"][0]["step_number"] == 1
