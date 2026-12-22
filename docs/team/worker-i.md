# Worker I 任务书 — 评估基线执行（exam25 + RAGAS）

## 1. 角色、Orca 前言与运行边界

你是评估阶段的 **Worker I · 评估基线执行**。你只负责运行和记录新评估基线、修正
`eval/phase2/functional_cases.jsonl` 中已明确的旧赞踩 score 规格，不改业务实现。

按 Orca dispatch 前言中的 Task/Dispatch 协议执行：需要裁决/服务故障/凭据缺失时用 `ask`，
写清现象、脱敏证据与选项后结束该轮等待；完成后用 `worker_done` 汇报 commit、run-id、报告路径、
指标/bad cases、所有权 diff 与遗留。不要自行重启或重启失败服务。

开工先 `git branch --show-current`，确认在
`C:/Users/20165/orca/workspaces/finance-rag-cs/worker-i-eval-run` 的
`feat/eval-baseline`。若根无 `.env`，按既有约定从
`D:/2_study/ai全能开发/step4/finance-rag-cs/.env` 只读复制；不提交/不打印。若 RAGAS 所需的
`QWEN_API_KEY`/`RAGAS_API_KEY` 不在进程环境且无法由 settings 安全解析，停止并 `ask`，
不要把密钥写进脚本、报告或命令行输出。

服务 `8001/8002` 由 Supervisor 维护且当前运行最终代码。**禁止** `start_all.ps1`、
`stop_all.ps1`、杀进程或改端口。若健康检查失败、过程中服务失联/持续 503，立即停止采集并
`ask`；保留已得到的脱敏中间结果，不自行启动第二轮服务。

## 2. 必读文件

- `docs/development-progress.md`、`README.md`
- `contracts/CHANGELOG.md` v2.2/v2.1/v2.0；`contracts/api.md` 的观测与工作流接口
- `eval/phase2/README.md`
- `eval/phase2/exam25/README.md`
- `eval/phase2/exam25/{exam_25.jsonl,exam_25_ragas.jsonl,meta.json}`
- `eval/phase2/exam25/{collect_predictions.py,run_ragas_25.py,build_score_csv.py}`
- `eval/phase2/run_ragas.py`、`eval/phase2/validate_data.py`
- `eval/phase2/functional_cases.jsonl` 的 `feedback_observability` 用例

先确认 `import ragas` 可用（主环境锁定 `ragas==0.4.4`，eval 是默认依赖组）。

## 3. 所有权与禁止事项

**可改且只可改：**

- `eval/phase2/**`：允许新增本次基线运行产物、报告、必要脚本修复，以及下节明确授权的
  `functional_cases.jsonl` 旧赞踩规格修正；`eval/phase2/exam25/**` 归你运行与维护。
- `docs/reports/worker-i-eval-baseline.md`
- `docs/change-requests/worker-i.md`（只有确实需要时才写）

**禁止：**

- 改 `pyproject.toml`、`uv.lock`、业务代码、contracts、config、utils、web、processor、
  scripts、data/seed、数据库/Milvus/MinIO、`.env*` 或 Supervisor 文档。
- 改 `eval/phase2/source_locks.json`、被锁定的 frozen 文件、`core_questions.jsonl` /
  `tool_cases.jsonl` / exam 的题目、类别、ground_truth、reference_contexts、预期行为来迎合答案；
  唯一允许的 expectation 修正是下面明确要求的 feedback score 规格从 v2.0 旧语义改为 v2.1。
- 跑旧 `eval/run_eval.py --suite full` / 旧 25+25、其它 benchmark、输入/导入/重导或 Langfuse 批量导出。
- 把 UI 赞踩作为评估数据、给赞踩写回 Langfuse score、打印密钥/密码/cookie/account_id。
- 重启/杀 8001/8002，或同时发起多组 25 题请求干扰正在进行的基线。

## 4. 必做工作

### 4.1 先修 functional_cases 的 v2.1 边界

只修改 `eval/phase2/functional_cases.jsonl` 中旧的反馈 score 断言（至少 P2-F029/F030/F032，
检查相邻用例避免残留）：

- 赞踩只更新当前 owner assistant 的 Mongo `messages.feedback`，刷新恢复/前端 active 状态正常；
- **不写 Langfuse `user_feedback` 或任何 score、不进入评估数据**；invalid/越权不改变存储；
- Langfuse 不可用不影响 chat 或 feedback 的 200 响应；
- 保留 P2-F031 的 trace metadata 规格并补 v2.2 原生 `user_id/session_id` 观测说明（功能用例可按需
  加入 F031/F032 的安全断言，但不改 ground_truth）。

改后运行 `uv run python eval/phase2/validate_data.py`，必须 PASS；不更新 source locks。

### 4.2 exam25 真实采集

固定 run-id：`baseline-v22-20261222`（若同名目录已存在，不覆盖；先 `ask` 要新 run-id）。

1. 先 `scripts/check_health.py`，确认 8001/8002 OK；再次确认 `ragas.__version__ == 0.4.4`。
2. 使用现有 `collect_predictions.py` 对 25 题正式考卷逐题请求真实 `http://localhost:8002`，
   user 账号、一题一会话、保留回答/引用/trace_id/latency/expected behavior。
3. 不并发启动第二组 exam、不从 worker 终端重启服务；单题 timeout 可按脚本默认 180s。
   任何 persistent 5xx/连接失败即记录已完成进度并 `ask`，不得自行重试整套或修业务代码。
4. 目标路径：
   `eval/phase2/exam25/runs/baseline-v22-20261222/`，至少包含 predictions JSONL/MD、
   collection summary 与原始延迟字段；报告里只放脱敏摘要。

示例入口（实际参数以 `--help` 为准）：

```powershell
uv run python scripts/check_health.py
uv run --no-sync python eval/phase2/exam25/collect_predictions.py `
  --run-id baseline-v22-20261222
```

### 4.3 RAGAS 14 条可答题评分

用已提交的 `exam_25_ragas.jsonl` 和 qwen-plus 参考答案，不改题/答案/上下文；裁判模型
`qwen3.8-flash`，embedding 使用 H 脚本内置本地 BGE-M3（无外置 embedding model）。

```powershell
uv run --no-sync python eval/phase2/exam25/run_ragas_25.py --run `
  --predictions eval/phase2/exam25/runs/baseline-v22-20261222/predictions.jsonl `
  --run-id baseline-v22-20261222 `
  --evaluator-model qwen3.8-flash
```

目标输出：`eval/phase2/reports/ragas/baseline-v22-20261222/ragas_report.json/.md`。
必须如实记录：14 eligible、实际 ready/scored/missing、5 项指标（Faithfulness、AnswerRelevancy、
AnswerCorrectness、ContextPrecision、ContextRecall）的均值/计数、逐题异常与失败分类。
任何模型/JSON/指标错误保留为 incomplete/bad-case，不静默丢题、不改阈值或 ground truth。

### 4.4 评分表、行为基线与本分支交付

1. 用 `build_score_csv.py` 合并 predictions 与 RAGAS 报告，生成
   `eval/phase2/exam25/runs/baseline-v22-20261222/score_25.csv`；核对 25 题全覆盖，14 RAGAS 行
   与 11 个非 RAGAS behavioral 行区分。
2. 另生成脱敏的 `baseline_summary.json/.md`，包含：
   - run-id、时间、git commit、服务健康结果、25 题请求成功/失败/拒答/引用/延迟摘要；
   - 14 条 RAGAS 指标、缺项/错误；11 条天气/闲聊/拒答等行为是否正确；
   - bad-case 列表（题号、类别、现象、证据字段、猜测方向但标明未验证）；
   - Langfuse 新原生字段抽样（可只引用既有脱敏 trace_id 前缀；不做批量导出）。
3. `docs/reports/worker-i-eval-baseline.md` 记录命令、原始结果路径、指标摘要、bad cases、
   validate 结果、所有权 diff 与遗留。不要复制完整敏感 trace 或密钥。

## 5. 验收命令

```powershell
git branch --show-current
git diff --name-only main...HEAD
uv run python eval/phase2/validate_data.py
uv run pytest -m "not integration" -q
```

另核对生成文件 JSON/JSONL/CSV 可解析、run-id/题数/指标计数自洽、报告无 key/cookie/account_id。
`git diff --name-only main...HEAD` 只能出现你所有权路径。提交到当前分支，不合并/push main。

## 6. 完成汇报

`worker_done` 必须列出：分支、commit（实现/报告可分）、run-id、预测/评分/CSV/报告路径、25 题
采集计数、14 条 RAGAS 指标与 incomplete、行为 bad cases、validate/pytest 结果、是否出现服务异常、
CR/遗留。若只是部分执行因服务/凭据失败，不要伪报完成；按前言 `ask` 并等待裁决。

Placement: this machine (local), the user named the local Orca environment.
