import json
from .audit_service import record


def latest_profile(connection, tester_id, *, approved_only=False):
    # A decision can change without creating a new profile. Read both IDs together.
    return connection.execute(
        """SELECT p.id, p.tester_id, p.profile_json, p.source, p.status, p.created_at,
                  COALESCE((SELECT MAX(r.id) FROM profile_reviews r
                            WHERE r.tester_profile_id=p.id), 0) AS review_revision
           FROM tester_profiles p
           WHERE p.tester_id=? AND (?=0 OR p.status='approved')
           ORDER BY p.id DESC LIMIT 1""",
        (tester_id, int(approved_only)),
    ).fetchone()


def matches_review(row, profile_id, revision):
    return bool(row) and row["id"] == profile_id and (
        revision is None or row["review_revision"] == revision
    )


def review_profile(
    connection, tester_id: str, reviewer: str, decision: str, comment: str = ""
) -> dict:
    if decision not in {"approved", "rejected", "needs_update"}:
        raise ValueError("审核结果无效")
    row = connection.execute(
        "SELECT id,profile_json FROM tester_profiles WHERE tester_id=? ORDER BY id DESC LIMIT 1",
        (tester_id,),
    ).fetchone()
    if not row:
        raise ValueError("实习生画像不存在")
    connection.execute(
        "UPDATE tester_profiles SET status=? WHERE id=?", (decision, row["id"])
    )
    connection.execute(
        "INSERT INTO profile_reviews(tester_profile_id,reviewer,decision,comment) VALUES(?,?,?,?)",
        (row["id"], reviewer, decision, comment),
    )
    record(
        connection,
        "profile_review",
        reviewer,
        tester_id,
        {"decision": decision, "comment": comment},
    )
    profile = json.loads(row["profile_json"])
    for rid in {x["rid"] for x in profile.get("release_changes", [])}:
        record(
            connection,
            "release_decision",
            reviewer,
            str(rid),
            dict(
                student=tester_id,
                profile_id=row["id"],
                decision=decision,
                comment=comment,
            ),
        )
    return {
        "profile_id": row["id"],
        "tester_id": tester_id,
        "decision": decision,
        "reviewer": reviewer,
        "comment": comment,
    }


def profile_history(connection, tester_id: str) -> list[dict]:
    rows = connection.execute(
        """SELECT p.id,p.profile_json,p.source,p.status,p.created_at,
        r.reviewer,r.decision,r.comment,r.created_at AS reviewed_at
        FROM tester_profiles p LEFT JOIN profile_reviews r ON r.tester_profile_id=p.id
        WHERE p.tester_id=? ORDER BY p.id DESC,r.id DESC""",
        (tester_id,),
    ).fetchall()
    return [{**dict(row), "profile": json.loads(row["profile_json"])} for row in rows]


def add_execution_evidence(
    connection,
    release_id: int,
    caswid: str,
    evidence_type: str,
    content: str,
    created_by: str,
) -> dict:
    if not content.strip():
        raise ValueError("证据内容不能为空")
    row = connection.execute(
        """SELECT a.id FROM assignments a JOIN assignment_cases c ON c.assignment_id=a.id
        WHERE a.release_id=? AND c.caswid=?""",
        (release_id, caswid),
    ).fetchone()
    if not row:
        raise ValueError("任务不存在")
    cursor = connection.execute(
        "INSERT INTO execution_evidence(assignment_id,evidence_type,content,created_by) VALUES(?,?,?,?)",
        (row["id"], evidence_type, content.strip(), created_by),
    )
    return {
        "id": cursor.lastrowid,
        "release_id": release_id,
        "caswid": caswid,
        "evidence_type": evidence_type,
        "created_by": created_by,
    }
