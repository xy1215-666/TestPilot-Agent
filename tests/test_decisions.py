from concurrent.futures import ThreadPoolExecutor
import json
from fastapi.testclient import TestClient
import pytest
from testpilot.api import create_app
from testpilot.models import TestCase as Case
from testpilot.db import session, import_cases, upsert_tester
from testpilot.ability_allocator import judge
from testpilot.services import matching


@pytest.fixture
def team(tmp_path, monkeypatch):
    monkeypatch.setenv("TESTPILOT_AUTH_REQUIRED", "0")
    monkeypatch.setenv("TESTPILOT_PROVIDER", "offline")
    path = str(tmp_path / "test.db")
    c = TestClient(create_app(path))
    with session(path) as db:
        import_cases(
            db,
            [
                Case(
                    str(i),
                    f"用例{i}",
                    difficulty=3 if i == 0 else 1,
                    steps="安装盘刷机",
                    module="Firmware",
                    expected_result="核对版本",
                )
                for i in range(12)
            ],
        )
        for tid in ("T01", "T02"):
            upsert_tester(db, tid, tid, "PC-" + tid)
            dims = [
                dict(dimension=f"A0{i}", level="L3", evidence=["独立核对安装盘"])
                for i in range(1, 7)
            ]
            db.execute(
                "INSERT INTO tester_profiles(tester_id,profile_json,status) VALUES(?,?,'approved')",
                (tid, json.dumps(dict(dimensions=dims))),
            )
    c.post("/releases", json=dict(version="1", release_name="A"))
    c.post("/releases/1/analyze")
    return c, path


base = "/releases/1"


def publish(c):
    p = c.post(base + "/preview?strategy=ability").json()
    assert (
        c.post(base + "/confirm", json=dict(preview_id=p["preview_id"])).json()["saved"]
        == 12
    )
    assert c.post(
        base + "/assignments/0/feedback", json=dict(reason="太难了")
    ).is_success
    return c.post("/feedback/1/swaps").json()


def test_assisted_and_audit(team, monkeypatch):
    c, path = team
    sizes = []

    def choose(prompt, ctx, choices):
        sizes.append(len(choices))
        return {key: "P" if key.endswith("0") else "N" for key in choices}

    monkeypatch.setattr(matching, "choose", choose)
    p = c.post(base + "/assisted-preview").json()
    assert sizes == [20, 4] and len(p["judgments"]) == 24
    assert p["judgments"][0]["case_evidence"] == "安装盘刷机"
    body = dict(preview_id=p["preview_id"])
    assert c.post(base + "/resume", json=body).json()["judgments"] == p["judgments"]
    a = p["assignments"][0]
    target = "T01" if a["tester_id"] == "T02" else "T02"
    change = {a["caswid"]: target}
    invalid = dict(**body, overrides={a["caswid"]: "unknown"}, reason="未知人员")
    assert c.post(base + "/confirm", json=invalid).status_code == 409
    assert not c.get(base + "/assignments").json()["items"]
    updated = dict(**body, overrides=change, reason="能力匹配")
    assert c.post(base + "/confirm", json=updated).is_success
    owners = {
        item["caswid"]: item["tester_id"]
        for item in c.get(base + "/assignments").json()["items"]
    }
    assert len(owners) == 12 and owners[a["caswid"]] == target
    trail = c.get(base + "/decisions?caswid=0").json()["items"]
    assert len(trail[0]["judgments"]) == 2 and trail[0]["judgments"][0]["profile_id"]


def test_swap_race(team):
    c, path = team
    p = publish(c)
    x = p["items"][0]

    def run(_):
        return c.post(
            "/feedback/1/swap", json=dict(check=x["check"], note="已核对")
        ).status_code

    with ThreadPoolExecutor(2) as pool:
        assert sorted(pool.map(run, range(2))) == [200, 409]
    with session(path) as db:
        assert db.execute("SELECT COUNT(*) FROM assignment_history").fetchone()[0] == 2
        assert (
            db.execute("SELECT status FROM task_feedback").fetchone()[0] == "resolved"
        )
        assert [
            r[0]
            for r in db.execute("SELECT count(*) FROM assignments GROUP BY tester_id")
        ] == [6, 6]
    owners = {
        r["caswid"]: r["tester_id"]
        for r in c.get(base + "/assignments").json()["items"]
    }
    assert owners["0"] == x["other"]["tester_id"]
    assert owners[x["other"]["caswid"]] == p["before"]["tester_id"]


def test_stale_swap_and_execution_evidence(team):
    c, path = team
    p = publish(c)
    x = p["items"][0]
    with session(path) as db:
        db.execute(
            "INSERT INTO execution_evidence(assignment_id,evidence_type,content,created_by) VALUES(?,'note','已开始','test')",
            (x["other"]["id"],),
        )
    assert (
        c.post("/feedback/1/swap", json=dict(check=x["check"], note="试换")).status_code
        == 409
    )
    assert len(c.post("/feedback/1/swaps").json()["items"]) == 5
    assert c.post(
        base + "/assignments/0/execution",
        json=dict(execution_date="2026-01-01", result="Blocked", completed=False),
    ).is_success
    assert not c.post("/feedback/1/swaps").json()["items"]
    with session(path) as db:
        assert not db.execute("SELECT * FROM assignment_history").fetchall()
        assert db.execute("SELECT status FROM task_feedback").fetchone()[0] == "open"


def test_mentor_only(team, monkeypatch):
    c, path = team
    publish(c)
    monkeypatch.setenv("TESTPILOT_AUTH_REQUIRED", "1")
    login = c.post(
        "/auth/login",
        json=dict(role="student", username="T01", password="T01-2026-ABCD"),
    ).json()
    c.headers["Authorization"] = "Bearer " + login["token"]
    for url in ["/feedback/1/swaps", "/feedback/1/swap", base + "/assisted-preview"]:
        assert c.post(url).status_code == 403
    assert c.get(base + "/decisions?caswid=0").status_code == 403


def test_insufficient_and_conditional():
    case = dict(
        caswid="a",
        requirements=[
            dict(skill="A05", minimum="L2", kind="核心"),
            dict(skill="A04", minimum="L2", kind="辅助"),
        ],
    )
    profile = dict(dimensions=[dict(dimension="A05", level="L3", evidence=[])])
    assert judge(case, "T", profile).decision == "证据不足"
    profile["dimensions"][0]["evidence"] = ["实操记录"]
    assert judge(case, "T", profile).decision == "有条件适合"


def test_full_batch_model_contract(monkeypatch):
    from testpilot.models import Tester
    from testpilot.ability_service import solve
    from testpilot.offline import requirements

    cases = [
        Case(str(i), "验证网线", steps="检查网线", difficulty=2) for i in range(150)
    ]
    people = [Tester(str(i), str(i), frozenset()) for i in range(5)]
    profiles = {
        t.tester_id: dict(
            status="approved",
            dimensions=[
                dict(dimension=f"A0{i}", level="L3", evidence=["已核对"])
                for i in range(1, 7)
            ],
        )
        for t in people
    }
    sizes = []

    def mock(prompt, context, values):
        sizes.append(len(values))
        return {k: "P" if k[1] == k[3] else "N" for k in values}

    monkeypatch.setattr(matching, "choose", mock)
    result = solve(
        1,
        cases,
        people,
        {c.caswid: requirements(c) for c in cases},
        profiles,
        [],
        ai=True,
    )
    assert sizes == [50] * 15
    assert len({(j["caswid"], j["tester_id"]) for j in result["judgments"]}) == 750
    assert len({a["caswid"] for a in result["assignments"]}) == 150
    assert all(
        sum(a["tester_id"] == t.tester_id for a in result["assignments"]) == 30
        for t in people
    )


def test_no_better_swap_and_duplicate_feedback(team):
    c, path = team
    assert publish(c)["items"]
    assert (
        c.post(
            base + "/assignments/0/feedback", json=dict(reason="再次反馈")
        ).status_code
        == 409
    )
    with session(path) as db:
        db.execute("UPDATE task_feedback SET reason='任务过简单'")
    result = c.post("/feedback/1/swaps").json()
    assert not result["items"] and "指导" in result["message"]
