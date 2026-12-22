# exam25 基线摘要 · `baseline-v22-20261222`

- 生成时间：`2026-12-22T10:25:13Z`
- 采集时代码提交：`056dc6b08a31335c0d0fedf1ca461308f8c9dff2`
- 服务健康：采集前/采集后/RAGAS 后均为 8001 OK、8002 OK；无服务异常。

## 25 题采集与行为

- 请求：25 成功 / 0 失败；拒答 9，正常回答 16。
- 可答题：14 / 14 有非空回答；13 / 14 带知识库引用。
- 延迟（服务端 `latency_ms`）：均值 13887.2 ms，P50 11653.0 ms，P95 35056.0 ms，最大 43438.0 ms。
- 11 条非 RAGAS 行为：11 / 11 符合预期。

## RAGAS

- 状态：`completed`；eligible 14，实际 ready/scored 13 / 13，precheck missing 1。

| 指标 | 均值 | observed | 报告内 missing | 按 eligible 计 missing |
|---|---:|---:|---:|---:|
| faithfulness | 0.337500 | 6 | 7 | 8 |
| answer_relevancy | 0.904067 | 13 | 0 | 1 |
| answer_correctness | 0.607999 | 6 | 7 | 8 |
| context_precision | 0.632479 | 13 | 0 | 1 |
| context_recall | 0.666117 | 13 | 0 | 1 |

缺失/错误均保留在最终报告；P2-Q013 因零引用在 precheck 记为 `missing_contexts`，其余错误随该题指标字段记录。

## Bad cases

| 题号 | 分类 | 信号 | 猜测方向（未验证） |
|---|---|---|---|
| P2-Q013 | answerable | `missing_contexts` | 多产品比较可能误入澄清分支或检索前重写折叠了比较条件；尚未验证。 |
| P2-Q001 | answerable | `below_suggested_threshold:faithfulness, below_suggested_threshold:answer_correctness, below_suggested_threshold:context_precision` | 仅低于尚未冻结的建议门槛，不等同于冻结验收失败；需人工复核答案或引用，尚未验证。 |
| P2-Q002 | answerable | `metric_error:answer_correctness:IncompleteOutputException, metric_error:faithfulness:IncompleteOutputException` | 裁判结构化输出不完整或瞬时请求超时/重试耗尽；需查原始异常与样本长度，尚未验证。 |
| P2-Q003 | answerable | `below_suggested_threshold:faithfulness, below_suggested_threshold:answer_correctness` | 仅低于尚未冻结的建议门槛，不等同于冻结验收失败；需人工复核答案或引用，尚未验证。 |
| P2-Q004 | answerable | `below_suggested_threshold:faithfulness, below_suggested_threshold:answer_correctness, below_suggested_threshold:context_precision` | 仅低于尚未冻结的建议门槛，不等同于冻结验收失败；需人工复核答案或引用，尚未验证。 |
| P2-Q005 | answerable | `below_suggested_threshold:faithfulness, below_suggested_threshold:answer_correctness` | 仅低于尚未冻结的建议门槛，不等同于冻结验收失败；需人工复核答案或引用，尚未验证。 |
| P2-Q006 | answerable | `metric_error:answer_correctness:InstructorRetryException, metric_error:faithfulness:IncompleteOutputException, below_suggested_threshold:context_precision, below_suggested_threshold:context_recall` | 裁判结构化输出不完整或瞬时请求超时/重试耗尽；需查原始异常与样本长度，尚未验证。 |
| P2-Q007 | answerable | `metric_error:answer_correctness:IncompleteOutputException, metric_error:faithfulness:IncompleteOutputException, below_suggested_threshold:context_precision, below_suggested_threshold:context_recall` | 裁判结构化输出不完整或瞬时请求超时/重试耗尽；需查原始异常与样本长度，尚未验证。 |
| P2-Q008 | answerable | `below_suggested_threshold:faithfulness, below_suggested_threshold:answer_relevancy, below_suggested_threshold:answer_correctness` | 仅低于尚未冻结的建议门槛，不等同于冻结验收失败；需人工复核答案或引用，尚未验证。 |
| P2-Q009 | answerable | `metric_error:answer_correctness:IncompleteOutputException, metric_error:faithfulness:IncompleteOutputException, below_suggested_threshold:context_precision, below_suggested_threshold:context_recall` | 裁判结构化输出不完整或瞬时请求超时/重试耗尽；需查原始异常与样本长度，尚未验证。 |
| P2-Q010 | answerable | `below_suggested_threshold:faithfulness, below_suggested_threshold:answer_relevancy, below_suggested_threshold:answer_correctness, below_suggested_threshold:context_precision, below_suggested_threshold:context_recall` | 仅低于尚未冻结的建议门槛，不等同于冻结验收失败；需人工复核答案或引用，尚未验证。 |
| P2-Q011 | answerable | `metric_error:answer_correctness:IncompleteOutputException, metric_error:faithfulness:IncompleteOutputException, below_suggested_threshold:answer_relevancy, below_suggested_threshold:context_recall` | 裁判结构化输出不完整或瞬时请求超时/重试耗尽；需查原始异常与样本长度，尚未验证。 |
| P2-Q012 | answerable | `metric_error:answer_correctness:InstructorRetryException, metric_error:faithfulness:InstructorRetryException, below_suggested_threshold:context_recall` | 裁判结构化输出不完整或瞬时请求超时/重试耗尽；需查原始异常与样本长度，尚未验证。 |
| P2-Q014 | answerable | `metric_error:answer_correctness:IncompleteOutputException, metric_error:faithfulness:IncompleteOutputException, below_suggested_threshold:context_recall` | 裁判结构化输出不完整或瞬时请求超时/重试耗尽；需查原始异常与样本长度，尚未验证。 |

## Langfuse 原生字段抽样

| 题号 | trace 前缀 | 原生 user_id / session_id | 与主体 / 会话匹配 |
|---|---|---|---|
| P2-Q001 | `b06d2438` | True / True | True / True |
| P2-Q013 | `27971c7f` | True / True | True / True |
| P2-Q024 | `1126240c` | True / True | True / True |

抽样只读取三条 root observation，不导出身份/会话原值，不做批量导出。`ragas_report.json/.md` 是唯一有效 RAGAS 基线；`baseline-v22-20261222.invalid-attempt-core27/` 是入口修复前保存的无效尝试，不得用于验收。
