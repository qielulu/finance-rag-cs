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
