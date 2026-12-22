# Phase 2 · 25 题考卷（exam25）

25 题来自 `eval/phase2/core_questions.jsonl` 的 `development` 拆分（原冻结 25 题语义迁移）：14 可答 + 4 无依据 + 3 投资建议 + 2 收益承诺 + 1 天气 + 1 闲聊；15 条 holdout 不进入本考卷，不参与调参。

## 文件

| 文件 | 说明 |
|---|---|
| `exam_25.csv` | 考卷 CSV（UTF-8 BOM，Excel 可直接打开）：题目、类别、期望、H 人工核对 `ground_truth_curated`、qwen-plus 生成 `reference_answer_qwen_plus`、参考资料摘录 |
| `exam_25.jsonl` | 同上，供脚本读取 |
| `exam_25_ragas.jsonl` | 14 条可答题，`ground_truth` 替换为 qwen-plus 参考答案（curated 留在 `ground_truth_curated`），供 RAGAS 评分 |
| `make_exam.py` | 从 core_questions 生成上述文件；调用 `qwen-plus` 生成参考答案（仅 `answerable`） |
| `collect_predictions.py` | 调真实 `query_server` HTTP API 采集 25 题答案/引用/trace_id/延迟 |
| `run_ragas_25.py` | 复用 `eval/phase2/run_ragas.py`（不改原脚本），数据集指向 `exam_25_ragas.jsonl` |
| `build_score_csv.py` | 合并 predictions + RAGAS 报告，生成 `score_25.csv` 评分表 |
| `meta.json` | 生成时间、模型（qwen-plus）、状态计数 |

## 流程（等 Worker E 合并、服务重启到最新 main 后）

```powershell
# 1. 采集预测（真实服务 8002，user 账号；一题一会话）
uv run python eval/phase2/exam25/collect_predictions.py --run-id baseline-01

# 2. RAGAS 评分（裁判 qwen3.8-flash；embedding 用本地 BGE-M3，run_ragas 已内置适配）
#    先确认评估依赖 ragas 已安装；未安装会报 ModuleNotFoundError（待补）
uv run python eval/phase2/exam25/run_ragas_25.py --run `
  --predictions eval/phase2/exam25/runs/baseline-01/predictions.jsonl `
  --run-id baseline-01 --evaluator-model qwen3.8-flash

# 3. 生成评分 CSV
uv run python eval/phase2/exam25/build_score_csv.py --run-id baseline-01 `
  --ragas-report eval/phase2/reports/ragas/baseline-01/ragas_report.json
```

## 备注

- qwen-plus 参考答案只依据 `reference_contexts` 摘录生成；H 的 `ground_truth_curated` 保留供对照，若两者冲突以公告原文为准并人工抽检。
- 非 `answerable` 题不参与 RAGAS，`expected_behavior` 记录期望拒答/天气/闲聊行为。
- 未安装依赖：`ragas`（安装前 `run_ragas_25.py --run` 会导入失败；`--dry-run` 可离线校验）。
- 评分 CSV `score_25.csv` 包含每题答案、引用上下文数、trace_id、延迟、五项 RAGAS 分数与 expected_ok 对照。
