from pydantic import BaseModel, ConfigDict, Field


class ExperimentRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1)
    baseline: dict
    candidate: dict


def compare(request: ExperimentRequest) -> dict:
    base, candidate = request.baseline, request.candidate
    metrics = {}
    for key in ("accuracy", "complete"):
        if key in base and key in candidate:
            metrics[key] = {"baseline": base[key], "candidate": candidate[key], "improved": candidate[key] >= base[key]}
    passed = bool(candidate.get("passed")) and candidate.get("duplicate_count", 1) == 0 and not candidate.get("missing") and not candidate.get("unexpected")
    return {"name": request.name, "metrics": metrics, "candidate_passed": passed,
            "regression_gate": "pass" if passed else "fail",
            "recommendation": "保留候选方案" if passed else "拒绝候选方案，先修复回归问题"}
