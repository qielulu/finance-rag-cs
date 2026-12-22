# Phase 2 evaluation preparation

本目录只准备评估资产，不修改冻结的 `eval/questions.jsonl`、`eval/tool_cases.jsonl`、`eval/smoke/**`、`eval/archive/**`、`eval/run_eval.py` 或旧报告。

## 文件

- `core_questions.jsonl`：40 条核心题；前 25 条逐题迁移冻结语义并登记为 development，后 15 条为有证据的新 holdout 题。
- `tool_cases.jsonl`：冻结 25 条工具/注入题的丰富副本，加 10 条多轮、身份边界和转人工 holdout 用例。
- `functional_cases.jsonl`：36 条 v2.0 功能/安全验收用例，均为离线可审阅规格；不代表已经对服务执行。
- `phase2_manifest.json`、`source_locks.json`：计数登记、来源范围与冻结文件 SHA-256。
- `validate_data.py`：离线 schema、引用、计数、冻结哈希校验。
- `run_ragas.py`：默认 `--dry-run`；只有显式 `--run` 才调用 RAGAS/模型。
- `export_langfuse.py`：默认 dry-run；只有显式 `--run` 才只读 API，输出固定脱敏。
- `fixtures/langfuse_export_fixture.json`：无真实标识/密钥的离线 fixture。
- `test_phase2_eval.py`：不请求服务的脚本与脱敏单测。

## 离线命令

```powershell
uv run python eval/phase2/validate_data.py
uv run python eval/phase2/run_ragas.py --help
uv run python eval/phase2/run_ragas.py --dry-run
uv run python eval/phase2/export_langfuse.py --help
uv run python eval/phase2/export_langfuse.py --dry-run
uv run python eval/phase2/export_langfuse.py --fixture eval/phase2/fixtures/langfuse_export_fixture.json --dry-run
uv run pytest eval/phase2/test_phase2_eval.py -m "not integration" -q
```

`run_ragas.py --run` 与 `export_langfuse.py --run` 必须在用户确认后执行。输出只允许写到 `eval/phase2/reports/<tool>/<run-id>/`，不能覆盖旧 `eval/report.*` 或 `eval/tool_report.*`。

## 数据边界

- 可回答题的 `reference_contexts` 只引用 `data/seed/manifest.json` 中 19 份已入库文件。
- 两份留测资料概要不作为任何证据；拒答、天气与闲聊题明确登记为无 KB 依据。
- `ground_truth` 只写从本地原公告核对到的事实。`R1`–`R5` 全部称为“知识库标注”，不冒充官方适当性评级。
- 查询中的 `selected_products`、`dialogue_state`、`account_id`、工单内部字段不得被误写为公共 API 允许字段；功能用例把禁止项放进安全断言。
