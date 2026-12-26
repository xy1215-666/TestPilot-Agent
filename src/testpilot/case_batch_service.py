import hashlib
import json
from .case_analysis import CaseInput, analyze
from .db import connect

def case_hash(case: dict) -> str:
    payload = CaseInput.model_validate(case).model_dump(exclude_none=True)
    return hashlib.sha256(json.dumps(payload,ensure_ascii=False,sort_keys=True).encode()).hexdigest()

def find_cached(connection, caswid, digest):
    row=connection.execute("SELECT id,caswid,profile_json,source,created_at FROM case_profiles WHERE caswid=? AND input_hash=? ORDER BY id DESC LIMIT 1",(caswid,digest)).fetchone()
    if not row: return None
    return {"id":row["id"],"caswid":row["caswid"],"profile":json.loads(row["profile_json"]),"source":row["source"],"created_at":row["created_at"],"reused":True}

def save_batch_profile(connection, profile, digest, source):
    row=connection.execute("INSERT INTO case_profiles(caswid,profile_json,source,input_hash) VALUES(?,?,?,?)",(profile.caswid,profile.model_dump_json(),source,digest))
    return {"id":row.lastrowid,"caswid":profile.caswid,"profile":profile.model_dump(mode="json"),"source":source,"reused":False}

def analyze_batch(connection, model, cases, source="ai"):
    results=[]; reused=0; analyzed=0
    for raw in cases:
        case=CaseInput.model_validate(raw).model_dump(exclude_none=True)
        digest=case_hash(case)
        cached=find_cached(connection,case["caswid"],digest)
        if cached:
            results.append(cached); reused+=1; continue
        if model is None: raise ValueError("未配置模型，无法分析新用例")
        profile=analyze(model,case)
        results.append(save_batch_profile(connection,profile,digest,source)); analyzed+=1
    return {"total":len(results),"analyzed":analyzed,"reused":reused,"profiles":results}
