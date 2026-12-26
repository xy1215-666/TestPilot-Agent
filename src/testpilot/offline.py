"""本地测评与版本级能力要求。所有规则输出都可由带教复核。"""

import json
import re
from fastapi import HTTPException, Request
from pydantic import BaseModel
from .assessment import DIMENSIONS, validate_exam
from .assessment_service import save_assessment
from .assessment_grading import LEVELS
from .grading_service import get_assessment
from .db import session
from .db_service import fetch_cases
from .v2_service import review_profile

BANK = [
    (
        "选择题",
        "执行前发现设备版本与用例不符，首先怎么做？",
        ["按现状通过", "核对目标版本与前置条件，记录差异", "直接报产品缺陷"],
        ["核对目标版本与前置条件，记录差异"],
    ),
    (
        "用例设计题",
        "如何补充测试覆盖？写出具体输入和验证点。",
        [],
        ["正常", "异常", "边界", "预期"],
    ),
    (
        "场景分析题",
        "连接服务器失败，如何区分环境和产品问题？",
        [],
        ["网线", "日志", "对照", "复现"],
    ),
    (
        "选择题",
        "eLux 需要重装目标版本，采用哪套环境？",
        ["安装盘刷机并连接服务器网线", "仅连接无线网络", "仅更换显示器"],
        ["安装盘刷机并连接服务器网线"],
    ),
    (
        "实操题",
        "完成一次测试并记录过程，尚未操作请如实说明。",
        [],
        ["版本", "步骤", "实际", "截图"],
    ),
    (
        "场景分析题",
        "假设发现异常，写一份可复现的缺陷报告。",
        [],
        ["环境", "步骤", "预期", "实际"],
    ),
]


def requirements(case):
    text = " ".join(
        [case.module, case.summary, case.steps, case.precondition, case.expected_result]
    )
    # 五档用例难度，最高档需要带教核实的 L4。
    level = {1: "L1", 2: "L2", 3: "L2", 4: "L3", 5: "L4"}.get(
        case.difficulty, "Unknown"
    )
    skills = {"A01": "核对需求与预期", "A05": "按步骤执行"}
    for dim, pattern, reason in [
        ("A04", "firmware|network|rdp|citrix|usb|刷机|网线|网络|安装|固件", "环境配置"),
        ("A03", "diagnos|debug|log\\b|排查|诊断|日志", "故障分析"),
        ("A02", "boundary|invalid|边界|异常|组合", "场景设计"),
        ("A06", "report|缺陷|报告", "缺陷记录"),
    ]:
        if re.search(pattern, text, re.I):
            skills[dim] = reason
    return {
        "caswid": case.caswid,
        "requirements": [
            dict(skill=k, minimum=level, kind="辅助" if k=="A01" else "核心", reason=v)
            for k, v in skills.items()
        ],
    }


class PaperEdit(BaseModel):
    title: str
    prompts: list[str]
    points: list[list[str]]


class Review(BaseModel):
    profile_id: int
    levels: dict[str, str]
    comment: str = ""


def register(app, database):
    @app.get("/releases/{rid}/requirements")
    def case_analysis(rid: int, caswid: str | None = None):
        with session(database) as db:
            row = db.execute(
                "SELECT payload FROM release_requirements WHERE release_id=?", (rid,)
            ).fetchone()
            saved = json.loads(row[0]) if row else {}
            if caswid is None:
                return {
                    "items": [
                        saved.get(c.caswid) or requirements(c)
                        for c in fetch_cases(db, rid)
                    ]
                }
            if caswid in saved:
                return saved[caswid]
            case = next((c for c in fetch_cases(db, rid) if c.caswid == caswid), None)
            if not case:
                raise HTTPException(404, "本版本没有该用例")
            return requirements(case)

    @app.post("/releases/{rid}/exam")
    def exam(rid: int):
        with session(database) as db:
            cases = fetch_cases(db, rid)
            if not cases:
                raise HTTPException(422, "版本没有用例")
            questions = []
            for i, (kind, prompt, options, points) in enumerate(BANK):
                case = cases[i % len(cases)]
                questions.append(
                    dict(
                        question_id=f"Q{i + 1}",
                        dimension=DIMENSIONS[i],
                        question_type=kind,
                        prompt=f"{case.summary} · {prompt}",
                        options=options,
                        expected_points=points,
                        rubric={"Unknown": "证据不足", "L3": "要点完整，须带教复核"},
                        source_case_ids=[case.caswid],
                    )
                )
            version = db.execute(
                "SELECT version,release_name FROM releases WHERE id=?", (rid,)
            ).fetchone()
            paper = validate_exam(
                dict(
                    title=" · ".join(version) + " 能力测评",
                    instructions="结合实际测试环境作答。实操题请附证据说明。",
                    questions=questions,
                    coverage=list(DIMENSIONS),
                ),
                {c.caswid for c in cases},
            )
            return save_assessment(db, paper, "offline")

    @app.post("/offline/{aid}/edit")
    def edit_paper(aid: int, edit: PaperEdit):
        with session(database) as db:
            db.execute("BEGIN IMMEDIATE")
            paper = get_assessment(db, aid)
            if (
                not paper
                or len(edit.prompts) != len(paper["questions"])
                or len(edit.points) != len(edit.prompts)
                or not edit.title.strip()
            ):
                raise HTTPException(422, "请核对标题与题目数量")
            for q, prompt, points in zip(paper["questions"], edit.prompts, edit.points):
                if (
                    not prompt.strip()
                    or not points
                    or any(not p.strip() for p in points)
                ):
                    raise HTTPException(422, "题目和评分要点不能为空")
                if q["options"] and (len(points) != 1 or points[0] not in q["options"]):
                    raise HTTPException(422, "请选择正确答案")
                q.update(
                    prompt=prompt.strip(), expected_points=list(dict.fromkeys(points))
                )
            paper["title"] = edit.title.strip()
            if not db.execute(
                "UPDATE assessments SET title=?,assessment_json=? WHERE id=? AND status='draft'",
                (paper["title"], json.dumps(paper, ensure_ascii=False), aid),
            ).rowcount:
                raise HTTPException(409, "已发布的试卷不能修改")
            return {"id": aid}

    @app.post("/offline/review/{tid}")
    def review(tid: str, edit: Review, request: Request):
        with session(database) as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute(
                "SELECT * FROM tester_profiles WHERE tester_id=? ORDER BY id DESC LIMIT 1",
                (tid,),
            ).fetchone()
            if not row or row["id"] != edit.profile_id:
                raise HTTPException(409, "画像已更新，请重新加载")
            if set(edit.levels) != set(DIMENSIONS) or not set(
                edit.levels.values()
            ) <= set(LEVELS):
                raise HTTPException(422, "请核对六维等级")
            profile = json.loads(row["profile_json"])
            changed = False
            for d in profile["dimensions"]:
                if d["level"] != edit.levels[d["dimension"]]:
                    changed = True
                    d["level"] = edit.levels[d["dimension"]]
                    d["evidence"].append("带教复核 · " + edit.comment)
            if changed:
                if not edit.comment.strip():
                    raise HTTPException(422, "修改等级需要说明依据")
                db.execute(
                    "INSERT INTO tester_profiles(tester_id,profile_json,source,status) VALUES(?,?,'mentor','pending_review')",
                    (tid, json.dumps(profile, ensure_ascii=False)),
                )
            db.execute(
                "INSERT OR IGNORE INTO testers(tester_id,name) SELECT tester_id,name FROM student_accounts WHERE tester_id=?",
                (tid,),
            )
            actor = getattr(request.state, "identity", {}).get("identity", "mentor")
            return review_profile(db, tid, actor, "approved", edit.comment)
