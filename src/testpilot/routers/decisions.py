import json
from fastapi import APIRouter, Request, HTTPException
from pydantic import BaseModel, Field, ConfigDict
from ..db import session
from ..services import exchanges
from ..services.analysis import batch


class Approval(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    check: str = Field(min_length=64, max_length=64)
    note: str = Field(min_length=1, max_length=500)


def register(app, database, tools):
    router = APIRouter(tags=["匹配审核与任务交换"])

    @router.post("/releases/{rid}/assisted-preview")
    def assisted(rid: int):
        with session(database) as db:
            if not db.execute(
                "SELECT 1 FROM release_requirements WHERE release_id=?", (rid,)
            ).fetchone():
                batch(db, rid, "分配助手")
        try:
            return tools.preview_allocation(rid, "assisted")
        except ValueError as e:
            raise HTTPException(409, str(e)) from e

    @router.get("/releases/{rid}/decisions")
    def decisions(rid: int, caswid: str):
        with session(database) as db:
            items = []
            for row in db.execute(
                "SELECT action,actor,created_at,details_json FROM audit_logs WHERE target=? AND action IN ('ability_publish','ability_swap','manual_transfer') ORDER BY id DESC",
                (str(rid),),
            ):
                d = json.loads(row["details_json"])
                meta = dict(
                    actor=row["actor"], date=row["created_at"], action=row["action"]
                )
                if row["action"] == "ability_publish":
                    if caswid in d["owners"]:
                        items.append(
                            dict(
                                **meta,
                                owner=d["owners"][caswid],
                                judgments=[
                                    j for j in d["judgments"] if j["caswid"] == caswid
                                ],
                                note=d["exceptions"].get(caswid)
                                or (
                                    d["reason"]
                                    if caswid in d["overrides"]
                                    else "按预览发布"
                                ),
                            )
                        )
                elif row["action"] == "manual_transfer":
                    if d["caswid"] == caswid:
                        items.append(
                            dict(**meta, owner=d["owner"], note=d["note"], judgments=[])
                        )
                elif caswid in (d["before"]["caswid"], d["other"]["caswid"]):
                    j = (
                        d["receive"]
                        if caswid == d["other"]["caswid"]
                        else d["hand_over"]
                    )
                    items.append(
                        dict(
                            **meta, owner=j["tester_id"], note=d["note"], judgments=[j]
                        )
                    )
            return dict(items=items)

    @router.post("/feedback/{fid}/swaps")
    def proposals(fid: int, ai: bool = False):
        try:
            with session(database) as db:
                db.execute("BEGIN")
                data = exchanges.options(db, fid)
            return exchanges.recommend(data) if ai else data
        except ValueError as e:
            raise HTTPException(409, str(e)) from e

    @router.post("/feedback/{fid}/swap")
    def approve(fid: int, body: Approval, request: Request):
        try:
            with session(database) as db:
                return exchanges.apply(
                    db,
                    fid,
                    body.check,
                    body.note,
                    getattr(request.state, "identity", {}).get("identity", "mentor"),
                )
        except ValueError as e:
            raise HTTPException(409, str(e)) from e

    app.include_router(router)
