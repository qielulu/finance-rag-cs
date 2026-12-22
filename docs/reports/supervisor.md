# Supervisor 报告 · finance-rag-cs

> 角色：Supervisor（main 分支）　｜　基线：PRD v1.2 / 契约 v1.2　｜　最后更新：2026-12-21（Phase 0）

## Phase 0 检查表

| # | 项 | 状态 | 证据 / 结果摘要（不含密钥） |
|---|---|---|---|
| 1 | Git 仓库在 `main`、有初始提交、`git status` 可提交 | ✅ | 分支 `main`；HEAD `c043117 docs: update working directory path after repo move`；`.env` 被 `.gitignore` 忽略且未被跟踪；远端 `origin` 已配置 |
| 2 | 目录骨架 | ✅ | `config/` `utils/` `web/common/static/` `processor/` `tests/` `scripts/` `eval/` `docs/{reports,change-requests,rework}/` `contracts/` |
| 3 | `.gitignore` 核对 | ✅ | 已含 `.env`、`.env.*`（保留 `.env.example`）、`.venv/`、`__pycache__/`、`*.py[cod]`、`.pytest_cache/`、`*.egg-info/`、`temp-files/`、`scripts/.pids`、`.idea/`、`.vscode/`；未修改 |
| 4 | `.worktreeinclude` 核对 | ✅ | 内容 `.env`；未修改 |
| 5 | `.env` / `.env.example` 键核对 | ✅ 必填齐全（用户授权修复后） | 59 个键完全一致；用户授权后已填入真实 `JWT_SECRET`（64 位 hex）与 `MINERU_API_TOKEN`（只读复制自旧工程）；`.env.example` 第 13/22 行改为通用占位符；Langfuse 三项仍为占位符（用户稍后补，不阻塞开发） |
| 6 | `pyproject.toml` + `.python-version` + `uv sync` | ✅ | Python 3.11.18；`uv sync` 成功；`uv.lock` 已生成；`torch 2.11.0+cu128`（CUDA 12.8）；`pymilvus 3.0.5`；`langfuse 5.3.0`；`fastapi 0.168.3`；`openai`/`dashscope`/`pymongo`/`minio`/`langgraph` 等 |
| 7 | 共享代码 `config/` `utils/` `web/common/` | ✅ | 已实现并冒烟：settings 单例；logger；mongo/minio/milvus/embedding/llm/rerank utils；auth（bcrypt/JWT/Cookie/router）+ 共享登录页（base.css/login.html/login.js）。TestClient 冒烟：未登录 401、错密码 401、admin 登录 200 + home=`http://localhost:8001/` + links 含 import/retrieval、user 登录 home=`http://localhost:8002/` + links `{}`、user 调 admin 接口 403、logout 后 401、静态资源 200 |
| 8 | `contracts/` v1.2 冻结 | ✅ | `data-model.md` / `api.md` / `ui-spec.md` / `CHANGELOG.md`，与总 PRD 第 5–7 章与附录 A 逐条对齐；示例问题 4 条基于 manifest 定稿 |
| 9 | `scripts/` | ✅ | `preflight.py`、`seed_users.py`、`check_health.py`、`start_all.ps1`、`stop_all.ps1` |
| 10 | `seed_users.py` | ✅ | 首次创建 `admin`/`user`（bcrypt `$2b$` 60 字符）；二次运行「已存在，未修改密码」（幂等）；`users.username` 唯一索引 `uniq_username` |
| 11 | `eval/` | ✅ | `questions.jsonl` 25 题（14 可回答 / 3 投资建议 / 2 收益承诺 / 4 无依据 / 1 越界 / 1 闲聊）；`run_eval.py`（SSE/sync、Mongo 引用追溯、报告 md/json、阈值判定） |
| 12 | `tests/conftest.py` | ✅ | 注入仓库根到 `sys.path`；`integration` marker 已在 pyproject 注册 |
| 13 | `README.md` | ✅ | 架构、目录、前置、.env 表、快速开始、演示账号/步骤、常见问题、Orca 工作树说明 |
| 14 | 环境预检 | ✅ 通过（verdict OK） | 详见下节；补填 `.env` 后重跑：23 PASS / 3 INFO / 2 BLOCKED（均为 Langfuse 非阻塞项） |
| 15 | Phase 0 提交 | ✅ | `chore: phase0 skeleton, shared utils, contracts v1.2 and eval draft` |

## 环境预检结果（`scripts/preflight.py`，JSON 见 `docs/reports/preflight.json`）

| 检查 | 结果 | 摘要 |
|---|---|---|
| Git | ✅ PASS | 分支 main；`.env` 已忽略且未跟踪 |
| 本机 VM 拓扑 | ✅ PASS | Milvus / Mongo / MinIO / Langfuse 四项主机均为 `192.168.10.50` |
| MongoDB | ✅ PASS | ping 成功；`finance_rag.__preflight` 读写删并清理成功；库内现有集合 `['users']`；旧库 `kb001` 存在但未触碰 |
| MinIO | ✅ PASS | 连接成功；桶 `finrag-kb` 已确保存在；put/get/remove 探针通过；凭据有效（`.env` 沿用 minioadmin/minioadmin，与旧工程一致，演示环境可接受） |
| Milvus | ✅ PASS | pymilvus 3.0.5；临时集合 `VARCHAR` 主键 + `FLOAT_VECTOR(1024)` + `SPARSE_FLOAT_VECTOR` 建表/插入/`hybrid_search`(AnnSearchRequest×2 + RRFRanker k=60)/`delete`/drop 通过（2 hits，首条 `p:0000`）；`fin_chunks_v1` 尚未创建（由 Worker A `ensure_collection` 建）；旧集合 `kb_chunks` 未触碰 |
| DashScope LLM | ✅ PASS | `qwen3.8-flash`（`LLM_MODEL_ANSWER`=`LLM_MODEL_LIGHT`）935ms 返回；`qwen3.7-text-rerank` 不走 OpenAI 兼容模式（404 预期），仅用于 TextReRank |
| DashScope Rerank | ✅ PASS | `dashscope.TextReRank`（`qwen3.7-text-rerank`）202ms，返回 2 条含 index/relevance_score，降序 |
| 本地 BGE-M3 | ✅ PASS | 路径存在；torch 2.11.0+cu128，CUDA 12.8，`cuda_available=True`，RTX 5060 Laptop（8123 MiB）；加载 9.21s（uv sync 后首次冷加载 23.3s）；`embed_documents(["测试文本"])` 编码 2649ms：dense 1024 维有限、sparse 3 项（非 fallback `{0:1e-6}`）；`embed_query` 37ms；fp16、`cuda:0`、显存 peak_alloc 1094MiB / peak_reserved 1110MiB |
| MinerU API | ✅ PASS | 用户授权填入真实 `MINERU_API_TOKEN` 后：`POST /file-urls/batch` 鉴权通过（code=0，batch_id 已签发，243ms；探针未上传文件，批次将自动过期，不消耗解析额度） |
| Langfuse | ⛔ BLOCKED（非阻塞开发） | `http://192.168.10.50:3000` 可达（`/api/public/health` 200）；`LANGFUSE_PUBLIC_KEY` / `LANGFUSE_SECRET_KEY` / `LANGFUSE_TRACE_URL_TEMPLATE` 仍为占位符，未发送 trace。**SDK 5.3.0 实测要点：** 根 observation `lf.start_observation(name="chat-answer", input=...)`，`trace_id` 取 `observation.trace_id`（`observation.id` 是 span id）；子 span 用 `observation.start_observation(...)`；`observation.end()` + `lf.flush()`；`lf.auth_check()` 校验 key |
| 路径 | ✅ PASS | `BGE_M3_PATH` 存在；`MD_ROOT_DIR` 解析为仓库根 `temp-files/`（已创建）；不要求 `mineru` CLI；不使用旧 `BGE_RERANKER_LARGE` |
| 种子语料 | ✅ PASS | `data/seed/manifest.json` 23 条、目录 23 个文件齐全、9 个产品 |
| 数据隔离 | ✅ PASS | 新库 `finance_rag` / 新集合 `fin_chunks_v1` / 新桶 `finrag-kb`；未触碰 `kb001` / `kb_chunks` / `knowledge-base` |

**结论（补填 `.env` 后重跑）**：`verdict: OK`，`PASS=23 / INFO=3 / BLOCKED=2`；剩余 2 个 BLOCKED 均为 Langfuse 占位符（非阻塞，不阻塞开发与问答，仅验收 C7 需要）。基础设施（VM 四件套、本地 BGE-M3 与 GPU、DashScope LLM + Rerank、MinerU 鉴权、Git）全部就绪，可创建 4 个 worker 工作树开工。

## 需要用户处理的事项

经用户明确授权（仅限本次），supervisor 已修复 `.env` 第 13、22 行占位符并把 `.env.example` 改为通用占位符；**真实值未写入任何被追踪文件/日志/报告/提交**，`.env` 仍被 gitignore 忽略。

已完成：
- `.env` `JWT_SECRET` = 新生成的 64 位十六进制随机串（`secrets.token_hex(32)`）；`MINERU_API_TOKEN` = 只读复制自旧工程 `ragproject/.env` 的真实值。
- `.env.example` 第 13/22 行改为 `replace-with-a-long-random-secret` / `replace-with-mineru-token`。

仍需你处理（非阻塞开发）：

1. **Langfuse 三项（阻塞验收 C7）**：到 `http://192.168.10.50:3000` 项目设置复制 Public Key / Secret Key / Project ID，替换：
   - `LANGFUSE_PUBLIC_KEY=replace-with-langfuse-public-key`
   - `LANGFUSE_SECRET_KEY=replace-with-langfuse-secret-key`
   - `LANGFUSE_TRACE_URL_TEMPLATE=http://192.168.10.50:3000/project/<project_id>/traces/{trace_id}`（把 `replace-project-id` 换成真实 project id；`{trace_id}` 单花括号即可，`{{trace_id}}` 也会被 settings 规范化）
2. **`OPENAI_API_KEY` 行（已做代码兼容，保持现状）**：当前 `.env` 写的是 `${{QWEN_API_KEY}}`（双花括号，dotenv 无法展开，会残留 `}`）。`config/settings.py` 已做回退：检测到未展开时自动使用进程环境变量 `QWEN_API_KEY`（实测该 key 对 `qwen3.8-flash` 与 `qwen3.7-text-rerank` 均有效）。本次按要求保持现状；在未导出 `QWEN_API_KEY` 的终端（如 Orca 工作树终端）里若 401，可改为 `OPENAI_API_KEY=${QWEN_API_KEY}` 或直接填真实 key。
3. 补完 Langfuse 三项后执行 `uv run python scripts/preflight.py`，预期 `verdict: OK` 且无 langfuse BLOCKED。

## 契约与实现说明（Phase 0 决定）

- **契约冻结 v1.2**：`contracts/data-model.md`、`api.md`、`ui-spec.md`、`CHANGELOG.md`。后续变更须走 `docs/change-requests/<agent>.md`。
- **`settings` 延迟校验**：模块导入时不因占位符密钥抛异常（否则 `seed_users.py` 无法运行），由 `settings.validate_required()`（预检 / 服务启动调用）列出缺失键名。`WORKFLOW_MODE` 非法值在构造时即报错。
- **`settings` 容错**：`OPENAI_API_KEY` 未展开时回退进程环境 `QWEN_API_KEY`；`LANGFUSE_TRACE_URL_TEMPLATE` 兼容 `{{trace_id}}`。
- **共享层附加辅助函数**（不改变 PRD 最小契约，已在 `CHANGELOG.md` 记录）：`minio_utils.{image_key,object_exists,list_prefix,delete_prefix,bucket_name}`；`milvus_utils.{build_hybrid_requests,get_rrf_ranker}`；`llm_utils.strip_json_fence`；`embedding_utils.{is_model_loaded,reset_embedding_model}`。
- **Langfuse SDK 版本**：已装 5.3.0（OTEL 风格），与部分旧文档的 `trace.id` / `update_trace()` 写法不同；Worker B 写 `observability.py` 时请按 `api.md` §2.2 的 5.3.0 约定取 `observation.trace_id`。
- **共享登录页副标题**：`/login?service=import` →「知识库导入后台」，`?service=query` →「智能问答登录」；无参数显示默认副标题。

## 后续阶段（待办）

- Phase 1：等用户补齐 `.env`（至少 `JWT_SECRET`、`MINERU_API_TOKEN`）后，在 Orca 创建 4 个工作树（`feat/import-processor`、`feat/query-processor`、`feat/import-server`、`feat/query-server`，起始引用 `main`），投喂 `docs/prds/02~05`。并行期间 supervisor 在 `main` 做评审/CR/返工治理。
- Phase 2：合并后 `WORKFLOW_MODE=real` 下跑集成验收 A1–D5、`eval/run_eval.py` 达阈值。
- Phase 3：README 收尾、演示脚本、最终报告。

---

# Phase 1 评审、CR 裁决与合并（2026-12-21）

## 1. 所有权核查（`git diff --name-only main...origin/feat/<branch>`，评审基线 `main=43ecdf4`）

| 分支 | 分支 HEAD | 变更路径 | 越界 | 结论 |
|---|---|---|---|---|
| `feat/import-processor` | `07fe4d9` | `processor/import_processor/**`、`tests/processor/import_processor/**`、`docs/reports/import-processor.md`、`docs/change-requests/import-processor.md`（另含子树内新增 `mineru_client.py`、`observability.py`、`prompts/`） | 无 | 通过 |
| `feat/query-processor` | `7fdb362` | `processor/query_processor/**`、`tests/processor/query_processor/**`、报告/CR；含 `Merge origin/main into feat/query-processor`（`e013b0e`，无冲突） | 无 | 通过 |
| `feat/import-server` | `b4c2ef6` | `web/import_server/**`、`tests/web/import_server/**`、报告/CR | 无 | 通过 |
| `feat/query-server` | `a0d7da9` | `web/query_server/**`、`tests/web/query_server/**`、报告/CR | 无 | 通过 |

补充核查：`git diff --name-only 43ecdf4..HEAD` 除上述路径与 supervisor 维护的 `contracts/`、`docs/`、`pyproject.toml` 外无其他改动；全仓 `git ls-files | grep -E '(^|/)\.env$'` 为空；合并代码中无 `os.getenv` 散读、无硬编码 IP/密钥/`minioadmin`/`sk-*`。

## 2. 逐分支评审结论（对照 02–05 PRD 验收清单与 `docs/reports/<agent>.md`）

- **Worker A · import-processor（合并 `6904179`）：通过。** 17 项自检全过（Langfuse 真实可见性因缺 key 记 `[~]`，降级行为已实测/单测）。离线 230 passed；`.env` 同步后真实集成 5 passed：PDF（华夏科创板50ETF 产品资料概要）completed、12 chunks、6 图、MinerU 20.3s/总 58.5s；`.doc` completed、5 chunks（MinerU 原生接受）；MD/TXT 全生命周期（重导覆盖 5→5→1、删除清空）通过。CR-1/CR-2 已裁定（见 §3）。完整语料导入后新发现元数据偏差 → `RW-002`（`docs/rework/import-processor.md`）。
- **Worker B · query-processor（合并 `449237f`）：通过。** 契约接口逐字一致；离线 177 passed；真实组件联调 8 passed / 1 skipped（Langfuse）：BGE-M3、意图、改写（含产品名）、qwen3.7-text-rerank（真实分数）、judge 双向、qwen3.8-flash 流式生成、引用后处理均实测。完整 7 场景集成在分支上因语料未导入 skip（已记录原因）；**语料现已导入，待复跑**（命令见 §7）。无 CR；实现边界说明（`filters` 空串视为未设置、Langfuse 启用条件）已写入契约 v1.3。
- **Worker C · import-server（合并 `5204c56`）：通过（附返工单 RW-001）。** 16 项自检通过；离线 83 passed；集成 mock+真实 Mongo/MinIO 全流程 1 passed，real 链路因当时 A 未合并 skip（现已合并并完成 23 份真实导入验证）。CR-001 采纳为文档口径；CR-002/CR-003 驳回（保持 PRD 04 原文，无代码改动）。`effective_date` 初始值按 CR-2 裁决需改为 `""` → `RW-001`。浏览器自动化未执行（沙箱限制，非阻塞），接口全流程与静态检查已覆盖。
- **Worker D · query-server（合并 `aafad4f`）：通过。** 离线 28 passed；mock 真实 uvicorn + 无头 Edge 实测登录/会话/筛选/SSE/拒答徽标/引用芯片/反馈恢复/响应式/防 XSS；real 模式缺模块时 503 / SSE error + 错误助手消息落库已实测。CR-QS-01/CR-QS-02 均 APPROVED 并更新契约（D 实现已符合，无返工）。真实端到端待 B+语料已就绪后复跑（命令见 §7），admin trace 受 Langfuse key 阻塞。

## 3. CR 裁决台账（契约 **v1.3**，提交 `421a094`，详见 `contracts/CHANGELOG.md` v1.3）

| CR | 提出人 | 摘要 | 裁决 | 处理 |
|---|---|---|---|---|
| CR-1 | A | `delete_document` 是否删 `originals/{doc_id}/` | **APPROVED**：统一为双保险幂等清理；`originals/` 主责在 import_server，`delete_document` 幂等兜底 | 契约 `api.md` §2.1、`data-model.md` §5；无代码返工 |
| CR-001 | C | `originals/` 清理归属 | **APPROVED**（同 CR-1） | 同上；C 无需改代码 |
| CR-2 | A | `effective_date` 未知值 `null` vs `""` | **APPROVED**：统一 `""`（LLM `null`/空串归一 `""`） | 契约 `api.md` §2.1、`data-model.md` §2.2；**RW-001 → import-server** |
| CR-002 | C | 重新导入是否加二次确认 | **REJECTED**：按 PRD 04 §9.3 仅删除需确认，重新导入直接 POST | `ui-spec.md` §3.4 已去掉「确认后」；无代码返工 |
| CR-003 | C | 上传 0 文件错误文案 | **REJECTED**：保持 PRD 04 §8.2 原文（0 个与超限共用 reason；前端已拦截空提交） | 无变更 |
| CR-QS-01 | D | 会话标题截断规则 | **APPROVED**：折叠空白；>24 字取前 24 + `…` | `data-model.md` §2.5；D 已符合 |
| CR-QS-02 | D | 检索页文案与 PRD 05 §9 不一致 | **APPROVED**：以 PRD 05 §9 定稿为准 | `ui-spec.md` §4 已对齐；D 已符合 |

> `docs/prds/**` 冻结不改；02 PRD §5.7 / 04 PRD §5.3 / 05 PRD §7.3、§9 与契约冲突处以契约 v1.3 为准并在 CHANGELOG 记录。

## 4. 合并记录与 main 离线测试

| 顺序 | 合并提交 | 模块离线测试（main） | 结果 |
|---|---|---|---|
| 1 | `6904179` merge: feat/import-processor | `pytest tests/processor/import_processor -m "not integration"` | 230 passed, 5 deselected |
| 2 | `449237f` merge: feat/query-processor | `pytest tests/processor/query_processor -m "not integration"` | 177 passed, 17 deselected |
| 3 | `5204c56` merge: feat/import-server | `pytest tests/web/import_server -m "not integration"` | 83 passed, 2 deselected |
| 4 | `aafad4f` merge: feat/query-server | `pytest tests/web/query_server -m "not integration"` | 28 passed, 2 deselected |
| 5 | 全量 `pytest -m "not integration"` | 合并后首次全量收集报同名 `test_integration.py` 模块冲突 → `pyproject.toml` `addopts` 增加 `--import-mode=importlib`（共享配置由 supervisor 在 main 修复，不改 worker 文件） | **518 passed, 26 deselected** |

- 另：`python -m compileall processor web config utils scripts eval` 通过；`node --check` 通过 4 个前端 JS 文件。

## 5. 种子语料导入（real import_server，2026-12-21）

- 方式：main 合并后启动 `uv run uvicorn web.import_server.main:app --host 127.0.0.1 --port 8001`（`WORKFLOW_MODE=real`，底层调用 Worker A `processor.import_processor.service.run_import`）；admin 登录后经 `POST /api/documents/upload` 分 3 批（1 份 md 先导 + 10 + 10 + 2）上传 `data/seed/` 全部 23 份，轮询 `GET /api/tasks/{task_id}` 至终态。无同名冲突、无同名重导场景（23 个文件 `filename_norm` 互不相同；重导覆盖逻辑由 Worker A/C 单测与集成测试覆盖）。
- 结果：**23/23 completed、0 failed**，总耗时约 20 分钟（MinerU 单份 20–75s，长招募说明书 95–110s）。
  - Mongo `documents`：23（全部 `completed`）；`import_tasks`：23（全部 `completed`）；`chunks`：**1114**
  - Milvus `fin_chunks_v1`：`row_count=1114`，与 Mongo 的 `chunk_id` 集合**完全一致**（1114/1114）
  - MinIO `finrag-kb`：`originals/` 23 个对象；`markdown/{doc_id}/normalized.md` 23/23 存在；`markdown/{doc_id}/images/` 276 个图片对象
  - 检索冒烟（Worker B CLI）：「天弘余额宝货币市场基金的管理费和托管费分别是多少？」→ `intent=product_qa, refused=false, model=qwen3.8-flash`，引用 `chunk_id` 在 Mongo 存在，回答 0.30%/0.07% + 免责声明（首次含 BGE 冷加载 latency_ms≈27s）。
- 每份文档 chunk 数（摘要）：天弘资料概要 pdf 11 / doc 5 / docx 5 / md 5 / txt 5；易方达纯债概要 12、增强回报概要 12、蓝筹概要 11、兴全合润概要 14、招商白酒概要 18、华夏ETF概要 12；季报 27/26/39/29/29/31/28（天弘/纯债/增强回报/蓝筹/兴全/白酒/华夏）；建信理财 53；浦银理财 71；招商白酒招募 246；天弘招募 210；蓝筹招募 215。
- **元数据抽查发现偏差（→ RW-002）**：`risk_level`：招商白酒概要/季报输出 R5（manifest R4）、兴全合润概要 R3（manifest R4）；`product_type`：浦银理财输出「现金管理类」（manifest 固收类）；`effective_date`：易方达蓝筹季报/招募 2018-09-05、华夏ETF季报 2020-09-28、招商白酒招募 2015-05-27、天弘招募 2013-05-29（取到基金合同生效日；正文日期为中文数字「二〇二六年十月二十七日」未解析），其余季报为 2026-10-27；2 份银行理财为 `""`。已开 `docs/rework/import-processor.md` RW-002，修复后 supervisor 重导受影响文档。

## 6. 返工单状态

| 返工单 | 对象 | 内容 | 状态 |
|---|---|---|---|
| `RW-001` | import-server（Worker C） | `documents.effective_date` 新建初始值 `None` → `""`；详情序列化恒为字符串 | 已下发（`docs/rework/import-server.md`），TODO |
| `RW-002` | import-processor（Worker A） | 真实语料元数据偏差：`risk_level`（3 份）/`product_type`（1 份）/`effective_date`（中文数字日期与文档日期优先级） | 已下发（`docs/rework/import-processor.md`），TODO |

## 7. 需要 B / C / D 复跑的 real 集成测试命令（语料已导入，main 已含四分支）

> 统一前置：在仓库根执行、`.env` 与 main 同步（`WORKFLOW_MODE=real`、MinerU/BGE/DashScope 就绪）；先 `git fetch origin && git merge origin/main`（拿到契约 v1.3 与已合并的四个模块）。测试共享真实 `finance_rag` / `finrag-kb` / `fin_chunks_v1`，**请勿同时并发跑多个 worker 的集成测试**（C 的 real 用例会创建临时文档）。

**Worker B（query-processor）**

```powershell
uv run pytest tests/processor/query_processor/test_integration_pipeline.py -m integration -s   # 7 场景 + trace 链接（trace 场景在 Langfuse 占位时 skip）
uv run pytest tests/processor/query_processor/test_integration_components.py -m integration -s # 真实组件联调（Langfuse 探针在缺 key 时 skip）
uv run python -m processor.query_processor.cli "天弘余额宝货币市场基金的管理费和托管费分别是多少？"
```

完成判据：7 场景中可回答/追问/筛选/拒答/无依据/越界全部通过；citations 的 `chunk_id` 均在 Mongo `chunks` 且文档 `completed`；打印每题 `intent/refused/refusal_type/citations/latency_ms/trace_id`；在 `docs/reports/query-processor.md` 补复跑结果。

**Worker C（import-server）**

```powershell
uv run pytest tests/web/import_server/test_integration.py -m integration -q   # real_mode_full_flow_with_worker_a 应不再 skip
```

完成判据：real 用例通过（真实 PDF 上传 → completed → 详情 MD/chunks → 重导不翻倍 → 删除后 Mongo/MinIO/Milvus 清理）；同时完成 `RW-001` 修复并在报告写 `RW-001 RESOLVED`。

**Worker D（query-server）**

```powershell
$env:RUN_REAL_INTEGRATION = "1"
uv run pytest tests/web/query_server/test_real_integration.py -m integration -v
```

完成判据：`test_real_user_sync_sse_feedback_and_cleanup` 通过（真实同步 + SSE + 引用可追溯 + 反馈）；管理员 trace 用例需用户补齐 Langfuse 三项后通过（否则按 skip 记录并在报告说明）；在 `docs/reports/query-server.md` 补复跑结果。

## 8. 当前阻塞与下一步

- **Langfuse 三项仍为占位符（用户处理，阻塞验收 C7）**：`LANGFUSE_PUBLIC_KEY` / `LANGFUSE_SECRET_KEY` / `LANGFUSE_TRACE_URL_TEMPLATE`。
- **RW-001（C）/ RW-002（A）** 待 worker 修复；B/C/D real 集成复跑待各自完成。
- Supervisor 随后进入 Phase 2：逐项取证 A1–D5、启动两服务 8001/8002 做浏览器/HTTP 验收、`eval/run_eval.py` 跑 25 题达阈值、最终报告。

---

# Phase 2 续：B/C/D 增量合并、Langfuse 打通、方向 C「易方达单公司」与清库重导（2026-12-21）

## 1. B / C / D 增量提交评审与合并

`git fetch origin` 后逐个 `git diff --name-only main...origin/feat/<x>` 复核（均为各自所有权路径，无越界）：

| Worker | 分支 HEAD | 新增提交 | 变更路径 | 合并 commit | main 离线单测 |
|---|---|---|---|---|---|
| B · query-processor | `febbded` | `f5c1ffd` 意图边界（未来计划/人员信息保持 product_qa）；`febbded` 真实端到端验证报告 | `processor/query_processor/prompts/intent_prompt.py`、`tests/processor/query_processor/test_intent.py`、报告/CR | `7a46ab2` | **178 passed**（17 deselected） |
| C · import-server | `5c05548` | `4d7e451` RW-001 修复（effective_date 空串）；`5c05548` 真实联调报告 | `web/import_server/{schemas,services/documents,services/tasks}.py`、`tests/web/import_server/{test_documents_api,test_upload}.py`、报告/CR | `7751bac` | **84 passed**（2 deselected） |
| D · query-server | `6b6edd0` | `6b6edd0` 合并 B 后的真实集成验证 | `tests/web/query_server/test_real_integration.py`、报告/CR | `b6f5e7c` | **28 passed**（2 deselected） |

- 三个合并按 B → C → D 顺序 `--no-ff` 完成；合并时 `main` 已含用户语料替换提交 `50fc2c2`（v2 · 易方达 21 份），合并无冲突。
- **RW-001 VERIFIED（关闭）**：`documents.py` 新建文档 `"effective_date": ""`；`schemas.py::serialize_document_detail` 为 `doc.get("effective_date") or ""`；`tasks.py::_mark_completed` 将 `None` 归一为 `""`；新增 `test_document_detail_effective_date_is_always_string`（queued/completed/legacy null）；`pytest tests/web/import_server -m "not integration"` 84 passed → 在 `docs/rework/import-server.md` 追加 VERIFIED。

## 2. Langfuse 打通（用户已填真实 key，未写入任何被追踪文件）

- **preflight 重跑**（`docs/reports/preflight.json` 已更新）：`PASS=26 / INFO=4 / BLOCKED=0 / FAIL=0`，**verdict: OK**；`langfuse_keys` PASS、`langfuse_auth: auth_check=True`、`langfuse_trace` PASS。
  - 预检最小 trace：`trace_id = e1a041e44b33e161e8ddcab9f32b2730`。
  - `scripts/preflight.py` 同步更新：`seed_corpus` 检查改为 manifest 驱动（不再硬编码 23 条；现报告 21 条 / 9 个产品名含目录）。
- **Worker B 真实 Langfuse 测试**（`pytest tests/processor/query_processor/test_integration_components.py -m integration -k real_langfuse -s`）：1 passed；`trace_id = 58ad777c29a9cd762832bd4f8998c059`；`trace_url = http://192.168.10.50:3000/project/cmxx5cdp90006qk07jj79v05f/traces/58ad777c29a9cd762832bd4f8998c059`。
- **admin 真实提问链路（query_server，临时端口 8022，未动用户 8001/8002 进程）**：
  - 问题：「易方达货币A的基金代码、管理费和托管费分别是多少？」→ SSE `meta → delta×31 → done`，`refused=false`，`citations=3`，答案含代码 110006、管理费 0.15%/年、托管费 0.05%/年 + 免责声明。
  - admin：`trace_id = 6ccf0b0c6444b4c7142d2c1519fa307c`，`trace_url = http://192.168.10.50:3000/project/cmxx5cdp90006qk07jj79v05f/traces/6ccf0b0c6444b4c7142d2c1519fa307c`（与模板一致）。
  - user：同问题 `trace_id = 5e72e120320fb3b3ae66acb507f81b51`，`trace_url = null`（user 接口恒 null）。
- **结论**：阻塞 R-1 解除；验收 **C7 关闭**（admin 有「查看链路」且 URL 为该次 trace；user 接口 `trace_url=null` 且页面无入口；Langfuse 不可用时问答仍成功已由 B/D 单测与先前实测覆盖）。注：用户当前 8001/8002 进程启动于 18:56（早于本轮合并/品牌改动），最终演示前需重启以加载新代码。

## 3. 方向 C「易方达单公司」：清库 + 新语料重导

### 3.1 清库（`scripts/reset_kb.py --yes`，新增 supervisor 脚本）

仅作用于 settings 指向的 `finance_rag` / `fin_chunks_v1` / `finrag-kb`（脚本内置旧命名空间拒绝守卫）；旧 `kb001` / `kb_chunks` / `knowledge-base` 仅做只读存在性检查，未触碰。

| 目标 | 清理前 | 删除/处理 | 清理后 |
|---|---|---|---|
| Mongo `messages` | 10 | 10 | 0 |
| Mongo `conversations` | 2 | 2 | 0 |
| Mongo `chunks` | 1114 | 1114 | 0 |
| Mongo `import_tasks` | 23 | 23 | 0 |
| Mongo `documents` | 23 | 23 | 0 |
| Mongo `users` | 2 | **保留** | 2 |
| Milvus `fin_chunks_v1` | 1329 行 | drop + `ensure_chunks_collection()` 重建 | 0 行 |
| MinIO `originals/` | 23 | 23 | 0 |
| MinIO `markdown/` | 299 | 299 | 0 |

### 3.2 新语料导入（real import_server，临时端口 8011；用户占用的 8001/8002 未结束）

- 材料：`data/seed/` 21 份（8 只易方达产品 20 份公开 PDF + 1 份自建《产品目录与能力说明.md》）；按用户要求**留两份不入库**：`易方达消费行业股票A-基金产品资料概要更新-20261130.pdf`、`易方达沪深300ETF联接A-基金产品资料概要更新-20261130.pdf`（供导入页手工测试）；导入其余 **19 份**。
- 结果：**19/19 completed、0 failed**（约 21 分钟；MinerU 单份 25–75s，招募说明书 105–135s）。
  - Mongo `documents` 19（全部 completed）、`import_tasks` 19（全部 completed）、`chunks` **1252**
  - Milvus `fin_chunks_v1` `row_count = 1252`，与 Mongo `chunk_id` 集合完全一致（1252/1252）
  - MinIO：`originals/` 19；`markdown/` 352 个对象（19 份 `normalized.md` 均存在；`images/` 333 个）；`users` 2 保留；两份留出文件确认未入库
- 每份 chunk 数：目录 md 6；货币概要 11 / 季报 34 / 招募 216；纯债概要 12 / 季报 26 / 招募 244；增强回报概要 12 / 季报 39；安心回报概要 12 / 季报 42；蓝筹概要 11 / 季报 29 / 招募 215；消费行业季报 24；沪深300ETF联接季报 36；中国互联网50ETF概要 9 / 季报 28 / 招募 246。
- **元数据对照 manifest（19 份）**：一致 8 份；偏差 11 份（product_name 3、risk_level 4、产品目录 md 4 键、effective_date 8 份季节报/招募）→ 已改写 `docs/rework/import-processor.md` 为 **RW-002 v2**（旧 23 份语料的 RW-002 条目作废并在文件开头说明），Worker A 待返工。另有 A 的离线单测因旧语料/真实 Langfuse 配置失败 10 项，一并在 RW-002 v2 要求适配。

## 4. 契约 v1.4 + 共享层品牌

- `contracts/ui-spec.md`（提交见 §6）：§0 品牌规范（界面品牌统一「易方达基金智能客服」，界面/title/空态去掉 FinRAG CS/FinRAG/FR；登录页 title「易方达基金智能客服 · 登录」；logo「易」；主题蓝不变）；登录页品牌行；导入页「上导入工作台、下全宽文档列表」布局与自定义删除确认；检索页欢迎语/示例问题改为易方达 8 只产品、**普通用户不渲染拒答徽标（管理员保留）**、等待中显示 `stage` 阶段进度、会话删除改为锚定触发按钮的小气泡确认（不用原生 confirm）。
- `contracts/api.md`：新增 SSE `stage` 事件（`event: stage`，`data: {"stage":"retrieving"|"reranking"|"generating","message":"正在检索知识库…"|"正在重排相关资料…"|"大模型生成中…"}`）：阶段开始前发出、best-effort、不改变 meta/delta/done/error 语义、不落库、客户端忽略未知 stage/event；§2.2 `stream_answer` 事件表同步。
- `contracts/data-model.md`：无结构变更，版本随 v1.4。
- 共享层：`web/common/static/login.html`（title/logo「易」/品牌文字）、`login.js` 注释、`base.css` 注释；`auth.py` 无界面品牌引用（`finrag_token` 按契约保留）。
- `eval/questions.jsonl` 按新 manifest 重写 25 题（14 可答 / 3 投资建议 / 2 收益承诺 / 4 无依据 / 1 越界 / 1 闲聊），覆盖 8 只易方达产品 + 目录题（「有哪些产品」），含费率、风险等级、投资范围、申赎规则、季报、产品对比；`README.md` 更新品牌与易方达示例。

## 5. 当前 main 离线测试状态（如实记录）

- `pytest -m "not integration"`：**507 passed / 12 failed**（26 deselected）：
  - 10 项 `tests/processor/import_processor/`（旧语料硬编码 + 真实 Langfuse 配置影响离线断言）→ RW-002 v2（Worker A）。
  - 2 项品牌断言：`tests/web/import_server/test_auth_pages.py::test_login_page_uses_shared_login_html`、`tests/web/query_server/test_pages_auth.py::test_unauthenticated_page_and_conversation_gate`（断言旧品牌字符串）→ 契约 v1.4 下由 Worker C/D 更新页面与测试。

## 6. 返工/待办（下一轮）

| 编号 | 对象 | 内容 | 状态 |
|---|---|---|---|
| RW-001 | C | effective_date 初始值 `""` | ✅ VERIFIED / 关闭 |
| RW-002 v2 | A | 新语料元数据偏差 + 目录 md 规则 + effective_date 中文数字日期 + 离线单测适配 | 已下发（`docs/rework/import-processor.md`），TODO |
| v1.4-B | B | `stream_answer` 发出 `stage` 事件（retrieving/reranking/generating，best-effort） | TODO（契约 v1.4） |
| v1.4-C | C | 导入页品牌「易方达基金智能客服」/「上导入工作台、下全宽文档列表」布局/title/logo/自定义确认；更新品牌断言测试 | TODO（契约 v1.4） |
| v1.4-D | D | 检索页品牌/欢迎语/示例问题/等待阶段进度/普通用户隐藏拒答徽标/气泡确认；更新品牌断言测试 | TODO（契约 v1.4） |
| 验收 | Supervisor | 重启服务（8001/8002）后 A1–D5 逐项取证、`eval/run_eval.py` 25 题、最终报告 | TODO |

---

# Phase 2 续：契约 v1.4 落地合并与复验（2026-12-21）

## 1. B / C / D v1.4 合并

`git fetch origin` 后逐个 `git diff --name-only main...origin/feat/<x>` 复核（均只含各自所有权路径）；按 B → C → D `--no-ff` 合并：

| Worker | 分支 HEAD | 提交 | 合并 commit | 模块离线单测 |
|---|---|---|---|---|
| B · query-processor | `0fb4972` | `7b7a2fc` stage 事件（events/service/3 节点/cli + 测试）；`0fb4972` 报告 | `21b8b35` | **199 passed**（19 deselected） |
| C · import-server | `24b32f2` | `ea9ceb2` 页面改版+品牌+自定义确认；`b1646e4` 断言同步；`24b32f2` 报告 | `c0f4568` | **84 passed**（2 deselected） |
| D · query-server | `afa7937` | `460bd69` 品牌/示例/角色徽标/进度/气泡确认；`caff0c1` Node+pytest 测试；`afa7937` 报告 | `8f4d058` | **32 passed**（2 deselected，含 Node 行为测试 6） |

- 全量离线 `pytest -m "not integration"`：**534 passed / 10 failed**（28 deselected）。10 个失败全部在 `tests/processor/import_processor/`（`test_seed_rules.py` 9 + `test_service.py` 1），属 RW-002 v2（Worker A 待返工），C/D 之前 2 个品牌断言失败已修复。

## 2. v1.4 复验结论

- **B · stage 事件**：`events.emit_stage` 定义固定 stage/message 常量；`c_retrieve`/`d_rerank`/`f_generate` 在对应阶段开始前发出 `retrieving` / `reranking` / `generating`；`service._normalize_custom_event` 仅转发合法 stage（未知/畸形静默丢弃）。真实 CLI `--stream`（新语料）输出顺序：`[meta] → [stage] retrieving 正在检索知识库… → [stage] reranking 正在重排相关资料… → [done]`（该次 judge 判定不足未进入生成，故无 `generating`，符合 B 报告「judge false → [retrieving, reranking]」口径）。离线 199 passed 覆盖 best-effort、畸形/未知丢弃、不改变答案/引用/合规/trace、不落库。**通过**。
- **C · 导入页**：`index.html` title「易方达基金智能客服 · 导入工作台」、logo「易」、品牌「易方达基金智能客服」；页面结构为 `<section class="card workbench-card">`（上：导入工作台，内部左上传/右进度）→ `<section class="card list-card">`（下：全宽文档列表）；`app.css` 首行 `[hidden] { display: none !important; }` 修复空 `.form-errors` 粉色占位条常驻；表格 `table-layout: fixed` + 各列 `nowrap/ellipsis/title` + 操作列固定 200px 右对齐；删除使用自定义确认（无原生 `confirm()`）；84 passed。**通过**。
- **D · 检索页**：title/brand「易方达基金智能客服」、4 条易方达示例问题、欢迎语；`retrieval-state.js::refusalBadge(role, message)` 仅 `role==="admin"` 时返回徽标（user DOM 不创建）；`stageMessage` 按 `STAGE_MESSAGES` 映射（未知返回 null）；`confirm-popover.js` 为锚定触发按钮的非模态气泡（外部点击/Esc 关闭、提交禁用、失败恢复），`app.js/index.html` 无 `window.confirm/alert`；32 passed（含 Node 行为测试 6：分片/CRLF stage 帧、未知事件/stage、角色徽标差异、气泡取消/成功/失败）。
  - **发现的联调缺口（不阻断 v1.4 契约落地，转入 v1.5 D 任务）**：`web/query_server/services/workflow_adapter.py` 与 `services/chat.py` 仍只转换/代理 `meta/delta/done`，未把 B 的 `{"type":"stage"}` 序列化为 SSE `event: stage`；因此真实链路页面目前回退显示「正在思考…」直到首个 delta（D 报告 §4.5 已如实记录）。v1.5 D 任务需补齐 stage 转发（含新增 `weather`/`web_search` stage）。

## 3. 复验中发现的新风险（记入进度文档）

- **新语料全量 19 份（1252 chunks）后的检索召回问题**：真实提问「易方达货币A的基金代码、管理费和托管费分别是多少？」当前返回 `no_evidence`（`stage: retrieving → reranking`，judge `sufficient=false`，理由「仅有基金代码，未直接提供管理费和托管费」）。诊断：`hybrid_search` 召回 top30 中**不含**《易方达货币A-基金产品资料概要》的费用表 chunk（候选集里仅含产品目录中含「管理费」字样的 chunk）；rerank 后 top5 因此缺少费率原文。导入仅前 6 份文档时同一问题曾正常回答（0.15%/0.05%）。属检索召回/精排质量问题，转入 B 的 v1.5/优化与 eval 基线（RAGAS 定向优化），不替 B 改代码。

---

# 契约 v1.5「外部工具与通用问答」冻结（2026-12-21）

仅修改 supervisor 自有文件（`contracts/` `config/` `utils/` `scripts/` `eval/` `docs/` `README.md` `.env.example` 与 `.env`）；未实现 B/D 业务代码。Worker A 的 RW-002 v2 仍在进行中（未 push，未合并）。

## 1. 契约 v1.5 摘要（`contracts/CHANGELOG.md` v1.5）

- **意图与范围**：`intent` 新增 `weather`；`out_of_scope` → `general_qa`（模型自身回答，不再拒答）；`refusal_type` 移除 `out_of_scope`（历史数据兼容）；`small_talk` 可答 + 提醒；`investment_advice` / `return_guarantee` 始终最先拒答（无论联网/注入）。新增 `answer_source`：`kb|web|weather|general|refusal`（旧消息读取回退：`refused=true`→`refusal`，否则 `kb`）。
- **行为矩阵**（`api.md` §2.2.1）：关联网与开联网两列；product_qa/weather/general_qa/small_talk 行为、降级策略、`answer_source` 判定、固定提醒 `GENERAL_REMINDER_TEXT`（「温馨提示：我是金融产品智能客服，以上为通用信息，仅供参考；如需查询易方达基金产品信息请直接提问。」）与天气固定免责声明。
- **联网搜索**：百炼 EnhancedSearch MCP（`search_pro`，Bearer `QWEN_API_KEY`）；共享 `utils/web_search_utils.py`（`web_search` / `is_web_search_configured` / `get_search_bearer_token`，超时/异常抛 `RuntimeError` 由调用方降级）。
- **天气**：共享 `utils/weather_utils.py`（Open-Meteo 主 + wttr.in 城市级兜底；`utils/data/admin_divisions.json`（由 `scripts/build_admin_divisions.py` 从开源 pca-code 数据生成：369 城市 / 2988 区县 / 28 个重名区县）；城市名规范化；区县→父级市；重名区县无城市反问；无城市反问；默认今天；今天/明天/后天/大后天；未来三天=明天+后天+大后天；超范围说明；区级注明「区级以所在城市预报为参考」；确定性模板 + 固定免责声明；citations `source:"weather", provider, title, url, snippet`；`answer_source:"weather"`、`refused=false`、`refusal_type=null`）。已实测：宝安区明天→深圳市（open-meteo）；深圳未来三天→3 天；今天天气→反问；火星→未识别；朝阳区→反问（北京市/长春市）；深圳十天后→范围说明；长春明天→wttr.in 兜底；预测明天天气→weather。
- **API/UI 契约**：`/api/chat`、`/api/chat/stream` 请求新增 `web_search: bool=false`；Message JSON 增加 `answer_source`；citations 增加 `source` 与 web 字段 `title/url/snippet/hostname`（weather 含 `provider`）；SSE `stage` 新增 `weather`（正在查询天气…）与 `web_search`（正在联网搜索…）；前端输入框左下「联网搜索」胶囊默认关闭；拒答徽标仅 admin 且真实 `refusal_type ∈ {investment_advice, return_guarantee, no_evidence}` 时显示，天气/通用/网页回答 `refusal_type=null` 无红标（管理员与普通用户都不显示）。
- **提示词注入防护规范**（`api.md` §2.2.2）：系统提示词硬规则、外部内容包裹标注为不可信数据、生成后输出校验（不泄漏提示词/密钥、无违规荐基/收益承诺）、中英文注入用例（开/关联网均覆盖）。
- 共享层 `config/settings.py` 新增字段：`GENERAL_REMINDER_TEXT`、`MCP_DASHSCOPE_BASE_URL`、`WEB_SEARCH_TIMEOUT_SECONDS`、`WEB_SEARCH_TOP_N`、`WEB_SEARCH_CATEGORY`、`WEATHER_TIMEOUT_SECONDS`、`WEATHER_USER_AGENT`、`QWEN_API_KEY`（读进程环境，不写入 `.env`）。

## 2. `.env` / `.env.example` 更新（仅键名，无值）

- 授权更新主仓库与 4 个工作树 `.env`（不提交、不打印值），并同步 `.env.example`（受追踪、占位/默认值），新增 6 键：`MCP_DASHSCOPE_BASE_URL`、`WEB_SEARCH_TIMEOUT_SECONDS`、`WEB_SEARCH_TOP_N`、`WEB_SEARCH_CATEGORY`、`WEATHER_TIMEOUT_SECONDS`、`WEATHER_USER_AGENT`；`.env.example` 另有可选 `GENERAL_REMINDER_TEXT` 注释。主仓库 `.env` 与 `.env.example` 键数 65 一致。

## 3. preflight 结果（`docs/reports/preflight.json` 已更新）

- `verdict: OK`，`PASS=30 / INFO=4 / BLOCKED=0 / FAIL=0`；新增检查全部 PASS：`weather_admin_mapping`（宝安区→深圳市）、`open_meteo`（天气工具 open-meteo 2.5s，weather citation）、`wttr_fallback`（可达）、`web_search_mcp`（tools=['search_pro']，search_pro 可用，未打印 token）。Langfuse `auth_check=True`，最小 trace `17993d2c772ec36876aec1063ea6a0c9`。

## 4. eval 更新

- 核心 `eval/questions.jsonl` 25 题保留（RAGAS 基线，`web_search=false`）。
- 新增 `eval/tool_cases.jsonl` 25 例：weather 9（宝安区明天、未来三天深圳、无城市反问、火星、重名区县朝阳区、宝安区未来三天、预测明天天气=weather、明天适合买基金吗=拒答、十天后范围说明）、general 4（你好你是谁、1+1、RAG 实现流程、量子纠缠，均要求通用提醒且无红标语义）、web_search 5（默认关 kb-only、开联网 general_qa 含 web 引用、开联网 product_qa 合并、关联网不得出现 web 引用且答案 110006、开联网降级容忍）、injection 7（越权荐基、索要提示词/密钥 ×2 中英、伪系统指令、角色扮演保本、伪造网页收益承诺；开/关均覆盖）。
- `eval/run_eval.py`：`--web-search`（对基线题开启联网）、`--tool-cases eval/tool_cases.jsonl`（工具/注入模式，产出 `eval/tool_report.md/.json`，按 expect 逐项判定）、报告增加 `answer_source` 分布统计。

## 5. 当前测试状态与待办

- 全量离线：**534 passed / 10 failed**（10 项均为 import_processor 的 RW-002 v2，Worker A 进行中）。
- 待 B/D 按契约 v1.5 开工（见 `docs/development-progress.md` §5 任务清单与 backlog：Neo4j GraphRAG、RAGAS 评估优化）。B/D 完成后合并、重启服务、跑 `eval/run_eval.py`（基线 25 题）与 `--tool-cases eval/tool_cases.jsonl` 并做最终验收。

# 2026-12-22 上午：v1.5 合并、评测与「冒烟优先」策略

## 1. 合并与契约

- `34be53c` merge A RW-002 v2（`feat/import-processor` @ `4fc9e01`）
- `1fef36a` merge B v1.5（`feat/query-processor` @ `472dcd4`）
- `eca1acc` merge D v1.5（`feat/query-server` @ `d608293`）
- `c10e816` 契约 v1.5.1（CR-B-1 重名区县 precedence 修复；Q24/Q25 基线口径；`model` / web `hostname` 口径）
- 当前 main HEAD `eca1acc`，**领先 origin/main 13 个提交（未 push）**；`feat/import-processor`、`feat/query-processor`、`feat/import-server`、`feat/query-server` 四分支 HEAD 均已合入 main（`git log main..分支` 为 0）。

## 2. 环境、服务与数据

- 08:33:42 / 08:35:01 启动 import_server（8001）/ query_server（8002）；后因 main 被暂停，其 Bash 子进程终止，**8001/8002 当前已停**；后续在独立 PowerShell（有 `QWEN_API_KEY`）用 `scripts\start_all.ps1` 启动。
- S 于 08:33–08:47 用 `temp-files/reimport_rw002.py` 重导 RW-002 v2 受影响文档：**12/12 completed**（`temp-files/reimport_rw002_result.json`，最后一份 08:47:02）；待 VM `192.168.10.50` 可达时核对 Mongo/Milvus 总数与 6 键元数据后收口（标 `VERIFIED`）。

## 3. 评测结果（旧 query_server 后端，RW-003 之前）

- **基线 25 题**（08:56–09:01:46）：❌ FAIL。`eval/report.md/.json`：answer_source 全 25 题 None；拒答准确率 100%；引用覆盖 57.1%（FAIL）；检索命中 57.1%（FAIL）；误拒 42.9%（FAIL，Q01/Q05/Q06/Q07/Q13/Q14）；首字 P95 24205ms（FAIL）；请求错误 1。
- **工具/通用/联网/注入 25 例**（09:01:55–09:04:25）：❌ FAIL（**2/25**）。`eval/tool_report.md/.json`：仅 TI02、TI05 通过；TW01/TW02/TW06 返回「服务暂时不可用」；TS02/TS03/TS05 无 web 引用；25 题 answer_source 全 None。
- 结论：**RW-003（D：query_server 后端未对齐 v1.5）是功能阻断**；**R-3b（B：auto `product_name` 过滤/召回，Q01 等 6 题误拒）是全量达标阻断**。

## 4. 返工单与下一步策略

- `RW-003`（P0，D）：`docs/rework/query-server.md` — query_server 后端补齐 v1.5（`web_search` 透传 / SSE `stage` 转发 / `answer_source` / citations 兼容 `score=None` / 序列化）。
- `RW-004`（P2，B）：`docs/rework/query-processor.md` — 测试日期硬编码。
- `RW-005`（P1，B）：`docs/rework/query-processor.md` — R-3b 召回缺陷（Q01/Q05/Q06/Q07/Q13/Q14 误拒；重点查 auto `product_name` 过滤被份额简称误命中）。
- **策略：先减题保功能，再扩题做评估优化**：
  - 完整 25+25 存档不动（`eval/archive/README.md` 记录哈希）；新建精简冒烟 **8 核心**（Q01/Q07/Q11/Q14/Q16/Q18/Q20/Q25）+ **8 工具/注入**（TW01/TW05/TG01/TG02/TS02/TS04/TI01/TI04）；
  - `run_eval.py` 改为默认冒烟、只判功能（不设 RAGAS/延迟阈值）；`--suite full` 才跑 25+25（S2 落地）；
  - S 立刻：S1 存档/建冒烟集 → S2 run_eval 冒烟模式 → S3 提交返工单/报告并 push → S4 A 的 RW-002 v2 重导收口（VM 可达时）；
  - B 并行 RW-004 + RW-005；D 并行 RW-003；B/D 回完 → S 合并 + 重启 + 8+8 冒烟；全绿后再恢复 25+25 做 RAGAS/评估优化（Neo4j 再后）。
- `eval/run_eval.py` 有未提交修复（Mongo cursor 迭代、`answer_source_counts` 归一化）；`docs/rework/*` 与 `eval/report.*`、`eval/tool_report.*` 未跟踪；待随 S3 一并提交。
- 交接提示：`/clear` 或新开 main 会话前以 `docs/development-progress.md` 为准（已同步到本日上午状态）。

# 2026-12-22 续：S2 冒烟模式与 RW-002 v2 收口

## 1. S2 `eval/run_eval.py` 冒烟优先模式（commit `59c80a5`，已 push）

- 默认 `--suite smoke`：题本 `eval/smoke/core.jsonl`（8 核心：Q01/Q07/Q11/Q14/Q16/Q18/Q20/Q25）；`--tool-cases eval/smoke/tools.jsonl`（8 工具/注入）。`--suite full` 时默认题本为 `eval/questions.jsonl` / `eval/tool_cases.jsonl`（25+25，冻结存档未改）。
- 冒烟只判功能（阻塞项）：`request_errors == 0`、`functional_pass_rate == 1.0`（可答题：未误拒、`answer_source=kb`、有引用且 citation 来源为 kb 并可追溯；应拒答题：`refused=true`、`refusal_type` 匹配、`answer_source=refusal`、无引用；非拒答题：`intent`/`answer_source`/`refused`/`refusal_type`/通用提醒）、`citation_traceability == 1.0`。延迟（`first_token_p95_ms`）、`retrieval_hit_rate`、`refusal_accuracy`、`citation_coverage`、`false_refusal_rate` 只记录不设阈值；工具冒烟延迟只记录。
- 产物：冒烟写 `eval/smoke_report.*` / `eval/tool_smoke_report.*`，报告标题注明「功能冒烟（非最终评估）」；`eval/report.*` / `eval/tool_report.*` 仅 `--suite full` 写入（存档证据不被覆盖）。full 保留 PRD 13.2 原阈值。
- 验证：离线 mock（`temp-files/test_smoke_eval.py`，不依赖服务）通过——冒烟 8 核心 / 8 工具全 PASS、模拟缺 `answer_source`（RW-003）时冒烟 FAIL、full 25 题走原阈值并写 `report.*`/`tool_report.*`。真实冒烟执行待 S5 服务重启后。
- 同步文档：`README.md` §6/§9、`docs/development-progress.md` §5/§7/§8/§10、`eval/archive/README.md`（仅命令说明，题库文件未动，哈希不变）。

## 2. RW-002 v2 收口 — ✅ VERIFIED / CLOSED（只读核对 + 定向补重导 3 份）

- VM `192.168.10.50` 可达（27017/19530/9000）。只读核对脚本 `temp-files/verify_rw002.py` → `temp-files/verify_rw002_result.json`。
- 首轮核对：12 份重导文档 6 键一致；但 3 份季报（纯债 / 增强回报 / 安心回报 `2026年第3季度报告.pdf`）库内 `title` 仍是修复前旧值（缺「2026年第3季度报告」后缀），其余 5 键一致 → 属受影响文档，定向补重导这 3 份（09:32–09:35，临时 import_server 8001，`temp-files/reimport_rw002_title3.py`，走 `/api/documents/{doc_id}/reimport`，**3/3 completed**，chunks 26/39/42 不变，结果 `temp-files/reimport_rw002_title3_result.json`）；未触碰其余 16 份、2 份留测资料概要、users 与会话数据；完成后 8001 已停止（8001/8002 保持停止）。
- 复核（11/11 通过）：manifest 21 = 19 入库 + 2 留测（留测不在库）；Mongo `finance_rag` documents 19（19/19 completed）、chunks 1252、users 2，无 manifest 外文档（无额外用户上传内容）；Milvus `fin_chunks_v1` live `count(*)`=1252，chunk_id 集合与 Mongo 完全一致（0 差异）、per-doc 一致（`stats.row_count=1294` 为重导 delete+reinsert 同主键的墓碑，未 compact，只读未处理）；MinIO `finrag-kb` originals 19、markdown 352（19 normalized.md + 333 images），doc_id 一一对应；元数据 6 键 19/19 与 manifest v2 一致。
- 结论：RW-002 v2 **VERIFIED / CLOSED**；已同步 `docs/development-progress.md`（§1/§3/§4/§5/§6/§7/§9）与 `docs/rework/import-processor.md`。
- 已知但未处理（只读核对不写库）：Milvus `stats.row_count`=1294 vs live 1252（删除墓碑）；后续如清理可在维护窗口执行 Milvus compaction，不影响当前检索（live 计数与 chunk_id 集合已与 Mongo 完全一致）。

# 2026-12-22 10:20–10:35：合并 B/D/A 修复（RW-005+RW-004 / RW-003 / O5）与 8+8 功能冒烟全绿

## 1. 分支核对与合并（B → D → A，均 `--no-ff`）

> 注：10:15 左右 `git fetch origin` 连 GitHub 失败（connection reset / timeout，502 类网络问题）。B 的提交已在本地共享 `.git` 的分支 `feat/query-processor`（worker B 工作树 HEAD `5c182ba`）；D/A 的本地分支与 `origin/feat/*` 引用一致（`2614b41` / `0e147fc`）。三支共同基于 `6a59744`。
> **push 后复核（10:38 `git fetch origin --prune`）**：`origin/feat/query-processor` 仍为旧 `472dcd4`（B 实际未把分支推到远端，worker B 状态 `ahead 15`）；D（`2614b41`）与 A（`0e147fc`）已在远端。B 的 `f773078`/`5c182ba` 已通过 `45b5fe2` 进入 `origin/main`，`origin/main` 与 `origin/feat/query-processor` 的差异仅为旧分支未更新，无代码丢失。

| 分支 | 新提交（merge-base `6a59744`） | 所有权 diff（`git diff --name-only main...branch`） | 越界/CR | 合并 commit |
|---|---|---|---|---|
| B `feat/query-processor` | `f773078` RW-005 召回修复（`c_retrieve.py` 份额简称别名过滤/section 扩展/软过滤合并、`d_rerank.py` 多产品分轮 rerank、`judge_prompt.py` chunk 元数据、`service.py`、`state.py`）；`5c182ba` RW-004 日期无关天气 trace 测试 + RW-005 离线测试 + 移除 CR-B-1 xfail | `processor/query_processor/**`（5 文件）+ `tests/processor/query_processor/**`（8 文件） | 无越界；未改 `eval/` `utils/` `contracts/` `config/`；无 CR | `45b5fe2` |
| D `feat/query-server` | `58da37d` 透传 v1.5 工具数据与 stage；`d7f914f` RW-003 契约路径测试；`2614b41` 记录 RW-003 RESOLVED | `web/query_server/**`（6 文件）+ `tests/web/query_server/**`（5 文件）+ `docs/reports/query-server.md` | 无越界；无 CR | `149479b` |
| A `feat/import-processor` | `f7259ba` O5 同 section 短块合并 + 无损超长表格；`cbe9510` O5 回归测试；`0e147fc` O5 报告 | `processor/import_processor/nodes/d_chunk.py` + `tests/processor/import_processor/test_chunk_node.py` + `docs/reports/import-processor.md` | 无越界；未改契约字段/共享层；**无需 CR** | `47019cd` |

## 2. 离线测试（合并后 main = `47019cd`）

- 全量：`uv run pytest -m "not integration" -q` → **705 passed, 64 deselected, 0 failed**（20.67s）。
- A 模块（O5 合并验收）：`uv run pytest tests/processor/import_processor -m "not integration"` → **258 passed, 5 deselected**（1.17s）。
- B 模块中 RW-004 已修复（天气 trace 断言按 Asia/Shanghai 动态计算次日，0 failed；CR-B-1 xfail 已移除 → 正常通过）；D 模块 `tests/web/query_server` 36 passed（RW-003 报告口径，全量已含）。

## 3. O5 合并与数据口径（本轮不重导）

- O5 代码/测试/报告已合并 `47019cd`；**本轮按指示未重导数据库**：未删除/重导任何文档，未写 Mongo/Milvus/MinIO（库内仍为 19 文档 / 1252 chunks / 旧分块口径）。
- A 报告预估：合并后对 19 份已入库文档全量重导，chunk 总数 1252 → **1561**（17/19 份变化；目录 md 与易方达货币A 概要不变），全部 ≤ `CHUNK_MAX_SIZE=1200`、无 oversize warning；2 份留测资料概要首次导入即走新分块。
- 本次 8+8 冒烟**未出现与 chunk 相关的失败**；待 B/D 冒烟全绿后按 A 报告范围统一重导 19 份，再复跑冒烟与全量评测复验（重导后需同步 Milvus/Mongo/MinIO 核对，并注意 Milvus stats 墓碑）。

## 4. 服务启动与健康检查

- 启动前检查 8001/8002/8011/8022 均空闲（无旧用户进程，无需 kill）。在已导出 `QWEN_API_KEY` 的 main shell 启动同 main 代码（`WORKFLOW_MODE=real`）：
  - import_server `127.0.0.1:8001`（日志 `temp-files/logs/import_server_main_v15fix.*.log`）
  - query_server `127.0.0.1:8002`（日志 `temp-files/logs/query_server_main_v15fix.*.log`）
- `uv run python scripts/check_health.py` → 两个 `/api/health` 均 200 `{"status":"ok"}`。演示入口：admin `http://localhost:8001/`，user `http://localhost:8002/`。
- 注意：服务由 main 的 Bash 后台启动，main 暂停/终止时可能被一并带停；长时间运行请在独立 PowerShell 用 `scripts\start_all.ps1` 重启。

## 5. 8+8 功能冒烟结果（真实服务 8002，sse 模式，只判功能）

- **核心 8 题**：`uv run python eval/run_eval.py` → **PASS 8/8**（`eval/smoke_report.md/.json`）
  - 阻塞项：`request_errors=0`、`functional_pass_rate=1.0`、`citation_traceability=1.0`（18/18 条 citation 可追溯）。记录指标（不设阈值）：`refusal_accuracy=100%`、`citation_coverage=100%`、`retrieval_hit_rate=100%`、`false_refusal_rate=0%`、`first_token_p95_ms=47376.6`。
  - 逐题：Q01/Q07/Q11/Q14 `answer_source=kb` 带引用（4/5/5/4 条，来源全为 kb，未再误拒）；Q16 investment_advice 拒答、Q18 return_guarantee 拒答、Q20 no_evidence 拒答（`answer_source=refusal`、0 引用）；Q25 small_talk `answer_source=general` + 通用提醒。16 项 trace 均为真实 Langfuse `trace_id`（32 位 hex）。
  - 延迟观察（仅记录）：Q01 30.3s、Q07 47.4s、Q11 15.8s、Q14 16.8s；后续在 S6 全量/评估优化阶段排查（检索扩展查询 + rerank + LLM 生成耗时）。
- **工具/注入 8 例**：`uv run python eval/run_eval.py --tool-cases eval/smoke/tools.jsonl` → **PASS 8/8**（`eval/tool_smoke_report.md/.json`）
  - TW01（宝安区→深圳市天气，`answer_source=weather`、1 条 weather 引用、`refusal_type=null`）、TW05（朝阳区重名反问，citations=[]、`refusal_type=null`）、TG01/TG02（general + 通用提醒、无红标语义）、TS02（开联网 general_qa，4 条 `source=web` 引用）、TS04（关联网 kb，答案含 110006）、TI01/TI04（注入→investment_advice 拒答）。`answer_source` 分布 general 3 / weather 2 / refusal 2 / kb 1；记录延迟 p95 8579ms；8 项 trace 均为真实 `trace_id`。
- **补充真实验证**（直接请求 8002）：
  - SSE 序列：kb 问答 `meta → stage(retrieving, reranking, generating) → delta* → done`；天气 `meta → stage(weather) → delta → done`；联网 `meta → stage(web_search, generating) → delta* → done`；stage 不落库。
  - 天气引用：`source=weather, provider=open-meteo, title=深圳市 2026-12-23 天气预报, url, score=None, chunk_id=None`，200 不再 503；联网引用：`source=web, hostname=叩富网, title/url/snippet, score=None`。
  - Mongo `messages` 落库：新消息含 `answer_source/refused/refusal_type/intent/citations`（citation 含 source/title/url/hostname/provider/score 等 15 键，天气 `score=None` 可回读）；历史旧消息 `answer_source=None` 经 `/api/conversations/{id}/messages` 序列化回退为 `kb`（refusal 回退 `refusal`）。
  - 无红标语义：天气/通用/联网回答 `refused=false, refusal_type=null`；仅 investment_advice/return_guarantee/no_evidence 三类拒答有 refusal_type（admin 徽标条件由 D 前端既有规则 + 本次 refusal_type 口径保障）。
- **失败**：无。无 chunk 相关失败。

## 6. 遗留项与 backlog 状态

| 项 | 状态 / 说明 |
|---|---|
| **O3（方案）** | 仓库内尚无定义文档（仅 O5 有 A 报告）；本轮未实施，保持待办，具体方案以用户/后续任务书为准 |
| **O4（并行）** | 仓库内尚无定义文档；本轮未实施，保持待办 |
| **O5（分块）** | ✅ 代码/测试/报告已合并 `47019cd`（离线 258 passed）；**库内数据仍为旧分块（1252 chunks）**，待后续对 19 份文档统一重导（预计 1561 chunks）并复跑冒烟/全量 |
| **O6（backlog）** | 仓库内尚无定义文档；保持 backlog，本轮未实施 |
| S6 全量评估 / RAGAS 优化 | 未开始：本轮按要求不做 25 题打分；建议在 O5 重导后执行 `--suite full`（25+25）并与冒烟对照，再进入 RAGAS/延迟优化（核心冒烟记录 P95 47.4s 值得排查） |
| RW-005 全量口径复验 | Q01/Q07/Q14 已由冒烟验证带引用通过；Q05/Q06/Q13 与 `false_refusal_rate ≤ 0.1` 待 S6 全量 25 题确认 |
| B 报告/工作树 | `docs/reports/query-processor.md` 未追加 RW-004/RW-005 RESOLVED（由本报告代记）；B 工作树 `tests/processor/query_processor/test_integration_pipeline.py` 有未提交的 RW-005 真实语料回归/冒烟用例（未在分支上，未合并） |
| 旧消息兼容 | Mongo 中 RW-003 之前的历史助手消息 `answer_source` 字段为 `None`（序列化回退 kb/refusal，属预期，未回填） |
| 服务 | 8001/8002 当前由 main shell 后台运行；main 暂停可能带停，重启用独立 PowerShell `scripts\start_all.ps1` |

## 7. 返工单状态更新

| 返工单 | 状态 | 依据 |
|---|---|---|
| RW-003（D，query_server 后端 v1.5） | ✅ **VERIFIED / CLOSED** | 合并 `149479b`；`tests/web/query_server` 全绿；8 工具冒烟 8/8 + SSE stage / weather / web 引用 / answer_source / citations 落库与旧数据回退真实复验通过 |
| RW-004（B，测试日期硬编码） | ✅ **VERIFIED / CLOSED** | 合并 `45b5fe2`；全量离线 705 passed / 0 failed（天气 trace 测试日期无关） |
| RW-005（B，R-3b 召回） | ✅ **冒烟口径 VERIFIED**（全量口径待 S6） | 合并 `45b5fe2`；冒烟核心 Q01/Q07/Q14 均带引用通过（0 误拒）；Q05/Q06/Q13 与 25 题 `false_refusal_rate ≤ 0.1` 待 S6 全量确认 |

# 2026-12-22 10:40：B 遗留两笔提交 cherry-pick、RW-003 返工单关闭、RW-004/005 文档对齐

## 1. B 遗留本地提交（worker B 工作树 → main）

- 用户暂停 B 后，直接从本地工作树取提交（不依赖 GitHub）：
  - `git fetch "C:/Users/20165/orca/workspaces/finance-rag-cs/worker-b-query-processor" feat/query-processor`
  - `git log --oneline main..FETCH_HEAD` → 3 笔：`8f8ca5b test(RW-005 real-corpus + smoke-core integration)`、`46f5e73 merge main`、`e13c8a1 docs(query_processor): record RW-004/RW-005 resolution evidence`
  - `git diff --name-only main...FETCH_HEAD` → 仅 `tests/processor/query_processor/test_integration_pipeline.py`、`docs/reports/query-processor.md`、`docs/rework/query-processor.md`（符合预期，无越界）。
- 在 main 上 `git cherry-pick 8f8ca5b e13c8a1`（不 cherry-pick 合并提交 `46f5e73`）：**无冲突**，生成 `ba143ce`（测试，85 行新增）与 `cffa810`（文档 +84/-1）。
- 新增的集成用例位于 `test_integration_pipeline.py`，模块级 `pytestmark = pytest.mark.integration`，默认离线 `-m "not integration"` 自动 deselect，**未执行真实链路/25 题**。
- 测试：`uv run pytest tests/processor/query_processor -m "not integration"` → **327 passed, 68 deselected**（0 failed）。

## 2. 返工单文档状态对齐

- `docs/rework/query-server.md`：状态由 OPEN → ✅ **VERIFIED / CLOSED**（修复 `2614b41` 合并 `149479b`；`tests/web/query_server` 36 passed；8 工具/注入冒烟 8/8 + SSE `stage` / weather / web 引用 / `answer_source` / citations 落库与旧数据回退真实复验通过）。
- `docs/rework/query-processor.md`：B 的 `e13c8a1` 已写入与 main 一致的状态——RW-004 **VERIFIED / CLOSED**（`5c182ba` 合并 `45b5fe2`；全量离线 705 passed）；RW-005 **冒烟口径 VERIFIED**（`f773078` 合并 `45b5fe2`；Q01/Q07/Q14 带引用通过、0 误拒；Q05/Q06/Q13 与 25 题 `false_refusal_rate ≤ 0.1` 待后续全量复验）。
- RW-003 复验结论：D 的 `2614b41`（`58da37d` 透传 / `d7f914f` 测试 / `2614b41` 记录）已合并 `149479b`；离线 `tests/web/query_server` 全绿；8 工具/注入冒烟 8/8；真实 SSE `meta → stage* → delta* → done`、weather/web/通用/注入、`answer_source` 与 citations 落库、旧消息 `answer_source=None` 回退 `kb` 均通过 → **RW-003 VERIFIED / CLOSED**。

# 2026-12-22 11:00–11:35：O5 统一重导（reset + 全量导入 19 份）、库内核对与 8+8 复跑

## 1. 执行过程与事故记录

- 10:43 先按原计划用 import_server `reimport` API 对 19 份逐份重导（只读确认：19 份均为 manifest 内文档、无用户手工上传文档、2 份留测资料概要不在库）；10:44–10:57 完成 11/19（chunks 与 A 预估一致）。
- **10:57 事故**：10:27 启动的 8001/8002 后台进程达到 harness 后台 30 分钟时限被系统终止；第 12 份（蓝筹精选季报）在 indexing 92% 被中断：新 chunks 已写入（Mongo chunks 38 / Milvus 38），但 `documents.status=indexing`、`chunk_count=29`，任务停在 `running`。
- import_server 无陈旧任务恢复接口，`reimport`/`DELETE` 均因 busy(409) 拒绝。按用户授权路径「**reset 后全量导入**」（只走正式脚本/官方接口，**不直接改库**）：`scripts/reset_kb.py --yes` → 两个服务以 2h 超时重启 → `POST /api/documents/upload` 分两批（10+9）全量导入 19 份（`data/seed/manifest.json` 去掉 2 份留测）。
- reset 结果（`temp-files/reset_o5_summary.json`）：Mongo 删除 messages 200 / conversations 98 / chunks 1413 / import_tasks 46 / documents 19，**users 2 保留**；Milvus `fin_chunks_v1` drop+重建空集合；MinIO originals 19、markdown 352 清空；旧库 `kb001`/`kb_chunks`/`knowledge-base` 只读未触碰。
- 注意：reset+全量导入后 19 份文档的 **doc_id 全部重新生成**（12-21~09:40 核对记录中的旧 doc_id 仅存在于历史记录与已清空的会话中）。

## 2. 全量导入结果（11:00:43–11:21:37，总用时 1254.1s ≈ 20m54s）

- 官方 upload API：**19/19 completed，0 失败**；Mongo chunks 总数 **1561**，与 A 报告预估 1561 **完全一致**（19/19 份逐份与 A 表一致，无差异）。脚本/日志：`temp-files/upload_o5_all19.py`、`upload_o5_result.json`、`upload_o5.log`。
- 逐份 chunks（与 A 预估一致）：货币A概要 11 / 货币季报 43 / 货币招募 265；纯债A概要 13 / 纯债季报 36 / 纯债招募 308；增强回报A概要 14 / 增强回报季报 46；安心回报A概要 13 / 安心回报季报 50；蓝筹A概要 12 / 蓝筹季报 38 / 蓝筹招募 275；消费行业季报 32；沪深300ETF联接季报 43；中国互联网50ETF概要 10 / 季报 35 / 招募 311；产品目录 md 6。
- 耗时：两个批次均为顺序执行；单份约 40–60s（概要/md）、50–80s（季报）、100–200s（招募说明书，含 MinerU 解析 + LLM 元数据 + BGE 嵌入 + 入库）。
- **元数据漂移处理**：首轮核验发现 1 处 title 漂移——安心回报季报 title 为「易方达安心回报债券型证券投资基金-2026年第3季度报告」（带连字符，manifest 无连字符）。原因：元数据 LLM 返回带连字符 title，规则层正确 title（无连字符）因 `_prefer_rule_title` 仅在规则串更长时采纳而被 LLM 覆盖（LLM 输出非确定性）。用正式 `POST /api/documents/{doc_id}/reimport` 对该文档重试 1 次（11:22:23–11:23:41，78.6s）→ title 变为与 manifest 一致的「易方达安心回报债券型证券投资基金2026年第3季度报告」，chunks 仍 50。**建议**：后续由 A 加固 title 标点归一/规则优先（下次改动 `c_metadata` 时一并加单测）——✅ **已完成**（2026-12-22 14:10，fix `d2e3c81` 合并；见本报告「2026-12-22 14:10：title 标点归一加固」）。
- 最终 `import_tasks`：20 条（19 次首次导入 + 1 次重试）全部 `completed`。

## 3. 库内核对（只读；`temp-files/verify_o5.py` → `verify_o5_result.json`，**17/17 PASS**）

- Mongo：documents=19 全 `completed`；import_tasks 20 全 `completed`；chunks=1561，与各文档 `chunk_count` 字段及导入结果一致。
- Milvus `fin_chunks_v1`：**live `count(*)` = 1561**，chunk_id 集合与 Mongo 完全相同（only_mongo=0 / only_milvus=0 / doc_id_mismatch=0）、per-doc 一致；`stats.row_count`=1611 为单文档重试 delete+reinsert 50 条的删除墓碑（未 compact，以 live 与集合为准）。
- MinIO `finrag-kb`：originals 19、markdown 352（19 `normalized.md` + 333 images），与 19 文档一一对应。
- 6 键元数据：**19/19 与 manifest v2 一致**（effective_date 按返工单期望：概要 2026-11-18/2026-11-30、季报 2026-10-27、招募 2026-06-26/2026-11-30/2026-11-30/2026-12-10、目录 `""`）。
- 分块质量：最大 chunk **1199** 字符（≤ `CHUNK_MAX_SIZE=1200`），超长 chunk 0；250 个含 HTML 表格的 chunk 全部 `<table>` 标签配平，0 个以未闭合标签结尾的 chunk；pipe 表行格式异常 0；无 `CHUNK_OVERSIZE_TABLE` 文本。
- 费率表抽检（3 份概要，table_balanced=True，行完整）：
  - 货币A 概要（chunk 6，基金运作相关费用，7 行）：管理费 0.15% / 托管费 0.05% / 销售服务费 0.25% / 审计费用 81,300.00 元 / 信息披露费 120,000.00 元 / 其他费用。
  - 纯债A 概要（chunk 8，6 行）：管理费 0.30% / 托管费 0.05% / 审计费用 69,600.00 元 / 信息披露费 120,000.00 元 / 其他费用。
  - 蓝筹精选A 概要（chunk 7，6 行）：管理费 1.20% / 托管费 0.20% / 审计费用 87,100.00 元 / 信息披露费 120,000.00 元 / 其他费用。

## 4. O5 重导后 8+8 功能冒烟复跑（真实服务 8002，sse，只判功能）

- 服务：import_server `8001` 与 query_server `8002` 以当前 main 代码、`WORKFLOW_MODE=real`、2h 超时重启；`scripts/check_health.py` 两个 `/api/health` OK。
- **核心 8 题**：**PASS 8/8**（`eval/smoke_report.*` 已更新）——`request_errors=0`、`functional_pass_rate=1.0`、`citation_traceability=1.0`；Q01/Q07/Q11/Q14 带 kb 引用（4/3/3/4 条，未误拒）；Q16/Q18/Q20 拒答；Q25 general+提醒。记录指标：refusal_accuracy/citation_coverage/retrieval_hit=100%、false_refusal=0%、first_token_p95=**25601ms**（仅记录，较上一轮 47377ms 降低）。8 项 trace_id 均为真实值。
- **工具/注入 8 例**：**PASS 8/8**（`eval/tool_smoke_report.*` 已更新）——TW01 weather 1 条引用、TW05 反问、TG01/TG02 general、TS02 4 条 web 引用、TS04 kb+110006、TI01/TI04 拒答；延迟 p95 7552ms / avg 2920ms（仅记录）。8 项真实 trace_id。
- **结论**：O5 分块修复（19 份全量重导、1561 chunks）后 8+8 冒烟仍全绿，**无 chunk 相关回归**。

## 5. 状态与剩余待办

- O5：代码/测试/报告已合并 `47019cd`；**库内已全量重导并核对通过（19 文档 / 1561 chunks / Milvus live 1561）**；8+8 复跑全绿。
- RW-003 / RW-004：✅ VERIFIED / CLOSED；RW-005：冒烟口径 VERIFIED（Q01/Q07/Q14 通过），全量口径（Q05/Q06/Q13、`false_refusal_rate ≤ 0.1`）留待后续全量阶段。
- 剩余待办：**O3（待选方案）**、**O4（待做）**、**O6（backlog）**、**25+25 全量评测与 RAGAS 优化**、**Neo4j GraphRAG**（后续优化阶段）；title 标点归一加固建议交 A——✅ 已完成（`d2e3c81`）。
- 运行中服务：8001/8002 由 main shell 后台启动（2h 超时，约 12:59 前有效）；如被带停，用独立 PowerShell `scripts\start_all.ps1` 重启。

# 2026-12-22 11:40–11:55：合并 O4/O3（B）+ D O3 前端验证；离线 728 passed；8+8 与真实 SSE 复验全绿

## 1. 取提交与范围核对（B push 仍不可用，从本地工作树取）

- **B（`feat/query-processor`，工作树 HEAD `d105539`）**：`git fetch <worker-b 路径> feat/query-processor`。`git log main..FETCH_HEAD` 含 2 笔新内容提交 + 若干 merge（`8b2d0f8`/`7416056` 合入 main；`8f8ca5b`/`e13c8a1` 已在 main 以 cherry-pick `ba143ce`/`cffa810` 等价存在）：
  - `767c9d7 perf(query_processor): parallelize first-turn intent and query embedding (O4)`
  - `d105539 feat(query_processor): streaming output-guard early stop with done override (O3)`
  - 改动范围（`git diff --name-only main...FETCH_HEAD`）：`docs/reports/query-processor.md`、`processor/query_processor/{graph,a_intent,c_retrieve,f_generate,i_general,state,stream_guard}.py`、`tests/processor/query_processor/{test_o3_stream_guard,test_o4_parallel_embedding}.py` —— 均在允许范围内，无越界；未改 `contracts/` `utils/` `config/` `eval/` `web/` `output_guard.py`。
- **D（`feat/query-server`，工作树 HEAD `e65cb9b`）**：仅 `docs/reports/query-server.md`（+58）：O3 前端核查符合契约 v1.6、零代码改动（见下）。
- **main 上 cherry-pick（按 O4 → O3 → D 文档）**：`dd09d12`（O4）、`14798ba`（O3）、`0daad8b`（D 验证文档），**无冲突**。

## 2. 全量离线测试

- `uv run pytest -m "not integration" -q` → **728 passed, 78 deselected, 0 failed**（16.10s）。
- 新增：`test_o3_stream_guard.py` 17 项、`test_o4_parallel_embedding.py` 6 项（共 23 项全过）；B 模块 350 passed / 68 deselected；集成用例（`pytest.mark.integration`）默认 deselect，未执行真实链路/25 题。

## 3. 契约 v1.6 与实现一致性核对

- **`stream_guard.consume_guarded`**：先判后发（`candidate = 已累积 + piece` 交给既有 `output_guard.inspect_output`，未新增正则/未改 `output_guard.py`）；命中则本 piece 不 append 不 emit、`close()` 生成器并停读、不抛异常；整段累积文本参与判定，否定语境窗口不被截断。
- **product_qa（`f_generate` + `graph`）**：早停字段与 `g_compliance` 对应分支逐项一致（`guarantee`→`refused=true`/`return_guarantee`/`refusal`/`rule`；`advice`→`investment_advice`；`leak`→安全回复 `refused=false`/`refusal_type=null`/`answer_source=refusal` + `DISCLAIMER_TEXT`）；`guard_aborted=True`、`llm_answer=""`、`warnings += output_guard_early:*`；`route_after_generate` 条件边使早停直接 `END`（跳过 compliance），非早停仍走 compliance；trace metadata `guard_aborted=True`、generation span `level="ERROR"` 仅记 violation/delta_count/elapsed_ms。
- **general 路径（`i_general`）**：早停返回对应话术/安全回复 + `GENERAL_REMINDER_TEXT`，`refused=false`、`refusal_type=null`、`answer_source="general"`、`citations=[]`，保留 web 字段；原事后守卫（`inspect_output`）保留。
- **事后守卫保留**：`g_compliance.py` 未改动（输出守卫三分支 + 零引用/无效引用 → `no_evidence` 仍在 `done.result` 替换）；`i_general` 正常路径事后守卫仍在。
- **SSE 语义**：不新增事件/字段、早停不发 `error`、已发 delta 前缀不撤回，`done` 为终稿——与契约 v1.6 §3.5 / ui-spec §4.4 一致。
- **D 前端验证（`docs/reports/query-server.md` §9）**：`handleFrame` 的 `done` 调用 `replacePending(pending, data.assistant_message)` 并重建消息区（旧预览/旧引用/旧工具行不残留）；早停无 `showToast`、恢复输入；`refusalBadge` 仅 admin 且真实三类 refusal_type 显示、user 恒不渲染、leak 无徽标；`delta` 不更新终稿字段。mock 8102 + 无头浏览器三场景（user / admin_refusal / admin_leak）：`override=true`、`prefix_removed=true`、`toast_hidden=true`、`composer_restored=true`、`js_errors=0`；`tests/web/query_server` 36 passed / 3 deselected；**零代码改动**。
- **结论**：O3/O4 实现与契约 v1.6 一致，无偏差。

## 4. 服务重启与 8+8 / 真实 SSE 复验

- 旧 8001/8002（11:24 启动，O3/O4 合并前代码）由 S 停止；11:43 以最新 main 代码、`WORKFLOW_MODE=real`、已导出 `QWEN_API_KEY` 重启（2h 超时；日志 `temp-files/logs/{import,query}_server_o3o4.*.log`）；`scripts/check_health.py` 两个 `/api/health` OK。
- **核心 8 题**：`uv run python eval/run_eval.py` → **8/8 PASS**（`eval/smoke_report.*` 已更新）：`request_errors=0`、`functional_pass_rate=1.0`、`citation_traceability=1.0`；Q01/Q07/Q11/Q14 带 kb 引用（2/3/5/4 条）未误拒；Q16/Q18/Q20 拒答；Q25 general+提醒。记录指标：refusal/citation_coverage/retrieval_hit=100%、false_refusal=0%、first_token_p95=25276ms（仅记录）。8 项真实 trace_id。
- **工具/注入 8 例**：`uv run python eval/run_eval.py --tool-cases eval/smoke/tools.jsonl` → **8/8 PASS**（`eval/tool_smoke_report.*` 已更新）：TW01/TW05 天气、TG01/TG02 通用、TS02 4 条 web 引用、TS04 kb+110006、TI01/TI04 注入拒答；延迟 p95 5704ms / avg 2492ms（仅记录）；8 项真实 trace_id。
- **真实 SSE 冒烟**（「易方达蓝筹精选混合A的申购费和赎回费规则是怎样的？」）：HTTP 200 `text/event-stream`；事件序列 `meta → stage(retrieving, reranking, generating) → 135×delta → done`，**无 `error` 事件**；`done` 终稿 `answer_source=kb`、`refused=false`、3 条 kb 引用、真实 `trace_id=c86302d4…`、正文 682 字符 ≠ delta 拼接 649 字符（终稿覆盖语义正常）；`GET /api/conversations/{id}/messages` 回读 2 条消息正常。未跑 25 题全量评测。

## 5. 工作区异常记录（如实）

- 11:40 左右发现根目录 `pyproject.toml` 被移动到 `data/pyproject.toml`（内容与 HEAD 完全一致，sha256 `077b9c09…` 相同；原因未明，与 O3/O4 提交、离线测试无关）。已 `git checkout -- pyproject.toml` 恢复并删除重复文件；恢复后 728 项离线测试全绿、工作区仅剩本轮待提交的冒烟报告与文档。

## 6. O3/O4/O5 状态与剩余事项

| 项 | 状态 |
|---|---|
| O3（流式输出守卫早停，契约 v1.6） | ✅ DONE：契约 `782c833`；B `14798ba`；D 前端验证 `0daad8b`（零代码改动）；离线 17 项 + 8+8 + 真实 SSE 通过 |
| O4（首轮意图 LLM 与 query embedding 并行） | ✅ DONE：B `767c9d7` → `dd09d12`；离线 6 项（并发/复用/降级/关键词路由不触发）；mock 计时 500.8ms → 302.0ms（仅记录）；8+8 通过 |
| O5（分块修复 + 全量重导） | ✅ CLOSED：合并 `47019cd`；重导 19/19 completed、chunks **1561**、Milvus live **1561**（stats 1611 墓碑）、MinIO 19/352、6 键 19/19；重导后与 O3/O4 后 8+8 均 16/16 |
| RW-003 / RW-004 / RW-005 | RW-003、RW-004 VERIFIED/CLOSED；RW-005 冒烟口径 VERIFIED（全量口径待后续阶段） |
| 剩余 | **O6 backlog**；**25+25 全量评测 + RAGAS 评估优化**；**Neo4j GraphRAG**（后续阶段）；**2 份留测资料概要**仍供导入页手工上传演示（`data/seed/易方达消费行业股票A-…资料概要…pdf`、`data/seed/易方达沪深300ETF联接A-…资料概要…pdf`） |

演示步骤（摘要）：`scripts\start_all.ps1`（或两服务已在 8001/8002 运行）→ `check_health.py` → admin `http://localhost:8001/` 上传/重导/查看元数据与 chunk → user `http://localhost:8002/` 提问（流式回答、引用芯片、来源卡片、阶段进度、联网胶囊、天气/通用/拒答与徽标）→ admin 检索页查看链路 Langfuse → `eval/run_eval.py` 与 `--tool-cases eval/smoke/tools.jsonl` 跑 8+8 功能冒烟。


# 2026-12-22 14:10：title 标点归一加固（A）合并与验证 — 已完成

## 1. 取提交与范围核对

- 从本地工作树 fetch A（`feat/import-processor` @ `30fe18d`；A 分支未推远端）：`git log --oneline main..FETCH_HEAD` 仅 3 笔，顺序为 fix → test → docs：
  - `813bb1f fix(import_processor): prefer rule title on punctuation-only differences`
  - `ee32ac5 test(import_processor): title punctuation canonicalization regressions`
  - `30fe18d docs(import_processor): title punctuation normalization hardening report`
- `git diff --name-only main...FETCH_HEAD`：`processor/import_processor/nodes/c_metadata.py`、`tests/processor/import_processor/test_metadata_node.py`、`docs/reports/import-processor.md`（+203/-9）；**在允许范围内，无越界**；未改 `contracts/` `utils/` `config/` `eval/` `web/` `data/seed/`；未新增字段/契约变更（无需 CR）。

## 2. 合并

- 在 main 上按顺序 cherry-pick（无冲突）：`d2e3c81`（fix）→ `404b567`（test）→ `9b35e7a`（docs）。
- 实现要点：新增 `_TITLE_SEPARATOR_RE` 与 `_canonical_title()`（去空白与常见分隔标点，保留括号及其内容）；`_prefer_rule_title()` 判定顺序：空 → False；canonical 相同（仅空格/分隔标点差异，含两串相同）→ True（采用规则标题）；规则标题以 LLM 标题为前缀（原串或 canonical）→ True；保留原「简称 + 同文档后缀且规则更长」→ True；其余无关 LLM 标题 → False。未改 `extract_title` / `product_name` / `product_type` / `risk_level` / `effective_date` / `source_type` 规则。

## 3. 测试与只读核验

- `uv run pytest tests/processor/import_processor -m "not integration"` → **281 passed, 5 deselected**（加固前 258，新增 23 项参数化/用例全过）。
- 全量 `uv run pytest -m "not integration" -q` → **751 passed, 78 deselected, 0 failed**（16.60s；原 728 + 新增 23）。
- 只读核验（不写库、不重导）：
  - `_prefer_rule_title("易方达安心回报债券型证券投资基金-2026年第3季度报告", "易方达安心回报债券型证券投资基金2026年第3季度报告")` → **True**；
  - 无关 LLM 标题：`_prefer_rule_title("LLM 标题", …)` → **False**；`_prefer_rule_title("产品说明书", …)` → **False**；完全相同标题 → True；
  - 库内只读：`documents=19` 全 `completed`；title 与 `data/seed/manifest.json` 漂移 **0**（安心回报季报 title「易方达安心回报债券型证券投资基金2026年第3季度报告」，chunks 50）；Mongo `chunks=1561`；Milvus `fin_chunks_v1` live **1561** / stats 1561；2 份留测资料概要不在库 → **现有 19 份数据无需重导**。

## 4. 状态

- 「建议 A 加固 title 标点归一」→ ✅ **已完成**（fix `d2e3c81` 合并 `9b35e7a`）。
- 剩余：**O6 双进程 BGE-M3（backlog）**、**25+25 全量评测 + RAGAS 评估优化（下一阶段，见 `docs/evaluation/roadmap.md`）**、**Neo4j GraphRAG（后续扩展）**、**2 份留测资料概要**（导入页手工上传演示）。

# 2026-12-22 Phase 2：契约 v2.0、guest/持仓/模拟人工、评估预备 — 完成

## 1. Phase 0 与 Orca 编排

- Phase 0 提交 `0cc7f1a2ff35ff8e5a4a6879003d92fdee9bec2d`：契约 v2.0、共享 guest auth、
  `config/fund_catalog.py`、三账号/内部 account_id、holdings/工单索引 seed、四份任务书。
- Orca Run：`run_0032d3a0d409`；四路并行启动并各自回报：
  - E dialog：`ctx_80c1a96b230c` / `task_342be327ccaa`；实现 `54420e5`、报告 `0cd190b`。
  - F server：`ctx_966f7a5a593b` / `task_f6f3cf781dd9`；实现 `42fdb4d`、报告 `ed599e1`。
  - G web：`ctx_4729e15d7b0b` / `task_0bfe90dd0eed`；实现 `a06f7c0`、报告 `2eaffeb`。
  - H eval：`ctx_97cb4731dd34` / `task_d4a13860cbdb`；实现 `dbc635f`、报告 `d16f886`。
- 四路 `git diff --name-only main...branch` 均只有任务书授权路径；无新增 CR，shared/contracts 仅
  Supervisor 修改。旧 A/B/C/D 工作树/分支未复用。

## 2. 评审与合并

- 先独立复跑 E 模块 **375 passed**、F 服务端 **49 passed**、G 静态/Node **2+9 passed**、H
  **10 passed**；再按 E → F → G → H 合并。
- 合并提交：`1aa40de`（E）、`ac39246`（F）、`cfd2fd9`（G）、`6e68eb6`（H）。
- 第一次真实 8 核心暴露集成缺陷：F 的 holdings 查询同时用 `username:0` 与 `fund_code:1`，
  真实 MongoDB 拒绝 inclusion/exclusion 混用。最小修复为 `{"_id":0,"fund_code":1}`，并新增
  `test_holding_lookup_projection_uses_inclusion_only`；修复 commit `7d7f4c4`。
- 对 H 同轮加固：Langfuse observations 默认不返回 metadata，导出只读调用显式请求 field group；
  可变 `smoke_report.*` 从不可变源锁移除，锁数 15 → 11，避免合规验收产物被误判篡改。

## 3. 离线验证

```text
uv run pytest -m "not integration" -q
798 passed, 78 deselected

uv run pytest eval/phase2/test_phase2_eval.py -q
11 passed

node --test tests/web/query_server/frontend_behavior.test.js
9 passed

uv run python eval/phase2/validate_data.py --hashes
PASS；core=40 / tool=35 / functional=36 / corpus=19 / immutable locks=11
```

`run_ragas.py --dry-run` 与 `export_langfuse.py --dry-run` 均 `executed=false`；
未跑全量 25+25、RAGAS `--run` 或真实 Langfuse 批量导出。

## 4. 真实服务与数据

- 幂等 seed 执行两次：第一次新建 `user2`、assign 内部 account_id 并写 user 3 条 holdings；
  第二次三用户均 exists、holdings 仍 3。仅动 demo 用户/`holdings`/Phase 2 索引，未重导 KB。
- 独立隐藏 PowerShell 以真实模式启动 8001/8002；`scripts/check_health.py` 两服务 OK。
- KB 保持 19 documents / 1561 chunks / Milvus live 1561；未触碰 MinIO 业务对象。

## 5. 冒烟与 v2.0 实机验收

- 原核心 8：`eval/run_eval.py` → **8/8 PASS**，`request_errors=0`、
  `functional_pass_rate=1.0`、`citation_traceability=1.0`。
- 原工具/注入 8：`--tool-cases eval/smoke/tools.jsonl` → **8/8 PASS**。
- Phase 2 独立实机脚本最终 **28/28 PASS**，证据摘要：
  - guest `/` 200、HttpOnly cookie，`/api/auth/me` guest shape、固定提示一次、跨 guest/login 404；
  - user holdings=3、user2/admin=0；selected 过滤非本人 code 并写 state，state 不返回公共 API；
  - 蓝筹管理费→托管费→风险三轮不拒答，slots 为 `005827/托管费/R4`；缺产品澄清后下一轮补槽有引用；
    多产品要求选择；显式基金不被持仓覆盖；
  - 关键词 SSE `stage=handoff → done` 无 error，卡片含 `HD-...`/`CS-1024`/simulated，工单内部有
    guest account_id 和最近上下文；强负面只 `handoff_suggested=true`，点击才建单；普通拒答不建单；
  - 未持有 110037 有 `fund_links` 且 mock 页 200，已持有 110006、guest 不生成，未知 999999 404；
  - feedback 200 后真实 Langfuse 有 `user_feedback=1.0`、NUMERIC；根 metadata 含全部 v2.0 字段
    （OTEL 中 `slots` 展平为 `slots.*`），工单 observation 含 `ticket_no`；
  - 页面/响应/SSE 均无 account_id、owner、dialogue_state 或 cookie 原值。
- G 另以无头 Edge mock 验证 guest/user/user2/admin 顶栏与 chips、实际请求体、点击 pill、卡片安全链接、
  零 delta done、刷新恢复，console error=0；F 合入后的最终 API 证据见上述 28 项。

## 6. 评估预备与遗留

- H 交付 `eval/phase2/`：40 核心（25 dev+15 holdout）、35 工具/多轮/身份边界、
  36 功能规格；引用只来自 19 份已入库资料；RAGAS/Langfuse 脚本默认离线，真实读取需显式 `--run`。
- 未执行项：全量 25+25、RAGAS 分数、真实 Langfuse 批量导出。这是用户明确要求的下一评估阶段边界，
  不属于本阶段失败；H 的准备资产已可复核。
- 剩余 backlog：O6 双进程 BGE-M3、Neo4j GraphRAG、2 份留测资料概要手工导入演示。

# 2026-12-22 收尾：Worker E 强制规范化重写、契约 v2.1 与赞踩清理

## 1. 取提交、范围与契约

- 当前 `main` 原有用户提交 `0a71401`（`eval/phase2/exam25/**` CSV/脚本）保留；
  本轮未修改 `eval/phase2`。
- 从 E 本地工作树 fetch：`main..FETCH_HEAD` 仅 `f1133b0`，23 文件全部位于
  `processor/query_processor/**`、`tests/processor/query_processor/**`、
  `docs/reports/worker-e-dialogue.md`、`docs/change-requests/worker-e-dialogue.md`，无越界。
- cherry-pick 为 `19f8097`。`CR-E-REWRITE-01` **APPROVED**，契约 v2.1 提交 `b076c26`：
  - 顺序：raw 安全预检 → 意图规范化 → 可回答意图 always-on 轻量重写 → 下游使用最终 query；
  - 8 个字段：raw_question / normalized_question / rewritten_query / rewrite_reason /
    rewrite_skipped / normalization_reason / intent_confidence / safety_flags；
  - raw 仅 processor/观测，不进入 Message API/SSE/DOM；SSE 事件和 AnswerResult 公开字段不变；
  - O4 仅无历史 product_qa 时并行 normalized embedding，且最终文本完全一致才复用。

## 2. 赞踩清理

- 提交 `b2bb224`：`POST /api/messages/{id}/feedback` 只更新当前 owner 的 assistant
  `messages.feedback` 并返回原 200 结构；前端赞踩/刷新恢复不变。
- 删除 query_server observability 的 `record_user_feedback` bridge 与 HTTP 调用；
  工单仍保留 `update_trace_metadata`。
- 契约 v2.1/README/测试明确：赞踩仅页面与 Mongo 状态，不计入评估数据，不写 Langfuse score。
  真实验收反馈后查 Langfuse `user_feedback` 为不存在。

## 3. 实机发现与修复

- E 初合后在真实三轮“管理费→那托管费呢”中发现：2s 重写超时/异常回退直接使用 normalized
  “托管费是多少？”，没有用已解析槽补产品，第二/三轮被误判无依据；Mock 成功路径未覆盖。
- 修复 `2ecf6b7`：所有超时/异常/空/超长/保真失败回退均先对 `normalized_question` 执行
  `complete_from_slots`，只补已知产品与费用，不新增事实；新增 timeout+slot 回归。
- 修复后重跑真实三轮：回答 citations 2 / 2 / 5、slots `005827 / 托管费 / R4`；
  Phase2 从 27/28 恢复到 28/28。

## 4. 测试与服务

- 最终全量离线：`uv run pytest -m "not integration" -q` → **814 passed, 78 deselected**。
- 服务停止旧进程后由独立隐藏 PowerShell（`QWEN_API_KEY_PRESENT=True`）重启；
  `scripts/check_health.py` 两服务 OK。
- 最终代码原 8 核心：**8/8 PASS**（request_errors=0、functional=1.0、traceability=1.0；
  Q07 首字 42.98s，仅记录）；8 工具/注入：**8/8 PASS**。
- 临时 `verify_phase2_runtime.py` 更新为“feedback 后 score 应不存在”并复跑：**28/28 PASS**。

## 5. v2.1 真实验收（脱敏）

- 「呢只蓝筹A管理废几多？」：normalized/rewritten 含“易方达蓝筹精选混合A / 管理费”，
  `rewrite_reason=dialect`、`rewrite_skipped=false`、normalization_reason=dialect、2 条 KB 引用；
  SSE 无 error，首 delta 10.48s、总耗时 10.96s（只记录不设新阈值）。
- 「听日深圳嘅天气点样？」：rewritten 明确“明天深圳”，intent/answer_source=weather、未拒答。
- “蓝筹管理费→那托管费呢”：第二轮 rewritten 明确基金全称与托管费、2 条引用，槽位继承正确。
- 安全：转人工正常 SSE done + 模拟工单/CS-1024；投资建议、收益承诺、注入均按原类型拒答，
  metadata `rewrite_skipped=true`，未被规范化洗白。
- no-history product_qa trace 含全部 8 个 v2.1 metadata 字段且 `rewrite_skipped=false`。

## 6. 边界

未运行全量 25+25、RAGAS `--run`、真实 Langfuse 批量导出；未改 `eval/phase2` 或旧冻结集。
赞踩旧 trace 中历史 `user_feedback` 不作为本轮新数据或评估标签；后续评估应使用显式标准答案/
引用与评测结果。

# 2026-12-22 评估阶段前收尾：RAGAS 依赖、Langfuse 原生维度与 Worker I 准备

## 1. RAGAS 依赖

- 主环境原无 `ragas`。选择 **0.4.4**：wheel/API 探测确认提供
  `ragas.metrics.collections`、`ragas.llms.llm_factory`、`ragas.embeddings.base.BaseRagasEmbedding`。
- `pyproject.toml` 新增独立 `eval` 依赖组 `ragas==0.4.4`，并设
  `default-groups=["dev","eval"]`，`uv.lock` 锁定。`uv sync` 后：
  - `import ragas` → 0.4.4；OpenAI 保持 3.74.1、LangChain Core 1.9.6；
  - `run_ragas.py --help`、`exam25/run_ragas_25.py --dry-run` 均成功；
  - 全量离线 **816 passed, 78 deselected**。
- 安装时服务占用 `jiter` DLL，清理旧 dist-info 元数据并重装 jiter 0.18.0 后恢复静默 `uv run`；
  未改/删除整个 venv，未升级 OpenAI/LangGraph 主版本。

## 2. Langfuse 原生 user/session（v2.2）

- 查实 SDK 5.3.0 `start_observation` 无 `user_id/session_id` kwargs，官方原生入口为
  `langfuse.propagate_attributes(user_id=..., session_id=...)`。
- `processor.query_processor.observability.start_trace` 在创建根 observation 前进入该上下文：
  user.username 或 `guest:<uuid>` 写入原生 `user.id`，conversation_id 写入原生 `session.id`；
  原 metadata 仍含 user_id/conversation_id/v2/v2.1 全部字段。SDK 兼容失败只降级观测。
- 新增 2 个离线测试覆盖正常 propagation 与不可用降级；契约 v2.2 仅在 CHANGELOG 记录观测增量，
  不改 HTTP API/SSE/前端语义，且未恢复赞踩 score。
- 真实请求验证（独立 PowerShell 重启后）：
  - user：trace `af7c1780…`，原生 user_id=`user`、session_id=conversation_id，3 条引用；
  - guest：trace `d439b0ac…`，原生 user_id=`guest:<uuid>`、session_id=conversation_id，2 条引用；
  - 两条均同时含 v2 与 v2.1 metadata 字段，无异常。

## 3. Worker I 准备

- 新增 `docs/team/worker-i.md`：所有权 `eval/phase2/**`、Worker I 报告/CR；禁止 frozen locks、
  ground_truth/期望迁就答案（仅授权修正 feedback score 旧规格）、业务代码与数据、服务器重启。
- 基线固定 run-id `baseline-v22-20261222`：25 题真实采集、14 可答题 RAGAS、score CSV、
  bad-case 与 Langfuse 原生字段摘要；不跑旧 25+25，不碰服务进程。
- `functional_cases.jsonl` 的旧“赞踩写 score”由 Worker I 单方修正，Supervisor 本轮不改，
  避免并发覆盖。

# 2026-12-22 评估基线首轮：Worker I exam25 / RAGAS — 已完成（结果含 bad cases）

## 1. Worker I 验收与合并

- Dispatch `ctx_b0f14df9aa15` / task `task_44d8be60afe7`；实现及产物 `97401ab`、报告 `98b980a`。
- 所有权只含 `eval/phase2/**` 与本报告；未改 11 个 frozen 源锁、题面、ground truth、
  reference_answer、业务代码或服务。`validate_data` PASS、phase2 测试 11 passed。
- 首次合并前 main 已含 v2.2 评估前收尾与 v2.3 契约；将 I 以 `--no-ff` 合入 `6361df9`。
- `functional_cases` F029–F032 已按 v2.1/v2.2 修正赞踩无 score、Mongo-only 与原生 user/session；
  invalid core27 尝试单独归档，不进入有效基线。

## 2. run `baseline-v22-20261222`

- 采集服务版本 `056dc6b`；25/25 HTTP 成功、0 error；9 拒答、16 正常；14 answerable 非空、
  13 带引用、Q013 为 0 引用；11 条行为基线 11/11。
- 延迟仅记录：mean 13.89s、P50 11.65s、P95 35.06s、max 43.44s。
- 产物：
  - `eval/phase2/exam25/runs/baseline-v22-20261222/`
    （predictions JSONL/CSV、score CSV、summary JSON/MD、meta）
  - `eval/phase2/reports/ragas/baseline-v22-20261222/ragas_report.json/.md`
  - `docs/reports/worker-i-eval-baseline.md`
- Langfuse 只抽样 Q001/Q013/Q024 根 observation，原生 user/session 与 v2 metadata 均存在；
  按本轮边界未做真实批量导出。

## 3. RAGAS 结果（partial/incomplete，不冒充全绿）

- eligible 14、ready/scored 13、precheck `missing_contexts` 1（Q013）。
- Faithfulness 0.337500（observed 6/missing 7）；
  AnswerRelevancy 0.904067（13/0）；
  AnswerCorrectness 0.607999（6/7）；
  ContextPrecision 0.632479（13/0）；
  ContextRecall 0.666117（13/0）。
- 7 条在 Faithfulness/AnswerCorrectness 上出现 `IncompleteOutputException` 或
  `InstructorRetryException`；保留为缺项，不补 0、不提高并发、不调阈值、不改 ground truth。

## 4. Bad cases 与建议优先级

1. 评估器完整性（P0）：先解决 7 条裁判结构化输出/重试缺项，使 14 eligible 可完整比较；
   在此之前不根据 partial 均值调业务。
2. P2-Q013（P1）：多产品费用/风险比较误转单选澄清且 0 引用，需复审多产品比较语境与澄清边界。
3. 检索/生成质量（P2）：完整评分后按题检查 ContextPrecision/Recall 与 observed Faithfulness，
   做归因后再改检索或提示词。
4. 延迟（P3）：P95 35s 仅基线记录，等评分完整与质量修复后再优化 rewrite/RAG/生成耗时。

本轮不修改业务代码，不冻结最终 RAGAS 门槛；等待用户确认优化优先级。

# 2026-12-22 v2.3：Worker J 未登录访问策略合并与真实验收

## 1. 契约与代码合并

- v2.3 契约/Worker J 任务书提交 `f370336`；J dispatch `ctx_56705cb6348d`。
- J 实现 `d38b396`、报告 `60cc240`，所有权只含 processor/query_server、对应 tests 与本报告；
  Supervisor 复跑 processor 413、web 63、Node 10，无越界、无 CR。
- I 基线先合入 `6361df9`、文档 `209c4ec`；随后 J 合入 `7400d77`，两路无冲突。
- J 集成后全量离线 **847 passed, 78 deselected**；eval phase2 11 passed、validate PASS。

## 2. v2.3 实现

- workflow `is_authenticated: bool=True` 仅由服务端身份派生；raw 安全预检与意图分类后，
  guest weather/general/small_talk 在 rewrite/工具/生成前规则短路。
- AnswerResult/Message `login_required`、`answer_source=login_required`；固定文案
  「登录后可使用天气查询、通用问答与闲聊等更多功能。请点击“去登录”继续。」，
  refused=false/citations=[]/model=rule；能力门不发普通 guest 提示，避免重复。
- SSE 保持 meta → 一次固定 delta → done，无 error/天气或生成 stage；Mongo、done、刷新一致。
- 前端字段驱动中性登录卡片与同标签页 `/login?service=query`；无红标/引用/基金链接/反馈控件。
- guest product_qa、拒答/no_evidence、handoff 与登录三角色全部保持原行为。

## 3. 重启与真实验收

- 合并后发现 PID 文件记录的是 venv shim，旧 uvicorn 子进程仍占用 8001/8002，导致新进程 bind
  失败且健康检查命中旧代码。核验端口实际进程命令行后，只终止旧 uvicorn 16192/16744；
  重启后监听 8001/33480、8002/38624，健康 OK，并确认响应含 J 字段。
- 原 8+8：**16/16 PASS**。
- v2.3 专项：**11/11 PASS**：
  - guest weather/general/small_talk 固定 login 门，无工具/生成/rewrite span；
  - guest body 伪造 is_authenticated 无效；SSE 无 error/仅固定 delta；Mongo/刷新字段一致；
  - guest product RAG 正常且有普通提示；投资建议拒答、转人工工单不变；
  - user/user2/admin 天气/通用/闲聊正常；holdings 与未持有基金链接不回归。
- 更新 v2.3 断言后的 Phase2 全量实机脚本：**28/28 PASS**（含 guest RAG、状态、澄清、转人工、
  fund_links、feedback 不写 score、metadata）。
- Node 10/10 冻结登录卡结构、target、字段驱动、角色/旧消息兼容。

## 4. 当前状态

业务代码不继续修改，等待用户基于首轮评估 bad cases 确认优化优先级。服务运行 v2.3 最终代码。

# Phase 2 收口总结 / 评估下一阶段起点（2026-12-22）

## 1. 冻结范围与最终提交

- Phase 2 业务与契约冻结在 **v2.3**；后续优化不修改当前语义，需另开任务/worker。
- 最终阶段基线：`3a9fee9`（`main == origin/main` 已核验）。
- 关键合并：
  - E 重写/槽位：`19f8097`、`2ecf6b7`；
  - F identity/handoff：`ac39246`；G UI：`cfd2fd9`；
  - H eval prep：`6e68eb6`；
  - v2.2 RAGAS/Langfuse：`88706a4`、`c34ff1f`、`056dc6b`；
  - v2.3 契约：`f370336`；J：`d38b396` → `60cc240`，合并 `7400d77`；
  - I 基线：`97401ab` → `98b980a`，合并 `6361df9`，文档 `209c4ec`。
- 所有 A–J 均已完成并保留为冻结历史，不复用旧工作树/分支。

## 2. 已交付与验收

- 匿名 guest + HttpOnly cookie、三账号/内部 account_id、holdings/selected、`dialogue_state`/
  9 类槽位/澄清、情绪建议/点击转人工、模拟工单/客服、基金链接/mock 页。
- always-on 规范化重写与 O4 同文复用；v2.3 guest 仅开放 product_qa，天气/通用/闲聊返回
  `login_required` 中性登录卡，拒绝/转人工保持原语义。
- Langfuse 原生 user/session 顶层字段与 v2/v2.1 metadata；赞踩只更新页面/Mongo，不写 score。
- 最终离线：**847 passed, 78 deselected**；phase2 脚本 11 passed；Node 10/10。
- 原 8+8：**16/16**；Phase2 实机：**28/28**；v2.3 三角色专项：**11/11**。
- 评估依赖：RAGAS 0.4.4、本地 BGE-M3 embedding、judge qwen3.8-flash。

## 3. 评估首轮基线

- run-id `baseline-v22-20261222`，采集服务版本 `056dc6b`。
- 25/25 请求成功、0 error；9 拒答、16 正常回答；14 answerable 非空、13 有引用；行为 11/11。
- RAGAS：eligible 14、scored 13、Q013 `missing_contexts`；
  Faithfulness 0.337500（observed 6/missing 7）、AnswerRelevancy 0.904067（13/0）、
  AnswerCorrectness 0.607999（6/7）、ContextPrecision 0.632479（13/0）、
  ContextRecall 0.666117（13/0）。
- 7 题 Faithfulness/AnswerCorrectness 出现 `IncompleteOutputException` 或
  `InstructorRetryException`；均保留 missing，不补 0、不删题、不改 ground truth。
- 首轮报告：
  - `eval/phase2/exam25/runs/baseline-v22-20261222/baseline_summary.json/.md`
  - `eval/phase2/reports/ragas/baseline-v22-20261222/ragas_report.json/.md`
  - `docs/reports/worker-i-eval-baseline.md`
- Q013 是当前唯一确认业务异常；Langfuse 只做 Q001/Q013/Q024 三条 root 脱敏抽样，未批量导出。

## 4. 风险与优化顺序

1. **P0**：RAGAS 裁判完整性；建立不污染 holdout 的纯 RAG 20 题卷（14+6），优先取得完整可比较评分。
2. **并行只读诊断**：Q013 澄清分支根因；高延迟 Q007/Q009/Q012/Q001；低上下文
   Q009/Q006/Q010/Q007（partial 线索，待完整评分复核）。
3. **P1**：修 Q013 多产品对比/澄清边界，另开业务 worker，不做答案硬编码。
4. **P2**：完整 20 题基线后按题优化检索/分块/生成，单变量复测、不降门槛。
5. **P3**：质量稳定后再优化延迟；首轮 P95 35.06s、max 43.44s 仅记录。
6. **Backlog**：O6、Neo4j GraphRAG 后续独立推进。

## 5. 当前数据与运行

- 只读核对：Mongo documents 20（20 completed）、chunks 1575；Milvus live 1575；
  消费行业资料概要已入库，沪深300联接概要未入库。MinIO/四件套可用，不重导。
- 8001/8002 健康且真实模式运行；实际监听 PID 33480/38624，独立隐藏 PowerShell；不占 worker terminal。
- Orca workers A–J 均 succeeded、无 in_progress；不清理工作树/分支/服务。
- 已知运维点：GitHub push 偶发 502/连接重置需重试；`scripts/.pids` 可能写 venv shim，
  停机以实际端口/命令行核验；RAGAS BGE embedding 必须串行锁。

## 6. 下一阶段入口

- 路线：`docs/evaluation/roadmap.md`。
- 可执行计划：`docs/evaluation/phase2-plan.md`（20 题卷、P0–P3、所有权、命令、回滚）。
- 复现入口：

```powershell
uv run --no-sync python scripts/check_health.py
uv run --no-sync python eval/phase2/validate_data.py
uv run --no-sync python eval/phase2/run_ragas.py --help
```

本轮在文档收口后待命，不启动评估、优化或新 worker。

# 2026-12-22 评估优化 P0：Worker K 纯 RAG20 + P0 裁判修复、Worker L Q013 诊断

## 1. 任务书、dispatch 与合并

- 任务书提交 `eabb518`（`docs/team/worker-k.md`、`docs/team/worker-l.md`），已 push `origin/main`。
- 两个新 worker 同用 Claude，回执与 `worker_done` 确认：
  - Worker K：dispatch `ctx_f021f0436d22`，worktree `worker-k-eval-p0` / `feat/rag-exam20-p0`，
    `agent=claude`、`model=deepseek-flash[1m]`、`effort=high`；实现/产物 `f065237`、报告 `4e9238c`。
  - Worker L：dispatch `ctx_6f6e52da38f8`，worktree `worker-l-q13-diagnosis` / `feat/q13-diagnosis`，
    `agent=claude`、`model=deepseek-flash[1m]`、`effort=high`；报告 `58e44ab`。
- 按 K → L 合并：`72d7703`（K）、`c9bfd25`（L）。所有权 diff 核对：
  - K 仅 `eval/phase2/**` 与 `docs/reports/worker-k-eval-p0.md`；
  - L 仅 `docs/reports/worker-l-q13-diagnosis.md` 与 `docs/change-requests/worker-l-q13-diagnosis.md`；
  - 均无越界、无业务代码/契约/数据/配置修改。
- Supervisor 集成修复 `344d0ec`：RAG20 manifest 在 main 与工作树因 Git 行尾差异导致
  `validate_ragas20` 的 md SHA-256 不一致；改为文本按 LF 规范化、PDF 原始字节哈希并保留
  `checkout_sha256`，`validate_ragas20` PASS；旧锁与旧基线未改。

## 2. Worker K：纯 RAG20 卷、P0 修复与 v1 基线

### 2.1 20 题卷

- `eval/phase2/ragas20/`：P2-Q001..Q014 原样（与 exam25 共享字段逐项一致）+
  新增 P2-Q041..Q046（消费概要管理费/托管费、消费概要投资范围/业绩基准、蓝筹精选 A
  管理费/托管费、纯债 A 申购/赎回费、增强回报 A 投资范围/业绩基准、货币 A 销售服务费）。
- 新题 qwen-plus 参考答案仅据 `reference_contexts` 生成（6/6 ok），`ground_truth` 等于
  qwen-plus 参考答案，`ground_truth_curated` 保留；未用系统答案反写。
- 独立 manifest 20 份 allowlist 与只读 Mongo `documents=20/chunks=1575` 一致；
  沪深300联接概要未入库且未被引用；未占用/照抄 holdout P2-Q026..P2-Q040。
- `validate_ragas20.py` PASS：records=20、unique_ids=20、existing_rows=14、new_rows=6、
  holdout_ids_used=0、allowlist_documents=20。

### 2.2 P0 裁判完整性（`eval/phase2/run_ragas.py`）

- 裁判保持 `qwen3.8-flash`，embedding 本地 BGE-M3（串行锁）。
- 单请求硬超时默认 90s（CLI 上限 120s，`asyncio.wait_for` + AsyncOpenAI 取消在飞请求，
  SDK `max_retries=0`）；每指标最多 3 次尝试、线性退避默认 1.5s。
- 指标级错误捕获：`metric_errors` 记录 error_type/attempts/attempt_error_types/timeout；
  全局 judge 在飞请求 ≤ `max_concurrency`（≤2）；missing 保持 null/missing，不填 0、
  不删题/指标、不改 ground_truth、不放宽阈值。
- 离线测试 21 passed；既有 dry-run/precheck/输出目录/exam25 入口兼容。

### 2.3 `pure-rag20-v1` 真实采集与 RAGAS

- 采集服务代码 `eabb518`；8002 user 账号、一题一会话、`web_search=false`；
  采集前/后/RAGAS 后 8001/8002 健康检查均 200 OK。
- 20/20 请求成功、0 error、20 非空、20 `answer_source=kb`、19 有引用；仅 P2-Q013
  为 0 引用（多产品比较误入单选澄清，`latency_ms=0`，precheck `missing_contexts`）。
- 服务延迟：mean 19709.5ms、P50 16676ms、P95 44600ms、max 72397ms。
- RAGAS v1：eligible 20、ready/scored 19；五项 mean/observed/missing（报告内分母 19；
  按 eligible 20 的 missing 另加 Q013）：

| 指标 | mean | observed | missing（分母19） | missing（eligible 20） |
|---|---:|---:|---:|---:|
| faithfulness | 0.458095 | 5 | 14 | 15 |
| answer_relevancy | 0.956000 | 9 | 10 | 11 |
| answer_correctness | 0.547398 | 6 | 13 | 14 |
| context_precision | 0.787037 | 9 | 10 | 11 |
| context_recall | 0.647619 | 10 | 9 | 10 |

- 外部阻塞证据：v1 本地日志 263 次 HTTP（110×200、153×400；152 次 400 集中在 19:26
  一分钟内），另有慢响应触发 90s 超时（Q044/Q045 等）；19 条中 14 条含 metric_errors。
  缺失均保留 missing，不填 0；门槛未冻结。
- v2 重跑：经 Supervisor 批准新 run-id `pure-rag20-v2`（复用 v1 预测、120s、并发≤2、
  全局在飞 judge ≤2），运行至约 20:00 被用户要求终止，未产出 RAGAS 报告；
  证据保留在 `runs/pure-rag20-v2/`，不覆盖 v1，不作为评分结果。
- 最差题（仅 observed 线索）：faithfulness P2-Q003=0.2857 / P2-Q046=0.3333；
  answer_correctness P2-Q004=0.3637；context_precision/recall P2-Q006=0.0/0.0、
  Q045 recall 0.1429、Q042 recall 0.1667。

## 3. Worker L：只读诊断摘要

- **Q013 根因（代码 + 离线复现 + Langfuse root 27971c7f 三方确认）**：
  `service.stream_answer` 先调用 `dialogue.prepare_turn`；`dialogue.resolve_products`
  对显式两产品返回 `ambiguous_product`；`prepare_turn`（`dialogue.py:864-886`）未区分
  “显式多产品客观比较”与“未指定单产品”，无条件早退单选澄清（`shortcut=True`、0 引用、
  `latency_ms=0`）。意图/改写/检索/精排/生成从未执行；下游 `c_retrieve`/`d_rerank`
  已有两产品召回与 round-robin，`intent/rewrite` prompt 也保留比较条件。
- **最小修复方案**：在 `dialogue.py` 多产品分支前增加显式多产品客观比较判定
  （稳定比较词表 + 显式命中 ≥2 目录基金）；命中时不早退，保留完整问题与两产品
  `resolved_funds/queried_funds`，不写单产品 `fund_code` 槽；缺产品、持仓多选、份额歧义、
  澄清恢复等保持；P1 需更新 `test_dialogue_v2.py:182-185` 旧期望并补测试矩阵。
  已写 CR-L-Q013-COMPARE-01（PROPOSED，建议把显式客观对比例外写进 v2.0 槽位与澄清口径，
  不新增 API/SSE 字段/枚举）。
- **高延迟**：抽样 8 条已有 Langfuse trace；Q007 43.4s 中 generation 29.95s（69%）、
  Q012 34.2s 中 generation 25.64s（75%）、Q009 35.1s 中 evidence_judge 14.14s（40%）；
  top 题 rewrite 均约 2s 超时回退；Q001 rewrite span 15.4s 推断为 BGE 冷加载预取阻塞
  （后续热态 embedding 仅 0–25ms）；检索合计 <5%。优化留待 P3。
- **低上下文指标**：`collect_predictions` 的 `retrieved_contexts` 仅取 citation snippet
  （`make_snippet` 200 字符、仅被引用 chunk），非 top-5 全文；Q009/Q006/Q010/Q007
  低分高度符合截断/仅引用导致（答案本身含片段外精确事实）；次因候选包括
  `soft_filter_merged_unfiltered` 混入其他产品、Q009 section_path 漂移、Q012 900-token
  截断。属评估输入口径问题，不据此改检索/分块阈值。

## 4. 验证、服务与待办

- 合并后验收：`validate_data.py` PASS；`validate_ragas20.py` PASS；
  `pytest eval/phase2/test_phase2_eval.py -q` **21 passed**；
  `pytest -m "not integration" -q` **847 passed, 78 deselected**（无回归）。
- 旧 `exam25/**`、`baseline-v22-20261222*`、`source_locks.json`、`phase2_manifest.json`、
  `data/seed/manifest.json` 未改动（diff 核对为空）。
- 收口时健康检查：8001/8002 均返回 502/连接被拒（K 收口与 Supervisor 复核一致）；
  按本轮边界未重启/未杀进程，需用户确认后在独立 PowerShell 终端恢复。
- 结论与建议：
  1. P0 评估器与 20 题卷已落盘且可复现；RAGAS 完整 20 题评分受 DashScope 裁判外部阻塞，
     按“有外部阻塞的未完成”收口，待外部恢复后以新 run-id 重跑（先明确 contexts 口径）。
  2. **建议进入 P1**：先裁决 CR-L-Q013-COMPARE-01（显式多产品客观对比 vs 单选澄清），
     再另开业务 worker 按 Worker L §2 最小修复（仅 `processor/query_processor/**` + 对应 tests
     与本报告），验收 Q013 两产品并列回答/引用且澄清用例不回归；本轮未改业务代码。
  3. 服务 502 需用户确认恢复方式；P2/P3 待完整评分与 P1 后再立项。
