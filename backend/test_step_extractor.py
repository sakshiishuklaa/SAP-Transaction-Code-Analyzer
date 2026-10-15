from pathlib import Path

from app.services.step_extractor import extract_va01_steps


SAMPLE_REPORT = Path(__file__).parents[1] / "uploads" / "9c149e7909ef4262a6e47a4fcbeeaab6.html"


def test_extracts_ordered_va01_steps_and_fields():
    steps = extract_va01_steps(SAMPLE_REPORT.read_text(encoding="utf-8"))

    assert [step["step_number"] for step in steps] == list(range(1, 8))
    assert steps[0]["screen"] == "SAP Easy Access — User Menu"
    assert steps[0]["value"] == "VA01"
    assert steps[1]["field"] == "Order Type"
    assert "OR" in steps[1]["value"]
    assert steps[5]["status"] in {"Error", "Warning"}
    assert "requested date" in steps[5]["response"].lower()
    assert "5000123456" in steps[6]["response"]


def test_returns_empty_steps_for_report_without_step_sections():
    assert extract_va01_steps("<html><body><h1>Report</h1></body></html>") == []
