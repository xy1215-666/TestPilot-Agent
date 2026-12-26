from .db import connect


def reassign(
    connection,
    release_id: int,
    caswid: str,
    new_tester_id: str,
    reason: str,
    new_device: str = "",
) -> int:
    assignment = connection.execute(
        """SELECT a.id,a.tester_id,a.execution_device,a.status,COALESCE(NULLIF(c.execution_date,''),r.execution_date) AS execution_date FROM assignments a JOIN releases r ON r.id=a.release_id JOIN assignment_cases c ON c.assignment_id=a.id WHERE a.release_id=? AND c.caswid=?""",
        (release_id, caswid),
    ).fetchone()
    if not assignment:
        raise ValueError(f"找不到分配任务: {caswid}")
    if assignment["status"] == "completed":
        raise ValueError(f"已完成任务不能重新分配: {caswid}")
    if (
        assignment["status"] != "assigned"
        or connection.execute(
            "SELECT 1 FROM execution_results WHERE assignment_id=? UNION ALL SELECT 1 FROM execution_evidence WHERE assignment_id=?",
            (assignment["id"], assignment["id"]),
        ).fetchone()
    ):
        raise ValueError("任务已有执行记录或证据，不能换人")
    if not reason.strip():
        raise ValueError("请填写换人原因")
    tester = connection.execute(
        "SELECT id,fixed_device FROM testers WHERE tester_id=?", (new_tester_id,)
    ).fetchone()
    if not tester:
        raise ValueError(f"找不到测试人员: {new_tester_id}")
    hours = connection.execute(
        "SELECT available_hours FROM attendance WHERE tester_id=? AND work_date=?",
        (new_tester_id, assignment["execution_date"]),
    ).fetchone()
    if hours and hours[0] == 0:
        raise ValueError("该人员执行日请假，无法接收任务")
    device = new_device or tester["fixed_device"] or new_tester_id
    connection.execute(
        "INSERT INTO assignment_history(assignment_id,old_tester_id,new_tester_id,old_device,new_device,reason) VALUES(?,?,?,?,?,?)",
        (
            assignment["id"],
            assignment["tester_id"],
            tester["id"],
            assignment["execution_device"],
            device,
            reason,
        ),
    )
    connection.execute(
        "UPDATE assignments SET tester_id=?,execution_device=?,reason=? WHERE id=?",
        (tester["id"], device, reason, assignment["id"]),
    )
    return assignment["id"]
