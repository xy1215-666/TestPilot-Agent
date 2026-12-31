from pydantic import BaseModel, Field
from typing import Literal


class CaseProfileAnalyzeRequest(BaseModel):
    caswid: str
    summary: str
    module: str | None = None
    precondition: str | None = None
    steps: str | None = None
    expected_result: str | None = None
    source: str = "ai"
    use_model: bool = False


class AttendanceRequest(BaseModel):
    available_hours: float = Field(ge=0, le=8, strict=True)


class ReleaseRequest(BaseModel):
    version: str
    release_name: str
    execution_date: str = ""
    staging_revision: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")


class Confirmation(BaseModel):
    notes: dict[str, str] = Field(default_factory=dict)
    preview_id: str
    feedback_id: int | None = None
    overrides: dict[str, str] = Field(default_factory=dict)
    reason: str = ""


class ChangePreview(BaseModel):
    new_tester_id: str
    reason: str


class ReassignmentRequest(BaseModel):
    new_tester_id: str
    reason: str
    new_device: str = ""


class FeedbackRequest(BaseModel):
    reason: str = Field(min_length=1, max_length=1000)


class ProfileReviewRequest(BaseModel):
    profile_id: int | None = None
    review_revision: int | None = Field(default=None, ge=0)
    reviewer: str = Field(min_length=1, max_length=100)
    decision: Literal["approved", "rejected", "needs_update"]
    comment: str = ""


class EvidenceRequest(BaseModel):
    evidence_type: str = Field(min_length=1, max_length=50)
    content: str = Field(min_length=1, max_length=5000)
    created_by: str = Field(min_length=1, max_length=100)


class FeedbackResolutionRequest(BaseModel):
    status: Literal["open", "in_progress", "resolved", "rejected"]
    response: str = ""


class ExecutionRequest(BaseModel):
    execution_date: str
    result: str
    comment: str = ""
    bug_id: str = ""
    completed: bool = True
    config: str = Field(default="", max_length=3000)
    image_version: str = Field(default="", max_length=200)
    image_file: str = Field(default="", max_length=500)
    image_path: str = Field(default="", max_length=1000)
    log_text: str = Field(default="", max_length=20000)


class LoginRequest(BaseModel):
    role: Literal["mentor", "student"]
    username: str = Field(min_length=1)
    password: str = Field(min_length=1)


class PasswordChangeRequest(BaseModel):
    username: str = Field(min_length=1)
    old_password: str = Field(min_length=1)
    new_password: str = Field(min_length=6)


class JiraImportRequest(BaseModel):
    jql: str = Field(min_length=1, max_length=2000)
    limit: int = Field(default=100, ge=1, le=1000)


class MentorCreateRequest(BaseModel):
    username: str = Field(min_length=1)
    password: str = Field(min_length=6)


class StudentCreateRequest(BaseModel):
    tester_id: str = Field(min_length=1)
    name: str = Field(min_length=1)
