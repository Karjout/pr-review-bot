from pydantic import BaseModel, Field


class PullRequestRef(BaseModel):
    number: int
    head_sha: str = Field(alias="sha")


class PullRequestPayload(BaseModel):
    number: int
    head: dict  # {"sha": "...", "ref": "..."}
    diff_url: str


class RepositoryPayload(BaseModel):
    full_name: str


class PullRequestWebhook(BaseModel):
    action: str
    number: int
    pull_request: PullRequestPayload
    repository: RepositoryPayload


class LLMFinding(BaseModel):
    file: str
    line: int | None = None
    severity: str  # info | warning | error | security
    category: str  # e.g. "security", "style", "bug-risk", "performance"
    message: str


class LLMReviewResult(BaseModel):
    findings: list[LLMFinding] = []
    summary: str = ""
