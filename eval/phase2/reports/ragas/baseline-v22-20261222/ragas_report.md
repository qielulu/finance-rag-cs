# Phase 2 RAGAS 评估报告

- 状态：`completed`
- 执行时间：`2026-12-22T10:23:37.307274Z`
- 数据 SHA-256：`6b2c1c22d99ae09980fd262d3043d0bb4b062c523eac1f31d6e4c3679819c02a`
- 预测 SHA-256：`f08fe8424eec6210147d3ebb28a14bb390d83b8da0def4d329bef0d300f875c4`
- 评估模型：`qwen3.8-flash`
- 嵌入：`local_bge`
- eligible / ready：`14` / `13`

## 指标

| 指标 | 均值 | 最小 | 最大 | 观测数 | 建议门槛（未冻结） |
|---|---:|---:|---:|---:|---:|
| faithfulness | 0.3375 | 0.0000 | 0.5714 | 6 | 0.85 |
| answer_relevancy | 0.9041 | 0.7165 | 1.0000 | 13 | 0.80 |
| answer_correctness | 0.6080 | 0.4274 | 0.7236 | 6 | 0.75 |
| context_precision | 0.6325 | 0.0000 | 1.0000 | 13 | 0.70 |
| context_recall | 0.6661 | 0.1000 | 1.0000 | 13 | 0.80 |

## 失败与缺项分类

- 去重后分类条目：14
- `below_suggested_threshold:answer_correctness`：6
- `below_suggested_threshold:answer_relevancy`：3
- `below_suggested_threshold:context_precision`：6
- `below_suggested_threshold:context_recall`：7
- `below_suggested_threshold:faithfulness`：6
- `metric_error:answer_correctness:IncompleteOutputException`：5
- `metric_error:answer_correctness:InstructorRetryException`：2
- `metric_error:faithfulness:IncompleteOutputException`：6
- `metric_error:faithfulness:InstructorRetryException`：1
- `missing_contexts`：1

> 本报告只证明脚本按显式 `--run` 调用 RAGAS 并记录结果。建议门槛尚未冻结，不能把低于建议值自动改写成通过或失败阈值。
