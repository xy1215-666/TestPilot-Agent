"""用例导入区保存最近一批，创建版本时复制为不可变快照。"""
import json
from dataclasses import asdict
from hashlib import sha256
from .models import TestCase

SCHEMA = """
CREATE TABLE IF NOT EXISTS current_cases (
    case_id INTEGER PRIMARY KEY REFERENCES test_cases(id),
    position INTEGER NOT NULL,
    payload TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS release_cases (
    release_id INTEGER NOT NULL REFERENCES releases(id),
    case_id INTEGER NOT NULL REFERENCES test_cases(id),
    position INTEGER NOT NULL,
    payload TEXT NOT NULL,
    PRIMARY KEY(release_id, case_id)
);
CREATE TABLE IF NOT EXISTS snapshot_migrations (name TEXT PRIMARY KEY);
CREATE VIEW IF NOT EXISTS assignment_cases AS
SELECT a.id AS assignment_id, c.caswid,
       COALESCE(json_extract(s.payload,'$.summary'),c.summary) AS summary,
       COALESCE(json_extract(s.payload,'$.module'),c.module) AS module,
       COALESCE(json_extract(s.payload,'$.execution_date'),c.execution_date) AS execution_date
FROM assignments a JOIN test_cases c ON c.id=a.case_id
LEFT JOIN release_cases s ON s.release_id=a.release_id AND s.case_id=a.case_id;
"""


def staging_revision(cases):
    """Include the full frozen payload and import order, even for identical case IDs."""
    data = json.dumps([asdict(c) for c in cases], ensure_ascii=False)
    return sha256(data.encode()).hexdigest()


def stage(connection, cases, ids):
    connection.execute("DELETE FROM current_cases")
    connection.executemany("INSERT INTO current_cases VALUES(?,?,?)", [
        (ids[c.caswid], i, json.dumps(asdict(c), ensure_ascii=False))
        for i, c in enumerate(cases)
    ])


def freeze(connection, release_id, version, name, legacy=False):
    rows = connection.execute("SELECT * FROM current_cases ORDER BY position")
    if legacy:
        assigned = {r[0] for r in connection.execute(
            "SELECT case_id FROM assignments WHERE release_id=?", (release_id,))}
    for row in rows:
        if legacy and assigned and row["case_id"] not in assigned:
            continue
        data = json.loads(row["payload"])
        if not legacy:
            data["execution_version"] = f"{version}-{name}"
        connection.execute("INSERT INTO release_cases VALUES(?,?,?,?)",
                           (release_id, row["case_id"], row["position"], json.dumps(data, ensure_ascii=False)))


def read_cases(connection, release_id=None):
    if release_id is None:
        rows = connection.execute("SELECT payload FROM current_cases ORDER BY position")
    else:
        rows = connection.execute(
            "SELECT payload FROM release_cases WHERE release_id=? ORDER BY position", (release_id,))
    cases = []
    for row in rows:
        data = json.loads(row[0])
        for field in ("dependency_ids", "required_resources"):
            data[field] = tuple(data[field])
        cases.append(TestCase(**data))
    return cases


def migrate(connection):
    # 老库仅能从当前仍可见的字段重建，不能恢复过去被覆盖的内容。
    if not connection.execute("INSERT OR IGNORE INTO snapshot_migrations VALUES('v1')").rowcount:
        return
    from .db_service import legacy_cases
    ids = {r["caswid"]:r["id"] for r in connection.execute("SELECT id,caswid FROM test_cases")}
    stage(connection, legacy_cases(connection), ids)
    for row in connection.execute("SELECT * FROM releases"):
        freeze(connection, row["id"], row["version"], row["release_name"], legacy=True)
