# Worker C 交付报告 · 导入服务端（`web/import_server`）

> 角色：Worker C（Import Server）　｜　分支：`feat/import-server`　｜　契约基线：v1.4（易方达品牌 / 导入页改版）　｜　最后更新：2026-12-21

## 1. 交付摘要

- 交付管理员专用 FastAPI 应用 `web.import_server.main:app` + 原生 HTML/CSS/JS 导入页（`/`），复用共享 `web/common/auth.py` 与 `web/common/static/*`，未重写登录/JWT/Cookie/登录页。
- 已实现接口：`GET /api/health`（免登录）、`GET /login`、`GET /`、`GET /api/documents`、`POST /api/documents/upload`、`POST /api/documents/paste`、`GET /api/documents/{doc_id}`、`GET /api/documents/{doc_id}/chunks`、`POST /api/documents/{doc_id}/reimport`、`DELETE /api/documents/{doc_id}`、`GET /api/tasks/{task_id}`。
- 数据职责：读写 `documents` / `import_tasks`，只读 `chunks`；同名 `filename_norm` 覆盖复用 `doc_id`，保留旧元数据/`chunk_count`/`md_object_key` 直至新导入成功；失败按 PRD 5.1 执行 `chunk_count` 清零规则。
- 执行器：`BackgroundTasks` 调度 `process_jobs`，同一请求多文件顺序执行；`await asyncio.to_thread(adapter.run_import, ...)` 调用工作流；同步 `progress_cb` 更新任务/文档阶段进度；异常兜底 `INTERNAL_ERROR` 且不泄露堆栈。
- 适配层：`services/workflow_adapter.py` 是唯一按 `WORKFLOW_MODE` 分发的入口；`real` 懒加载 `processor.import_processor.service` 并做属性转换，`mock` 仅在 `services/mock_adapter.py`，不访问 MinerU/BGE/Milvus/GPU，不写 `chunks` 与 MD 对象。
- 前端：原生三入口上传（点选/拖拽/Ctrl+V 文件）、粘贴文本、6 步进度条 + 1s 轮询、文档搜索/状态筛选/分页、详情弹窗（元数据、Markdown 预览、chunk 分页/展开）、重导/删除确认/退出/跳检索/toast；所有动态内容使用 `createElement` + `textContent`，无 `innerHTML` 拼接。
- 已同步 `origin/main`（Worker A/B/D 合并、契约 v1.3、种子语料 23/23 导入），完成 **real 模式真实联调**（上传→completed→详情 MD/chunks→重导不翻倍→删除清理）与 **RW-001**（`effective_date` 初始值 `""`）修复。

## 2. 文件清单

```text
web/import_server/
├── __init__.py
├── main.py                    # FastAPI 实例、lifespan（Mongo ping、索引、ensure_bucket、模式校验）、静态挂载、/api/health、异常处理
├── errors.py                  # ApiError（detail + 可选 errors）
├── schemas.py                 # PasteRequest、iso_z、文件名归一、Document/Task/Chunk 序列化、trace_url
├── routes/
│   ├── __init__.py
│   ├── pages.py               # GET /login、GET /
│   └── documents.py           # /api/documents* 与 /api/tasks/{id}（全部 require_admin）
├── services/
│   ├── __init__.py
│   ├── documents.py           # 整批校验、覆盖入库、列表/详情/分块/重导/删除、MinIO 清理
│   ├── tasks.py               # process_jobs / _run_one、progress_cb、成功/失败落库
│   ├── workflow_adapter.py    # ImportResultView、real/mock 分发、real 懒加载与属性转换
│   └── mock_adapter.py        # 开发模拟工作流（阶段 10/30/40/50/55-70-85/90-98，0.2s 间隔）
└── static/
    ├── index.html
    ├── app.css                # 导入页样式（依赖 /static/common/base.css tokens）
    └── app.js                 # 页面交互、轮询、详情、toast、防 XSS 渲染

tests/web/import_server/
├── conftest.py                # 内存假 Mongo/MinIO、种子用户、登录/文档/任务/分块 fixture
├── test_auth_pages.py         # 登录/登出/门禁/页面重定向/静态资源/前端禁用动态 HTML 检查
├── test_upload.py             # 上传校验、整批不落库、覆盖、MinIO/DB 失败清理与 409
├── test_paste.py              # 粘贴文本校验、默认/补 .md/超长/覆盖
├── test_tasks_executor.py     # 阶段进度、asyncio.to_thread、失败/异常映射、chunk_count 规则、回调异常吞掉
├── test_adapter.py            # mock 阶段序列与合法元数据；real 懒加载、缺失报错、外部对象属性转换
├── test_documents_api.py      # 列表/详情/chunks/重导/删除/tasks/trace_url
├── test_lifecycle.py          # lifespan 索引/桶/模式校验/ping fail fast
├── test_integration.py        # @integration：mock 全流程（真实 Mongo/MinIO）与 real 全流程（等 A 合并）
└── （无测试专属共享层改动）

docs/reports/import-server.md
docs/change-requests/import-server.md
```

## 3. 运行方式

- 工作树开发（mock 演示）：
  ```powershell
  $env:WORKFLOW_MODE="mock"
  uv run uvicorn web.import_server.main:app --host 127.0.0.1 --port 8101
  ```
  访问 `http://127.0.0.1:8101/`（未登录会 302 `/login`），演示账号 `admin`，密码见 README / `.env`（不在此记录）。
- `main` 集成端口固定 `8001`：去掉 `WORKFLOW_MODE` 覆盖或设为 `real` 后执行 `uv run uvicorn web.import_server.main:app --host 127.0.0.1 --port 8001`。
- 测试：
  ```powershell
  uv run pytest tests/web/import_server -m "not integration"
  uv run pytest tests/web/import_server/test_integration.py -m integration
  uv run pytest tests/web/import_server/test_integration.py -m integration -k real
  ```
- 说明：本机执行验证时 DSH 沙箱拒绝写 `uv` 缓存锁（`C:\Users\20165\AppData\Local\uv\cache\.lock`），因此验证命令改用项目共享虚拟环境的 `python -m uvicorn ... --port 8101` / `python -m pytest ...`；入口、参数、端口与配置均与上一条命令一致。未提交 `.env`。

## 4. 测试与验证结果

### 4.1 离线单测（mock/替身，不依赖真实 MinerU/BGE/GPU）

- 命令：`python -m pytest tests/web/import_server -m "not integration" -q -p no:cacheprovider`
- 结果：**84 passed, 2 deselected**（2 个为 `integration` 用例；RW-001 修复后新增 1 条 effective_date 字符串用例）。
- 覆盖点：
  - 鉴权与门禁：未登录 401、user 403、`/login` 共享页、`/` 与 `/login` 的 admin/user/未登录 302/200、Cookie 属性与登出；全部业务路由逐一验证 401/403。
  - 上传：数量 0/超限、扩展名、空文件、超大小、同批重名（含大小写/空白/全角归一）、basename、整批失败无文档/无对象、同名进行中 409、同名覆盖复用 `doc_id` 并保留旧元数据、5 种扩展名 Content-Type、MinIO 失败清理新对象、DB 失败回滚新对象。
  - 粘贴：空/纯空白、超长（动态 N）、默认 `粘贴文本-YYYYMMDD-HHmmss.md`、缺 `.md` 补全/大小写不重复追加、路径 basename、超长文件名、同名进行中 409、覆盖复用且 `source=paste`。
  - 执行器：阶段回调 10/30/40/50/55-85/90-98 更新任务与文档、忽略 `completed` 回调、失败结果与异常映射 `failed/INTERNAL_ERROR`（不泄露异常消息/堆栈）、`chunk_count` 仅在 `MILVUS_WRITE_FAILED` / `MONGO_WRITE_FAILED` 清零、`asyncio.to_thread` 调用、回调 DB 异常被吞掉、多文件顺序执行。
  - 适配层：mock 9 次回调阶段序列与 `ImportResultView`（`chunk_count=3`、`md_object_key=None`、合法枚举元数据、`duration_ms`）；real 懒加载缺失时报 `RuntimeError("导入工作流模块未就绪：...")`；注入假外部模块验证属性转换（不依赖对方 dataclass）与 `delete_document` 委托。
  - API：列表分页/排序/状态筛选/非法筛选 400/大小写不敏感搜索/正则元字符转义/字段精确集合；详情字段精确集合、`md_preview` 截断 8000、读取失败返回空串且 200、`latest_task_id`；chunks 升序分页与 404；reimport 409/202/保留元数据/新任务复用原对象；delete 404/409/调用适配层/删文档与任务/仅删 `originals/`（`markdown/` 归工作流）/适配层异常 500 不删记录；tasks 字段与 `trace_url` 生成/为空条件。
  - 生命周期：`users.username`/`documents.*`/`import_tasks.*` 索引创建、`ensure_bucket`、Mongo ping 失败启动失败、非法 `WORKFLOW_MODE` 启动失败。
  - 前端静态检查：`app.js` 不含 `innerHTML`/`outerHTML`/`insertAdjacentHTML`/`document.write`；`node --check web/import_server/static/app.js` 通过；HTML 含共享 `base.css` 与要求文案。
  - RW-001：新建 queued 文档 `effective_date` 初始为 `""`；详情接口对 queued、completed 与历史 `null` 记录均返回字符串（`""` / `YYYY-MM-DD`）；完成元数据 `None` 归一为 `""`。

### 4.2 集成测试（`-m integration`，真实基础设施）

- 命令：`python -m pytest tests/web/import_server/test_integration.py -m integration -k real -q -p no:cacheprovider`
- 结果：**2 passed in 109.31s**（`-k real` 同时命中 `test_mock_mode_full_flow_against_real_infra` 与 `test_real_mode_full_flow_with_worker_a`，两者均通过；`test_integration.py` 中 2 个 integration 用例在合并 Worker A 后全部通过）。
  - `test_mock_mode_full_flow_against_real_infra`：真实 MongoDB（`finance_rag`）与 MinIO（`finrag-kb`）下走 admin 登录 → 上传 txt（202）→ 任务 completed → 列表/详情 → reimport completed → 删除文档（404 校验）→ 登出；测试后无残留。
  - `test_real_mode_full_flow_with_worker_a`（Worker A 已合并）：取 `data/seed/` 最小 PDF（`华夏上证科创板50成份交易型开放式指数证券投资基金-基金产品资料概要更新-20260529.pdf`）以唯一文件名 `itest-real-*.pdf` 上传 → 202 → 轮询任务 **completed**（真实 MinerU 解析 → 清洗/元数据/分块 → 本地 BGE-M3 → Mongo `chunks` + Milvus）→ 详情 `status=completed`、`md_preview` 非空、`chunk_count>0`、chunks 总数与 `chunk_count` 一致 → `reimport` 后 chunks 总数与首次相等（不翻倍）→ `DELETE` 返回 `{"ok":true}` 且详情 404；随后校验 Mongo `chunks` 该 `doc_id` 为 0、MinIO `originals/{doc_id}/` 与 `markdown/{doc_id}/` 前缀均为空 → **通过**。
  - **沙箱说明**：首次在 workspace-write 沙箱内运行该用例时，Worker A 在 `temp-files/<doc_id>/tmp*` 创建临时目录后被同一 DSH 沙箱拒绝访问，解压报 `MINERU_ZIP_INVALID/PermissionError`（非业务/代码缺陷）；放宽文件沙箱后同一用例 2 passed。失败遗留的 `temp-files/<doc_id>/` 临时目录已清理。
- **测试后真实数据核对**：`documents=23`（全部 `completed`）、`import_tasks=23`、`chunks=1114`；MinIO `originals=23`、`markdown=299`（23 normalized + 276 images）；无 `itest-*` 文档或对象；Milvus `query` 可查询实体 **1114**（23 个 doc_id）与 Mongo `chunks` 一致。注：`get_collection_stats().row_count` 为 **1138**，包含本次测试增删 24 行产生的 tombstone（Milvus 删除后待 compaction 回收），实际可查询实体无多余 doc_id，非遗留数据。

### 4.3 运行态验证（端口 8101）

1. **`WORKFLOW_MODE=mock` 全流程（真实 Mongo/MinIO + 实际 uvicorn 进程）**：
   - `/api/health` → `{"status":"ok","service":"import-server"}`。
   - 未登录 `/` → 302 `/login`；`/login` 为共享登录页；`/static/common/base.css`、`/static/app.css`、`/static/app.js` 200。
   - admin 登录成功且 `/api/auth/me` 返回 `role=admin`、`links.retrieval`；user 调 `/api/documents` → 403 且访问 `/` → 302 检索首页。
   - 上传唯一 txt → 202；轮询 `GET /api/tasks/{id}` 9 次，观察 `queued → converting → cleaning → metadata → embedding → indexing → completed` 与中间进度值；最终 `completed/100/error=null`。
   - 详情 `document.status=completed`、`chunk_count=3`、`latest_task_id` 正确、`md_preview=""`（mock 不写 MD）；列表搜索命中；chunks 返回空列表；reimport 202 并轮询 completed；DELETE 返回 `{"ok":true}` 且详情 404；登出后 `/api/auth/me` 401。结果：**PASS**。
2. **`WORKFLOW_MODE=real` 全流程（同步 main + Worker A 合并后）**：
   - 通过 `test_real_mode_full_flow_with_worker_a` 在真实应用 lifespan + 真实 Mongo/MinIO/Milvus/BGE/MinerU/DashScope 上验证：真实 PDF 上传 → completed → 详情 MD 预览与 chunks → 重导不翻倍 → 删除后 Mongo/MinIO/Milvus 清理（结果见 §4.2）。此前“Worker A 未合并时 real 适配分派失败映射 `INTERNAL_ERROR`”的探针结论已被合并后的真实成功链路取代。
   - 另外对真实库种子文档做详情 API 检查：`effective_date` 为字符串（`""` 或 `YYYY-MM-DD`），无 `null` 输出。
3. **前端语法与安全检查**：`node --check web/import_server/static/app.js` 通过；静态 grep 无动态 HTML 注入 API。

### 4.4 验证限制说明

- 未执行浏览器自动化截图/点击走查：本会话 Orca 内置浏览器连接被沙箱拒绝（EPERM），且环境未安装 Playwright/Selenium，Edge headless 调试端口未成功建立。前端行为已通过静态检查、接口全流程与代码走查覆盖；视觉/响应式按 `contracts/ui-spec.md` 与 `base.css` tokens 实现（≥1024 双栏、<1024 纵向堆叠、表格横向滚动、窄屏弹窗全宽）。该项为非阻塞验证限制，非功能缺失。

## 5. 契约偏差与 CR

- 未修改 `contracts/`、`config/`、`utils/`、`web/common/`、`pyproject.toml`、`.env`、`docs/prds/`、`data/seed/`；无共享层能力缺口。
- 3 条 CR 已由 Supervisor 在 `contracts/CHANGELOG.md` v1.3 裁决，详见 `docs/change-requests/import-server.md`：
  1. **CR-001（APPROVED，同 Worker A CR-1）**：v1.3 契约明确 `originals/{doc_id}/` 清理主责在 import_server，`delete_document` 同时幂等兜底；本服务实现已是“适配层成功后 `delete_prefix(originals/{doc_id}/)` + 删 Mongo 记录”，**无需改代码**；real 联调验证清理通过。
  2. **CR-002（REJECTED）**：按 PRD 04 §9.3 仅删除需二次确认，重新导入直接 POST；`ui-spec.md` §3.4 已更新；本服务前端已一致，**无需改代码**。
  3. **CR-003（REJECTED）**：保持 PRD 04 §8.2 原文（0 个与超限共用 `reason="一次最多上传 N 个文件"`）；本服务后端已一致，**无需改代码**。
- **RW-001（由 CR-2 裁决触发）**：`documents.effective_date` 初始值 `None → ""`、详情序列化恒为字符串；已修复并在 §9 记录 `RW-001 RESOLVED`。

## 6. 验收自检表（PRD §12）

| # | 验收项 | 结果 | 证据 |
|---|---|---|---|
| 1 | 仓库根 `uv run uvicorn web.import_server.main:app --host 127.0.0.1 --port 8001` 可启动；`/api/health` 返回 `{"status":"ok","service":"import-server"}` | ✅ | 同一 ASGI 入口在 8101 实跑启动成功、`/api/health` 校验通过；沙箱限制下用共享 venv `python -m uvicorn` 等价启动（见 §3） |
| 2 | `/login` 共享登录页；admin→导入页、user→检索页；错误密码提示；Cookie 属性/登出；未登录 `/`→302 `/login`；user `/`→302 检索；未登录 API 401；user API 403 | ✅ | `test_auth_pages.py`（共享 HTML、Cookie HttpOnly/SameSite/Path/无 Secure、登出 401、重定向、逐路由 401/403）+ 8101 实跑 |
| 3 | `GET /api/documents` 分页/排序/状态/搜索/字段完整；非法筛选行为正确 | ✅ | `test_list_documents_*`（12 字段精确集合、`updated_at` 降序、分页、`status` 枚举校验 400、转义正则、大小写不敏感） |
| 4 | 上传支持点选/拖拽/Ctrl+V；整批校验失败 400 不创建文档/对象；同名进行中 409 | ✅ | 前端 `index.html`/`app.js` 三入口与 `paste` 事件；`test_upload.py`（含 `fake_store.objects == {}` 与 409） |
| 5 | 同名覆盖复用 `doc_id`，旧元数据与 `chunk_count` 保留至成功；成功后 6 键/`chunk_count`/`md_object_key` 更新；失败按 5.1 处理 | ✅ | `test_upload_same_name_override_*`、`test_executor_progress_callbacks_*`、`test_executor_failed_result_and_chunk_count_rules`；RW-001：新建/详情 `effective_date` 恒为字符串（`test_document_detail_effective_date_is_always_string`） |
| 6 | 粘贴文本生成 `.md` 文档；文件名缺省/补 `.md`/超长/空内容处理正确 | ✅ | `test_paste.py`（6 组文件名、默认正则、空/超长、覆盖复用、MinIO UTF-8 字节） |
| 7 | 执行器经 `asyncio.to_thread` 调适配层；`progress_cb` 实时更新 10/30/40/50/55→85/90→98；回调异常不影响导入；异常兜底 `INTERNAL_ERROR` 不泄露堆栈 | ✅ | `test_executor_uses_asyncio_to_thread`、`test_executor_progress_callbacks_*`、`test_executor_swallows_progress_callback_exceptions`、`test_executor_exception_maps_internal_error_without_leaking_stack` |
| 8 | 任务完成/失败字段完整；详情 `document + md_preview(≤8000) + latest_task_id`；MD 读取失败不 500；chunks 升序分页 | ✅ | `test_executor_*`、`test_document_detail_*`（9000 字截断 8000、读失败空串 200、缺失 404）、`test_chunks_*` |
| 9 | 重导：进行中 409；成功新建任务复用原对象；删除：进行中 409；调 `delete_document` 后删 documents+import_tasks；适配层异常 500 且不删记录 | ✅ | `test_reimport_*`、`test_delete_document_*`；CR-001 v1.3：本服务保留 `originals/` 主责清理、工作流兜底双保险幂等；real 联调删除后 Mongo/MinIO/Milvus 清理通过 |
| 10 | `GET /api/tasks/{id}` 字段完整；`trace_url` 仅在 `trace_id` 与模板都存在时生成 | ✅ | `test_task_endpoint_fields_and_trace_url`、`test_task_error_serialization` |
| 11 | 导入页完整实现第 9 节交互；动态内容防 XSS | ✅ | `index.html`/`app.css`/`app.js` 实现页签、三入口、粘贴、6 步进度+1s 轮询、列表/搜索/筛选/分页、详情/MD/chunk 分页/展开、重导、删除 confirm、退出、跳检索、toast；`test_frontend_has_no_dynamic_html_injection` 与 grep 无动态 HTML API |
| 12 | 视觉符合 `contracts/ui-spec.md` 与共享 `base.css`；≥1024 正常，窄屏不横向溢出 | ✅（静态验证） | 引入 `/static/common/base.css` 复用 tokens/`.btn/.badge/.form-field`；`app.css` 媒体查询 1023/767、`min-width:0`、表格 `overflow-x:auto`、弹窗全宽；未做浏览器截图自动化（§4.4） |
| 13 | `WORKFLOW_MODE=mock` 页面全流程可演示（无需 A）；`real` 真实调用 `processor.import_processor.service.run_import/delete_document` 并跑通 | ✅ | mock 集成测试 + 8101 实跑全流程 PASS；**real 集成测试 2 passed（真实 PDF→completed→MD/chunks→重导不翻倍→删除清理，109.31s）**；见 §4.2 |
| 14 | 离线单测通过；集成测试记录结果；`git diff --name-only` 只含所有权路径 | ✅ | 离线 **84 passed / 2 deselected**；集成（`-m integration -k real`）**2 passed**（109.31s）；提交路径仅 `web/import_server/**`、`tests/web/import_server/**`、`docs/reports/import-server.md`、`docs/change-requests/import-server.md` |
| 15 | 未改共享层/契约/`pyproject.toml`/`.env`/其他子树；未打印密钥 | ✅ | `git diff --name-only main...HEAD` 仅所有权路径；`.env` 未跟踪未提交；报告/日志不含密钥值 |
| 16 | 分支已提交并推送；`docs/reports/import-server.md` 已写 | ✅ | 见最终 git 提交记录与 `origin/feat/import-server` 推送记录 |

## 7. 对接说明

- **与 Worker A（`processor.import_processor.service`）**：
  - 接口：`run_import(doc_id, original_object_key, file_type, filename, task_id, progress_cb) -> ImportResult`；`delete_document(doc_id) -> None`。适配层按属性读取 `status/chunk_count/md_object_key/metadata/warnings/error_code/error_message/duration_ms/trace_id`，不依赖对方 dataclass 类型。
  - 进度：适配层把 `progress_cb(stage, progress, message)` 原样传入；执行器只接受 `converting|cleaning|metadata|chunking|embedding|indexing` 并落库同步 `documents.status`，忽略 `completed`；完成时由 import_server 写 `completed/100`。
  - 错误口径：业务失败返回 `status="failed"` + `error_code/error_message`（`MILVUS_WRITE_FAILED`/`MONGO_WRITE_FAILED` 会让 import_server 把 `chunk_count` 清 0）；未捕获异常/模块未就绪统一映射为 `INTERNAL_ERROR` + 通用中文提示。
  - 删除职责（v1.3 CR-1/CR-001）：`delete_document(doc_id)` 负责 Mongo `chunks`、Milvus、MinIO `markdown/{doc_id}/`，并幂等兜底清理 `originals/{doc_id}/`；`originals/{doc_id}/` 清理**主责在 import_server**（本服务在 `delete_document` 成功后调用 `delete_prefix`），`documents`/`import_tasks` 由 import_server 删除；本服务对工作流兜底删除保持幂等，无冲突。
  - 合并后验收：已在合并 Worker A 后执行 `python -m pytest tests/web/import_server/test_integration.py -m integration -k real`（2 passed），真实 PDF 上传 → completed → 详情 MD/chunks → 重导不翻倍 → 删除后校验 Mongo/MinIO/Milvus 清理全部通过。
- **与前端/共享层**：登录与角色门禁全部走共享 `web/common/auth.py`；顶栏「前往检索」取 `/api/auth/me` 的 `links.retrieval`；静态路径 `/static/common/*`（共享）与 `/static/*`（导入页）已挂载。

## 8. 未解决阻塞与后续

1. **Worker A 未合并阻塞：已解决**。已 `git merge origin/main`（fast-forward 到 `db8bcbc`，包含 Worker A/B/D 合并、契约 v1.3、种子语料 23/23 导入）；real 模式集成测试 **2 passed**，真实 PDF 完整链路通过，且测试后无数据/对象残留。
2. **RW-001：已解决**（详见 §9），待 supervisor 复验后在 `docs/reports/supervisor.md` 写 `VERIFIED`。
3. **CR-001 / CR-002 / CR-003：已裁决并同步**：CR-001 APPROVED（v1.3 双保险幂等清理，本服务实现符合）；CR-002 / CR-003 REJECTED（保持 PRD 04 原文，本服务已一致，无代码改动）。
4. **非阻塞备注**：
   - 浏览器自动化截图/点击走查仍未执行（沙箱限制，见 §4.4）；已在真实服务接口层完成 mock + real 全流程验证。
   - 真实集成测试删除后在 Milvus `get_collection_stats().row_count` 有 24 行 tombstone 增量（`1138` vs 可查询实体 `1114`），待 Milvus compaction 回收；`query` 实际实体与 Mongo `chunks` 完全一致（1114/23 docs），非遗留数据。

## 9. RW-001 RESOLVED

- **返工单**：`docs/rework/import-server.md` RW-001（CR-2 裁决：`effective_date` 未知统一 `""`，不使用 `null`）。
- **改动文件**：
  - `web/import_server/services/documents.py`：新建文档 `"effective_date": None` → `""`。
  - `web/import_server/schemas.py`：`serialize_document_detail` 的 `effective_date` 改为 `doc.get("effective_date") or ""`（兼容历史 `null` 记录，输出恒为字符串）。
  - `web/import_server/services/tasks.py`：导入成功写入 6 键元数据时，`effective_date` 若为 `None` 归一为 `""`。
  - `tests/web/import_server/test_upload.py`：上传新建文档断言 `effective_date == ""`。
  - `tests/web/import_server/test_documents_api.py`：新增 `test_document_detail_effective_date_is_always_string`（queued `""`、completed `YYYY-MM-DD`、历史 `None` 均序列化为字符串）。
- **验证方式与结果**：
  - 离线全量：`python -m pytest tests/web/import_server -m "not integration" -q` → **84 passed, 2 deselected**。
  - mock/real 流程：上传 queued 阶段与导入 completed 阶段的详情 API 检查 `effective_date` 均为 `str`（`""` 或 `YYYY-MM-DD`）；mock 集成测试（真实 Mongo/MinIO）通过；real 集成测试中完成文档详情返回字符串。

## 10. UI 改版（v1.4 易方达品牌 / 导入页视觉与交互）

> 任务来源：用户授权 UI 改版 + `contracts/ui-spec.md` v1.4（方向 C「易方达单公司」品牌统一）。已同步 `origin/main` 至 `6d8e143`（fast-forward，无冲突）。

### 10.1 改动摘要

- **品牌统一**：浏览器标题改为「易方达基金智能客服 · 导入工作台」；顶栏 Logo「易」+ 品牌「易方达基金智能客服」+ 导航「导入工作台」；去掉 `FinRAG CS` / `FinRAG` / `FR` 字样与旧 Logo；导入页静态文件无旧品牌残留。
- **整体布局**：`body` 页面背景覆盖为 `#F5F7FA`；主内容区居中单列 `max-width: 1440px`、左右 padding 24px；上下两个独立白色卡片（`border-radius: 12px`、浅边框/轻阴影、padding 24px、上下间距 20px）：顶部导入工作台内部左右分栏（左上传 38% / 右进度 62%），底部文档列表全宽。
- **上传区**：保留「上传文件 / 粘贴文本」Tab；拖拽区压缩高度、说明弱化为小字；修复 `[hidden]` 被 flex 样式覆盖导致空粉色 `.form-errors` 占位条常驻的问题（`[hidden] { display: none !important; }`），无错误/无文件时错误框与待导入列表完全不显示；「开始导入」主按钮使用主色，禁用态为明确中性灰底 + 弱化文字（非淡蓝透明）。
- **进度区**：右侧进度面板 `max-height: 240px; overflow-y: auto` 内部滚动；无任务时显示简洁空状态；单任务卡片改紧凑两行——第一行文件名（单行省略）+ 状态标签 + 取消/关闭按钮，第二行 6 步进度条（分段步骤 + 小字标签）+ 当前状态文字 + 百分比；失败时附错误信息。
- **文档列表**：筛选栏单行排列（左搜索框 + 状态下拉，右统计 + 刷新；控件统一 36px 高、下拉固定 150px 宽）；表格容器 `overflow-x: auto`、`table-layout: fixed`（min-width 1100px，列宽：产品名 190 / 类型 100 / 风险 84 / 状态 108 / 分块 80 / 更新时间 144 / 操作 200，文件名弹性主列）；所有文本列 `nowrap + hidden + ellipsis` 且 `title` 展示全文；行高 52px；类型/风险/状态统一 `.badge`（12px、统一内边距/圆角，类型与风险 `badge-neutral` 弱化，状态保留语义色：排队灰/进行中蓝/完成绿/失败红）；操作列固定宽度右对齐，三个按钮完整显示；底部分页/统计独立一行；空/加载/错误状态统一 `.state-box` 样式（加载带 spinner，错误带重试按钮）。
- **删除确认**：移除原生 `window.confirm`，改为锚定触发按钮的自定义气泡确认（`#confirm-popover`，文案「确定删除《文件名》？将同时清除其分块、向量与文件，不可恢复。」+ 取消/确定删除）；支持点击外部关闭、Esc 关闭、提交中禁用按钮并显示「删除中…」，失败 toast 提示；表格行删除与详情弹窗删除共用。
- **功能保留**：点选/拖拽/Ctrl+V 文件上传、粘贴文本、1s 任务轮询、停止/继续刷新、文档搜索/状态筛选/分页/刷新、详情元数据 + MD 预览（`textContent`，最大 320px 滚动）+ chunks 分页/展开、重新导入、删除、admin 门禁跳转、登出等全部保留；无 `innerHTML`/`outerHTML`/`insertAdjacentHTML`/`document.write`。

### 10.2 改动文件

- `web/import_server/static/index.html`（新品牌 + 单列双卡片布局 + 进度空态/列表状态 + 自定义确认气泡）
- `web/import_server/static/app.css`（1440 布局、工作台左右分栏、紧凑进度卡片、表格固定列宽/省略/badge/状态样式、气泡确认、响应式）
- `web/import_server/static/app.js`（紧凑两行任务卡、列表状态机、统一 badge 渲染/标题、自定义删除确认气泡、无原生 confirm）
- `web/import_server/main.py`（仅改 FastAPI `title` 为「易方达基金智能客服 · 知识库导入服务」）
- `tests/web/import_server/test_auth_pages.py`（仅同步因 v1.4 文案/结构变化受影响的断言：登录页/导入页品牌、dropzone 文案、空态文案，新增无 `window.confirm`/无旧品牌/无动态 HTML 检查）
- `docs/reports/import-server.md`（本报告新增 §10）

### 10.3 验证结果

- **离线单测**：`uv run --no-sync pytest tests/web/import_server -m "not integration" -q -p no:cacheprovider`（共用项目 `.venv`）→ **84 passed, 2 deselected**。
- **mock（8101）页面自查**：启动 `WORKFLOW_MODE=mock` 于 `127.0.0.1:8101`，用 headless Edge（CDP）实际加载页面并操作：
  - 登录页标题「易方达基金智能客服 · 登录」、品牌无旧字样；admin 登录后导入页标题「易方达基金智能客服 · 导入工作台」，顶栏品牌「易方达基金智能客服」、Logo「易」、导航「导入工作台」，页面文本无 `FinRAG`/`FR`。
  - 布局度量：页面背景 `rgb(245, 247, 250)`（#F5F7FA）、`.page max-width: 1440px`、左右 padding 24px、卡片圆角 12px / padding 24px；上传/进度宽度 495/808（左占比 0.38）；进度面板 `max-height: 240px`、`overflow-y: auto`、空态可见。
  - 上传区：无错误时 `#upload-errors` 与 `#pending-wrap` 计算样式为 `display: none`（空粉色占位条消失）；初始 `#upload-btn` 禁用且背景为中性灰（与主色启用态明显区分）。
  - 列表：`table-layout: fixed`、min-width 1100px、容器 `overflow-x: auto`、行高 52px；产品名等单元格 `white-space: nowrap; overflow: hidden; text-overflow: ellipsis` 且 `title` 为完整产品名/文件名；操作列「查看 / 重新导入 / 删除」完整落在操作列内。
  - 交互：粘贴文本导入任务（mock 模式）→ 轮询 completed → 搜索命中 1 行 → 打开详情弹窗（12 项元数据、标题/关闭正常）→ 点击删除弹出 300×112 小气泡（文案正确、锚定按钮附近）→ Esc 关闭 → 再次打开点击「确定删除」→ 删除成功、列表空态显示、API 查询该 doc 返回 404 → 测试文档清理完成（真实库无 `uitest-*` 残留）。
  - 响应式：820px 宽时页面 `scrollWidth=805 <= 820`（无横向溢出），表格容器 `clientWidth=721 / scrollWidth=1100` 内部横向滚动、工作台单列堆叠；390px 宽时 `scrollWidth=390`、工具栏纵向排列、顶栏不溢出。
  - 全程无 JS `Runtime.exceptionThrown` / console error。
  - 说明：mock 模式不写 MD，详情 `md_preview` 为空属预期；真实模式 MD/chunks 展示路径已在 §4.2 real 集成验证。

### 10.4 需 Supervisor 同步的共享样式项

以下全局 token/公共样式未修改（遵守仅允许改 `web/import_server/static/**` 的约束），已在 `app.css` 页内覆盖；如需全局统一请 Supervisor 在 `web/common/static/base.css` 同步：

1. **页面背景 token**：共享 `--color-bg` 为 `#F5F7FB`，本次 UI 规格要求导入页背景 `#F5F7FA`；已页内 `body { background: #F5F7FA; }` 覆盖。若需登录/检索页统一为 `#F5F7FA`，请同步 `--color-bg`。
2. **内容最大宽度 token**：共享 `--content-max-width` 为 `1200px`，导入页新规格为 `1440px`；已页内 `.page { max-width: 1440px; }` 覆盖。若需全局 1440px 或新增导入页专用 token，请同步 `base.css`。
3. **`.badge` 公共尺寸**：`base.css` 公共 `.badge` 为 `padding: 2px 10px; line-height: 20px`，本次要求统一高度/内边距；已在 `app.css` 页内覆盖 `.badge { height: 22px; padding: 0 10px; font-size: 12px; line-height: 1; }`；检索页如需同样紧凑 badge 可在共享层统一。
4. **旧品牌残留（非 UI 文本，未在授权路径内）**：`web/import_server/__init__.py` docstring 仍含 `"FinRAG CS import server..."`（非界面展示，按本次允许修改范围未动）；如需清理请 Supervisor 授权或同步。
