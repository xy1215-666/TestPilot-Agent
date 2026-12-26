"""Model-assisted ranking only within the approved ability matrix."""

from collections import Counter
from ..core.inference import choose
from ..runtime_config import model_status
from ..audit_service import record
from ..assessment import DIMENSIONS

ELIGIBLE = {"高度适合", "适合"}


def model_votes(cases, profiles, students):
    if not students or not cases:
        raise ValueError("需要用例和已审核的学生画像")
    votes = {}
    people = list(students)
    for offset in range(0, len(cases), 10):
        chunk = cases[offset : offset + 10]
        for start in range(0, len(people), 5):
            group = people[start : start + 5]
            persons = {}
            for i, tid in enumerate(group):
                dims = {d["dimension"]: d for d in students[tid]["dimensions"]}
                persons[str(i)] = [
                    [
                        dims.get(k, {}).get("level", "Unknown"),
                        next(iter(dims.get(k, {}).get("evidence", [])), "")[:18],
                    ]
                    for k in DIMENSIONS
                ]
            tasks = {
                str(i): [
                    c.summary[:45],
                    c.steps[:32],
                    [
                        [r["skill"], r["minimum"], r["kind"]]
                        for r in profiles.get(c.caswid, {}).get("requirements", [])
                    ],
                ]
                for i, c in enumerate(chunk)
            }
            ids = {
                f"q{i}s{j}": (c.caswid, tid)
                for i, c in enumerate(chunk)
                for j, tid in enumerate(group)
            }
            out = choose(
                "逐对比较测试任务q与学生s。学生画像按A01到A06列出等级和证据摘要。优先选有独立执行证据且达到核心要求的人。P优先 N常规 R需核实",
                dict(q=tasks, s=persons),
                {k: ["N", "P", "R"] for k in ids},
            )
            if set(out) != set(ids):
                raise ValueError("模型漏掉匹配项")
            for k, v in out.items():
                votes[ids[k]] = {"P": "优先", "N": "常规", "R": "需核实"}[v]
    return votes


def enrich(plan, cases, profiles, students, votes):
    by_code = {c.caswid: c for c in cases}
    pairs = {(j["caswid"], j["tester_id"]) for j in plan["judgments"]}
    expected = {
        (code, t["tester_id"])
        for code in by_code
        for t in plan["people"]
        if code in profiles
    }
    if pairs != expected or len(pairs) != len(plan["judgments"]):
        raise ValueError("匹配项遗漏或重复")
    for j in plan["judgments"]:
        code, tid = j["caswid"], j["tester_id"]
        c = by_code[code]
        x = profiles[code]
        field = x.get("evidence_field", "steps")
        quote = (
            getattr(c, field, "")
            if field
            in ("module", "steps", "summary", "expected_result", "precondition")
            else ""
        )
        j.update(
            profile_id=students[tid].get("profile_id"),
            revision=x.get("revision"),
            case_evidence=(quote or c.summary)[:350],
            source=x.get("source", "规则"),
            model_vote=votes.get((code, tid)),
            difficulty=x.get("difficulty", c.difficulty),
        )
    plan["model"] = model_status().model if votes else None
    return plan


def validate_publication(db, rid, plan, result, overrides, reason, notes, actor):
    people = {p["tester_id"] for p in plan["people"]}
    owners = {a.caswid: a.tester_id for a in result.assignments}
    counts = Counter(owners.values())
    if not people or len(owners) != len(result.assignments) or set(counts) - people:
        raise ValueError("请核对人员与用例")
    low, extra = divmod(len(owners), len(people))
    if any(not low <= counts[t] <= low + bool(extra) for t in people):
        raise ValueError("人数配额不平衡，请同步交换另一条任务")
    pairs = {(j["caswid"], j["tester_id"]): j for j in plan["judgments"]}
    exceptions = {}
    for code, tid in owners.items():
        j = pairs.get((code, tid))
        if not j or j["decision"] not in ELIGIBLE:
            note = notes.get(code, "").strip() or (
                reason.strip() if len(overrides) == 1 else ""
            )
            if overrides.get(code) != tid or not note:
                raise ValueError(f"{code} 需逐条说明协助安排")
            exceptions[code] = note
    record(
        db,
        "ability_publish",
        actor,
        str(rid),
        dict(
            model=plan.get("model"),
            owners=owners,
            overrides=overrides,
            reason=reason,
            exceptions=exceptions,
            judgments=plan["judgments"],
        ),
    )
