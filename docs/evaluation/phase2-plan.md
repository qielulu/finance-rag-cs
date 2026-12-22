# Phase 2 收口后的评估优化计划

## 1. 阶段边界与当前基线

Phase 2 业务与首轮评估基线已完成，本文件是下一阶段的可执行入口，不表示任务已经开始。

- 冻结业务/契约：v2.3；没有用户确认前不改问答语义。
- 首轮基线：`baseline-v22-20261222`，采集服务版本 `056dc6b`。
- 25 题采集 25/25 成功、0 error；14 answerable 非空，13 带引用，11 条非 RAGAS 行为 11/11。
- RAGAS：eligible 14、scored 13（P2-Q013 因 `missing_contexts` 未评分）；Faithfulness 与
  AnswerCorrectness 各有 7 条裁判 `IncompleteOutputException`/`InstructorRetryException`。
  当前 partial 均值只作诊断线索，不能冻结为质量门槛。
- 首轮产物保持不变：
  - `eval/phase2/exam25/runs/baseline-v22-20261222/`
  - `eval/phase2/reports/ragas/baseline-v22-20261222/`
  - `eval/phase2/exam25/runs/baseline-v22-20261222.invalid-attempt-core27/` 仅是入口缺陷证据，
    不纳入任何比较。
- 当前数据：Mongo `documents=20`（20 completed）、`chunks=1575`、Milvus live 1575；
  消费行业资料概要已入库，沪深300联接资料概要未入库。新评估不得修改数据库。

## 2. 下一阶段目标与优先级

| 优先级 | 工作 | 目标/出口 |
|---|---|---|
| P0 | 评估器完整性与纯 RAG 20 题卷 | 20 条真实预测和参考文献可复核；RAGAS 20/20 可评分，或明确记录无法消除的外部阻塞；缺项不补 0 |
| 并行只读 | Q013 与高延迟/低上下文诊断 | 报告给出代码/调用/题级证据与候选原因，不改业务 |
| P1 | Q013 多产品对比/澄清修复 | 比较题正确回答两款产品，引用完整；不误转单选澄清 |
| P2 | 检索/分块/生成质量优化 | 在完整 20 题基线上逐项归因、单变量修改和复测，质量不回归 |
| P3 | 延迟优化 | 质量与功能门禁稳定后，再优化 rewrite/RAG/生成耗时 |
| Backlog | O6 / Neo4j GraphRAG | 独立后续阶段，不与 P0–P3 混做 |

## 3. P0：纯 RAG 20 题评分卷

### 3.1 数据边界

- 新目录建议 `eval/phase2/ragas20/`；不复写 `exam25`、旧 RAGAS report 或 frozen files。
- 20 条全部为 `category=answerable`、`expected_intent=product_qa`、
  `expected_refused=false`、`expected_answer_source=kb`。
- 第 1–14 条为现有 `P2-Q001`..`P2-Q014`；不把 P2-Q013 删除或改题来迎合当前答案。
- 第 15–20 条使用新 ID `P2-Q041`..`P2-Q046`；**不得占用 holdout 的
  `P2-Q026`..`P2-Q040`**。
- 每条必须含：
  `id / question / category / expected_intent / expected_refused / expected_answer_source /
  ground_truth_curated / reference_contexts / reference_answer_qwen_plus / ground_truth /
  expected_doc_keywords / evidence_status / source_document / notes`。
- `reference_contexts` 只能引用本轮使用的当前已入库 20 份文档；必须含文件名、定位与摘录。
  首轮 H 的 19 份 allowlist 作为冻结历史保留，新卷用独立 manifest 记录当前 20 份证据范围，
  不修改 `source_locks.json`。
- qwen-plus 参考答案只从 `reference_contexts` 生成；人工核对 `ground_truth_curated` 与原文，
  冲突时以当前入库公告为准并记录。`ground_truth` 明确为 qwen-plus reference answer，不能由系统
  当前答案反写。
- 拒答、天气、通用、闲聊不进入 20 条评分卷；它们继续由行为用例与 8+8 门禁覆盖。

### 3.2 六条新增题建议主题（取证据后定稿）

以下主题均以当前已入库文档为依据，派工时先逐题核对原文，再冻结题面和答案：

1. `P2-Q041`：易方达消费行业股票A的管理费与托管费。
2. `P2-Q042`：易方达消费行业股票A的投资范围与业绩比较基准。
3. `P2-Q043`：易方达蓝筹精选混合A的管理费与托管费。
4. `P2-Q044`：易方达纯债债券A的申购费与赎回费规则。
5. `P2-Q045`：易方达增强回报债券A的投资范围与业绩比较基准。
6. `P2-Q046`：易方达货币A的销售服务费。

若某主题无法从当前已入库 20 份文档取得清晰、无歧义证据，必须停下更换为主题并记录原因；
不得根据季报猜测概要费率，也不得为了凑数引入未入库资料。

### 3.3 裁判完整性

- 裁判模型保持 `qwen3.8-flash`；embedding 使用本地 BGE-M3；不混用外部 embedding。
- 单请求硬超时 **90–120 秒**（默认 90，不得无限等待），有限重试（建议 2–3 次、退避）并记录
  每次异常类型；不提高并发来抢时间。
- 本地 BGE-M3 调用必须保持串行锁/单并发（`run_ragas.py` 已有互斥锁），防止 GPU 重入。
- 失败必须保留为 `metric_errors`/`missing`，不得填 0、删题、删指标、改 ground truth 或放宽阈值。
- 新运行只接受新的 run-id（如 `pure-rag20-v1`）；保留每次 incomplete 尝试，不覆盖旧报告。

### 3.4 完成判据

- schema/证据校验通过：20/20 answerable，ID/来源/参考答案齐全，无 holdout 污染。
- 真实采集 20/20 请求成功；20/20 非空、`answer_source=kb` 且有引用。
- RAGAS 20/20 进入评分；若裁判仍缺项，P0 只能记“有外部阻塞的未完成”，不能冻结最终门槛。
- `score_20.csv`、`ragas_report.json/.md`、`baseline_summary.json/.md` 数量自洽、可解析、脱敏。

## 4. 并行只读诊断（不改业务）

P0 采集/裁判运行时，可并行派只读诊断任务，不访问/重启服务以外的状态：

1. **Q013 多产品对比根因**：沿 `a_intent.py` → `dialogue.py` 槽位/澄清判断 → rewrite →
   graph route，解释两产品“管理费/风险等级对比”为何被折算成单选；用离线单测/日志复现，
   建议最小修复点在报告中标明，不直接改代码。
2. **高延迟初步定位**：首轮 top 为 P2-Q007 43.4s、P2-Q009 35.1s、P2-Q012 34.2s、
   P2-Q001 27.4s。按 trace span（intent/rewrite/embedding/Milvus/rerank/judge/generation）
   给耗时占比与可优化面，不在 P0 改性能。
3. **低上下文指标初步定位**：首轮 partial ContextPrecision/Recall 最低为 P2-Q009
   （0.0/0.1）、P2-Q006（0.0/0.143）、P2-Q010（0.0/0.25）、P2-Q007（0.0/0.5）。
   待 P0 完整评分后复核，初步只给检索过滤/召回/rerank/分块假设和证据，不调阈值。

诊断只写 `eval/phase2/` 报告或独立 worker report；业务修改须另开 worker。

## 5. P1：Q013 多产品对比修复

- 输入：P0 20 题完整基线 + 只读诊断报告。
- 建议新 worker，所有权仅 `processor/query_processor/**`、对应 tests 与报告；若需前端/服务变化，
  另列所有权。不得复用旧 A–J 工作树/分支。
- 行为要求：明确比较两个产品的客观费用/风险时回答两款并列信息；真正“未指定是哪一只”的
  单产品行为仍可澄清。不得通过删除比较条件、放宽拒答或编造事实通过。
- 验收：Q013 有正确两产品答案和 kb 引用；多产品澄清/份额歧义原用例不回归；20 题新 run 与
  首轮 full 同口径比较，不覆盖历史 run。

## 6. P2：检索/生成质量优化

- 只在 P0 取得 20/20 完整 RAGAS 后开始；按题拆分 Context Precision/Recall、Faithfulness、
  Answer Correctness、Answer Relevancy，并关联 trace 的过滤表达式、召回、rerank、引用和生成证据。
- 一次只改一个因素（过滤/别名/召回扩展/分块/rerank/judge prompt/生成 prompt），每条假设先写
  预期影响的题与指标。
- 质量门：20 题完整评分不下降；Q013 等确认 bad case 改善；行为/8+8/v2.3 权限门不回归。
- 禁止针对单题在业务代码硬编码答案、删除失败题、改 ground truth 或冻结阈值迁就实现。

## 7. P3：延迟优化

- 在 P2 质量基线稳定后，以 P50/P95、trace span 和 token 用量为依据；首轮仅作记录：
  mean 13.9s、P50 11.65s、P95 35.06s、max 43.44s。
- 优先评估可并行的只读步骤、减少重复 embedding、rerank 输入长度和 rewrite 超时；不得通过跳过
  必要检索、引用或安全校验换延迟。
- 验收同时比较功能、Q013/质量指标和错误率；未达质量门禁不得发布延迟优化。

## 8. 所有权、采集纪律与回滚

- 评估数据/脚本/报告：`eval/phase2/**` 与 `docs/evaluation/**`；新 worker 独立 worktree/分支。
- 业务改动另开 worker，只改对应 processor/web/tests 与报告；contracts 只由 Supervisor 更新。
- 审核题集/ground truth 的变更必须独立 commit + hash；禁止逐题替换标答。
- 采集期间锁定一份业务 commit，不重启 8001/8002、不改业务代码、不并发第二套重任务。
- 每次运行新 run-id，旧报告只读；新尝试不得覆盖旧 `baseline-v22-20261222`。
- 任一阶段回滚以独立 commit/revert 恢复；数据/模型变更另列迁移与核对，不在默认任务范围。

## 9. 复现命令与关键路径

```powershell
# 只读前置
git status --short --branch
uv run --no-sync python scripts/check_health.py
uv run --no-sync python eval/phase2/validate_data.py

# 首轮基线入口
uv run --no-sync python eval/phase2/exam25/collect_predictions.py `
  --base-url http://localhost:8002 --run-id <new-run-id>
uv run --no-sync python eval/phase2/run_ragas.py --run `
  --dataset <new-dataset.jsonl> --predictions <new-predictions.jsonl> `
  --run-id <new-run-id> --evaluator-model qwen3.8-flash
uv run --no-sync python eval/phase2/exam25/build_score_csv.py `
  --run-id <new-run-id> --ragas-report <new-ragas-report.json>
```

关键路径：

- 首轮卷：`eval/phase2/exam25/exam_25_ragas.jsonl`
- 首轮报告：`eval/phase2/reports/ragas/baseline-v22-20261222/ragas_report.json/.md`
- 首轮汇总：`eval/phase2/exam25/runs/baseline-v22-20261222/baseline_summary.json/.md`
- 首轮评分表：`eval/phase2/exam25/runs/baseline-v22-20261222/score_25.csv`
- 评估脚本：`eval/phase2/run_ragas.py`、`eval/phase2/exam25/collect_predictions.py`
- 数据状态：只读 Mongo `documents=20/chunks=1575`、Milvus live 1575；本轮计划不允许写入

正式派工前先确认用户已批准进入下一阶段；当前任务保持待命，不执行以上命令。
