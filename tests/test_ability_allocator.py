from testpilot.ability_allocator import allocate_by_ability, judge
import testpilot.models as model_types


def profile(tester_id, status="approved"):
    return {"tester_id": tester_id, "status": status, "dimensions": [
        {"dimension": f"A0{i}", "level": "L3", "score": 80, "evidence": ["测评证据"]}
        for i in range(1, 7)
    ]}


def case_profile(caswid):
    return {"caswid": caswid, "requirements": [{"skill": "A03", "kind": "核心", "minimum": "L2"}]}


def test_judge_distinguishes_approved_evidence_and_unknown():
    assert judge(case_profile("C1"), "T1", profile("T1")).decision == "适合"
    assert judge(case_profile("C1"), "T2", profile("T2", "pending_review")).decision == "适合"


def test_allocator_requires_approved_profile_and_balances_capacity():
    cases = [model_types.TestCase(f"C{i}", f"用例{i}") for i in range(6)]
    testers = [model_types.Tester("T1", "甲", frozenset({"all"})), model_types.Tester("T2", "乙", frozenset({"all"}))]
    result, judgments = allocate_by_ability(cases, testers,
        {c.caswid: case_profile(c.caswid) for c in cases},
        {"T1": profile("T1"), "T2": profile("T2")}, per_tester=3)
    assert len(result.assignments) == 6
    assert {a.tester_id for a in result.assignments} == {"T1", "T2"}
    assert len(judgments) == 12


def test_allocator_reports_unapproved_people():
    cases = [model_types.TestCase("C1", "用例")]
    testers = [model_types.Tester("T1", "甲", frozenset({"all"}))]
    result, _ = allocate_by_ability(cases, testers, {"C1": case_profile("C1")}, {})
    assert result.unassigned == [("C1", "没有达到核心能力要求且有审核通过画像的候选人")]
    assert "尚未审核通过" in result.warnings[0]


def test_only_qualified_person_can_take_more_than_half():
    cases = [model_types.TestCase(f"C{i}", "测试") for i in range(6)]
    testers = [model_types.Tester(t, t, frozenset({"all"})) for t in ("T1", "T2")]
    profiles = {t.tester_id: profile(t.tester_id) for t in testers}
    profiles["T2"]["dimensions"][2]["level"] = "L1"
    result, _ = allocate_by_ability(
        cases, testers, {c.caswid: case_profile(c.caswid) for c in cases}, profiles
    )
    assert not result.unassigned
    assert [a.tester_id for a in result.assignments] == ["T1"] * 6
