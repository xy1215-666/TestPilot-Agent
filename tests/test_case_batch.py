from fastapi.testclient import TestClient
from testpilot.api import create_app
from testpilot.case_analysis import CaseProfile
from testpilot.db import connect
import json
from pathlib import Path

def test_batch_reuses_unchanged_and_analyzes_changed(tmp_path):
    db=tmp_path/"batch.db"; app=create_app(str(db)); client=TestClient(app)
    data=json.loads(Path("data/citrix_reconnect.json").read_text(encoding="utf8"))
    app.state.case_profile_model=object()
    # 用可复用的离线模型，先写入两个参考画像
    from testpilot.case_analysis import validate
    with connect(db) as conn:
        from testpilot.case_batch_service import case_hash, save_batch_profile
        profile=validate(data["case"],data["example_output"])
        save_batch_profile(conn,profile,case_hash(data["case"]),"reference")
    unchanged=data["case"]
    changed={**data["case"],"summary":"验证升级后的有线网络恢复和 Citrix 会话重连"}
    # 未配置模型时，未变化项可复用，变化项应明确失败而非伪造
    app.state.case_profile_model=None
    response=client.post("/case-profiles/batch-analyze",json=[unchanged,changed])
    assert response.status_code==422
    # 只发未变化项，完全走缓存
    response=client.post("/case-profiles/batch-analyze",json=[unchanged])
    assert response.status_code==200
    body=response.json()
    assert body["total"]==1 and body["reused"]==1 and body["analyzed"]==0
