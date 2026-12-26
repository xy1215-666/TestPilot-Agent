import json
from .ability_allocator import allocate_by_ability
from .db_service import fetch_cases, fetch_testers


def _latest_case_profiles(connection) -> dict[str, dict]:
    rows = connection.execute("""SELECT p.caswid,p.profile_json FROM case_profiles p
        JOIN (SELECT caswid,MAX(id) id FROM case_profiles GROUP BY caswid) latest ON latest.id=p.id""").fetchall()
    return {row["caswid"]: json.loads(row["profile_json"]) for row in rows}


def _approved_tester_profiles(connection) -> dict[str, dict]:
    rows = connection.execute("""SELECT id,tester_id,profile_json,status FROM tester_profiles
        WHERE status='approved' AND id IN (SELECT MAX(id) FROM tester_profiles WHERE status='approved' GROUP BY tester_id)""").fetchall()
    accounts = {
        r[0] for r in connection.execute("SELECT tester_id FROM student_accounts")
    }
    return {
        row["tester_id"]: {
            **json.loads(row["profile_json"]),
            "status": row["status"],
            "profile_id": row["id"],
        }
        for row in rows
        if not accounts or row["tester_id"] in accounts
    }


def ability_preview(connection, release_id, per_tester=None):
    return solve(*matching_inputs(connection, release_id), per_tester=per_tester)


def matching_inputs(connection, release_id):
    if not connection.execute(
        "SELECT 1 FROM releases WHERE id=?", (release_id,)
    ).fetchone():
        raise ValueError("版本不存在")
    cases = fetch_cases(connection, release_id)
    testers = fetch_testers(connection)
    row = connection.execute(
        "SELECT payload FROM release_requirements WHERE release_id=?", (release_id,)
    ).fetchone()
    profiles = json.loads(row[0]) if row else _latest_case_profiles(connection)
    uncertain = [
        c
        for c in cases
        if profiles.get(c.caswid, {}).get("source") == "模型"
        and profiles[c.caswid].get("review", "").startswith("信息不足")
    ]
    if uncertain:
        from .offline import requirements

        for c in uncertain:
            profiles[c.caswid] = dict(
                requirements(c),
                source="规则回退",
                revision=profiles[c.caswid].get("revision"),
            )
    approved = _approved_tester_profiles(connection)
    accounts = {
        r[0] for r in connection.execute("SELECT tester_id FROM student_accounts")
    }
    if accounts:
        testers = [t for t in testers if t.tester_id in accounts]
    return release_id, cases, testers, profiles, approved, uncertain


def solve(
    release_id, cases, testers, profiles, approved, uncertain, per_tester=None, ai=False
):
    from .services.matching import model_votes, enrich

    active = {
        t.tester_id: approved[t.tester_id] for t in testers if t.tester_id in approved
    }
    votes = model_votes(cases, profiles, active) if ai else {}
    result, judgments = allocate_by_ability(
        cases, testers, profiles, approved, per_tester, votes
    )
    if votes and len(set(votes.values())) == 1:
        result.warnings.append(
            "模型对所有候选给出了相同建议，本次按能力规则与任务分布确定分配"
        )
    if uncertain:
        result.warnings.append(
            f"{len(uncertain)} 条模型分析依据不足，暂按规则分配，请带教复核"
        )
    return enrich(
        {
            "people": [
                {"tester_id": t.tester_id, "name": t.name}
                for t in testers
                if t.tester_id in approved
            ],
            "release_id": release_id,
            "strategy": "ability",
            "assignments": [a.__dict__ for a in result.assignments],
            "unassigned": result.unassigned,
            "warnings": result.warnings,
            "judgments": [j.__dict__ for j in judgments],
        },
        cases,
        profiles,
        approved,
        votes,
    )


def approve_tester_profile(connection, tester_id: str) -> dict:
    row = connection.execute(
        "SELECT id FROM tester_profiles WHERE tester_id=? ORDER BY id DESC LIMIT 1",
        (tester_id,),
    ).fetchone()
    if not row:
        raise ValueError("实习生画像不存在")
    connection.execute(
        "UPDATE tester_profiles SET status='approved' WHERE id=?", (row["id"],)
    )
    return {"tester_id": tester_id, "status": "approved", "profile_id": row["id"]}
