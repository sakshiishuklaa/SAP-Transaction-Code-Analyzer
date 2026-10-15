import json
from types import SimpleNamespace

import pytest

from app.services.analysis import _analyze_steps_in_batches


def _step(step_number: int) -> dict[str, int | str]:
    return {
        "step_number": step_number,
        "action": f"Action {step_number}",
        "response": "Completed",
    }


def _analysis(step_number: int) -> dict:
    return {
        "step_number": step_number,
        "layman_explanation": f"Step {step_number} was completed.",
        "expected_behavior": "The action completes.",
        "observed_behavior": "Completed",
        "potential_issue": "More information is required.",
        "possible_root_cause": "More information is required.",
        "suggested_solution": "More information is required.",
        "confidence": 0.5,
        "supporting_sources": [],
    }


class RecordingLLM:
    def __init__(self) -> None:
        self.prompts: list[str] = []

    def complete_json(self, system_prompt: str, user_prompt: str) -> dict:
        payload = json.loads(user_prompt)
        self.prompts.append(user_prompt)
        return {
            "analyses": [
                _analysis(step["step"]["step_number"])
                for step in payload["steps"]
            ]
        }


def test_analysis_requests_are_bounded_and_results_keep_report_order():
    steps = [_step(number) for number in range(1, 28)]
    evidence_by_step = {
        number: [
            SimpleNamespace(
                chunk=SimpleNamespace(
                    text="e" * 1450,
                    metadata={"step": number},
                ),
                score=0.75,
            )
        ]
        for number in range(1, 28)
    }
    llm = RecordingLLM()

    analyses = _analyze_steps_in_batches(
        steps=steps,
        report_evidence_by_step=evidence_by_step,
        sap_evidence=[],
        llm_client=llm,
        report_id="report-1",
    )

    assert len(llm.prompts) == 27
    assert sum(map(len, llm.prompts)) > 40000
    assert max(map(len, llm.prompts)) < 4000
    assert all(len(json.loads(prompt)["steps"]) == 1 for prompt in llm.prompts)
    assert [analysis.step_number for analysis in analyses] == list(range(1, 28))


def test_analysis_batch_rejects_response_without_analyses():
    class EmptyLLM:
        def complete_json(self, system_prompt: str, user_prompt: str) -> dict:
            return {}

    with pytest.raises(ValueError, match="batch 1 must contain"):
        _analyze_steps_in_batches(
            steps=[_step(1)],
            report_evidence_by_step={},
            sap_evidence=[],
            llm_client=EmptyLLM(),
            report_id="report-1",
        )


def test_streaming_analysis_emits_plain_text_without_json():
    class StreamingLLM:
        def stream_text(self, system_prompt, user_prompt, on_chunk):
            payload = json.loads(user_prompt)
            assert "plain text" in payload["task"]
            on_chunk("The step completed.")
            return "The step completed."

    received_tokens = []
    analyses = _analyze_steps_in_batches(
        steps=[_step(4)],
        report_evidence_by_step={},
        sap_evidence=[],
        llm_client=StreamingLLM(),
        report_id="report-1",
        token_callback=received_tokens.append,
    )

    assert received_tokens == [
        "\n\n**Step 4: Action 4**\n\n",
        "The step completed.",
    ]
    assert analyses is None


def test_streaming_analysis_adds_heading_for_each_step():
    class StreamingLLM:
        def stream_text(self, system_prompt, user_prompt, on_chunk):
            payload = json.loads(user_prompt)
            step_number = payload["steps"][0]["step"]["step_number"]
            on_chunk(f"Analysis for step {step_number}.")

    received_tokens = []
    _analyze_steps_in_batches(
        steps=[_step(1), _step(2)],
        report_evidence_by_step={},
        sap_evidence=[],
        llm_client=StreamingLLM(),
        report_id="report-1",
        token_callback=received_tokens.append,
    )

    assert received_tokens == [
        "\n\n**Step 1: Action 1**\n\n",
        "Analysis for step 1.",
        "\n\n**Step 2: Action 2**\n\n",
        "Analysis for step 2.",
    ]
