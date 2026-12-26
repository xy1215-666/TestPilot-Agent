from typing import Literal
from pydantic import BaseModel, Field, ConfigDict


class Skill(BaseModel):
    skill: Literal["A01", "A02", "A03", "A04", "A05", "A06"]
    minimum: Literal["L1", "L2", "L3", "L4", "Unknown"]
    kind: Literal["核心", "辅助"]


class Correction(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    revision: int
    requirements: list[Skill] = Field(min_length=1, max_length=6)
    difficulty: int = Field(ge=1, le=5)
    note: str = Field(min_length=1, max_length=500)
    risk: str = Field(default="", max_length=500)
    modules: list[str] = Field(default_factory=list, max_length=10)
    evidence_field: Literal[
        "summary", "steps", "expected_result", "precondition", "module"
    ] = "summary"
