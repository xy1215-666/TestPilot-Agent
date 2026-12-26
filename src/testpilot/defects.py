from .core.storage import data_root
"""缺陷引用实际执行记录，步骤来自对应版本快照。附件按任务展示。"""

import json
import re
from pathlib import Path
from fastapi import HTTPException
from .db import session


def evidence_path(database, row):
    path = Path(row["content"]).resolve()
    root = (data_root(database) / "evidence").resolve()
    expected = (root / str(row["release_id"]) / row["caswid"]).resolve()
    if (
        not expected.is_relative_to(root)
        or path.parent != expected
        or not path.is_file()
    ):
        return None
    return path


def describe_file(database, row):
    path = evidence_path(database, row)
    filename = re.sub(r"^[0-9a-f]{32}-", "", Path(row["content"]).name)
    ext = Path(filename).suffix.lower()
    info = dict(
        id=row["id"], name=filename, available=bool(path), size=None, kind="附件"
    )
    if ext in {".log", ".txt", ".trace", ".json", ".out"}:
        info["kind"] = "日志 / 文本"
    if ext in {".iso", ".img", ".wim", ".dd", ".elux", ".vhd", ".vhdx"}:
        info["kind"] = "镜像"
    if path:
        info["size"] = path.stat().st_size
        if info["kind"] == "日志 / 文本":
            with path.open("rb") as stream:
                info["preview"] = stream.read(16384).decode("utf-8", errors="replace")
    return info


def register(app, database):
    @app.get("/releases/{rid}/bugs/{result_id}")
    def bug_detail(rid: int, result_id: int):
        with session(database) as db:
            db.execute("BEGIN")
            hit = db.execute(
                """SELECT e.id,e.assignment_id,e.result,e.comment,e.bug_id,e.execution_date,
                r.version,r.release_name,c.caswid,c.summary,c.module,a.difficulty,
                COALESCE(o.tester_id,t.tester_id) tester_id,COALESCE(u.name,t.name) name,
                COALESCE(NULLIF(x.device,''),a.execution_device) device,a.environment_status,
                x.config,x.image_file,x.image_version,x.image_path,x.log_text,s.payload
                FROM execution_results e JOIN assignments a ON a.id=e.assignment_id
                JOIN releases r ON r.id=a.release_id JOIN assignment_cases c ON c.assignment_id=a.id
                JOIN testers t ON t.id=a.tester_id LEFT JOIN execution_owners o ON o.result_id=e.id
                LEFT JOIN testers u ON u.tester_id=o.tester_id
                LEFT JOIN release_cases s ON s.case_id=a.case_id AND s.release_id=r.id
                LEFT JOIN execution_context x ON x.result_id=e.id
                WHERE e.id=? AND r.id=? AND COALESCE(e.bug_id,'')<>''""",
                (result_id, rid),
            ).fetchone()
            if not hit:
                raise HTTPException(404, "该版本下不存在此缺陷记录")
            data = dict(hit)
            data["case"] = json.loads(data.pop("payload") or "{}")
            data["attachments"] = []
            for row in db.execute(
                """SELECT *,? release_id,? caswid FROM execution_evidence
                WHERE assignment_id=? ORDER BY id DESC""",
                (rid, data["caswid"], data["assignment_id"]),
            ):
                item = dict(created_by=row["created_by"], created_at=row["created_at"])
                if row["evidence_type"] == "file":
                    item.update(describe_file(database, row))
                else:
                    item.update(kind=row["evidence_type"], text=row["content"])
                data["attachments"].append(item)
            return data
