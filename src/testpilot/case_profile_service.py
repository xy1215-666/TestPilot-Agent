from .case_analysis import CaseInput, CaseProfile, analyze
from .db import connect
import json

def save_profile(connection, profile: CaseProfile, source: str = "ai") -> int:
    row = connection.execute("INSERT INTO case_profiles(caswid,profile_json,source) VALUES(?,?,?)",
                             (profile.caswid, profile.model_dump_json(), source))
    return row.lastrowid

def latest_profile(connection, caswid: str):
    row = connection.execute("SELECT id,caswid,profile_json,source,created_at FROM case_profiles WHERE caswid=? ORDER BY id DESC LIMIT 1", (caswid,)).fetchone()
    if not row: return None
    return {"id":row["id"],"caswid":row["caswid"],"profile":json.loads(row["profile_json"]),"source":row["source"],"created_at":row["created_at"]}

def analyze_and_save(connection, model, case: dict, source: str = "ai") -> dict:
    profile=analyze(model,CaseInput.model_validate(case).model_dump(exclude_none=True))
    return {"id":save_profile(connection,profile,source),"profile":profile.model_dump(mode="json"),"source":source}
