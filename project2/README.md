# 项目二 · TestPilot Evaluation

用于离线比较分配策略。独立安装依赖，默认将实验数据保存在本目录的 `evaluation.sqlite3`。无需项目一的账号、数据库、密钥或在线服务。只在本机使用脱敏样本，服务不提供业务登录和鉴权。

在项目二目录下运行以下命令，可在 [API 文档](http://127.0.0.1:8002/docs) 试用。

```powershell
uv run uvicorn evaluation.api:app --host 127.0.0.1 --port 8002
```

| 操作 | 接口 |
|---|---|
| 对照预期人员，检查正确率、漏分、重复、额外用例 | POST /benchmarks/run |
| 查看评测记录 | GET /benchmarks |
| 根据错误生成待人审的规则建议 | GET /benchmarks/{benchmark_id}/improve |
| 将两次结果分别作为 baseline 和 candidate 提交对比，另传实验名 name | POST /benchmarks/compare |
| 查看对比历史 | GET /benchmarks/experiments |

评测请求示例

```json
{
  "name": "demo",
  "cases": [{"caswid": "C1", "expected_tester_id": "T1"}],
  "assignments": [{"caswid": "C1", "tester_id": "T2"}]
}
```

该例用例完整，人员不符，正确率为 0。当前基线假定每条用例只有一个标准人选，多人都合适的场景需要另行定义指标。RSI 目前只生成建议，不会自动训练、修改项目一或发布策略。长期公平、成长评测和自动迭代留在项目二规划中。

原数据库已有的实验表原样保留。服务不会读取业务数据库，也不会自动导入旧数据。运行 `uv run python -m pytest -q` 可验证独立数据存储与接口。
