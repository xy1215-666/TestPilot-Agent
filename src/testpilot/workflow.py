"""LangGraph 编排版本检查、能力分配预览和反馈建议。"""

from typing import Literal, TypedDict

from fastapi import HTTPException
from langgraph.graph import END, START, StateGraph
from pydantic import BaseModel, ConfigDict

from .ability_service import _approved_tester_profiles
from .db import session
from .feedback_service import recommend_exchange
from .v2_report import release_summary


class Action(BaseModel):
    model_config = ConfigDict(extra="forbid")
    mode: Literal["preview", "feedback"]
    feedback_id: int | None = None


class State(TypedDict, total=False):
    action: Action
    rid: int
    steps: list[str]
    counts: dict
    answer: str
    preview: dict
    recommendations: list[dict]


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

                batch(db, rid, "智能分配")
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

    graph = StateGraph(State)
    for name, fn in [
        ("check", inspect),
        ("match", allocate),
        ("suggest", recommend),
    ]:
        graph.add_node(name, fn)
    graph.add_edge(START, "check")
    graph.add_conditional_edges(
        "check",
        lambda s: s["action"].mode,
        {
            "preview": "match",
            "feedback": "suggest",
        },
    )
    graph.add_edge("match", END)
    graph.add_edge("suggest", END)
    runner = graph.compile()

    @app.post("/releases/{rid}/assistant")
    def allocation_workflow(rid: int, action: Action):
        try:
            return runner.invoke({"action": action, "rid": rid})
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from exc
