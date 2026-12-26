from concurrent.futures import ThreadPoolExecutor
import json
import pytest
from fastapi.testclient import TestClient
from testpilot.api import create_app
from testpilot.db import session, import_cases, upsert_tester
from testpilot.models import TestCase as Case


@pytest.fixture
def team(tmp_path, monkeypatch):
    monkeypatch.setenv("TESTPILOT_AUTH_REQUIRED", "1")
    monkeypatch.setenv("TESTPILOT_PROVIDER", "offline")
    path = str(tmp_path / "team.db")
    client = TestClient(create_app(path))

    def login(uid, pwd):
        token = client.post(
            "/auth/login",
            json={
                "role": "mentor" if uid == "mentor" else "student",
                "username": uid,
                "password": pwd,
            },
        ).json()["token"]
        return {"Authorization": "Bearer " + token}

    with session(path) as db:
        import_cases(db, [Case("A", "Network"), Case("B", "Network")])
        for tid in ["T01", "T02"]:
            upsert_tester(db, tid, tid, "")
            profile = {
                "dimensions": [
                    {"dimension": f"A0{i}", "level": "L3", "evidence": ["入职测评"]}
                    for i in range(1, 7)
                ]
            }
            db.execute(
                "INSERT INTO tester_profiles(tester_id,profile_json,source,status) VALUES(?,?,'offline','approved')",
                (tid, json.dumps(profile)),
            )
    m = login("mentor", "TestPilot2026!")
    s = {
        id: login(id, pwd)
        for id, pwd in [("T01", "T01-2026-ABCD"), ("T02", "T02-2026-EFGH")]
    }
    client.headers.update(m)
    client.post("/releases", json={"version": "alpha", "release_name": "1"})
    return client, s


base = "/releases/1"


def batch(c):
    plan = c.post(base + "/assistant", json={"mode": "preview"}).json()
    assert plan["steps"][-1] == "检查未分配项"
    assert not c.get(base + "/assignments").json()["items"]
    return plan["preview"]


def race(operation, n=5):
    with ThreadPoolExecutor(n) as pool:
        results = list(pool.map(operation, range(n)))
    assert sorted(r.status_code for r in results) == [200] + [409] * (n - 1)


def test_atomic_publication_and_execution(team):
    c, students = team
    previews = [batch(c) for _ in range(5)]
    race(
        lambda i: c.post(
            base + "/confirm", json={"preview_id": previews[i]["preview_id"]}
        )
    )
    task = c.get(base + "/assignments").json()["items"][0]
    tid = task["tester_id"]
    s = students[tid]
    other = students["T01" if tid == "T02" else "T02"]
    endpoint = base + "/assignments/" + task["caswid"] + "/execution"
    result = dict(execution_date="2026-12-01", result="Pass", comment="实际复测")
    assert c.post(endpoint, json=result, headers=other).status_code == 403
    race(lambda i: c.post(endpoint, json=result, headers=s))
    assert c.get(base + "/summary").json()["completed"] == 1
    assert c.post(base + "/assistant", headers=s, json={}).status_code == 403
    assert len(c.get("/inbox", headers=s).json()["items"]) == 1
    c.post("/inbox/read", headers=s, json={"through": 99})
    assert c.get("/inbox", headers=other).json()["items"][0]["seen"] == 0
    path = "/tester-profiles/" + tid
    event = c.get(path + "/observations").json()["items"][0]
    profile = c.get(path).json()
    data = {
        "dimension": "A05",
        "level": "L4",
        "note": "独立验证安装版本与步骤",
        "profile_id": profile["id"],
    }
    endpoint = path + "/observations/" + str(event["id"])
    race(lambda i: c.post(endpoint, json=data))
    assert c.get(path, headers=s).json()["id"] == profile["id"]
    pending = c.get(path).json()
    assert pending["status"] == "pending_review"
    levels = {d["dimension"]: d["level"] for d in pending["profile"]["dimensions"]}
    assert (
        c.post(
            "/offline/review/" + tid,
            json={"profile_id": pending["id"], "levels": levels},
        ).status_code
        == 200
    )
    assert c.get(path, headers=s).json()["profile"]["dimensions"][4]["level"] == "L4"


def test_feedback_transaction_and_model_fallback(team):
    c, students = team
    p = batch(c)
    c.post(base + "/confirm", json={"preview_id": p["preview_id"]})
    task = p["assignments"][0]
    tid = task["tester_id"]
    endpoint = base + "/assignments/" + task["caswid"]
    assert (
        c.post(
            endpoint + "/feedback", headers=students[tid], json={"reason": "任务过难"}
        ).status_code
        == 200
    )
    fid = c.get("/feedback").json()["items"][0]["id"]
    response = c.post(
        base + "/assistant",
        json={"mode": "feedback", "feedback_id": fid, "use_model": True},
    ).json()
    assert response["model_error"]
    new = response["recommendations"][0]["tester_id"]
    preview = c.post(
        endpoint + "/preview", json={"new_tester_id": new, "reason": "已核实"}
    ).json()
    body = {"preview_id": preview["preview_id"], "feedback_id": fid + 1}
    assert c.post(base + "/confirm", json=body).status_code == 409
    assert len(c.get("/feedback").json()["items"]) == 1
    body["feedback_id"] = fid
    race(lambda i: c.post(base + "/confirm", json=body))
    assert c.get("/feedback").json()["items"] == []
    assert (
        c.post(
            endpoint + "/feedback", headers=students[tid], json={"reason": "任务过难"}
        ).status_code
        == 403
    )
    assert any(
        "已转交给你" in x["body"]
        for x in c.get("/inbox", headers=students[new]).json()["items"]
    )


def test_inbox_filter_and_scoped_read(team):
    c, students = team
    with session(c.app.state.tools.database) as db:
        db.executemany(
            "INSERT INTO inbox(role,recipient,target,body,created_at) VALUES('mentor','mentor','feedback','test',?)",
            [
                ("2026-03-01 15:59:59",),
                ("2026-03-01 16:00:00",),
                ("2026-03-02 15:59:59",),
                ("2026-03-02 16:00:00",),
            ],
        )
    params = {
        "start": "2026-03-01 16:00:00",
        "end": "2026-03-02 16:00:00",
        "seen": False,
    }
    data = c.get("/inbox", params=params).json()
    assert data["total"] == 2 and data["unread"] == 4
    one = {"ids": [data["items"][0]["id"]]}
    c.post("/inbox/read", json=one, headers=students["T01"])
    assert c.get("/inbox").json()["unread"] == 4
    c.post("/inbox/read", json=one)
    assert c.get("/inbox", params=params).json()["total"] == 1
    params["seen"] = True
    assert c.get("/inbox", params=params).json()["items"][0]["seen"] == 1
    assert c.get("/inbox?start=bad").status_code == 422


def test_defect_and_case_detail(team):
    c, students = team
    data = c.get(base + "/requirements?caswid=A").json()
    assert any(x["skill"] == "A04" for x in data["requirements"])
    assert c.get(base + "/requirements?caswid=unknown").status_code == 404
    stored = c.post(base + "/analyze").json()["items"][0]
    assert data == {k: stored[k] for k in data}
    assert stored["revision"] and stored["evidence"] == "Network"
    assert c.get(base + "/requirements?caswid=A").json() == stored
    p = batch(c)
    c.post(base + "/confirm", json={"preview_id": p["preview_id"]})
    for task in p["assignments"]:
        code = task["caswid"]
        path = base + "/assignments/" + code
        s = students[task["tester_id"]]
        assert (
            c.post(
                path + "/evidence-file",
                files={"file": ("test.log", code.encode())},
                headers=s,
            ).status_code
            == 200
        )
        assert (
            c.post(
                path + "/execution",
                headers=s,
                json=dict(
                    result="Fail",
                    bug_id="SAME",
                    execution_date="2026-03-01",
                    config=code,
                    image_file="test.img",
                    log_text="trace",
                ),
            ).status_code
            == 200
        )
    bugs = c.get(base + "/bugs").json()["items"]
    assert len(bugs) == 2
    for bug in bugs:
        code = bug["caswid"]
        path = "/bugs/" + str(bug["result_id"])
        data = c.get(base + path).json()
        assert data["config"] == data["case"]["caswid"] == code
        assert data["image_file"] == "test.img" and data["log_text"] == "trace"
        assert data["attachments"][0]["preview"] == code
        assert c.get("/releases/99" + path).status_code == 404
        assert c.get(base + path, headers=s).status_code == 403
