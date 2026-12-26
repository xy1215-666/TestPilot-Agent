def improvement_suggestion(result: dict) -> dict:
    actions = []
    if result.get("duplicate_count", 0):
        actions.append("加强 caswid 去重校验")
    if result.get("missing"):
        actions.append("在确认前检查用例集合是否完整")
    if result.get("unexpected"):
        actions.append("拒绝不属于当前批次的用例")
    if result.get("accuracy", 0) < 1:
        actions.append("要求匹配理由引用人员和用例双方证据")
    return {"source_run": result.get("id"), "actions": actions or ["保持当前规则"], "requires_human_review": True}
