import json
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field


class DimensionChange(BaseModel):
    model_config = ConfigDict(extra="forbid")
    dimension: Literal["A01", "A02", "A03", "A04", "A05", "A06"]
    before: Literal["L1", "L2", "L3", "L4", "Unknown"]
    after: Literal["L1", "L2", "L3", "L4", "Unknown"]
    reason: str = Field(min_length=1)
    evidence: list[str] = Field(min_length=1)


class ProfileUpdateProposal(BaseModel):
    model_config = ConfigDict(extra="forbid")
    tester_id: str
    changes: list[DimensionChange]
    summary: str = Field(min_length=1)
    needs_review: bool = True


PROMPT = """你是测试带教，只根据当前画像和执行证据提出能力画像更新建议。
没有充分证据时保持原等级。每个变更必须引用输入中的证据原文。
不要根据完成数量、Bug 数量或通过率直接推断能力。输出严格符合 schema，needs_review 必须为 true。"""


def propose_update(model, tester_id: str, current: dict, evidence: list[dict]) -> ProfileUpdateProposal:
    schema = json.dumps(ProfileUpdateProposal.model_json_schema(), ensure_ascii=False)
    response = model.bind(response_format={"type": "json_object"}).invoke([
        ("system", PROMPT + "\nSchema:\n" + schema),
        ("human", json.dumps({"tester_id": tester_id, "current": current, "evidence": evidence}, ensure_ascii=False)),
    ])
    proposal = ProfileUpdateProposal.model_validate(json.loads(response.text))
    if proposal.tester_id != tester_id:
        raise ValueError("画像更新对象不一致")
    source_text = " ".join(item["content"] for item in evidence)
    for change in proposal.changes:
        if not any(quote in source_text for quote in change.evidence):
            raise ValueError("画像更新建议中的证据无法在执行记录中定位")
    return proposal
