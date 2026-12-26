import json
from .assessment_grading import GradingResult, Submission, grade_submission


def get_assessment(connection, assessment_id: int) -> dict | None:
    row = connection.execute("SELECT assessment_json FROM assessments WHERE id=?", (assessment_id,)).fetchone()
    return json.loads(row["assessment_json"]) if row else None


def save_submission(connection, submission: Submission) -> dict:
    if not get_assessment(connection, submission.assessment_id):
        raise ValueError("试卷不存在")
    exam = get_assessment(connection, submission.assessment_id)
    expected = {q["question_id"] for q in exam["questions"]}
    actual = {a.question_id for a in submission.answers}
    if actual != expected or len(submission.answers)!=len(expected):
        raise ValueError("答卷必须恰好回答试卷中的所有题目")
    row = connection.execute(
        "INSERT INTO assessment_submissions(assessment_id,tester_id,submission_json,status) VALUES(?,?,?,'submitted')",
        (submission.assessment_id, submission.tester_id, submission.model_dump_json()),
    )
    return {"id": row.lastrowid, "assessment_id": submission.assessment_id, "tester_id": submission.tester_id, "status": "submitted"}


def latest_submission(connection, assessment_id: int, tester_id: str) -> Submission | None:
    row = connection.execute(
        "SELECT submission_json FROM assessment_submissions WHERE assessment_id=? AND tester_id=? ORDER BY id DESC LIMIT 1",
        (assessment_id, tester_id),
    ).fetchone()
    return Submission.model_validate(json.loads(row["submission_json"])) if row else None


def save_grading(connection, result: GradingResult, source: str = "ai") -> dict:
    row = connection.execute(
        "INSERT INTO assessment_gradings(assessment_id,tester_id,grading_json,status,source) VALUES(?,?,?,'pending_review',?)",
        (result.assessment_id, result.tester_id, result.model_dump_json(), source),
    )
    profile = {
        "tester_id": result.tester_id,
        "assessment_id": result.assessment_id,
        "dimensions": [d.model_dump(mode="json") for d in result.dimensions],
        "evidence": [e for d in result.dimensions for e in d.evidence],
        "status": "pending_review",
    }
    connection.execute(
        "INSERT INTO tester_profiles(tester_id,profile_json,source,status) VALUES(?,?,?,?)",
        (result.tester_id, json.dumps(profile, ensure_ascii=False), source, "pending_review"),
    )
    return {"id": row.lastrowid, "tester_id": result.tester_id, "assessment_id": result.assessment_id, "status": "pending_review", "profile": profile}


def grade_and_save(connection, model, assessment_id: int, tester_id: str) -> dict:
    exam = get_assessment(connection, assessment_id)
    submission = latest_submission(connection, assessment_id, tester_id)
    if not exam:
        raise ValueError("试卷不存在")
    if not submission:
        raise ValueError("尚未找到该实习生的答卷")
    result = grade_submission(model, exam, submission)
    return save_grading(connection, result)
