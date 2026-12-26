# TestPilot · 能力驱动的测试用例分配

## 两个项目的边界

项目一负责给当前版本分配任务。项目二负责离线判断分配策略是否有效。两者在同一仓库中独立运行，不共享数据库。项目一无需安装或启动项目二。

| 场景 | 归属 |
|---|---|
| 导入用例、生成试卷、审核学生画像 | 项目一 |
| 生成分配、解释匹配、带教发布、反馈和换人 | 项目一 |
| 根据执行证据调整某位学生的能力等级 | 项目一 |
| 对照标准答案评测分配结果、对比策略、查看实验历史和改进建议 | [项目二](project2/README.md) |

带教端提供工作台、版本管理、学生管理、智能分配和反馈处理。执行报告和版本复盘位于版本管理，能力测评位于学生管理。学生端提供我的任务、我的测评和我的能力，反馈记录位于我的任务。两端均从右上角铃铛进入消息中心。

进入智能分配，点击「开始智能分配」生成预览。默认使用本地能力规则，可在分配选项里勾选模型辅助。合格人员之间兼顾任务数量，不强制均分。带教复核后发布。旧阶段文档仅记录当时行为。

## 当前协作版

首次运行需要 Python 3.11+ 和 uv。在项目根目录执行 `uv sync`，然后运行 `start_testpilot.bat`。本地演示账号仅供开发使用，公开部署请参考 [部署说明](DEPLOYMENT.md)。仓库包含模拟数据与模板，不包含运行数据库、附件和模型权重。

[第十一、十二阶段 · 版本复盘与交付检查](docs/stages-11-12.md)

[第九、十阶段 · 分配审核与反馈交换](docs/stages-9-10.md)

双击 start_testpilot.bat，打开 [带教与学生工作台](http://127.0.0.1:8001/app/)。[第六至八阶段说明](docs/stages-6-8.md) 包含各功能入口、数据迁移与验证范围。下文 8000 端口示例用于独立启动。

## 项目说明

[产品需求文档](docs/PRD.md)

以下为开发调试示例，日常使用无需执行。项目根目录运行以下命令。

    uv run src/testpilot/case_analysis.py
    uv run src/testpilot/case_analysis.py --live

第一条只校验 data/citrix_reconnect.json 中的人工示例。第二条向 OpenCode Go 的 deepseek-v4.1-flash 发送模拟用例和要求格式，不发送示例答案。临时密钥请在本机终端隐藏输入，或使用 OPENCODE_API_KEY。结果只打印，不写入正式数据库。测试命令为 uv run python -m pytest -q 。

阅读顺序为 CaseInput（允许发送的字段）、PROMPT（任务）、CaseProfile（输出格式）、validate（核对证据）、analyze（模型调用）。
旧版分配接口仍保留原有调度逻辑。以下各节为历史基线说明。

## 第三、四阶段测评流程

第三阶段通过 `POST /assessments/generate` 根据用例画像生成待审核试卷，使用 `GET /assessments/{assessment_id}` 查看试卷。

第四阶段先提交完整答卷，接口为 `POST /assessments/{assessment_id}/submissions`。请求体包含 `tester_id`、`assessment_id` 和每道题的 `question_id`、`answer`，实操题可附 `practical_evidence`。提交后由 `POST /assessments/{assessment_id}/grade/{tester_id}` 调用模型按 Rubric 评分，生成 A01-A06 六维画像。评分和画像默认是 `pending_review`，带教审核前不会进入分配流程。画像查询接口为 `GET /tester-profiles/{tester_id}`。

第五阶段先用 `POST /tester-profiles/{tester_id}/approve` 审核通过画像，再调用 `POST /releases/{release_id}/preview?strategy=ability`。系统会给每条用例生成候选判断，过滤核心能力不满足和证据不足的候选，在合格候选中均衡分配。预览仍需通过原有 `/releases/{release_id}/confirm` 人工确认后才写入数据库。

第六阶段支持实习生反馈。调用 `POST /releases/{release_id}/assignments/{caswid}/feedback` 提交原因，系统根据审核通过的能力画像给出可交换候选。已开始或已完成的任务会被拒绝，建议不会自动改动任务，带教仍需确认。

## V2 执行证据与画像历史

V2 增加了 `POST /releases/{release_id}/assignments/{caswid}/evidence`，用于保存日志、截图说明、执行异常和带教观察等证据。`POST /tester-profiles/{tester_id}/review` 用于记录审核人、审核结果和意见，`GET /tester-profiles/{tester_id}/history` 查看画像与审核历史。审核结果支持 `approved`、`rejected` 和 `needs_update`，画像变化有记录可追溯。

V2.1 增加 `POST /tester-profiles/{tester_id}/propose-update`，让模型根据执行证据提出画像变化建议。带教确认后调用 `POST /tester-profiles/{tester_id}/apply-update` 生成新的待审核画像版本。版本复盘接口为 `GET /releases/{release_id}/summary`，Excel 导出接口为 `GET /releases/{release_id}/export`。

后续生产化基础已加入 `GET /system/model-status` 和 `GET /system/audit-logs`。前者只显示模型提供商、模型名和密钥是否已配置，不返回密钥。后者提供关键审核操作的审计记录。

# TestPilot V0.1

面向 eLux 瘦客户机版本测试的规则基线分配系统。

运行演示：
$env:PYTHONPATH="src"
python src/testpilot/generate_demo_data.py
python -m testpilot.cli --cases data/elux_v02702_alpha1_cases.xlsx --testers data/elux_testers.xlsx --resources data/elux_resources.xlsx --output data/elux_assignment_result.xlsx

运行测试：
$env:PYTHONPATH="src"
python -m pytest -q

V0.1 已完成 Excel 导入、固定设备、版本与日期、服务器有线网络、刷机任务、目标设备、依赖排序、循环依赖检测、资源冲突、难度积分、环境状态和分配汇总。
当前分配器是规则基线，不调用大模型。V0.2 加入数据库和约束优化，V0.3 再加入 Agent。

## V0.2 出勤管理

从项目根目录运行 python -m uvicorn testpilot.api:app --app-dir src 后打开 http://127.0.0.1:8000/docs 。

- GET /testers/A/attendance/2026-12-18 查询当天可用工时。
- PUT /testers/A/attendance/2026-12-18 提交 {"available_hours": 4} 设置半天出勤，同日再次提交会更新。
- 工时范围为 0 到 8，未登记默认 8。0 表示请假，禁止当日新分配和转入。已分配的任务需要带教手动调整。
- 优先取用例日期，其次取版本日期，均为空时无法匹配请假。日期请用 YYYY-MM-DD。
- 同一天按分配后的积分除以可用小时选择负载较低者。积分只做相对比较，无法保证任务在工时内完成。

## V0.2 可选的 OR-Tools 分配策略

通过 FastAPI /docs 对尚未分配的批次调用 POST /releases/{release_id}/allocate?strategy=optimized 。省略 strategy 使用 baseline。重复分配返回 409。

PUT /testers/B/skills 提交 {"RDP":95,"Browser":70} 可更新指定模块的技能分（0 到 100），未填模块按 50 计算。
CP-SAT 在每天的候选人中排除请假和设备不匹配者。第一目标是按工时比例分摊难度积分。平局时优先匹配技能，并对按创建 ID 排序的前三个已分配批次中负责过该模块的人员每批次扣 15 分。这是可调整的初始假设。
每个日期最多求解 3 秒。超时未得到方案会提示并回退到贪心算法。共享资源仅告警，顺序借用没有精确排程。
## 批次快照

先用 testpilot.import_excel 导入完整清单，再 POST /releases 创建新批次。每次导入替换当前清单，不追加。创建批次时冻结用例、依赖、设备要求和资源需求，目标版本取 version-release_name。执行日期优先采用用例日期。重复创建相同版本和批次不会刷新快照。人员、出勤和资源库存仍按分配时的配置读取。

- GET /test_cases 查看最近导入的清单。
- GET /releases 查询批次 ID。
- GET /releases/{release_id}/cases 查看该批次用例快照。
- GET /releases/{release_id}/assignments 查看当前执行人、设备、状态及分配理由。

首次升级旧数据库时按现有用例和已知分配重建快照。旧库没有保存的历史字段、资源需求和已被覆盖的值无法自动恢复。

## Agent 工具与人工确认

启动 API 后访问 http://127.0.0.1:8000/docs 。AgentTools.registered() 只提供五个查询工具和两个预览工具。确认入口没有注册给模型。

1. 对未分配批次调用 POST /releases/{release_id}/preview，默认使用 optimized。检查 assignments、warnings 和 unassigned。
2. 对已分配任务可改用 POST /releases/{release_id}/assignments/{caswid}/preview，请求体示例为 {"new_tester_id":"B","reason":"模块轮换"}。
3. 带教核对后调用 POST /releases/{release_id}/confirm，请求体为 {"preview_id":"预览返回的编号"}。提交会重新核对数据，保存预览原案。过期、重复确认、批次不符或输入变化返回 409。存在未分配任务的方案不能提交。

预览只保存在当前进程，最多 100 份，15 分钟过期。请使用单进程本地演示。尚无身份认证，原有直接分配和换人 API 仍可直接写入，不应开放到公网。

## 任务型 Agent

[工作流](src/testpilot/workflow.py) 使用 LangGraph 编排版本检查、分配预览和反馈建议。前端直接从智能分配和反馈处理触发。为兼容已有业务调用，保留 `POST /releases/{rid}/assistant`，仅接受 `preview` 和 `feedback` 两种操作，不提供聊天。发布和转交仍需带教确认。
