# TestPilot Agent · 测试用例分配与版本协作

[![Agent checks](https://github.com/xy1215-666/TestPilot-Agent/actions/workflows/testpilot-agent.yml/badge.svg)](https://github.com/xy1215-666/TestPilot-Agent/actions/workflows/testpilot-agent.yml)

一个 eLux 瘦客户机版本约有 150 条测试用例，带教要分给 5 名实习生。有人能照步骤复测，有人能够独立排查断线原因。TestPilot 根据任务要求、已审核的能力画像和执行证据生成分配建议。带教可以调整后发布，学生记录结果、提交反馈，双方在版本结束后复盘。

本仓库提供可独立运行的 FastAPI 应用、双角色工作台和自动化测试。演示使用模拟数据、SQLite 和离线规则，无需模型密钥。配套的 [TestPilot Eval](https://github.com/xy1215-666/TestPilot-Eval) 在独立仓库中对分配策略做离线回归。

[运行与交付](docs/DELIVERY.md) · [产品需求](docs/PRD.md) · [分配算法](src/testpilot/ability_allocator.py) · [浏览器回归](scripts/browser_check.py)

## 打开一个正在测试的版本

建议使用 Python 3.11、uv 和 PowerShell。首次安装需要访问包仓库或使用已有缓存。

```powershell
git clone https://github.com/xy1215-666/TestPilot-Agent.git
Set-Location TestPilot-Agent
uv sync --locked --python 3.11
uv run --locked python scripts/seed_collab_demo.py --serve
```

打开 [双角色工作台](http://127.0.0.1:8001/app/)，在另一个浏览器的隐私窗口登录学生端。演示只监听本机。按 Ctrl+C 正常退出会清理临时数据库和附件。

| 角色 | 开发账号 | 密码或邀请码 | 先看这里 |
|---|---|---|---|
| 带教 | `mentor` | `TestPilot2026!` | 版本管理 → 执行报告、反馈处理 |
| 学生 | `T01` | `T01-2026-ABCD` | 我的任务 → 任务详情、反馈记录 |

演示版本已发布 150 条任务。可以先看下面两个问题。

- **为什么有人分到 36 条，有人只有 21 条？** 五人的任务数分别为 36、36、21、21、36。自动分配先限制合格人选，再在合格者间兼顾能力匹配和数量均衡。
- **为什么有 100 条执行记录，进度只有 95 条？** 89 条通过、6 条失败均已完成，5 条阻塞需要复测，另外 50 条还没开始。带教可到反馈处理查看接手建议。

需要从 Excel 导入、保留操作记录时，退出临时演示后运行 `start_testpilot.bat`，使用独立的本地协作库。两个入口都使用端口 8001。开发账号仅供本机模拟使用。

## 业务流程

```mermaid
flowchart TB
    A["Excel 导入与版本快照"] --> B["提取任务能力要求"]
    C["学生测评与行为证据"] --> D["带教审核六维画像"]
    B --> E["筛选符合要求的人员"]
    D --> E
    E --> F["OR-Tools 全局分配"]
    F --> G["带教复核、调整并发布"]
    G --> H["学生执行、反馈、复测"]
    H --> I["换人建议与人工确认"]
    I --> H
    H --> J["版本复盘与归档"]
    J --> K["有证据的画像变更建议"]
    K --> D
```

- [能力分配](src/testpilot/ability_allocator.py)先检查审核状态、能力和证据，再用最小费用流在合格者间分配。数量均衡是软约束，合格者不足时交带教处理。六维为需求理解、测试思维、问题分析、技术基础、实际执行、缺陷描述。
- [LangGraph 工作流](src/testpilot/workflow.py)检查版本后进入分配预览或反馈建议。模型辅助为可选路径。本页数据来自离线规则，未全面验证在线模型。
- [版本复盘](docs/stages-11-12.md)保留执行证据与画像审核历史。版本归档可以作为外部评测的触发信号。应用无需安装或启动评测框架。

## 自动化回归

在仓库根目录运行。检查脚本需要 Node.js。浏览器场景另需本机安装 Chrome，uv 会准备 Playwright 和 openpyxl。

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/run_checks.ps1
uv run --no-project --with playwright --with openpyxl python scripts/browser_check.py
```

| 风险 | 回归检查 |
|---|---|
| 两个页面导入同编号、不同步骤的表格，旧页创建了错误的版本 | [批次快照](tests/test_snapshots.py)校验当前内容与提交时的批次摘要 |
| 画像 ID 相同，旧页驳回了另一页刚通过的审核 | [画像审核](tests/test_review_revision.py)检查审核记录版本，过期提交返回 409 |
| 学生提交阻塞，进度被计为完成 | [执行与复盘](tests/test_retro.py)检查阻塞、复测和归档 |
| 发布后学生看到错误的任务或证据 | [Chrome 双角色流程](scripts/browser_check.py)覆盖导入、测评、分配、交换和导出 |

[交付说明](docs/DELIVERY.md)列出旧客户端兼容性与验证范围。[部署说明](DEPLOYMENT.md)供环境配置参考。尚未验收真实 Jira、生产 PostgreSQL、容器部署和并发负载。

## 怎样评测策略改动

同一用例可以有多位合格执行者。指定唯一人名会误判其他合理分配。独立的 [TestPilot Eval](https://github.com/xy1215-666/TestPilot-Eval) 使用多解参考、输入变体和回归对照，检查一项改动是否引入新的错派。它只记录候选与审核决定，不自动修改业务策略。

从本仓库根目录按默认目录名并列克隆评测框架，即可运行[归档演示和反例](https://github.com/xy1215-666/TestPilot-Eval/blob/main/DEMO.md)。

```powershell
git clone https://github.com/xy1215-666/TestPilot-Eval.git ../TestPilot-Eval
Set-Location ../TestPilot-Eval
uv run --locked --project ../TestPilot-Agent python -m demo
```

[历史接口](docs/HISTORY.md) · [协作流程](docs/stages-6-8.md) · [分配审核与交换](docs/stages-9-10.md) · [版本复盘](docs/stages-11-12.md)
