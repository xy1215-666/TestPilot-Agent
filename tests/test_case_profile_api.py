from pathlib import Path
import json
from fastapi.testclient import TestClient
from testpilot.api import create_app
from testpilot.case_analysis import validate
from testpilot.db import connect


def test_case_profile_endpoint_persists_reference(tmp_path):
    db=tmp_path/"profile.db"
    app=create_app(str(db))
    data=json.loads(Path("data/citrix_reconnect.json").read_text(encoding="utf8"))
    app.state.case_profile_example=data["example_output"]
    client=TestClient(app)
    body={**data["case"],"source":"reference"}
    response=client.post("/case-profiles/analyze",json=body)
    assert response.status_code==200
    assert response.json()["profile"]["caswid"]=="DEMO-CWA-001"
    assert client.get("/case-profiles/DEMO-CWA-001").status_code==200
    with connect(db) as connection:
        assert connection.execute("SELECT COUNT(*) FROM case_profiles").fetchone()[0]==1
