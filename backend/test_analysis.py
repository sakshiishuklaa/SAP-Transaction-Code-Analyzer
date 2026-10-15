from pathlib import Path

from app.rag.retrieval import RetrievalService
from app.services.analysis import AnalysisService


class FakeLLM:
    def __init__(self):
        self.prompts = []

    def complete_json(self, system_prompt: str, user_prompt: str) -> dict:
        self.prompts.append((system_prompt, user_prompt))
        return {
            "step_number": 1,
            "layman_explanation": "The user starts the sales order.",
            "expected_behavior": "The VA01 start screen should open.",
            "observed_behavior": "The report shows the VA01 screen.",
            "potential_issue": "More information is required.",
            "possible_root_cause": "More information is required.",
            "suggested_solution": "More information is required.",
            "confidence": 0.5,
            "supporting_sources": [
                {
                    "source": "report.html",
                    "excerpt": "Step 1 VA01",
                    "relevance_score": 0.9,
                }
            ],
        }


def test_analysis_retrieves_context_for_each_step(tmp_path: Path):
    report = tmp_path / "report.html"
    report.write_text(
        '<html><body><section class="step"><div class="stephead">Step 1</div>'
        '<div class="gui-top">SAP Easy Access</div><div class="stepbody"><p>Enter VA01</p></div>'
        '<span class="tcode">VA01</span></section></body></html>',
        encoding="utf-8",
    )
    llm = FakeLLM()

    analyses = AnalysisService(RetrievalService(), llm).analyze_report(report, "report1")

    assert len(analyses) == 1
    assert analyses[0].step_number == 1
    assert llm.prompts
    assert "retrieved_evidence" in llm.prompts[0][1]
    assert "VA01" in llm.prompts[0][1]
