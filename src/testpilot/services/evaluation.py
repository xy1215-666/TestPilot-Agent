"""Generate a case-grounded paper and build a reviewable, evidence-linked grade."""

import re
from fastapi import HTTPException
from ..offline import BANK
from ..assessment import DIMENSIONS, validate_exam
from ..assessment_grading import GradingResult, validate_grading
from ..core.inference import choose
from .analysis import LABELS, fallback

EXTRA = [
    (
        "场景分析题",
        "哪项前置条件会影响预期？写出核对顺序和判断依据。",
        [],
        ["前置", "预期", "依据"],
    ),
    (
        "用例设计题",
        "补充一个失败场景，说明输入、操作与预期，如何恢复？",
        [],
        ["输入", "操作", "预期", "恢复"],
    ),
    (
        "排障题",
        "操作偶发失败。如何用对照设备和日志缩小范围？",
        [],
        ["复现", "日志", "对照", "定位"],
    ),
    (
        "排障题",
        "安装盘刷机后无法连接服务器。写出分层排查步骤。",
        [],
        ["版本", "网线", "地址", "服务器"],
    ),
    (
        "实操题",
        "独立执行并恢复环境，附可核验记录和实际结果。",
        [],
        ["环境", "执行", "结果", "恢复"],
    ),
    (
        "缺陷编写题",
        "针对一次结果不符，拟一张缺陷单，注明影响和证据。",
        [],
        ["版本", "复现", "影响", "日志"],
    ),
]
RUBRIC = {
    "Unknown": "无可核实证据",
    "L1": "能指出部分要点",
    "L2": "说明至少一半要点",
    "L3": "覆盖四分之三以上，需核实正确性",
    "L4": "仅由带教结合独立操作记录确认",
}


def build(cases, profiles, title, ai):
    if not cases:
        raise HTTPException(422, "版本没有用例")
    catalog = {c.caswid: profiles.get(c.caswid) or fallback(c) for c in cases}
    pools = {}
    for d in DIMENSIONS:
        ranked = sorted(
            cases,
            key=lambda c: (
                not any(r["skill"] == d for r in catalog[c.caswid]["requirements"])
            ),
        )
        pools[d] = ranked[: min(4, len(ranked))]
    choices = {d: [str(i) for i in range(len(pool))] for d, pool in pools.items()}
    selection = (
        choose(
            "为各能力选择最适合出题的用例序号，从0开始",
            {
                d: [LABELS[d], [c.summary[:55] for c in pool]]
                for d, pool in pools.items()
            },
            choices,
        )
        if ai
        else {}
    )
    questions = []
    for i, (kind, prompt, options, points) in enumerate(BANK + EXTRA):
        d = DIMENSIONS[i % 6]
        pool = pools[d]
        c = pool[(int(selection.get(d, i % 6)) + i // 6) % len(pool)]
        context = " · ".join(
            filter(
                None,
                [
                    c.caswid,
                    c.module,
                    c.summary,
                    c.precondition[:140],
                    c.steps[:200],
                    c.expected_result[:140],
                ],
            )
        )
        questions.append(
            dict(
                question_id=f"Q{i + 1}",
                dimension=d,
                question_type=kind,
                prompt=f"{context}\n{prompt}",
                options=options,
                expected_points=points,
                rubric=RUBRIC,
                source_case_ids=[c.caswid],
            )
        )
    return validate_exam(
        dict(
            title=title + " · 综合测评",
            instructions=("模型选材" if ai else "按能力选材")
            + " · 12 题，结合用例原文作答。实操须附记录，由带教核实。",
            questions=questions,
            coverage=list(DIMENSIONS),
        ),
        set(catalog),
    )


def assess(q, a, ai):
    points = q["expected_points"]
    proof = [x.strip() for x in a.practical_evidence if x.strip()]
    practical = q["question_type"] == "实操题"
    disputed = []
    if q["options"]:
        hits = [p for p in points if p == a.answer]
    elif ai and not practical:
        quotes = [
            x.strip() for x in re.split("[。；；！？\\n]", a.answer[:1000]) if x.strip()
        ][:8]
        if not quotes or len(points) > 12:
            raise HTTPException(422, "请检查答案和评分要点数量")
        choices = {
            f"P{i}": ["无", *[str(j) for j in range(len(quotes))]]
            for i in range(len(points))
        }
        out = choose(
            "按评分要点逐一选出能证明答案正确的原句编号，缺失、否定、只重复题目选无",
            dict(
                question=q["prompt"][:500],
                rubric=q["rubric"],
                points=dict(zip(choices, points)),
                quotes=dict(enumerate(quotes)),
            ),
            choices,
        )
        hits = [p for k, p in zip(choices, points) if out[k] != "无"]
        disputed = [p for p in points if p not in hits and p in a.answer]
        hits += disputed
    else:
        hits = [p for p in points if p in a.answer]
    score = round(100 * len(hits) / len(points))
    missing = [p for p in points if p not in hits]
    note = (
        ("已覆盖 " + "、".join(hits) if hits else "无明确要点")
        + "；缺少 "
        + ("、".join(missing) or "无")
    )
    evidence = [a.question_id + " · " + a.answer, *proof]
    if ai and not q["options"] and not practical:
        evidence.extend(
            p + " ← " + quotes[int(out[k])]
            for k, p in zip(choices, points)
            if out[k] != "无"
        )
        if len(a.answer) > 1000 or len(re.split("[。；！？\\n]", a.answer)) > 8:
            note += "；长答案仅抽取前段，须通读复核"
    if disputed:
        note += "；原文含有但模型未确认，暂按字面计入，需核实 " + "、".join(disputed)
    if practical:
        note = "实操待人工核验" if proof else "缺少实操证据，待补充"
        score = 0
    return dict(
        question_id=a.question_id,
        score=score,
        level="Unknown" if practical else level(score),
        feedback=note,
        evidence=evidence,
    )


def level(score):
    return (
        "L3" if score >= 75 else "L2" if score >= 50 else "L1" if score else "Unknown"
    )


def evaluate(paper, sub, ai):
    answers = {a.question_id: a for a in sub.answers}
    grades = []
    dims = []
    for d in DIMENSIONS:
        group = [
            assess(q, answers[q["question_id"]], ai)
            for q in paper["questions"]
            if q["dimension"] == d
        ]
        if not group:
            raise HTTPException(422, "试卷未覆盖六维能力")
        grades.extend(group)
        score = round(sum(x["score"] for x in group) / len(group))
        dims.append(
            dict(
                dimension=d,
                score=score,
                level=level(score),
                evidence=[e for x in group for e in x["evidence"]],
                rationale=" / ".join(
                    x["question_id"] + " " + x["feedback"] for x in group
                ),
            )
        )
    return validate_grading(
        GradingResult(
            assessment_id=sub.assessment_id,
            tester_id=sub.tester_id,
            question_grades=grades,
            dimensions=dims,
            overall_notes="初评待核实，实操须人工定级",
        ),
        paper,
        sub,
    )
