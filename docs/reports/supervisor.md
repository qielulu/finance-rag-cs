# Supervisor 报告 · finance-rag-cs

> 角色：Supervisor（main 分支）　｜　基线：PRD v1.2 / 契约 v1.2　｜　最后更新：2026-12-21（Phase 0）

## Phase 0 检查表

| # | 项 | 状态 | 证据 / 结果摘要（不含密钥） |
|---|---|---|---|
| 1 | Git 仓库在 `main`、有初始提交、`git status` 可提交 | ✅ | 分支 `main`；HEAD `c043117 docs: update working directory path after repo move`；`.env` 被 `.gitignore` 忽略且未被跟踪；远端 `origin` 已配置 |
| 2 | 目录骨架 | ✅ | `config/` `utils/` `web/common/static/` `processor/` `tests/` `scripts/` `eval/` `docs/{reports,change-requests,rework}/` `contracts/` |
| 3 | `.gitignore` 核对 | ✅ | 已含 `.env`、`.env.*`（保留 `.env.example`）、`.venv/`、`__pycache__/`、`*.py[cod]`、`.pytest_cache/`、`*.egg-info/`、`temp-files/`、`scripts/.pids`、`.idea/`、`.vscode/`；未修改 |
| 4 | `.worktreeinclude` 核对 | ✅ | 内容 `.env`；未修改 |
| 5 | `.env` / `.env.example` 键核对 | ⚠️ 键齐全，部分值为占位符 | 59 个键完全一致；必填键缺失/占位：`JWT_SECRET`、`MINERU_API_TOKEN`；Langfuse 三项占位；详见「需用户处理」 |
| 6 | `pyproject.toml` + `.python-version` + `uv sync` | ✅ | Python 3.11.18；`uv sync` 成功；`uv.lock` 已生成；`torch 2.11.0+cu128`（CUDA 12.8）；`pymilvus 3.0.5`；`langfuse 5.3.0`；`fastapi 0.168.3`；`openai`/`dashscope`/`pymongo`/`minio`/`langgraph` 等 |
| 7 | 共享代码 `config/` `utils/` `web/common/` | ✅ | 已实现并冒烟：settings 单例；logger；mongo/minio/milvus/embedding/llm/rerank utils；auth（bcrypt/JWT/Cookie/router）+ 共享登录页（base.css/login.html/login.js）。TestClient 冒烟：未登录 401、错密码 401、admin 登录 200 + home=`http://localhost:8001/` + links 含 import/retrieval、user 登录 home=`http://localhost:8002/` + links `{}`、user 调 admin 接口 403、logout 后 401、静态资源 200 |
| 8 | `contracts/` v1.2 冻结 | ✅ | `data-model.md` / `api.md` / `ui-spec.md` / `CHANGELOG.md`，与总 PRD 第 5–7 章与附录 A 逐条对齐；示例问题 4 条基于 manifest 定稿 |
| 9 | `scripts/` | ✅ | `preflight.py`、`seed_users.py`、`check_health.py`、`start_all.ps1`、`stop_all.ps1` |
| 10 | `seed_users.py` | ✅ | 首次创建 `admin`/`user`（bcrypt `$2b$` 60 字符）；二次运行「已存在，未修改密码」（幂等）；`users.username` 唯一索引 `uniq_username` |
| 11 | `eval/` | ✅ | `questions.jsonl` 25 题（14 可回答 / 3 投资建议 / 2 收益承诺 / 4 无依据 / 1 越界 / 1 闲聊）；`run_eval.py`（SSE/sync、Mongo 引用追溯、报告 md/json、阈值判定） |
| 12 | `tests/conftest.py` | ✅ | 注入仓库根到 `sys.path`；`integration` marker 已在 pyproject 注册 |
| 13 | `README.md` | ✅ | 架构、目录、前置、.env 表、快速开始、演示账号/步骤、常见问题、Orca 工作树说明 |
| 14 | 环境预检 | ⚠️ 部分阻塞 | 详见下节；21 PASS / 3 INFO / 4 BLOCKED（2 项阻塞凭据 + Langfuse 非阻塞 + MinerU 已含在必填） |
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
| MinerU API | ⛔ BLOCKED | `MINERU_API_TOKEN` 在 `.env` 中仍为占位符 `{mineru_token}`，未做鉴权请求；需用户填真实 token 后由 Worker A 用真实 seed 文件验证（预检脚本已内置最小的 `POST /file-urls/batch` 鉴权探针，填入后重跑即可） |
| Langfuse | ⛔ BLOCKED（非阻塞开发） | `http://192.168.10.50:3000` 可达（`/api/public/health` 200）；`LANGFUSE_PUBLIC_KEY` / `LANGFUSE_SECRET_KEY` / `LANGFUSE_TRACE_URL_TEMPLATE` 仍为占位符，未发送 trace。**SDK 5.3.0 实测要点：** 根 observation `lf.start_observation(name="chat-answer", input=...)`，`trace_id` 取 `observation.trace_id`（`observation.id` 是 span id）；子 span 用 `observation.start_observation(...)`；`observation.end()` + `lf.flush()`；`lf.auth_check()` 校验 key |
| 路径 | ✅ PASS | `BGE_M3_PATH` 存在；`MD_ROOT_DIR` 解析为仓库根 `temp-files/`（已创建）；不要求 `mineru` CLI；不使用旧 `BGE_RERANKER_LARGE` |
| 种子语料 | ✅ PASS | `data/seed/manifest.json` 23 条、目录 23 个文件齐全、9 个产品 |
| 数据隔离 | ✅ PASS | 新库 `finance_rag` / 新集合 `fin_chunks_v1` / 新桶 `finrag-kb`；未触碰 `kb001` / `kb_chunks` / `knowledge-base` |

**结论**：基础设施（VM 四件套、本地 BGE-M3 与 GPU、DashScope LLM + Rerank、Git）全部就绪；仅 `.env` 中 2 个必填凭据（`JWT_SECRET`、`MINERU_API_TOKEN`）为占位符，另有 Langfuse 三项占位（不阻塞开发与问答，但验收 C7 需要）。按 01 PRD 2.4「阻塞处理」，MinerU token 缺失属于阻塞项，**worker 可先开发/单测（MinerU 相关需等 token）**；待用户补齐后重跑 `uv run python scripts/preflight.py` 即可解除。

## 需要用户处理的事项

`.env` 当前与 `.env.example` 逐键同值——主对话的模板变量未被替换（`JWT_SECRET={jwt_secret}`、`MINERU_API_TOKEN={mineru_token}`、`OPENAI_API_KEY=${{QWEN_API_KEY}}`、`LANGFUSE_TRACE_URL_TEMPLATE=…/{{trace_id}}`）。按约定 supervisor **未修改 `.env` 中的任何密钥**。

1. **`JWT_SECRET`（必填，阻塞）**：把 `.env` 第 13 行的 `{jwt_secret}` 替换为 ≥32 字节随机串，例如：
   `python -c "import secrets; print(secrets.token_hex(32))"`
   当前占位值可让登录功能跑通但 PyJWT 会告警密钥过短（12 字节），且不安全。
2. **`MINERU_API_TOKEN`（必填，阻塞导入链路）**：把 `{mineru_token}` 替换为 mineru.net「API 管理」页的真实 token。填入后运行 `uv run python scripts/preflight.py` 会自动做一次 `POST /file-urls/batch` 鉴权探针（不上传文件、不消耗解析额度）。
3. **Langfuse 三项（非阻塞开发，阻塞验收 C7）**：到 `http://192.168.10.50:3000` 项目设置复制 Public Key / Secret Key / Project ID，替换：
   - `LANGFUSE_PUBLIC_KEY=replace-with-langfuse-public-key`
   - `LANGFUSE_SECRET_KEY=replace-with-langfuse-secret-key`
   - `LANGFUSE_TRACE_URL_TEMPLATE=http://192.168.10.50:3000/project/<project_id>/traces/{trace_id}`（把 `replace-project-id` 换成真实 project id；`{trace_id}` 单花括号即可，`{{trace_id}}` 也会被 settings 规范化）
4. **`OPENAI_API_KEY` 行（已做代码兼容，建议顺手修正）**：当前 `.env` 写的是 `${{QWEN_API_KEY}}`（双花括号，dotenv 无法展开，会残留 `}`）。`config/settings.py` 已做回退：检测到未展开时自动使用进程环境变量 `QWEN_API_KEY`（实测该 key 对 `qwen3.8-flash` 与 `qwen3.7-text-rerank` 均有效）。仍建议把它改为 `OPENAI_API_KEY=${QWEN_API_KEY}` 或直接填真实 key，以免在未导出 `QWEN_API_KEY` 的终端（如 Orca 工作树终端）里 401。
5. 以上改完后执行：`uv run python scripts/preflight.py`，预期 `verdict: OK`（无 BLOCKED/FAIL）。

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
