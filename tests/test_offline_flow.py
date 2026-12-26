from fastapi.testclient import TestClient
from testpilot.api import create_app
from testpilot.db import connect, import_cases
from testpilot.models import TestCase as Case, Tester as Person
from testpilot.ability_allocator import allocate_by_ability
from testpilot.offline import requirements


def test_global_plan_preserves_rare_skill_and_reports_missing_once():
    cases = [
        Case("A", "basic", difficulty=1),
        Case("B", "network", difficulty=5),
        Case("C", "missing"),
    ]
    students = [Person(k, k, frozenset(["all"])) for k in ["expert", "other"]]
    profiles = {
        t.tester_id: {
            "status": "approved",
            "dimensions": [
                {
                    "dimension": dim,
                    "evidence": ["已核实实操"],
                    "level": "L4" if t.tester_id == "expert" else "L1",
                }
                for dim in ("A01", "A04", "A05")
            ],
        }
        for t in students
    }
    result, _ = allocate_by_ability(
        cases, students, {c.caswid: requirements(c) for c in cases[:2]}, profiles, 1
    )
    assert {a.caswid: a.tester_id for a in result.assignments} == {
        "A": "other",
        "B": "expert",
    }
    assert result.unassigned == [("C", "缺少用例画像")]


def test_offline_review_and_override(tmp_path, monkeypatch):
    monkeypatch.setenv("TESTPILOT_AUTH_REQUIRED", "1")
    db = str(tmp_path / "demo.db")
    client = TestClient(create_app(db))
    with connect(db) as con:
        import_cases(con, [Case("A", "network", difficulty=5)])

    def auth(role, user, pwd):
        token = client.post(
            "/auth/login", json=dict(role=role, username=user, password=pwd)
        ).json()["token"]
        return {"Authorization": "Bearer " + token}

    m = auth("mentor", "mentor", "TestPilot2026!")
    s = auth("student", "T01", "T01-2026-ABCD")
    client.headers.update(m)
    rid = client.post(
        "/releases", json={"version": "X", "release_name": "alpha"}
    ).json()["id"]
    url = f"/releases/{rid}"
    assert client.post(url + "/analyze").status_code == 200
    aid = client.post(url + "/exam").json()["id"]
    exam = f"/assessments/{aid}"
    assert client.get(exam, headers=s).status_code == 403
    client.post(exam + "/publish")
    client.post(exam + "/assign-all")
    questions = client.get(exam, headers=s).json()["assessment"]["questions"]
    assert all("expected_points" not in q and "rubric" not in q for q in questions)
    assert client.get("/students/T02/assignments", headers=s).status_code == 403
    submission = dict(
        assessment_id=aid,
        tester_id="T01",
        answers=[
            dict(question_id=q["question_id"], answer="版本步骤实际截图")
            for q in questions
        ],
    )
    assert (
        client.post(exam + "/submissions", headers=s, json=submission).status_code
        == 200
    )
    assert (
        client.post(exam + "/submissions", headers=s, json=submission).status_code
        == 422
    )
    assert client.post(f"/offline/{aid}/grade/T01").status_code == 200
    profile = client.get("/tester-profiles/T01").json()
    levels = {d["dimension"]: d["level"] for d in profile["profile"]["dimensions"]}
    assert levels["A05"] == "Unknown"
    review = dict(profile_id=profile["id"], levels=levels)
    levels["A05"] = "L2"
    assert client.post("/offline/review/T01", json=review).status_code == 422
    review["comment"] = "现场操作复核"
    assert client.post("/offline/review/T01", json=review).status_code == 200
    plan = client.post(url + "/preview?strategy=ability").json()
    assert len(plan["unassigned"]) == 1
    data = {"preview_id": plan["preview_id"], "overrides": {"A": "T01"}}
    assert client.post(url + "/confirm", json=data).status_code == 409
    data["reason"] = "带教陪同"
    assert client.post(url + "/confirm", json=data).json()["saved"] == 1
    assert client.post(url + "/confirm", json=data).status_code == 409
    task = url + "/assignments/A"
    assert (
        client.post(
            task + "/execution",
            headers=s,
            json=dict(result="Blocked", execution_date="2026-01-01", completed=False),
        ).status_code
        == 200
    )
    assert (
        client.post(
            task + "/feedback", headers=s, json={"reason": "环境异常"}
        ).status_code
        == 200
    )
    assert (
        client.post(
            task + "/execution",
            headers=s,
            json=dict(result="Pass", execution_date="2026-01-02"),
        ).status_code
        == 200
    )
    rows = client.get("/students/T01/assignments", headers=s).json()["items"]
    assert len(rows) == 1 and rows[0]["result"] == "Pass"
