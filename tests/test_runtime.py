from testpilot.runtime_config import model_status
from testpilot.db import connect, initialize_database
from testpilot.audit_service import list_logs, record


def test_offline_model_status(monkeypatch):
    monkeypatch.delenv("TESTPILOT_PROVIDER", raising=False)
    assert model_status().configured is False
    assert model_status().provider == "offline"


def test_audit_log_roundtrip(tmp_path):
    db = tmp_path / "audit.db"
    initialize_database(db)
    with connect(db) as connection:
        record(connection, "profile_review", "mentor", "T01", {"decision": "approved"})
        assert list_logs(connection)[0]["details"]["decision"] == "approved"
