"""Run with uv run --no-project --with playwright --with openpyxl python scripts/browser_check.py"""

import os
import socket
import subprocess
import tempfile
import time
import urllib.request
from pathlib import Path
from playwright.sync_api import sync_playwright, expect
from openpyxl import Workbook, load_workbook


def verify(browser, base, folder):
    errors = []

    def login(user, password):
        page = browser.new_page()
        page.set_default_timeout(4500)
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.on("dialog", lambda d: d.accept())
        page.on(
            "response", lambda r: print(r.url, r.status) if r.status >= 400 else None
        )
        page.goto(base + "/app/")
        page.click(
            '[data-role="mentor"]' if user == "mentor" else '[data-role="student"]'
        )
        page.fill("#loginUser", user)
        page.fill("#loginPass", password)
        page.click("#loginBtn")
        return page

    real = os.getenv("TESTPILOT_PROVIDER") == "qwen-cpu"
    m = login("mentor", "TestPilot2026!")
    m.click("#nav-cases")
    book = Workbook()
    sheet = book.active
    sheet.append(["caswid", "summary", "步骤", "模块", "难度"])
    for i in range(150):
        sheet.append(
            [f"QA-{i}", f"Network test {i}", "连接服务器网线", "Network", 1 + i % 3]
        )
    path = folder / "demo.xlsx"
    book.save(path)
    m.set_input_files("#file", path)
    m.click("#preview")
    m.click("#import")
    m.wait_for_selector("text=已导入，请创建版本")
    m.fill("#ver", "Demo")
    m.fill("#batch", "Alpha")
    m.click("#create")
    m.wait_for_selector("#caseList tr")
    m.fill("#search", "QA-149")
    expect(m.locator("#caseList tbody tr:visible")).to_have_count(1)
    m.click("#analyzeCase149")
    m.wait_for_selector("dialog .requirement >> text=技术基础")
    if real:
        m.click("#oneAI")
        m.wait_for_selector("dialog >> text=Qwen2.5", timeout=65000)
        m.click("text=修改并确认能力要求")
        for k in range(1, 7):
            m.select_option(f"#kindA0{k}", "核心" if k == 4 else "不要求")
        m.select_option("#minA04", "L2")
    else:
        m.click("text=修改并确认能力要求")
    m.fill("#whyEdit", "核对服务器网线")
    m.click("#reviewCase")
    m.wait_for_selector("dialog >> text=已复核")
    m.keyboard.press("Escape")
    m.click("#setupToggle")
    expect(m.locator("#file")).to_be_visible()
    m.click("#setupToggle")
    m.click("#nav-exam")
    m.click("#smartExam" if real else "#fullExam")
    if real:
        m.wait_for_selector("#suggest1", timeout=65000)
        original = m.input_value("#prompt1")
        m.click("#suggest1")
        m.wait_for_selector("#take1", timeout=65000)
        assert original == m.input_value("#prompt1")
        m.click("#take1")
        assert m.input_value("#prompt1").strip()
    m.click("#savePaper")
    m.wait_for_selector("text=已保存草稿")
    m.click("#publish")
    m.wait_for_selector("text=已发布给 5 名学生")
    pages = []
    for i, suffix in enumerate(["ABCD", "EFGH", "IJKL", "MNOP", "QRST"]):
        user = f"T0{i + 1}"
        p = login(user, f"{user}-2026-{suffix}")
        pages.append(p)
        p.click("#nav-exam")
        p.locator("[name=q0]").nth(1).check()
        p.locator("[name=q3]").first.check()
        for n, t in [
            (1, "正常异常边界预期"),
            (2, "网线日志对照复现"),
            (4, "版本步骤实际截图"),
            (5, "环境步骤预期实际"),
        ]:
            p.fill(f"[name=q{n}]", t)
        for n, text in enumerate(
            [
                "前置预期依据",
                "输入操作预期恢复",
                "复现日志对照定位",
                "版本网线地址服务器",
                "环境执行结果恢复",
                "版本复现影响日志",
            ],
            6,
        ):
            p.fill(f"[name=q{n}]", text)
        p.fill("[name=proof10]", "第二次模拟操作")
        p.fill("[name=proof4]", "模拟实操记录")
        p.click("#submit")
        p.wait_for_selector("text=答卷已提交")
        m.click("#nav-exam")
        if real and i == 0:
            m.click("#aiGrade0")
            m.wait_for_selector("#A05", timeout=150000)
            assert m.input_value("#A05") == "Unknown"
            for k in (1, 2, 3, 4, 6):
                m.select_option(f"#A0{k}", "L3")
        else:
            m.click(f"#grade{i}")
        m.select_option("#A05", "L3")
        m.fill("#comment", "已核对模拟实操记录")
        m.click("#approve")
        m.wait_for_selector("text=六维画像 · 已通过")
    m.click("#nav-plan")
    if os.getenv("TESTPILOT_PROVIDER") == "qwen-cpu":
        m.check("#useModel")
        m.click("#inspect")
        m.wait_for_selector("#analysis >> text=模型建议", timeout=65000)
        print(m.inner_text("#analysis"))
        assert "145" not in m.inner_text("#analysis")
        m.uncheck("#useModel")
    m.click("#talk summary")
    m.click("#askReady")
    expect(m.locator("#turns")).to_contain_text("150")
    m.click("#run")
    m.wait_for_selector("#who149")
    print(m.inner_text("#counts"))
    assert m.inner_text("#counts").count(" 30") == 5
    m.click("#match0")
    expect(m.locator("dialog")).to_contain_text("学生证据")
    m.keyboard.press("Escape")
    old = m.input_value("#who0")
    target = "T02" if old != "T02" else "T03"
    other = m.evaluate(
        "id=>[...document.querySelectorAll('select[id^=who]')].find(e=>e.value===id).id",
        target,
    )
    m.select_option("#who0", value=target)
    expect(m.locator("#confirmPlan")).to_be_disabled()
    m.select_option("#" + other, value=old)
    m.fill("#reason", "人工确认")
    m.click("#nav-exam")
    m.click("#nav-plan")
    m.click("#resumePlan")
    m.wait_for_selector("#who149")
    assert m.input_value("#reason") == "人工确认"
    m.select_option("#statusPick", value="changed")
    expect(m.locator("#draft tbody tr:visible")).to_have_count(2)
    m.click("#confirmPlan")
    m.wait_for_selector("#change0")
    m.click("#trail0")
    expect(m.locator("dialog")).to_contain_text("人工确认")
    m.keyboard.press("Escape")
    p = pages[0]
    p.click("#nav-inbox")
    p.wait_for_selector("text=条任务")
    p.click("#mark0")
    p.wait_for_selector("#messages .seen")
    p.select_option("#seen", value="true")
    expect(p.locator("#messages .unseen")).to_have_count(0)
    p.fill("#fromDay", "2099-01-01")
    p.wait_for_selector("#messages >> text=暂无记录")
    p.click("#reset")
    p.wait_for_selector("#messages .unseen")
    p.click("#read")
    expect(p.locator("#nav-inbox")).to_have_text("消息中心")
    p.click("#nav-tasks")
    p.click("#open0")
    expect(p.locator("dialog")).to_be_visible()
    p.keyboard.press("Escape")
    p.set_viewport_size({"width": 390, "height": 844})
    p.fill("#search", "Network")
    p.select_option("#statusPick", value="assigned")
    p.click("#open0")
    expect(p.locator("dialog")).to_be_visible()
    assert p.evaluate("document.documentElement.scrollWidth") == 390
    p.select_option("#type", label="其他")
    p.fill("#reason", "需要协助")
    p.click("#send")
    p.wait_for_selector("text=待处理")
    p.set_viewport_size({"width": 1280, "height": 820})
    m.click("#nav-feedback")
    m.click("#swap0")
    m.wait_for_selector("#alternative")
    m.fill("#swapNote", "已核对两人的能力与任务状态")
    m.click("#swapApprove")
    m.wait_for_selector("text=两条任务已交换")
    p.click("#nav-feedback")
    p.wait_for_selector("text=已交换")
    p.click("#nav-tasks")
    p.click("#open0")
    p.set_input_files("#proof", path)
    p.click("#upload")
    p.wait_for_selector("text=证据已上传")
    p.click("#save")
    p.wait_for_selector("text=结果已保存")
    m.click("#nav-profiles")
    m.click("#person0")
    m.click("#observe0")
    m.select_option("#dimension", value="A05")
    m.select_option("#level", value="L4")
    m.fill("#behavior", "独立完成安装盘刷机并留存版本记录")
    m.click("#propose")
    m.wait_for_selector("text=六维画像 · 待审核")
    m.click("#approve")
    m.wait_for_selector("text=六维画像 · 已通过")
    p.click("#nav-profiles")
    p.wait_for_selector("text=模块实践记录")
    expect(p.locator("#views")).to_contain_text("独立完成安装盘刷机")
    p.click("#nav-tasks")
    p.click("#open0")
    p.select_option("#result", value="Fail")
    p.fill("#bug", "BUG-102")
    p.fill("#config", "测试双屏")
    p.fill("#log_text", "log: display lost")
    p.fill("#image_file", "demo.img")
    p.set_input_files(
        "#proof",
        dict(name="display.log", mimeType="text/plain", buffer=b"TestPilot log"),
    )
    p.click("#upload")
    p.wait_for_selector("text=证据已上传")
    p.click("#save")
    p.wait_for_selector("text=结果已保存")
    m.click("#nav-report")
    m.click("#bug0")
    expect(m.locator("dialog")).to_contain_text("demo.img")
    expect(m.locator("dialog")).to_contain_text("测试双屏")
    expect(m.locator("dialog")).to_contain_text("连接服务器网线")
    m.click("dialog summary")
    expect(m.locator("dialog")).to_contain_text("TestPilot log")
    with m.expect_download() as logfile:
        m.click("#getFile0")
    assert logfile.value.path().read_bytes() == b"TestPilot log"
    m.keyboard.press("Escape")
    with m.expect_download() as event:
        m.click("#export")
    event.value.save_as(folder / "result.xlsx")
    rows = list(load_workbook(folder / "result.xlsx").active.values)
    assert len(rows) == 151 and sum(r[8] == "Pass" for r in rows) == 1
    m.click("#nav-review")
    m.wait_for_selector("#retro0")
    expect(m.locator("#auditResults")).to_contain_text("交换")
    m.click("#retro0")
    m.click("#sectionA03 summary")
    m.select_option("#levelA03", value="L4")
    m.locator("#eventA03").select_option(index=1)
    m.fill("#noteA03", "通过对照实验定位显示器异常")
    m.click("#proposalSave")
    m.wait_for_selector("text=复盘变更")
    m.click("#approve")
    m.wait_for_selector("text=六维画像 · 已通过")
    p.click("#nav-profiles")
    expect(p.locator("#views")).to_contain_text("通过对照实验定位显示器异常")
    assert not errors, errors
    print("Browser check passed")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp, sync_playwright() as pw:
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        base = f"http://127.0.0.1:{port}"
        env = dict(
            os.environ,
            TESTPILOT_DB=os.environ.get("TESTPILOT_DISPOSABLE_PG")
            or str(Path(tmp) / "trial.db"),
            TESTPILOT_DATA=tmp,
            TESTPILOT_AUTH_REQUIRED="1",
            TESTPILOT_DEV_MODE="1",
        )
        server = subprocess.Popen(
            [
                ".venv/Scripts/python.exe",
                "-m",
                "uvicorn",
                "testpilot.api:app",
                "--app-dir",
                "src",
                "--port",
                str(port),
                "--log-level",
                "warning",
            ],
            env=env,
        )
        try:
            for _ in range(50):
                try:
                    urllib.request.urlopen(base + "/health").close()
                    break
                except OSError:
                    time.sleep(0.2)
            browser = pw.chromium.launch(channel="chrome")
            try:
                verify(browser, base, Path(tmp))
            except Exception:
                for context in browser.contexts:
                    print(context.pages[0].inner_text("body")[-320:])
                raise
            finally:
                browser.close()
        finally:
            server.terminate()
            server.wait()
