import json
from dataclasses import asdict, is_dataclass
from hashlib import sha256
from secrets import token_urlsafe
from time import time
from ..db import session
from ..models import Assignment, AssignmentResult


def normalize(v):
    if is_dataclass(v):
        return normalize(asdict(v))
    if isinstance(v, dict):
        return sorted([(normalize(k), normalize(x)) for k, x in v.items()])
    if isinstance(v, (set, frozenset)):
        return sorted(v)
    if isinstance(v, (list, tuple)):
        return [normalize(x) for x in v]
    return v


def digest(state):
    return sha256(json.dumps(normalize(state), default=str).encode()).hexdigest()


def remember(database, rid, state, result, change, plan=None):
    key = token_urlsafe(24)
    payload = json.dumps(
        [len(state) == 7, asdict(result) if result else None, change, plan],
        ensure_ascii=False,
    )
    with session(database) as db:
        db.execute("BEGIN IMMEDIATE")
        db.execute("DELETE FROM allocation_previews WHERE expires<=?", (int(time()),))
        db.execute(
            "DELETE FROM allocation_previews WHERE token IN (SELECT token FROM allocation_previews ORDER BY expires DESC,token LIMIT 100000 OFFSET 99)"
        )
        db.execute(
            "INSERT INTO allocation_previews VALUES(?,?,?,?,?)",
            (key, rid, int(time()) + 900, digest(state), payload),
        )
    return key


def restore(db, rid, key, inputs, ability_state):
    row = db.execute(
        "SELECT digest,payload FROM allocation_previews WHERE token=? AND release_id=? AND expires>?",
        (key, rid, int(time())),
    ).fetchone()
    if not row:
        raise ValueError("预览不存在、已失效或批次不符")
    ability, result, change = json.loads(row[1])[:3]
    state = inputs(db, rid)
    if ability:
        state += (ability_state(db, rid),)
    if digest(state) != row[0]:
        raise ValueError("数据已变化，请重新预览")
    if result:
        result["assignments"] = [Assignment(**x) for x in result["assignments"]]
        result = AssignmentResult(**result)
    return state, result, change


def saved_plan(db, key):
    row = db.execute(
        "SELECT payload FROM allocation_previews WHERE token=?", (key,)
    ).fetchone()
    parts = json.loads(row[0]) if row else []
    if len(parts) < 4 or not parts[3]:
        raise ValueError("预览版本已变化，请重新生成")
    return parts[3]
