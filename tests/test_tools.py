import pytest
from fastapi.testclient import TestClient
from testpilot.api import create_app
from testpilot.db import connect, import_cases, upsert_tester
from testpilot.models import TestCase as Case


@pytest.fixture
def api(tmp_path):
    path = tmp_path / "tools.db"
    app = create_app(str(path))
    with connect(path) as db:
        for name in "AB":
            upsert_tester(db, name, name, "device-" + name)
        import_cases(db, [Case("C", "Login", module="RDP")])
    client = TestClient(app)
    client.post("/releases", json={"version":"1","release_name":"Alpha","execution_date":"2026-12-18"})
    return client


def preview(api):
    res = api.post("/releases/1/preview")
    assert res.status_code == 200
    return res.json()


def confirm(api, plan):
    return api.post("/releases/1/confirm", json={"preview_id":plan["preview_id"]})


def test_preview_and_confirm_once(api):
    plan = preview(api)
    assert api.get("/releases/1/assignments").json()["items"] == []
    assert confirm(api, plan).status_code == 200
    saved = api.get("/releases/1/assignments").json()["items"][0]
    assert saved["tester_id"] == plan["assignments"][0]["tester_id"]
    assert confirm(api, plan).status_code == 409


def test_attendance_change_invalidates_plan(api):
    plan = preview(api)
    api.put("/testers/A/attendance/2026-12-18", json={"available_hours":0})
    assert confirm(api, plan).status_code == 409
    assert api.get("/releases/1/report").json()["report"]["total"] == 0


def test_agent_toolset(api):
    assert hasattr(api.app.state, "tools")
    tools = api.app.state.tools
    assert tools.list_releases()[0]["id"] == 1
    assert len(tools.list_testers()) == 2
    assert tools.list_cases(1)[0]["caswid"] == "C"
    plan = tools.preview_allocation(1)
    assert confirm(api, plan).status_code == 200
    assert tools.report(1)["total"] == 1
    old = tools.list_assignments(1)[0]["tester_id"]
    new = "B" if old == "A" else "A"
    change = tools.preview_reassignment(1, "C", new, "轮换")
    assert tools.list_assignments(1)[0]["tester_id"] == old
    assert confirm(api, change).status_code == 200
    assert tools.list_assignments(1)[0]["tester_id"] == new


def test_agent_has_no_commit_tool(api):
    tools = api.app.state.tools
    assert hasattr(tools, "registered")
    assert {f.__name__ for f in tools.registered()} == {
        "list_releases", "list_testers", "list_cases", "list_assignments",
        "report", "preview_allocation", "preview_reassignment"
    }


def test_wrong_batch_and_mutated_response(api):
    plan = preview(api)
    original = plan["assignments"][0]["tester_id"]
    plan["assignments"][0]["tester_id"] = "unknown"
    assert api.post("/releases/2/confirm", json={"preview_id":plan["preview_id"]}).status_code == 409
    assert confirm(api, plan).status_code == 200
    assert api.get("/releases/1/assignments").json()["items"][0]["tester_id"] == original
