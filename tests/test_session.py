from fastapi.testclient import TestClient
from testpilot.api import create_app


def test_auth_me_validates_session(tmp_path):
    client = TestClient(create_app(str(tmp_path / "session.db")))
    login = client.post("/auth/login", json={"role":"mentor", "username":"mentor", "password":"TestPilot2026!"})
    token = login.json()["token"]
    assert client.get("/auth/me", headers={"Authorization": f"Bearer {token}"}).status_code == 200
    assert client.get("/auth/me").status_code == 401
