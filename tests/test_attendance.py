import pytest
from fastapi.testclient import TestClient
from testpilot.api import create_app
from testpilot.db import connect, import_cases, upsert_tester
from testpilot.models import TestCase as Case

DAY = "2026-12-18"
URL = f"/testers/A/attendance/{DAY}"
BASE = "/releases/1"


@pytest.fixture
def client(tmp_path):
    db = tmp_path / "attendance.db"
    app = create_app(str(db))
    with connect(db) as conn:
        for person in "AB":
            upsert_tester(conn, person, person, "device-" + person)
        import_cases(conn, [Case(str(i), "RDP", execution_date=DAY) for i in range(6)])
    with TestClient(app, raise_server_exceptions=False) as api:
        api.post("/releases", json={"version": "v1", "release_name": "Alpha"})
        yield api


def test_daily_hours(client):
    assert client.get(URL).status_code == 200
    assert client.get(URL).json()["available_hours"] == 8
    for hours in (4, 0):
        assert client.put(URL, json={"available_hours": hours}).status_code == 200
        assert client.get(URL).json()["available_hours"] == hours
    assert client.get(URL[:-2] + "19").json()["available_hours"] == 8
    assert client.put(URL, json={"available_hours": 9}).status_code == 422
    assert client.get(URL.replace("/A/", "/Z/")).status_code == 404


@pytest.mark.parametrize("hours,expected", [(0, 0), (4, 2)])
def test_weighted_allocation(client, hours, expected):
    client.put(URL, json={"available_hours": hours})
    assert client.post(BASE + "/allocate").json()["saved"] == 6
    assert len(client.get("/testers/A/history").json()["items"]) == expected


def test_reassignment_checks_leave(client):
    client.post(BASE + "/allocate")
    path = BASE + "/assignments/1/reassign"
    payload = {"new_tester_id": "A", "reason": "轮换"}
    client.put(URL, json={"available_hours": 0})
    assert client.post(path, json=payload).status_code == 400
    client.put(URL, json={"available_hours": 4})
    assert client.post(path, json=payload).status_code == 200
    client.post(BASE + "/assignments/1/execution", json={"execution_date": DAY, "result": "Pass"})
    assert client.post(path, json={**payload, "new_tester_id": "B"}).status_code == 400


def test_release_date_fallback(tmp_path):
    db = tmp_path / "fallback.db"
    api = TestClient(create_app(str(db)))
    with connect(db) as conn:
        upsert_tester(conn, "A", "A", "thin")
        import_cases(conn, [Case("1", "RDP")])
    api.post("/releases", json={"version": "v1", "release_name": "Alpha", "execution_date": DAY})
    api.put(URL, json={"available_hours": 0})
    assert api.post(BASE + "/allocate").json()["unassigned"] == 1
