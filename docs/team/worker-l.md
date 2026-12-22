# Worker L 任务书 — Q013 只读根因诊断 + 高延迟/低上下文初步定位

## 1. 角色、Orca 前言与运行边界

你是评估优化阶段的并行只读诊断 **Worker L**。Worker K 同时在另一 worktree 做纯 RAG 20 题与
P0 评估器修复；你只做只读根因分析与初步定位，**不改任何业务代码、评估数据、评估脚本、契约、
配置、数据库、服务或测试**，也不调用大量真实 LLM。

按 Orca dispatch 前言使用 `ask` / `worker_done`：

- 证据不足、关键代码/产物路径不存在或许可不清时用 `ask` 写清现象与选项并结束该轮等待；
- 完成后用 `worker_done` 汇报 commit、报告路径、Q013 根因证据（文件:行/调用链/复现）、
  最小修复建议、高延迟 span 证据、低上下文指标初步假设、所有权 diff、遗留；
- 猜测必须标明未验证，不得伪报已完成验证。

开工先 `git branch --show-current` 与 `git status --short --branch`，确认在 worktree
`C:/Users/20165/orca/workspaces/finance-rag-cs/worker-l-q13-diagnosis` 的分支
`feat/q13-diagnosis`。若根无 `.env`，从
`D:/2_study/ai全能开发/step4/finance-rag-cs/.env` 只读复制；不提交、不打印、不把密钥写入报告或
脚本输出。

只读边界：

- **禁止**改业务/评估/文档以外任何文件；**禁止**重启/杀 8001/8002、启动服务、写数据库/Milvus/
  MinIO、运行导入/重导/reset、运行旧 25 题/其他 benchmark、批量导出 Langfuse、修改评估基线或
  predictions/RAGAS 报告；不要触碰 Worker K 的 worktree/分支/运行目录。
- 允许只读查看仓库代码、`eval/phase2/exam25/runs/baseline-v22-20261222/**`、
  `eval/phase2/reports/ragas/baseline-v22-20261222/**`、`docs/**`，以及只读查看已有
  Langfuse trace（若凭据可用；只读、脱敏、不打印 key/secret/原始用户标识/敏感输入）。
- 优先使用离线代码审查、现有单测/mock/临时只读 Python 分析（不写入仓库）复现；**不要调用大量
  真实 LLM**；如确需 1–2 次轻量真实请求验证，需先说明理由、避免并发重任务、在报告记录次数与
  脱敏结果，且不得污染任何评估报告/数据文件。不要调用 RAGAS 评分。

## 2. 必读文件

- `docs/development-progress.md`（§14 首轮基线、§16 已知问题与评估待办）
- `docs/evaluation/phase2-plan.md`（§4 并行只读诊断、§5 P1 Q013、§8 纪律）
- `docs/evaluation/roadmap.md`（§6 诊断与优化流程、§4 指标）
- `docs/reports/supervisor.md` 最新收口/评估下一阶段章节
- `docs/reports/worker-i-eval-baseline.md`（首轮基线、Q013 与缺项）
- `contracts/CHANGELOG.md` v2.3/v2.2/v2.1/v2.0；`contracts/data-model.md`、`contracts/api.md`
  中澄清/多产品/槽位/重写/检索相关条款（只读，不改契约）
- `eval/phase2/exam25/runs/baseline-v22-20261222/{predictions.jsonl,baseline_summary.json,.md}`
- `eval/phase2/reports/ragas/baseline-v22-20261222/ragas_report.json`
- 业务代码（只读）：`processor/query_processor/nodes/a_intent.py`、`dialogue.py`、
  `nodes/b_rewrite.py`、`nodes/c_retrieve.py`、`nodes/d_rerank.py`、`nodes/e_judge.py`、
  `nodes/f_generate.py`、`nodes/g_compliance.py`、`graph.py`、`state.py`、`service.py`、
  `query_normalization.py`、`observability.py`，以及相关 `tests/processor/query_processor/**`

## 3. 所有权与禁止事项

**可改且只可改（只允许新增/修改文档）：**

- `docs/reports/worker-l-q13-diagnosis.md`
- `docs/change-requests/**`（仅当需要契约/口径裁决时写，例如“多产品客观对比 vs 单选澄清”的
  契约边界；不要改 contracts 本身）

**禁止：** 修改 `processor/**`、`web/**`、`tests/**`、`contracts/**`、`config/**`、`utils/**`、
`scripts/**`、`eval/**`、`docs/development-progress.md`、`docs/reports/supervisor.md`、
其他 worker 文档；不改旧基线/预测/评分报告；不重建/重跑评估；不提交临时脚本/结果文件到仓库。

## 4. 诊断任务

### 4.1 P2-Q013 多产品对比/澄清只读根因（主任务，P1 前置）

背景：首轮基线 `baseline-v22-20261222` 中 `P2-Q013`
「易方达纯债债券A和易方达增强回报债券A的管理费与风险等级有什么区别？」返回
「您提到了多只基金，请问本次想查询哪一只？可选：易方达纯债债券A（110037）、易方达增强回报债券A（110017）。」
`answer_source=kb`、`refused=false`、citations=0、`latency_ms=0`、trace_id 前缀 `27971c7f`。

要求：

1. 沿调用链给出证据：`a_intent.py`（意图/槽位/多实体抽取）→ `dialogue.py`（产品/多产品/
   份额澄清判断与返回）→ `b_rewrite.py`（若到达）→ `graph.py` 路由/早退 → 最终生成/合规。
   定位到具体函数/分支/行号（`path:line`），解释两产品“管理费/风险等级对比”为何被折算成
   “多只基金请选一只”单选澄清，并说明是否在意图/槽位阶段已丢失比较语义、还是澄清策略
   未区分“明确比较”与“未指定单产品”。
2. 用离线单测/现有 mock/最小只读复现（如调用纯函数或 Fake state）展示同一输入触发该分支，
   记录复现命令与脱敏输出；不要改已有测试。若只能静态推断，明确标注证据强度/未验证点。
3. 给出**最小修复建议**（不直接改代码）：建议修改点、判断条件（例如显式比较关系/多产品并列
   与真正单选歧义的边界）、需要保留的既有澄清用例（缺产品/多产品未指定/份额歧义等）与建议
   新增测试矩阵、可能的契约/口径影响（如涉及契约变更写 CR 文档）。
4. 列出当前多产品/澄清相关已有测试，评估修复回归风险；不得建议删掉比较条件、放宽拒答或
   编造事实来通过。

### 4.2 高延迟初步定位（只读）

首轮 25 题服务延迟（仅记录）：mean 13887.2ms、P50 11653ms、P95 35056ms、max 43438ms；
top：P2-Q007 43.4s、P2-Q009 35.1s、P2-Q012 34.2s、P2-Q001 27.4s（对应 trace_id 可在
predictions.jsonl 取脱敏前缀）。

- 按可用证据拆解耗时：intent / rewrite / query embedding / Milvus 检索 / rerank / judge /
  generation 等（优先只读读取已有 Langfuse trace span 时间戳与 duration，或已有代码/记录；
  如 Langfuse 不可用，明确说明并基于代码路径、已知 O4 并行/串行锁、BGE 冷加载等给出推断）。
- 给出 top 题的耗时占比/主要瓶颈与可优化面（只给方向，不在 P0 改性能），区分冷启动/热态、
  外部 API 波动、rewrite 超时回退、rerank/生成 token 长度等因素；证据不足处标未验证。

### 4.3 低上下文指标初步定位（只读）

首轮 partial RAGAS（P2-Q013 因 missing_contexts 未评分；Faithfulness/AnswerCorrectness
各有 7 条裁判缺项，partial 仅诊断线索，待 Worker K 完整 20 题评分后复核）：

- ContextPrecision/Recall 最低：P2-Q009（0.0/0.1）、P2-Q006（0.0/0.143）、
  P2-Q010（0.0/0.25）、P2-Q007（0.0/0.5）；另 P2-Q011/P2-Q012 Recall 0.5。
- 对照各题 predictions 的引用/retrieved_contexts、reference_contexts 与代码检索/过滤/
  rerank/分块逻辑，给出初步归因假设与证据（例如检索过滤/别名/section 扩展/召回数量/rerank
  截断/表格跨 chunk/引用 snippet 截断等），指出每题最可能原因与验证方式；不调阈值、不改代码、
  不把 partial 分数当最终门槛。

## 5. 交付与验收

- 只新增/修改 `docs/reports/worker-l-q13-diagnosis.md`（按需 `docs/change-requests/**`）。
- 报告结构建议：结论摘要；Q013 复现与调用链证据（file:line）；最小修复方案与测试建议/风险；
  高延迟 span/瓶颈表与证据；低上下文指标逐题假设与证据；未验证项与数据局限；只读声明与
  所有权 diff；建议下一步（供 Supervisor 决策是否开 P1 修复 worker）。
- 不改仓库其他文件；不写入任何评估数据/报告；不提交临时文件。
- 验收命令：`git diff --name-only main...HEAD` 只含允许的文档路径；报告无密钥/密码/cookie/
  account_id/原始敏感 trace 输入。
- 提交到当前分支 `feat/q13-diagnosis` 并 push origin 分支（失败在 `worker_done` 给 commit hash；
  不合并 main、不 push main、不复用旧 A–J 工作树/分支）。

Placement: this machine (local), the user named the local Orca environment.
