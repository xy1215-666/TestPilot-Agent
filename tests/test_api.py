from fastapi.testclient import TestClient
from testpilot.api import create_app
from testpilot.db import connect, import_cases, initialize_database, upsert_tester
from testpilot.excel_io import load_test_cases, load_testers

def test_api_queries_and_workflow(tmp_path):
    database=tmp_path/'api.db'; initialize_database(database)
    with connect(database) as connection:
        for tester in load_testers('data/elux_testers.xlsx'):
            upsert_tester(connection,tester.tester_id,tester.name,tester.fixed_device)
        import_cases(connection,load_test_cases('data/elux_v02702_alpha1_cases.xlsx'))
    client=TestClient(create_app(str(database)))
    assert client.get('/health').status_code==200
    assert len(client.get('/testers').json()['items'])==5
    assert len(client.get('/test_cases').json()['items'])==24
    assert len(client.get('/resources').json()['items'])==0
    release=client.post('/releases',json={'version':'7.2702.0','release_name':'Alpha1'}).json()
    assert client.post(f"/releases/{release['id']}/allocate").json()['saved']==24
    assert len(client.get(f"/releases/{release['id']}/incomplete").json()['items'])==24
    execution=client.post(f"/releases/{release['id']}/assignments/FLASH-THIN-01/execution",json={'execution_date':'2026-12-18','result':'Blocked','comment':'等待安装盘'})
    assert execution.status_code==200
    assert len(client.get(f"/releases/{release['id']}/blocked").json()['items'])==1
    assert len(client.get(f"/releases/{release['id']}/bugs").json()['items'])==0
    assert len(client.get('/testers/A/history').json()['items'])>=1

def test_frontend_entry(tmp_path):
    client = TestClient(create_app(str(tmp_path / 'frontend.db')))
    response = client.get('/app/')
    assert response.status_code == 200
    assert 'TestPilot' in response.text


def test_business_app_excludes_experiments(tmp_path):
    import sqlite3

    path = tmp_path / "business.db"
    app = create_app(str(path))
    assert not any(route.startswith("/benchmarks") for route in app.openapi()["paths"])
    with sqlite3.connect(path) as db:
        tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert "assignments" in tables
    assert not any(name.startswith("benchmark_") for name in tables)
