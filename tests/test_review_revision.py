import json

from fastapi.testclient import TestClient

from testpilot.api import create_app
from testpilot.assessment import DIMENSIONS
from testpilot.db import session


def test_stale_tabs_cannot_undo_review_of_same_profile(tmp_path, monkeypatch):
    monkeypatch.setenv("TESTPILOT_AUTH_REQUIRED", "0")
    db = tmp_path / "review.db"
    client = TestClient(create_app(str(db)))
    with session(db) as conn:
        profile = {
            "dimensions": [
                {"dimension": skill, "level": "L2", "evidence": ["示例"]}
                for skill in DIMENSIONS
            ]
        }
        conn.execute(
            "INSERT INTO tester_profiles(tester_id, profile_json) VALUES(?, ?)",
            ("T01", json.dumps(profile)),
        )
    url = "/tester-profiles/T01"
    first = client.get(url).json()
    token = dict(profile_id=first["id"], review_revision=0)
    accept = {**token, "levels": dict.fromkeys(DIMENSIONS, "L2")}
    decline = {**token, "reviewer": "mentor", "decision": "rejected"}
    assert client.post("/offline/review/T01", json=accept).status_code == 200
    assert client.post(url + "/review", json=decline).status_code == 409
    refreshed = client.get(url).json()
    assert refreshed["id"] == first["id"]
    assert refreshed["status"] == "approved"
    assert first["review_revision"] == 0 < refreshed["review_revision"]
    decline["review_revision"] = refreshed["review_revision"]
    assert client.post(url + "/review", json=decline).status_code == 200
    assert client.post("/offline/review/T01", json=accept).status_code == 409
    assert client.get(url).json()["status"] == "rejected"
    with session(db) as conn:
        assert conn.execute("SELECT count(*) FROM profile_reviews").fetchone()[0] == 2
