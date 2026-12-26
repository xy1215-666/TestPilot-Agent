from hashlib import sha256
import json
from fastapi import HTTPException
from ..core.inference import choose
from ..runtime_config import model_status
from ..db_service import fetch_cases
from ..offline import requirements
from ..assessment import DIMENSIONS

FIELDS = ("summary", "steps", "precondition", "expected_result", "module")
LABELS = dict(
    zip(
        DIMENSIONS,
        ["需求理解", "用例设计", "故障分析", "技术配置", "实际执行", "缺陷描述"],
    )
)


def fingerprint(case):
    data = {
        k: getattr(case, k)
        for k in (
            *FIELDS,
            "difficulty",
            "required_resources",
            "dependency_ids",
            "network_type",
            "installation_media",
            "flash_required",
            "task_type",
            "target_device",
            "priority",
            "environment_state",
            "image_version",
            "image_file",
            "image_path",
        )
    }
    return sha256(
        json.dumps(data, sort_keys=True, ensure_ascii=False).encode()
    ).hexdigest()


def get_case(db, rid, code):
    case = next((c for c in fetch_cases(db, rid) if c.caswid == code), None)
    if not case:
        raise HTTPException(404, "本版本没有该用例")
    return case


def current(db, rid):
    row = db.execute(
        "SELECT payload FROM release_requirements WHERE release_id=?", (rid,)
    ).fetchone()
    return json.loads(row[0]) if row else {}


def fallback(c):
    skills = requirements(c)
    return dict(
        **skills,
        source="规则",
        difficulty=c.difficulty,
        risk="需核对依赖用例" if c.dependency_ids else "待核对环境与预期",
        modules=[c.module],
        evidence_field="steps" if c.steps else "summary",
    )


def semantic(c):
    fields = {k: getattr(c, k)[:350] for k in FIELDS if getattr(c, k).strip()}
    if not fields:
        raise HTTPException(422, "用例缺少原文")
    out = choose(
        "分析瘦型机测试用例，core 选最关键能力，support 选辅助能力，difficulty 1最简单5最难，evidence 选最能支持判断的字段，risk 选需核查风险",
        dict(fields=fields, skills=LABELS),
        dict(
            core=list(DIMENSIONS),
            support=["无", *DIMENSIONS],
            difficulty=list("12345"),
            evidence=list(fields),
            risk=[
                "环境不一致",
                "数据丢失",
                "连接中断",
                "预期不明确",
                "设备兼容性",
                "未识别",
            ],
        ),
    )
    level = int(out["difficulty"])
    skills = [
        dict(
            skill=out["core"],
            kind="核心",
            minimum=["L1", "L2", "L2", "L3", "L4"][level - 1],
            reason=LABELS[out["core"]] + " · " + out["risk"],
        )
    ]
    if out["support"] not in ("无", out["core"]):
        skills.append(
            dict(skill=out["support"], kind="辅助", minimum="L1", reason="配合核心操作")
        )
    return dict(
        source="模型",
        model=model_status().model,
        difficulty=level,
        risk=out["risk"],
        modules=[c.module],
        requirements=skills,
        evidence_field=out["evidence"],
    )


def cached(db, c, ai):
    rows = db.execute(
        """SELECT id,payload,release_id FROM analysis_history WHERE fingerprint=? AND source IN ('带教','模型','规则')
    ORDER BY CASE source WHEN '带教' THEN 0 WHEN '模型' THEN 1 ELSE 2 END,id DESC""",
        (fingerprint(c),),
    )
    for row in rows:
        x = json.loads(row[1])
        if ai and x["source"] == "规则":
            continue
        if ai and x["source"] == "模型" and x.get("model") != model_status().model:
            continue
        return dict(
            x,
            origin=x.get("origin", row[0]),
            origin_release=x.get("origin_release", row[2]),
        )
    return None


def record(db, rid, c, x, actor, items):
    old = items.get(c.caswid, {})
    if x.get("origin") and x["origin"] in [old.get("revision"), old.get("origin")]:
        return old
    fp = fingerprint(c)
    field = x["evidence_field"]
    modules = list(
        dict.fromkeys(
            [
                c.module,
                *x.get("modules", []),
                *(
                    a.module
                    for a in (fetch_cases(db, rid) if c.dependency_ids else ())
                    if a.caswid in c.dependency_ids
                ),
            ]
        )
    )
    gaps = [
        label
        for k, label in [("steps", "步骤"), ("expected_result", "预期结果")]
        if not getattr(c, k).strip()
    ]
    if x["source"] == "模型" and (
        x["risk"] == "未识别" or abs(x["difficulty"] - c.difficulty) >= 2
    ):
        gaps.append("可靠风险或难度依据")
    x = dict(
        x,
        caswid=c.caswid,
        fingerprint=fp,
        modules=[m for m in modules if m],
        precondition=c.precondition,
        evidence=getattr(c, field)[:350],
        review="已复核"
        if x["source"] == "带教"
        else ("信息不足 · 缺" + "、".join(gaps) if gaps else "待带教复核"),
    )
    rev = db.execute(
        "INSERT INTO analysis_history(release_id,caswid,fingerprint,source,actor,payload) VALUES(?,?,?,?,?,?)",
        (rid, c.caswid, fp, x["source"], actor, json.dumps(x, ensure_ascii=False)),
    ).lastrowid
    items[c.caswid] = dict(x, revision=rev)
    return items[c.caswid]


def save(db, rid, items):
    for case in fetch_cases(db, rid):
        if case.caswid not in items:
            record(
                db,
                rid,
                case,
                cached(db, case, False) or fallback(case),
                "自动补全",
                items,
            )
    db.execute(
        "INSERT INTO release_requirements VALUES(?,?) ON CONFLICT(release_id) DO UPDATE SET payload=excluded.payload",
        (rid, json.dumps(items, ensure_ascii=False)),
    )


def batch(db, rid, actor):
    db.execute("BEGIN IMMEDIATE")
    cases = fetch_cases(db, rid)
    if not cases:
        raise HTTPException(422, "请先导入用例并创建版本")
    items = current(db, rid)
    for c in cases:
        record(db, rid, c, cached(db, c, False) or fallback(c), actor, items)
    save(db, rid, items)
    return {"items": list(items.values())}


def review(db, rid, code, edit, actor):
    db.execute("BEGIN IMMEDIATE")
    c = get_case(db, rid, code)
    items = current(db, rid)
    if items.get(code, {}).get("revision", 0) != edit.revision:
        raise HTTPException(409, "分析已更新，请刷新后复核")
    if (
        not getattr(c, edit.evidence_field).strip()
        or not any(r.kind == "核心" for r in edit.requirements)
        or len({r.skill for r in edit.requirements}) != len(edit.requirements)
    ):
        raise HTTPException(422, "请选择非空依据，至少一项核心能力且维度不能重复")
    x = edit.model_dump(exclude={"revision"})
    for r in x["requirements"]:
        r["reason"] = edit.note
    result = record(db, rid, c, dict(x, source="带教"), actor, items)
    save(db, rid, items)
    return result
