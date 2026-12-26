import json
from pathlib import Path
from fastapi.testclient import TestClient
from testpilot.api import create_app
from testpilot.db import connect

EXAM={
"title":"eLux实习生能力测评",
"instructions":"请结合测试场景作答。",
"coverage":["A01","A02","A03","A04","A05","A06"],
"questions":[
{"question_id":"Q1","question_type":"选择题","dimension":"A04","prompt":"服务器网线断开后首先确认什么？","options":["网络状态","随机刷机"],"expected_points":["确认网络状态"],"rubric":{"L1":"能选出网络状态","L2":"说明验证方法"},"source_case_ids":["DEMO-CWA-001"]},
{"question_id":"Q2","question_type":"场景分析题","dimension":"A03","prompt":"Citrix会话无法恢复如何排查？","options":[],"expected_points":["分层排查","记录证据"],"rubric":{"L1":"提出尝试","L2":"检查常见原因","L3":"设计对照"},"source_case_ids":["DEMO-CWA-001"]},
{"question_id":"Q3","question_type":"用例设计题","dimension":"A02","prompt":"为网络恢复设计补充用例。","options":[],"expected_points":["边界和异常"],"rubric":{"L1":"正常路径","L2":"覆盖异常"},"source_case_ids":["DEMO-CWA-001"]},
{"question_id":"Q4","question_type":"实操题","dimension":"A05","prompt":"在测试设备执行断网恢复并保留证据。","options":[],"expected_points":["按步骤执行","记录结果"],"rubric":{"Unknown":"尚未实操"},"source_case_ids":["DEMO-CWA-001"]},
{"question_id":"Q5","question_type":"场景分析题","dimension":"A01","prompt":"说明本用例的验证目标。","options":[],"expected_points":["理解预期结果"],"rubric":{"L2":"说明目标"},"source_case_ids":["DEMO-CWA-001"]},
{"question_id":"Q6","question_type":"用例设计题","dimension":"A06","prompt":"设计缺陷报告必填信息。","options":[],"expected_points":["复现步骤","环境和证据"],"rubric":{"L2":"完整描述"},"source_case_ids":["DEMO-CWA-001"]}
]}

def test_exam_validation_and_save(tmp_path):
    from testpilot.assessment import validate_exam
    from testpilot.assessment_service import save_assessment
    from testpilot.db import initialize_database
    exam=validate_exam(EXAM,{"DEMO-CWA-001"})
    db=tmp_path/"assessment.db"; initialize_database(db)
    with connect(db) as conn:
        result=save_assessment(conn,exam,"reference")
        assert result["questions"]==6
        assert conn.execute("SELECT COUNT(*) FROM assessments").fetchone()[0]==1

def test_exam_api_requires_model(tmp_path):
    client=TestClient(create_app(str(tmp_path/"api.db")))
    assert client.post("/assessments/generate").status_code==503

def test_get_saved_assessment(tmp_path):
    from testpilot.assessment import validate_exam
    from testpilot.assessment_service import save_assessment
    from testpilot.db import initialize_database
    db=tmp_path/"get.db"; initialize_database(db)
    with connect(db) as conn:
        exam=validate_exam(EXAM,{"DEMO-CWA-001"})
        saved=save_assessment(conn,exam,"reference")
    client=TestClient(create_app(str(db)))
    response=client.get(f"/assessments/{saved['id']}")
    assert response.status_code==200
    assert response.json()["assessment"]["title"]=="eLux实习生能力测评"
