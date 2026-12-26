"""Release-scoped, attributable execution evidence and mentor-reviewed changes."""

import json
from collections import Counter
from fastapi import HTTPException
from ..agent_tools import assignments
from ..audit_service import record
from ..db_service import fetch_cases
from ..repositories.previews import digest
from ..core.inference import choose
from .analysis import LABELS


def actions(db, rid):
    events = []
    for row in db.execute(
        """SELECT id,action,created_at AS date,actor,details_json FROM audit_logs
        WHERE target=? AND action IN ('ability_publish','ability_swap','manual_transfer','release_profile','release_archive','release_decision') ORDER BY id DESC""",
        (str(rid),),
    ):
        event = dict(row)
        payload = json.loads(event.pop("details_json"))
        event["note"] = {
            "ability_publish": f"发布 {len(payload.get('owners', {}))} 条，调整 {len(payload.get('overrides', {}))} 条",
            "manual_transfer": "转交 " + payload.get("caswid", ""),
            "ability_swap": "交换 "
            + payload.get("before", {}).get("caswid", "")
            + " / "
            + payload.get("other", {}).get("caswid", ""),
            "release_profile": payload.get("student", "") + " 提交画像复核",
            "release_archive": "保存交付快照",
            "release_decision": payload.get("student", "")
            + " 画像 #"
            + str(payload.get("profile_id", ""))
            + " · "
            + {
                "approved": "已通过",
                "rejected": "已驳回",
                "needs_update": "待补充",
            }.get(payload.get("decision"), "")
            + " "
            + payload.get("comment", ""),
        }[event["action"]]
        if event["action"] == "release_archive":
            event["snapshot"] = payload
        events.append(event)
    return events


def overview(db, rid):
    release = db.execute("SELECT * FROM releases WHERE id=?", (rid,)).fetchone()
    if not release:
        raise HTTPException(404, "版本不存在")
    cases = fetch_cases(db, rid)
    tasks = assignments(db, rid)
    codes = {c.caswid for c in cases}
    count = Counter(t["caswid"] for t in tasks)
    missing = sorted(codes - count.keys())
    duplicates = sorted(k for k, v in count.items() if v > 1)
    extra = sorted(count.keys() - codes)
    feedback = [
        dict(x)
        for x in db.execute(
            "SELECT id,caswid,tester_id,status,reason,response FROM task_feedback WHERE release_id=? ORDER BY id DESC",
            (rid,),
        )
    ]
    unresolved = [x for x in feedback if x["status"] in ("open", "in_progress")]
    events = [
        dict(x)
        for x in db.execute(
            """SELECT e.id,c.caswid,c.summary,c.module,e.execution_date,e.result,e.completed,e.comment,e.bug_id,o.tester_id
        FROM execution_results e JOIN assignments a ON a.id=e.assignment_id
        JOIN assignment_cases c ON c.assignment_id=a.id LEFT JOIN execution_owners o ON o.result_id=e.id
        WHERE a.release_id=? ORDER BY e.id DESC""",
            (rid,),
        )
    ]
    people = []
    names = {
        x[0]: x[1] for x in db.execute("SELECT tester_id,name FROM student_accounts")
    }
    ids = {x["tester_id"] for x in tasks} | {
        e["tester_id"] for e in events if e["tester_id"]
    }
    for tid in sorted(ids):
        work = [t for t in tasks if t["tester_id"] == tid]
        latest = db.execute(
            "SELECT id,status FROM tester_profiles WHERE tester_id=? ORDER BY id DESC LIMIT 1",
            (tid,),
        ).fetchone()
        approved = db.execute(
            "SELECT id FROM tester_profiles WHERE tester_id=? AND status='approved' ORDER BY id DESC LIMIT 1",
            (tid,),
        ).fetchone()
        people.append(
            dict(
                tid=tid,
                name=names.get(tid, tid),
                linked=tid in names,
                assigned=len(work),
                completed=sum(t["status"] == "completed" for t in work),
                pending=sum(f["tester_id"] == tid for f in unresolved),
                profile_id=approved[0] if approved else None,
                status=latest["status"] if latest else "missing",
            )
        )
    remaining = [t["caswid"] for t in tasks if t["status"] != "completed"]
    blockers = []
    if not codes:
        blockers.append("版本没有用例")
    if missing:
        blockers.append(f"{len(missing)} 条用例未分配")
    if duplicates or extra:
        blockers.append("存在重复分配或版本外用例")
    if remaining:
        blockers.append(f"{len(remaining)} 条任务未完成")
    if unresolved:
        blockers.append(f"{len(unresolved)} 条反馈未处理")
    missing_owner = [e["id"] for e in events if not e["tester_id"]]
    if missing_owner:
        blockers.append("存在无法确认实际执行人的记录")
    if any(not p["linked"] for p in people):
        blockers.append("有执行人未关联学生账号")
    timeline = actions(db, rid)
    archive = next((e for e in timeline if e["action"] == "release_archive"), None)
    return dict(
        release=dict(release),
        total=len(cases),
        assigned=len(tasks),
        completed=len(tasks) - len(remaining),
        remaining=remaining,
        missing=missing,
        duplicates=duplicates,
        extra=extra,
        people=people,
        feedback=feedback,
        open=len(unresolved),
        events=events,
        unowned=missing_owner,
        blockers=blockers,
        timeline=timeline,
        archive=archive,
        revision=digest([tasks, events, feedback, people, sorted(codes)]),
    )


def archive(db, rid, revision, actor, note):
    db.execute("BEGIN IMMEDIATE")
    data = overview(db, rid)
    if data["archive"]:
        raise HTTPException(409, "本版本已保存交付快照")
    if data["revision"] != revision:
        raise HTTPException(409, "数据已更新，请重新核对")
    if data["blockers"]:
        raise HTTPException(409, "，".join(data["blockers"]))
    snapshot = {
        k: data[k]
        for k in (
            "release",
            "total",
            "assigned",
            "completed",
            "people",
            "feedback",
            "revision",
        )
    }
    snapshot.update(
        note=note,
        events=data["events"],
        tasks=assignments(db, rid),
        audit_ids=[x["id"] for x in data["timeline"]],
    )
    record(db, "release_archive", actor, str(rid), snapshot)
    return snapshot


def dossier(db, rid, tid):
    data = overview(db, rid)
    person = next((x for x in data["people"] if x["tid"] == tid and x["linked"]), None)
    if not person:
        raise HTTPException(404, "没有该学生的版本记录")
    if not person["profile_id"]:
        raise HTTPException(409, "请先审核初始画像")
    row = db.execute(
        "SELECT profile_json FROM tester_profiles WHERE id=?", (person["profile_id"],)
    ).fetchone()
    profile = json.loads(row[0])
    events = [
        e
        for e in data["events"]
        if e["tester_id"] == tid
        and e["completed"]
        and (e["result"] or "").lower() in ("pass", "fail")
    ]
    used = set()
    for r in db.execute(
        "SELECT profile_json FROM tester_profiles WHERE tester_id=? AND status='approved'",
        (tid,),
    ):
        used.update(
            x["event_id"]
            for x in json.loads(r[0]).get("release_changes", [])
            if x["rid"] == rid
        )
    evidence = [e for e in events if e["id"] not in used]
    feedback = [f for f in data["feedback"] if f["tester_id"] == tid]
    return dict(
        person=person,
        profile=profile,
        events=evidence,
        feedback=feedback,
        revision=digest([person, profile, evidence, feedback]),
    )


def suggest(data):
    records = [e for e in data["events"] if (e["comment"] or "").strip()][:12]
    if not records:
        return {"message": "没有可引用的行为描述，保持原等级。"}
    out = choose(
        "只依据执行备注里的具体能力表现选一项有证据的建议。不能根据数量、测试成败、缺陷数推断等级。L1需指导、L2独立常规、L3独立复杂、L4自主设计验证。信息不足或冲突时选择保持。",
        dict(
            dimensions=LABELS,
            current={d["dimension"]: d["level"] for d in data["profile"]["dimensions"]},
            records={str(i): e["comment"][:180] for i, e in enumerate(records)},
        ),
        dict(
            record=["保持", *[str(i) for i in range(len(records))]],
            dimension=list(LABELS),
            level=["保持", "L1", "L2", "L3", "L4"],
        ),
    )
    if "保持" in out.values() or not any(
        d["dimension"] == out["dimension"] and d["level"] != out["level"]
        for d in data["profile"]["dimensions"]
    ):
        return {"message": "证据不足，建议保持原等级。"}
    e = records[int(out["record"])]
    if any(
        f["caswid"] == e["caswid"] and f["status"] in ("open", "in_progress")
        for f in data["feedback"]
    ):
        return {"message": "引用用例还有未处理反馈，保留原等级并请带教核实。"}
    return dict(
        event_id=e["id"],
        dimension=out["dimension"],
        level=out["level"],
        message="模型引用的执行备注 · " + e["comment"][:180],
    )


def propose(db, rid, tid, body, actor):
    db.execute("BEGIN IMMEDIATE")
    data = dossier(db, rid, tid)
    if (
        data["revision"] != body.revision
        or data["person"]["status"] == "pending_review"
    ):
        raise HTTPException(409, "画像或证据已变化，或已有待审核画像")
    profile = data["profile"]
    dims = {d["dimension"]: d for d in profile["dimensions"]}
    events = {e["id"]: e for e in data["events"]}
    changes = []
    for item in body.changes:
        d = dims.get(item.dimension)
        e = events.get(item.event_id)
        if (
            not d
            or not e
            or item.level == d["level"]
            or any(c["dimension"] == item.dimension for c in changes)
        ):
            raise HTTPException(422, "请核对维度、变更等级与本人有效执行记录")
        if any(
            f["caswid"] == e["caswid"] and f["status"] in ("open", "in_progress")
            for f in data["feedback"]
        ):
            raise HTTPException(409, "引用用例还有待处理反馈，请先核实")
        text = f"版本 #{rid} · {e['caswid']} · 执行 #{e['id']} · {e['execution_date']} · {e['comment'] or ''} · {actor} 核实 {item.note}"
        changes.append(dict(rid=rid, before=d["level"], **item.model_dump()))
        d["rationale"] = f"版本复盘 {d['level']} → {item.level} · {item.note}"
        d["level"] = item.level
        d.setdefault("evidence", []).append(text)
        profile.setdefault("evidence", []).append(text)
    profile.update(
        status="pending_review",
        release_changes=changes,
        base_profile_id=data["person"]["profile_id"],
    )
    db.execute(
        "INSERT INTO tester_profiles(tester_id,profile_json,source,status) VALUES(?,?,'release_review','pending_review')",
        (tid, json.dumps(profile, ensure_ascii=False)),
    )
    pid = db.execute(
        "SELECT MAX(id) FROM tester_profiles WHERE tester_id=?", (tid,)
    ).fetchone()[0]
    record(
        db,
        "release_profile",
        actor,
        str(rid),
        dict(student=tid, changes=changes, profile_id=pid),
    )
    return dict(id=pid, changes=changes, status="pending_review")
