from pathlib import Path
from collections import defaultdict
from openpyxl import Workbook
from .models import AssignmentResult

def export_assignments(result: AssignmentResult, path: str | Path) -> None:
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "assignments"
    sheet.append(["caswid", "tester_id", "tester_name", "module", "reason",
                  "execution_version", "execution_date", "execution_device",
                  "environment_status", "difficulty"])

    counts = defaultdict(int)
    points = defaultdict(int)
    modules_by_tester = defaultdict(set)
    module_counts = defaultdict(int)

    for item in result.assignments:
        sheet.append([item.caswid, item.tester_id, item.tester_name, item.module,
                      item.reason, item.execution_version, item.execution_date,
                      item.execution_device, item.environment_status, item.difficulty])
        counts[item.tester_id] += 1
        points[item.tester_id] += item.difficulty
        if item.module:
            modules_by_tester[item.tester_id].add(item.module)
            module_counts[(item.tester_id, item.module)] += 1

    if result.unassigned:
        sheet = workbook.create_sheet("unassigned")
        sheet.append(["caswid", "reason"])
        for caswid, reason in result.unassigned:
            sheet.append([caswid, reason])

    if result.warnings:
        sheet = workbook.create_sheet("warnings")
        sheet.append(["warning"])
        for warning in result.warnings:
            sheet.append([warning])

    summary = workbook.create_sheet("summary")
    summary.append(["tester_id", "assigned_case_count", "difficulty_points",
                    "module_count", "modules"])
    for tester_id in sorted(counts):
        summary.append([tester_id, counts[tester_id], points[tester_id],
                        len(modules_by_tester[tester_id]),
                        ", ".join(sorted(modules_by_tester[tester_id]))])

    coverage = workbook.create_sheet("module_coverage")
    coverage.append(["tester_id", "module", "case_count"])
    for (tester_id, module), count in sorted(module_counts.items()):
        coverage.append([tester_id, module, count])

    workbook.save(path)
