"""LangGraph 编排。决策工具只读或生成预览，对话工具仅按版本查询，外部模型路由显式开启。"""

import json
from typing import Literal, TypedDict

from fastapi import HTTPException
from langgraph.graph import END, START, StateGraph
from pydantic import BaseModel, Field

from .ability_service import _approved_tester_profiles
from .agent import configured_model
from .db import session
from .feedback_service import recommend_exchange
from .runtime_config import model_status
from .v2_report import release_summary


class Context(BaseModel):
    feedback_id: int | None = None
    code: str | None = None
    tid: str | None = None


class Action(BaseModel):
    question: str = Field(default="", max_length=500)
    context: Context | None = None
    mode: Literal["inspect", "preview", "feedback", "dialogue"] = "inspect"
    feedback_id: int | None = None
    use_model: bool = False


class State(TypedDict, total=False):
    action: Action
    rid: int
    steps: list[str]
    counts: dict
    answer: str
    preview: dict
    recommendations: list[dict]
    commentary: str
    model_error: str
    destination: str
    context: dict
    intent: str


def register(app, database, tools):
    def inspect(s):
        rid = s["rid"]
        with session(database) as db:
            db.execute("BEGIN")
            if not db.execute("SELECT 1 FROM releases WHERE id=?", (rid,)).fetchone():
                raise ValueError("版本不存在")
            total = db.execute(
                "SELECT COUNT(*) FROM release_cases WHERE release_id=?", (rid,)
            ).fetchone()[0]
            report = release_summary(db, rid)
            counts = dict(
                cases=total,
                approved=len(_approved_tester_profiles(db)),
                assigned=report["total"],
                completed=report["completed"],
                feedback=db.execute(
                    "SELECT COUNT(*) FROM task_feedback WHERE release_id=? AND status='open'",
                    (rid,),
                ).fetchone()[0],
            )
        if not total:
            message = "版本没有用例，请先导入并创建新版本。"
        elif counts["assigned"]:
            message = f"还剩 {report['remaining']} 条任务，待处理反馈 {counts['feedback']} 条。"
        elif not counts["approved"]:
            message = "还没有通过审核的学生，请先完成测评和画像审核。"
        else:
            message = (
                f"已有 {counts['approved']} 份已审核画像，可为 {total} 条用例生成预览。"
            )
        return dict(
            counts=counts,
            answer=message,
            steps=["检查版本", "核对能力画像", "统计进度与反馈"],
        )

    def allocate(s):
        if not s["counts"]["cases"] or s["counts"]["assigned"]:
            return {}
        rid = s["rid"]
        with session(database) as db:
            if not db.execute(
                "SELECT 1 FROM release_requirements WHERE release_id=?", (rid,)
            ).fetchone():
                from .services.analysis import batch

                batch(db, rid, "分配助手")
        p = tools.preview_allocation(rid, "ability")
        return dict(
            preview=p,
            answer=f"已生成 {len(p['assignments'])} 条分配建议，待处理 {len(p['unassigned'])} 条。请审核后发布。",
            counts={**s["counts"], "unassigned": len(p["unassigned"])},
            steps=s["steps"] + ["分析用例要求", "全局匹配", "检查未分配项"],
        )

    def recommend(s):
        with session(database) as db:
            db.execute("BEGIN")
            row = db.execute(
                "SELECT * FROM task_feedback WHERE release_id=? AND id=? AND status='open'",
                (s["rid"], s["action"].feedback_id),
            ).fetchone()
            if not row:
                raise ValueError("反馈已变化，请刷新")
            data = recommend_exchange(db, s["rid"], row["caswid"], row["reason"], False)
            if data["current_tester_id"] != row["tester_id"]:
                raise ValueError("任务已转交")
            candidates = [
                {k: j[k] for k in ("tester_id", "decision", "reason")}
                for j in data["recommendations"]
            ]
            return dict(
                recommendations=candidates,
                steps=s["steps"] + ["核实反馈归属", "筛选能力达标的接手人"],
                answer=f"找到 {len(candidates)} 位能力达标的候选人。请带教核实情况后决定是否换人。",
            )

    def options(c):
        if not c["cases"]:
            return ["检查 Excel 必填列，导入后新建版本。", "核实当前版本是否选对。"]
        if c["assigned"]:
            actions = [
                "在执行报告中核对完成进度和缺陷记录。",
                "检查任务详情与执行证据。",
            ]
            if c["feedback"]:
                actions.insert(0, "优先处理学生反馈，再决定是否转交任务。")
            return actions
        if not c["approved"]:
            return [
                "核对测评提交情况，完成初评和画像审核。",
                "确认学生已收到试卷，提醒未交卷的学生。",
            ]
        if c.get("unassigned"):
            return [
                "逐项检查缺少的能力证据，不要强行发布。",
                "核对合格人员名额，并为人工调整填写依据。",
            ]
        if "unassigned" in c:
            return [
                "对照能力要求复核执行人，再确认发布。",
                "核对各人任务数量与匹配依据后再发布。",
            ]
        return [
            "生成分配预览，核对未分配原因和匹配等级。",
            "在批量分配前复核高难度用例的能力要求。",
        ]

    def explain(s):
        if not s["action"].use_model:
            return {}
        try:
            provider = model_status().provider
            c = s["counts"]
            prompt = f"测试版本共{c['cases']}条，已分配{c['assigned']}条，已完成{c['completed']}条，待处理反馈{c['feedback']}条，审核通过{c['approved']}人。"
            if "unassigned" in c:
                prompt += f"预览未分配{c['unassigned']}条。"
            choices = dict(zip("ABC", options(c)))
            prompt += (
                "按当前情况选择最有用的带教建议，只回复一个大写字母。"
                + json.dumps(choices, ensure_ascii=False)
            )
            if provider == "qwen-cpu":
                from .local_inference import explain as local_explain

                key = local_explain(
                    json.dumps(
                        dict(prompt=prompt, options=list(choices)), ensure_ascii=False
                    )
                )
            else:
                model = app.state.agent_model or configured_model(provider=provider)
                if model is None:
                    raise ValueError()
                key = model.bind(max_tokens=12).invoke([("user", prompt)]).text.strip()
            if key not in choices:
                raise ValueError()
            return dict(
                commentary=choices[key], steps=s["steps"] + ["模型选择后续建议"]
            )
        except Exception:
            return dict(model_error="模型未配置或请求失败，保留本地分析结果")

    from .services.dialogue import answer

    def dialogue(s):
        return answer(database, s["rid"], s["action"])

    graph = StateGraph(State)
    graph.add_node("dialogue", dialogue)
    graph.add_edge("dialogue", END)
    for name, fn in [
        ("check", inspect),
        ("match", allocate),
        ("suggest", recommend),
        ("explain", explain),
    ]:
        graph.add_node(name, fn)
    graph.add_edge(START, "check")
    graph.add_conditional_edges(
        "check",
        lambda s: s["action"].mode,
        {
            "inspect": "explain",
            "preview": "match",
            "feedback": "suggest",
            "dialogue": "dialogue",
        },
    )
    graph.add_edge("match", "explain")
    graph.add_edge("suggest", "explain")
    graph.add_edge("explain", END)
    runner = graph.compile()

    @app.post("/releases/{rid}/assistant")
    def assistant(rid: int, action: Action):
        try:
            return runner.invoke({"action": action, "rid": rid})
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from exc
