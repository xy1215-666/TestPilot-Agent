from fastapi.testclient import TestClient
from testpilot.api import create_app
from testpilot.db import connect


def test_role_to_assessment_assignment_flow(tmp_path):
    client = TestClient(create_app(str(tmp_path / "flow.db")))
    mentor = client.post("/auth/login", json={"role":"mentor", "username":"mentor", "password":"TestPilot2026!"}).json()
    student = client.post("/auth/student", json={"tester_id":"S01", "name":"学生甲"}).json()
    with connect(tmp_path / "flow.db") as db:
        db.execute("INSERT INTO assessments(title,assessment_json,source_case_ids,status) VALUES(?,?,?,'draft')",
                   ("测评", '{"title":"测评","instructions":"","questions":[],"coverage":[]}', "[]"))
    assessment_id = client.get("/assessments").json()["items"][0]["id"]
    headers = {"Authorization": f"Bearer {mentor['token']}"}
    assert client.post(f"/assessments/{assessment_id}/publish", headers=headers).status_code == 200
    assert client.post(f"/assessments/{assessment_id}/assign/S01", headers=headers).status_code == 200
    student_login = client.post("/auth/login", json={"role":"student", "username":"S01", "password":student["invite_code"]}).json()
    student_headers = {"Authorization": f"Bearer {student_login['token']}"}
    current = client.get("/students/S01/assessment", headers=student_headers)
    assert current.status_code == 200
    assert current.json()["assessment_id"] == assessment_id
