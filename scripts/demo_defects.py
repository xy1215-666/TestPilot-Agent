"""Only annotate known seeded Beta2 examples, never substitute real device logs."""

import sqlite3
from pathlib import Path
import sys

examples = {
    "DEMO-BUG-103": (
        "DEMO-025",
        "切换主屏后有线连接恢复延迟",
        "link=up dhcp=renewing server_probe=timeout",
    ),
    "DEMO-BUG-203": (
        "DEMO-033",
        "重连后未识别共用 U 盘",
        "session=reconnected usb_device=present mount=missing",
    ),
    "DEMO-BUG-206": (
        "DEMO-032",
        "冷启动后样例文件读取失败",
        "boot=cold usb_mount=ready sample_read=failed",
    ),
    "DEMO-BUG-303": (
        "DEMO-005",
        "切换主屏后会话只显示单屏",
        "monitors=2 session_displays=1",
    ),
    "DEMO-BUG-403": (
        "DEMO-071",
        "首次启动后键盘布局未生效",
        "layout=de effective_layout=us",
    ),
    "DEMO-BUG-503": (
        "DEMO-041",
        "耳机已连接但声音仍从扬声器输出",
        "headset=connected default_output=speaker",
    ),
}


def seed(path):
    if not path.is_file():
        raise FileNotFoundError(path)
    with sqlite3.connect(path) as db:
        db.execute("BEGIN IMMEDIATE")
        rows = db.execute("""SELECT e.id,e.bug_id,e.assignment_id,a.execution_device,c.caswid,r.id,o.tester_id,e.execution_date
          FROM execution_results e JOIN assignments a ON a.id=e.assignment_id JOIN releases r ON r.id=a.release_id
          JOIN assignment_cases c ON c.assignment_id=a.id JOIN execution_owners o ON o.result_id=e.id
          WHERE r.version='7.2702.0' AND r.release_name='Beta2（演示）' AND e.result='Fail'
          AND e.comment LIKE '%配置恢复后首次验证未达预期%'""").fetchall()
        for result, bug, assignment, device, code, rid, user, day in rows:
            if bug not in examples or examples[bug][0] != code:
                continue
            _, summary, trace = examples[bug]
            log = f"[模拟日志 · 非设备实采] {day} {code} {bug}\n设备 {device} | eLux 7.2702.0 Beta2\n测试现象：{summary}\n[check] {trace}\n[retry] reproduced=2/2"
            config = "演示配置 · 安装盘刷机，服务器有线网络，" + (
                "笔记本与外接扩展屏" if user == "T01" else "瘦型机与双显示屏"
            )
            changed = db.execute(
                """INSERT OR IGNORE INTO execution_context(result_id,device,config,image_version,image_file,image_path,log_text)
                VALUES(?,?,?,?,?,?,?)""",
                (
                    result,
                    device,
                    config,
                    "7.2702.0 Beta2（演示）",
                    "eLux-7.2702.0-Beta2-demo.img",
                    "演示示例，未提供真实镜像",
                    log,
                ),
            )
            if not changed.rowcount:
                continue
            folder = path.parent / "evidence" / str(rid) / code
            folder.mkdir(exist_ok=True, parents=True)
            f = folder / (bug + "-sample.log")
            if not f.exists():
                f.write_text(log, encoding="utf-8")
            db.execute(
                "INSERT INTO execution_evidence(assignment_id,evidence_type,content,created_by) VALUES(?,'file',?,?)",
                (assignment, str(f.resolve()), user),
            )
            print(bug)


if __name__ == "__main__":
    seed(Path(sys.argv[1]))
