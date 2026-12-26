"""只向模型提供查询和预览。确认操作单独交给调用端。"""

from contextlib import closing
from copy import deepcopy
from dataclasses import asdict
from threading import Lock
from .repositories.previews import remember, restore, saved_plan

from .allocator import BaselineAllocator
from .db import connect
from .db_service import (
    fetch_cases,
    fetch_resources,
    fetch_testers,
    recent_modules,
    resource_capacities,
    save_assignments,
)
from .optimizer import OptimizedAllocator
from .reassignment_service import reassign
from .release_service import release_day
from .report_service import release_report
from .ability_service import matching_inputs, solve


def assignments(db, release_id):
    rows = db.execute(
        """
        SELECT a.id,c.caswid,c.summary,c.module,t.tester_id,t.name,a.status,
               a.difficulty,a.execution_device,a.environment_status,a.reason
        FROM assignments a JOIN assignment_cases c ON c.assignment_id=a.id
        JOIN testers t ON t.id=a.tester_id
        WHERE a.release_id=? ORDER BY a.id
    """,
        (release_id,),
    )
    return [dict(row) for row in rows]


def inputs(db, release_id):
    if not db.execute("SELECT 1 FROM releases WHERE id=?", (release_id,)).fetchone():
        raise ValueError("版本不存在")
    return (
        fetch_cases(db, release_id),
        fetch_testers(db),
        fetch_resources(db),
        release_day(db, release_id),
        recent_modules(db, release_id),
        assignments(db, release_id),
    )


def allocate(state, strategy):
    cases, people, resources, day, history, existing = state
    if existing:
        raise ValueError("该版本已经存在分配记录")
    options = dict(workday=day, resources=resource_capacities(resources))
    if strategy == "optimized":
        allocator = OptimizedAllocator(people, history=history, **options)
    elif strategy == "baseline":
        allocator = BaselineAllocator(people, **options)
    else:
        raise ValueError("未知分配策略")
    return allocator.allocate(cases)


def ability_state(db, rid):
    return (
        tuple(
            tuple(r)
            for r in db.execute(
                "SELECT id,status,profile_json FROM tester_profiles ORDER BY id"
            )
        ),
        tuple(
            db.execute(
                "SELECT payload FROM release_requirements WHERE release_id=?", (rid,)
            ).fetchone()
            or ()
        ),
        db.execute("SELECT MAX(id) FROM case_profiles").fetchone()[0],
        tuple(
            r[0]
            for r in db.execute(
                "SELECT tester_id FROM student_accounts ORDER BY tester_id"
            )
        ),
    )


class AgentTools:
    def __init__(self, database):
        self.database = database
        self._lock = Lock()

    def registered(self):
        return (
            self.list_releases,
            self.list_testers,
            self.list_cases,
            self.list_assignments,
            self.report,
            self.preview_allocation,
            self.preview_reassignment,
        )

    def list_releases(self) -> list[dict]:
        """查询可用版本和批次 ID。"""
        with closing(connect(self.database)) as db:
            return [
                dict(r) for r in db.execute("SELECT * FROM releases ORDER BY id DESC")
            ]

    def list_testers(self) -> list[dict]:
        """查询人员、固定设备、技能和每日工时例外，未登记默认八小时。"""
        with closing(connect(self.database)) as db:
            return [
                dict(
                    tester_id=t.tester_id,
                    name=t.name,
                    fixed_device=t.fixed_device,
                    skills=t.skills,
                    hours_by_date=t.hours_by_date,
                )
                for t in fetch_testers(db)
            ]

    def list_cases(self, release_id: int) -> list[dict]:
        """读取指定批次的用例快照。"""
        with closing(connect(self.database)) as db:
            return [asdict(c) for c in fetch_cases(db, release_id)]

    def list_assignments(self, release_id: int) -> list[dict]:
        """查询当前批次已保存的任务。"""
        with closing(connect(self.database)) as db:
            return assignments(db, release_id)

    def report(self, release_id: int) -> dict:
        """查询批次完成率、人员汇总、阻塞和缺陷。"""
        with closing(connect(self.database)) as db:
            return release_report(db, release_id)

    def _remember(self, release_id, state, result, change):
        return remember(self.database, release_id, state, result, change)

    def _state(self, release_id):
        with closing(connect(self.database)) as db:
            db.execute("BEGIN")
            return inputs(db, release_id)

    def preview_allocation(self, release_id: int, strategy: str = "optimized") -> dict:
        """预览批次分配，返回候选方案和待人工确认的编号。"""
        if strategy in ("ability", "assisted"):
            with closing(connect(self.database)) as db:
                db.execute("BEGIN")
                state = inputs(db, release_id)
                if state[-1]:
                    raise ValueError("已有分配，请在任务列表调整")
                state += (ability_state(db, release_id),)
                snapshot = matching_inputs(db, release_id)
            preview = solve(*snapshot, ai=strategy == "assisted")
            from .models import Assignment, AssignmentResult

            result = AssignmentResult(
                assignments=[Assignment(**item) for item in preview["assignments"]],
                unassigned=[tuple(item) for item in preview["unassigned"]],
                warnings=preview["warnings"],
            )
            key = remember(self.database, release_id, state, result, None, preview)
            preview["preview_id"] = key
            return preview
        state = self._state(release_id)
        result = allocate(state, strategy)
        key = self._remember(release_id, state, result, None)
        return dict(
            preview_id=key, release_id=release_id, strategy=strategy, **asdict(result)
        )

    def preview_reassignment(
        self, release_id: int, caswid: str, new_tester_id: str, reason: str
    ) -> dict:
        """预览单条未完成任务换人及设备变化。"""
        state = self._state(release_id)
        cases, people, _, day, _, current = state
        task = next((a for a in current if a["caswid"] == caswid), None)
        person = next((t for t in people if t.tester_id == new_tester_id), None)
        if (
            not task
            or task["status"] != "assigned"
            or task["tester_id"] == new_tester_id
            or not person
            or not reason.strip()
        ):
            raise ValueError("请检查任务状态、人员和换人原因")
        case = next(c for c in cases if c.caswid == caswid)
        if not person.hours_on(case.execution_date or day):
            raise ValueError("人员当天请假")
        if case.target_device and case.target_device != person.fixed_device:
            raise ValueError("目标设备不匹配")
        change = (caswid, new_tester_id, reason)
        key = self._remember(release_id, state, None, change)
        return dict(
            preview_id=key,
            release_id=release_id,
            before=deepcopy(task),
            new_tester_id=new_tester_id,
            new_device=person.fixed_device or new_tester_id,
            reason=reason,
        )


def confirm_preview(
    tools,
    release_id,
    key,
    overrides=None,
    reason="",
    feedback_id=None,
    notes=None,
    actor="mentor",
):
    """仅供人工确认入口使用。在同一个写事务内核对输入并提交原方案。"""
    with tools._lock:
        with closing(connect(tools.database)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            state, result, change = restore(db, release_id, key, inputs, ability_state)
            plan = saved_plan(db, key) if len(state) == 7 else None
            if overrides:
                from .models import Assignment
                from .ability_service import _approved_tester_profiles

                if len(state) != 7 or not reason.strip():
                    raise ValueError("调整能力方案时请填写依据")
                cases = {c.caswid: c for c in state[0]}
                approved = _approved_tester_profiles(db)
                accounts = state[6][-1]
                people = {
                    t.tester_id: t
                    for t in state[1]
                    if t.tester_id in approved
                    and (not accounts or t.tester_id in accounts)
                }
                result = deepcopy(result)
                mapped = {a.caswid: a for a in result.assignments}
                for code, tid in overrides.items():
                    if code not in cases or tid not in people:
                        raise ValueError("请选择当前批次用例和已审核学生")
                    c, t = cases[code], people[tid]
                    mapped[code] = Assignment(
                        code,
                        tid,
                        t.name,
                        "带教调整 · " + reason.strip(),
                        c.execution_version,
                        c.execution_date,
                        t.fixed_device or tid,
                        "人工确认",
                        c.module,
                        next(
                            (
                                j["difficulty"]
                                for j in plan["judgments"]
                                if j["caswid"] == code
                            ),
                            c.difficulty,
                        ),
                    )
                result.assignments = list(mapped.values())
                result.unassigned = [
                    (code, r) for code, r in result.unassigned if code not in mapped
                ]
            if change:
                if feedback_id is not None:
                    code, new_id, note = change
                    owner = next(
                        a["tester_id"] for a in state[5] if a["caswid"] == code
                    )
                    if not db.execute(
                        """UPDATE task_feedback SET status='resolved',response=?
                        WHERE id=? AND release_id=? AND caswid=? AND tester_id=? AND status IN ('open','in_progress')""",
                        ("已换人 · " + note, feedback_id, release_id, code, owner),
                    ).rowcount:
                        raise ValueError("反馈状态变化，请刷新")
                reassign(db, release_id, *change)
                from .audit_service import record

                record(
                    db,
                    "manual_transfer",
                    actor,
                    str(release_id),
                    dict(caswid=change[0], owner=change[1], note=change[2]),
                )
                saved = 1
            else:
                if result.unassigned or not result.assignments:
                    raise ValueError("存在未分配任务或方案为空，请调整后重新预览")
                if plan:
                    from .services.matching import validate_publication

                    validate_publication(
                        db,
                        release_id,
                        plan,
                        result,
                        overrides or {},
                        reason,
                        notes or {},
                        actor,
                    )
                saved = save_assignments(db, result, release_id)
                from .collaboration import publish

                publish(db, release_id)
                if saved != len(result.assignments):
                    raise ValueError("分配写入不完整，已回滚")
            db.execute("DELETE FROM allocation_previews WHERE token=?", (key,))
        return {"saved": saved, "release_id": release_id}
