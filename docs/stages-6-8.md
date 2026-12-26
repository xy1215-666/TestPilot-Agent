# TestPilot 第六至八阶段交付说明

双击项目根目录的 start_testpilot.bat 或 start_testpilot_v2.bat。两者都指向 http://127.0.0.1:8001/app/ 和 data/testpilot_collab.db。旧数据库 testpilot_v02.db 独立保留。开发启动器只监听本机，开启身份验证并启用演示账号。

## 第六阶段 · 服务和数据

- 身份校验、用例分析、测评接口分别放在 src/testpilot/routers 下。请求结构在 schemas，分析和评分逻辑在 services，数据库连接与模型调用在 core，预览持久化在 repositories。旧业务接口仍有一部分保留在 api.py。
- SQLite 沿用已有表，启动时用 SQLAlchemy 和 Alembic 执行增量迁移。v678 新增分配预览、用例分析历史、批量进度三张业务表。当前版本不执行删除历史的降级，回退要使用匹配的备份和旧代码。
- 协作分配仅选有学生账号且画像审核通过的执行人。历史执行人没有可靠对应关系时保留旧编号，不能把旧成绩归给新学生。
- 分配审核页生成预览后，同一浏览器标签页可在 15 分钟内恢复。服务端保存候选方案，手动调整和原因保存在当前标签页。最多保留 100 份预览。确认时复查输入，过期、重复提交或输入变化都会拒绝。
- PostgreSQL 使用 TESTPILOT_DB 指向独立 PostgreSQL 数据库，格式为 postgresql+psycopg://用户名:密码@主机:端口/库名。设置 TESTPILOT_DATA 存放附件，用 uv run python -m uvicorn testpilot.api:app --app-dir src 启动，并显式设置 TESTPILOT_AUTH_REQUIRED=1 和 TESTPILOT_DEV_MODE=0。演示 BAT 固定使用 SQLite。PostgreSQL 通过兼容层执行旧 SQL，首次启动在新库建表。没有把现有 SQLite 数据复制到 PostgreSQL。SQLite 备份脚本不适用于 PostgreSQL。

## 第七阶段 · 版本与用例

- 创建版本会按规则分析，优先复用相同内容的带教结论。查看分析可核对原文字段、难度、风险、模块、核心与辅助能力。展开修改并确认能力要求，填写理由保存。历史可比较相同用例编号在不同版本的原文字段。
- 单条可调用模型，批量模型分析会记录进度，离开页面后暂停，回到原版本可继续、重试失败项。每次处理一条，同一批次建议由一位带教操作。已人工确认的结论优先。模型缺少可靠依据时分配预览回到规则判断并提示。
- 本机使用 Qwen2.5 0.5B GGUF 和 node-llama-cpp。模型从限定值中选能力、难度、风险和证据字段，后端从原文取引用。模块由用例及依赖关系提供。模型可能误判，结果不能证明真实水平。远程服务未实测，支持通过 TESTPILOT_PROVIDER 选择 offline、qwen-cpu、local、ollama、compatible、deepseek、openai、openrouter 等。兼容服务用 TESTPILOT_LOCAL_URL、TESTPILOT_MODEL、TESTPILOT_COMPATIBLE_KEY。第三方服务可能接收用例和答题文本并产生费用。

## 第八阶段 · 能力测评与学生画像

- 带教可选快速 6 题、综合 12 题或模型选材组卷。综合卷六个维度各两题，覆盖选择、场景、设计、排障、实操和缺陷编写。模型从各维度候选用例中选材，系统套用题型模板。主观题可单独生成新题建议，采用后仍要核对评分要点并保存，发布后锁定。
- 学生作答后，选择题按选项，主观题可用规则初评或模型定位答题证据。模型使用前 1000 字中的前 8 个非空句子，完整作答保留供人工复核。字面命中与模型不一致时会标注。否定句和堆砌关键词可能误判。实操题保留待核验，带教确认后手动选择等级并说明依据。未核实可保留证据不足，可能导致相关任务待处理。
- 学生与画像展示日期、来源、作答依据、六维历史和按实际执行人归属的模块实践。学生只能看自己的已审核画像。完成量和缺陷数不直接决定等级。

## 验证范围

- scripts/run_checks.ps1 通过 92 项测试、Python 编译与前端语法检查。
- scripts/browser_check.py 在临时 SQLite 库使用本地 Qwen，覆盖单条分析、带教修正、模型选材、一道主观题建议、一份模型初评、五人答卷与审核、150 条任务、恢复预览、换人、附件和 Excel 导出。另在临时 PostgreSQL 17 库以离线模式跑通双端流程。测试数据不能代表真实分配准确率。
- scripts/container_check.py 验证容器身份验证、备份、重启持久化。现有协作库已备份并核对原表记录数和 SQLite 完整性。
