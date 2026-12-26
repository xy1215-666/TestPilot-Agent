"""Build two-way swaps and revalidate both sides under the publication lock."""

from ..ability_service import ability_preview
from ..agent_tools import assignments, ability_state
from ..audit_service import record
from ..repositories.previews import digest
from ..core.inference import choose
from .matching import ELIGIBLE


def options(db, fid):
    feedback = db.execute(
        "SELECT * FROM task_feedback WHERE id=? AND status IN ('open','in_progress')",
        (fid,),
    ).fetchone()
    if not feedback:
        raise ValueError("反馈已关闭或不存在")
    rid = feedback["release_id"]
    tasks = {x["caswid"]: x for x in assignments(db, rid)}
    first = tasks.get(feedback["caswid"])
    if not first or first["tester_id"] != feedback["tester_id"]:
        raise ValueError("任务归属已变化")
    pending = {
        r[0]
        for r in db.execute(
            "SELECT caswid FROM task_feedback WHERE release_id=? AND status IN ('open','in_progress') AND id<>?",
            (rid, fid),
        )
    }
    started = {
        r[0]
        for r in db.execute(
            """SELECT a.id FROM assignments a WHERE a.release_id=? AND
        (EXISTS(SELECT 1 FROM execution_results e WHERE e.assignment_id=a.id) OR
        EXISTS(SELECT 1 FROM execution_evidence v WHERE v.assignment_id=a.id))""",
            (rid,),
        )
    }

    def free(task):
        return (
            task["status"] == "assigned"
            and task["id"] not in started
            and task["caswid"] not in pending
        )

    result = dict(feedback=dict(feedback), before=first, items=[], message="")
    if not free(first):
        result["message"] = "原任务已有执行记录、附件或其他待处理反馈，不能交换"
        return result
    plan = ability_preview(db, rid)
    matrix = {(j["caswid"], j["tester_id"]): j for j in plan["judgments"]}
    history = [
        dict(r)
        for r in db.execute(
            """SELECT caswid,reason,response FROM task_feedback WHERE tester_id=? AND id<? AND status='resolved' ORDER BY id DESC LIMIT 3""",
            (first["tester_id"], fid),
        )
    ]
    result["history"] = history
    signature = digest(
        [
            ability_state(db, rid),
            dict(feedback),
            list(tasks.values()),
            pending,
            started,
            [
                tuple(r)
                for r in db.execute(
                    "SELECT tester_id,fixed_device FROM testers ORDER BY tester_id"
                )
            ],
        ]
    )
    excluded = 0
    for other in tasks.values():
        if other["tester_id"] == first["tester_id"] or not free(other):
            continue
        a = matrix.get((first["caswid"], other["tester_id"]))
        b = matrix.get((other["caswid"], first["tester_id"]))
        if any(not j or j["decision"] not in ELIGIBLE for j in (a, b)):
            excluded += 1
            continue
        result["items"].append(
            dict(
                other=other,
                receive=b,
                hand_over=a,
                check=digest([signature, other["id"]]),
            )
        )
    category = feedback["reason"].split(" · ")[0]
    direction = (
        1
        if any(k in category for k in ("难", "协助", "不会"))
        else -1
        if any(k in category for k in ("简单", "挑战", "枯燥"))
        else 0
    )
    if direction or "重复" in category:
        current = next(
            (
                j["difficulty"]
                for j in plan["judgments"]
                if j["caswid"] == first["caswid"]
            ),
            first["difficulty"],
        )
        better = [
            x
            for x in result["items"]
            if (
                (x["receive"]["difficulty"] - current) * direction < 0
                if direction
                else x["other"]["module"] != first["module"]
            )
        ]
        if result["items"] and not better:
            result["message"] = (
                "有可交换的任务，但没有符合本次难度或模块诉求的方案。建议回复学生并安排指导。"
            )
            result["items"] = []
            return result
        result["items"] = better
    result["items"].sort(
        key=lambda x: (
            direction * x["receive"]["difficulty"],
            -x["receive"]["score"] - x["hand_over"]["score"],
            x["other"]["caswid"],
        )
    )
    result["message"] = (
        f"找到 {len(result['items'])} 组双方均可独立执行的交换，各自任务数不变。"
        if result["items"]
        else (
            "双方能力不同时达标或证据不足，请补充依据或安排指导"
            if excluded
            else "没有其他学生可交换的未开始任务"
        )
    )
    return result


def recommend(data):
    candidates = data["items"][:5]
    if len(candidates) > 1:
        index = choose(
            "根据本次诉求和以往反馈，为学生选择合适的替代用例序号，避免重复问题。",
            dict(
                request=data["feedback"]["reason"][:200],
                previous=[x["reason"][:100] for x in data["history"]],
                original=data["before"]["summary"][:100],
                choices={
                    str(i): [
                        x["other"]["summary"][:100],
                        x["receive"]["difficulty"],
                        x["receive"]["reason"][:100],
                    ]
                    for i, x in enumerate(candidates)
                },
            ),
            {"best": [str(i) for i in range(len(candidates))]},
        )["best"]
        data["items"].insert(0, data["items"].pop(int(index)))
        data["items"][0]["recommended"] = True
    return data


def apply(db, fid, check, note, actor):
    db.execute("BEGIN IMMEDIATE")
    data = options(db, fid)
    item = next((x for x in data["items"] if x["check"] == check), None)
    if not item:
        raise ValueError("任务、能力或反馈已变化，请重新查看交换建议")
    a, b = data["before"], item["other"]
    rid = data["feedback"]["release_id"]
    for old, new in [(a, b), (b, a)]:
        row = db.execute(
            "SELECT id,fixed_device FROM testers WHERE tester_id=?", (new["tester_id"],)
        ).fetchone()
        device = row["fixed_device"] or new["tester_id"]
        db.execute(
            """INSERT INTO assignment_history(assignment_id,old_tester_id,new_tester_id,old_device,new_device,reason)
            SELECT id,tester_id,?,execution_device,?,? FROM assignments WHERE id=?""",
            (row["id"], device, note, old["id"]),
        )
        if (
            db.execute(
                """UPDATE assignments SET tester_id=?,execution_device=?,reason=?,environment_status='待核对'
            WHERE id=? AND status='assigned' AND tester_id=(SELECT id FROM testers WHERE tester_id=?)""",
                (row["id"], device, "带教交换 · " + note, old["id"], old["tester_id"]),
            ).rowcount
            != 1
        ):
            raise ValueError("交换冲突")
    reply = f"已交换 {a['caswid']} → {b['caswid']} · {note}"
    if (
        db.execute(
            "UPDATE task_feedback SET status='resolved',response=? WHERE id=? AND status IN ('open','in_progress')",
            (reply, fid),
        ).rowcount
        != 1
    ):
        raise ValueError("反馈已更新")
    record(
        db,
        "ability_swap",
        actor,
        str(rid),
        dict(
            feedback_id=fid,
            before=a,
            other=b,
            note=note,
            receive=item["receive"],
            hand_over=item["hand_over"],
        ),
    )
    return dict(saved=2, response=reply)
