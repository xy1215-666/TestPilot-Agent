import pytest
from fastapi.testclient import TestClient
from testpilot.api import create_app
from testpilot.db import connect, import_cases, upsert_tester, initialize_database
from testpilot.models import TestCase as Case


@pytest.fixture
def batches(tmp_path):
    path = tmp_path / "versions.db"
    api = TestClient(create_app(str(path)))
    with connect(path) as db:
        upsert_tester(db, "A", "A", "thin")
        import_cases(db, [Case("F", "Boot"), Case("X", "Old", module="Audio",
                     dependency_ids=("F",), required_resources=("headset",))])
    api.post("/releases", json={"version":"1","release_name":"Alpha"})
    with connect(path) as db:
        import_cases(db, [Case("X", "New", module="RDP", difficulty=5)])
    api.post("/releases", json={"version":"1","release_name":"Beta"})
    initialize_database(path)
    return api


def test_old_report_after_reimport(batches):
    api = batches
    assert api.post("/releases/1/allocate").json()["saved"] == 2
    api.post("/releases/1/assignments/X/execution", json={
        "execution_date":"2026-12-18","result":"Fail","bug_id":"B1"})
    assert api.get("/releases/1/report").json()["report"]["bugs"][0]["summary"] == "Old"
    assert {r["module"] for r in api.get("/testers/A/history").json()["items"]} == {"", "Audio"}


def test_removed_cases_do_not_leak(batches):
    assert batches.post("/releases/2/allocate?strategy=optimized").json()["saved"] == 1
    assert batches.get("/releases/2/report").json()["report"]["difficulty_points"] == 5


def test_snapshot_queries(batches):
    assert len(batches.get("/releases").json()["items"]) == 2
    old = batches.get("/releases/1/cases").json()["items"][1]
    assert old["dependency_ids"] == ["F"] and old["required_resources"] == ["headset"]
    new = batches.get("/releases/2/cases").json()["items"][0]
    assert new["dependency_ids"] == [] and new["execution_version"] == "1-Beta"
    assert batches.get("/releases/99/cases").status_code == 404
    batches.post("/releases/2/allocate")
    assert batches.get("/releases/2/assignments").json()["items"][0]["tester_id"] == "A"


def test_current_import_only(batches):
    assert [r["caswid"] for r in batches.get("/test_cases").json()["items"]] == ["X"]


def test_create_release_rejects_replaced_excel_batch(tmp_path):
    from io import BytesIO
    from openpyxl import Workbook

    api = TestClient(create_app(str(tmp_path / "staging.db")))

    def upload(steps):
        book = Workbook()
        book.active.append(["caswid", "summary", "steps"])
        book.active.append(["X", "同一标题", steps])
        data = BytesIO()
        book.save(data)
        response = api.post(
            "/imports/cases", files={"file": ("cases.xlsx", data.getvalue())}
        )
        assert response.is_success
        return response.json()

    first = upload("打开设置")
    second = upload("关闭设置")
    release = {"version": "1", "release_name": "Alpha"}
    stale = api.post(
        "/releases", json={**release, "staging_revision": first["staging_revision"]}
    )
    assert stale.status_code == 409
    assert not api.get("/releases").json()["items"]
    current = api.get("/test_cases").json()["staging_revision"]
    assert current == second["staging_revision"] != first["staging_revision"]
    created = api.post("/releases", json={**release, "staging_revision": current})
    assert created.is_success
    rid = created.json()["id"]
    assert api.get(f"/releases/{rid}/cases").json()["items"][0]["steps"] == "关闭设置"


def test_old_database_migrates_once(tmp_path):
    from testpilot.db import SCHEMA, upsert_case
    db_path = tmp_path / "legacy.db"
    with connect(db_path) as db:
        db.executescript(SCHEMA)
        upsert_case(db, Case("X", "Original"))
        db.execute("INSERT INTO releases(version,release_name) VALUES('1','RC')")
    initialize_database(db_path)
    with connect(db_path) as db:
        import_cases(db, [Case("X", "Replacement")])
    api = TestClient(create_app(str(db_path)))
    assert api.get("/releases/1/cases").json()["items"][0]["summary"] == "Original"
