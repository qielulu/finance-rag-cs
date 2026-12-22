# Phase 2 RAGAS 评估报告

- 状态：`completed`
- 执行时间：`2026-12-22T09:21:15.049067Z`
- 数据 SHA-256：`fb6081345e920d2d0a155ee03c5367f06ed1c0fbb02bde81da4a996b9857d3d1`
- 预测 SHA-256：`f08fe8424eec6210147d3ebb28a14bb390d83b8da0def4d329bef0d300f875c4`
- 评估模型：`qwen3.8-flash`
- 嵌入：`local_bge`
- eligible / ready：`27` / `13`

## 指标

| 指标 | 均值 | 最小 | 最大 | 观测数 | 建议门槛（未冻结） |
|---|---:|---:|---:|---:|---:|
| faithfulness | 0.2946 | 0.0000 | 0.6000 | 7 | 0.85 |
| answer_relevancy | — | — | — | 0 | 0.80 |
| answer_correctness | — | — | — | 0 | 0.75 |
| context_precision | 0.7308 | 0.0000 | 1.0000 | 13 | 0.70 |
| context_recall | 0.6473 | 0.1000 | 1.0000 | 13 | 0.80 |

## 失败与缺项分类

- 去重后分类条目：27
- `below_suggested_threshold:context_precision`：4
- `below_suggested_threshold:context_recall`：7
- `below_suggested_threshold:faithfulness`：7
- `metric_error:answer_correctness:IncompleteOutputException`：7
- `metric_error:answer_correctness:RuntimeError`：6
- `metric_error:answer_relevancy:RuntimeError`：13
- `metric_error:faithfulness:IncompleteOutputException`：5
- `metric_error:faithfulness:InstructorRetryException`：1
- `missing_contexts`：1
- `missing_prediction`：13

> 本报告只证明脚本按显式 `--run` 调用 RAGAS 并记录结果。建议门槛尚未冻结，不能把低于建议值自动改写成通过或失败阈值。
