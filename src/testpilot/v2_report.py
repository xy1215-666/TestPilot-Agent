from openpyxl import Workbook


def release_summary(connection, release_id: int) -> dict:
    total = connection.execute(
        "SELECT COUNT(*) FROM assignments WHERE release_id=?", (release_id,)
    ).fetchone()[0]
    completed = connection.execute(
        """SELECT COUNT(DISTINCT a.id) FROM assignments a JOIN execution_results e ON e.assignment_id=a.id
        WHERE a.release_id=? AND e.completed=1""",
        (release_id,),
    ).fetchone()[0]
    bugs = connection.execute(
        """SELECT COUNT(*) FROM execution_results e JOIN assignments a ON a.id=e.assignment_id
        WHERE a.release_id=? AND e.bug_id<>'' AND e.bug_id IS NOT NULL""",
        (release_id,),
    ).fetchone()[0]
    people = connection.execute(
        """SELECT t.tester_id,t.name,COUNT(a.id) assigned,
        SUM(CASE WHEN a.status='completed' THEN 1 ELSE 0 END) completed
        FROM assignments a JOIN testers t ON t.id=a.tester_id WHERE a.release_id=? GROUP BY t.id""",
        (release_id,),
    ).fetchall()
    return {
        "release_id": release_id,
        "total": total,
        "completed": completed,
        "remaining": total - completed,
        "bug_count": bugs,
        "completion_rate": completed / total if total else 0,
        "people": [dict(row) for row in people],
    }


def export_release(connection, release_id: int, path: str) -> None:
    from .services.retrospective import overview
    from .db_service import fetch_cases
    from openpyxl.styles import Font, PatternFill, Alignment
    from openpyxl.utils import get_column_letter
    from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
    from fastapi import HTTPException

    report = overview(connection, release_id)
    if (
        not report["assigned"]
        or report["missing"]
        or report["duplicates"]
        or report["extra"]
    ):
        raise HTTPException(409, "请先审核并完整发布分配方案")
    book = Workbook()
    sheet = book.active
    sheet.title = "execution"
    sheet.append(
        [
            "caswid",
            "summary",
            "tester_id",
            "tester_name",
            "module",
            "status",
            "version",
            "device",
            "result",
            "comment",
            "bug_id",
            "steps",
            "execution_date",
            "precondition",
            "expected_result",
            "priority",
            "reason",
        ]
    )
    by_code = {c.caswid: c for c in fetch_cases(connection, release_id)}

    def append(ws, values):
        ws.append(
            [
                ILLEGAL_CHARACTERS_RE.sub("", v) if isinstance(v, str) else v
                for v in values
            ]
        )
        for cell in ws[ws.max_row]:
            if cell.data_type == "f":
                cell.data_type = "s"

    rows = connection.execute(
        """SELECT c.caswid,c.summary,t.tester_id,t.name,c.module,a.status,r.version||'-'||r.release_name version,
        a.execution_device,e.result,e.comment,e.bug_id,e.execution_date,a.reason FROM assignments a JOIN assignment_cases c ON c.assignment_id=a.id
        JOIN testers t ON t.id=a.tester_id JOIN releases r ON r.id=a.release_id
        LEFT JOIN execution_results e ON e.id=(SELECT MAX(id) FROM execution_results WHERE assignment_id=a.id) WHERE a.release_id=? ORDER BY a.id""",
        (release_id,),
    )
    for row in rows:
        c = by_code[row[0]]
        append(
            sheet,
            [
                *list(row)[:11],
                c.steps,
                row[11],
                c.precondition,
                c.expected_result,
                c.priority,
                row[12],
            ],
        )
    summary = book.create_sheet("summary")
    summary.append(["metric", "value"])
    stats = release_summary(connection, release_id)
    for key in ("total", "completed", "remaining", "bug_count", "completion_rate"):
        summary.append([key, stats[key]])
    append(summary, ["交付检查", "、".join(report["blockers"]) or "通过"])
    if report["archive"]:
        append(summary, ["快照时间", report["archive"]["date"]])
        append(summary, ["交付说明", report["archive"]["snapshot"]["note"]])
    for label, fields, records in [
        (
            "学生进度",
            ["tid", "name", "assigned", "completed", "pending", "profile_id", "status"],
            report["people"],
        ),
        (
            "反馈处理",
            ["caswid", "tester_id", "reason", "status", "response"],
            report["feedback"],
        ),
        ("审核记录", ["date", "actor", "note"], report["timeline"]),
    ]:
        ws = book.create_sheet(label)
        ws.append(fields)
        for item in records:
            append(ws, [item[k] for k in fields])
    for ws in book:
        ws.freeze_panes = "B2"
        ws.auto_filter.ref = ws.dimensions
        for i, col in enumerate(ws.columns, 1):
            ws.column_dimensions[get_column_letter(i)].width = min(
                55, max(16, max(len(str(cell.value or "")) for cell in col) * 1.5 + 3)
            )
            for cell in col:
                cell.alignment = Alignment(vertical="top", wrap_text=True)
            col[0].font = Font(bold=True, color="FFFFFF")
            col[0].fill = PatternFill("solid", fgColor="254B80")
        ws.row_dimensions[1].height = 24
    book.save(path)
