import sqlite3

from fastapi.testclient import TestClient
from evaluation.api import create_app


def test_standalone_evaluation(tmp_path):
    path = tmp_path / "experiments.sqlite3"
    with TestClient(create_app(path)) as client:
        assert client.get("/releases").status_code == 404
        body = {
            "name": "trial",
            "cases": [{"caswid": "C1", "expected_tester_id": "T1"}],
            "assignments": [{"caswid": "C1", "tester_id": "T2"}],
        }
        baseline = client.post("/benchmarks/run", json=body).json()
        assert baseline["accuracy"] == 0
        advice = client.get(f"/benchmarks/{baseline['id']}/improve").json()
        assert advice["requires_human_review"]
        body["assignments"][0]["tester_id"] = "T1"
        candidate = client.post("/benchmarks/run", json=body).json()
        comparison = client.post("/benchmarks/compare", json={
            "name": "v2", "baseline": baseline, "candidate": candidate,
        }).json()
        assert comparison["regression_gate"] == "pass"
    with TestClient(create_app(path)) as client:
        assert len(client.get("/benchmarks").json()) == 2
        assert client.get("/benchmarks/experiments").json()[0]["id"] == comparison["id"]
    with sqlite3.connect(path) as db:
        tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert tables == {"benchmark_runs", "benchmark_experiments", "sqlite_sequence"}
