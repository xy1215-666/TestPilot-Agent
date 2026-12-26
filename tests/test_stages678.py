import pytest
from fastapi.testclient import TestClient

from testpilot.agent_tools import AgentTools, confirm_preview
from testpilot.api import create_app
from testpilot.db import import_cases, session, upsert_tester
from testpilot.models import TestCase as Case
from testpilot.services import analysis


@pytest.fixture
def work(tmp_path, monkeypatch):
    monkeypatch.setenv("TESTPILOT_PROVIDER", "offline")
    monkeypatch.setenv("TESTPILOT_AUTH_REQUIRED", "0")
    path = str(tmp_path / "app.db")
    c = TestClient(create_app(path))
    with session(path) as db:
        upsert_tester(db, "T01", "甲", "A")
        import_cases(
            db,
            [
                Case(
                    "A",
                    "升级系统",
                    steps="使用安装盘刷机",
                    module="Firmware",
                    expected_result="版本一致",
                ),
                Case(
                    "B",
                    "日志检查",
                    steps="核对日志",
                    module="Audit",
                    expected_result="记录一致",
                ),
            ],
        )
    assert (
        c.post("/releases", json=dict(version="R1", release_name="Alpha")).json()["id"]
        == 1
    )
    return c, path


base = "/releases/1"
review = dict(
    requirements=[dict(skill="A04", minimum="L2", kind="核心")],
    difficulty=2,
    note="确认安装盘",
    evidence_field="steps",
)


def test_cache_review_and_changed_text(work):
    c, path = work
    x = c.post(base + "/analyze").json()["items"][0]
    assert x["evidence"] == "使用安装盘刷机"
    data = dict(review, revision=x["revision"])
    endpoint = base + "/analysis/review?caswid=A"
    assert c.post(endpoint, json=data).json()["source"] == "带教"
    assert c.post(endpoint, json=data).status_code == 409
    assert c.post(base + "/analysis/model?caswid=A").status_code == 409
    c.post("/releases", json=dict(version="R2", release_name="Beta"))
    x = c.post("/releases/2/analyze").json()["items"][0]
    assert x["origin_release"] == 1 and x["source"] == "带教"
    with session(path) as db:
        import_cases(
            db,
            [
                Case(
                    "A",
                    "升级系统",
                    steps="更换显示器",
                    module="Firmware",
                    expected_result="版本一致",
                )
            ],
        )
    c.post("/releases", json=dict(version="R3", release_name="RC"))
    x = c.post("/releases/3/analyze").json()["items"][0]
    assert x["source"] == "规则" and "origin" not in x
    h = c.get("/releases/3/analysis/history?caswid=A").json()["items"]
    assert h[1]["changed"] and not h[0]["changed"]


def test_preview_survives_restart_once(work):
    c, path = work
    key = AgentTools(path).preview_allocation(1, "baseline")["preview_id"]
    create_app(path)
    assert confirm_preview(AgentTools(path), 1, key)["saved"] == 2
    with pytest.raises(ValueError):
        confirm_preview(AgentTools(path), 1, key)
    with session(path) as db:
        assert (
            db.execute("select version_num from alembic_version").fetchone()[0]
            == "v678"
        )


def test_batch_restart_and_retry(work, monkeypatch):
    c, path = work
    url = base + "/analysis/"
    assert c.post(url + "job").json()["done"] == 0
    assert c.post(url + "next").status_code == 503
    monkeypatch.setattr(
        analysis,
        "choose",
        lambda *args: dict(
            core="A04",
            support="A05",
            risk="环境不一致",
            difficulty="2",
            evidence="steps",
        ),
    )
    assert c.post(url + "next").json()["done"] == 1
    restarted = TestClient(create_app(path))
    assert restarted.get(url + "job").json()["done"] == 1
    assert restarted.post(url + "next").json()["done"] == 2
    a = c.get(base + "/requirements?caswid=A").json()
    assert a["source"] == "模型" and a["evidence"] == "使用安装盘刷机"
    assert c.post(base + "/analyze").json()["items"][0] == a


def test_comprehensive(work, monkeypatch):
    c, path = work
    aid = c.post(base + "/comprehensive").json()["id"]
    url = f"/assessments/{aid}"
    qs = c.get(url).json()["assessment"]["questions"]
    assert len(qs) == 12 and len(set(q["question_type"] for q in qs)) == 6
    assert all(sum(z["dimension"] == q["dimension"] for z in qs) == 2 for q in qs)
    c.post(url + "/publish")
    c.post(url + "/assign-all")
    monkeypatch.setenv("TESTPILOT_AUTH_REQUIRED", "1")
    student = c.post(
        "/auth/login",
        json=dict(role="student", username="T01", password="T01-2026-ABCD"),
    ).json()
    headers = {"Authorization": "Bearer " + student["token"]}
    assert "expected_points" not in c.get(url, headers=headers).text
    assert c.get("/tester-profiles/T02/experience", headers=headers).status_code == 403
    assert c.post(base + "/analysis/job", headers=headers).status_code == 403
    answers = [
        dict(
            question_id=q["question_id"],
            answer=" ".join(q["expected_points"]),
            practical_evidence=["操作记录"],
        )
        for q in qs
    ]
    assert c.post(
        url + "/submissions",
        headers=headers,
        json=dict(assessment_id=aid, tester_id="T01", answers=answers),
    ).is_success
    monkeypatch.setenv("TESTPILOT_AUTH_REQUIRED", "0")
    result = c.post(f"/offline/{aid}/grade/T01").json()
    assert result["status"] == "pending_review"
    dims = result["profile"]["dimensions"]
    assert dims[4]["level"] == "Unknown" and dims[0]["level"] == "L3"
    assert "Q7" in dims[0]["rationale"]
    assert not c.get("/tester-profiles/T01/experience", headers=headers).json()[
        "history"
    ]
    assert c.get("/tester-profiles/T01/experience").json()["history"][0]["exam"] == aid
