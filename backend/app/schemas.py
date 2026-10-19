from datetime import datetime

from pydantic import BaseModel, ConfigDict


class Finding(BaseModel):
    tool: str
    rule: str
    severity: str  # high | medium | low
    file: str
    line: int
    message: str


class ReviewSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    source_type: str
    source_ref: str
    status: str
    attempts: int
    error: str | None
    stats: dict
    created_at: datetime
    finished_at: datetime | None


class ReviewDetail(ReviewSummary):
    findings: list[Finding]
    doc_names: list[str]


class GithubReviewRequest(BaseModel):
    url: str
