"""按天规划。每个布尔变量表示某条用例是否交给某个人。"""
from collections import defaultdict
from ortools.sat.python import cp_model
from .allocator import BaselineAllocator


class OptimizedAllocator(BaselineAllocator):
    def __init__(self, *args, history=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.history = history or {}

    def plan(self, cases, result):
        days = defaultdict(list)
        for case in cases:
            days[case.execution_date or self.workday].append(case)
        plan = {}
        for day, tasks in days.items():
            plan.update(self.solve_day(day, tasks, result))
        return plan

    def solve_day(self, day, tasks, result):
        model = cp_model.CpModel()
        people = [t for t in self.testers if t.hours_on(day) > 0]
        minutes = {t.tester_id: max(1, round(t.hours_on(day)*60)) for t in people}
        capacity = sum(minutes.values())
        choices, loads, preferences = {}, defaultdict(list), []
        total = 0
        for case in tasks:
            options = {}
            for person in self.eligible(case, day):
                key = person.tester_id
                x = model.new_bool_var(f"{case.caswid}_{key}")
                options[key] = x
                loads[key].append(case.difficulty * x)
                if case.module:
                    score = person.skills.get(case.module, 50)
                    repeats = self.history.get((key, case.module), 0)
                    preferences.append((100 - score + min(3, repeats)*15) * x)
            if options:
                model.add_exactly_one(options.values())
                choices[case.caswid] = options
                total += case.difficulty
        if not choices:
            return {}

        # 理想积分 = 全部积分 × 个人工时 / 总工时。交叉相乘保留整数精度。
        deviations = []
        for key, available in minutes.items():
            deviation = model.new_int_var(0, total * capacity, f"gap_{key}")
            model.add_abs_equality(deviation, capacity * sum(loads[key]) - total * available)
            deviations.append(deviation)
        # 先最小化工时比例偏差，再按技能和最近批次轮换打破平局。
        model.minimize((146 * len(tasks) + 1) * sum(deviations) + sum(preferences))
        solver = cp_model.CpSolver()
        solver.parameters.max_time_in_seconds = 3
        solver.parameters.num_search_workers = 1
        status = solver.solve(model)
        if status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
            result.warnings.append(f"{day} 求解未得到可用方案，回退到贪心分配")
            return {}
        if status == cp_model.FEASIBLE:
            result.warnings.append(f"{day} 使用可行方案，尚未证明最优")
        return {cid: next(k for k, x in opts.items() if solver.value(x))
                for cid, opts in choices.items()}
