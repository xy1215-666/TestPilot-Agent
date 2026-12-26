import json


def record(connection, action: str, actor: str, target: str, details: dict | None = None) -> None:
    connection.execute("INSERT INTO audit_logs(action,actor,target,details_json) VALUES(?,?,?,?)",
                       (action, actor, target, json.dumps(details or {}, ensure_ascii=False)))


def list_logs(connection, limit: int = 100) -> list[dict]:
    rows = connection.execute("SELECT id,action,actor,target,details_json,created_at FROM audit_logs ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
    return [{**dict(row), "details": json.loads(row["details_json"])} for row in rows]
