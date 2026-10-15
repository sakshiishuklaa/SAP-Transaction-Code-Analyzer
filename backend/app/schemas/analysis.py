from pydantic import BaseModel, Field


class SupportingSource(BaseModel):
    source: str
    excerpt: str
    relevance_score: float = Field(
        ge=0,
        le=1,
    )

    source_document: str
    section: str
    chunk: str

    report_step: int = Field(
        ge=1
    )

    retrieved_evidence: str


class StepAnalysis(BaseModel):
    step_number: int = Field(
        ge=1
    )

    layman_explanation: str = Field(
        min_length=1
    )

    expected_behavior: str = Field(
        min_length=1
    )

    observed_behavior: str = Field(
        min_length=1
    )

    potential_issue: str = Field(
        min_length=1
    )

    possible_root_cause: str = Field(
        min_length=1
    )

    suggested_solution: str = Field(
        min_length=1
    )

    confidence: float = Field(
        ge=0,
        le=1,
    )

    supporting_sources: list[
        SupportingSource
    ]


class AnalysisResponse(BaseModel):
    report_id: str
    status: str
    analyses: list[StepAnalysis]