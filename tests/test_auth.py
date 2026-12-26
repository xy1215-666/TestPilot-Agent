from testpilot.db import connect, initialize_database
from testpilot.auth_service import create_mentor, create_student, login
from fastapi.testclient import TestClient
from testpilot.api import create_app


def test_mentor_and_student_login(tmp_path):
    db = tmp_path / "auth.db"
    initialize_database(db)
    with connect(db) as conn:
        create_mentor(conn, "mentor", "secret1")
        student = create_student(conn, "T01", "学生甲")
        assert login(conn, "mentor", "mentor", "secret1")["role"] == "mentor"
        result = login(conn, "student", "T01", student["invite_code"])
        assert result["identity"] == "T01"

def test_dev_app_seeds_login_accounts(tmp_path):
    client = TestClient(create_app(str(tmp_path / "seed.db")))
    response = client.post("/auth/login", json={"role":"mentor", "username":"mentor", "password":"TestPilot2026!"})
    assert response.status_code == 200

def test_auth_required_blocks_protected_routes(tmp_path, monkeypatch):
    monkeypatch.setenv("TESTPILOT_AUTH_REQUIRED", "1")
    client = TestClient(create_app(str(tmp_path / "protected.db")))
    assert client.get("/testers").status_code == 401
    login_response = client.post("/auth/login", json={"role":"mentor", "username":"mentor", "password":"TestPilot2026!"})
    token = login_response.json()["token"]
    assert client.get("/testers", headers={"Authorization": f"Bearer {token}"}).status_code == 200

def test_student_cannot_use_mentor_endpoints(tmp_path, monkeypatch):
    monkeypatch.setenv("TESTPILOT_AUTH_REQUIRED", "1")
    client = TestClient(create_app(str(tmp_path / "roles.db")))
    payload = {"tester_id":"S01", "name":"学生"}
    assert client.post("/auth/student", json=payload).status_code == 401
    token = client.post("/auth/login", json={"role":"mentor","username":"mentor","password":"TestPilot2026!"}).json()["token"]
    student = client.post("/auth/student", json=payload, headers={"Authorization":f"Bearer {token}"}).json()
    login = client.post("/auth/login", json={"role":"student", "username":"S01", "password":student["invite_code"]}).json()
    assert client.post("/imports/cases/preview", headers={"Authorization": f"Bearer {login['token']}"}).status_code in {403, 422}

def test_student_list_is_not_public_when_auth_required(tmp_path, monkeypatch):
    monkeypatch.setenv("TESTPILOT_AUTH_REQUIRED", "1")
    client = TestClient(create_app(str(tmp_path / "private.db")))
    assert client.get("/auth/students").status_code == 401
