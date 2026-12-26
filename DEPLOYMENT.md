# TestPilot 第四、第五阶段交付与部署

## 当前入口

- 双击 [start_testpilot_v2.bat](start_testpilot_v2.bat)，浏览器打开 [协作版](http://127.0.0.1:8001/app/)。当前机器已经启动。使用本地带教账号和学生邀请码登录。
- 协作版使用 data/testpilot_collab.db，首次部署从 data/backups/testpilot-20261226-122958.db 复制，已有 72 条任务。data/testpilot_v02.db 是原服务使用的库。两者互相独立，后续请统一使用新版。原服务的静态页面可能已更新而后端仍在运行旧代码。
- BAT 启动的是本机开发环境。不要向公网开放演示账号。首次从其他机器检出仓库时，数据库和模型均不随 Git 分发。

## 第四阶段验收

1. 带教发布测评，学生在消息中心看到新试卷。交卷后带教收到通知。两端消息按角色和账号隔离，导航每 12 秒更新最近 100 条的未读数。点击消息跳到对应模块，打开的表单不会自动被覆盖。
2. 发布分配后，每人收到本版任务数量。学生提交反馈后，带教在「学生反馈」点「调整任务」，先看候选人和匹配依据，再确认。换人、反馈处理、双方通知一起提交。数据已变化的请求需要刷新。
3. 学生执行任务后，在「学生与画像」选对应学生，找到「执行记录与画像调整」，点「引用记录」，选择维度、等级并填写行为依据。建议待审期间保留最近通过的版本，通过后才用于新一轮分配。已发布的任务不会被自动改写。仅新增执行记录有可靠的执行人快照，未倒推旧记录的作者。Blocked 不参与该调整流程。
4. 并发用例覆盖多次发布、重复提交、同一版画像调整和反馈换人。SQLite 和进程内预览适合单服务实例，不支持多进程共享预览。

## 第五阶段验收

在「分配审核」选择版本，点击「检查版本」或「生成分配预览」。LangGraph 根据操作检查版本、核对画像、汇总进度，按需调用 OR-Tools 匹配或筛选反馈接手人。预览不写入任务，带教确认才发布。

本机安装 Qwen2.5-0.5B-Instruct Q4_K_M 和 node-llama-cpp。勾选本地模型时，程序以 CPU 运行一次推理，从当前业务状态允许的建议中选择一项。模型只收到汇总数字和可选建议，不能修改数字、画像或任务。未勾选时不调用模型。模型忙碌或不可用时保留本地规则结果。模型来源为 [ModelScope Qwen 官方仓库](https://modelscope.cn/models/Qwen/Qwen2.5-0.5B-Instruct-GGUF)，安装脚本核对 SHA-256。

Windows x64 重装本地模型需要 Node.js 和 npm。执行以下命令后重新启动协作版。本机已安装，无需重复运行。

~~~powershell
powershell -ExecutionPolicy Bypass -File scripts/install_local_model.ps1
~~~

可选的 OpenAI 兼容服务通过 TESTPILOT_PROVIDER、TESTPILOT_MODEL 和服务商环境变量配置。local 指向 TESTPILOT_LOCAL_URL，默认 http://127.0.0.1:11434/v1。qwen-cpu 仅用于本地助手的受限建议，无法替代自由对话和结构化阅卷所需的外部模型。未验证付费模型、企业 Jira 或实际团队网络。

## 容器部署

Docker Compose 默认仅监听本机 8000。已有服务占用时另选端口。容器使用独立卷和离线规则，不包含演示账号、主机数据库、模型文件或密钥。

~~~powershell
$env:TESTPILOT_PORT='8010'
docker compose up -d --build
docker compose exec testpilot python scripts/create_admin.py
docker compose exec testpilot python scripts/backup_database.py
~~~

首次创建带教后由带教创建学生。按实际网络配置 TESTPILOT_BIND。跨设备使用前需要配置受信任的 HTTPS 入口、防火墙和访问范围。保留单个 Uvicorn 进程。备份脚本只备份 SQLite，附件目录 data/evidence 需要一起备份。

## 复验命令

~~~powershell
powershell -ExecutionPolicy Bypass -File scripts/run_checks.ps1
$env:TESTPILOT_PROVIDER='qwen-cpu'
uv run --no-project --with playwright --with openpyxl python scripts/browser_check.py
.venv/Scripts/python scripts/container_check.py
$env:TESTPILOT_DB='data/testpilot_collab.db'
.venv/Scripts/python scripts/backup_database.py
~~~

本轮 86 项自动化测试通过。Chrome 用独立数据库模拟一名带教、五名学生和 150 条用例，验证本地模型、发布、提醒、换人、执行、画像复核和 Excel 导出。容器验收使用临时 Compose 项目，验证登录、未授权访问、备份完整性和重启持久化，结束后清理测试卷。
