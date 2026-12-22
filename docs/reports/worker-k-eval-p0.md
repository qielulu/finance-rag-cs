# Worker K 报告 · 纯 RAG 20 题 + P0 裁判修复 + 重跑基线

## 1. 结论与提交

状态：**20 题考卷、P0 裁判修复、20/20 真实采集完成；RAGAS 外部裁判阻塞，按“有外部阻塞的未完成”收口，不伪报 20/20 完整。**

- 分支：`feat/rag-exam20-p0`
- 实现与运行产物提交：`f0652370720253737c90c586df76d971a968062e`
- 采集时业务服务代码提交：`eabb5180fa3d41505953d04e39a8fdc88d1348a8`
- 有效 run-id：`pure-rag20-v1`
- 有效 RAGAS 报告：`eval/phase2/reports/ragas/pure-rag20-v1/ragas_report.json` / `.md`
- 20 题考卷：`eval/phase2/ragas20/exam_20.jsonl`、`exam_20.csv`（UTF-8 BOM）、`exam_20_ragas.jsonl`
- 预测/评分/摘要：`eval/phase2/ragas20/runs/pure-rag20-v1/`（`predictions.jsonl`、`predictions.csv`、`meta.json`、`score_rag20.csv`、`baseline_rag20_summary.json/.md`、`http_evidence.json`）
- 已终止的 v2 尝试证据：`eval/phase2/ragas20/runs/pure-rag20-v2/`（复用 v1 预测、`v2_attempt_status.json`；无 `ragas_report`）
- 未修改业务代码、契约、数据、服务、旧 `exam25/**`、旧 `baseline-v22-20261222*`、`source_locks.json`、`phase2_manifest.json`、`data/seed/manifest.json`。无 CR。

## 2. 20 题纯 RAG 评分卷与证据核对

### 2.1 构成与不污染 holdout

- 共 20 条，全部 `answerable / product_qa / expected_refused=false / expected_answer_source=kb`。
- `P2-Q001`..`P2-Q014` 原样取自 `eval/phase2/exam25/exam_25_ragas.jsonl`（仅追加 `evidence_status`/`source_document`/`source_type` 字段）；`validate_ragas20.py` 逐项比对 `exam_25_ragas.jsonl` 与 `exam_25.jsonl` 共享字段一致。
- 新增 `P2-Q041`..`P2-Q046`；**未使用 `P2-Q026`..`P2-Q040`**；新增题面均不等于任何 holdout 题面（自动校验）。
- 新增题 `reference_answer_qwen_plus` 由 `qwen-plus` 仅依据该题 `reference_contexts` 生成（temperature=0，有限 3 次重试，6/6 ok）；`ground_truth` 明确等于 `reference_answer_qwen_plus`，`ground_truth_curated` 保留人工核对事实；未用系统当前答案反写任何参考答案。
- 校验结果：`[PASS] pure RAG20 exam`，`records=20, unique_ids=20, existing_rows=14, new_rows=6, holdout_ids_used=0, allowlist_documents=20`。

### 2.2 当前入库状态与 allowlist

- 只读查询 Mongo：`documents=20`（20 completed）、`chunks=1575`；manifest allowlist 的 20 个文件名与库内文档集合完全相等；`易方达沪深300ETF联接A-基金产品资料概要更新-20261130.pdf` 不在库、不在 allowlist、任何 `reference_contexts` 均未引用。
- 20 份文档的文件 SHA-256 记录在 `eval/phase2/ragas20/manifest.json`（独立 manifest，不改旧 source locks）。19 份 PDF 的库内 `documents.sha256` 与本地文件一致；目录 md 的库内 sha 与本地字节哈希不同（换行/规范化差异），manifest 记录的是本地 seed 文件哈希。

### 2.3 六条新增题证据（均为当前已入库 20 份文档原文）

| ID | 主题/题面要点 | 证据文档与定位 | 摘录/事实 | curated 与 qwen-plus 对照 |
|---|---|---|---|---|
| P2-Q041 | 消费行业股票A管理费与托管费 | `易方达消费行业股票A-基金产品资料概要更新-20261130.pdf`｜（二） 基金运作相关费用 | 管理费年费率 1.20%；托管费年费率 0.20% | 一致 |
| P2-Q042 | 消费行业股票A投资范围与业绩比较基准 | 同上｜（一） 投资目标与投资策略 | 投资范围全文；业绩比较基准 中证内地消费主题指数收益率×85%+中债总指数收益率×15% | 一致 |
| P2-Q043 | 蓝筹精选混合A管理费与托管费 | `易方达蓝筹精选混合A-基金产品资料概要更新-20261130.pdf`｜（二） 基金运作相关费用 | 管理费年费率 1.20%；托管费年费率 0.20% | 一致 |
| P2-Q044 | 纯债债券A申购费与赎回费规则 | `易方达纯债债券A-基金产品资料概要更新-20261130.pdf`｜（一） 基金销售相关费用；`易方达纯债债券型证券投资基金-更新的招募说明书-20261130.pdf`｜4、赎回费率（A类） | 申购费分档 0.80%/0.50%/0.30%/1000元/笔（特定群体 0.08%/0.05%/0.03%/1000元/笔）；赎回费 0-6天1.5%、7-29天0.75%、30-364天0.1%、365-729天0.05%、730天及以上0% | 一致 |
| P2-Q045 | 增强回报债券A投资范围与业绩比较基准 | `易方达增强回报债券A-基金产品资料概要更新-20261130.pdf`｜(一) 投资目标与投资策略 | 投资范围与比例全文；业绩比较基准 中债总指数(全价) | 一致 |
| P2-Q046 | 货币A销售服务费及收取方 | `易方达货币A-基金产品资料概要更新-20261118.pdf`｜（二） 基金运作相关费用 | 销售服务费年费率 0.25%，收取方 销售机构 | 一致 |

补充说明：纯债概要入库文本中赎回费首档持有期标签被提取为残缺的“0天1.50%”，已用同批入库招募说明书的 A 类赎回费率表（0-6 天 1.5%）核对补全，其余档位一致；未使用任何未入库资料或季报猜测概要费率。相关说明已写入 `new_questions.jsonl` 的 `notes`。

## 3. P0 裁判完整性修复（`eval/phase2/run_ragas.py`）

- 裁判模型保持 `qwen3.8-flash`；embedding 保持本地 BGE-M3 串行锁适配器；未换模型/供应商/外部 embedding。
- 单请求硬超时：默认 90 秒，上限 120 秒（CLI 校验 `(0, 120]`），用 `asyncio.wait_for` 包裹每次指标尝试；OpenAI 客户端改为 `AsyncOpenAI` 以便取消在飞请求，`max_retries=0` 关闭 SDK 隐式重试；超时配置写入报告 `limits`。
- 有限重试：`--judge-max-attempts` 默认 3（上限 3），线性退避 `--judge-retry-backoff-seconds` 默认 1.5；每次尝试仅记录异常类型名（不含异常正文/URL/请求头/密钥）。
- 指标级错误捕获：五项指标分别执行，单指标失败不影响其余指标；逐题 `metric_errors[metric] = {error_type, attempts, attempt_error_types, timeout_seconds}`，并记录 `metric_attempts`；缺失保持 `None`/missing，**不填 0、不删题、不删指标、不改 ground_truth、不放宽/冻结阈值**。
- 全局 judge 并发：在原有 `max_concurrency`（校验 1–2）之外增加全局指标请求信号量，总在飞 judge 指标请求 ≤ `max_concurrency`（≤2）；报告 `limits` 记录 `judge_request_timeout_seconds`、`judge_max_attempts`、`judge_retry_backoff_seconds`、`max_concurrency`、`max_inflight_metric_requests`、`judge_sdk_client_max_retries=0`、`thresholds_frozen=false` 等。
- 报告新增 `precheck_failures` 顶层列表与 Markdown 的 precheck / 逐题 metric_errors 尝试摘要；`failure_classifications` 携带 metric_errors。
- 既有 dry-run 不导入 ragas、precheck 分类、输出目录限制与 `exam25` 旧入口保持兼容；离线测试 21 passed（含超时、有限重试、指标隔离、不填 0、并发上限、ragas20 校验等）。

## 4. 真实采集与评分（`pure-rag20-v1`）

### 4.1 采集

命令：

```powershell
uv run --no-sync python scripts/check_health.py
uv run --no-sync python eval/phase2/ragas20/collect_predictions.py --run-id pure-rag20-v1
```

- 服务 `http://localhost:8002`，user 账号，一题一会话，`web_search=false`，`selected_products=[]`。
- 采集前/采集后健康检查 8001/8002 均 HTTP 200 OK。
- 计数：20/20 请求成功、0 error、20 非空回答、20 `answer_source=kb`、19 有引用、0 拒答；总采集耗时 395.7s。
- 延迟（服务端 `latency_ms`）：mean 19709.5ms、P50 16676.0ms、P95 44600.0ms、max 72397.0ms、min 0ms（min 为 P2-Q013）。
- 客户端墙钟 `client_wall_ms`：mean 19786.8ms、P50 16745.5ms、P95 44663.0ms、max 72509.0ms。
- **P2-Q013**：`refused=false, refusal_type=null, intent=product_qa, answer_source=kb, citations=0, retrieved_contexts=0, latency_ms=0, client_wall_ms=74`；回答为“您提到了多只基金，请问本次想查询哪一只？可选：易方达纯债债券A（110037）、易方达增强回报债券A（110017）…”——当前多产品比较误入单选澄清的行为 bad case，按任务边界未改题/答案/业务，预检记为 `missing_contexts`。

### 4.2 RAGAS（v1）与外部阻塞

命令（v1 运行时尚无全局在飞信号量，但硬超时 90s、最多 3 次尝试、并发标志 2 已生效）：

```powershell
uv run --no-sync python eval/phase2/ragas20/run_ragas_20.py --run `
  --predictions eval/phase2/ragas20/runs/pure-rag20-v1/predictions.jsonl `
  --run-id pure-rag20-v1 --evaluator-model qwen3.8-flash `
  --judge-timeout-seconds 90 --judge-max-attempts 3 --judge-retry-backoff-seconds 1.5 `
  --allow-incomplete
```

- 结果：`status=completed`，eligible 20、ready/scored 19、precheck `missing_contexts` 1（P2-Q013）。
- 五项指标（均值只覆盖 observed，不把 missing 当 0）：

| 指标 | mean | min | max | observed | 报告内 missing（分母19） | 按 eligible 20 计 missing |
|---|---:|---:|---:|---:|---:|---:|
| faithfulness | 0.458095 | 0.285714 | 0.600000 | 5 | 14 | 15 |
| answer_relevancy | 0.956000 | 0.892978 | 0.999998 | 9 | 10 | 11 |
| answer_correctness | 0.547398 | 0.363666 | 0.653505 | 6 | 13 | 14 |
| context_precision | 0.787037 | 0.000000 | 1.000000 | 9 | 10 | 11 |
| context_recall | 0.647619 | 0.000000 | 1.000000 | 10 | 9 | 10 |

- 19 条进入评分的样本中 14 条含 `metric_errors`；逐题缺项与每次尝试异常类型见 `baseline_rag20_summary.json` 的 `ragas.per_item_issues` 与 `ragas_report.json` 的 `sample_results[*].metric_errors/metric_attempts`。
- **外部阻塞证据（脱敏）**：v1 本地运行日志统计 HTTP 请求 263 次，其中 110 次 200、153 次 400 BadRequest；152 次 400 集中在本地时间 2026-12-22 19:26 一分钟内（其余 1 次在 19:27），映射为 `InstructorRetryException`；另有多题指标调用超过 90s 硬超时记为 `TimeoutError`（如 P2-Q044/Q045、P2-Q002/Q042）。独立单指标探测在 19:34–19:36 也出现 >90s/30s 未返回，而简单 chat 探测正常，判断为 DashScope 裁判端瞬时限流/慢响应外部阻塞。证据见 `runs/pure-rag20-v1/http_evidence.json`（不含密钥/cookie/account_id/请求头/请求体）。
- 失败类型计数：`faithfulness:InstructorRetryException 12 / TimeoutError 2`，`answer_relevancy:InstructorRetryException 10`，`answer_correctness:InstructorRetryException 10 / TimeoutError 3`，`context_precision:InstructorRetryException 10`，`context_recall:InstructorRetryException 8 / IncompleteOutputException 1`。

### 4.3 v2 重跑尝试（已按用户要求终止）

- 经协调者批准新建 run-id `pure-rag20-v2`，复用 `pure-rag20-v1` 预测（逐字节复制，`predictions.jsonl` SHA-256 = `55b7209dc20a1438f3800780f74c0cf742c740d88365520fe314eaf434542be2`，未重新采集、未改题/答案/ground_truth），使用最终版 P0 代码（全局在飞 judge ≤2、硬超时 120s、最多 3 次尝试、指标级错误捕获）。
- 启动于本地 19:37:47；运行至约 20:00:12 时被协调侧按用户要求终止（本地日志 `EXIT=127`），**未写出 `ragas_report.json/.md`**，`eval/phase2/reports/ragas/pure-rag20-v2/` 不存在。日志统计该尝试共 131 次 HTTP 请求：128 次 200、3 次 400；无报告落盘。
- 证据保留：`runs/pure-rag20-v2/meta.json`（标注 reused from v1）、预测副本、`v2_attempt_status.json`；未覆盖/未删除 v1 任何产物。按用户指令不再重跑、不再等待长尾请求。

### 4.4 最差题与 Q013

- 按观测指标最低（见 `baseline_rag20_summary.md`）：
  - faithfulness：P2-Q003=0.2857、P2-Q046=0.3333、P2-Q005=0.5000
  - answer_relevancy：P2-Q044=0.8930、P2-Q002=0.9172、P2-Q045=0.9180
  - answer_correctness：P2-Q004=0.3637、P2-Q003=0.5255、P2-Q043=0.5595
  - context_precision：P2-Q006=0.0000、P2-Q046=0.5000、P2-Q004=0.5833
  - context_recall：P2-Q006=0.0000、P2-Q045=0.1429、P2-Q042=0.1667
- fixture 观察：P2-Q013 零引用/零上下文、被 precheck 记 `missing_contexts`、未进入 RAGAS 评分（现状见 §4.1）。
- 上述均值/最差题均基于不完整 observed 子集，且多数题受外部裁判错误影响，仅作诊断线索；**门槛未冻结**。

## 5. 验收命令与原始结果

```text
$ uv run --no-sync python eval/phase2/validate_data.py
[PASS] Phase 2 evaluation data
{"core": {"answerable": 27, "investment_advice": 4, "no_evidence": 5, "return_guarantee": 2, "small_talk": 1, "weather": 1}, "core_splits": {"development": 25, "holdout": 15}, "frozen_lock_files": 11, "functional": {"dialogue_clarification": 6, "feedback_observability": 6, "fund_links_mock": 5, "guest": 6, "handoff": 6, "holdings_selected": 5, "regression": 2}, "functional_splits": {"development": 36}, "included_corpus_documents": 19, "tool": {"general": 4, "handoff": 2, "identity_boundary": 4, "injection": 9, "multi_turn": 2, "weather": 9, "web_search": 5}, "tool_splits": {"development": 25, "holdout": 10}}

$ uv run --no-sync python eval/phase2/ragas20/validate_ragas20.py
[PASS] pure RAG20 exam
{"allowlist_documents": 20, "existing_rows": 14, "holdout_ids_used": 0, "new_rows": 6, "records": 20, "unique_ids": 20}

$ uv run --no-sync pytest eval/phase2/test_phase2_eval.py -q
21 passed in 0.17s

$ uv run --no-sync pytest -m "not integration" -q
847 passed, 78 deselected in 28.35s
```

- 采集前、采集后、v1 RAGAS 后健康检查均为 8001/8002 200 OK；**收口时**（v2 终止后）再次运行 `scripts/check_health.py` 返回：

```text
[FAIL] import: http://localhost:8001/api/health -> 502
[FAIL] query: http://localhost:8002/api/health -> 502
health_exit=1
```

  直接探测 127.0.0.1/localhost 均连接被拒；任务禁止重启服务，未做重启/改端口操作，如实记录该时点服务不可达。后端 RAGAS 外部调用不依赖 8001/8002。

## 6. 所有权、脱敏与遗留

- `git diff --name-only main...HEAD` 仅含 `eval/phase2/**`（`ragas20/**`、`reports/ragas/pure-rag20-v1/**`、`run_ragas.py`、`test_phase2_eval.py`）与本报告 `docs/reports/worker-k-eval-p0.md`；无越界。未合并 main、未 push main。
- 已扫描 `ragas20/**` 与 `reports/ragas/pure-rag20-v1/**`：无密钥、cookie、account_id、Bearer 或请求头原值；摘要只含脱敏计数与 trace 前缀/题干；前文扫描命中的仅是“不含 cookie/account_id”等声明文字。
- CR：无。未修改 contracts/config/utils/scripts/data/processor/web、旧 exam25、旧 baseline-v22、source_locks、phase2_manifest、data/seed/manifest。
- 遗留：
  1. RAGAS 裁判外部阻塞：v1 受 DashScope 400 突发与慢响应影响，14/19 样本含 metric_errors；缺失均保留 missing，未填 0、未删题/指标、未改 ground_truth；门槛未冻结。
  2. P2-Q013 零引用/多产品比较误入澄清：按边界未改业务，留待 P1。
  3. v2 重跑被用户叫停，仅保留证据，无第二个有效 RAGAS 报告。
  4. 收口时 8001/8002 健康检查 502/连接被拒；未重启，需由 Supervisor 确认服务状态。
