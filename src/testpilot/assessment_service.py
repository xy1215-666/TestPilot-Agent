import json
from .assessment import Assessment, generate_exam
from .db import connect

def latest_profiles(connection):
    rows=connection.execute("""SELECT p.profile_json FROM case_profiles p
        JOIN (SELECT caswid,MAX(id) id FROM case_profiles GROUP BY caswid) latest
        ON latest.id=p.id ORDER BY p.caswid""").fetchall()
    return [json.loads(row["profile_json"]) for row in rows]

def save_assessment(connection, assessment: Assessment, source: str = "ai") -> dict:
    case_ids=sorted({case_id for q in assessment.questions for case_id in q.source_case_ids})
    row=connection.execute("INSERT INTO assessments(title,assessment_json,source_case_ids,status) VALUES(?,?,?,'draft')",
                           (assessment.title,assessment.model_dump_json(),json.dumps(case_ids,ensure_ascii=False)))
    return {"id":row.lastrowid,"title":assessment.title,"status":"draft","questions":len(assessment.questions),"source":source}

def generate_and_save_assessment(connection, model):
    profiles=latest_profiles(connection)
    exam=generate_exam(model,profiles)
    return save_assessment(connection,exam,"ai")
