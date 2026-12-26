from testpilot.v3_experiment import ExperimentRequest, compare


def test_candidate_passes_regression_gate():
    result = compare(ExperimentRequest(name="prompt-v2", baseline={"accuracy": .8}, candidate={
        "accuracy": .9, "passed": True, "duplicate_count": 0, "missing": [], "unexpected": []}))
    assert result["regression_gate"] == "pass"
    assert result["metrics"]["accuracy"]["improved"] is True


def test_candidate_with_missing_cases_fails_gate():
    result = compare(ExperimentRequest(name="bad", baseline={}, candidate={
        "accuracy": 1, "passed": False, "duplicate_count": 0, "missing": ["C1"], "unexpected": []}))
    assert result["regression_gate"] == "fail"
