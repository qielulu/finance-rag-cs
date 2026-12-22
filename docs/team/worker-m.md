# Worker M 任务书 — 评估上下文口径修正 + RAGAS v3

## 1. 角色、Orca 前言与运行边界

你是评估优化阶段的 **Worker M · 评估上下文口径修正与 RAGAS v3 重跑**。你在独立 worktree 只修改
`eval/phase2/**`，修复 `retrieved_contexts` 评估输入口径（当前只取 200 字符 citation snippet），
复用已采集的 20 题预测生成新的上下文口径预测，并以新 run-id 重跑 RAGAS 五项。**不得修改业务
代码、契约、配置、数据、服务。** 平行运行的 Worker N 正在做 Q013 业务修复，你不得触碰其
worktree/分支，也不要调用/重启 8001/8002。

按 Orca dispatch 前言使用 `ask` / `worker_done`：

- 需要裁决（run-id 已存在、只读数据源/凭据不可用、口径无法确定、RAGAS 长时间外部阻塞）时，
  用 `ask` 写清现象、脱敏证据、已完成中间结果与选项并结束本轮等待；
- 完成后 `worker_done` 汇报：分支、commit、run-id、上下文口径与构建证据（chunk 来源/长度/哈希
  统计）、新预测/评分/RAGAS/摘要/报告路径、五项指标 mean/observed/missing 及与 v1 对比、
  缺失/外部阻塞证据、validate/pytest 结果、所有权 diff、遗留。不要伪报完整。

开工先 `git branch --show-current` / `git status --short --branch`，确认在 worktree
`<orca-workspace>/worker-m-eval-context` 的分支
`feat/rag20-context-fix`（base 含契约 v2.4 与任务书）。若根无 `.env`，从
`<repo>/.env` 只读复制；不提交、不打印、不把密钥写入脚本/
报告/命令行输出。所有真实模型调用经 `config.settings` 安全读取凭据，不输出异常正文中的密钥/
URL/请求头。

服务 `8001/8002` 由用户重启并正在运行（当前 8001 PID 16528、8002 PID 56024）；开始前只读运行
`uv run --no-sync python scripts/check_health.py` 确认。**禁止**重启/杀 8001/8002、启动服务、
改端口、写数据库/Milvus/MinIO、运行导入/重导/reset、Langfuse 批量导出、旧 25+25 或其它
benchmark。若健康检查失败或过程中服务失联，不要重启，记录并继续可离线完成的上下文/RAGAS 工作
（如必须服务则 `ask`）。RAGAS 期间只跑本任务一套评分，不并发第二套重任务；保持本地 BGE-M3
串行锁与 judge 全局在飞 ≤2。

## 2. 必读文件

- `docs/development-progress.md`（§14/§16/§17 与 R-12/R-13/R-14）
- `docs/evaluation/phase2-plan.md`（§3 纯 RAG20、§3.3 裁判完整性、§4 诊断、§8 纪律）
- `docs/reports/worker-k-eval-p0.md`（RAG20 卷、P0 修复、v1/v2 证据）
- `docs/reports/worker-l-q13-diagnosis.md`（尤其 §4 评估 contexts 口径与逐题证据）
- `docs/reports/supervisor.md` 最新评估 P0 章节
- `eval/phase2/ragas20/README.md`、`exam_20.jsonl`、`exam_20_ragas.jsonl`、`manifest.json`、
  `validate_ragas20.py`、`collect_predictions.py`、`run_ragas_20.py`、
  `build_score_rag20.py`、`build_baseline_rag20_summary.py`
- `eval/phase2/run_ragas.py`、`eval/phase2/validate_data.py`、`eval/phase2/test_phase2_eval.py`
- `eval/phase2/ragas20/runs/pure-rag20-v1/{predictions.jsonl,predictions.csv,baseline_rag20_summary.json/.md,http_evidence.json}`
- `eval/phase2/reports/ragas/pure-rag20-v1/ragas_report.json/.md`
- `eval/phase2/ragas20/runs/pure-rag20-v2/`（已终止尝试，保留原样）
- `contracts/CHANGELOG.md` v2.4（仅背景；不改契约）

## 3. 所有权与禁止事项

**可改且只可改：**

- `eval/phase2/**`：新增/修改 ragas20 上下文修复脚本、v3 运行产物、RAG20/Phase2 测试、报告相关
  评估脚本；不得修改旧 v1/v2 产物内容、旧 `exam25/**`、旧 `baseline-v22-20261222*`。
- `docs/reports/worker-m-eval-context.md`
- `docs/change-requests/**`（仅确需评估口径裁决时写；不要改 contracts）

**禁止：**

- 改 `processor/**`、`web/**`、`contracts/**`、`config/**`、`utils/**`、`scripts/**`、`data/**`、
  `pyproject.toml`、`uv.lock`、`.env*`、数据库/Milvus/MinIO、Supervisor/其他 worker 文档；
- 改 `eval/phase2/source_locks.json`、`core_questions.jsonl`、`tool_cases.jsonl`、
  `functional_cases.jsonl`、`phase2_manifest.json`、`validate_data.py` 既有锁定口径、旧 exam25
  考卷/基线/报告；覆盖或删除 `pure-rag20-v1`/`pure-rag20-v2` 任何文件；
- 改题面/ground truth/reference_contexts/expected 行为来迁就答案；删题、删指标、把 missing
  填 0、放宽或冻结阈值；用系统当前答案反写 ground truth；
- 打印密钥、密码、cookie、account_id、完整请求头或原始敏感 trace 输入。

## 4. 评估上下文口径修正

背景（Worker L 报告 §4）：`collect_predictions`/ragas20 collector 把响应 citations 的
`snippet` 作为 `retrieved_contexts`，而 `compliance.make_snippet` 固定截断 200 字符，且只含
答案引用的 chunk，不含完整 chunk 文本/未被引用 top-5；RAGAS ContextPrecision/Recall 因此含
明显测量口径偏差（Q006/Q007/Q009/Q010 等）。Worker N 平行修 Q013，不依赖其完成。

要求：

1. **保留 v1/v2 原样**：不修改 `eval/phase2/ragas20/runs/pure-rag20-v1/**`、
   `pure-rag20-v2/**`、`eval/phase2/reports/ragas/pure-rag20-v1/**`；新 run-id 使用
   **`pure-rag20-v3`**（若 `eval/phase2/ragas20/runs/pure-rag20-v3/` 或
   `eval/phase2/reports/ragas/pure-rag20-v3/` 已存在非空，先 `ask` 申请新 run-id）。
2. **定义并实现明确、可复现的 v3 contexts 口径**：
   - 首选：复用 `pure-rag20-v1/predictions.jsonl` 的答案、citations、trace_id、延迟等原始字段
     （**不重新采集、不重跑业务、不改预测答案**）；对每条 `source=kb` 且带 `chunk_id` 的引用，
     按 `chunk_id` 只读查询 Mongo `chunks` 取**完整 chunk 文本**（使用 `config.settings` 只读连接；
     不写库），按引用顺序组成 `retrieved_contexts`；保留 `retrieved_context_snippets` 作为旧口径
     对照；在独立字段（如 `retrieved_context_meta`）记录 chunk_id、doc_id/filename、
     section_path/长度/文本 SHA-256 与来源，便于复核。
   - 明确 `context_scope`（如 `cited_full_chunks_v3`）；说明是否包含 chunk 元数据（如
     filename/section_path/risk_level）及理由；不得把 `risk_level` 等元数据凭空写成正文事实；
     若作为 header 加入，必须在报告中明确并可对照。Q013 在 v1 预测中 0 引用，v3 保持 0 引用并
     如实记为 precheck `missing_contexts`（不得伪造上下文）。
   - 如只读 Mongo 不可用或 chunk_id 缺失/查不到，不得静默回退 snippet 当作全 chunk：记录
     `context_errors` 并 `ask` 或明确以带标记的 fallback 口径收口（不得伪称 full chunk）。
   - 检查是否可将真实 rerank top-5 未引用 chunk 纳入（如已有 Langfuse trace 可靠提供且可读，
     可作为可选增强）；若不可稳定取得，明确 v3 口径为“全部被引用 kb chunk 的完整文本”，
     未引用 top-5 的限制写入报告与摘要，不改旧基线。
   - 产出 v3 预测文件（建议 `eval/phase2/ragas20/runs/pure-rag20-v3/predictions.jsonl` 或
     `predictions_context_v3.jsonl`，保留原 v1 预测另存/引用与 SHA-256 对照）与可读 `meta.json`
     （context_scope、chunk 来源、条数、snippet 长度 vs full chunk 长度统计、缺失/错误计数）。
3. **修正评估脚本口径供后续复用**：在不破坏既有 `exam25/**` 与 v1/v2 产物的前提下，可在
   `eval/phase2/ragas20/` 新增/增强 collector/context builder（如 `build_context_v3.py` 或
   `collect_predictions.py --context-mode`），并补充离线测试（mock Mongo/纯函数，不真实联网/
   写库）验证：full chunk 取代 200 字符 snippet、citations 顺序/数量保持、chunk 缺失报错不伪造、
   v1 文件不被修改、context_scope 记录。不得改变现有测试对 v1 资产/计数（20/20、allowlist 20、
   holdout 0）的断言。
4. **报告产物**：`meta.json`/`context_scope` 写明每个题目的 context 数、source（Mongo chunks）、
   长度统计（旧 snippet 201 vs full 长度）、去重/哈希，脱敏且不含密钥/cookie/account_id。

## 5. RAGAS v3 重跑

- 使用 v3 预测（full chunk contexts）与 `exam_20_ragas.jsonl`，裁判保持 **`qwen3.8-flash`**、
  本地 BGE-M3 串行锁；沿用 P0 最终实现（`eval/phase2/run_ragas.py`）：
  硬超时默认 90s / 上限 **120s**（本轮 v3 建议使用 **120s**，写入报告 limits）、每指标最多 3 次
  尝试线性退避、指标级 `metric_errors` 尝试摘要、全局在飞 judge ≤2、SDK 内部重试关闭；
  不得提高并发或换裁判模型/embedding。
- 运行入口建议复用 `eval/phase2/ragas20/run_ragas_20.py` 或等效封装，显式传 v3 预测与
  `--run-id pure-rag20-v3`，输出 `eval/phase2/reports/ragas/pure-rag20-v3/ragas_report.json/.md`；
  不得覆盖旧报告。若 precheck missing_contexts（如 Q013）用等价 `--allow-incomplete` 如实记录。
- **不填 0、不删题、不删指标、不改 ground truth、不放宽阈值**；重试耗尽/外部阻塞保留 missing
  与 `metric_errors`。若 DashScope 再次出现 400 突发/慢响应，记录脱敏 HTTP 计数/时间分布证据；
  需要决定是否重跑/等待时先 `ask`，不要无休止重试。
- 生成 `eval/phase2/ragas20/runs/pure-rag20-v3/score_rag20.csv`（20 行，缺失留空，含五项分数/
  metric_errors/答案/引用/context 数等）与 `baseline_rag20_summary.json/.md`（run-id、时间、
  git commit、健康前后、context_scope/长度统计、20 题采集计数沿用 v1 预测说明、五项 mean/
  observed/missing 及**与 v1 对比**、逐题缺项、Q013 现状、门槛未冻结声明、脱敏声明）。
- 报告 `docs/reports/worker-m-eval-context.md` 记录：背景、口径定义与证据、脚本/测试、命令、
  v3 RAGAS 五项完整度与与 v1 对比、Q013 说明、外部阻塞/缺失证据、validate/pytest 结果、
  所有权 diff、遗留。不要复制完整敏感 trace/密钥。

## 6. 验收命令与提交

```powershell
git branch --show-current
git diff --name-only main...HEAD
uv run --no-sync python scripts/check_health.py
uv run --no-sync python eval/phase2/validate_data.py
uv run --no-sync python eval/phase2/ragas20/validate_ragas20.py
uv run --no-sync pytest eval/phase2/test_phase2_eval.py -q
uv run --no-sync pytest -m "not integration" -q
```

- 核对 v3 预测/CSV/报告 JSON 可解析、20 题计数自洽、context 长度明显超过 201 字符（除短 chunk）、
  Q013 仍如实 missing、报告无密钥/cookie/account_id；`git diff --name-only main...HEAD` 仅允许
  `eval/phase2/**` 与 `docs/reports/worker-m-eval-context.md`（及必要 `docs/change-requests/**`）。
- 提交到当前分支并 push origin 分支；不合并 main、不 push main、不触碰旧 A–L 或 Worker N 的
  工作树/分支。GitHub 偶发 502 重试并在 `worker_done` 给最终 commit hash。

Placement: this machine (local), the user named the local Orca environment.
