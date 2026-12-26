import json
from fastapi import APIRouter, HTTPException, Request
from ..db import session
from ..db_service import fetch_cases
from ..services.analysis import current
from ..services.evaluation import build, evaluate
from ..assessment_service import save_assessment
from ..grading_service import get_assessment, latest_submission, save_grading


def register(app, database):
    router = APIRouter(tags=["综合测评与能力证据"])

    @router.post("/releases/{rid}/comprehensive")
    def paper(rid: int, ai: bool = False):
        with session(database) as db:
            cases = fetch_cases(db, rid)
            version = db.execute(
                "SELECT version,release_name FROM releases WHERE id=?", (rid,)
            ).fetchone()
            if not version:
                raise HTTPException(404, "版本不存在")
            profiles = current(db, rid)
        result = build(cases, profiles, " · ".join(version), ai)
        with session(database) as db:
            return save_assessment(db, result, "模型选材" if ai else "本地综合")

    @router.post("/assessments/{aid}/questions/{qid}/suggest")
    def suggest(aid: int, qid: str):
        from ..core.inference import choose

        with session(database) as db:
            exam = db.execute(
                "SELECT assessment_json FROM assessments WHERE id=? AND status='draft'",
                (aid,),
            ).fetchone()
            if not exam:
                raise HTTPException(409, "仅草稿允许生成建议")
            q = next(
                (
                    v
                    for v in json.loads(exam[0])["questions"]
                    if v["question_id"] == qid
                ),
                None,
            )
            if not q or q["options"]:
                raise HTTPException(422, "请选择主观题")
        return choose(
            "根据用例和题型生成一道新中文测试题，沿用原评分要点，不写答案，不编造产品事实，不超过80字",
            dict(
                context=q["prompt"].split("\n")[0].split(" · 如何")[0][:700],
                kind=q["question_type"],
                points=q["expected_points"],
            ),
            {"question": "中文问句"},
            draft=True,
        )

    @router.post("/offline/{aid}/grade/{tid}")
    def grade(aid: int, tid: str, ai: bool = False):
        def revision(db):
            return db.execute(
                "SELECT MAX(id) FROM tester_profiles WHERE tester_id=?", (tid,)
            ).fetchone()[0]

        with session(database) as db:
            sub = latest_submission(db, aid, tid)
            if not sub:
                raise HTTPException(404, "没有答卷")
            exam = get_assessment(db, aid)
            rev = revision(db)
        result = evaluate(exam, sub, ai)
        with session(database) as db:
            db.execute("BEGIN IMMEDIATE")
            if (
                rev != revision(db)
                or exam != get_assessment(db, aid)
                or sub != latest_submission(db, aid, tid)
            ):
                raise HTTPException(409, "画像或试卷已变化，请刷新重试")
            return save_grading(db, result, "模型初评" if ai else "offline")

    @router.get("/tester-profiles/{tid}/experience")
    def experience(tid: str, request: Request):
        student = getattr(request.state, "identity", {}).get("role") == "student"
        with session(database) as db:
            modules = db.execute(
                """SELECT c.module, COUNT(DISTINCT e.assignment_id) tasks, COUNT(DISTINCT a.release_id) releases,
            MAX(e.execution_date) recent FROM execution_owners o JOIN execution_results e ON e.id=o.result_id
            JOIN assignments a ON a.id=e.assignment_id JOIN assignment_cases c ON c.assignment_id=a.id
            WHERE o.tester_id=? AND e.completed=1 AND a.release_id IS NOT NULL GROUP BY c.module ORDER BY tasks DESC,c.module""",
                (tid,),
            )
            history = []
            for row in db.execute(
                """SELECT id,source,status,created_at,profile_json FROM tester_profiles WHERE tester_id=? AND (?=0 OR status='approved') ORDER BY id DESC""",
                (tid, student),
            ):
                profile = json.loads(row["profile_json"])
                history.append(
                    dict(
                        id=row["id"],
                        date=row["created_at"],
                        source=row["source"],
                        status=row["status"],
                        exam=profile.get("assessment_id"),
                        evidence={
                            d["dimension"]: bool(d.get("evidence"))
                            and d["level"] != "Unknown"
                            for d in profile["dimensions"]
                        },
                        levels={
                            d["dimension"]: d["level"] for d in profile["dimensions"]
                        },
                    )
                )
            return dict(modules=[dict(r) for r in modules], history=history)

    app.include_router(router)
