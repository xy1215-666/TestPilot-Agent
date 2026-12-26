from .ability_service import ability_preview


def recommend_exchange(
    connection, release_id: int, caswid: str, reason: str, create_feedback: bool = True
) -> dict:
    if not reason or not reason.strip():
        raise ValueError("反馈原因不能为空")
    current = connection.execute(
        """SELECT t.tester_id,t.name,a.status
        FROM assignments a JOIN assignment_cases c ON c.assignment_id=a.id
        JOIN testers t ON t.id=a.tester_id
        WHERE a.release_id=? AND c.caswid=?""",
        (release_id, caswid),
    ).fetchone()
    if not current:
        raise ValueError("任务不存在或尚未分配")
    if current["status"] == "completed":
        raise ValueError("任务已经完成，不能自动建议换人")
    if create_feedback:
        if connection.execute(
            "SELECT 1 FROM task_feedback WHERE release_id=? AND caswid=? AND tester_id=? AND status IN ('open','in_progress')",
            (release_id, caswid, current["tester_id"]),
        ).fetchone():
            raise ValueError("本任务已有待处理反馈，请在我的反馈查看")
        connection.execute(
            "INSERT INTO task_feedback(release_id,caswid,tester_id,reason) VALUES(?,?,?,?)",
            (release_id, caswid, current["tester_id"], reason.strip()),
        )
    preview = ability_preview(connection, release_id)
    candidates = [
        j
        for j in preview["judgments"]
        if j["caswid"] == caswid
        and j["tester_id"] != current["tester_id"]
        and j["decision"] in {"高度适合", "适合"}
    ]
    candidates.sort(key=lambda j: (-j["score"], j["tester_id"]))
    return {
        "release_id": release_id,
        "caswid": caswid,
        "current_tester_id": current["tester_id"],
        "feedback": reason.strip(),
        "recommendations": candidates,
        "message": "这是建议结果，带教确认前不会改变任务",
    }
