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
