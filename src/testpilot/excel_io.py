from pathlib import Path
from datetime import datetime
from openpyxl import load_workbook
from .models import Resource, TestCase, Tester

def _read_rows(path: Path) -> list[dict[str, str]]:
    workbook = load_workbook(path, read_only=True, data_only=True)
    rows = list(workbook.active.iter_rows(values_only=True))
    if not rows:
        workbook.close()
        return []
    headers = [str(value or "").strip().lower() for value in rows[0]]
    aliases = {"网络类型":"network_type","安装介质":"installation_media","环境配置":"environment_state","镜像文件":"image_file","镜像版本":"image_version","镜像路径":"image_path","目标设备":"target_device","需要刷机":"flash_required","用例编号":"caswid","caseid":"caswid","标题":"summary","摘要":"summary","步骤":"steps","执行步骤":"steps",
               "前置条件":"precondition","预期结果":"expected_result","模块":"module","所属模块":"module","优先级":"priority",
               "执行日期":"execution_date","执行版本":"execution_version","难度":"difficulty"}
    headers = [aliases.get(h,h) for h in headers]
    workbook.close()
    return [{headers[i]: value.date().isoformat() if isinstance(value, datetime) else str(value if value is not None else "").strip() for i, value in enumerate(row) if i < len(headers)}
            for row in rows[1:] if any(value not in (None, "") for value in row)]

def _as_bool(value: str) -> bool:
    return str(value).strip().lower() in {"1", "true", "yes", "y", "是"}

def load_test_cases(path: str | Path) -> list[TestCase]:
    rows = _read_rows(Path(path))
    if not rows:
        return []
    missing = {"caswid", "summary"} - set(rows[0])
    if missing:
        raise ValueError(f"测试用例缺少必要字段: {', '.join(sorted(missing))}")
    cases = []
    for row in rows:
        if not row["caswid"] or not row["summary"]:
            raise ValueError("编号和标题不能为空")
        if not 1 <= int(row.get("difficulty") or 2) <= 5:
            raise ValueError(f"{row['caswid']} 难度应为 1 到 5")
        cases.append(TestCase(
            caswid=row["caswid"],
            summary=row["summary"],
            steps=row.get("steps", ""),
            module=row.get("module", ""),
            priority=row.get("priority", ""),
            precondition=row.get("precondition", ""),
            expected_result=row.get("expected_result", ""),
            execution_version=row.get("execution_version", ""),
            execution_date=row.get("execution_date", ""),
            difficulty=int(row.get("difficulty") or 2),
            required_resources=tuple(x.strip() for x in row.get("required_resources", "").split(",") if x.strip()),
            dependency_ids=tuple(x.strip() for x in row.get("dependency_ids", "").split(",") if x.strip()),
            network_type=row.get("network_type", "wired_server"),
            installation_media=row.get("installation_media", ""),
            flash_required=_as_bool(row.get("flash_required", "")),
            environment_state=row.get("environment_state", ""),
            image_version=row.get("image_version",""),image_file=row.get("image_file",""),image_path=row.get("image_path",""),
            task_type=row.get("task_type", "functional"),
            target_device=row.get("target_device", "")))
    return cases

def load_testers(path: str | Path) -> list[Tester]:
    rows = _read_rows(Path(path))
    return [Tester(row["tester_id"], row["name"],
                   frozenset(x.strip() for x in row.get("available_days", "").split(",") if x.strip()),
                   row.get("fixed_device", "")) for row in rows]

def load_resources(path: str | Path) -> list[Resource]:
    rows = _read_rows(Path(path))
    resources = []
    for row in rows:
        resources.append(Resource(
            resource_id=row["resource_id"],
            name=row.get("name", row["resource_id"]),
            quantity=int(row.get("quantity") or 1),
            shared=_as_bool(row.get("shared", "true")),
            allocation_mode=row.get("allocation_mode", "parallel")))
    return resources
