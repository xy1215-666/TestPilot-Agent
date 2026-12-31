"""Populate a clean set of demo accounts without modifying the import staging area."""

import argparse
import json
import os
import random
import sys
from dataclasses import asdict
from datetime import date, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from testpilot.db import session, upsert_case, upsert_tester
from testpilot.models import TestCase
from testpilot.offline import BANK, requirements
from testpilot.assessment import DIMENSIONS, validate_exam
from testpilot.assessment_service import save_assessment
from testpilot.assessment_grading import Submission, GradingResult
from testpilot.grading_service import save_submission, save_grading
from testpilot.v2_service import review_profile, add_execution_evidence
from testpilot.db_service import fetch_testers, save_assignments
from testpilot.ability_allocator import allocate_by_ability
from testpilot.ability_service import _approved_tester_profiles
from testpilot.collaboration import publish
from testpilot.execution_service import record_execution

SCENES = [
    ("Citrix CWA", "打开已发布桌面并核对会话状态", "桌面正常加载，连接状态为已连接"),
    ("双屏显示", "将窗口拖到扩展屏并切换全屏", "窗口内容完整，指针位置与点击位置一致"),
    ("Network", "查看有线网卡地址并访问测试服务器", "网卡获取有效地址，测试服务可访问"),
    ("USB 外设", "插入共用测试 U 盘并读取样例文件", "卷标正确，样例文件可正常打开"),
    ("音频", "连接耳机并播放测试音频", "左右声道正常，音频输出设备为耳机"),
    ("Scout", "从管理端下发桌面配置并刷新客户端", "客户端设置与下发的策略一致"),
    ("RDP", "进入远程桌面并复制一段测试文本", "会话可用，粘贴内容与原文一致"),
    ("键盘", "切换键盘布局后输入数字和符号", "输入字符符合所选的键盘布局"),
    ("鼠标", "核对主键、滚轮方向和移动速度", "单击与滚动行为符合当前设置"),
    ("Firefox", "访问内网测试页并打开打印预览", "页面完整显示，打印预览无截断"),
    ("Chrome", "在浏览器中打开预设主页并下载样例文件", "主页地址正确，下载文件可打开"),
    ("电源管理", "等待屏幕节能后使用键盘唤醒", "双屏恢复显示，当前会话仍然可用"),
    (
        "诊断日志",
        "导出诊断包并核对设备标识与时间戳",
        "诊断包可读取，日志与本机时间一致",
    ),
    ("固件", "核对安装盘刷机后的版本和构建号", "系统信息与测试镜像清单一致"),
    ("登录安全", "锁定桌面后用测试账号解锁", "锁屏期间桌面不可操作，解锁后窗口恢复"),
]
STATES = [
    ("首次启动", "安装盘刷机完成后首次进入桌面"),
    ("冷启动", "关闭设备后重新开机"),
    ("会话重连", "断开远程会话并重新连接"),
    ("双屏扩展", "设置两个显示器为扩展模式"),
    ("切换主屏", "将第二显示器设为主屏"),
    ("用户切换", "注销后登录另一个测试账号"),
    ("策略更新", "同步带教提供的 Scout 测试策略"),
    ("网络恢复", "在测试设备上重新连接服务器网线，等待地址恢复"),
    ("连续回归", "在相同配置下重复以下操作三次"),
    ("重启后复测", "保存配置后重启并核对配置是否保留"),
]
LEVELS = ["432343", "334432", "343234", "324343", "233332"]
IDS = [f"T0{i}" for i in range(1, 6)]
VERSION = "7.2702.0"
BATCH = "Beta2（演示）"


def dumps(x):
    return json.dumps(x, ensure_ascii=False)


def make_cases(day):
    result = []
    for i, (module, action, expected) in enumerate(SCENES):
        for j, (scene, setup) in enumerate(STATES):
            c = TestCase(
                f"DEMO-{i * 10 + j + 1:03}",
                f"{scene} · {action}",
                module=module,
                priority="P0" if j == 0 else "P1" if j < 6 else "P2",
                precondition="已用安装盘刷入目标 eLux 版本，连接服务器网线和双显示器，准备测试账号。",
                steps=f"1. {setup}。\n2. {action}。\n3. 对照预期并记录实际结果，异常时保留现场证据。",
                expected_result=expected + "。",
                execution_version=VERSION + "-" + BATCH,
                execution_date=day,
                difficulty=[2, 1, 3, 2, 3, 2, 4, 4, 3, 4][j],
            )
            result.append(c)
    return result


def assess(db, cases, followup=False):
    questions = []
    for i, (kind, prompt, opts, points) in enumerate(BANK):
        c = cases[[130, 30, 20, 131, 10, 0][i] + int(followup)]
        questions.append(
            dict(
                question_id=f"Q{i + 1}",
                dimension=DIMENSIONS[i],
                question_type=kind,
                prompt=f"【{c.module}】{prompt}",
                options=opts,
                expected_points=points,
                source_case_ids=[c.caswid],
                rubric={"L3": "覆盖主要验证点，能独立说明依据", "Unknown": "缺少证据"},
            )
        )
    paper = validate_exam(
        dict(
            title="eLux 演示 · " + ("Beta2 阶段复测" if followup else "入组能力测评"),
            instructions="本试卷为演示数据，请结合服务器有线环境说明测试方法。",
            coverage=list(DIMENSIONS),
            questions=questions,
        ),
        {c.caswid for c in cases},
    )
    aid = save_assessment(db, paper, "demo")["id"]
    db.execute("UPDATE assessments SET status='published' WHERE id=?", (aid,))
    for i, tid in enumerate(IDS):
        db.execute(
            "INSERT INTO student_assessments(tester_id,assessment_id) VALUES(?,?)",
            (tid, aid),
        )
        if followup and i in (0, 4):
            continue
        answers = [
            BANK[0][3][0],
            "正常读取样例文件，对照预期；补充空盘、容量边界和异常拔出。",
            "核对网线和地址，换设备对照复现，再检查客户端日志。",
            BANK[3][3][0],
            f"已核对版本，按步骤验证双屏显示，记录实际分辨率及截图，设备 {tid}。",
            f"环境为双屏瘦客户端 {tid}。步骤为重连桌面，预期保留双屏，实际只显示主屏。",
        ]
        sub = Submission(
            assessment_id=aid,
            tester_id=tid,
            answers=[
                dict(
                    question_id=q["question_id"],
                    answer=a,
                    practical_evidence=[f"演示记录 · {tid} 双屏复测"] if k == 4 else [],
                )
                for k, (q, a) in enumerate(zip(questions, answers))
            ],
        )
        save_submission(db, sub)
        if followup:
            continue
        dims = []
        grades = []
        for k, level in enumerate(LEVELS[i]):
            data = dict(
                level="L" + level,
                score={"2": 68, "3": 85, "4": 95}[level],
                evidence=[answers[k]],
            )
            note = {
                "2": "可完成常规验证，复杂场景需要提示",
                "3": "可独立验证主要场景",
                "4": "能独立验证并指导同伴",
            }[level]
            dims.append(dict(dimension=DIMENSIONS[k], rationale=note, **data))
            grades.append(dict(question_id=f"Q{k + 1}", feedback=note, **data))
        grade = save_grading(
            db,
            GradingResult(
                tester_id=tid,
                assessment_id=aid,
                dimensions=dims,
                question_grades=grades,
                overall_notes="演示 · 综合答卷与现场操作",
            ),
            "demo",
        )
        review_profile(db, tid, "mentor", "approved", "演示 · 已复核答卷与现场操作")
        db.execute(
            "UPDATE assessment_gradings SET status='approved' WHERE id=?",
            (grade["id"],),
        )
        db.execute(
            "UPDATE tester_profiles SET profile_json=json_set(profile_json,'$.status','approved') WHERE tester_id=? AND source='demo'",
            (tid,),
        )
    return aid


def seed(path):
    if not path.is_file():
        raise ValueError("数据库不存在")
    with session(path) as db:
        db.execute("BEGIN IMMEDIATE")
        if db.execute(
            "SELECT 1 FROM releases WHERE version=? AND release_name=?",
            (VERSION, BATCH),
        ).fetchone():
            print("演示版本已存在，跳过")
            return
        for i, tid in enumerate(IDS):
            account = db.execute(
                "SELECT name FROM student_accounts WHERE tester_id=?", (tid,)
            ).fetchone()
            if not account or any(
                db.execute(f"SELECT 1 FROM {t} WHERE tester_id=?", (tid,)).fetchone()
                for t in ("testers", "tester_profiles", "student_assessments")
            ):
                raise ValueError("已有业务数据或缺少演示账号，停止初始化")
            upsert_tester(
                db, tid, account[0], "LAPTOP-01" if i == 0 else f"THIN-{i:02}"
            )
        today = date.today()
        start = today - timedelta(days=5)
        cases = make_cases(start.isoformat())
        rid = db.execute(
            "INSERT INTO releases(version,release_name,execution_date) VALUES(?,?,?)",
            (VERSION, BATCH, start.isoformat()),
        ).lastrowid
        for pos, c in enumerate(cases):
            if db.execute(
                "SELECT 1 FROM test_cases WHERE caswid=?", (c.caswid,)
            ).fetchone():
                raise ValueError("演示用例编号已存在")
            db.execute(
                "INSERT INTO release_cases VALUES(?,?,?,?)",
                (rid, upsert_case(db, c), pos, dumps(asdict(c))),
            )
        profiles = {c.caswid: requirements(c) for c in cases}
        db.execute(
            "INSERT INTO release_requirements VALUES(?,?)", (rid, dumps(profiles))
        )
        assess(db, cases)
        people = [t for t in fetch_testers(db) if t.tester_id in IDS]
        plan, _ = allocate_by_ability(
            cases, people, profiles, _approved_tester_profiles(db)
        )
        if plan.unassigned or save_assignments(db, plan, rid) != len(cases):
            raise ValueError("方案不完整")
        db.execute(
            "UPDATE assignments SET environment_status='演示 · 环境已准备' WHERE release_id=?",
            (rid,),
        )
        publish(db, rid)
        details = {c.caswid: c for c in cases}
        for i, tid in enumerate(IDS):
            tasks = [details[a.caswid] for a in plan.assignments if a.tester_id == tid]
            if not tasks:
                continue
            random.Random(i).shuffle(tasks)
            tasks.sort(key=lambda c: c.priority)
            # 每人留一条阻塞任务，前两人再留一条尚未开始的任务用于反馈。
            reserve = 2 if i in (0, 1) else 1
            count = min([23, 19, 21, 16, 17][i], max(0, len(tasks) - reserve))
            for j, c in enumerate(tasks[:count]):
                failed = j == 3 or (i == 1 and j == 6)
                result = "Fail" if failed else "Pass"
                note = f"{c.module} · " + (
                    "配置恢复后首次验证未达预期，重复两次可复现，已保留现场记录。"
                    if failed
                    else c.expected_result
                )
                bug = f"DEMO-BUG-{i + 1}{j:02}" if failed else ""
                day = (start + timedelta(days=j * 4 // count)).isoformat()
                record_execution(db, rid, c.caswid, day, result, note, bug)
                if j in (0, 3):
                    add_execution_evidence(
                        db, rid, c.caswid, "text", f"{day} · {c.caswid} · {note}", tid
                    )
            if i == 0 and count >= 4:
                profile = json.loads(
                    db.execute(
                        "SELECT profile_json FROM tester_profiles WHERE tester_id=? ORDER BY id DESC LIMIT 1",
                        (tid,),
                    ).fetchone()[0]
                )
                dim = profile["dimensions"][2]
                note = (
                    f"演示 · {tasks[3].caswid} 两次复现并保留现场记录，能独立核对异常。"
                )
                dim.update(
                    level="L3",
                    score=84,
                    rationale="带教复核后，问题分析由 L2 调整至 L3",
                )
                dim["evidence"].append(note)
                profile["evidence"].append(note)
                db.execute(
                    "INSERT INTO tester_profiles(tester_id,profile_json,source,status) VALUES(?,?,'demo','approved')",
                    (tid, dumps(profile)),
                )
                review_profile(db, tid, "mentor", "approved", note)
            blocked = tasks[count]
            reason = [
                "共用外设正在借用，等待下一轮复测。",
                "服务器测试账号未解锁，需要协助确认。",
                "测试策略未同步，暂时无法验证。",
                "环境恢复中，等待服务器重新连接。",
                "扩展屏信号不稳定，等待更换线缆。",
            ][i]
            record_execution(
                db, rid, blocked.caswid, today.isoformat(), "Blocked", reason, "", False
            )
            for c, msg, response in [
                (
                    tasks[0] if count else None,
                    [
                        "双屏验证要记录主屏和副屏吗？",
                        "需要保留启动前的配置吗？",
                        "复测时应该用哪个账号？",
                        "验证完成后要恢复默认配置吗？",
                        "需要附系统版本信息吗？",
                    ][i],
                    [
                        "两屏都要记录，并标注主屏。",
                        "请保留原始配置用于对照。",
                        "使用本批次专用测试账号。",
                        "是的，请恢复后交给下一位同学。",
                        "请附上版本号与构建号。",
                    ][i],
                ),
                (
                    blocked,
                    "环境异常 · " + reason,
                    "请先执行其他任务，环境恢复后继续。" if i in (1, 3) else "",
                ),
            ]:
                if c is None:
                    continue
                fid = db.execute(
                    "INSERT INTO task_feedback(release_id,caswid,tester_id,reason) VALUES(?,?,?,?)",
                    (rid, c.caswid, tid, msg),
                ).lastrowid
                if response:
                    db.execute(
                        "UPDATE task_feedback SET status='resolved',response=? WHERE id=?",
                        (response, fid),
                    )
            if i in (0, 1) and len(tasks) > count + 1:
                db.execute(
                    "INSERT INTO task_feedback(release_id,caswid,tester_id,reason) VALUES(?,?,?,?)",
                    (
                        rid,
                        tasks[-1].caswid,
                        tid,
                        [
                            "任务过难 · 不确定如何判断复测结果，希望有人协助。",
                            "重复度高 · 希望尝试其他模块的回归测试。",
                        ][i],
                    ),
                )
        aid = assess(db, cases, True)
        if db.execute("PRAGMA foreign_key_check").fetchall():
            raise ValueError("关联校验失败")
        print("版本", rid, "复测试卷", aid, "分配", len(plan.assignments))


def serve():
    with TemporaryDirectory(prefix="testpilot-demo-") as directory:
        path = Path(directory) / "demo.db"
        config = {
            "TESTPILOT_DB": str(path),
            "TESTPILOT_DATA": directory,
            "TESTPILOT_DEV_MODE": "1",
            "TESTPILOT_AUTH_REQUIRED": "1",
            "TESTPILOT_PROVIDER": "offline",
        }
        previous = {key: os.environ.get(key) for key in config}
        os.environ.update(config)
        try:
            # 导入 api 会初始化默认应用，必须先隔离数据库和附件目录。
            import uvicorn
            from testpilot.api import create_app

            app = create_app(str(path))
            seed(path)
            print("临时演示 http://127.0.0.1:8001/app/ ，按 Ctrl+C 退出并清理数据。")
            uvicorn.run(app, host="127.0.0.1", port=8001)
        finally:
            for key, value in previous.items():
                if value is None:
                    os.environ.pop(key, None)
                else:
                    os.environ[key] = value


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="填充 TestPilot 演示数据或启动临时演示")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("database", type=Path, nargs="?", help="已初始化的演示数据库路径")
    mode.add_argument("--serve", action="store_true", help="在临时目录运行本地离线演示")
    args = parser.parse_args()
    if args.serve:
        serve()
    else:
        seed(args.database)
