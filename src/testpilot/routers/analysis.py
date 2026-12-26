import json
from fastapi import APIRouter, Request, HTTPException
from ..db import session
from ..db_service import fetch_cases
from ..services import analysis as svc
from ..schemas.analysis import Correction


def actor(request):
    return getattr(request.state, "identity", {}).get("identity", "mentor")


def analyze_one(database, rid, code, user, force=False):
    with session(database) as db:
        c = svc.get_case(db, rid, code)
        old = svc.current(db, rid).get(code, {})
        saved = svc.cached(db, c, True)
        if force and saved and saved["source"] == "带教":
            raise HTTPException(409, "已有带教结论，请使用人工复核修改")
    candidate = svc.semantic(c) if force or not saved else saved
    with session(database) as db:
        db.execute("BEGIN IMMEDIATE")
        items = svc.current(db, rid)
        if old != items.get(code, {}):
            raise HTTPException(409, "分析已变化，请刷新")
        latest = svc.cached(db, c, True)
        if latest and latest["source"] == "带教":
            candidate = latest
        result = svc.record(db, rid, c, candidate, user, items)
        svc.save(db, rid, items)
        return result


def job(db, rid):
    row = db.execute(
        "SELECT payload FROM analysis_jobs WHERE release_id=?", (rid,)
    ).fetchone()
    return (
        json.loads(row[0])
        if row
        else {"codes": [], "done": 0, "failed": [], "reused": 0}
    )


def save_job(db, rid, state):
    db.execute(
        "INSERT INTO analysis_jobs VALUES(?,?) ON CONFLICT(release_id) DO UPDATE SET payload=excluded.payload",
        (rid, json.dumps(state)),
    )


def register(app, database):
    router = APIRouter(prefix="/releases/{rid}", tags=["用例分析"])

    @router.post("/analyze")
    def batch(rid: int, request: Request):
        with session(database) as db:
            return svc.batch(db, rid, actor(request))

    @router.post("/analysis/model")
    def model(rid: int, caswid: str, request: Request):
        return analyze_one(database, rid, caswid, actor(request), True)

    @router.post("/analysis/review")
    def review(rid: int, caswid: str, request: Request, edit: Correction):
        with session(database) as db:
            return svc.review(db, rid, caswid, edit, actor(request))

    @router.get("/analysis/history")
    def history(rid: int, caswid: str):
        with session(database) as db:
            c = svc.get_case(db, rid, caswid)
            out = []
            originals = {}
            for source in db.execute(
                """SELECT s.release_id,s.payload FROM release_cases s JOIN test_cases t ON s.case_id=t.id WHERE t.caswid=?""",
                (caswid,),
            ):
                originals[source[0]] = json.loads(source[1])
            for row in db.execute(
                "SELECT * FROM analysis_history WHERE caswid=? ORDER BY id DESC LIMIT 30",
                (caswid,),
            ):
                x = json.loads(row["payload"])
                out.append(
                    dict(
                        id=row["id"],
                        actor=row["actor"],
                        date=row["created_at"],
                        release=row["release_id"],
                        changed=row["fingerprint"] != svc.fingerprint(c),
                        changes={
                            k: dict(before=v, after=getattr(c, k))
                            for k, v in originals.get(row["release_id"], {}).items()
                            if k in svc.FIELDS and v != getattr(c, k)
                        },
                        analysis=x,
                    )
                )
            return {"items": out}

    @router.get("/analysis/job")
    def progress(rid: int):
        with session(database) as db:
            return job(db, rid)

    @router.post("/analysis/job")
    def start(rid: int, retry: bool = False):
        with session(database) as db:
            db.execute("BEGIN IMMEDIATE")
            past = job(db, rid)
            if past["done"] < len(past["codes"]):
                return past
            codes = (
                [f["code"] for f in past["failed"]]
                if retry
                else [c.caswid for c in fetch_cases(db, rid)]
            )
            state = dict(codes=codes, done=0, failed=[], reused=0)
            save_job(db, rid, state)
            return state

    @router.post("/analysis/next")
    def advance(rid: int, request: Request):
        with session(database) as db:
            state = job(db, rid)
        if state["done"] >= len(state["codes"]):
            return state
        code = state["codes"][state["done"]]
        error = None
        try:
            result = analyze_one(database, rid, code, actor(request))
        except HTTPException as err:
            if err.status_code == 503:
                raise
            error = err.detail
        with session(database) as db:
            db.execute("BEGIN IMMEDIATE")
            latest = job(db, rid)
            if latest != state:
                return latest
            if error:
                state["failed"].append({"code": code, "error": error})
            elif result.get("origin"):
                state["reused"] += 1
            state["done"] += 1
            save_job(db, rid, state)
            return state

    app.include_router(router)
