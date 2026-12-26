"""测评答卷、实操证据和六维能力评分。"""
import json
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field

DIMENSIONS = ("A01", "A02", "A03", "A04", "A05", "A06")
LEVELS = ("L1", "L2", "L3", "L4", "Unknown")


class Answer(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    question_id: str
    answer: str = Field(min_length=1)
    practical_evidence: list[str] = Field(default_factory=list)


class Submission(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    tester_id: str
    assessment_id: int
    answers: list[Answer] = Field(min_length=1)


class QuestionGrade(BaseModel):
    model_config = ConfigDict(extra="forbid")
    question_id: str
    level: Literal["L1", "L2", "L3", "L4", "Unknown"]
    score: int = Field(ge=0, le=100)
    evidence: list[str] = Field(min_length=1)
    feedback: str = Field(min_length=1)


class DimensionGrade(BaseModel):
    model_config = ConfigDict(extra="forbid")
    dimension: Literal["A01", "A02", "A03", "A04", "A05", "A06"]
    level: Literal["L1", "L2", "L3", "L4", "Unknown"]
    score: int = Field(ge=0, le=100)
    evidence: list[str] = Field(min_length=1)
    rationale: str = Field(min_length=1)


class GradingResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
    tester_id: str
    assessment_id: int
    question_grades: list[QuestionGrade] = Field(min_length=1)
    dimensions: list[DimensionGrade] = Field(min_length=6, max_length=6)
    overall_notes: str = Field(min_length=1)
    needs_review: bool = True


GRADING_PROMPT = """你是 eLux 测试带教，按试卷中的 Rubric 评阅一名实习生。
只能使用试卷、考生答案和实操证据，不能根据 Bug 数、通过率或完成数量推断能力。
每道题给出 L1-L4 或 Unknown、0-100 分、可定位的证据和简短反馈。
六个维度都必须输出。证据不足用 Unknown，并将 needs_review 设为 true。
实操证据只能证明对应的实际执行表现，笔试答案不能直接证明实操能力。
输出严格符合 schema 的 JSON。"""


def validate_grading(result: GradingResult, exam: dict, submission: Submission) -> GradingResult:
    questions = {q["question_id"] for q in exam["questions"]}
    graded = {q.question_id for q in result.question_grades}
    submitted = {a.question_id for a in submission.answers}
    if graded != questions or submitted != questions:
        raise ValueError("答卷或评分的题目集合与试卷不一致")
    if result.tester_id != submission.tester_id or result.assessment_id != submission.assessment_id:
        raise ValueError("评分对象与答卷不一致")
    if {d.dimension for d in result.dimensions} != set(DIMENSIONS):
        raise ValueError("评分必须覆盖六个能力维度")
    return result


def grade_submission(model, exam: dict, submission: Submission) -> GradingResult:
    schema = json.dumps(GradingResult.model_json_schema(), ensure_ascii=False)
    payload = {"exam": exam, "submission": submission.model_dump(mode="json")}
    reply = model.bind(response_format={"type": "json_object"}).invoke([
        ("system", GRADING_PROMPT + "\nSchema:\n" + schema),
        ("human", json.dumps(payload, ensure_ascii=False)),
    ])
    return validate_grading(GradingResult.model_validate(json.loads(reply.text)), exam, submission)
