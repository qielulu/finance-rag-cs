# 04 · Worker C 任务书：导入服务端（`web/import_server`）

> 项目：`finance-rag-cs`（金融产品智能客服 RAG 系统）　｜　角色：**Worker C · 导入服务端开发智能体**
> 文档版本：**v1.2**（2026-12-21）　｜　工作目录：`D:/liboratory/AiSoft/WorkBuddy/space/GitHub/finance-rag-cs`（你的工作树目录由 Orca 创建）
> 你只拥有 `web/import_server/**`、`tests/web/import_server/**`、`docs/reports/import-server.md`、`docs/change-requests/import-server.md`。**不改其他任何路径**，不直接改 `contracts/`、`config/`、`utils/`、`web/common/`、`pyproject.toml`、`.env`、`data/seed`、`docs/prds`。

---

## 0. 开工前必读

1. 本文件。
2. 仓库 `main` 上的 `contracts/data-model.md`、`contracts/api.md`、`contracts/ui-spec.md`；共享层 `config/settings.py`、`utils/minio_utils.py`、`utils/mongo_utils.py`、`web/common/auth.py`、`web/common/static/*`、`.env.example`。
3. `docs/prds/00-master-prd.md` 第 3–7 章。
4. `docs/reports/supervisor.md` Phase 0 记录（共享层已提交 `main`、seed 用户可执行）。
5. 旧工程 `D:/2_study/ai全能开发/step4/ragproject/web/api/import_service.py` 可只读参考（仅看风格，新项目接口契约以本 PRD 为准）。

---

## 1. 你的使命

交付 `web/import_server/`：**管理员专用**的 FastAPI 应用（`uvicorn web.import_server.main:app`，本机默认 `:8001`，工作树开发用 `8101`）+ 原生 HTML/CSS/JS 导入页。负责：复用 `web/common/auth.py` 完成登录与角色门禁、文档列表/上传/粘贴/重新导入/删除/进度轮询/详情 API、`documents` 与 `import_tasks` 集合、以及适配层（`WORKFLOW_MODE=real|mock`）。

**成功标准**：admin 登录后能点选/拖拽/Ctrl+V 粘贴文件或粘贴文本，页面看到阶段进度（MinerU 解析→清洗→元数据→分块→向量化→入库），完成后详情能看到 MD 预览与 chunk 列表，能重导覆盖、删除清理；user 访问导入页被弹回检索页、调导入 API 403；`WORKFLOW_MODE=mock` 时无需 `processor/import_processor` 可用即可完整演示页面与 API；切 `real` 后与 Worker A 的 `processor.import_processor.service` 无缝对接。

---

## 2. 范围与非范围

| 做 | 不做 |
|---|---|
| `web/import_server/` FastAPI 应用 + 静态页（导入页，登录页用共享的） | MinerU 调用、解析/清洗/分块/向量化/写 chunks（Worker A） |
| 复用 `web/common/auth.py`：`build_auth_router()`、`require_admin`、`LOGIN_HTML` 等 | 重新实现 JWT/bcrypt/登录接口/登录页（共享层已提供） |
| 上传校验、原文存 MinIO、`documents`/`import_tasks` 落库 | 用户注册/用户管理/修改密码 |
| `BackgroundTasks` 调度 `run_import`、进度回调更新任务与文档状态 | 检索/对话/会话/反馈（Worker D） |
| 文档列表/详情/分块分页/重导/删除/任务查询 API | 评测脚本（supervisor） |
| 适配层 real / mock（`services/workflow_adapter.py`、`services/mock_adapter.py`） | 修改共享层/契约/依赖（缺能力走 CR） |

---

## 3. 所有权、Git 与分支

- 分支：`feat/import-server`（Orca 工作树，从 `main` Phase 0 提交切出）。
- 你拥有的路径（只提交这些）：
  ```text
  web/import_server/**
  tests/web/import_server/**
  docs/reports/import-server.md
  docs/change-requests/import-server.md
  ```
- 提交规范（`feat(import_server): ...`）；提交前 `git status` 自查无越界/无 `.env`/无临时文件。用 `uv run uvicorn web.import_server.main:app --host 127.0.0.1 --port 8101` 开发（避免与 Worker D 的 8102 冲突；`.env` 是你工作树本地副本，可改端口，不提交）；最终 `main` 集成用 `8001`。
- 不改 `pyproject.toml` / `utils/` / `config/` / `web/common/`；需要变更写 `docs/change-requests/import-server.md`，等 supervisor 在 `main` 处理，再 `git merge main`。
- 返工：合并 `main` 获取 `docs/rework/import-server.md`，修复后在报告写 `RW-xxx RESOLVED`；提交推送。
- 完成后写 `docs/reports/import-server.md`，提交并 push 分支，等 supervisor 评审合并。

### 建议结构

```text
web/import_server/
├── __init__.py
├── main.py                 # FastAPI 实例、lifespan（Mongo ping/建索引、MinIO ensure_bucket、适配层初始化）、
│                           #   include_router(build_auth_router())、挂载 /static/common 与 /static、注册页面与业务路由
├── routes/
│   ├── __init__.py
│   ├── pages.py            # GET /login（共享登录页 + 已登录 302）、GET /
│   ├── documents.py        # /api/documents* 与 /api/tasks/{id}
│   └── health.py?          # 或在 main 里写 GET /api/health（免登录）
├── services/
│   ├── __init__.py
│   ├── documents.py        # 文档/任务 Mongo 读写、校验、覆盖、列表、详情、删除
│   ├── tasks.py            # BackgroundTasks 执行器（逐文件顺序、progress_cb、结果落库）
│   ├── workflow_adapter.py # 适配层入口：按 WORKFLOW_MODE 选 real/mock
│   └── mock_adapter.py     # 仅开发自测的模拟工作流
├── schemas.py              # Pydantic 请求模型（paste 等）与序列化函数（UTC Z、Document/Message 等）
└── static/
    ├── index.html
    ├── app.css             # 导入页特有样式（引用 /static/common/base.css 的 tokens）
    └── app.js
```

---

## 4. 共享层用法（不要重复实现）

- `from config.settings import settings`：全部配置（端口、URL、Mongo/MinIO、`WORKFLOW_MODE`、`MAX_*`、`LANGFUSE_TRACE_URL_TEMPLATE` 等）。
- `from utils.mongo_utils import get_mongo_client, get_collection`：`users`（只读校验）、`documents`、`import_tasks`、`chunks`（只读）。
- `from utils.minio_utils import get_minio_client, ensure_bucket, original_key, normalized_md_key, get_bytes`：单桶 `settings.MINIO_BUCKET_NAME`；`original_key(doc_id, ext)` 返回 `originals/{doc_id}/original.{ext}`；`normalized_md_key(doc_id)` 返回 `markdown/{doc_id}/normalized.md`。
- `from web.common.auth import (build_auth_router, require_admin, require_user, get_optional_user, home_url, build_links, LOGIN_HTML, SHARED_STATIC_DIR)`：
  - `app.include_router(build_auth_router())` 自动提供 `/api/auth/login|logout|me`（行为见 `contracts/api.md`：admin 的 `home` 指向 `IMPORT_BASE_URL/`，user 指向 `RETRIEVAL_BASE_URL/`；`links` admin 含 `import`+`retrieval`，user 为 `{}`）。
  - `app.mount("/static/common", StaticFiles(directory=SHARED_STATIC_DIR), name="common-static")`；`GET /login`：已登录 admin → 302 `/`；已登录 user → 302 `RETRIEVAL_BASE_URL.rstrip('/') + '/'`；未登录 → `FileResponse(LOGIN_HTML)`。
  - 业务 API 依赖 `user: CurrentUser = Depends(require_admin)`：未登录 401 `{"detail":"未登录或登录已过期"}`、非 admin 403 `{"detail":"无权访问"}`（由共享层抛出，你不要重写）。
  - `GET /`：未登录 302 `/login`；user 302 `RETRIEVAL_BASE_URL/`；admin 返回 `static/index.html`。
- 启动 `lifespan`：`get_mongo_client().admin.command("ping")` 失败 fail fast；幂等建索引：`users.username` unique、`documents.filename_norm` unique、`documents (updated_at desc)`、`documents.status`、`import_tasks (doc_id, created_at desc)`；`ensure_bucket()`；校验 `settings.WORKFLOW_MODE in ("real","mock")`，非法启动报错。`chunks` 索引由 Worker A 建，你只读。
- `GET /api/health`（免登录）→ `{"status":"ok","service":"import-server"}`。

---

## 5. 数据与存储责任

### 5.1 `documents` 字段与默认值（新建时）

```json
{
  "_id": "<doc_id = uuid4().hex>",
  "filename": "<原始显示名（去路径）>",
  "filename_norm": "<NFKC 归一 + strip + 小写 + 空白折叠为单空格>",
  "file_type": "pdf|docx|doc|md|txt",
  "file_size": 12345,
  "sha256": "<hex>",
  "source": "upload|paste",
  "original_object_key": "originals/{doc_id}/original.{file_type}",
  "md_object_key": null,
  "status": "queued",
  "error": null,
  "title": "<文件名去扩展名>",
  "product_name": "<文件名去扩展名>",
  "product_type": "其他",
  "risk_level": "未知",
  "effective_date": null,
  "source_type": "other",
  "chunk_count": 0,
  "created_by": "<admin username>",
  "created_at": "<UTC now>",
  "updated_at": "<UTC now>"
}
```

- `filename_norm` 唯一索引，是「同一文档」判定键：同名（忽略大小写/全半角/空白）上传 = 覆盖更新，复用原 `doc_id`。
- `error`：`{"code": "...", "message": "..."}` 或 `null`。
- 覆盖更新时**保留**旧元数据（title/product_name/product_type/risk_level/effective_date/source_type/chunk_count/md_object_key）直到新导入成功再整体替换；`status` 置 `queued`、`error=null`、`updated_at` 更新；`filename/file_size/sha256/source/original_object_key/created_by/updated_at` 更新。
- 成功后用 `ImportResult.metadata` 6 键覆盖元数据，`chunk_count=result.chunk_count`，`md_object_key=result.md_object_key`。
- 失败时：`status="failed"`、`error={code,message}`；**不改**元数据/`md_object_key`；`chunk_count` 仅当 `error_code in {"MILVUS_WRITE_FAILED", "MONGO_WRITE_FAILED"}` 时置 0（索引阶段失败由工作流清理，旧版本不可用），其余失败保留旧值（索引前失败旧版本仍可检索）。

### 5.2 `import_tasks` 字段（新建时）

```json
{
  "_id": "<task_id = uuid4().hex>",
  "doc_id": "<doc_id>",
  "status": "queued",
  "stage": "queued",
  "progress": 0,
  "message": "排队中",
  "error": null,
  "trace_id": null,
  "created_by": "<admin username>",
  "created_at": "<UTC now>",
  "started_at": null,
  "finished_at": null,
  "duration_ms": null
}
```

- 状态流转：`queued` →（开始执行）`running` → `completed` / `failed`；`stage` 与 `documents.status` 同步为阶段枚举（`queued|converting|cleaning|metadata|chunking|embedding|indexing|completed|failed`）；进度映射（与 Worker A 契约一致）：0 / 10 / 30 / 40 / 50 / 55→85 / 90→98 / 100。
- 「进行中」判定：`status in ("queued", "running")`；同一文档同时只允许一个进行中任务。

### 5.3 MinIO

- 单桶 `settings.MINIO_BUCKET_NAME`（默认 `finrag-kb`）；启动 `ensure_bucket()`。
- 上传/粘贴时本服务把原始字节写到 `originals/{doc_id}/original.{file_type}`（`doc.original_object_key` 只存 key）；Content-Type：pdf `application/pdf`、md `text/markdown; charset=utf-8`、txt `text/plain; charset=utf-8`、doc/docx `application/octet-stream`。
- 详情 `md_preview`：用 `get_bytes(bucket, doc.md_object_key)` 取前 8000 字符；对象不存在/读取失败 → `md_preview=""` 并记日志，不 500。
- 删除时 MinIO 对象（`originals/{doc_id}/` 与 `markdown/{doc_id}/` 含图片）由 `delete_document(doc_id)`（适配层 → 工作流）负责，本服务不重复删。

### 5.4 时间与序列化

- 全部存 UTC aware `datetime`；API 输出 ISO 8601 UTC `Z` 格式（统一函数，如 `2026-12-21T07:30:00Z`）。
- 所有列表/详情响应字段名严格按 `contracts/api.md` 与第 7 节；不要多字段/少字段（`error` 原样输出 `null` 或 `{code,message}`）。

---

## 6. 适配层（并行开发关键）

```python
# services/workflow_adapter.py（内部按 settings.WORKFLOW_MODE 分发到 real / mock）
@dataclass
class ImportResultView:
    doc_id: str
    status: str                 # "completed" | "failed"
    chunk_count: int = 0
    md_object_key: str | None = None
    metadata: dict = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)
    error_code: str | None = None
    error_message: str | None = None
    duration_ms: int = 0
    trace_id: str | None = None

def run_import(doc_id, original_object_key, file_type, filename, task_id, progress_cb) -> ImportResultView: ...
def delete_document(doc_id) -> None: ...
```

- `real`：函数内**懒加载** `from processor.import_processor.service import run_import as _run_import, delete_document as _delete_document`；把返回对象按属性转成 `ImportResultView`（不要 `isinstance` 依赖对方 dataclass）；`ImportError`/模块未就绪抛 `RuntimeError("导入工作流模块未就绪：...")`，由执行器捕获为任务失败 `INTERNAL_ERROR`。
- `mock`：仅放在 `services/mock_adapter.py`，不访问 MinerU/BGE/Milvus/GPU，不写 `chunks` 或 MD 对象。`run_import` 按阶段 `time.sleep(0.2)` 调 `progress_cb`：`converting 10` → `cleaning 30` → `metadata 40` → `chunking 50` → `embedding 55/70/85` → `indexing 90/98`；返回 `ImportResultView(status="completed", chunk_count=3, md_object_key=None, metadata={...按文件名造合法枚举...}, duration_ms=..., trace_id=None)`；`delete_document` 空实现。
- 路由/服务层不得出现 `if WORKFLOW_MODE == "mock"` 分支；只在适配层入口切换。联调验收必须 `WORKFLOW_MODE=real`。

---

## 7. 导入执行器（`services/tasks.py`）

1. 上传/粘贴/重导成功后 `background_tasks.add_task(process_jobs, jobs)`；`jobs=[{doc_id, task_id, original_object_key, file_type, filename}]`。同一请求多文件在**一个**后台协程里**顺序**执行；不同请求可并行。
2. `process_jobs`（async）逐个 `await _run_one(job)`：
   - 先更新任务 `status="running"`、`started_at=now`、`message="开始导入"`（stage 仍为 `queued` 或首个回调推进）；文档保持 `queued` 直到首个回调。
   - `progress_cb(stage, progress, message)`（在工作流线程同步调用）：
     - 仅处理 `stage in {"converting","cleaning","metadata","chunking","embedding","indexing"}`（忽略 `completed` 等）；
     - 更新 `import_tasks`：`status="running"`、`stage`、`progress`、`message`；更新 `documents`：`status=stage`、`updated_at=now`；回调异常吞掉记日志。
   - 调 `await asyncio.to_thread(adapter.run_import, doc_id, original_object_key, file_type, filename, task_id, progress_cb)`。
   - 成功（`result.status == "completed"`）：更新任务 `completed/completed/100/"导入完成"/error=None/trace_id/finished_at/duration_ms`；更新文档 `completed/error=None/chunk_count/md_object_key/metadata 6 键/updated_at`。
   - 失败（`result.status == "failed"` 或异常）：异常转 `INTERNAL_ERROR` + `"导入过程发生未预期错误，请查看服务端日志"`（日志记堆栈）；更新任务 `failed/failed/当前进度/"导入失败"/error={code,message}/finished_at/duration_ms`；更新文档 `failed/error={...}/updated_at`，并按 5.1 规则处理 `chunk_count`。
3. `trace_url`：`task.trace_id` 非空且 `settings.LANGFUSE_TRACE_URL_TEMPLATE` 非空 → `template.replace("{trace_id}", trace_id)`；否则 `None`。

---

## 8. HTTP API 规格（全部需 admin，除 `/api/health` 与 `/login`）

> 响应/错误字段与 `contracts/api.md` 一致；以下为验收口径。

### 8.1 `GET /api/documents`
Query：`page`（默认 1 ≥1）、`page_size`（默认 20，1–100）、`status`（可选；非法值 → 400 `{"detail":"无效的状态筛选"}`）、`q`（可选；对 `filename`/`title`/`product_name` 不区分大小写子串匹配，转义正则元字符）。
响应 200：`{"items":[{"doc_id","filename","file_type","title","product_name","product_type","risk_level","status","chunk_count","error","file_size","updated_at"}], "total", "page", "page_size"}`；按 `updated_at` 降序（`_id` 兜底）。

### 8.2 `POST /api/documents/upload`
`multipart/form-data`，字段 `files`（可重复，1–`MAX_FILES_PER_REQUEST`）。

1. **整批校验（任何失败 → 400/409，不创建文档、不上传对象）**：
   - 数量 0 或超限 → 400 `{"detail":"文件校验失败","errors":[{"filename":"","reason":"一次最多上传 N 个文件"}]}`。
   - 每个文件：文件名取 basename（处理 `\` 与 `/`）、strip；空 →「文件名不能为空」；>120 字符 →「文件名过长（最多 120 字符）」；扩展名小写 ∈ `{pdf, docx, doc, md, txt}` 否则「不支持的文件类型，仅支持 .pdf / .docx / .doc / .md / .txt」；字节长度 0 →「文件内容为空」；> `MAX_UPLOAD_MB` →「文件超过 {N}MB 限制」。
   - 同批 `filename_norm` 重复 → 错误「同一批中存在同名文件：{filename}」。
   - 若任一 `filename_norm` 已存在文档且有 queued/running 任务 → **409** `{"detail":"文档「{filename}」正在导入中，请稍后再试"}`（立即返回）。
   - 统一 400 `{"detail":"文件校验失败","errors":[{"filename","reason"}]}`。
2. **写入**：生成/复用 `doc_id`（同名文档复用其 `doc_id` 覆盖更新）；`original_object_key = original_key(doc_id, ext)`；上传原始字节到单桶。MinIO 失败：尽力删除本批新上传对象（覆盖旧文档的对象不删），500 `{"detail":"文件存储失败，请稍后重试"}`。
3. **落库**：新建/覆盖更新 `documents`（覆盖保留旧元数据与 chunk_count/md_object_key，见 5.1）并插入 `import_tasks`（queued）。DB 失败：尽力清理新对象，500 `{"detail":"保存文档记录失败，请稍后重试"}`。
4. **调度**：`background_tasks.add_task(process_jobs, jobs)`。
5. 响应 **202**：`{"items":[{"doc_id","task_id","filename","status":"queued"}]}`（顺序同请求）。

### 8.3 `POST /api/documents/paste`
JSON `{"filename": Optional[str], "content": str}`。
- `content` 去首尾空白为空 → 400 `{"detail":"粘贴内容不能为空"}`；`len(content) > MAX_PASTE_CHARS` → 400 `{"detail":"粘贴内容过长（最多 200000 字符）"}`。
- `filename` 缺省/空 → `粘贴文本-{YYYYMMDD-HHmmss}.md`（服务器本地时间）；否则 basename + strip；末尾不是 `.md`（不区分大小写）则追加 `.md`；总长 >120 → 400 `{"detail":"文件名过长（最多 120 字符）"}`。
- 同名进行中 → 409（同 upload 文案）；已存在同名文档 → 覆盖更新复用 `doc_id`，`source="paste"`、`file_type="md"`，UTF-8 字节写 `originals/{doc_id}/original.md`。
- 其余同 upload：存 MinIO → 落库 → 调度 → 202 `{"doc_id","task_id","filename","status":"queued"}`。

### 8.4 `GET /api/documents/{doc_id}`
404 `{"detail":"文档不存在"}`。200：`{"document": {doc_id, filename, file_type, title, product_name, product_type, risk_level, status, chunk_count, error, file_size, source, sha256, effective_date, source_type, original_object_key, md_object_key, created_by, created_at, updated_at}, "md_preview": "前 8000 字符或空串", "latest_task_id": "最近任务 id 或 null"}`。

### 8.5 `GET /api/documents/{doc_id}/chunks`
Query `page`（默认 1）、`page_size`（默认 20，1–100）；文档不存在 404；按 `chunk_index` 升序；200 `{"items":[{"chunk_id","chunk_index","section_path","char_count","text"}], "total", "page", "page_size"}`。

### 8.6 `POST /api/documents/{doc_id}/reimport`
文档不存在 404；有进行中任务 409 `{"detail":"文档正在导入中，请稍后再试"}`；否则新建 queued 任务、文档 `status="queued"`/`error=null`/`updated_at=now`（保留旧元数据与 chunk_count），用现有 `original_object_key/file_type/filename` 调度；202 `{"doc_id","task_id","status":"queued"}`。

### 8.7 `DELETE /api/documents/{doc_id}`
不存在 404；进行中 409；`await asyncio.to_thread(adapter.delete_document, doc_id)` 异常 → 500 `{"detail":"删除文档数据失败，请稍后重试"}`（不删 Mongo 记录）；成功后删 `documents` 该文档 + `import_tasks.delete_many({"doc_id": doc_id})`；200 `{"ok": true}`。

### 8.8 `GET /api/tasks/{task_id}`
不存在 404 `{"detail":"任务不存在"}`；200 `{"task_id","doc_id","status","stage","progress","message","error","trace_id","trace_url","duration_ms"}`。

### 8.9 统一错误
401 `{"detail":"未登录或登录已过期"}`；403 `{"detail":"无权访问"}`；404/409 具体文案；500 通用中文（不暴露堆栈）；FastAPI 422 可保留，前端兼容显示通用提示。

---

## 9. 导入页前端规格（`web/import_server/static/`，原生 HTML/CSS/JS）

> 所有动态文本用 `textContent` / `createElement` 渲染，禁止把文件名/用户输入/MD 拼进 `innerHTML`。引用共享 `/static/common/base.css` 的设计 tokens 与公共样式，自己的 `app.css` 只写导入页布局与组件。

**`index.html` 顶栏**：品牌「FinRAG CS · 知识库导入」+ 导航（`导入工作台` 激活）；右侧 `前往检索 ↗`（`href` 取 `/api/auth/me` 返回的 `links.retrieval`）、`{username} · 管理员`、`退出登录`（POST `/api/auth/logout` → `/login`）。页面加载先 `GET /api/auth/me`：401 → `/login`；role 非 admin → `location.href = links.retrieval || '/'`。

**主区两栏（桌面优先，最小宽度 1024，窄屏纵向堆叠）**

1. **上传/粘贴卡片**（页签 `上传文件` / `粘贴文本`）：
   - 上传文件：拖拽区文案「点击选择文件、拖拽到此处，或 Ctrl+V 粘贴文件」+ 小字「支持 .pdf .docx .doc .md .txt，单文件 ≤20MB，一次最多 10 个，PDF/Word 由 MinerU 解析并统一转为 Markdown」。
     - 点击触发隐藏 `<input type="file" multiple accept=".pdf,.docx,.doc,.md,.txt">`；`dragover/dragenter` preventDefault + 高亮；`drop` 读取 `dataTransfer.files`。
     - `paste` 事件（拖拽区/document）：`clipboardData.files.length > 0` → 加入待传列表并 preventDefault；否则纯文本非空且焦点不在输入框/文本域 → 切到「粘贴文本」页签、填入文本框、提示「已粘贴文本内容」。
     - 待导入列表：文件名、大小格式化、移除按钮；前端即时校验类型/大小/数量；「开始导入」→ `FormData` 同名字段 `files` → `POST /api/documents/upload`。
     - 响应：202 清空列表并把每个任务加入进度区轮询；400 逐条展示 `errors` + toast；409 显示 `detail`；500/网络错 toast。
   - 粘贴文本：可选文件名（placeholder「留空自动生成 粘贴文本-日期时间.md」）+ 多行 textarea +「导入为 Markdown」；`POST /api/documents/paste`；202 清空、入进度区；错误显示 detail。
2. **导入进度卡片**（有待处理任务时显示/置顶）：
   - 每个任务：文件名、状态徽标（排队/进行中/已完成/失败）、**步骤条 6 步**：`MinerU 解析 → 清洗 → 元数据 → 分块 → 向量化 → 入库`（按 `stage` 映射：converting / cleaning / metadata / chunking / embedding / indexing）、百分比进度条、`message`、失败 `error.message`。
   - 轮询 `GET /api/tasks/{task_id}` 每 1000ms；`completed`/`failed` 停止该任务轮询；completed 刷新文档列表；失败任务保留可关闭。页面卸载清理定时器；刷新后不恢复轮询（可接受）。
3. **文档列表卡片**：
   - 工具条：搜索框（文件名/产品名，回车或 300ms 防抖）、状态下拉（全部 + 阶段枚举）、刷新按钮。
   - 表格列：文件名（title 完整名）、产品名、类型、风险等级、状态徽标、分块数、更新时间（本地 `YYYY-MM-DD HH:mm`）、操作（查看 / 重新导入 / 删除）。
   - 空状态「还没有文档，先在上方上传一份产品公告吧」；分页（上一页/下一页/总数）。
   - 操作：查看打开详情弹窗；重新导入 POST 后加入进度区并刷新；删除 `confirm("确定删除《文件名》？将同时清理其分块、图片与向量，且不可恢复。")` → DELETE → 成功 toast + 刷新；409/500 显示 detail；进行中的文档按钮禁用或提示。
4. **文档详情弹窗**：
   - 头部文件名 + 状态徽标 + 关闭；元数据区（标题、产品名、类型、风险等级、生效日期/`—`、来源类型、文件类型/大小、chunk 数、创建人、更新时间、错误信息若有）。
   - Markdown 预览：可滚动 `<pre>`（`textContent = md_preview`，最大高度约 320px；空显示「暂无 Markdown 预览」）。
   - 分块列表：`GET /api/documents/{doc_id}/chunks?page=&page_size=20`；每项 `#chunk_index`、`section_path`、`{char_count} 字`、正文（前 200 字 + 展开/收起）；底部分页。
   - 底部操作：重新导入 / 删除 / 关闭。
5. **Toast**：右上角，成功/错误，3 秒自动消失；错误可手动关闭。

**视觉**：按 `contracts/ui-spec.md` 与共享 `base.css` tokens（主色 `#1D4ED8`、海军蓝顶栏、背景 `#F5F7FB`、白卡片圆角 12px、进行中蓝 / 完成绿 / 失败红 / 排队灰；中文字体栈）；按钮 hover/disabled、focus 轮廓；窄屏不横向溢出。

---

## 10. 配置、依赖与运行

- 配置只用 `config.settings.settings`；不硬编码端口/地址/密钥；不直接读 `.env`。
- 依赖统一在根 `pyproject.toml`（`fastapi[standard]` 已含 uvicorn/python-multipart，另有 pymongo/minio/PyJWT/bcrypt 等）；**不要写 requirements.txt**；缺包走 CR。
- 启动（仓库根）：`uv run uvicorn web.import_server.main:app --host 127.0.0.1 --port 8001`（工作树开发用 `--port 8101`）。
- Python 3.11 兼容。

---

## 11. 测试要求

- 离线单测（`uv run pytest tests/web/import_server -m "not integration"`，用 FastAPI `TestClient` + monkeypatch/临时替身，不依赖真实 MinerU/BGE/GPU；可连本地或测试替身 Mongo）：
  - 鉴权与门禁：`/api/documents` 未登录 401、user 403（通过共享 `build_auth_router` + 假 users）；`GET /` 未登录 302 `/login`、user 302 检索 URL、admin 200；`GET /login` 行为。
  - 上传校验：数量超限、扩展名非法、空文件、超大小、同批同名 → 400 且不产生文档；同名进行中 409；文件名归一与 basename；paste 默认文件名/补 `.md`/超长/为空。
  - 执行器（mock 适配器）：`process_jobs` 按阶段更新任务/文档，完成时字段完整；失败结果与异常映射 `failed/INTERNAL_ERROR`；回调忽略 `completed`；`chunk_count` 清零规则。
  - API：文档列表分页/搜索/状态筛选；详情 `md_preview`/`latest_task_id`；chunks 分页；reimport；delete 调用适配层并删记录；tasks 序列化与 `trace_url` 拼装。
- 集成测试（`-m integration`，按条件 skip）：
  - `WORKFLOW_MODE=mock` 启动真实服务走登录→上传 txt→轮询 completed→列表/详情/重导/删除/退出。
  - `WORKFLOW_MODE=real`（需 Worker A 合并 + MinerU token + 本机 BGE + 本机 VM `192.168.10.50` 依赖）走真实 PDF 上传→completed→详情 MD 预览与 chunks→重导不翻倍→删除后检查 MinIO/Mongo/Milvus 清理；若 A 尚未就绪 skip 并说明。

---

## 12. 验收清单（逐项自检，写入 `docs/reports/import-server.md`）

- [ ] 仓库根 `uv run uvicorn web.import_server.main:app --host 127.0.0.1 --port 8001` 可启动；`/api/health` 返回 `{"status":"ok","service":"import-server"}`。
- [ ] `/login` 使用共享登录页；admin 登录跳导入页；user 登录跳检索页；错误密码提示；Cookie 属性/登出正确；未登录访问 `/`→302 `/login`；user 访问 `/`→302 检索页；未登录 API 401；user 调 `/api/documents*` 403。
- [ ] `GET /api/documents` 分页/排序/状态/搜索/字段完整；非法筛选行为正确。
- [ ] 上传支持点选/拖拽/Ctrl+V；整批校验失败 400 不创建任何文档/对象；同名进行中 409。
- [ ] 同名覆盖复用 `doc_id`，旧元数据与 chunk_count 保留至成功；成功后元数据 6 键/chunk_count/md_object_key 更新；失败按 5.1 规则处理。
- [ ] 粘贴文本生成 `.md` 文档并入库；文件名缺省/补 `.md`/超长/空内容处理正确。
- [ ] 执行器经 `asyncio.to_thread` 调适配层；`progress_cb` 实时更新阶段/进度（10/30/40/50/55→85/90→98）；回调异常不影响导入；异常兜底 `INTERNAL_ERROR` 不泄露堆栈。
- [ ] 任务完成/失败字段完整；详情 `document + md_preview(≤8000) + latest_task_id`；MD 读取失败不 500；chunks 按 `chunk_index` 升序分页。
- [ ] 重导：进行中 409；成功新建任务复用原对象；删除：进行中 409；调 `delete_document` 后删 documents + import_tasks；适配层异常 500 且不删记录。
- [ ] `GET /api/tasks/{id}` 字段完整；`trace_url` 仅在 `trace_id` 与模板都存在时生成。
- [ ] 导入页完整实现第 9 节交互（页签、三入口上传、粘贴文本、6 步进度条 + 1s 轮询、列表/搜索/筛选/分页、详情弹窗、MD 预览、chunk 分页、重导、删除确认、退出、跳检索、toast）；动态内容防 XSS。
- [ ] 视觉符合 `contracts/ui-spec.md` 与共享 `base.css`；≥1024 正常，窄屏不横向溢出。
- [ ] `WORKFLOW_MODE=mock` 页面全流程可演示（无需 Worker A）；`real` 模式真实调用 `processor.import_processor.service.run_import/delete_document` 并跑通（或记录 A 未就绪时的阻塞）。
- [ ] 离线单测通过；集成测试记录结果；`git diff --name-only` 只含所有权路径。
- [ ] 未改共享层/契约/`pyproject.toml`/`.env`/其他子树；未打印密钥。
- [ ] 分支已提交并推送；`docs/reports/import-server.md` 已写。

---

## 13. 协作与交付

- 开始：读契约与共享层 → 确认在 `feat/import-server` 分支 → 用 mock 适配器先跑通页面与接口。
- 契约/共享层缺口：写 `docs/change-requests/import-server.md`；依赖未就绪（A 未合并、MinerU/BGE 问题）先用 mock 推进并记录。
- 返工：合并 `main` 获取 `docs/rework/import-server.md`，修复后在报告写 `RW-xxx RESOLVED`。
- 完成：写 `docs/reports/import-server.md`（模板同 Worker A：交付摘要 / 文件清单 / 运行方式 / 测试与验证结果 / 契约偏差与 CR / 验收自检表 / 对接说明），附 mock 与 real 两种模式验证结果；提交推送分支。

---

## 14. 禁止事项与常见坑

- 不重新实现 JWT/bcrypt/登录接口/登录页：一律用 `web/common/auth.py` 与共享静态文件；`web/common/` 缺能力走 CR。
- 不在路由层写 `if WORKFLOW_MODE == "mock"` 分支；只在适配层入口切换；mock 代码只在 `mock_adapter.py`。
- 不在导入服务里写 MinerU 调用/解析/分块/向量化，也不直接读写 Milvus（删除由 `delete_document` 完成）；不写 `chunks` 集合（只读）。
- 上传校验必须在创建任何文档/上传任何对象之前整批完成；不要把「部分成功」当默认。
- `BackgroundTasks` 在响应后执行；`process_jobs` 必须捕获所有异常。
- `progress_cb` 在工作流线程里同步调用：不要用 `asyncio` API，直接同步更新 Mongo（pymongo 线程安全）。
- 同一请求多文件顺序执行；同文档并发保护靠「进行中任务」校验（queued/running）。
- 浏览器 `Ctrl+V` 粘贴文件依赖 `clipboardData.files`；拿不到时静默；纯文本走粘贴文本页签。
- 时间必须 UTC aware；API 统一 `Z`；`file_size` 用字节。
- 前端禁止 `innerHTML` 拼文件名/MD/chunk；XSS 防护是验收项。
- 开发工作树用 `8101`，别和 Worker D 抢端口；`.env` 不提交。
- 不要用 Python 3.12+ 独有语法。
