# Worker K 任务书 — 纯 RAG 20 题 + P0 裁判修复 + 重跑基线

## 1. 角色、Orca 前言与运行边界

你是评估优化阶段的 **Worker K · 纯 RAG 20 题评分卷与 P0 评估器修复**。你负责在独立 worktree
建立不污染 holdout 的 20 题纯 RAG 考卷（14 条现有 + 6 条新增）、修复 RAGAS 裁判完整性
（硬超时、有限重试、指标级错误捕获），用真实服务采集 20 题预测并跑完五项 RAGAS，落盘可复核的
CSV 与摘要。**本任务不改任何业务代码、契约、数据或服务。**

按 Orca dispatch 前言使用 `ask` / `worker_done`：

- 需要裁决（题源证据不足需换题、服务持续 5xx/失联、凭据缺失、run-id 冲突、接口语义不清）时，
  用 `ask` 写清现象、脱敏证据、已完成的中间结果与可选方案，然后结束本轮等待；
- 完成后用 `worker_done` 汇报：分支、commit、run-id、考卷/预测/评分/RAGAS/报告路径、20 题采集
  计数、五项指标 mean/observed/missing、逐题缺项与最差题、validate/pytest 结果、所有权 diff、
  CR/遗留。不要伪报未完成或把缺项写成通过。

开工先 `git branch --show-current` 与 `git status --short --branch`，确认在 worktree
`C:/Users/20165/orca/workspaces/finance-rag-cs/worker-k-eval-p0` 的分支 `feat/rag-exam20-p0`。
若根无 `.env`，从 `D:/2_study/ai全能开发/step4/finance-rag-cs/.env` 只读复制；不提交、不打印、
不写入脚本/报告/命令行输出。所有真实模型调用通过 `config.settings` 安全读取凭据，不打印异常正文
中的密钥/URL/请求头。

服务 `8001/8002` 由 Supervisor 维护且当前运行 v2.3 最终代码。**禁止** `start_all.ps1`、
`stop_all.ps1`、杀进程、改端口、重启服务；开始采集前与采集/RAGAS 后运行只读健康检查
`uv run --no-sync python scripts/check_health.py`（8001/8002 应 OK）。若健康检查失败或采集中
持续 5xx/连接失败，立即停止、保留已得到的脱敏中间结果并 `ask`，不自行重启或修业务代码。
采集期间只运行本任务这一套重任务，不并发启动第二套 exam/RAGAS/benchmark。

## 2. 必读文件

- `docs/development-progress.md`
- `docs/evaluation/phase2-plan.md`（尤其 §3 纯 RAG 20 题、§3.3 裁判完整性、§3.4 完成判据、§8 纪律）
- `docs/evaluation/roadmap.md`（§3 数据规范、§4 RAGAS 指标）
- `docs/reports/supervisor.md` 最新收口与评估下一阶段章节
- `docs/reports/worker-i-eval-baseline.md`（首轮基线、缺项与 bad cases）
- `docs/team/worker-i.md`（首轮流程参考；旧 worker 已冻结，不复用其分支/工作树）
- `eval/phase2/README.md`、`eval/phase2/exam25/README.md`
- `eval/phase2/exam25/exam_25.jsonl`、`exam_25_ragas.jsonl`、`meta.json`
- `eval/phase2/exam25/{make_exam.py,collect_predictions.py,run_ragas_25.py,build_score_csv.py,build_baseline_summary.py}`
- `eval/phase2/run_ragas.py`、`eval/phase2/validate_data.py`、`eval/phase2/test_phase2_eval.py`
- `eval/phase2/source_locks.json`、`eval/phase2/phase2_manifest.json`
- `data/seed/manifest.json`；只读确认当前入库文档状态（`docs/development-progress.md` §9：
  Mongo `documents=20` 全 completed、`chunks=1575`、Milvus live 1575）

## 3. 所有权与禁止事项

**可改且只可改：**

- `eval/phase2/**`，用于新增 `eval/phase2/ragas20/**`、必要的 P0 评估器修复、新测试与
  `eval/phase2/reports/ragas/pure-rag20-v1/**` 等运行产物；`eval/phase2/run_ragas.py` 可按 P0
  要求修复（保持既有 dry-run/默认行为/既有测试兼容）。
- `docs/reports/worker-k-eval-p0.md`
- `docs/change-requests/**`（仅确需契约/口径裁决时才写，优先先在报告中说明）

**禁止：**

- 改 `processor/**`、`web/**`、`contracts/**`、`config/**`、`utils/**`、`scripts/**`、`data/**`、
  `pyproject.toml`、`uv.lock`、`.env*`、数据库/Milvus/MinIO、Supervisor 文档、其他 worker 文档；
- 改 `eval/phase2/source_locks.json`、`core_questions.jsonl`、`tool_cases.jsonl`、
  `functional_cases.jsonl`、`phase2_manifest.json`、`validate_data.py` 的既有锁定口径；
- 改/覆盖 `eval/phase2/exam25/**` 既有考卷/脚本（除非只读复用；不要改旧基线）、
  `eval/phase2/reports/ragas/baseline-v22-20261222*`、`eval/phase2/exam25/runs/baseline-v22-20261222/`
  及任何旧 run；不复写旧 RAGAS 报告或 frozen files；
- 改旧题/旧答案/`ground_truth_curated`/`reference_contexts` 来迎合当前系统答案；删题、删指标、
  把 missing 填 0、放宽或冻结阈值；
- 跑旧 25 题/旧 `run_eval.py --suite full`、其他 benchmark、重新导入/写数据库、Langfuse 批量导出；
- 把 UI 赞踩或系统当前回答反写为 ground truth；打印/提交密钥、密码、cookie、account_id。

## 4. 20 题纯 RAG 评分卷规范

新目录建议 `eval/phase2/ragas20/`，**不修改** `exam25` 与冻结文件。所有 20 条必须满足
`category=answerable`、`expected_intent=product_qa`、`expected_refused=false`、
`expected_answer_source=kb`。拒答、天气、通用、闲聊不进入评分卷（继续由行为用例与 8+8 门禁覆盖）。

### 4.1 题号与构成

- 第 1–14 条：现有 `P2-Q001`..`P2-Q014` **原样保留**（直接取自已冻结语义的
  `eval/phase2/exam25/exam_25.jsonl` 对应 answerable 行；题面、`ground_truth_curated`、
  `reference_contexts`、`reference_answer_qwen_plus` 等不改；不要改 P2-Q013 题面或删题）。
- 第 15–20 条：新 ID `P2-Q041`..`P2-Q046`；**不得使用或占用 holdout 的
  `P2-Q026`..`P2-Q040`**；**不得照抄 holdout 的题面**（交付前做 ID 集合不相交与题面完全字符串
  不等于 holdout 的自动校验；新增题自行组织问法，且只依据当前已入库文档证据）。
- 六条新增题主题（先逐题核对当前已入库原文，再定稿题面/答案）：
  1. `P2-Q041`：易方达消费行业股票A的管理费与托管费。
  2. `P2-Q042`：易方达消费行业股票A的投资范围与业绩比较基准。
  3. `P2-Q043`：易方达蓝筹精选混合A的管理费与托管费。
  4. `P2-Q044`：易方达纯债债券A的申购费与赎回费规则。
  5. `P2-Q045`：易方达增强回报债券A的投资范围与业绩比较基准。
  6. `P2-Q046`：易方达货币A的销售服务费。
- 若某主题无法从当前已入库 20 份文档取得清晰、无歧义证据，**停下用 `ask` 提出替代主题与依据**
  并记录原因；不得根据季报猜测概要费率，不得为了凑数引入未入库资料。

### 4.2 证据与字段边界

- 当前已入库为 **20 份**：原 19 份 + `易方达消费行业股票A-基金产品资料概要更新-20261130.pdf`。
  `易方达沪深300ETF联接A-基金产品资料概要更新-20261130.pdf` **仍未入库**，不得作为任何
  `reference_contexts` 来源（其季报仍可用于既有相关题目的既有证据）。
- 先只读确认当前入库文档清单（例如只读查询 Mongo `documents` 或核对现有状态记录；禁止写库）。
  在 `eval/phase2/ragas20/` 下写独立 manifest 记录本卷 20 份证据范围/allowlist 与文件哈希；
  **不得修改** `eval/phase2/source_locks.json`、`phase2_manifest.json`、`data/seed/manifest.json`。
- 每条必须包含：
  `id / question / category / expected_intent / expected_refused / expected_answer_source /
  ground_truth_curated / reference_contexts / reference_answer_qwen_plus / ground_truth /
  expected_doc_keywords / evidence_status / source_document / notes`
  （可加 schema_version、source_type、expected_answer_contains 等辅助字段，字段语义清晰并校验）。
- `reference_contexts` 只能引用当前已入库 20 份文档；每个元素必须含 `source_document`
  （与库内/manifest 完全一致的文件名）、`locator`（页码/章节/表名等定位）、`excerpt`
  （原文摘录，非改写），建议含 `source_type`。`source_document` 顶层字段明确主文档。
- `reference_answer_qwen_plus`：用 `qwen-plus` 仅依据该题 `reference_contexts` 生成（可参考
  `exam25/make_exam.py` 的系统提示；temperature=0；不改模型；不打印密钥；失败有限重试，仍失败
  则记录并 `ask`/如实报告，不伪造）。`ground_truth` 明确等于 `reference_answer_qwen_plus`
  （qwen-plus 参考答案），`ground_truth_curated` 为人工/原公告核对事实；二者若冲突，以当前入库
  公告原文为准并在 `notes` 记录冲突与处理。**禁止**用系统当前答案反写任何参考答案。
- `evidence_status` 明确为有依据（如 `grounded_in_kb`）；`notes` 记录题源、文档定位与核对说明。
- 生成可读考卷：`eval/phase2/ragas20/exam_20.jsonl`、`exam_20.csv`（UTF-8 BOM 可读）、
  `exam_20_ragas.jsonl`（供 RAGAS 的 20 条，`ground_truth` 为 qwen-plus 参考答案，
  `ground_truth_curated` 保留）、`manifest.json`（20 份文档 allowlist/哈希、题号范围、
  holdout 未使用说明）、`meta.json`、`README.md`。
- 新增离线校验脚本（如 `eval/phase2/ragas20/validate_ragas20.py`）与离线测试，至少校验：
  20 行、20 个唯一 ID、全部 answerable/product_qa/refused=false/kb、必填字段齐全、
  14 条旧题与原 exam25 对应字段逐项一致、6 条新题在 `P2-Q041..Q046`、
  无 `P2-Q026..P2-Q040` ID、新题题面不等于任何 holdout 题面、
  所有 `reference_contexts.source_document` 属于当前 20 份入库 allowlist 且不含沪深300联接概要、
  每段 excerpt/locator 非空、`ground_truth == reference_answer_qwen_plus` 且 `ground_truth_curated`
  非空、qwen-plus 参考答案非空、每条 `expected_doc_keywords` 非空、无拒答/天气/通用/闲聊混入。
  不改坏 `eval/phase2/validate_data.py` 的既有校验（旧 19 份口径/锁定哈希保持 PASS）。

## 5. P0 裁判完整性修复

- 裁判模型保持 **`qwen3.8-flash`**，不得擅自换模型/供应商；embedding 使用本地 BGE-M3，
  保持 `run_ragas.py` 既有串行锁/单并发，不混用外部 embedding，不在评分时并发第二套重任务。
- 单请求硬超时 **90–120 秒**（默认可用 90，或 120；必须是硬超时、可配置并写入报告 limits，
  不得无限等待），不提高并发来抢时间；保持 `max_concurrency <= 2`（默认 2 或更低）。
- 对每个指标/裁判请求做**有限重试**（建议 2–3 次尝试、指数或线性退避，带抖动可选），记录每次
  异常类型与尝试次数；不得无限重试。重试仍失败时保留 `metric_errors`/missing，**不得填 0、
  不得删题、不得删指标、不得改 ground_truth 或放宽阈值**。
- 指标级错误捕获：五个指标（faithfulness、answer_relevancy、answer_correctness、
  context_precision、context_recall）分别捕获异常；单指标失败不影响其余指标记录；逐题
  `metric_errors` 含指标名、最终异常类型与尝试摘要（脱敏，不含密钥/请求头/完整异常正文）。
- 报告需保留每次失败/缺项证据（precheck failure、metric_errors、尝试次数/异常类型）；
  新运行只接受新 run-id；**不覆盖**旧 `baseline-v22-20261222` 报告/目录；输出目录必须位于
  `eval/phase2/reports/ragas/<run-id>/`。
- 修复可落在 `eval/phase2/run_ragas.py` 或新增复用封装/脚本中；必须保持既有
  `eval/phase2/test_phase2_eval.py`（dry-run 不导入 ragas、precheck 分类、输出目录限制等）
  与 `eval/phase2/exam25` 旧入口兼容。新增针对超时/重试/指标级错误/不填 0 的离线单测
  （mock，不真实联网）。

## 6. 采集与 RAGAS 重跑流程

固定建议 run-id：**`pure-rag20-v1`**（若 `eval/phase2/ragas20/runs/pure-rag20-v1/` 或对应
RAGAS 报告目录已存在非空，不要覆盖；先 `ask` 指定新 run-id）。

1. 前置：`uv run --no-sync python scripts/check_health.py`（8001/8002 OK）；
   `uv run --no-sync python eval/phase2/validate_data.py` PASS；
   `uv run --no-sync python eval/phase2/ragas20/validate_ragas20.py` PASS；
   确认 `ragas.__version__ == 0.4.4`。
2. 用真实 `http://localhost:8002` 采集 20 题（user 账号、一题一会话、`web_search=false`、
   `selected_products=[]`，保留 answer/citations/retrieved_contexts/trace_id/latency_ms/
   answer_source/intent/refused/error 等原始字段；可复用/封装 `exam25/collect_predictions.py`
   的 `--exam`/`--output-dir` 或新写 `ragas20/collect_predictions.py`，不改旧脚本默认行为）。
   输出到 `eval/phase2/ragas20/runs/pure-rag20-v1/`（至少 predictions.jsonl、predictions.csv、
   meta.json）。单题 timeout 可按脚本默认 180s；记录实际采集耗时。目标 20/20 请求成功、
   20/20 非空、`answer_source=kb`、有引用；若某题（如 P2-Q013）仍 0 引用/异常，如实记录为
   当前行为 bad case 与 precheck failure，**不修改题目/答案/业务**。
3. RAGAS 五项对 20 题（使用 `exam_20_ragas.jsonl` 与纯 RAG predictions）运行：
   judge `qwen3.8-flash`、本地 BGE-M3、上述超时/重试/错误捕获口径。若存在 precheck
   missing_contexts（如 Q013），用等价 `--allow-incomplete` 留证并记录，不静默删题、不伪造
   contexts。输出 `eval/phase2/reports/ragas/pure-rag20-v1/ragas_report.json` 与
   `ragas_report.md`（可复用/扩展 run_ragas 报告字段；不得覆盖旧目录）。
4. 用脚本合并生成 **`eval/phase2/ragas20/runs/pure-rag20-v1/score_rag20.csv`**：20 题全覆盖、
   含题面/类别/expected_ok/refused/answer_source/intent/trace_id/latency_ms/context_count/error/
   reference_answer_qwen_plus/ground_truth_curated/answer/五项分数/metric_errors；缺失保持空白，
   **不填 0**。可参考 `exam25/build_score_csv.py` 另写 `ragas20/build_score_rag20.py`。
5. 生成脱敏 **`eval/phase2/ragas20/runs/pure-rag20-v1/baseline_rag20_summary.json`** 与
   **`baseline_rag20_summary.md`**：run-id、时间、采集时 git commit、服务健康前后结果、
   20 题采集计数（成功/错误/非空/answer_source=kb/有引用/延迟 mean/P50/P95/max）、
   五项指标各自 mean/min/max/observed/missing（明确分母为 20 eligible；missing 与 observed 分列，
   不把 missing 当 0）、逐题缺项/precheck/metric_errors 与尝试摘要、最差题列表（按指标最低与
   fixture 观察）、P2-Q013 现状、门槛未冻结声明、无密钥/cookie/account_id。若 RAGAS 仍缺项，
   按计划如实记为“有外部阻塞的未完成”，不伪报 20/20 完整。

## 7. 验收命令与提交

```powershell
git branch --show-current
git diff --name-only main...HEAD
uv run --no-sync python scripts/check_health.py
uv run --no-sync python eval/phase2/validate_data.py
uv run --no-sync python eval/phase2/ragas20/validate_ragas20.py
uv run --no-sync pytest eval/phase2/test_phase2_eval.py -q
uv run --no-sync pytest -m "not integration" -q
```

- 另核对生成 JSON/JSONL/CSV 可解析、run-id/题数/指标计数自洽、报告无 key/secret/cookie/
  account_id；`git diff --name-only main...HEAD` 只出现你所有权路径（`eval/phase2/**`、
  `docs/reports/worker-k-eval-p0.md`、必要的 `docs/change-requests/**`）。
- `docs/reports/worker-k-eval-p0.md` 写：命令、证据核对（20 份文档、6 新题来源与摘录定位、
  holdout 未污染校验）、P0 修复说明、采集/评分路径与计数、五项指标 mean/observed/missing、
  最差题与 Q013 现状、validate/pytest 原始结果、所有权 diff、遗留/CR。不复制密钥或敏感 trace。
- 提交到当前分支 `feat/rag-exam20-p0` 并 push origin 分支（GitHub 偶发 502/重置则重试并记录；
  失败在 `worker_done` 给 commit hash）。**不要合并 main、不要 push main、不要改旧分支/工作树。**

Placement: this machine (local), the user named the local Orca environment.
