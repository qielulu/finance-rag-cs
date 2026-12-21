# 开发进度 · finance-rag-cs

> 本文件由 Supervisor 在 `main` 单独维护，每完成一个合并 / 裁决 / 状态变化即更新，只写状态、索引与操作，不复制 PRD 正文、不写任何密钥或真实凭据。

## 1. 顶部快照

| 项 | 值 |
|---|---|
| 最后更新时间 | 2026-12-21（Phase 1 合并完成 + 种子语料全量导入完成 / Phase 2 集成联调进行中） |
| 当前阶段 | Phase 1 四分支已合并；种子语料 23/23 已导入；Phase 2：待 B/C/D real 集成复跑、RW-001/RW-002 修复、Langfuse key 补齐、A1–D5 验收与 eval |
| main HEAD | 合并链：`6904179` (A) → `449237f` (B) → `5204c56` (C) → `aafad4f` (D)；契约 v1.3 `421a094`、返工单 `7e7d2ed`；本轮收尾文档提交见 `git log -1` |
| origin/main 同步状态 | 已推送 `origin/main`（见 `git rev-parse HEAD origin/main`） |
| 一句话现状 | 四分支已全部合并，离线 518 passed，23 份种子语料全部 `completed`（1114 chunks，Milvus 1114 行）；Langfuse 占位阻塞 C7；RW-001（C）与 RW-002（A）待返工；B/C/D real 集成待复跑 |

## 2. 环境与配置状态（只写键名与是否就绪，不含值）

| 项 | 状态 | 说明 |
|---|---|---|
| 本机 VM `192.168.10.50` MongoDB :27017 | ✅ 就绪 | `finance_rag`，ping/读写通过 |
| 本机 VM MinIO :9000 | ✅ 就绪 | 桶 `finrag-kb`（`MINIO_ACCESS_KEY` / `MINIO_SECRET_KEY` 有效，沿用旧 env 默认凭据） |
| 本机 VM Milvus :19530 | ✅ 就绪 | pymilvus 3.0.5；collection `fin_chunks_v1` 已建，hybrid_search 实测通过；未触碰旧 `kb_chunks` |
| 本机 VM Langfuse :3000 | ⚠️ 主机可达、凭据占位 | `LANGFUSE_PUBLIC_KEY` / `LANGFUSE_SECRET_KEY` / `LANGFUSE_TRACE_URL_TEMPLATE` 仍为占位符；问答/导入不受影响（`trace_id=None`），阻塞验收 C7 |
| 本地 BGE-M3（RTX 5060, cuda:0, fp16） | ✅ 就绪 | `BGE_M3_PATH` 存在；torch 2.11.0+cu128；dense 1024 + sparse 实测通过 |
| DashScope LLM / Rerank | ✅ 就绪 | `qwen3.8-flash`、`qwen3.7-text-rerank` 实测通过；`OPENAI_API_KEY` 由 shell 环境 `QWEN_API_KEY` 回退展开（`.env` 中该行为 `${{QWEN_API_KEY}}` 保持原状） |
| MinerU API v4 | ✅ 就绪 | `MINERU_API_TOKEN` 已填；鉴权探针与真实 PDF/`.doc`/`.docx` 导入通过 |
| `.env` 必填键 | ✅ 齐全 | 59 键与 `.env.example` 一致；必填键非占位符（除 Langfuse 三项为非必填占位） |
| preflight | ✅ `verdict: OK` | `PASS=23 / INFO=3 / BLOCKED=2`（2 个 BLOCKED 均为 Langfuse 占位，非阻塞） |

## 3. 分支与报告索引

| Worker | 分支 | 分支 HEAD（评审时点） | 已 push | 越界文件 | 验收清单 | 合并状态 | 合并 commit | 报告 |
|---|---|---|---|---|---|---|---|---|
| A · import-processor | `feat/import-processor` | `07fe4d9` | ✅ | 无 | 17/17 通过（Langfuse 真实可见性待 key，记 `[~]`）；**RW-002** 待修（元数据偏差） | ✅ 已合并 | `6904179` | `docs/reports/import-processor.md` |
| B · query-processor | `feat/query-processor` | `7fdb362` | ✅ | 无 | 18 项通过（离线 177 + 真实组件 8/1 skip）；完整链路 8 场景待复跑（语料已就绪） | ✅ 已合并 | `449237f` | `docs/reports/query-processor.md` |
| C · import-server | `feat/import-server` | `b4c2ef6` | ✅ | 无 | 16/16 通过（离线 83；real 链路已由 supervisor 全量导入验证）；**RW-001** 待修 | ✅ 已合并 | `5204c56` | `docs/reports/import-server.md` |
| D · query-server | `feat/query-server` | `a0d7da9` | ✅ | 无 | 17 项通过（离线 28；mock 浏览器实测）；real 端到端待复跑 | ✅ 已合并 | `aafad4f` | `docs/reports/query-server.md` |

- 评审结论详见 `docs/reports/supervisor.md`「Phase 1」章节。
- 所有权核查命令：`git diff --name-only main...origin/feat/<x>`（评审时点均只含各自所有权路径）。

## 4. 契约版本与 CR 裁决台账

当前契约版本：**v1.3**（`contracts/`：`data-model.md` `api.md` `ui-spec.md` `CHANGELOG.md`）

| CR | 提出人 | 内容摘要 | 裁决 | 影响文件 | 执行 commit / 返工 | 需谁返工 |
|---|---|---|---|---|---|---|
| CR-1 | A | `delete_document` 是否删 MinIO `originals/{doc_id}/` | APPROVED：双保险幂等清理；主责在 import_server，`delete_document` 兜底 | `contracts/api.md` §2.1、`data-model.md` §5 | `421a094` | 无 |
| CR-001 | C | 同上（`originals/` 清理归属） | APPROVED（同 CR-1） | 同上 | `421a094` | 无 |
| CR-2 | A | `effective_date` 未知值 `null` vs `""` | APPROVED：统一 `""` | `contracts/api.md` §2.1、`data-model.md` §2.2 | `421a094` | **C：RW-001**（`docs/rework/import-server.md`） |
| CR-002 | C | 重新导入是否加二次确认 | REJECTED：按 PRD 04 §9.3 仅删除需确认；更新 ui-spec | `contracts/ui-spec.md` §3.4 | `421a094` | 无 |
| CR-003 | C | 上传 0 文件错误文案 | REJECTED：保持 PRD 04 §8.2 原文（0 个/超限同一 reason） | 无 | — | 无 |
| CR-QS-01 | D | 会话标题截断规则 | APPROVED：折叠空白；>24 字取前 24 + `…` | `contracts/data-model.md` §2.5 | `421a094` | 无 |
| CR-QS-02 | D | 检索页文案与 PRD 05 §9 不一致 | APPROVED：以 PRD 05 §9 定稿为准 | `contracts/ui-spec.md` §4 | `421a094` | 无 |
| （说明） | B | 无 CR；`filters` 空串语义 / Langfuse 启用条件 | 确认并写入契约 | `contracts/api.md` §2.2 | `421a094` | 无 |

返工单：

| 返工单 | 对象 | 内容 | 文件 | 状态 |
|---|---|---|---|---|
| RW-001 | import-server（C） | 新建文档 `effective_date` 初始值 `None` → `""`；详情序列化恒为字符串 | `docs/rework/import-server.md` | TODO |
| RW-002 | import-processor（A） | 真实语料元数据偏差：`risk_level`（招商白酒概要/季报 R5→R4、兴全合润概要 R3→R4）、`product_type`（浦银理财 现金管理类→固收类）、`effective_date`（中文数字日期与文档日期优先于基金合同生效日） | `docs/rework/import-processor.md` | TODO |

## 5. 任务清单

| # | 任务 | 负责方 | 前置条件 | 执行入口 / 命令 | 完成判据 | 状态 |
|---|---|---|---|---|---|---|
| 1 | 四个分支所有权核查与评审 | Supervisor | 分支已 push | `git diff --name-only main...origin/feat/<x>`；对照 02–05 PRD 验收清单 | 无越界；评审结论写入 `docs/reports/supervisor.md` | DONE |
| 2 | CR 裁决与契约 v1.3 | Supervisor | 读取 CR 文件 | 编辑 `contracts/` + `CHANGELOG.md` | 7 条 CR 全部有裁决并记录 | DONE |
| 3 | 合并 A→B→C→D 并跑离线单测 | Supervisor | 评审通过 | `git merge --no-ff origin/feat/<x>` + `uv run pytest <module> -m "not integration"` | 4 个合并提交；全量离线 518 passed | DONE |
| 4 | 导入全部 `data/seed/` 语料（real 模式） | Supervisor | A/B/C/D 已合并；`.env` 就绪 | 启动 import_server :8001 → 经真实上传 API 导入 | 23 份文档 completed；Mongo documents/chunks > 0；Milvus row_count > 0 | DONE（23/23 completed；documents=23、chunks=1114、Milvus=1114） |
| 4b | Worker A 返工 RW-002（元数据） | Worker A | 合并 main；读 `docs/rework/import-processor.md` | 修 `c_metadata.py` 规则 + 单测 + 重新导入受影响文档 | 元数据与 manifest 一致；报告 `RW-002 RESOLVED` | TODO |
| 5 | Worker B real 集成复跑 | Worker B | 语料已导入（✅） | `uv run pytest tests/processor/query_processor/test_integration_pipeline.py -m integration -s` | 场景通过（trace 链接场景待 Langfuse） | TODO |
| 6 | Worker C real 集成复跑 + RW-001 | Worker C | 语料已导入（✅）；`git merge origin/main` | `uv run pytest tests/web/import_server/test_integration.py -m integration` | real 全流程通过；RW-001 RESOLVED | TODO |
| 7 | Worker D real 集成复跑 | Worker D | B 已合并 + 语料已导入（✅） | `RUN_REAL_INTEGRATION=1 uv run pytest tests/web/query_server/test_real_integration.py -m integration -v` | 同步/SSE/反馈通过；admin trace 待 Langfuse key | TODO |
| 8 | 用户补 Langfuse 三项 | 用户 | — | 编辑 `.env` 的 `LANGFUSE_PUBLIC_KEY`/`LANGFUSE_SECRET_KEY`/`LANGFUSE_TRACE_URL_TEMPLATE` | `preflight` 无 langfuse BLOCKED；可发真实 trace | TODO |
| 9 | 集成验收 A1–D5 + `eval/run_eval.py` | Supervisor | 4–8 完成 | 按 01 PRD 第 4 章；`uv run python eval/run_eval.py` | 24 项验收通过；eval 指标达 13.2 阈值 | TODO |
| 10 | Supervisor 复验 RW 并在报告写 VERIFIED；重导受影响文档 | Supervisor | RW RESOLVED | 复验元数据与数据一致性 | RW 全部关闭 | TODO |
| 11 | 收尾交付（README、最终报告） | Supervisor | 9–10 完成 | `docs/reports/supervisor.md` Phase 2/3 | 可复现演示与交付清单 | TODO |

## 6. 未解决阻塞与风险

| # | 现象 | 影响 | 负责方 | 解除条件 / 绕过方式 |
|---|---|---|---|---|
| R-1 | `.env` Langfuse 三项仍为占位符 | 无真实 `trace_id` / `trace_url`；验收 C7 阻塞；A/B/D 的 Langfuse 真实 trace 测试 skip | 用户 | 填入真实 Public Key / Secret Key / Project ID 模板后重跑 `scripts/preflight.py` 与相关集成测试；不影响问答与导入 |
| R-2 | `RW-001`：import-server 新建文档 `effective_date=None` | queued 阶段与完成阶段空值形态不一致（`null` vs `""`） | Worker C | 按 `docs/rework/import-server.md` 修复并 RESOLVED；supervisor 复验写 VERIFIED |
| R-3 | `RW-002`：真实语料元数据偏差（3 份 risk_level、1 份 product_type、5 份 effective_date） | 影响页面筛选 C5（权益类/R4、固收类过滤漏召回）与元数据一致性；已入库数据需重导受影响文档 | Worker A | 修复规则 + 单测；supervisor 重导受影响文档并复核 |
| R-4 | 真实 Langfuse SDK 5.x 与旧文档 API 不同 | 误用 `trace.id` 会得到 span id | Worker B（已按契约实现） | 按 `contracts/api.md` §2.2 使用 `observation.trace_id`；已离线 fake SDK 覆盖 |
| R-5 | 两服务同机并行开发端口 | 端口冲突 | Worker C/D | 开发 C 用 8101、D 用 8102；main 集成固定 8001/8002 |
| R-6 | 首次检索含 BGE 冷加载（实测单次 CLI latency≈27s，含模型加载 8–10s） | eval 首字延迟 P95 ≤ 8s 需在热进程（服务常驻）下测量；冷启动首请求会超阈值 | Supervisor | eval 在服务进程常驻并预热后跑；报告口径按 PRD（SSE 首帧 delta） |

## 7. 验证与测试状态

| 项 | 结果 | 备注 |
|---|---|---|
| preflight（Phase 0 修复 `.env` 后） | ✅ `verdict: OK`（PASS=23 / INFO=3 / BLOCKED=2） | BLOCKED 均为 Langfuse 占位（非阻塞）；见 `docs/reports/preflight.json`。注意 Phase 1 之后 `git_worktree`/`git_commit` 等项会随提交变化，结论以 Langfuse 占位为准 |
| 离线单测 · import_processor | ✅ 230 passed（5 deselected） | merge `6904179` 后在 main 执行 |
| 离线单测 · query_processor | ✅ 177 passed（17 deselected） | merge `449237f` 后在 main 执行 |
| 离线单测 · import_server | ✅ 83 passed（2 deselected） | merge `5204c56` 后在 main 执行 |
| 离线单测 · query_server | ✅ 28 passed（2 deselected） | merge `aafad4f` 后在 main 执行 |
| 全量离线 `pytest -m "not integration"` | ✅ 518 passed（26 deselected） | 修复：`pyproject.toml` 增加 `--import-mode=importlib`（避免同名 `test_integration.py` 冲突） |
| 集成 · A（MinerU PDF/`.doc`、MD/TXT 全生命周期） | ✅ 5 passed（分支报告） | PDF 12 chunks/6 图；`.doc` 5 chunks |
| 集成 · B 组件联调 | ✅ 8 passed / 1 skipped（Langfuse） | 分支报告；完整链路 8 场景待复跑 |
| 集成 · C | ✅ 1 passed（mock+真实 Mongo/MinIO）/ 1 skipped（real 待 A） | real 待复跑 |
| 集成 · D | ⏭ 待复跑（`RUN_REAL_INTEGRATION=1`） | 需 B + 语料 +（admin trace 需 Langfuse） |
| 种子语料导入（real import_server，经真实上传 API） | ✅ 23/23 completed、0 failed（约 20 分钟） | Mongo/Milvus/MinIO 一致，见 §9 |
| 检索冒烟（Worker B CLI，真实语料） | ✅ `product_qa / refused=false / model=qwen3.8-flash`，引用在 Mongo，答案含 0.30%/0.07% + 免责声明 | 首次含 BGE 冷加载 latency_ms≈27s（trace_id=None，Langfuse 占位） |
| 元数据抽查 vs manifest | ⚠️ 发现偏差 → RW-002 | `risk_level` 3 份、`product_type` 1 份、`effective_date` 5 份（详见 `docs/rework/import-processor.md`） |
| 24 项集成验收（A1–D5） | 待进行 | A2/A3/A4 等可在服务启动后逐项取证 |
| eval（25 题） | 待跑 | `uv run python eval/run_eval.py` |

## 8. 运行速查

```powershell
# 依赖
uv sync
# 预检 / 初始化用户
uv run python scripts/preflight.py
uv run python scripts/seed_users.py
# 启动 / 停止（main 集成固定 8001/8002；Worker C 开发用 8101、D 用 8102）
powershell -ExecutionPolicy Bypass -File scripts\start_all.ps1
powershell -ExecutionPolicy Bypass -File scripts\stop_all.ps1
uv run python scripts/check_health.py
# 单独启动
uv run uvicorn web.import_server.main:app --host 127.0.0.1 --port 8001
uv run uvicorn web.query_server.main:app --host 127.0.0.1 --port 8002
# 常用 pytest
uv run pytest -m "not integration" -q
uv run pytest tests/processor/import_processor -m "not integration"
uv run pytest tests/processor/query_processor -m "not integration"
uv run pytest tests/web/import_server -m "not integration"
uv run pytest tests/web/query_server -m "not integration"
# Worker A 导入 CLI
uv run python -m processor.import_processor.cli --file <path>
uv run python -m processor.import_processor.cli --delete <doc_id>
uv run python -m processor.import_processor.cli --health
# Worker B CLI
uv run python -m processor.query_processor.cli "问题" [--product-type ...] [--risk-level ...] [--history-file ...] [--stream]
# 评测
uv run python eval/run_eval.py [--base-url http://localhost:8002] [--mode sse|sync] [--limit N]
```

- 演示账号：`admin`（管理员，入口 `http://localhost:8001/`）、`user`（普通用户，入口 `http://localhost:8002/`）；密码见 README / `.env`（勿写入仓库）。
- 浏览器统一用 `localhost`（不要混用 `127.0.0.1`）。

## 9. 数据状态

| 项 | 值 | 备注 |
|---|---|---|
| `data/seed/` 语料 | 23 份 + `manifest.json`（9 个产品） | 19 PDF + DOCX/DOC/MD/TXT 派生各 1 |
| 已导入文档数（Mongo `documents`） | **23**（全部 `completed`，0 failed）；`import_tasks` 23 全部 `completed` | 最后导入 2026-12-21；`name_norm` 均不同，无同名覆盖场景 |
| Mongo `chunks` 数 | **1114** | 与 Milvus `chunk_id` 集合完全一致（1114/1114） |
| Milvus `fin_chunks_v1` row_count | **1114** | 旧 `kb_chunks` 未触碰 |
| MinIO `finrag-kb` | `originals/` 23 个对象；`markdown/{doc_id}/normalized.md` 23/23 存在；`markdown/{doc_id}/images/` 276 个图片对象 | 共 299 个 markdown/ 前缀对象 |
| chunk 数分布 | 概要类：5–18；季报：26–39；建信 53；浦银 71；招募说明书：210/215/246 | 详见 `docs/reports/supervisor.md` Phase 1 §5 |
| 元数据偏差 | 4 份文档元数据与 manifest 不符（RW-002 修复后重导） | 见 §6 R-3 |

## 10. 已知注意事项与踩坑记录

- **工作树 `.env` 需与 main 同步**：Orca 建工作树时会复制当时 main 的 `.env`；后续 main 的 `.env` 更新（如 Phase 0 填 `JWT_SECRET`/`MINERU_API_TOKEN`）需手工覆盖到工作树（Worker A 曾因旧 `.env` 占位 token 真实调用 401，同步后通过）。
- **`.env` 模板残留**：`OPENAI_API_KEY=${{QWEN_API_KEY}}` 不会展开；`settings` 已回退进程环境 `QWEN_API_KEY`。在未导出 `QWEN_API_KEY` 的终端里启动服务可能 401，必要时直接填真实 key 或改 `${QWEN_API_KEY}`。
- **Langfuse SDK 5.3.0**：根 observation `lf.start_observation(name=...)` 的 `trace_id` 取 `observation.trace_id`（`.id` 是 span id）；子 span 用 `observation.start_observation(...)`；结束 `observation.end()` + `lf.flush()`；缺 key/异常时 `trace_id=None` 不影响回答。
- **Milvus 写入后需 flush**：默认最终一致性，`insert`/`delete` 后立即检索可能不可见；Worker A 在 `f_index` 插入/删除后调用 `client.flush(collection)`，导入返回即可检索。
- **Milvus collection 命名与隔离**：只用 `fin_chunks_v1`；旧 `kb_chunks` / `kb_items` 不触碰；不自动 drop。
- **`dashscope.TextReRank` 不走 OpenAI 兼容模式**：`qwen3.7-text-rerank` 仅用于 `utils.rerank_utils.rerank`；`qwen3.8-flash` 走 OpenAI 兼容接口。
- **端口分配**：main 集成 8001/8002；Worker C 开发 8101、D 开发 8102；开发用非 8002 端口时须在进程环境覆盖 `RETRIEVAL_BASE_URL`（不提交）。
- **Cookie 主机名**：两服务统一用 `localhost` 或 `127.0.0.1`，混用会导致登录态不通。
- **pytest 同名测试文件**：`tests/processor/import_processor/test_integration.py` 与 `tests/web/import_server/test_integration.py` 同名；`pyproject.toml` 已设 `--import-mode=importlib`，不要在 pytest 命令中覆盖掉。
- **导入耗时**：MinerU 云端单份解析约 20–60s（长文档更久）+ DashScope 元数据 5–25s + BGE 编码 + Milvus flush；单请求多文件在后台**顺序**执行，逐批上传并等待完成更稳。
- **导入流程产生的 HTTP 任务**：`POST /api/documents/upload` 返回 202 后须轮询 `GET /api/tasks/{task_id}` 至终态；同名进行中再次提交返回 409。
- **`effective_date` 空值**：契约 v1.3 统一为 `""`（Worker C 的 RW-001 修复前，queued 阶段可能暂为 `null`）。
