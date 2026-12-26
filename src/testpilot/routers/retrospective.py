from typing import Literal
from fastapi import APIRouter, Request, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from ..db import session
from ..services import retrospective as svc


class Evidence(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    dimension: str = Field(pattern="^A0[1-6]$")
    event_id: int
    level: Literal["L1", "L2", "L3", "L4"]
    note: str = Field(min_length=1, max_length=500)


class Revision(BaseModel):
    revision: str = Field(min_length=64, max_length=64)


class Proposal(Revision):
    changes: list[Evidence] = Field(min_length=1, max_length=6)


class Archive(Revision):
    model_config = ConfigDict(str_strip_whitespace=True)
    note: str = Field(min_length=1, max_length=500)


def actor(request):
    return getattr(request.state, "identity", {}).get("identity", "mentor")


def register(app, database):
    router = APIRouter(prefix="/releases/{rid}/review", tags=["版本复盘"])

    @router.get("")
    def review(rid: int):
        with session(database) as db:
            db.execute("BEGIN")
            return svc.overview(db, rid)

    @router.post("/archive")
    def archive(rid: int, body: Archive, request: Request):
        with session(database) as db:
            return svc.archive(db, rid, body.revision, actor(request), body.note)

    @router.get("/students/{tid}")
    def dossier(rid: int, tid: str):
        with session(database) as db:
            db.execute("BEGIN")
            return svc.dossier(db, rid, tid)

    @router.post("/students/{tid}/suggest")
    def suggest(rid: int, tid: str, body: Revision):
        data = dossier(rid, tid)
        if data["revision"] != body.revision:
            raise HTTPException(409, "复盘内容已改变，请刷新")
        return svc.suggest(data)

    @router.post("/students/{tid}/propose")
    def propose(rid: int, tid: str, body: Proposal, request: Request):
        with session(database) as db:
            return svc.propose(db, rid, tid, body, actor(request))

    app.include_router(router)
