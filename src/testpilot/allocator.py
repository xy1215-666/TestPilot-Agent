from collections import defaultdict, deque
from .models import Assignment, AssignmentResult, TestCase, Tester
class BaselineAllocator:
    def __init__(self, testers: list[Tester], workday: str = "all", resources: dict[str, int | None] | None = None):
        self.testers, self.workday, self.resources = testers, workday, resources or {}
    def _ordered_cases(self, cases, result):
        by_id = {case.caswid: case for case in cases}
        indegree = {case.caswid: 0 for case in cases}
        children = defaultdict(list)
        for case in cases:
            for dep in case.dependency_ids:
                if dep in by_id:
                    indegree[case.caswid] += 1
                    children[dep].append(case.caswid)
        queue = deque(case.caswid for case in cases if indegree[case.caswid] == 0)
        ordered = []
        while queue:
            node = queue.popleft()
            ordered.append(node)
            for child in children[node]:
                indegree[child] -= 1
                if indegree[child] == 0:
                    queue.append(child)
        if len(ordered) != len(cases):
            result.warnings.append("存在循环依赖，无法自动生成完整执行顺序，保留原始顺序")
            return cases
        return [by_id[case_id] for case_id in ordered]
    def _validate_dependencies(self, cases, result):
        ids = {case.caswid for case in cases}
        for case in cases:
            for dep in case.dependency_ids:
                if dep not in ids:
                    result.warnings.append(f"用例{case.caswid}依赖的用例不存在: {dep}")
    def eligible(self, case, day):
        return [t for t in self.testers if t.hours_on(day) > 0
                and (not case.target_device or t.fixed_device == case.target_device)]

    def plan(self, cases, result):
        return {}

    def allocate(self, cases):
        result = AssignmentResult()
        unique = {}
        for case in cases:
            if case.caswid in unique:
                result.warnings.append(f"重复用例已跳过 {case.caswid}")
            else:
                unique[case.caswid] = case
        cases = list(unique.values())
        self._validate_dependencies(cases, result)
        cases = self._ordered_cases(cases, result)
        plan = self.plan(cases, result)
        loads, modules, resource_users = defaultdict(int), defaultdict(set), defaultdict(set)
        prepared_versions = {}
        for case in cases:
            day = case.execution_date or self.workday
            eligible = self.eligible(case, day)
            if case.caswid in plan:
                eligible = [t for t in eligible if t.tester_id == plan[case.caswid]]
            if not eligible:
                result.unassigned.append((case.caswid, "没有可用测试人员"))
                continue
            # 比较分配后的当日积分 / 可用小时，积分仅表示相对负载。
            selected = min(eligible, key=lambda t: (
                (loads[day, t.tester_id] + case.difficulty) / t.hours_on(day),
                case.module in modules[t.tester_id], t.tester_id,
            ))
            device = selected.fixed_device or selected.tester_id
            previous = loads[day, selected.tester_id]
            loads[day, selected.tester_id] += case.difficulty
            modules[selected.tester_id].add(case.module)
            status = "未指定版本"
            if case.execution_version:
                status = f"待确认: {case.execution_version}"
            if not case.flash_required and case.execution_version:
                if prepared_versions.get(device) != case.execution_version:
                    result.warnings.append(f"设备{device}尚未确认刷入版本{case.execution_version}，用例{case.caswid}可能无法执行")
                else:
                    status = f"已准备: {case.execution_version}"
            if case.flash_required and case.execution_version:
                prepared_versions[device] = case.execution_version
                status = f"刷机后准备: {case.execution_version}"
            if case.flash_required and not case.installation_media:
                result.warnings.append(f"用例{case.caswid}需要刷机，但没有填写 installation_media")
            if case.network_type != "wired_server":
                result.warnings.append(f"用例{case.caswid}的网络类型为{case.network_type}，当前业务基线按服务器有线网络处理")
            required = set(case.required_resources)
            if case.flash_required:
                required.add(case.installation_media or "installation_media")
            for resource in required:
                resource_users[resource].add(selected.tester_id)
            reason = f"选择{selected.name}，当天可用{selected.hours_on(day):g}小时，分配前当日工作量为{previous}分，本用例难度为{case.difficulty}分"
            if case.caswid in plan:
                reason += f"，CP-SAT 按工时均衡积分，模块技能 {selected.skills.get(case.module, '未知')}"
            result.assignments.append(Assignment(case.caswid, selected.tester_id, selected.name, reason, case.execution_version, case.execution_date, device, status, case.module, case.difficulty))
        for resource, users in resource_users.items():
            capacity = self.resources.get(resource, 1)
            if capacity is not None and len(users) > capacity:
                result.warnings.append(f"共享资源{resource}可能冲突：涉及{len(users)}人，但可用数量为{capacity}，涉及人员: {', '.join(sorted(users))}")
        return result


