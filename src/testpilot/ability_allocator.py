"""基于审核通过的六维画像进行匹配和均衡分配。"""

from dataclasses import dataclass, replace

from .models import Assignment, AssignmentResult, TestCase, Tester

LEVEL = {"Unknown": -1, "L1": 1, "L2": 2, "L3": 3, "L4": 4}
RANK = {"暂不适合": 0, "证据不足": 1, "有条件适合": 2, "适合": 3, "高度适合": 4}


@dataclass(frozen=True)
class Judgment:
    tester_id: str
    caswid: str
    level: str
    decision: str
    score: int
    reason: str
    evidence: tuple[str, ...] = ()


def _profile_dimensions(profile: dict) -> dict[str, dict]:
    return {item["dimension"]: item for item in profile.get("dimensions", [])}


def judge(case_profile: dict, tester_id: str, tester_profile: dict) -> Judgment:
    requirements = case_profile.get("requirements", [])
    dimensions = _profile_dimensions(tester_profile)
    core_gaps, unknowns, levels, evidence = [], [], [], []
    shortfalls = []
    for requirement in requirements:
        skill = requirement["skill"]
        minimum = requirement.get("minimum", "Unknown")
        actual = dimensions.get(skill, {}).get("level", "Unknown")
        if requirement.get("kind") == "辅助":
            if LEVEL.get(actual, -1) < LEVEL.get(minimum, -1):
                shortfalls.append(skill)
            continue
        if actual != "Unknown":
            levels.append(LEVEL.get(actual, -1))
        proof = dimensions.get(skill, {}).get("evidence", [])
        evidence.extend(
            f"{skill} · {e[:180]}"
            for e in proof[:2]
            if isinstance(e, str) and e.strip()
        )
        if (
            actual not in LEVEL
            or minimum not in LEVEL
            or actual == "Unknown"
            or minimum == "Unknown"
            or not any(isinstance(e, str) and e.strip() for e in proof)
        ):
            unknowns.append(skill)
        elif LEVEL.get(actual, -1) < LEVEL.get(minimum, -1):
            if requirement.get("kind") == "核心":
                core_gaps.append(f"{skill} 需要 {minimum}，当前 {actual}")
    if not any(r.get("kind") == "核心" for r in requirements):
        unknowns.append("用例要求")
    if core_gaps:
        decision = "暂不适合"
    elif unknowns:
        decision = "证据不足"
    elif shortfalls:
        decision = "有条件适合"
    elif (
        levels
        and min(levels) >= 4
        and dimensions.get("A05", {}).get("level") in ("L3", "L4")
        and dimensions["A05"].get("evidence")
    ):
        decision = "高度适合"
    else:
        decision = "适合"
    score = max(0, min(100, 50 + 15 * (RANK[decision] - 2)))
    score += min(levels, default=0)
    reason = f"核心能力满足情况：{'通过' if not core_gaps and not unknowns else '待核实' if not core_gaps else '；'.join(core_gaps)}"
    if shortfalls:
        reason += "；辅助能力需指导 " + "、".join(shortfalls)
    if unknowns:
        reason += f"；缺少证据：{', '.join(sorted(set(unknowns)))}"
    reason += " · " + "、".join(
        f"{r['skill']} {dimensions.get(r['skill'], {}).get('level', 'Unknown')}/{r.get('minimum', 'Unknown')}"
        for r in requirements
    )
    return Judgment(
        tester_id,
        case_profile["caswid"],
        f"L{min(levels)}" if levels else "Unknown",
        decision,
        score,
        reason,
        tuple(evidence),
    )


def allocate_by_ability(
    cases: list[TestCase],
    testers: list[Tester],
    case_profiles: dict[str, dict],
    tester_profiles: dict[str, dict],
    per_tester: int | None = None,
    votes=None,
) -> tuple[AssignmentResult, list[Judgment]]:
    result = AssignmentResult()
    judgments: list[Judgment] = []
    eligible_profiles = {
        tid: p for tid, p in tester_profiles.items() if p.get("status") == "approved"
    }
    missing_people = [
        t.tester_id for t in testers if t.tester_id not in eligible_profiles
    ]
    if missing_people:
        result.warnings.append(
            f"以下人员画像尚未审核通过，不能参与能力分配：{', '.join(missing_people)}"
        )
    for case in cases:
        profile = case_profiles.get(case.caswid)
        if not profile:
            result.unassigned.append((case.caswid, "缺少用例画像"))
            continue
        for tester in testers:
            if tester.tester_id in eligible_profiles:
                judgments.append(
                    judge(
                        profile, tester.tester_id, eligible_profiles[tester.tester_id]
                    )
                )
    # 每条用例流向一位合格学生或未分配出口。递增边成本让同等条件下任务数更均衡。
    from ortools.graph.python import min_cost_flow
    from math import ceil

    if not cases:
        return result, judgments
    people = {t.tester_id: t for t in testers if t.tester_id in eligible_profiles}
    n = len(cases)
    limit = per_tester if per_tester is not None else ceil(n / max(1, len(people)))
    flow = min_cost_flow.SimpleMinCostFlow()
    case_nodes = {c.caswid: i for i, c in enumerate(cases)}
    nodes = {tid: n + i for i, tid in enumerate(sorted(people))}
    sink = n + len(nodes)
    edges = {}
    for i, j in enumerate(judgments):
        vote = (votes or {}).get((j.caswid, j.tester_id))
        if vote:
            j = replace(
                j,
                score=j.score + {"优先": 2, "常规": 0, "需核实": -2}[vote],
                reason=j.reason + " · 模型建议" + vote,
            )
            judgments[i] = j
        if j.decision in {"适合", "高度适合"}:
            edge = flow.add_arc_with_capacity_and_unit_cost(
                case_nodes[j.caswid], nodes[j.tester_id], 1, 100 - j.score
            )
            edges[edge] = j
    for node in nodes.values():
        for i in range(min(n, limit)):
            flow.add_arc_with_capacity_and_unit_cost(
                node,
                sink,
                1,
                (n * 110 if per_tester is None and i >= n // max(1, len(people)) else 0)
                + i * 2,
            )
    for node in case_nodes.values():
        flow.set_node_supply(node, 1)
        flow.add_arc_with_capacity_and_unit_cost(node, sink, 1, (120 + 112 * n) * n)
    flow.set_node_supply(sink, -n)
    if flow.solve() != flow.OPTIMAL:
        raise ValueError("无法生成分配方案，请核对用例编号")
    chosen = {j.caswid: j for edge, j in edges.items() if flow.flow(edge)}
    available = {j.caswid for j in edges.values()}
    for case in cases:
        if not case_profiles.get(case.caswid):
            continue
        j = chosen.get(case.caswid)
        if not j:
            reason = (
                "合适人员名额已满"
                if case.caswid in available
                else "没有达到核心能力要求且有审核通过画像的候选人"
            )
            result.unassigned.append((case.caswid, reason))
            continue
        person = people[j.tester_id]
        result.assignments.append(
            Assignment(
                case.caswid,
                j.tester_id,
                person.name,
                f"{j.decision} · {j.reason}",
                case.execution_version,
                case.execution_date,
                person.fixed_device or person.tester_id,
                "待带教确认",
                case.module,
                case_profiles[case.caswid].get("difficulty", case.difficulty),
            )
        )
    if result.unassigned:
        result.warnings.append(f"自动分配每人最多 {limit} 条，请复核未分配项")
    return result, judgments
