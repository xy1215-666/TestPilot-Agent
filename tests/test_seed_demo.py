import os
from pathlib import Path
import runpy
import sys

from fastapi.testclient import TestClient
import uvicorn

from testpilot.auth_service import ensure_dev_accounts
from testpilot.db import import_cases, initialize_database, session
from testpilot.models import TestCase as Case


SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "seed_collab_demo.py"


def run_demo(monkeypatch, *args):
    monkeypatch.setattr(sys, "argv", [str(SCRIPT), *map(str, args)])
    monkeypatch.setattr(sys, "path", sys.path.copy())
    runpy.run_path(str(SCRIPT), run_name="__main__")


def test_seed_keeps_staging_and_reserves_blocked_tasks(monkeypatch, tmp_path):
    path = tmp_path / "demo.db"
    initialize_database(path)
    with session(path) as db:
        ensure_dev_accounts(db)
        import_cases(db, [Case("STAGED", "保留待导入用例")])

    run_demo(monkeypatch, path)
    run_demo(monkeypatch, path)
    with session(path) as db:
        assert db.execute("SELECT COUNT(*) FROM releases").fetchone()[0] == 1
        assert db.execute("SELECT COUNT(*) FROM current_cases").fetchone()[0] == 1
        assert db.execute("SELECT COUNT(*) FROM assignments").fetchone()[0] == 150
        assert db.execute("SELECT COUNT(DISTINCT case_id) FROM assignments").fetchone()[0] == 150
        blocked = db.execute(
            """SELECT DISTINCT t.tester_id FROM assignments a
            JOIN testers t ON t.id = a.tester_id
            JOIN execution_results e ON e.assignment_id = a.id
            WHERE a.status = 'in_progress' AND e.result = 'Blocked' AND e.completed = 0"""
        )
        assert {row[0] for row in blocked} == {"T01", "T02", "T03", "T04", "T05"}
        assert not db.execute("PRAGMA foreign_key_check").fetchall()


def test_serve_uses_disposable_authenticated_offline_database(monkeypatch, tmp_path):
    original = tmp_path / "original.db"
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("TESTPILOT_DB", str(original))
    monkeypatch.setenv("TESTPILOT_DATA", str(tmp_path))
    monkeypatch.setenv("TESTPILOT_DEV_MODE", "0")
    monkeypatch.setenv("TESTPILOT_AUTH_REQUIRED", "0")
    monkeypatch.setenv("TESTPILOT_PROVIDER", "local")
    directories = []

    def check_app(app, *, host, port):
        assert (host, port) == ("127.0.0.1", 8001)
        directory = Path(os.environ["TESTPILOT_DATA"])
        directories.append(directory)
        assert directory != tmp_path
        assert Path(os.environ["TESTPILOT_DB"]).parent == directory
        with TestClient(app) as client:
            assert client.get("/app/").is_success
            assert client.get("/releases").status_code == 401

            def login(role, username, password):
                response = client.post(
                    "/auth/login",
                    json=dict(role=role, username=username, password=password),
                )
                assert response.is_success
                return {"Authorization": "Bearer " + response.json()["token"]}

            mentor = login("mentor", "mentor", "TestPilot2026!")
            status = client.get("/system/model-status", headers=mentor).json()
            assert status["provider"] == "offline"
            review = client.get("/releases/1/review", headers=mentor).json()
            assert review["total"] == review["assigned"] == 150
            assert not review["missing"] and not review["duplicates"]
            student = login("student", "T01", "T01-2026-ABCD")
            tasks = client.get("/students/T01/assignments", headers=student).json()["items"]
            count = next(p["assigned"] for p in review["people"] if p["tid"] == "T01")
            assert len(tasks) == count > 0

    monkeypatch.setattr(uvicorn, "run", check_app)
    run_demo(monkeypatch, "--serve")
    assert len(directories) == 1 and not directories[0].exists()
    assert os.environ["TESTPILOT_DB"] == str(original)
    assert not original.exists()
