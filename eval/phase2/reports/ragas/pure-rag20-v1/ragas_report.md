# Phase 2 RAGAS 评估报告

- 状态：`completed`
- 执行时间：`2026-12-22T11:33:07.320758Z`
- 数据 SHA-256：`590303c397a2d0041c3b3cfbad087be6c0ef82d1263aa735130a8ed4d2d0cd9e`
- 预测 SHA-256：`55b7209dc20a1438f3800780f74c0cf742c740d88365520fe314eaf434542be2`
- 评估模型：`qwen3.8-flash`
- 嵌入：`local_bge`
- eligible / ready：`20` / `19`

## 指标

| 指标 | 均值 | 最小 | 最大 | 观测数 | 缺失数 | 建议门槛（未冻结） |
|---|---:|---:|---:|---:|---:|---:|
| faithfulness | 0.4581 | 0.2857 | 0.6000 | 5 | 14 | 0.85 |
| answer_relevancy | 0.9560 | 0.8930 | 1.0000 | 9 | 10 | 0.80 |
| answer_correctness | 0.5474 | 0.3637 | 0.6535 | 6 | 13 | 0.75 |
| context_precision | 0.7870 | 0.0000 | 1.0000 | 9 | 10 | 0.70 |
| context_recall | 0.6476 | 0.0000 | 1.0000 | 10 | 9 | 0.80 |

## 裁判限制（P0）

- 单请求硬超时：`90.0` 秒；最大尝试次数：`3`；退避基数：`1.5` 秒；并发：`2`。
- 失败只记 `metric_errors`/missing，不补 0、不删题、不删指标。

## Precheck 缺项

- `P2-Q013`：`missing_contexts`

## 逐题 metric_errors（尝试摘要）

- `P2-Q002` / `answer_correctness`：InstructorRetryException；尝试 3 次；每次异常 ['IncompleteOutputException', 'TimeoutError', 'InstructorRetryException']
- `P2-Q002` / `faithfulness`：InstructorRetryException；尝试 3 次；每次异常 ['TimeoutError', 'TimeoutError', 'InstructorRetryException']
- `P2-Q006` / `answer_correctness`：InstructorRetryException；尝试 3 次；每次异常 ['InstructorRetryException', 'InstructorRetryException', 'InstructorRetryException']
- `P2-Q006` / `faithfulness`：InstructorRetryException；尝试 3 次；每次异常 ['IncompleteOutputException', 'InstructorRetryException', 'InstructorRetryException']
- `P2-Q007` / `answer_correctness`：InstructorRetryException；尝试 3 次；每次异常 ['InstructorRetryException', 'InstructorRetryException', 'InstructorRetryException']
- `P2-Q007` / `answer_relevancy`：InstructorRetryException；尝试 3 次；每次异常 ['InstructorRetryException', 'InstructorRetryException', 'InstructorRetryException']
- `P2-Q007` / `context_precision`：InstructorRetryException；尝试 3 次；每次异常 ['InstructorRetryException', 'InstructorRetryException', 'InstructorRetryException']
- `P2-Q007` / `context_recall`：InstructorRetryException；尝试 3 次；每次异常 ['InstructorRetryException', 'InstructorRetryException', 'InstructorRetryException']
- `P2-Q007` / `faithfulness`：InstructorRetryException；尝试 3 次；每次异常 ['InstructorRetryException', 'InstructorRetryException', 'InstructorRetryException']
- `P2-Q008` / `answer_correctness`：InstructorRetryException；尝试 3 次；每次异常 ['InstructorRetryException', 'InstructorRetryException', 'InstructorRetryException']
- `P2-Q008` / `answer_relevancy`：InstructorRetryException；尝试 3 次；每次异常 ['InstructorRetryException', 'InstructorRetryException', 'InstructorRetryException']
- `P2-Q008` / `context_precision`：InstructorRetryException；尝试 3 次；每次异常 ['InstructorRetryException', 'InstructorRetryException', 'InstructorRetryException']
- `P2-Q008` / `context_recall`：InstructorRetryException；尝试 3 次；每次异常 ['InstructorRetryException', 'InstructorRetryException', 'InstructorRetryException']
- `P2-Q008` / `faithfulness`：InstructorRetryException；尝试 3 次；每次异常 ['InstructorRetryException', 'InstructorRetryException', 'InstructorRetryException']
- `P2-Q009` / `answer_correctness`：InstructorRetryException；尝试 3 次；每次异常 ['InstructorRetryException', 'InstructorRetryException', 'InstructorRetryException']
- `P2-Q009` / `answer_relevancy`：InstructorRetryException；尝试 3 次；每次异常 ['InstructorRetryException', 'InstructorRetryException', 'InstructorRetryException']
- `P2-Q009` / `context_precision`：InstructorRetryException；尝试 3 次；每次异常 ['InstructorRetryException', 'InstructorRetryException', 'InstructorRetryException']
- `P2-Q009` / `context_recall`：InstructorRetryException；尝试 3 次；每次异常 ['InstructorRetryException', 'InstructorRetryException', 'InstructorRetryException']
- `P2-Q009` / `faithfulness`：InstructorRetryException；尝试 3 次；每次异常 ['InstructorRetryException', 'InstructorRetryException', 'InstructorRetryException']
- `P2-Q010` / `answer_correctness`：InstructorRetryException；尝试 3 次；每次异常 ['InstructorRetryException', 'InstructorRetryException', 'InstructorRetryException']
- `P2-Q010` / `answer_relevancy`：InstructorRetryException；尝试 3 次；每次异常 ['InstructorRetryException', 'InstructorRetryException', 'InstructorRetryException']
- `P2-Q010` / `context_precision`：InstructorRetryException；尝试 3 次；每次异常 ['InstructorRetryException', 'InstructorRetryException', 'InstructorRetryException']
- `P2-Q010` / `context_recall`：InstructorRetryException；尝试 3 次；每次异常 ['InstructorRetryException', 'InstructorRetryException', 'InstructorRetryException']
- `P2-Q010` / `faithfulness`：InstructorRetryException；尝试 3 次；每次异常 ['InstructorRetryException', 'InstructorRetryException', 'InstructorRetryException']
- `P2-Q011` / `answer_correctness`：InstructorRetryException；尝试 3 次；每次异常 ['InstructorRetryException', 'InstructorRetryException', 'InstructorRetryException']
- `P2-Q011` / `answer_relevancy`：InstructorRetryException；尝试 3 次；每次异常 ['InstructorRetryException', 'InstructorRetryException', 'InstructorRetryException']
- `P2-Q011` / `context_precision`：InstructorRetryException；尝试 3 次；每次异常 ['InstructorRetryException', 'InstructorRetryException', 'InstructorRetryException']
- `P2-Q011` / `context_recall`：InstructorRetryException；尝试 3 次；每次异常 ['InstructorRetryException', 'InstructorRetryException', 'InstructorRetryException']
- `P2-Q011` / `faithfulness`：InstructorRetryException；尝试 3 次；每次异常 ['InstructorRetryException', 'InstructorRetryException', 'InstructorRetryException']
- `P2-Q012` / `answer_correctness`：InstructorRetryException；尝试 3 次；每次异常 ['InstructorRetryException', 'InstructorRetryException', 'InstructorRetryException']
- `P2-Q012` / `answer_relevancy`：InstructorRetryException；尝试 3 次；每次异常 ['InstructorRetryException', 'InstructorRetryException', 'InstructorRetryException']
- `P2-Q012` / `context_precision`：InstructorRetryException；尝试 3 次；每次异常 ['InstructorRetryException', 'InstructorRetryException', 'InstructorRetryException']
- `P2-Q012` / `context_recall`：InstructorRetryException；尝试 3 次；每次异常 ['InstructorRetryException', 'InstructorRetryException', 'InstructorRetryException']
- `P2-Q012` / `faithfulness`：InstructorRetryException；尝试 3 次；每次异常 ['InstructorRetryException', 'InstructorRetryException', 'InstructorRetryException']
- `P2-Q014` / `answer_correctness`：InstructorRetryException；尝试 3 次；每次异常 ['InstructorRetryException', 'InstructorRetryException', 'InstructorRetryException']
- `P2-Q014` / `answer_relevancy`：InstructorRetryException；尝试 3 次；每次异常 ['InstructorRetryException', 'InstructorRetryException', 'InstructorRetryException']
- `P2-Q014` / `context_precision`：InstructorRetryException；尝试 3 次；每次异常 ['InstructorRetryException', 'InstructorRetryException', 'InstructorRetryException']
- `P2-Q014` / `context_recall`：InstructorRetryException；尝试 3 次；每次异常 ['InstructorRetryException', 'InstructorRetryException', 'InstructorRetryException']
- `P2-Q014` / `faithfulness`：InstructorRetryException；尝试 3 次；每次异常 ['InstructorRetryException', 'InstructorRetryException', 'InstructorRetryException']
- `P2-Q041` / `answer_correctness`：InstructorRetryException；尝试 3 次；每次异常 ['InstructorRetryException', 'InstructorRetryException', 'InstructorRetryException']
- `P2-Q041` / `answer_relevancy`：InstructorRetryException；尝试 3 次；每次异常 ['InstructorRetryException', 'InstructorRetryException', 'InstructorRetryException']
- `P2-Q041` / `context_precision`：InstructorRetryException；尝试 3 次；每次异常 ['InstructorRetryException', 'InstructorRetryException', 'InstructorRetryException']
- `P2-Q041` / `context_recall`：InstructorRetryException；尝试 3 次；每次异常 ['InstructorRetryException', 'InstructorRetryException', 'InstructorRetryException']
- `P2-Q041` / `faithfulness`：InstructorRetryException；尝试 3 次；每次异常 ['InstructorRetryException', 'InstructorRetryException', 'InstructorRetryException']
- `P2-Q042` / `answer_correctness`：TimeoutError；尝试 3 次；每次异常 ['InstructorRetryException', 'InstructorRetryException', 'TimeoutError']
- `P2-Q042` / `answer_relevancy`：InstructorRetryException；尝试 3 次；每次异常 ['InstructorRetryException', 'InstructorRetryException', 'InstructorRetryException']
- `P2-Q042` / `context_precision`：InstructorRetryException；尝试 3 次；每次异常 ['InstructorRetryException', 'InstructorRetryException', 'InstructorRetryException']
- `P2-Q042` / `faithfulness`：InstructorRetryException；尝试 3 次；每次异常 ['InstructorRetryException', 'InstructorRetryException', 'InstructorRetryException']
- `P2-Q043` / `answer_relevancy`：InstructorRetryException；尝试 3 次；每次异常 ['InstructorRetryException', 'InstructorRetryException', 'InstructorRetryException']
- `P2-Q043` / `context_precision`：InstructorRetryException；尝试 3 次；每次异常 ['InstructorRetryException', 'InstructorRetryException', 'InstructorRetryException']
- `P2-Q043` / `faithfulness`：InstructorRetryException；尝试 3 次；每次异常 ['InstructorRetryException', 'InstructorRetryException', 'InstructorRetryException']
- `P2-Q044` / `answer_correctness`：TimeoutError；尝试 3 次；每次异常 ['TimeoutError', 'TimeoutError', 'TimeoutError']
- `P2-Q044` / `context_recall`：IncompleteOutputException；尝试 3 次；每次异常 ['IncompleteOutputException', 'IncompleteOutputException', 'IncompleteOutputException']
- `P2-Q044` / `faithfulness`：TimeoutError；尝试 3 次；每次异常 ['TimeoutError', 'TimeoutError', 'TimeoutError']
- `P2-Q045` / `answer_correctness`：TimeoutError；尝试 3 次；每次异常 ['TimeoutError', 'TimeoutError', 'TimeoutError']
- `P2-Q045` / `faithfulness`：TimeoutError；尝试 3 次；每次异常 ['TimeoutError', 'TimeoutError', 'TimeoutError']

## 失败与缺项分类

- 去重后分类条目：20
- `below_suggested_threshold:answer_correctness`：6
- `below_suggested_threshold:context_precision`：3
- `below_suggested_threshold:context_recall`：5
- `below_suggested_threshold:faithfulness`：5
- `metric_error:answer_correctness:InstructorRetryException`：10
- `metric_error:answer_correctness:TimeoutError`：3
- `metric_error:answer_relevancy:InstructorRetryException`：10
- `metric_error:context_precision:InstructorRetryException`：10
- `metric_error:context_recall:IncompleteOutputException`：1
- `metric_error:context_recall:InstructorRetryException`：8
- `metric_error:faithfulness:InstructorRetryException`：12
- `metric_error:faithfulness:TimeoutError`：2
- `missing_contexts`：1

> 本报告只证明脚本按显式 `--run` 调用 RAGAS 并记录结果。建议门槛尚未冻结，不能把低于建议值自动改写成通过或失败阈值。
