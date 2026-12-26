import json
from fastapi.testclient import TestClient

from testpilot.api import create_app
from testpilot.assessment import validate_exam
from testpilot.assessment_service import save_assessment
from testpilot.assessment_grading import Submission, grade_submission
from testpilot.db import connect, initialize_database
from test_assessment import EXAM


class FakeReply:
    def __init__(self, value):
        self.text = json.dumps(value, ensure_ascii=False)


class FakeModel:
    def __init__(self, value):
        self.value = value

    def bind(self, **kwargs):
        return self

    def invoke(self, messages):
        return FakeReply(self.value)


def make_grade():
    questions = []
    for question in EXAM["questions"]:
        questions.append({"question_id": question["question_id"], "level": "L2", "score": 70,
                          "evidence": ["考生回答中的证据"], "feedback": "能说明基本做法"})
    return {"tester_id": "T01", "assessment_id": 1, "question_grades": questions,
            "dimensions": [{"dimension": f"A0{i}", "level": "L2", "score": 70,
                            "evidence": ["考生回答中的证据"], "rationale": "有基本证据"} for i in range(1, 7)],
            "overall_notes": "基础能力达到入门水平", "needs_review": True}


def test_submission_and_grading_persist_profile(tmp_path):
    db = tmp_path / "grading.db"
    initialize_database(db)
    with connect(db) as conn:
        save_assessment(conn, validate_exam(EXAM, {"DEMO-CWA-001"}), "reference")
        submission = Submission(assessment_id=1, tester_id="T01", answers=[
            {"question_id": q["question_id"], "answer": "考生回答中的证据"} for q in EXAM["questions"]
        ])
        from testpilot.grading_service import save_submission, grade_and_save
        save_submission(conn, submission)
        result = grade_and_save(conn, FakeModel(make_grade()), 1, "T01")
        assert result["status"] == "pending_review"
        assert result["profile"]["dimensions"][0]["dimension"] == "A01"
        assert conn.execute("SELECT COUNT(*) FROM tester_profiles").fetchone()[0] == 1


def test_grade_api_requires_model(tmp_path):
    client = TestClient(create_app(str(tmp_path / "api.db")))
    assert client.post("/assessments/1/grade/T01").status_code == 503


def test_grade_rejects_missing_question():
    submission = Submission(assessment_id=1, tester_id="T01", answers=[
        {"question_id": "Q1", "answer": "答案"}
    ])
    try:
        grade_submission(FakeModel(make_grade()), EXAM, submission)
    except ValueError as error:
        assert "题目集合" in str(error)
    else:
        raise AssertionError("缺题答卷应被拒绝")
