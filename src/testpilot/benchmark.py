"""离线 Benchmark 基线，用于评测分配结果的完整性和正确性。"""
from collections import Counter
from pydantic import BaseModel, ConfigDict, Field


class BenchmarkCase(BaseModel):
    model_config = ConfigDict(extra="forbid")
    caswid: str
    expected_tester_id: str


class BenchmarkRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1)
    cases: list[BenchmarkCase] = Field(min_length=1)
    assignments: list[dict] = Field(min_length=1)


def evaluate(request: BenchmarkRequest) -> dict:
    expected = {item.caswid: item.expected_tester_id for item in request.cases}
    actual = [item.get("caswid") for item in request.assignments]
    actual_map = {item.get("caswid"): item.get("tester_id") for item in request.assignments}
    duplicate_count = len(actual) - len(set(actual))
    missing = sorted(set(expected) - set(actual))
    unexpected = sorted(set(actual) - set(expected))
    correct = sum(actual_map.get(case_id) == tester_id for case_id, tester_id in expected.items())
    return {"name": request.name, "total": len(expected), "correct": correct,
            "accuracy": correct / len(expected), "duplicate_count": duplicate_count,
            "missing": missing, "unexpected": unexpected,
            "complete": not duplicate_count and not missing and not unexpected,
            "passed": correct == len(expected) and not duplicate_count and not missing and not unexpected}
