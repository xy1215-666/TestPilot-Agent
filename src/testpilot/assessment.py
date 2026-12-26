import json
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field

DIMENSIONS = ("A01","A02","A03","A04","A05","A06")

class Question(BaseModel):
    model_config = ConfigDict(extra="forbid")
    question_id: str
    question_type: Literal["选择题","场景分析题","用例设计题","实操题","排障题","缺陷编写题"]
    dimension: Literal["A01","A02","A03","A04","A05","A06"]
    prompt: str
    options: list[str] = Field(default_factory=list)
    expected_points: list[str] = Field(min_length=1)
    rubric: dict[str, str] = Field(min_length=1)
    source_case_ids: list[str] = Field(min_length=1)

class Assessment(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: str
    instructions: str
    questions: list[Question] = Field(min_length=1)
    coverage: list[str] = Field(min_length=1)

PROMPT = """你是 eLux 测试带教，负责生成一套统一的实习生能力测评。
只根据输入的测试用例画像出题，不能编造产品事实。覆盖 A01 需求理解、A02 测试思维、A03 问题分析、A04 技术基础、A05 实际执行、A06 缺陷描述。
题型必须包含选择题、场景分析题、用例设计题、实操题。每题标注一个主要维度。
expected_points 写可观察的答题要点。rubric 使用 L1、L2、L3、L4 或 Unknown 作为键，描述行为证据。
source_case_ids 必须来自输入。实际操作题可以要求考生在指定设备上完成，但不要声称已经完成。
输出 JSON，严格符合 schema。"""


def validate_exam(data: dict, case_ids: set[str]) -> Assessment:
    exam = Assessment.model_validate(data)
    if set(exam.coverage) != set(DIMENSIONS):
        raise ValueError("试卷必须覆盖六个通用能力维度")
    if not {"选择题","场景分析题","用例设计题","实操题"} <= {q.question_type for q in exam.questions}:
        raise ValueError("试卷必须包含四种题型")
    for question in exam.questions:
        if not set(question.source_case_ids) <= case_ids:
            raise ValueError(f"{question.question_id} 引用了不存在的用例")
        if question.question_type == "选择题" and len(question.options) < 2:
            raise ValueError(f"{question.question_id} 选择题选项不足")
        if "Unknown" not in question.rubric and not any(k in question.rubric for k in ("L1","L2","L3","L4")):
            raise ValueError(f"{question.question_id} 缺少 Rubric")
    return exam


def generate_exam(model, profiles: list[dict]) -> Assessment:
    if not profiles:
        raise ValueError("至少需要一条用例画像")
    case_ids = {profile["caswid"] for profile in profiles}
    schema = json.dumps(Assessment.model_json_schema(), ensure_ascii=False)
    response = model.bind(response_format={"type":"json_object"}).invoke([
        ("system", PROMPT + "\nSchema:\n" + schema),
        ("human", json.dumps(profiles, ensure_ascii=False)),
    ])
    return validate_exam(json.loads(response.text), case_ids)
