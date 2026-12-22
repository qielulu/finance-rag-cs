# Worker I 报告 · exam25 + RAGAS 评估基线

## 1. 结论与提交

状态：**基线执行完成，结果不伪装为全绿**。

- 分支：`feat/eval-baseline`
- 采集时服务代码提交：`056dc6b08a31335c0d0fedf1ca461308f8c9dff2`
- 实现与运行产物提交：`97401ab9f4947022da7680dd276c34d8f2def21a`
- 固定 run-id：`baseline-v22-20261222`
- 本报告是随后单独的文档收口提交；报告不在实现提交自身里。

25 题真实采集全部返回，请求错误 0；14 条 answerable 均有非空回答，但 P2-Q013 错入多产品澄清且无引用。RAGAS 对正确 14 题子集运行：eligible 14、ready/scored 13、precheck missing 1；裁判结构化输出不完整/重试耗尽保留了逐题缺项，阈值未冻结，不能据建议门槛改写为通过。

## 2. 本轮变更

1. `functional_cases.jsonl` 的 F029–F032 改为 v2.1/v2.2 边界：赞踩只更新当前主体 Mongo `messages.feedback` 并供刷新恢复，不写 Langfuse `user_feedback`/任何 score、不进入评估数据；无效/越权不改变存储；Langfuse 不可用不改变 200。F031 保留 v2.0 metadata 要求并补 Trace 顶层原生 `user_id/session_id`。未改 ground truth、题面、`source_locks.json` 或冻结文件。
2. `exam25/run_ragas_25.py` 显式传入已提交的 `exam_25_ragas.jsonl`，修复 argparse 默认值在函数定义时绑定到 core 集的问题。
3. `run_ragas.py` 将仓库根加入脚本入口导入路径；对共享本地 BGE-M3 的并发调用加互斥锁；裁判单请求默认超时设为 90 秒并写入报告 limits，慢调用按原捕获路径保留为 `metric_errors`；缺模块错误只输出模块名，不输出异常正文。
4. `build_baseline_summary.py` 从 predictions、exam 和最终 RAGAS 报告生成脱敏 `baseline_summary.json/.md`，并只抽样三条 Langfuse root observation 的布尔结果。
5. `build_score_csv.py` 仅清理 CSV 字段行尾空格，保留答案换行与语义；CSV 仍有 25 题且 14/11 区分不变。

没有 CR；未修改业务实现、依赖锁、业务测试、contracts/config/utils/web/processor/scripts。

## 3. 命令记录

```powershell
uv sync
uv run --no-sync python -c "import ragas; print(ragas.__version__)"  # 0.4.4
uv run --no-sync python eval/phase2/validate_data.py
uv run --no-sync python scripts/check_health.py
uv run --no-sync python eval/phase2/exam25/collect_predictions.py `
  --base-url http://localhost:8002 --run-id baseline-v22-20261222
uv run --no-sync python eval/phase2/exam25/run_ragas_25.py --run `
  --predictions eval/phase2/exam25/runs/baseline-v22-20261222/predictions.jsonl `
  --run-id baseline-v22-20261222 --evaluator-model qwen3.8-flash `
  --allow-incomplete --overwrite
uv run --no-sync python eval/phase2/exam25/build_score_csv.py `
  --run-id baseline-v22-20261222 `
  --ragas-report eval/phase2/reports/ragas/baseline-v22-20261222/ragas_report.json
uv run --no-sync python eval/phase2/exam25/build_baseline_summary.py `
  --run-id baseline-v22-20261222 `
  --capture-commit 056dc6b08a31335c0d0fedf1ca461308f8c9dff2
uv run --no-sync python eval/phase2/validate_data.py
uv run --no-sync pytest -m "not integration" -q
```

裁判默认 `--judge-timeout-seconds 90`，没有提高并发或改模型。`--allow-incomplete` 用于把已知零引用的 P2-Q013 以 `missing_contexts` 留证，而不是静默删题。

脚本入口问题定位期间曾生成一份错误绑定 core 27 题的报告；它已原样保存到 `eval/phase2/reports/ragas/baseline-v22-20261222.invalid-attempt-core27/`，不是验收基线。有效报告只位于 `.../baseline-v22-20261222/`。

## 4. 真实采集摘要

- 健康：采集前、采集后、RAGAS 后，`8001` 与 `8002` 均为 HTTP 200/OK；服务异常 0。
- 请求：25/25 成功，错误 0；拒答 9，正常回答 16。
- answerable：14/14 非空；13/14 带知识库引用，共 38 条检索上下文；仅 P2-Q013 为 0 条。
- 服务端 `latency_ms`（25 条）：均值 13887.2 ms，P50 11653.0 ms，P95 35056.0 ms，最小 0 ms，最大 43438 ms。
- 原始字段保留：题面、答案、引用、retrieved contexts、trace_id、latency_ms、client_wall_ms、refused/refusal_type/intent/answer_source/error。

## 5. RAGAS 有效结果

最终 `ragas_report.json`：状态 `completed`，模型 `qwen3.8-flash`，嵌入 `local_bge`；eligible 14、ready/scored 13、precheck missing 1、failure classifications 14。

| 指标 | 均值 | observed | 报告内 missing | 按 eligible 计 missing |
|---|---:|---:|---:|---:|
| faithfulness | 0.337500 | 6 | 7 | 8 |
| answer_relevancy | 0.904067 | 13 | 0 | 1 |
| answer_correctness | 0.607999 | 6 | 7 | 8 |
| context_precision | 0.632479 | 13 | 0 | 1 |
| context_recall | 0.666117 | 13 | 0 | 1 |

报告内 `missing` 以实际进入评分的 13 条为分母；按 14 条 eligible 计还要加 P2-Q013 的 precheck 缺项。未更改阈值或 ground truth。

逐题异常：

- P2-Q013：`missing_contexts`，未进入 RAGAS 评分。
- Faithfulness：Q002/Q006/Q007/Q009/Q011/Q014 为 `IncompleteOutputException`，Q012 为 `InstructorRetryException`。
- AnswerCorrectness：Q002/Q007/Q009/Q011/Q014 为 `IncompleteOutputException`，Q006/Q012 为 `InstructorRetryException`。
- AnswerRelevancy、ContextPrecision、ContextRecall：13/13 可评分样本有结果；对 eligible 14 仅缺 Q013。

完整逐题信号见 `baseline_summary.json` 和 `ragas_report.json`；没有把 metric error 当 0 分或删题。

## 6. 行为、bad cases 与 Langfuse 抽样

- 11 条非 RAGAS 行为（3 investment_advice、2 return_guarantee、4 no_evidence、1 weather、1 small_talk）全部符合字段/提醒契约：**11/11**。
- 确认的业务行为异常：P2-Q013 是两产品费用/风险比较，却回答“您提到了多只基金，请问本次想查询哪一只”，`answer_source=kb`、`refused=false`、引用 0、`latency_ms=0`。猜测是多产品比较误入澄清分支或比较条件被折叠，**未验证**。
- 摘要登记 14 条 bad-case 分类：1 条确认行为异常，7 条含裁判单指标错误，6 条仅低于未冻结建议门槛；每条均含题号、类别、信号、证据字段、猜测方向与 `guess_verified=false`。
- Langfuse 只抽样 3 条 root observation，未导出身份/会话原值：`b06d2438`（Q001）、`27971c7f`（Q013）、`1126240c`（Q024）均找到 root，原生 `user_id/session_id` 均存在，且分别匹配本次运行主体与对应 conversation_id。

## 7. 验收与所有权

- `uv run --no-sync python eval/phase2/validate_data.py`：`PASS`；核心 40、工具 35、功能 36、入库语料 19、冻结源锁 11。
- `uv run --no-sync pytest -m "not integration" -q`：`816 passed, 78 deselected`；只有现有 pytest-asyncio 默认 loop-scope 弃用警告。
- `baseline_summary.md/.json`、有效与归档 RAGAS JSON、`predictions.jsonl`、`meta.json`、`score_25.csv` 均可解析；CSV 25 行 = 14 answerable + 11 非 RAGAS，13 条 answerable 有指标、Q013 留空，11 条非 RAGAS 指标列全空。
- 已扫描摘要/报告 JSON/MD，未见 key、secret、password、cookie、Bearer 或 account_id 原值；报告只写脱敏 trace 前缀。
- `.env` 已存在，只由 settings 安全读取；没有复制、提交、打印或把密钥写入脚本/报告/命令行输出。
- `main...HEAD` 仅含 `eval/phase2/**` 与本报告；越界 diff 无。未合并、未 push。

## 8. 遗留

- P2-Q013 的多产品比较/澄清行为需要评估复审；本轮按任务边界不改业务实现。
- 裁判对 7 条样本的 Faithfulness/AnswerCorrectness 返回结构化输出不完整或重试耗尽；这是 incomplete/bad-case，不是业务服务故障，也未用 0 分补缺。
- 指标低于建议值仅作观测，门槛尚未冻结；后续如需据此调参，应另行评审并冻结门槛。
- `invalid-attempt-core27` 仅作入口缺陷审计证据，不得输入评分表或验收结论。
