"""事务内记录站内消息和执行人快照，避免换人后证据串到新执行人。"""

import json
from fastapi import HTTPException, Request
from pydantic import BaseModel, Field
from .db import session

SCHEMA = """
CREATE TABLE IF NOT EXISTS inbox(
 id INTEGER PRIMARY KEY, role TEXT NOT NULL, recipient TEXT NOT NULL,
 target TEXT NOT NULL, body TEXT NOT NULL, seen INTEGER DEFAULT 0,
 created_at TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE INDEX IF NOT EXISTS inbox_owner ON inbox(role,recipient,id);
CREATE TABLE IF NOT EXISTS execution_owners(
 result_id INTEGER PRIMARY KEY, tester_id TEXT NOT NULL);
CREATE TRIGGER IF NOT EXISTS track_execution AFTER INSERT ON execution_results BEGIN
 INSERT INTO execution_owners SELECT NEW.id,t.tester_id FROM assignments a
 JOIN testers t ON t.id=a.tester_id WHERE a.id=NEW.assignment_id;
END;
CREATE TRIGGER IF NOT EXISTS exam_inbox AFTER INSERT ON student_assessments BEGIN
 INSERT INTO inbox(role,recipient,target,body)
 SELECT 'student',NEW.tester_id,'exam','收到测评 · '||title FROM assessments WHERE id=NEW.assessment_id AND status='published';
END;
CREATE TRIGGER IF NOT EXISTS submission_inbox AFTER INSERT ON assessment_submissions BEGIN
 INSERT INTO inbox(role,recipient,target,body)
 SELECT 'mentor',username,'exam',NEW.tester_id||' 已交卷 · '||(SELECT title FROM assessments WHERE id=NEW.assessment_id) FROM mentor_accounts;
END;
CREATE TRIGGER IF NOT EXISTS feedback_inbox AFTER INSERT ON task_feedback BEGIN
 INSERT INTO inbox(role,recipient,target,body)
 SELECT 'mentor',username,'feedback',NEW.tester_id||' 反馈 '||NEW.caswid||' · '||substr(NEW.reason,1,80) FROM mentor_accounts;
END;
CREATE TRIGGER IF NOT EXISTS reply_inbox AFTER UPDATE OF status ON task_feedback WHEN OLD.status!=NEW.status BEGIN
 INSERT INTO inbox(role,recipient,target,body) VALUES
 ('student',NEW.tester_id,'feedback',NEW.caswid||' 反馈有更新 · '||substr(NEW.response,1,80));
END;
CREATE TRIGGER IF NOT EXISTS reassignment_inbox AFTER UPDATE OF tester_id ON assignments WHEN OLD.tester_id!=NEW.tester_id BEGIN
 INSERT INTO inbox(role,recipient,target,body)
 SELECT 'student',t.tester_id,'tasks',c.caswid||CASE WHEN t.id=NEW.tester_id THEN ' 已转交给你' ELSE ' 已转交给其他学生' END
 FROM testers t JOIN test_cases c ON c.id=NEW.case_id WHERE t.id IN (NEW.tester_id,OLD.tester_id);
END;
CREATE TRIGGER IF NOT EXISTS review_inbox AFTER INSERT ON profile_reviews BEGIN
 INSERT INTO inbox(role,recipient,target,body)
 SELECT 'student',tester_id,'profiles','画像审核 · '||CASE NEW.decision WHEN 'approved' THEN '已通过' WHEN 'needs_update' THEN '需要补充' ELSE '未通过' END||' '||COALESCE(NEW.comment,'')
 FROM tester_profiles WHERE id=NEW.tester_profile_id;
END;
"""


def publish(db, rid):
    db.execute(
        """INSERT INTO inbox(role,recipient,target,body)
        SELECT 'student',t.tester_id,'tasks',r.version||' · '||r.release_name||' 已发布 '||COUNT(*)||' 条任务'
        FROM assignments a JOIN testers t ON t.id=a.tester_id JOIN releases r ON r.id=a.release_id
        WHERE a.release_id=? GROUP BY t.tester_id,r.version,r.release_name""",
        (rid,),
    )


def lock_task(db, http, rid, code):
    db.execute("BEGIN IMMEDIATE")
    user = getattr(http.state, "identity", {})
    task = db.execute(
        """SELECT t.tester_id,a.status FROM assignments a JOIN testers t ON a.tester_id=t.id
        JOIN assignment_cases c ON c.assignment_id=a.id WHERE a.release_id=? AND c.caswid=?""",
        (rid, code),
    ).fetchone()
    if not task:
        raise HTTPException(404, "任务不存在")
    if user.get("role") == "student" and user["identity"] != task["tester_id"]:
        raise HTTPException(409, "执行人已变更，请刷新")
    return task


class Seen(BaseModel):
    through: int | None = Field(default=None, ge=0)
    ids: list[int] = Field(default_factory=list, max_length=100)


def register(app, database):

    def owner(request):
        u = getattr(request.state, "identity", None)
        if not u:
            raise HTTPException(401, "请先登录")
        return u["role"], u["identity"]

    @app.get("/inbox")
    def inbox(
        request: Request,
        start: str = "",
        end: str = "",
        seen: bool | None = None,
        before: int | None = None,
    ):
        # UI sends local day boundaries converted to UTC. Exclusive upper bound.
        from datetime import datetime

        args = list(owner(request))
        where = "role=? AND recipient=?"
        for value, op in [(start, ">="), (end, "<")]:
            if value:
                try:
                    dt = datetime.strptime(value, "%Y-%m-%d %H:%M:%S")
                except ValueError:
                    raise HTTPException(422, "日期格式有误")
                where += f" AND created_at {op} ?"
                args.append(dt.isoformat(" "))
        if start and end and start >= end:
            raise HTTPException(422, "结束日期不能早于开始日期")
        if seen is not None:
            where += " AND seen=?"
            args.append(seen)
        with session(database) as db:
            db.execute("BEGIN")
            unread = db.execute(
                "SELECT count(*) FROM inbox WHERE role=? AND recipient=? AND seen=0",
                owner(request),
            ).fetchone()[0]
            total = db.execute(
                "SELECT count(*) FROM inbox WHERE " + where, args
            ).fetchone()[0]
            if before is not None:
                where += " AND id<?"
                args.append(before)
            rows = db.execute(
                "SELECT * FROM inbox WHERE " + where + " ORDER BY id DESC LIMIT 101",
                args,
            ).fetchall()
            return {
                "items": [dict(r) for r in rows[:100]],
                "unread": unread,
                "total": total,
                "more": len(rows) > 100,
            }

    @app.post("/inbox/read")
    def read(request: Request, body: Seen):
        if bool(body.ids) == (body.through is not None):
            raise HTTPException(422, "请选择消息或已读范围")
        condition = (
            "id IN (" + ",".join("?" for i in body.ids) + ")" if body.ids else "id<=?"
        )
        with session(database) as db:
            db.execute(
                "UPDATE inbox SET seen=1 WHERE role=? AND recipient=? AND " + condition,
                (*owner(request), *(body.ids or [body.through])),
            )
            return {"ok": True}

    @app.get("/tester-profiles/{tid}/observations")
    def observations(tid: str):
        with session(database) as db:
            rows = db.execute(
                """SELECT e.id,c.caswid,c.summary,r.version,e.execution_date,e.result,e.comment,e.bug_id
                FROM execution_owners o JOIN execution_results e ON e.id=o.result_id
                JOIN assignments a ON a.id=e.assignment_id JOIN assignment_cases c ON c.assignment_id=a.id
                JOIN releases r ON r.id=a.release_id WHERE o.tester_id=? ORDER BY e.id DESC LIMIT 100""",
                (tid,),
            )
            return {"items": [dict(r) for r in rows]}

    @app.post("/tester-profiles/{tid}/observations/{eid}")
    def propose(tid: str, eid: int, body: Observation, request: Request):
        with session(database) as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute(
                "SELECT * FROM tester_profiles WHERE tester_id=? ORDER BY id DESC LIMIT 1",
                (tid,),
            ).fetchone()
            if not row or row["id"] != body.profile_id or row["status"] != "approved":
                raise HTTPException(409, "请先复核最新画像")
            event = db.execute(
                """SELECT c.caswid,e.result,e.execution_date,e.comment FROM execution_owners o
                JOIN execution_results e ON o.result_id=e.id JOIN assignment_cases c ON c.assignment_id=e.assignment_id
                WHERE o.tester_id=? AND e.id=?""",
                (tid, eid),
            ).fetchone()
            if (
                not event
                or event["result"].lower() == "blocked"
                or not body.note.strip()
            ):
                raise HTTPException(422, "请选用非阻塞记录并补充具体行为证据")
            profile = json.loads(row["profile_json"])
            dim = next(
                (d for d in profile["dimensions"] if d["dimension"] == body.dimension),
                None,
            )
            if not dim or dim["level"] == body.level:
                raise HTTPException(422, "请选择变化的能力等级")
            actor = getattr(request.state, "identity", {}).get("identity", "mentor")
            note = f"{event['execution_date']} {event['caswid']} · {event['result']} · {actor} 观察到 {body.note.strip()}"
            dim["evidence"].append(note)
            dim["rationale"] = f"带教建议 {dim['level']} → {body.level}"
            dim["level"] = body.level
            profile["status"] = "pending_review"
            profile.setdefault("evidence", []).append(note)
            db.execute(
                "INSERT INTO tester_profiles(tester_id,profile_json,source,status) VALUES(?,?,'observation','pending_review')",
                (tid, json.dumps(profile, ensure_ascii=False)),
            )
            return {"status": "pending_review"}


class Observation(BaseModel):
    profile_id: int
    dimension: str = Field(pattern="^A0[1-6]$")
    level: str = Field(pattern="^L[1-4]$")
    note: str = Field(min_length=1, max_length=500)
