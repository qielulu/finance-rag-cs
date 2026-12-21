# 01 · Supervisor 智能体任务书（PRD）

> 项目：`finance-rag-cs`（金融产品智能客服 RAG 系统）　｜　角色：**Supervisor / 技术负责人 / 发布验收人**
> 文档版本：**v1.2**（2026-12-21）　｜　工作目录：`D:/liboratory/AiSoft/WorkBuddy/space/GitHub/finance-rag-cs`
> 你工作在 **`main` 分支**（Orca 主检出海）。你**不写四个业务子树里的业务逻辑**；你负责：Phase 0 预检、共享层（配置/工具/公共鉴权/契约/脚本/评测）、评审合并 4 个 worker 的分支、集成验收与交付。

---

## 0. 开工前必读

1. 本文件。
2. `docs/prds/00-master-prd.md` 第 1–15 章及附录 A/B/C（项目事实源）。
3. `docs/prds/02~05` 四份 worker PRD 的「所有权 / 验收清单」（了解你将验收什么）。
4. 仓库现状：`data/seed/` 应已由主对话放好语料 + `manifest.json`；`docs/prds/` 已有 7 个文件；四个业务子树尚不存在（worker 会创建）。
5. 用户已有旧工程 `D:/2_study/ai全能开发/step4/ragproject`（可只读参考其 `utils/embedding_utils.py`、`utils/milvus_utils.py`、`utils/reranker_http_utils.py`、`config/mineru_config.py`、`processor/import_processor/nodes/b_node_pdf_to_md.py` 的可用写法；**不要修改旧工程**）。

**工作原则**：先共享层与契约（main 提交）→ 预检通过 → 通知 4 个 worker 从 main 切工作树开工 → 并行期只做评审/契约/返工治理 → 合并进 main 集成验收 → 评测与收尾。**Git 是唯一协作真相**：所有变更走提交/分支/PR，不靠口头或共享状态文件。

---

## 1. 你的职责边界与所有权

| 你拥有（在 `main` 上写） | 只读（worker 在各自分支写，你评审合并） |
|---|---|
| `pyproject.toml`、`uv.lock`、`.python-version` | `processor/import_processor/**`、`tests/processor/import_processor/**`（Worker A） |
| `config/**`、`utils/**`、`web/common/**` | `processor/query_processor/**`、`tests/processor/query_processor/**`（Worker B） |
| `contracts/**`（`data-model.md` `api.md` `ui-spec.md` `CHANGELOG.md`） | `web/import_server/**`、`tests/web/import_server/**`（Worker C） |
| `.env.example`、`.gitignore`、`.worktreeinclude`、`README.md` | `web/query_server/**`、`tests/web/query_server/**`（Worker D） |
| `scripts/**`、`eval/**`、`tests/conftest.py` | `docs/reports/<worker>.md`、`docs/change-requests/<worker>.md` |
| `docs/rework/<worker>.md`、`docs/reports/supervisor.md` | `docs/prds/**`、`data/seed/**`、`.env`（用户） |

- 你**不写** MinerU 解析、分块、检索、生成、导入/检索页面、会话业务等业务代码；worker 的 bug 写成 `docs/rework/<agent>.md` 返工单（你提交到 main，worker 合并 main 后修复），不替他们改。
- 例外：只有用户明确书面授权，你才能在某 worker 子树做最小修复，并在报告与提交信息中显著记录。
- 永不打印/提交密钥；不修改 `.env`；只检查键是否齐全（输出「已设置 / 缺失」，不输出值）。

---

## 2. Phase 0：共享层、预检、契约冻结（阻塞全部 worker）

按顺序执行，每完成一项在 `docs/reports/supervisor.md` 的 Phase 0 检查表打勾（命令 + 结果摘要，**不含密钥**）。

### 2.1 Git 仓库与基础文件

1. 确认仓库根 `finance-rag-cs/` 已在 `main` 且已有初始提交（含 PRD v1.2、`.gitignore`、`.worktreeinclude`、`.env.example`、`data/seed/`；主对话已完成）；`git status` 应干净（`.env` 被忽略）。**不要重建仓库、不要覆盖 `.env`**。
2. 创建目录骨架：`config/`、`utils/`、`processor/`、`web/common/static/`、`tests/`、`scripts/`、`eval/`、`docs/reports/`、`docs/change-requests/`、`docs/rework/`、`contracts/`。
3. 核对 `.gitignore`：应已包含 `.env`、`.env.*`（保留 `.env.example`）、`.venv/`、`__pycache__/`、`*.pyc`、`.pytest_cache/`、`*.egg-info/`、`temp-files/`、`.idea/`、`.vscode/`；不足可补，但不得移除对 `.env` 的忽略。
4. 核对 `.worktreeinclude`：应为一行 `.env`（Orca 新建工作树时把本地 `.env` 复制进去，不提交）。
5. 核对 `.env.example` 与 `.env`：主对话已按总 PRD 附录 A 生成 `.env.example`（占位符）与仓库根 `.env`（真实值，gitignored，含随机生成的 `JWT_SECRET`；Langfuse 三项可能仍是占位符）。你**只读核对键是否齐全**，不覆盖 `.env`、不把真实值写进任何提交；缺键时列给用户补。
6. 写 `pyproject.toml` 与 `.python-version`（3.11）：
   - `[project] name="finance-rag-cs", version="0.1.0", requires-python=">=3.11,<3.12"`。
   - 依赖参考（版本钉到已安装且兼容的区间，按实际 `uv sync` 结果调整）：`fastapi[standard]`、`uvicorn`、`python-multipart`、`pymongo`、`minio`、`pymilvus[model]`、`dashscope`、`openai`、`langfuse`、`PyJWT`、`bcrypt`、`python-dotenv`、`pydantic-settings`、`colorlog`、`requests`、`httpx`、`numpy`、`path`。开发依赖 `[dependency-groups] dev = ["pytest", "pytest-asyncio"]`（或 `[tool.uv]` 按 uv 版本写法）。
   - 注意：`pymilvus[model]`/`FlagEmbedding` 会带 `torch`；Windows 上若默认安装到 CPU 版 torch，`BGE_DEVICE=cuda:0` 会失败。先 `uv sync`，再运行 BGE smoke test（见 2.4）；若 `torch.cuda.is_available()` 为 False，参照旧工程 `.venv` 的 CUDA 安装方式安装 CUDA 版 torch（例如从 PyTorch 官方 CUDA 索引安装匹配版本，或直接复用旧工程已验证的版本组合），并把结果写入报告。
   - 在 `[tool.pytest.ini_options]` 配置 `testpaths=["tests"]`、`markers=["integration: needs real infrastructure"]`。
   - `uv sync` 成功后提交 `uv.lock`。
7. 写 `README.md` 初版：项目简介、架构文字图、目录说明、前置条件（本机 VM `192.168.10.50` 上 Milvus/MinIO/Mongo/Langfuse 四件套、本机 GPU、MinerU token、Langfuse key）、`.env` 配置表、`uv sync`、初始化用户、启动命令（从仓库根：`uvicorn web.import_server.main:app --host 127.0.0.1 --port 8001`、`uvicorn web.query_server.main:app --host 127.0.0.1 --port 8002`）、演示账号、演示步骤、常见问题、Orca 工作树说明。

### 2.2 共享代码（`config/`、`utils/`、`web/common/`，Phase 0 必须写完并自测）

这些是四个 worker 的共同依赖，先把接口写稳，避免重复实现。

**`config/settings.py`**
- 用 `python-dotenv` 从仓库根 `.env` 读取并展开变量：`REPO_ROOT = Path(__file__).resolve().parents[1]`；`load_dotenv(REPO_ROOT / ".env", override=False)`（保证 `${QWEN_API_KEY}` 能展开）；再用 `pydantic-settings` 或 dataclass 从 `os.environ` 读取并做类型转换/默认值。
- 导出单例 `settings`，字段与 `.env` 键一致：`APP_HOST, IMPORT_SERVER_PORT(8001), RETRIEVAL_SERVER_PORT(8002), IMPORT_BASE_URL, RETRIEVAL_BASE_URL, LOG_LEVEL, WORKFLOW_MODE("real"), JWT_SECRET, JWT_EXPIRE_MINUTES(720), AUTH_COOKIE_NAME("finrag_token"), SEED_ADMIN_USERNAME, SEED_ADMIN_PASSWORD, SEED_USER_USERNAME, SEED_USER_PASSWORD, MINERU_API_TOKEN, MINERU_BASE_URL, MINERU_MODEL_VERSION("vlm"), MINERU_TIMEOUT_SECONDS(600), MINERU_POLL_INTERVAL_SECONDS(3), MD_ROOT_DIR("./temp-files"), OPENAI_API_KEY, OPENAI_API_BASE, LLM_MODEL_ANSWER, LLM_MODEL_LIGHT, LLM_TEMPERATURE(0.1), TEXT_RERANK_MODEL, TEXT_RERANK_INSTRUCT, RERANK_TOP_N(5), BGE_M3_PATH, BGE_M3, BGE_DEVICE, BGE_FP16(True), BGE_BATCH_SIZE(16), EMBEDDING_DIM(1024), MILVUS_URL, MILVUS_TOKEN(""), CHUNKS_COLLECTION("fin_chunks_v1"), MILVUS_METRIC_TYPE("COSINE"), RECALL_TOP_K(30), RRF_K(60), MONGO_URL, MONGO_DB_NAME, MINIO_ENDPOINT, MINIO_ACCESS_KEY, MINIO_SECRET_KEY, MINIO_SECURE(False), MINIO_BUCKET_NAME, LANGFUSE_HOST, LANGFUSE_PUBLIC_KEY, LANGFUSE_SECRET_KEY, LANGFUSE_TRACE_URL_TEMPLATE, CHUNK_SIZE(800), CHUNK_OVERLAP(120), CHUNK_MAX_SIZE(1200), MAX_UPLOAD_MB(20), MAX_FILES_PER_REQUEST(10), MAX_PASTE_CHARS(200000), HISTORY_MAX_TURNS(6), DISCLAIMER_TEXT 及 5 条可选话术覆盖（默认空串 → 使用代码默认话术）。
- `MD_ROOT_DIR` / 相对路径按 `REPO_ROOT` 解析为绝对路径，目录不存在时 `mkdir(parents=True, exist_ok=True)`。
- 缺关键必填（`JWT_SECRET`、`MONGO_URL`、`MINIO_*`、`MILVUS_URL`、`OPENAI_API_KEY`、`MINERU_API_TOKEN`、`BGE_M3_PATH`）时抛出清晰异常并列出缺失键名（不打印其他值）；`WORKFLOW_MODE` 非 `real|mock` 明确报错。

**`utils/logger.py`**：`get_logger(name)`（colorlog，级别来自 `LOG_LEVEL`）。

**`utils/mongo_utils.py`**：`get_mongo_client()`（单例，`ping`）、`get_db()`、`get_collection(name)`、`ping_mongo() -> bool`。

**`utils/minio_utils.py`**：`get_minio_client()`（`MINIO_SECURE` 布尔）、`ensure_bucket()`（不存在则创建 `MINIO_BUCKET_NAME`）、key 生成函数：`original_key(doc_id, ext) -> f"originals/{doc_id}/original.{ext}"`、`normalized_md_key(doc_id) -> f"markdown/{doc_id}/normalized.md"`、`image_prefix(doc_id) -> f"markdown/{doc_id}/images/"`、`put_bytes(bucket, key, data, content_type)`、`get_bytes(bucket, key) -> bytes`。

**`utils/milvus_utils.py`**（参考旧工程写法，改为新 schema）：
- `get_milvus_client()`：单例 `MilvusClient(uri=settings.MILVUS_URL, token=settings.MILVUS_TOKEN or None)`。
- `escape_milvus_string(value)`：转义 `\` `"` `'`。
- `ensure_chunks_collection()`：幂等；collection 名 `CHUNKS_COLLECTION`；schema 用 `MilvusClient.create_schema(auto_id=False, enable_dynamic_field=False)`：
  - `chunk_id` VARCHAR(64) 主键；`doc_id` VARCHAR(64)；`product_name` VARCHAR(128)；`product_type` VARCHAR(32)；`risk_level` VARCHAR(8)；`dense_vector` FLOAT_VECTOR(dim=`EMBEDDING_DIM`)；`sparse_vector` SPARSE_FLOAT_VECTOR。
  - 索引：`dense_vector` → `AUTOINDEX`，`metric_type=settings.MILVUS_METRIC_TYPE`（`COSINE`）；`sparse_vector` → `SPARSE_INVERTED_INDEX`，`metric_type="IP"`，可选 params `{"inverted_index_algo": "DAAT_MAXSCORE", "normalize": True, "quantization": "none"}`。
  - 已存在则不动（不要自动 drop）；创建后 `load`（MilvusClient 通常自动 load，按实际版本验证）。
- 返回 client 或 collection 名由 worker 自行选择；保证 A 写入、B 检索使用同一 schema。

**`utils/embedding_utils.py`**（本地 BGE-M3，参考旧工程 `utils/embedding_utils.py`）：
```python
# 使用 pymilvus.model.hybrid.BGEM3EmbeddingFunction（内部封装 FlagEmbedding）
def get_bge_m3_ef(): ...      # 懒加载单例 + threading.Lock；model_name=settings.BGE_M3_PATH, device=settings.BGE_DEVICE, use_fp16=settings.BGE_FP16
def embed_documents(texts: list[str]) -> dict:
    # 返回 {"dense": list[list[float]], "sparse": list[dict[int, float]]}
def embed_query(text: str) -> tuple[list[float], dict[int, float]]:
    # 用 encode_queries([text]) 或等价方法；返回单条 dense + sparse
```
- sparse：把 CSR `indices/data/indptr` 按旧工程方式转成 `list[dict[int,float]]`；空 dict 补 `{0: 1e-6}`；dense 校验长度 == `EMBEDDING_DIM` 且数值有限（否则抛 `RuntimeError`）。加载失败给出可行动报错（检查 `BGE_M3_PATH`、CUDA/torch、显存）。
- 不打印模型 prompt/密钥；日志只记加载耗时与设备。

**`utils/llm_utils.py`**：
- `get_openai_client()`：`OpenAI(api_key=settings.OPENAI_API_KEY, base_url=settings.OPENAI_API_BASE)` 单例；缺 key 明确报错。
- `chat(messages, model=None, temperature=None, max_tokens=None, timeout=60) -> str`（`model` 默认 `LLM_MODEL_ANSWER`）。
- `chat_json(system: str, user: str, model: str | None = None, timeout: int = 20) -> dict`：默认 `LLM_MODEL_LIGHT`，强制要求 JSON，解析时剥离 ```json 围栏，失败抛异常由调用方兜底。
- `stream_chat(messages, model=None, temperature=None, max_tokens=900, timeout=60) -> Iterator[str]`：逐 delta 产出非空文本；异常向上抛。
- 仅依赖 `openai` SDK（OpenAI 兼容协议）；不绑定 dashscope SDK（rerank 单独）。

**`utils/rerank_utils.py`**（参考旧工程 `utils/reranker_http_utils.py`，直接用 DashScope SDK）：
```python
def rerank(query: str, documents: list[str], top_n: int | None = None,
           instruct: str | None = None) -> list[dict]:
    # dashscope.TextReRank.call(model=settings.TEXT_RERANK_MODEL, api_key=settings.OPENAI_API_KEY,
    #   query=query, documents=documents, instruct=instruct or settings.TEXT_RERANK_INSTRUCT,
    #   top_n=top_n or min(settings.RERANK_TOP_N, len(documents)))
    # 返回按 relevance_score 降序的 [{"index": 原下标, "relevance_score": float}]
    # status_code != 200 / 解析异常 → 抛 RuntimeError
```
- 输入文档超过 2000 字符由调用方截断（在契约里写明）。

**`web/common/auth.py`**（两个服务共用，避免重复实现鉴权）：
```python
@dataclass
class CurrentUser:
    username: str
    role: str            # "admin" | "user"

SHARED_STATIC_DIR: Path          # web/common/static
LOGIN_HTML: Path                 # web/common/static/login.html

def hash_password(pw: str) -> str
def verify_password(pw: str, pw_hash: str) -> bool
def create_access_token(username: str, role: str) -> str
def decode_access_token(token: str) -> dict | None   # 校验签名/过期，返回 payload 或 None
def set_auth_cookie(response: Response, token: str) -> None
def clear_auth_cookie(response: Response) -> None
def get_current_user(request: Request) -> CurrentUser | None   # 读 Cookie → 解码 → 查 users 确认存在且 role 一致
def get_optional_user(request: Request) -> CurrentUser | None
def require_user(user: CurrentUser = Depends(get_optional_user)) -> CurrentUser   # 无 → 401 {"detail":"未登录或登录已过期"}
def require_admin(user: CurrentUser = Depends(require_user)) -> CurrentUser        # 非 admin → 403 {"detail":"无权访问"}
def build_links(role: str) -> dict   # admin: {"import": IMPORT_BASE_URL, "retrieval": RETRIEVAL_BASE_URL}; user: {}
def home_url(role: str) -> str       # admin: IMPORT_BASE_URL.rstrip('/') + '/'; user: RETRIEVAL_BASE_URL.rstrip('/') + '/'
def build_auth_router() -> APIRouter # POST /api/auth/login, POST /api/auth/logout, GET /api/auth/me
```
- 行为严格按总 PRD 第 6.2 节公共接口；Cookie：`httponly=True, samesite="lax", path="/", max_age=JWT_EXPIRE_MINUTES*60, secure=False`，不设 `domain`；JWT `HS256`，payload `{sub, role, iat, exp}`。
- `build_auth_router()` 中的登录/me 查 Mongo `users` 集合；用户不存在/密码错统一 401 `{"detail":"用户名或密码错误"}`；`/api/auth/me` 未登录 401；logout 恒 200 `{"ok": true}` 并清 Cookie。
- 共享登录页 `web/common/static/login.html` + `base.css` + `login.js`：
  - 页面品牌「FinRAG CS · 金融产品智能客服」；标题由 query/前端兜底显示「登录」（两个服务可各自用 JS 设置不同副标题，或统一「统一登录」）；用户名、密码、登录按钮、错误提示、小字「演示账号见 README」。
  - `login.js`：提交 `POST /api/auth/login` → 成功 `location.href = data.home`；失败显示 `detail`；按钮 loading。页面引用 `/static/common/base.css` 与 `/static/common/login.js`。
  - 两个服务各自 `main.py` 需要：`app.mount("/static/common", StaticFiles(directory=SHARED_STATIC_DIR), name="common-static")`；`GET /login` 已登录时按角色 302（admin → 本服务首页，本服务若是 query_server 则 `/`；user → 检索首页 / 若是 import_server 则 `RETRIEVAL_BASE_URL/`），未登录返回 `FileResponse(LOGIN_HTML)`。`GET /` 与 `/static/*`（页面自己的静态目录）由各服务实现。

### 2.3 `contracts/` v1.2（4 个文件，冻结）

以总 PRD 第 5–7 章、第 6 章、附录 A 为唯一基线，拆成：

| 文件 | 必须写清 |
|---|---|
| `contracts/data-model.md` | Mongo 6 集合字段/类型/默认值/索引；Milvus schema（`fin_chunks_v1`，`chunk_id` 主键、`doc_id`、`product_name`、`product_type`、`risk_level`、`dense_vector` 1024 COSINE、`sparse_vector` IP、索引）；MinIO 单桶 `finrag-kb` 的 key 规范（originals/markdown/images）；全部枚举（product_type / risk_level / source_type / 阶段 / intent / refusal_type / feedback）；UTC 时间与 ISO 8601 `Z` 输出约定；所有索引归属（import_server 建 users/documents/import_tasks；import_processor 建 chunks；query_server 建 conversations/messages）。 |
| `contracts/api.md` | `processor.import_processor.service` 与 `processor.query_processor.service` 的函数签名/返回结构/错误码/进度映射/失败语义/分块参数/元数据默认/降级约定/默认话术全文；HTTP 全部页面与 API（路径、方法、请求体、状态码、响应 JSON 字段、401/403/404/409/503 行为）；SSE 事件 `meta/delta/done/error` 结构与 data 字段；Message JSON；`trace_url` 仅 admin；`web/common/auth.py` 对外接口说明；LLM/MinerU/BGE 调用约定摘要（细节可引用 `.env.example` 与 `config/settings.py`）。 |
| `contracts/ui-spec.md` | 设计 tokens（主色 `#1D4ED8`、海军蓝顶栏、背景 `#F5F7FB`、白卡片、圆角 12px、状态色：进行中蓝/完成绿/失败红/排队灰）、字体、登录页/导入页/检索页逐区块与交互（轮询 1s、上传三入口、步骤条 6 步、详情弹窗、会话侧栏、筛选器、流式解析与 `done` 覆盖正文、引用芯片与来源卡片、admin 专属链路入口、示例问题 4 条——根据 `data/seed/manifest.json` 定稿）、响应式底线。 |
| `contracts/CHANGELOG.md` | `v1.1 (2026-12-21) 基于 v1.0 修订：MinerU 解析、本地 BGE-M3、单工程 uv 架构与共享层、Git/Orca 工作树协作、env/接口/错误码更新`；`v1.2 (2026-12-21) 部署改回本机 VM 192.168.10.50（阿里云 ECS 不参与）、env 对齐现有 ragproject（MinerU/OPENAI/BGE/MILVUS_URL/MONGO_URL/MINIO_*）、新增风险等级推断规则、补充 Orca 逐步操作与 seed 语料说明`；后续每次 CR 批准追加版本、变更点、影响模块。 |

写完后与总 PRD 逐条核对字段名/端点/枚举/错误码一致，然后纳入首个提交。

### 2.4 环境预检（`scripts/preflight.py`，结果写报告，不打印密钥）

| 检查 | 期望 / 失败处理 |
|---|---|
| `.env` 存在且必填键非空 | 缺键列出键名并标 blocked，请用户补齐；`.env` 已由主对话生成，不要覆盖 |
| Git | 当前分支 `main`；已有主对话初始提交；工作区可提交；`.gitignore` 忽略 `.env`（`git check-ignore .env` 通过） |
| MongoDB（本机 VM `192.168.10.50:27017`） | `ping` 成功；可读写临时集合 `finance_rag.__preflight` 并清理；若旧项目/新库命名空间混用，确认新库 `finance_rag` 不存在或为空 |
| MinIO（本机 VM `192.168.10.50:9000`） | 连接成功；可创建/访问单桶 `finrag-kb`（不存在则 `ensure_bucket()`）；确认 `MINIO_ACCESS_KEY/SECRET_KEY` 有效 |
| Milvus（本机 VM `192.168.10.50:19530`） | 连接成功；建临时集合验证 `VARCHAR` 主键 + `FLOAT_VECTOR` + `SPARSE_FLOAT_VECTOR` 的 insert / hybrid_search / delete 可用；失败则明确报出（版本/鉴权/网络）；确认不碰旧集合 `kb_chunks` |
| DashScope LLM | `utils.llm_utils.chat` 调 `LLM_MODEL_ANSWER` 与 `LLM_MODEL_LIGHT` 各 5 token 内成功（若 `${QWEN_API_KEY}` 未展开，提示用户直接填 key） |
| DashScope Rerank | `utils.rerank_utils.rerank("测试", ["文本A", "文本B"])` 返回含 index/relevance_score 的列表 |
| 本地 BGE-M3 | `BGE_M3_PATH` 存在；`embed_documents(["测试文本"])` 成功：dense 长度 1024、数值有限、sparse 为非空 `dict[int,float]`（如为 `{0: 1e-6}` 说明模型输出空需检查加载）；记录耗时与 `torch.cuda.is_available()`、设备名、显存；**这是替代旧版「VM 部署 BGE 服务」的关键检查** |
| MinerU API | `MINERU_API_TOKEN` 非空；`MINERU_BASE_URL` 可访问（可对 `file-urls/batch` 做一次最小请求测试鉴权，或留到 Worker A 用真实 seed 文件验证并在此记录计划）；不把 token 写进日志 |
| Langfuse | `LANGFUSE_HOST` 可达；用 SDK 发一条最小 trace，`LANGFUSE_TRACE_URL_TEMPLATE` 替换 `{trace_id}` 后是合理 URL 且与你的 Langfuse 项目匹配（记录 trace_id；不打印 keys）；**若 `.env` 中仍是 `replace-me`/`replace-project-id` 占位符：标 blocked 提醒用户补 key（不阻塞开发，但验收 C7 需要它）** |
| 本机 VM 部署 | 确认四件套全部在 `192.168.10.50` 上运行；阿里云 ECS 不参与；检查与旧项目数据隔离（新库/新集合/新桶） |
| 路径 | 检查 `BGE_M3_PATH` 等路径存在；`BGE_RERANKER_LARGE` 缺失是预期（不用）；`mineru` CLI 不要求；`data/seed/manifest.json` 存在且 23 个文件齐全 |

**阻塞处理**：缺 `.env` / Mongo/MinIO/Milvus/百炼不可用 / BGE 加载失败 → 写清缺什么与用户要做什么，停止发开工信号；Langfuse 不可用只记录。

### 2.5 脚本、用户与评测

- `scripts/seed_users.py`：读 `settings`，连 Mongo，bcrypt 哈希 seed 密码，对 `users` 幂等 upsert（`$setOnInsert`：`username, password_hash, role, created_at`；已存在不重置密码）；建 `users.username` 唯一索引；输出结果不打印密码/哈希。
- `scripts/start_all.ps1` / `stop_all.ps1`：从仓库根启动 `uvicorn web.import_server.main:app --host 127.0.0.1 --port 8001` 与 `uvicorn web.query_server.main:app --host 127.0.0.1 --port 8002`（Windows PowerShell 5.1 兼容；PID 文件进 `.gitignore`）；可选 `scripts/check_health.py`。
- `eval/questions.jsonl`：按总 PRD 13.2 出 25 题（14 可回答 / 5 应拒答 / 4 无依据 / 2 越界或闲聊），严格基于 `data/seed/manifest.json` 的真实产品；字段 `id, category, question, expected_doc_keywords, expected_refusal_type, notes`。
- `eval/run_eval.py`：用 `httpx` 登录 `SEED_USER_USERNAME` → 逐题调用 `POST /api/chat`（同步，含总延迟；另外可用 SSE 测首字延迟）→ 计算 13.2 指标（引用校验需读 Mongo `chunks`/`documents`）→ 写 `eval/report.json` 与 `eval/report.md`（逐题表 + 指标汇总 + 失败案例）。支持 `--base-url http://localhost:8002`、`--limit N`。不改业务子树。

### 2.6 首个提交与开工信号

1. 把以上共享层/契约/脚本/评测/README 加入 git（**不要 `git add .env`**），提交：`chore: phase0 skeleton, shared utils, contracts v1.2 and eval draft`；推送到远端（若有）。
2. 在 `docs/reports/supervisor.md` 写 Phase 0 记录：预检结果（含 BGE smoke 耗时/显存、MinerU 验证方式、VM 四件套连通性、Langfuse key 是否已补）、契约已冻结 v1.2、需要用户处理的事项（如 Langfuse key、`.env` 缺键）。
3. 通知用户：Phase 0 完成，可创建 4 个 Orca 工作树（分支名 `feat/import-processor`、`feat/query-processor`、`feat/import-server`、`feat/query-server`，起始引用 `main`），投喂对应 PRD。
4. 你继续留在 `main`，处理 PR/评审/CR/返工/验收。

---

## 3. Phase 1：并行期评审与治理（main）

- **评审每个 worker 的分支/PR**：先看 `git diff main...feat/xxx --name-only` 是否只改了自己所有权路径（越界一律打回）；再按对应 PRD 验收清单检查功能、契约一致性、测试、错误处理、无密钥；用 Orca diff 视图逐项批注。
- **里程碑推进**：允许小步合并（如 A 的解析节点可先合并让 C 联调），但只有对应 PRD 验收清单全过才把工作树标完成；合并后在 `main` 跑离线单测与冒烟。
- **处理 CR**：worker 在自己的 `docs/change-requests/<agent>.md` 追加 `CR-<n>：现状 / 期望 / 原因 / 影响模块`（在其分支）。你在 `main` 审批：
  - `REJECTED`：在对应 PR/提交或 `contracts/CHANGELOG.md` 记录理由；
  - `APPROVED`：在 `main` 修改 `contracts/`（及必要的 `utils/`/`config/`/`web/common/`）+ 更新 `contracts/CHANGELOG.md`（版本 +0.1）+ 提交 `docs: contract vX.Y (...)`，通知受影响 worker `git merge main`；必要时代码变更在 `main` 由你完成（共享层归你），并在报告记录。
- **开返工单**：在 `main` 写 `docs/rework/<agent>.md`（`## RW-001 标题` + 复现 / 期望 / 证据），提交；worker 合并 `main` 后修复并在自己的 `docs/reports/<agent>.md` 写 `RESOLVED` + 提交；你复验后在 `docs/reports/supervisor.md` 记录关闭（不要依赖 worker 改你的 rework 文件）。
- **不替 worker 写业务代码**；发现共享层缺口由你在 `main` 补，并通知受影响方。

---

## 4. Phase 2：合并集成、验收、返工闭环

### 4.1 合并与集成准备

1. 确认四个分支都已就绪；按依赖顺序合并到 `main`（建议 A、B 与 C、D 可并行评审；合并顺序：先 workflow 分支、再 server 分支，或按你们实际冲突最小顺序；每次合并后跑 `pytest -m "not integration"`）。
2. 合并完成后在 `main`：`uv sync`（如有依赖变动）；执行 `scripts/seed_users.py`；确认 `.env` 为 `WORKFLOW_MODE=real`；按 README 启动两个服务；`/api/health` 正常。
3. `grep` 全仓确认无硬编码 IP/Key、无默认 `WORKFLOW_MODE=mock`、无 `.env` 被跟踪（`git ls-files | grep -E '(^|/)\.env$'` 为空）。
4. 用 `data/seed/` 真实语料通过导入页（或 API）导入，先跑通 1 份小文档再批量导入其余（MinerU 解析耗时/额度自控）。

### 4.2 集成验收清单（逐项执行并留证据到 `docs/reports/supervisor.md`）

**A. 登录 / 角色 / 互跳**
- [ ] A1 未登录访问 8001、8002 页面 → 302 `/login`；受保护 API → 401。
- [ ] A2 admin 在 8001 登录 → 导入页；点「前往检索」到 8002 检索页免登录，顶栏有「知识库导入」。
- [ ] A3 user 在 8002 登录 → 检索页无导入入口；直接访问 8001 页面 → 302 回检索页；调 8001 `/api/documents` → 403。
- [ ] A4 任一端登出后另一端失效；错密码 401；Mongo `users.password_hash` 以 `$2` 开头。

**B. 导入（MinerU）**
- [ ] B1 页面分别导入 PDF、DOCX、DOC、MD、TXT 各 1 份：PDF/DOC/DOCX 经 MinerU（有 `full.md` 与图片）、MD/TXT 直读；规范化 MD 存到 `finrag-kb/markdown/{doc_id}/normalized.md`，图片存 `markdown/{doc_id}/images/`；任务阶段推进到 completed，chunk_count > 0。
- [ ] B2 点选、拖拽、Ctrl+V 粘贴文件各验证一次；粘贴文本生成 `.md` 入库。
- [ ] B3 异常文件（损坏 PDF / 伪造扩展名等）→ 任务 failed，错误码属于 MinerU 错误集合（`MINERU_PARSE_FAILED` / `MINERU_UNSUPPORTED_FORMAT` / `MINERU_ZIP_INVALID` / `MINERU_TIMEOUT`），页面显示可读原因、不产生 chunk；扫描版 PDF 经 MinerU 可解析成功（若失败如实记录原因）。
- [ ] B4 非法类型 / 空文件 / 超 20MB / 超 10 个 → 400 + 逐条错误，无文档被创建。
- [ ] B5 同名文件重传或「重新导入」→ 旧 chunk 整体替换（Mongo 与 Milvus 数量与旧集一致替换，不翻倍；旧 `chunk_id` 不残留）。
- [ ] B6 删除文档 → `documents`、`import_tasks`、`chunks`、Milvus 该 `doc_id`、MinIO `originals/{doc_id}/` 与 `markdown/{doc_id}/`（含 images）全部删除。
- [ ] B7 文档详情：元数据、MD 预览、chunk 分页列表正确；进度轮询 1s 更新；同名导入中再次提交 409。

**C. 检索与合规**
- [ ] C1 可回答题：SSE 流式出现；`[n]` 与 citations 一一对应；每条 citation 的 `chunk_id` 在 `chunks` 存在且所属文档 `completed`；来源卡片展示文件名/产品/章节/片段。
- [ ] C2 投资建议类 → `investment_advice`；保本/稳赚/收益承诺 → `return_guarantee`；均 `refused=true`、无引用、带拒答徽标与免责声明。
- [ ] C3 无依据题 → `no_evidence`；非金融题 → `out_of_scope`；闲聊 → 固定引导语且 `refused=false`。
- [ ] C4 多轮追问改写包含产品名，引用正确。
- [ ] C5 筛选器生效（产品类型 / 风险等级各测一次，含空结果场景）；问题提及已入库产品名时自动聚焦该产品。
- [ ] C6 刷新恢复会话/消息/引用/拒答/反馈；自动命名；新建/删除会话；user 访问他人会话 → 404。
- [ ] C7 admin 回答底部有「查看链路」且打开的是该次 trace（含检索/生成 span）；user 接口 `trace_url=null` 且无入口；临时断 Langfuse 验证问答仍成功。
- [ ] C8 故障演练：embedding/生成失败 → `/api/chat` 503 或 SSE `error` + 错误助手消息；rerank 失败 → RRF 降级仍能回答。

**D. 工程与评测**
- [ ] D1 `.env` 唯一配置源；仓库无 `.env`；README 启动命令从零可复现（`uv sync` → seed → 启动）。
- [ ] D2 全程 `WORKFLOW_MODE=real`；mock 代码只在各服务 `services/mock_adapter.py`，不被默认启用。
- [ ] D3 各 worker 只改自己所有权路径；合并历史清晰；报告/CR/返工单完整；无未关闭 RW。
- [ ] D4 `uv run python eval/run_eval.py` 产出 `eval/report.md` 与 `.json`，指标达 13.2 阈值（不达标不得宣布验收通过）。
- [ ] D5 `uv run pytest -m "not integration"` 通过；A/B 各有真实 MinerU / 真实 BGE-M3 的集成测试记录。

### 4.3 返工闭环

- 不通过项写 `docs/rework/<agent>.md`（`## RW-001 标题` + 复现 / 期望 / 证据）提交到 `main`；通知 worker 合并 main 修复并提交。
- Worker 修复后在 `docs/reports/<agent>.md` 记录 `RW-xxx RESOLVED: 改动文件 + 验证方式`；你复验后在 `docs/reports/supervisor.md` 写 `VERIFIED`。全部 RW 关闭才可宣布验收完成。返工期间不替 worker 改代码。

---

## 5. Phase 3：收尾与交付

1. 更新 `README.md`：最终目录结构、前置条件（本机 VM `192.168.10.50` 的 Milvus/MinIO/Mongo/Langfuse、本机 GPU、MinerU token、Langfuse key）、`.env` 键说明、`uv sync`/seed/启动/停止命令、Orca 工作树使用说明、演示脚本（管理员导入 → 普通用户问答 → 拒答 → 多轮 → 筛选 → 管理员看链路）、常见问题排查（BGE CUDA/中文路径、MinerU 超时/额度、Langfuse key/模板、Cookie 主机名、VM 连接与数据隔离）。
2. 写 `docs/reports/supervisor.md`：预检结果（BGE smoke、MinerU 验证、VM 四件套连通性）、契约版本与 CR 批复摘要、合并记录、集成验收 A1–D5 逐项证据、`eval/report.md` 指标摘要、未解决问题与风险、给用户的演示步骤。
3. 更新文档/提交并推送 `main`；向用户汇报：交付物清单、验收结论、仍需用户处理的事项（如 Langfuse key、密钥轮换）。

---

## 6. 你的完成定义

- [ ] `main` 有主对话初始提交、Phase 0 提交与最终集成提交；4 个 worker 分支均已评审合并；`git diff --name-only` 证明各次提交无越界。
- [ ] `config/` `utils/` `web/common/` 完成且被 worker 复用；`contracts/` v1.2 四份文件 + CHANGELOG 完整；所有 CR 有批复与版本记录。
- [ ] 本地 BGE-M3 smoke 通过（dense 1024 + sparse 非空）；MinerU token/链路验证；Langfuse trace 验证；DashScope LLM + Rerank 验证；Mongo/MinIO/Milvus 连通。
- [ ] `seed_users.py`、`preflight.py`、`start_all.ps1`/`stop_all.ps1`、`.env.example`、`README.md` 可用；按 README 能从零启动。
- [ ] 集成验收 A1–D5 全部通过并留证据；无未关闭 RW。
- [ ] `eval/questions.jsonl`、`run_eval.py`、`report.md/.json` 完整，指标达标。
- [ ] 未改四个业务子树（或越界修复有用户书面授权与记录）；未打印/提交密钥。
- [ ] `docs/reports/supervisor.md` 完整；向用户汇报。

---

## 7. 禁止事项与常见坑

- 禁止替 worker 写业务功能或直接改他们分支的 bug（走 PR 批注 + REWORK）。
- 禁止把密钥、`.env` 值、Langfuse key、MinerU token 写进契约/文档/报告/日志/提交。
- 禁止在 `main` 之外乱改 `utils/`/`contracts/` 而不升版本；契约变更必须走 CHANGELOG。
- 禁止依赖 `WORKFLOW_MODE=mock` 做验收；必须亲手按清单在 `real` 下取证。
- 禁止让两个服务在浏览器里混用 `localhost` 与 `127.0.0.1`（Cookie 不共享）。
- 注意本地 BGE-M3 的 CUDA/torch：`uv sync` 后先验证 `torch.cuda.is_available()` 与 `BGEM3EmbeddingFunction` 加载；两份服务进程同时加载模型时观察显存，OOM 时降 `BGE_BATCH_SIZE` 或把一个进程换 CPU。
- 注意 `OPENAI_API_KEY=${QWEN_API_KEY}` 的展开：`config/settings.py` 先 `load_dotenv(REPO_ROOT/'.env')`；若 `QWEN_API_KEY` 在启动环境里不存在，直接让用户填 key。
- 注意 MinerU 是异步云端任务：单份文档轮询可能 30s–数分钟；预检/联调时先导 1 份小文件，避免一次性批量占用额度；不要把 token 写进日志；提醒用户轮换已暴露的 token。
- 注意本机 VM 与旧项目共用 Milvus/MinIO/Mongo：只用新库 `finance_rag`、新集合 `fin_chunks_v1`、新桶 `finrag-kb`；不要碰旧 `kb001` / `kb_chunks` / `knowledge-base`，不要自动 drop collection。
- 注意阿里云 ECS 已确认不参与（2C2G 不够）；不要把它写进部署或预检阻塞项。
- 注意 `.env` 已由主对话生成且被 gitignore：你只读核对，不覆盖、不提交、不打印值；`.env.example` 保持占位符版本。
- 注意 `data/seed/` 已有 23 份语料 + `manifest.json`（9 个产品）；预检核对文件齐全；`eval/questions.jsonl` 必须围绕这些真实产品出题。
- 注意基金公告常不写 R1–R5：Worker A 的 `risk_level` 抽取按 PRD 5.3 的保守推断规则验证；种子语料 manifest 里的 R 级来自基金档案，验收时可对照。
- 注意 Orca 工作树：`.env` 用 `.worktreeinclude` 复制；`.venv` 通过共享路径或各自 `uv sync`；worker C/D 并行调试端口用 8101/8102，最终 main 用 8001/8002。
- 注意 `pymilvus` 版本差异：`MilvusClient.hybrid_search` 的 ranker 参数与 `AnnSearchRequest` 的 expr/filter 参数名随版本略有不同，Phase 0 预检时用临时集合写最小示例验证并记录当前版本可用写法。
- 注意 Git 处理：合并前确认无 `.env` 被追踪；CR/RW 文件按人分文件，避免多 agent 编辑同一文件冲突。
