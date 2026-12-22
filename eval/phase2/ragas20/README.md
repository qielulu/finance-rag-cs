# Phase 2 · 纯 RAG 20 题考卷（ragas20）

本目录是评估优化 P0 的独立考卷，**不修改** `eval/phase2/exam25/**`、旧 run、`source_locks.json`、`phase2_manifest.json` 或 `data/seed/manifest.json`。

## 构成与边界

- 20 条全部为 `category=answerable`、`expected_intent=product_qa`、`expected_refused=false`、`expected_answer_source=kb`；不混入拒答、天气、通用、闲聊。
- `P2-Q001`..`P2-Q014`：原样取自 `eval/phase2/exam25/exam_25_ragas.jsonl`（仅追加 `evidence_status`/`source_document`/`source_type` 字段，其余字段逐项一致）。
- `P2-Q041`..`P2-Q046`：新增题，主题为消费行业股票A管理费与托管费、消费行业股票A投资范围与业绩比较基准、蓝筹精选混合A管理费与托管费、纯债债券A申购费与赎回费、增强回报债券A投资范围与业绩比较基准、货币A销售服务费。
- **不使用 holdout `P2-Q026`..`P2-Q040`**，新增题面与任何 holdout 题面不完全相同（由 `validate_ragas20.py` 自动校验）。
- 证据 allowlist 为当前已入库 20 份文档（原 19 份 + 消费行业股票A资料概要）；`易方达沪深300ETF联接A-基金产品资料概要更新-20261130.pdf` 未入库，不得引用。独立 manifest 见 `manifest.json`（含 20 份文件 SHA-256）。

## 文件

| 文件 | 说明 |
|---|---|
| `new_questions.jsonl` | 6 条新增题的题面、ground_truth_curated、reference_contexts 等（qwen-plus 生成前源数据） |
| `make_exam_20.py` | 生成 `exam_20.jsonl`、`exam_20.csv`（UTF-8 BOM）、`exam_20_ragas.jsonl`、`meta.json`；对 6 条新题用 qwen-plus（temperature=0，仅依据 reference_contexts）生成 reference_answer_qwen_plus |
| `build_manifest.py` | 生成 20 份文档 allowlist/哈希 `manifest.json` |
| `validate_ragas20.py` | 离线校验 20 行/ID/字段/旧题一致/holdout 未污染/allowlist/落盘一致性 |
| `collect_predictions.py` | 包装 `exam25/collect_predictions.py`，默认考卷 `exam_20.jsonl`、输出 `ragas20/runs/<run-id>`、服务 `http://localhost:8002` |
| `build_context_v3.py` | 复用 `pure-rag20-v1/predictions.jsonl`（不重新采集、不改答案），按 `source=kb` 引用的 `chunk_id` 只读查询 Mongo `chunks` 取完整 `text` 重建 `retrieved_contexts`（`context_scope=cited_full_chunks_v3`），保留旧 snippet 与逐 chunk 元数据/哈希；缺失 chunk 记录 `context_errors` 且拒绝静默回退 snippet |
| `run_ragas_20.py` | 复用 `eval/phase2/run_ragas.py`（裁判 qwen3.8-flash、本地 BGE-M3 串行锁、硬超时/有限重试/指标级错误捕获），数据集指向 `exam_20_ragas.jsonl` |
| `build_score_rag20.py` | 合并考卷/预测/RAGAS 报告为 `score_rag20.csv`（20 题全覆盖，缺项留空不填 0） |
| `build_baseline_rag20_summary.py` | 生成脱敏 `baseline_rag20_summary.json/.md`（v3 摘要包含 context_scope/长度统计/与 v1 对比） |
| `runs/<run-id>/` | 预测、meta、评分表、基线摘要等运行产物（`pure-rag20-v1` 为有效外部阻塞基线；`pure-rag20-v2` 仅保留复用 v1 预测后按用户要求终止的重跑证据，无 `ragas_report`；`pure-rag20-v3` 为 full-chunk 上下文口径预测，RAGAS 运行被用户叫停、未生成报告，仅保留预测/上下文 meta 与尝试状态） |

## 命令

```powershell
uv run --no-sync python eval/phase2/ragas20/build_manifest.py
uv run --no-sync python eval/phase2/ragas20/make_exam_20.py
uv run --no-sync python eval/phase2/ragas20/validate_ragas20.py

uv run --no-sync python eval/phase2/ragas20/collect_predictions.py --run-id pure-rag20-v1

# v3: 复用 v1 预测，仅用只读 Mongo chunks 重建完整 cited chunk contexts
uv run --no-sync python eval/phase2/ragas20/build_context_v3.py --run-id pure-rag20-v3

uv run --no-sync python eval/phase2/ragas20/run_ragas_20.py --run `
  --predictions eval/phase2/ragas20/runs/pure-rag20-v3/predictions.jsonl `
  --run-id pure-rag20-v3 --evaluator-model qwen3.8-flash `
  --judge-timeout-seconds 120 --judge-max-attempts 3 --judge-retry-backoff-seconds 1.5 `
  --max-concurrency 2 --allow-incomplete

uv run --no-sync python eval/phase2/ragas20/run_ragas_20.py --run `
  --predictions eval/phase2/ragas20/runs/pure-rag20-v1/predictions.jsonl `
  --run-id pure-rag20-v1 --evaluator-model qwen3.8-flash `
  --judge-timeout-seconds 90 --judge-max-attempts 3 --judge-retry-backoff-seconds 1.5 `
  --allow-incomplete

uv run --no-sync python eval/phase2/ragas20/build_score_rag20.py `
  --run-id pure-rag20-v1 `
  --ragas-report eval/phase2/reports/ragas/pure-rag20-v1/ragas_report.json
```

## P0 裁判完整性口径

- 裁判模型固定 `qwen3.8-flash`，本地 BGE-M3 embedding 保持串行锁，`max_concurrency <= 2`（默认 2）。
- 单请求硬超时默认 90 秒（上限 120 秒，`asyncio.wait_for` 强制），SDK 自身重试置 0。
- 每个指标请求最多 3 次尝试，线性退避；仅记录异常类型名，不记录异常正文/请求头/URL。
- 单指标失败记录在逐题 `metric_errors`（含 `error_type`/`attempts`/`attempt_error_types`/`timeout_seconds`）与 `metric_attempts`，其余指标照常记录；缺失保持 missing，不补 0、不删题、不删指标。
- 报告输出只允许位于 `eval/phase2/reports/ragas/<run-id>/`；旧 `baseline-v22-20261222` 只读不覆盖。门槛未冻结。
