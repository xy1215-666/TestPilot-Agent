from collections import Counter
from fastapi.testclient import TestClient
from testpilot.api import create_app
from testpilot.db import connect, import_cases, upsert_tester
from testpilot.models import TestCase as Case


def setup_version(tmp_path, cases):
    path = tmp_path / "plan.db"
    client = TestClient(create_app(str(path)))
    with connect(path) as db:
        for person in "AB":
            upsert_tester(db, person, person, person)
        import_cases(db, cases)
    client.post("/releases", json={"version":"1", "release_name":"Alpha", "execution_date":"2026-12-18"})
    return client


def solve(client, release=1):
    response = client.post(f"/releases/{release}/allocate?strategy=optimized")
    assert response.status_code == 200
    assert response.json()["strategy"] == "optimized"
    return response.json()


def test_global_balance(tmp_path):
    cases = [Case(str(i), "RDP", difficulty=d) for i,d in enumerate([2,2,2,3,3])]
    client = setup_version(tmp_path, cases)
    solve(client)
    totals = client.get("/releases/1/report").json()["report"]["by_tester"]
    assert [t["points"] for t in totals] == [6,6]


def test_skill_and_rotation(tmp_path):
    client = setup_version(tmp_path, [Case("1","Login", module="RDP"), Case("2","Audio", module="Audio")])
    assert client.put("/testers/B/skills", json={"RDP":95}).status_code == 200
    solve(client)
    assert client.get("/testers/B/history").json()["items"][0]["caswid"] == "1"
    client.put("/testers/B/skills", json={"RDP":50})
    client.post("/releases", json={"version":"1", "release_name":"Beta"})
    solve(client, 2)
    assert {x["caswid"] for x in client.get("/testers/B/history").json()["items"]} == {"1","2"}


def test_device_and_hours(tmp_path):
    client = setup_version(tmp_path, [Case("1","flash",target_device="A"),Case("2","test")])
    client.put("/testers/A/attendance/2026-12-18", json={"available_hours":0})
    assert solve(client)["unassigned"] == 1
    assert client.get("/testers/B/history").json()["items"][0]["caswid"] == "2"


def test_sequential_media_not_counted_as_parallel():
    from testpilot.db_service import resource_capacities
    from testpilot.models import Resource, Tester
    from testpilot.optimizer import OptimizedAllocator
    people = [Tester(k, k, frozenset({"all"}), k) for k in "AB"]
    tasks = [Case(k, "flash", target_device=k, flash_required=True, installation_media="disk",
                  required_resources=("usb",)) for k in "AB"]
    caps = resource_capacities([Resource("disk","disk",allocation_mode="sequential"), Resource("usb","usb")])
    warnings = OptimizedAllocator(people, resources=caps).allocate(tasks).warnings
    assert len(warnings) == 1 and "usb" in warnings[0]
