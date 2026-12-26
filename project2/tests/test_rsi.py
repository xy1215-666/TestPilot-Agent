from evaluation.rsi import improvement_suggestion


def test_rsi_suggests_safe_actions():
    result = improvement_suggestion({"id": 1, "accuracy": 0.5, "duplicate_count": 1, "missing": ["C2"], "unexpected": []})
    assert result["requires_human_review"] is True
    assert len(result["actions"]) >= 2
