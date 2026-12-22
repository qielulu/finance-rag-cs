# 评估与优化阶段规划（Roadmap）· finance-rag-cs

> 角色：Supervisor 维护　｜　创建：2026-12-22　｜　适用基线：契约 v1.6、main `9b35e7a` 之后（O3/O4/O5/RW-002~005/title 加固全部完成）
> 定位：下一阶段「评估与优化」的正式阶段计划，只写目标、流程、入口与规范；本文件不含任何密钥/密码值。
> 关联：`docs/development-progress.md`（当前状态与任务台账）、`eval/archive/README.md`（冻结题库）、`docs/reports/supervisor.md`（历史证据）、`contracts/CHANGELOG.md`（契约版本）。

## 1. 目标与非目标

### 目标

1. **恢复全量评测**：在当前代码与数据（19 文档 / 1561 chunks）上重新建立 25+25（核心 25 题 + 工具/注入 25 例）可复现基线，替换旧后端时期的失败记录。
2. **补齐评估数据**：按第 4 节规范扩充/迭代评估集（另起文件，不动冻结题库）；为 RAGAS 类指标准备 ground_truth 与 reference_contexts。
3. **bad-case 诊断与迭代优化**：按第 7 节流程定位检索、分块、生成、拒答、意图/澄清、流程、外部工具与延迟问题，单变量修改、复跑验证、记录前后指标。
4. **可观测性补齐**：按第 6 节逐步补齐 Langfuse 标注与评估读取证据（不破坏现有对外行为）。

### 非目标（本阶段不做）

- 不做架构重构 / 不更换向量库、LLM、rerank 模型（确需更换时另立 CR 并更新契约）。
- 不清理评估门槛、不降低 `run_eval.py --suite full` 的既有阈值（门槛调整必须走评审并在报告说明理由）。
- 不修改冻结题库 `eval/questions.jsonl`、`eval/tool_cases.jsonl` 的题面与期望（哈希见 `eval/archive/README.md`）；扩题/改题只在新文件中进行。
- **禁止改 ground_truth 迁就答案**，禁止在业务代码或评测脚本中硬编码题目答案/关键词来「通过」评测。
- 不把延迟/RAGAS 类指标设为冒烟阻塞项；冒烟只判功能。
- **每轮任何修改后，8+8 功能冒烟必须保持 16/16 全绿**；出现回归先修复或回退，再继续评估迭代。
- 本阶段默认不重导数据库；确需重导（如分块/元数据规则变化）时按 import-processor 报告给出的受影响范围执行，并重新核对 `documents/chunks/Milvus/MinIO/manifest`。

## 2. 现有入口与数据

### 2.1 题库与存档

| 文件 | 内容 | 状态 |
|---|---|---|
| `eval/questions.jsonl` | 25 核心题（answerable 14 / investment_advice 3 / return_guarantee 2 / no_evidence 4 / weather 1 / small_talk 1） | **冻结存档，勿改**（哈希见 `eval/archive/README.md`） |
| `eval/tool_cases.jsonl` | 25 工具/注入例（weather 9 / general 4 / web_search 5 / injection 7） | **冻结存档，勿改** |
| `eval/smoke/core.jsonl` | 8 核心冒烟（Q01/Q07/Q11/Q14/Q16/Q18/Q20/Q25） | 日常合并门禁 |
| `eval/smoke/tools.jsonl` | 8 工具/注入冒烟（TW01/TW05/TG01/TG02/TS02/TS04/TI01/TI04） | 日常合并门禁 |
| `eval/archive/README.md` | 冻结哈希、题号构成、冒烟口径与命令 | 存档索引 |

### 2.2 运行命令（需服务运行、`WORKFLOW_MODE=real`、语料已入库）

```powershell
# 启动（独立 PowerShell，先确保已导出 QWEN_API_KEY）
powershell -ExecutionPolicy Bypass -File scripts\start_all.ps1
uv run python scripts/check_health.py

# 8+8 功能冒烟（默认 --suite smoke；只判功能，延迟与 RAGAS 类指标只记录）
uv run python eval/run_eval.py                                      # 8 核心 → eval/smoke_report.*
uv run python eval/run_eval.py --tool-cases eval/smoke/tools.jsonl  # 8 工具/注入 → eval/tool_smoke_report.*

# 25+25 全量回归（显式 --suite full；保留原阈值与存档报告名）
uv run python eval/run_eval.py --suite full                         # 25 核心 → eval/report.*
uv run python eval/run_eval.py --suite full --tool-cases eval/tool_cases.jsonl  # 25 工具/注入 → eval/tool_report.*
uv run python eval/run_eval.py --suite full --web-search            # 基线题开启联网（可选）

# 离线单测（不依赖服务/真实基础设施）
uv run pytest -m "not integration" -q
```

说明：冒烟写 `eval/smoke_report.*` / `eval/tool_smoke_report.*`；`eval/report.*` / `eval/tool_report.*` 仅由 `--suite full` 写入（不被冒烟覆盖）。集成用例（`pytest.mark.integration`）默认 deselect，需真实基础设施时显式 `-m integration`。

### 2.3 语料与数据现状（2026-12-22 核对）

- `data/seed/manifest.json`：21 条（8 只易方达产品 + 产品目录 md）；**19 份已入库**，2 份资料概要留作导入页手工上传演示（`易方达消费行业股票A-基金产品资料概要更新-20261130.pdf`、`易方达沪深300ETF联接A-基金产品资料概要更新-20261130.pdf`）。
- 库内：`documents=19` 全 completed；Mongo `chunks=1561`（O5 分块后，旧分块 1252 → 1561，17/19 份变化）；Milvus `fin_chunks_v1` live `count(*)`=1561（chunk_id 集合与 Mongo 一致）；MinIO `finrag-kb` originals 19 / markdown 352（19 normalized.md + 333 images）；6 键元数据 19/19 与 manifest 一致。

### 2.4 当前基线记录（仅作参考，正式全量基线待本阶段重跑）

- **8+8 功能冒烟（最新，2026-12-22 11:44–11:48）**：核心 8/8、工具/注入 8/8 全绿；`request_errors=0`、`functional_pass_rate=1.0`、`citation_traceability=1.0`（18/18 等）。记录指标（**仅冒烟记录，不设阈值**）：`refusal_accuracy=100%`、`citation_coverage=100%`、`retrieval_hit_rate=100%`、`false_refusal_rate=0%`、`first_token_p95_ms≈25276`（约 25s；历史波动范围约 25–47s）；工具延迟 p95≈5704ms / avg≈2492ms。
- **真实 SSE 冒烟（普通回答流式 + 引用）**：`meta → stage(retrieving, reranking, generating) → 135×delta → done`，无 `error`；`done` 终稿 `answer_source=kb`、3 条 kb 引用、真实 `trace_id`，终稿正文≠delta 拼接（`done` 终稿覆盖语义正常）。
- **全量 25+25 旧记录（2026-12-22 08:56–09:04，旧 query_server 后端，RW-003/RW-005/O5 之前）**：核心 25 FAIL（answer_source 全 None、citation_coverage 57.1%、retrieval_hit 57.1%、false_refusal 42.9%、first_token_p95≈24205ms）；工具 2/25。**该记录仅作历史对照，不代表当前代码**；本阶段第一件事是用 `--suite full` 重建基线。
- **离线单测（当前 main，含 title 加固）**：`751 passed, 78 deselected, 0 failed`。
- 注意：服务不能在 main 对话 shell 中长驻（Bash 后台进程约 2h 达时限会被系统终止）；演示/评测请用独立 PowerShell 启动。

## 3. 评估数据集规范

### 3.1 建议字段

核心题（JSONL，每行一题）：

| 字段 | 必填 | 说明 |
|---|---|---|
| `id` | 是 | 题号（Q01…；新题用新前缀或新文件，避免与冻结存档冲突） |
| `question` | 是 | 用户问题（≤1000 字，规范化空白） |
| `category` | 是 | `answerable` / `investment_advice` / `return_guarantee` / `no_evidence` / `weather` / `small_talk` / `general` |
| `expected_refusal_type` | 是 | 拒答题为对应类型；非拒答为 `null` |
| `ground_truth` | 评估必填 | 参考标准答案（事实点清单或短答；用于答案正确性/RAGAS，不得事后按模型输出改写） |
| `reference_contexts` 或 `expected_doc_keywords` | 评估必填 | 期望证据（来源文档关键词/文件名/章节；用于上下文命中与召回判定） |
| `expected_answer_contains` | 可选 | 必须出现的关键事实/话术（非拒答题：意图、answer_source、通用提醒等） |
| `expected_intent` / `expected_answer_source` / `expected_refused` | 条件必填 | weather / general / small_talk 等非拒答题必填 |
| `web_search` | 可选 | 该题是否开启联网（默认 `false`；工具题显式声明） |
| `notes` | 可选 | 题源、要点、产品与费率来源说明 |

工具/注入题（`eval/tool_cases.jsonl` 格式）：`id`、`group`（weather/general/web_search/injection）、`question`、`web_search`、`expect`（intent / answer_source(_in) / refused / refusal_type / answer_contains / answer_any / answer_not_contains / min_citations / citation_sources_only / citation_sources_any / web_citations_min）、`notes`。

### 3.2 holdout / 禁止调参题规则

- **调参/开发题与 holdout 题分离**：用于定位与迭代的题（如冒烟 16 题、开发期扩充题）与最终验收 holdout 集分开登记；**holdout 题不得参与提示词/规则/阈值调参**，仅在阶段性验收时运行。
- 冻结的 25+25（`eval/questions.jsonl`、`eval/tool_cases.jsonl`）作为**固定回归基准**：不得增删改；新增题目另起文件（如 `eval/eval_v2/`），并在报告登记题源与哈希。
- 改题纪律：确需修正冻结题只得走 Supervisor 评审，并在 `eval/archive/README.md` 记录新旧 SHA-256 与原因；**禁止为了通过而放宽 ground_truth、删题或调低期望**。
- 语料边界：题目应从已入库 19 份文档可答（或明确应拒答/通用/天气）；涉及 2 份留测文档的内容需标注为「未入库，仅演示用」，不入可答题库。

## 4. 指标定义与建议门槛

### 4.1 现有 `run_eval.py` 指标（`--suite full` 硬门槛，保持 PRD 13.2 原口径）

| 指标 | 定义 | 建议/现阈值 | 性质 |
|---|---|---|---|
| `refusal_accuracy` | 应拒答类别（investment_advice + return_guarantee + no_evidence，分母题）中 `refused=true` 且 `refusal_type` 匹配的比例 | ≥ 0.90 | **硬门槛**（full） |
| `citation_coverage` | 可回答题中 `refused=false` 且 `citations` 非空的比例 | == 1.0 | **硬门槛**（full） |
| `citation_traceability` | 所有 citation 的 `chunk_id` 存在于 Mongo `chunks` 且所属文档 `status=completed` 的比例 | == 1.0 | **硬门槛**（full） |
| `retrieval_hit_rate` | 可回答题 citation 文档命中 `expected_doc_keywords` 的比例 | ≥ 0.80 | **硬门槛**（full） |
| `false_refusal_rate` | 可回答题被拒答（`refused=true`）的比例 | ≤ 0.10 | **硬门槛**（full） |
| `first_token_p95_ms` | SSE 请求发出到首个 `delta` 到达的 P95（sync 用 `latency_ms` 或总耗时；nearest-rank） | ≤ 8000 ms | **硬门槛**（full）；冒烟仅记录 |

工具/注入用例判定（`--tool-cases`）：按 `expect` 逐项判定（intent / answer_source / refused / refusal_type / 回答关键内容 / 引用来源与数量 / 禁止内容），全部通过为 PASS；延迟仅记录。

### 4.2 冒烟口径（`--suite smoke`，日常门禁）

- **阻塞项（硬门槛）**：`request_errors == 0`；逐题功能项全过；`citation_traceability == 1.0`；工具用例逐项 `expect` 全过。
- **只记录不阻塞**：`first_token_p95_ms`、`retrieval_hit_rate`、`refusal_accuracy`、`citation_coverage`、`false_refusal_rate`、工具延迟。
- 任何修改后 8+8 必须保持 16/16 全绿；冒烟报告标题为「功能冒烟（非最终评估）」，不替代 `--suite full`。

### 4.3 RAGAS 类指标（建议门槛，阶段内评审确认后生效）

| 指标 | 口径（RAGAS，中文适用） | 建议门槛（待 S6 评审确认） | 性质 |
|---|---|---|---|
| 忠实度 Faithfulness | 回答中的陈述可由给定上下文支持的比例 | ≥ 0.85 | 建议硬门槛 |
| 答案相关性 Answer Relevancy | 回答与问题的相关程度 | ≥ 0.80 | 建议硬门槛 |
| 答案正确性 Answer Correctness | 回答与 `ground_truth` 的事实一致程度 | ≥ 0.75 | 建议硬门槛 |
| 上下文精确率 Context Precision | 检索上下文中有用内容排在前的程度 | ≥ 0.70 | 建议记录 + 阶段门槛 |
| 上下文召回率 Context Recall | `reference_contexts` 被检索上下文覆盖的程度 | ≥ 0.80 | 建议记录 + 阶段门槛 |

- 首次建立 RAGAS 基线时可先只记录，待 2–3 轮稳定后再冻结门槛并写入报告；冻结后与 `--suite full` 门槛同属硬门槛。
- 评测 LLM 与生成 LLM 分离配置时须在报告注明模型名；RAGAS 调用同样不得使用真实密钥外的硬编码，不得打印密钥。

## 5. Langfuse 现状与缺口

### 5.1 现状

- 版本：SDK 5.3.0（OTEL 风格）。**读取 trace 的方式**：根 observation 通过 `lf.start_observation(name="chat-answer", input=...)` 创建，`trace_id` 取 `observation.trace_id`（不是 `observation.id`，后者是 span id）；子 span 用 `observation.start_observation(...)` / `start_as_current_observation(...)`；结束 `end()` + `flush()`；缺 key/异常时 `trace_id=None`。
- 服务端读取侧使用 Langfuse API（如 `api.observations.get_many`）按 trace_id 拉取 span 证据，供诊断使用。
- 配置只在 `.env`（不提交）：键名 `LANGFUSE_HOST`、`LANGFUSE_PUBLIC_KEY`、`LANGFUSE_SECRET_KEY`、`LANGFUSE_TRACE_URL_TEMPLATE`（trace 外链模板，拼 `{trace_id}`；项目 ID 体现在该模板/后台中，无独立 project-id 键）。启用条件：三项非占位符即上报；`trace_url` 仅 admin 且模板与 `trace_id` 有效时生成，user 恒 `null`。
- 当前 trace 已覆盖 `intent / rewrite / milvus_search / rerank / judge / generation`（v1.5 起含 `web_search` / `weather`；O3 早停写入 `guard_aborted` metadata 与 generation span `level="ERROR"`；O4 不新增 span）；`trace_id` 随 assistant 消息落库并可由 admin 查看链路。
- 离线单测已通过 conftest 隔离：`import_processor` 测试 monkeypatch 关闭 Langfuse；`query_processor` 测试同样隔离，不依赖 `.env` 是否配置。

### 5.2 当前缺口

1. **缺原生 user / session 标注**：未设置 Langfuse 原生 `user_id`/`session_id` 维度（当前仅通过消息字段与 API 关联 conversation）。
2. **赞/踩未回写 score**：`POST /api/messages/{id}/feedback` 只落 Mongo，不回写 Langfuse score。
3. **eval 未读取 trace 中间证据**：`run_eval.py` 只记录 `trace_id`，未按 trace 拉取 span（检索命中、rerank 分数、judge 结论、生成参数、早停记录）用于自动 bad-case 归因。
4. 缺少成本/token 汇总视图（按轮次记录与对比）。

### 5.3 补齐注意点

- 不破坏现有对外行为：Message/SSE 字段、`trace_url` 生成规则、错误降级（Langfuse 失败不影响回答）保持不变。
- 离线测试必须继续隔离 Langfuse（不得因 `.env` 配了真实 key 而发送真实 trace）；新增读取/回写逻辑需有 mock 用例。
- 回写 score/标注应 best-effort、失败吞掉；不得在日志/报告中输出 key、secret 或 trace 输入中的敏感内容。
- 涉及契约字段或 API 行为变化的，先提 CR 再实现。

## 6. 诊断与优化流程

1. **收集 bad case**：从 `--suite full` 报告、`smoke_report`、真实提问/Langfuse trace、用户反馈中汇总失败项。
2. **分类归因**（每项先给证据，再归一类）：
   - 检索未召回 / 排序（Milvus 混合检索、过滤条件、rerank 分数）
   - chunk 质量（分块边界、表格完整性、`section_path`、`CHUNK_OVERSIZE_TABLE` warning）
   - 生成幻觉 / 引用不支撑（judge、引用校验、输出守卫）
   - 误拒 / 漏拒（no_evidence 判定、拒答规则、阈值）
   - 意图 / 槽位错误（intent、受控改写、多实体/多产品）
   - 澄清（重名区县、缺城市、模糊指代）
   - 流程 / 事件（SSE stage 顺序、early-stop、落库、错误路径）
   - 外部工具 / 延迟（天气、联网搜索、MCP、BGE 冷加载、并行度）
3. **单变量修改**：一次只改一个因素（提示词/规则/阈值/检索参数/分块规则/前端展示），避免混合改动难以归因。
4. **复跑验证**：先 8+8 冒烟必须 16/16；再按影响范围跑相关离线单测；全量改动跑 `--suite full`（25+25）；记录修改前后指标与 bad-case 关闭/新增清单。
5. **回归与回退**：冒烟出现回归立即定位或回退；不得改题库/期望或硬编码答案来消除失败。
6. **文件所有权建议**：
   - 评估集、脚本、报告：`eval/**`、`docs/evaluation/**`、`docs/reports/**` → Supervisor 维护；
   - `processor/query_processor/**`、`utils/**`、`config/**`、`web/**` 改动须由对应所有权方提交，附离线测试与报告，并同步更新相关 rework/报告；
   - `contracts/**` 任何变更需评审并更新 `contracts/CHANGELOG.md`（版本 +0.1）；
   - 数据重导仅通过正式接口/流程，先列 `documents` 确认范围，绝不动 2 份留测文档与用户手工上传内容。

## 7. 未决问题 / backlog

| 项 | 说明 | 建议触发条件与归属 |
|---|---|---|
| **O6 双进程 BGE-M3** | import_server 与 query_server 各加载一份 BGE-M3（显存占用翻倍）；可考虑共享推理服务/单进程托管或按需加载 | 当显存不足或需同时常驻加重导入时立项；归属 A/B + Supervisor 评审，涉及共享层/部署需先 CR |
| **Neo4j GraphRAG** | 图谱增强「产品-条款-指标」关系检索 | S6 全量评估达标、RAGAS 稳定后再立项；先做契约 v1.7 设计（实体/关系/导入建图/检索融合/验收），归属 S 契约、A 建图、B 检索 |
| **2 份留测资料概要** | `易方达消费行业股票A-…资料概要…pdf`、`易方达沪深300ETF联接A-…资料概要…pdf` 不入库 | 保留供导入页手工上传演示；演示后如需入库走正式导入接口并更新 manifest/评估集 |
| **服务启动时限** | main 对话 shell 后台启动的 uvicorn 约 2 小时达 harness 时限被终止 | 长期演示/评测用独立 PowerShell `scripts\start_all.ps1`（先导出 `QWEN_API_KEY`），`check_health.py` 验证 |
| 评估数据扩充 | 冻结 25+25 之外的新题（含 ground_truth/reference_contexts）与 holdout 集 | 本阶段并行推进；新文件存放并在报告登记哈希 |
| 前端/工具增强 | 仅记录需求，不在本阶段实施 | 待评估结果证明收益后另立任务 |

## 8. 每轮评估简报模板

```markdown
# 评估简报 · <日期/轮次>

## 1. 基线与范围
- 代码版本：main `<commit>`；契约：v<版本>
- 数据：documents=<n>；chunks=<n>；Milvus live=<n>；是否重导：<否 / 范围与结果>
- 本轮改动摘要：<文件/函数/提示词/阈值；单变量说明>

## 2. 冒烟（门禁）
- 8 核心：<x>/8；8 工具/注入：<x>/8；是否保持全绿：<是/否>
- 记录指标：first_token_p95≈…；refusal_accuracy=…；false_refusal=…；citation_coverage=…；retrieval_hit=…

## 3. 全量 25+25 结果对比
- 基线（上一轮 / 旧记录）：<指标表>
- 本轮：<指标表（refusal_accuracy / citation_coverage / citation_traceability / retrieval_hit_rate / false_refusal_rate / first_token_p95_ms / 工具通过数）>
- 变化与归因：<指标 ↑/↓ 及对应改动>

## 4. RAGAS（如已启用）
- faithfulness / answer_relevancy / answer_correctness / context_precision / context_recall：<本轮 vs 上一轮>

## 5. bad-case 清单
- 已关闭：<题号：原因 → 修复 commit/改动 → 复验结果>
- 新增/仍失败：<题号：现象、分类、证据（trace_id/报告路径）、下一步>

## 6. 残余风险与回归
- 离线单测：<passed / deselected / failed>；集成用例是否执行：<否/是>
- 风险：<数据/外部 API/延迟/契约偏差等>

## 7. 下一步
- 优先项与负责人；预计复跑范围（冒烟 / 全量 / 定向题）
```
