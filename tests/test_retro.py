import json
from io import BytesIO
from concurrent.futures import ThreadPoolExecutor
from openpyxl import load_workbook
import pytest
from fastapi.testclient import TestClient
from testpilot.api import create_app
from testpilot.db import session, import_cases, upsert_tester
from testpilot.models import TestCase as Case

R = "/releases/1"
P = R + "/review"


@pytest.fixture
def team(tmp_path, monkeypatch):
    monkeypatch.setenv("TESTPILOT_AUTH_REQUIRED", "0")
    monkeypatch.setenv("TESTPILOT_PROVIDER", "offline")
    path = str(tmp_path / "review.db")
    c = TestClient(create_app(path))
    with session(path) as db:
        import_cases(
            db,
            [
                Case("A", "升级验证", steps="安装盘刷机"),
                Case("B", "设备检测", steps="检查网线"),
            ],
        )
        for t in ("T01", "T02"):
            upsert_tester(db, t, t, "PC")
            profile = dict(
                dimensions=[
                    dict(dimension=f"A0{i}", level="L3", evidence=["独立完成安装"])
                    for i in range(1, 7)
                ]
            )
            db.execute(
                "INSERT INTO tester_profiles(tester_id,profile_json,status) VALUES(?,?,'approved')",
                (t, json.dumps(profile)),
            )
    c.post("/releases", json=dict(version="Review", release_name="A"))
    assert c.get(R + "/export").status_code == 409
    p = c.post(R + "/assistant", json=dict(mode="preview")).json()["preview"]
    assert c.post(R + "/confirm", json=dict(preview_id=p["preview_id"])).is_success
    return c


def finish(c, code="A"):
    assert c.post(
        R + "/assignments/" + code + "/execution",
        json=dict(execution_date="2026-02-01", result="Pass", comment="=1+1"),
    ).is_success


def test_delivery(team):
    c = team
    before = c.get(P).json()
    assert (
        c.post(
            P + "/archive", json=dict(revision=before["revision"], note="核对")
        ).status_code
        == 409
    )
    finish(c)
    finish(c, "B")
    ready = c.get(P).json()
    assert not ready["blockers"]

    def save(_):
        return c.post(
            P + "/archive", json=dict(revision=ready["revision"], note="确认交付")
        ).status_code

    with ThreadPoolExecutor(2) as pool:
        assert sorted(pool.map(save, range(2))) == [200, 409]
    book = load_workbook(BytesIO(c.get(R + "/export").content))
    assert len(book.sheetnames) == 5 and book.active["J2"].data_type == "s"
    assert book.active["L2"].value in ("安装盘刷机", "检查网线")
    assert c.get(P).json()["archive"]["snapshot"]["note"] == "确认交付"


@pytest.mark.parametrize("flags", [{}, {"completed": True}], ids=["default", "explicit"])
def test_blocked_task_needs_retest_before_archive(team, flags):
    finish(team, "B")
    response = team.post(
        R + "/assignments/A/execution",
        json=dict(execution_date="2026-01-31", result="Blocked", **flags),
    )
    assert response.is_success
    review = team.get(P).json()
    assert review["remaining"] == ["A"]
    assert not review["events"][0]["completed"]
    assert team.get(R + "/summary").json()["completed"] == 1
    assert team.post(
        P + "/archive", json=dict(revision=review["revision"], note="仍有阻塞")
    ).status_code == 409

    finish(team, "A")
    ready = team.get(P).json()
    assert not ready["blockers"]
    assert team.get(R + "/summary").json()["completed"] == 2
    archive = team.post(
        P + "/archive", json=dict(revision=ready["revision"], note="复测通过")
    )
    assert archive.is_success
    assert [e["result"] for e in archive.json()["events"] if e["caswid"] == "A"] == [
        "Pass",
        "Blocked",
    ]


def test_review_ownership(team):
    c = team
    finish(c)
    finish(c, "B")
    data = c.get(P).json()
    e = data["events"][0]
    tid = e["tester_id"]
    url = P + "/students/" + tid
    d = c.get(url).json()
    assert len(d["events"]) == 1
    change = dict(
        dimension="A05",
        level="L4",
        event_id=data["events"][1]["id"],
        note="独立设计并执行验证",
    )
    body = dict(revision=d["revision"], changes=[change])
    assert c.post(url + "/propose", json=body).status_code == 422
    change["event_id"] = e["id"]
    res = c.post(url + "/propose", json=body)
    assert res.json()["status"] == "pending_review"
    assert c.post(url + "/propose", json=body).status_code == 409
    assert c.get(url).json()["person"]["profile_id"] == d["person"]["profile_id"]
    assert c.post(
        "/tester-profiles/" + tid + "/review",
        json=dict(reviewer="mentor", profile_id=res.json()["id"], decision="approved"),
    ).is_success
    assert not c.get(url).json()["events"]
    assert c.get(P).json()["people"][0]["assigned"] == 1


def test_no_chat_routes(team):
    assert team.post("/agent/chat", json={"message": "查询版本"}).status_code == 404
    for mode in ("dialogue", "preview"):
        payload = {"mode": mode, "question": "查询版本"}
        assert team.post(R + "/assistant", json=payload).status_code == 422
    assert not team.get(P).json()["archive"]


def test_review_roles(team, monkeypatch):
    c = team
    monkeypatch.setenv("TESTPILOT_AUTH_REQUIRED", "1")
    login = c.post(
        "/auth/login",
        json=dict(role="student", username="T01", password="T01-2026-ABCD"),
    ).json()
    c.headers["Authorization"] = "Bearer " + login["token"]
    for endpoint in (P, P + "/students/T02", R + "/export"):
        assert c.get(endpoint).status_code == 403
    for endpoint in (P + "/archive", P + "/students/T01/propose", R + "/assistant"):
        assert c.post(endpoint, json={}).status_code == 403


def test_conflict_and_new_evidence(team):
    c = team
    assert c.post(
        R + "/assignments/A/feedback", json=dict(reason="需要指导")
    ).is_success
    finish(c)
    a = c.get(P).json()
    event = a["events"][0]
    path = P + "/students/" + event["tester_id"]
    original = c.get(path).json()
    body = dict(
        revision=original["revision"],
        changes=[
            dict(dimension="A03", level="L4", note="独立排查", event_id=event["id"])
        ],
    )
    assert c.post(path + "/propose", json=body).status_code == 409
    assert c.post(
        "/feedback/1/resolve", json=dict(status="resolved", response="带教已核实")
    ).is_success
    assert c.post(path + "/propose", json=body).status_code == 409
    body["revision"] = c.get(path).json()["revision"]
    assert c.post(path + "/propose", json=body).is_success
    owner = event["tester_id"]
    assert c.post(
        "/tester-profiles/" + owner + "/review",
        json=dict(reviewer="mentor", decision="rejected", comment="需要更多证据"),
    ).is_success
    assert (
        c.get(path).json()["person"]["profile_id"] == original["person"]["profile_id"]
    )
    assert "已驳回" in c.get(P).json()["timeline"][0]["note"]


def test_archive_snapshot_and_live_data(team):
    c = team
    finish(c)
    finish(c, "B")
    data = c.get(P).json()
    assert c.post(
        P + "/archive", json=dict(revision=data["revision"], note="完整记录")
    ).is_success
    event = data["events"][0]
    tid = event["tester_id"]
    path = P + "/students/" + tid
    body = dict(
        revision=c.get(path).json()["revision"],
        changes=[
            dict(dimension="A04", level="L4", note="完成独立操作", event_id=event["id"])
        ],
    )
    assert c.post(path + "/propose", json=body).is_success
    assert c.post("/tester-profiles/" + tid + "/approve").is_success
    updated = c.get(P).json()
    assert updated["archive"]["snapshot"]["people"] == data["people"]
    assert updated["people"] != data["people"]
    assert updated["archive"]["snapshot"]["events"] == data["events"]
