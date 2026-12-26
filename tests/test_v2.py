from testpilot.db import connect, initialize_database
from testpilot.v2_service import profile_history, review_profile


def test_profile_review_and_history(tmp_path):
    db = tmp_path / "v2.db"
    initialize_database(db)
    with connect(db) as conn:
        conn.execute("INSERT INTO tester_profiles(tester_id,profile_json) VALUES(?,?)", ("T01", '{"tester_id":"T01"}'))
        result = review_profile(conn, "T01", "mentor", "approved", "证据充分")
        assert result["decision"] == "approved"
        assert profile_history(conn, "T01")[0]["reviewer"] == "mentor"
        assert conn.execute("SELECT status FROM tester_profiles WHERE tester_id='T01'").fetchone()[0] == "approved"
