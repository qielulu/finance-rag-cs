# Worker M 报告 · 评估上下文口径修正（v3 上下文重建）与 RAGAS v3 止损收口

## 0. 结论与当前状态

- 分支：`feat/rag20-context-fix`（base 含契约 v2.4 与任务书 `3bcee51`）。
- **已完成**：新增 `eval/phase2/ragas20/build_context_v3.py`，复用 `pure-rag20-v1`
  预测（20 题答案/citations/trace_id/latency 原样），按 `source=kb` 引用的 `chunk_id`
  只读查询 Mongo `finance_rag.chunks` 取完整 `text`，产出
  `eval/phase2/ragas20/runs/pure-rag20-v3/{predictions.jsonl,meta.json}`。
  `context_scope = cited_full_chunks_v3`；45 条被引用 kb citation 全部解析为完整 chunk
  文本（43 个唯一 chunk_id，跨题重复 2 个），`context_errors = 0`，无 snippet 回退；
  P2-Q013 保持 0 引用/0 上下文（如实 `missing_contexts`）。
- **未完成（止损收口）**：v3 RAGAS 使用 `qwen3.8-flash` + 本地 BGE-M3，硬超时 120s、
  最多 3 次尝试、全局在飞 judge ≤2、`--allow-incomplete`，本地时间 20:22:12 启动，
  21:13:56 被用户/协调侧终止（`EXIT=127`），运行约 51 分钟；日志统计 231 次 HTTP 请求
  （225×200、6×400，非 400 突发）。**未生成 `ragas_report.json/.md`、无 v3 各项指标分数、
  无 `score_rag20.csv` / `baseline_rag20_summary`；不作为评分结果。**
- v1 原样保留（仍为唯一有效但含外部阻塞/缺项的 RAGAS 报告）；v2 终止证据原样保留；
  未修改任何业务/契约/配置/数据/服务/旧 `exam25/**`/旧 `baseline-v22-20261222*`。
- v3 尝试状态与脱敏 HTTP 证据保留在
  `eval/phase2/ragas20/runs/pure-rag20-v3/v3_ragas_attempt_status.json`。

## 1. 背景

Worker L 报告 §4 指出：`exam25/collect_predictions.py` 的 `contexts_from_citations`
把响应 `citations[].snippet` 直接作为 `retrieved_contexts`；而
`processor/query_processor/compliance.py` 的 `make_snippet` 固定截断 200 字符 + `…`，
且只包含答案实际引用的 chunk。v1 的 `retrieved_contexts` 因此全部 ≤201 字符（38/45
条为 201 字符截断），Context Precision/Recall 包含明显测量口径偏差，不能直接归因为
业务检索失败。本轮只修正评估输入口径并复用 v1 预测，不重跑业务、不改答案/题面/ground
truth、不重采。

## 2. v3 上下文口径定义与实现

### 2.1 口径

- `context_scope = cited_full_chunks_v3`：
  对每条 v1 预测的 `citations[]`，按引用顺序仅处理 `source == "kb"` 且带 `chunk_id` 的
  引用；用 `chunk_id` 只读查询 Mongo `chunks` 集合（`_id` / `text`，经
  `config.settings` 的 `MONGO_URL` / `MONGO_DB_NAME` 连接，仅执行 `find`，无任何写操作），
  将该 chunk 的完整 `text` 按引用顺序写入 `retrieved_contexts`。
- **元数据 header：不注入（`include_metadata_header = false`）**。RAGAS 的
  `reference_contexts.excerpt` 是 chunk 正文证据；`risk_level` 等元数据在导入阶段可能由
  规则推断而非正文明确出现（例如 P2-Q006 完整 chunk 正文无 `R3`，`risk_level=R3` 仅在
  元数据中；`c_metadata.py` 存在“未在文中标注时按规则推断”的路径）。若把元数据写进
  context 正文，LLM 裁判可能把非正文信息当作上下文事实。元数据改在独立字段
  `retrieved_context_meta` 记录，便于审计与对照。
- **仅引用 chunk，不含未引用 rerank top-5**：v1 预测文件未保存 rerank top-5 chunk_id；
  虽然 trace 的 rerank span output 设计上含 `chunk_ids`，但取得它需要逐条读取 Langfuse
  API/导出，超出本任务边界（禁止 Langfuse 批量导出）。因此 v3 明确限定为“全部被引用
  kb chunk 的完整文本”，未引用 top-5 的局限记录在 `meta.json.limitations` 与报告。
- 每条输出的附加字段：
  - `retrieved_context_snippets`：v1 旧口径 snippet 列表（逐题与 v1
    `retrieved_contexts` 完全一致，作对照）；
  - `retrieved_context_meta`：每条 context 的 `chunk_id`、`doc_id`、`filename`、
    `section_path`、`risk_level`、`product_name`、`title`、`chunk_index`、`text_length`、
    `text_sha256`、`snippet_length`、`source`（`mongo:finance_rag.chunks`）等；
  - `retrieved_context_scope`、`retrieved_context_source`、`context_errors`。
  - 原有答案、`citations`、`trace_id`、`latency_ms`、`answer_source` 等字段保持不变。
- 缺失/失败处理：`chunk_id` 缺失、Mongo 查不到 chunk 或 chunk 文本为空时，写入
  `context_errors` 且**不会**回退 snippet 冒充完整 chunk；`run_build` 会写
  `context_errors.json` 并返回非 0，不产出 `predictions.jsonl`。实际 v1 数据未触发错误。

### 2.2 context_source 覆盖统计

| context_source | 条数 | 说明 |
|---|---:|---|
| `citation_fulltext`（Mongo `chunks.text`） | 45 | 19 道有引用题的 45 条 kb citation；43 个唯一 chunk_id |
| `trace_chunk_ids`（rerank top-5/trace） | 0 | 未纳入（缺存储、未做 Langfuse 读取/导出） |
| `fallback`（snippet 兜底） | 0 | 未使用；缺失会报错而非静默回退 |
| `context_errors` | 0 | 45/45 全部命中 Mongo chunk；P2-Q013 无 citation，0 上下文 |

- 20 题中 19 题有上下文，1 题无上下文：`P2-Q013`（v1 多产品比较误入单选澄清，0 引用；
  v3 不伪造上下文，仍会被 RAGAS precheck 记为 `missing_contexts`）。
- 跨题重复引用的 2 个 chunk_id：`2f8ddf409457422ba7b5e6fdedaa4f29:0001`（2 次）、
  `61e71a04c300495ea8c237885b860e94:0006`（2 次）；题内无重复。

### 2.3 修复前后上下文长度/来源对比

来源：`runs/pure-rag20-v1/predictions.jsonl`（规范 LF SHA-256：
`55b7209dc20a1438f3800780f74c0cf742c740d88365520fe314eaf434542be2`）与
`runs/pure-rag20-v3/meta.json`。

| 口径 | 条数 | total 字符 | mean | p50 | p95 | min | max | 备注 |
|---|---:|---:|---:|---:|---:|---:|---:|---|
| v1 snippet（旧） | 45 | 8,425 | 187.2 | 201.0 | 201.0 | 40 | 201 | 38 条截断到 200+`…` |
| v3 full chunk（新） | 45 | 27,796 | 617.7 | 580.0 | 1133.0 | 40 | 1155 | 同一 45 条引用，citation 顺序/数量保持 |

逐题示例（均来自 `meta.json.per_question`）：

| 题 | snippet 长度 | full chunk 长度 | 观察 |
|---|---|---:|---|
| P2-Q006 | 201 | 1133 | 投资范围/业绩基准完整文本进入 context；`R3` 仅 metadata，未注入正文 |
| P2-Q007 | 201/201/105 | 1008/247/105 | 费用表/费率条款完整文本；短 chunk 保持原短 |
| P2-Q009 | 201/105 | 1155/109 | 完整表含 10 只重仓股（旧 snippet 只露出首行贵州茅台）；`section_path` 仍为导入侧 5.2.1 |
| P2-Q010 | 201 | 777 | 完整本节含 A/C/Y 三个精确净值（旧 snippet 只到表头） |
| P2-Q012 | 201×4 | 263/294/711/496 | 4 条引用 chunk 完整文本 |
| P2-Q013 | 0 | 0 | 无引用/无上下文，未回填 |

### 2.4 预测哈希与不可变性

- 源 v1 预测未被修改：规范 LF SHA-256
  `55b7209dc20a1438f3800780f74c0cf742c740d88365520fe314eaf434542be2`
  （工作树 CRLF 原始字节哈希 `40bf8db9...` 亦记入 meta）；v1 逐题答案、citations、
  trace_id、latency 与 v3 逐项一致（离线测试断言）。
- v3 预测文件 SHA-256：`fcccf5894e9ba5953d4fafd44686cd5f4d2a0ccb83a7acdce587bfa45cfc07ff`。
- `meta.json` 含 `context_scope`、定义、来源（`mongo:finance_rag.chunks`、只读）、
  长度统计、去重/重复 chunk、逐题 `chunk_ids`/`chunk_text_sha256`/长度、缺失/错误计数、
  限制与脱敏声明；不包含密钥、cookie、账号 ID、完整请求头或原始敏感 trace。

## 3. 代码与测试

- 新增 `eval/phase2/ragas20/build_context_v3.py`：上下文重建脚本（可注入 chunk loader
  便于离线测试；默认只读 Mongo；拒绝写入非空输出目录；拒绝把 snippet 当 full chunk）。
- 增强 `eval/phase2/ragas20/build_score_rag20.py`：`score_rag20.csv` 增加
  `citation_count` / `context_scope` / `context_errors` 列（缺失仍留空，不填 0）。
- 增强 `eval/phase2/ragas20/build_baseline_rag20_summary.py`：摘要新增
  `context_scope` 段（口径/长度统计/限制/源预测哈希）与“预测复用说明”；外部阻塞结论
  改为按当前 run 动态生成，并保持与上一 run 的对比表结构；未改动 v1 已提交摘要。
- `eval/phase2/ragas20/README.md`：补充 v3 口径与命令。
- `eval/phase2/test_phase2_eval.py`：新增 5 个离线测试（不连真实 Mongo/网络）：
  1. full chunk 取代 200 字符 snippet、citation 顺序/数量保持、旧 snippet 保留、
     answer/citations 不变、metadata header 不注入；
  2. chunk 缺失记录 `context_errors`、不静默回退 snippet、不写 predictions；
  3. `chunk_id` 缺失报错不伪造；
  4. `run_build` 写 meta/哈希/context_scope，不改 v1 源文件，非空目录拒绝覆盖；
  5. 实际 v3 产物与 v1 逐题一致性断言（存在时运行）。
- 既有 v1 资产断言（20/20、allowlist 20、holdout 0 等）未改变。

## 4. 命令与离线验证结果

```text
$ uv run --no-sync python scripts/check_health.py
[OK  ] import: http://localhost:8001/api/health -> 200 {"status":"ok","service":"import-server"}
[OK  ] query: http://localhost:8002/api/health -> 200 {"status":"ok","service":"query-server"}
# 运行前（20:21 左右）与收口时（RAGAS 终止后）均 200 OK；全程未重启/杀 8001/8002

$ uv run --no-sync python eval/phase2/ragas20/build_context_v3.py --run-id pure-rag20-v3
{"context_errors": 0, "context_scope": "cited_full_chunks_v3", "contexts_total": 45,
 "unique_chunk_ids": 43, "predictions_sha256": "fcccf5894e9ba5953d4fafd44686cd5f4d2a0ccb83a7acdce587bfa45cfc07ff", ...}

$ uv run --no-sync python eval/phase2/ragas20/run_ragas_20.py \
    --predictions eval/phase2/ragas20/runs/pure-rag20-v3/predictions.jsonl \
    --run-id pure-rag20-v3 --evaluator-model qwen3.8-flash
（dry-run）eligible_dataset_rows=20, ready_rows=19, precheck_failures=1（P2-Q013），executed=false

$ uv run --no-sync python eval/phase2/validate_data.py
[PASS] Phase 2 evaluation data
{"core": {"answerable": 27, ...}, "core_splits": {"development": 25, "holdout": 15},
 "frozen_lock_files": 11, "functional": {...}, "included_corpus_documents": 19, ...}

$ uv run --no-sync python eval/phase2/ragas20/validate_ragas20.py
[PASS] pure RAG20 exam
{"allowlist_documents": 20, "existing_rows": 14, "holdout_ids_used": 0, "new_rows": 6,
 "records": 20, "unique_ids": 20}

$ uv run --no-sync pytest eval/phase2/test_phase2_eval.py -q
26 passed in 0.23s

$ uv run --no-sync pytest -m "not integration" -q
847 passed, 78 deselected in 29.84s
```

## 5. RAGAS v3 尝试与止损状态

- 命令（显式 v3 预测、新 run-id、120s 硬超时、3 次尝试、1.5s 退避、并发 2、
  不使用 `--overwrite`）：

```text
uv run --no-sync python eval/phase2/ragas20/run_ragas_20.py --run \
  --predictions eval/phase2/ragas20/runs/pure-rag20-v3/predictions.jsonl \
  --run-id pure-rag20-v3 --evaluator-model qwen3.8-flash \
  --judge-timeout-seconds 120 --judge-max-attempts 3 \
  --judge-retry-backoff-seconds 1.5 --max-concurrency 2 --allow-incomplete
```

- 运行窗口：本地 `2026-12-22T20:22:12+08:00` 至 `2026-12-22T21:13:56+08:00`
  （约 51 分钟）；BGE-M3 冷加载约 17.3s（日志仅说明本地 embedding 完成加载）。
- 脱敏 HTTP 统计（来自本地临时日志，未提交；不包含密钥/cookie/账号/请求头/请求体/URL）：
  **231 次请求：200×225、400×6**。6 次 400 分散在 20:33、20:36、20:54、20:55、
  20:58、20:59（每次 1 条，对应 `BadRequestError`/`InstructorRetryException` 日志），
  **不是 v1 式单分钟 152 次 400 突发**；其余请求均为 200，但整体响应偏慢（约 4–10 次/分钟）。
- 终止：用户/协调侧在约 21:13 本地时间终止进程（`EXIT=127`），要求立即止损。
  **未写出 `ragas_report.json/.md`，`eval/phase2/reports/ragas/pure-rag20-v3/` 不存在；
  无 v3 五项指标 mean/min/max/observed/missing，无 `score_rag20.csv`、无
  `baseline_rag20_summary.json/.md`。** 证据见
  `runs/pure-rag20-v3/v3_ragas_attempt_status.json`（含逐分钟状态计数、log 哈希、预测哈希）。
- 本轮未再重跑、未发起任何新的 RAGAS/裁判请求；未换裁判模型/embedding、未提高并发。

## 6. v1 评分基准与外部阻塞结论（只读引用）

v1 仍为唯一有效（含外部阻塞与缺项）的 RAGAS 报告：
`eval/phase2/reports/ragas/pure-rag20-v1/ragas_report.{json,md}`。

- eligible 20、ready/scored 19、precheck `missing_contexts` 1（P2-Q013）；19 条进入评分
  样本中 14 条含 `metric_errors`；缺失均保持 missing，未填 0、未删题/指标、未改
  ground_truth、门槛未冻结。

| 指标 | v1 mean | observed | 按 eligible 20 计 missing | 说明 |
|---|---:|---:|---:|---|
| faithfulness | 0.458095 | 5 | 15 | 14/19 含 metric_errors |
| answer_relevancy | 0.956000 | 9 | 11 | 同上 |
| answer_correctness | 0.547398 | 6 | 14 | 同上 |
| context_precision | 0.787037 | 9 | 11 | 旧 snippet 口径 + 缺项 |
| context_recall | 0.647619 | 10 | 10 | 旧 snippet 口径 + 缺项 |

- v1 外部阻塞证据（已提交在 `runs/pure-rag20-v1/http_evidence.json`）：263 次 HTTP
  （110×200、153×400，其中 152 次 400 集中在本地 19:26 一分钟内）+ 90s 硬超时；
  v2 尝试复用 v1 预测后按用户要求终止、无报告，原样保留在 `runs/pure-rag20-v2/`。
- **v3 与 v1 指标对比：不可用**——v3 没有生成 RAGAS 报告/任何指标值，因此无法给出
  mean/observed/missing 对比，也不伪报完整或推断分数。待外部裁判稳定且用户批准后，
  再用新 run-id 评估 full-chunk contexts 对 CP/CR 的影响。

## 7. P2-Q013 说明

- v1 预测中 P2-Q013 为多产品澄清早退：`answer_source=kb`、`refused=false`、
  `citations=[]`、`retrieved_contexts=[]`、`latency_ms=0`。
- v3 复用 v1 预测且未重新采集，因此 Q013 仍为 0 引用、0 上下文、`context_errors=[]`；
  未伪造/回填上下文；RAGAS dry-run 如实计入 `precheck_failures=1`（`missing_contexts`）。
- Q013 业务修复由平行 Worker N 负责；本任务未触碰其 worktree/分支或业务代码。

## 8. 遗留与后续建议

1. **v3 无 RAGAS 分数**：需在用户批准后以新 run-id 重跑；门槛未冻结，v1 缺项与 v3
   未完成均不得当作最终质量结论。
2. **降低请求量/提高可控性（建议，本轮未做）**：RAGAS 单题五项指标会展开约 9+contexts
   个 judge 请求（AnswerRelevancy strictness=3、AnswerCorrectness 多步、ContextPrecision
   逐 context 等），本轮 ~51 分钟仍未结束。后续可经批准后采用：更小批次/分指标运行、
   仅跑目标指标、或在明确审批下更换更快裁判/降低 strictness；不得提高并发或静默删指标。
3. **未引用 rerank top-5**：v3 仅覆盖被引用 chunk 全文；若后续需要 top-5 全量口径，
   需在采集侧持久化 rerank top-5 chunk_id（或经批准读取 Langfuse trace）并新建口径/
   run-id，不能覆盖 v1/v2/v3 已有产物。
4. **Q013**：待 Worker N 修复并重启服务后，新的采集 run 才可能获得 Q013 引用与上下文；
   v3 复用 v1 预测无法反映 Q013 修复。
5. **元数据口径**：本报告显式选择不注入 `risk_level` 等 metadata header；如未来评估
   需要将元数据作为可观测事实，应另立口径并标注，不与 `cited_full_chunks_v3` 混用。

## 9. 所有权、脱敏与提交

- 本轮仅允许路径内改动：
  - 新增 `eval/phase2/ragas20/build_context_v3.py`
  - 新增 `eval/phase2/ragas20/runs/pure-rag20-v3/predictions.jsonl`、`meta.json`、
    `v3_ragas_attempt_status.json`
  - 修改 `eval/phase2/ragas20/build_score_rag20.py`、
    `eval/phase2/ragas20/build_baseline_rag20_summary.py`、
    `eval/phase2/ragas20/README.md`、`eval/phase2/test_phase2_eval.py`
  - 新增本报告 `docs/reports/worker-m-eval-context.md`
- 未修改：`processor/**`、`web/**`、`contracts/**`、`config/**`、`utils/**`、
  `scripts/**`、`data/**`、`pyproject.toml`、`uv.lock`、`.env*`、数据库/Milvus/MinIO、
  `eval/phase2/exam25/**`、`pure-rag20-v1/**`、`pure-rag20-v2/**`、
  `eval/phase2/reports/ragas/**`、`source_locks.json`、`core_questions.jsonl`、
  `phase2_manifest.json`、`validate_data.py` 既有校验口径。
- 脱敏：v3 预测/meta/状态/本报告均不含密钥、密码、cookie、account_id、完整请求头或
  原始敏感 trace 输入；HTTP 证据仅保留计数/时间分钟与状态码；本地原始日志不提交。
