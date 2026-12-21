# Worker C 交付报告 · 导入服务端（`web/import_server`）

> 角色：Worker C（Import Server）　｜　分支：`feat/import-server`　｜　契约基线：v1.2　｜　最后更新：2026-12-21

## 1. 交付摘要

- 交付管理员专用 FastAPI 应用 `web.import_server.main:app` + 原生 HTML/CSS/JS 导入页（`/`），复用共享 `web/common/auth.py` 与 `web/common/static/*`，未重写登录/JWT/Cookie/登录页。
- 已实现接口：`GET /api/health`（免登录）、`GET /login`、`GET /`、`GET /api/documents`、`POST /api/documents/upload`、`POST /api/documents/paste`、`GET /api/documents/{doc_id}`、`GET /api/documents/{doc_id}/chunks`、`POST /api/documents/{doc_id}/reimport`、`DELETE /api/documents/{doc_id}`、`GET /api/tasks/{task_id}`。
- 数据职责：读写 `documents` / `import_tasks`，只读 `chunks`；同名 `filename_norm` 覆盖复用 `doc_id`，保留旧元数据/`chunk_count`/`md_object_key` 直至新导入成功；失败按 PRD 5.1 执行 `chunk_count` 清零规则。
- 执行器：`BackgroundTasks` 调度 `process_jobs`，同一请求多文件顺序执行；`await asyncio.to_thread(adapter.run_import, ...)` 调用工作流；同步 `progress_cb` 更新任务/文档阶段进度；异常兜底 `INTERNAL_ERROR` 且不泄露堆栈。
- 适配层：`services/workflow_adapter.py` 是唯一按 `WORKFLOW_MODE` 分发的入口；`real` 懒加载 `processor.import_processor.service` 并做属性转换，`mock` 仅在 `services/mock_adapter.py`，不访问 MinerU/BGE/Milvus/GPU，不写 `chunks` 与 MD 对象。
- 前端：原生三入口上传（点选/拖拽/Ctrl+V 文件）、粘贴文本、6 步进度条 + 1s 轮询、文档搜索/状态筛选/分页、详情弹窗（元数据、Markdown 预览、chunk 分页/展开）、重导/删除确认/退出/跳检索/toast；所有动态内容使用 `createElement` + `textContent`，无 `innerHTML` 拼接。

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
  ```
- 说明：本机执行验证时 DSH 沙箱拒绝写 `uv` 缓存锁（`C:\Users\20165\AppData\Local\uv\cache\.lock`），因此验证命令改用项目共享虚拟环境的 `python -m uvicorn ... --port 8101` / `python -m pytest ...`；入口、参数、端口与配置均与上一条命令一致。未提交 `.env`。

## 4. 测试与验证结果

### 4.1 离线单测（mock/替身，不依赖真实 MinerU/BGE/GPU）

- 命令：`python -m pytest tests/web/import_server -m "not integration" -q -p no:cacheprovider`
- 结果：**83 passed, 2 deselected**（2 个为 `integration` 用例）。
- 覆盖点：
  - 鉴权与门禁：未登录 401、user 403、`/login` 共享页、`/` 与 `/login` 的 admin/user/未登录 302/200、Cookie 属性与登出；全部业务路由逐一验证 401/403。
  - 上传：数量 0/超限、扩展名、空文件、超大小、同批重名（含大小写/空白/全角归一）、basename、整批失败无文档/无对象、同名进行中 409、同名覆盖复用 `doc_id` 并保留旧元数据、5 种扩展名 Content-Type、MinIO 失败清理新对象、DB 失败回滚新对象。
  - 粘贴：空/纯空白、超长（动态 N）、默认 `粘贴文本-YYYYMMDD-HHmmss.md`、缺 `.md` 补全/大小写不重复追加、路径 basename、超长文件名、同名进行中 409、覆盖复用且 `source=paste`。
  - 执行器：阶段回调 10/30/40/50/55-85/90-98 更新任务与文档、忽略 `completed` 回调、失败结果与异常映射 `failed/INTERNAL_ERROR`（不泄露异常消息/堆栈）、`chunk_count` 仅在 `MILVUS_WRITE_FAILED` / `MONGO_WRITE_FAILED` 清零、`asyncio.to_thread` 调用、回调 DB 异常被吞掉、多文件顺序执行。
  - 适配层：mock 9 次回调阶段序列与 `ImportResultView`（`chunk_count=3`、`md_object_key=None`、合法枚举元数据、`duration_ms`）；real 懒加载缺失时报 `RuntimeError("导入工作流模块未就绪：...")`；注入假外部模块验证属性转换（不依赖对方 dataclass）与 `delete_document` 委托。
  - API：列表分页/排序/状态筛选/非法筛选 400/大小写不敏感搜索/正则元字符转义/字段精确集合；详情字段精确集合、`md_preview` 截断 8000、读取失败返回空串且 200、`latest_task_id`；chunks 升序分页与 404；reimport 409/202/保留元数据/新任务复用原对象；delete 404/409/调用适配层/删文档与任务/仅删 `originals/`（`markdown/` 归工作流）/适配层异常 500 不删记录；tasks 字段与 `trace_url` 生成/为空条件。
  - 生命周期：`users.username`/`documents.*`/`import_tasks.*` 索引创建、`ensure_bucket`、Mongo ping 失败启动失败、非法 `WORKFLOW_MODE` 启动失败。
  - 前端静态检查：`app.js` 不含 `innerHTML`/`outerHTML`/`insertAdjacentHTML`/`document.write`；`node --check web/import_server/static/app.js` 通过；HTML 含共享 `base.css` 与要求文案。

### 4.2 集成测试（`-m integration`）

- 命令：`python -m pytest tests/web/import_server/test_integration.py -m integration -q -p no:cacheprovider`
- 结果：**1 passed, 1 skipped**
  - `test_mock_mode_full_flow_against_real_infra`：真实 MongoDB（`finance_rag`）与 MinIO（`finrag-kb`）下走 admin 登录 → 上传 txt（202）→ 轮询任务 completed → 列表/详情 → reimport completed → 删除文档（404 校验）→ 登出；测试后已清理唯一测试文档与对象，真实库当前 `documents=0 / import_tasks=0`。
  - `test_real_mode_full_flow_with_worker_a`：**skipped**，原因 `Worker A processor.import_processor.service 尚未合并，real 集成测试跳过`（本分支 `processor/import_processor/` 尚不存在）。

### 4.3 运行态验证（端口 8101）

1. **`WORKFLOW_MODE=mock` 全流程（真实 Mongo/MinIO + 实际 uvicorn 进程）**：
   - `/api/health` → `{"status":"ok","service":"import-server"}`。
   - 未登录 `/` → 302 `/login`；`/login` 为共享登录页；`/static/common/base.css`、`/static/app.css`、`/static/app.js` 200。
   - admin 登录成功且 `/api/auth/me` 返回 `role=admin`、`links.retrieval`；user 调 `/api/documents` → 403 且访问 `/` → 302 检索首页。
   - 上传唯一 txt → 202；轮询 `GET /api/tasks/{id}` 9 次，观察 `queued → converting → cleaning → metadata → embedding → indexing → completed` 与中间进度值；最终 `completed/100/error=null`。
   - 详情 `document.status=completed`、`chunk_count=3`、`latest_task_id` 正确、`md_preview=""`（mock 不写 MD）；列表搜索命中；chunks 返回空列表；reimport 202 并轮询 completed；DELETE 返回 `{"ok":true}` 且详情 404；登出后 `/api/auth/me` 401。结果：**PASS**。
2. **`WORKFLOW_MODE=real` 适配分派探针（端口 8101，真实 Mongo/MinIO）**：
   - 服务正常启动、`/api/health` 200；上传唯一 txt 后执行器经 `asyncio.to_thread` 调 real 适配层，因本分支无 `processor.import_processor.service`，触发 `RuntimeError("导入工作流模块未就绪：...")` 并被映射为任务/文档 `failed`、`error.code=INTERNAL_ERROR`、`error.message=导入过程发生未预期错误，请查看服务端日志`（未泄露堆栈）。
   - 验证后已直接清理该探针的 `documents`/`import_tasks` 记录与 `originals/{doc_id}/` 对象；真实库恢复 `documents=0 / import_tasks=0`。结果：**适配分派与失败映射 PASS；成功链路需等待 Worker A 合并**（见第 8 节）。
3. **前端语法与安全检查**：`node --check web/import_server/static/app.js` 通过；静态 grep 无动态 HTML 注入 API。

### 4.4 验证限制说明

- 未执行浏览器自动化截图/点击走查：本会话 Orca 内置浏览器连接被沙箱拒绝（EPERM），且环境未安装 Playwright/Selenium，Edge headless 调试端口未成功建立。前端行为已通过静态检查、接口全流程与代码走查覆盖；视觉/响应式按 `contracts/ui-spec.md` 与 `base.css` tokens 实现（≥1024 双栏、<1024 纵向堆叠、表格横向滚动、窄屏弹窗全宽）。该项为非阻塞验证限制，非功能缺失。

## 5. 契约偏差与 CR

- 未修改 `contracts/`、`config/`、`utils/`、`web/common/`、`pyproject.toml`、`.env`、`docs/prds/`、`data/seed/`；无共享层能力缺口。
- 已记录 3 条口径说明于 `docs/change-requests/import-server.md`（均不阻塞）：
  1. **CR-001**：PRD 04 §5.3 称 `delete_document` 清理 `originals/`+`markdown/`，而冻结契约 `data-model.md` §5 / `api.md` §2.1 明确 `originals/{doc_id}/` 由 import_server 删除；实现按冻结契约：适配层删除 chunks/Milvus/markdown，本服务随后删除 `originals/{doc_id}/` 与 Mongo 记录。
  2. **CR-002**：`ui-spec.md` §3.4 写重新导入「确认后 POST」，PRD 04 §9.3 仅要求删除二次确认；当前按 PRD 04 直接 POST（删除保留确认）。
  3. **CR-003**：上传 0 个文件按 PRD 04 原文与超限共用 `reason="一次最多上传 N 个文件"`。

## 6. 验收自检表（PRD §12）

| # | 验收项 | 结果 | 证据 |
|---|---|---|---|
| 1 | 仓库根 `uv run uvicorn web.import_server.main:app --host 127.0.0.1 --port 8001` 可启动；`/api/health` 返回 `{"status":"ok","service":"import-server"}` | ✅ | 同一 ASGI 入口在 8101 实跑启动成功、`/api/health` 校验通过；沙箱限制下用共享 venv `python -m uvicorn` 等价启动（见 §3） |
| 2 | `/login` 共享登录页；admin→导入页、user→检索页；错误密码提示；Cookie 属性/登出；未登录 `/`→302 `/login`；user `/`→302 检索；未登录 API 401；user API 403 | ✅ | `test_auth_pages.py`（共享 HTML、Cookie HttpOnly/SameSite/Path/无 Secure、登出 401、重定向、逐路由 401/403）+ 8101 实跑 |
| 3 | `GET /api/documents` 分页/排序/状态/搜索/字段完整；非法筛选行为正确 | ✅ | `test_list_documents_*`（12 字段精确集合、`updated_at` 降序、分页、`status` 枚举校验 400、转义正则、大小写不敏感） |
| 4 | 上传支持点选/拖拽/Ctrl+V；整批校验失败 400 不创建文档/对象；同名进行中 409 | ✅ | 前端 `index.html`/`app.js` 三入口与 `paste` 事件；`test_upload.py`（含 `fake_store.objects == {}` 与 409） |
| 5 | 同名覆盖复用 `doc_id`，旧元数据与 `chunk_count` 保留至成功；成功后 6 键/`chunk_count`/`md_object_key` 更新；失败按 5.1 处理 | ✅ | `test_upload_same_name_override_*`、`test_executor_progress_callbacks_*`、`test_executor_failed_result_and_chunk_count_rules` |
| 6 | 粘贴文本生成 `.md` 文档；文件名缺省/补 `.md`/超长/空内容处理正确 | ✅ | `test_paste.py`（6 组文件名、默认正则、空/超长、覆盖复用、MinIO UTF-8 字节） |
| 7 | 执行器经 `asyncio.to_thread` 调适配层；`progress_cb` 实时更新 10/30/40/50/55→85/90→98；回调异常不影响导入；异常兜底 `INTERNAL_ERROR` 不泄露堆栈 | ✅ | `test_executor_uses_asyncio_to_thread`、`test_executor_progress_callbacks_*`、`test_executor_swallows_progress_callback_exceptions`、`test_executor_exception_maps_internal_error_without_leaking_stack` |
| 8 | 任务完成/失败字段完整；详情 `document + md_preview(≤8000) + latest_task_id`；MD 读取失败不 500；chunks 升序分页 | ✅ | `test_executor_*`、`test_document_detail_*`（9000 字截断 8000、读失败空串 200、缺失 404）、`test_chunks_*` |
| 9 | 重导：进行中 409；成功新建任务复用原对象；删除：进行中 409；调 `delete_document` 后删 documents+import_tasks；适配层异常 500 且不删记录 | ✅ | `test_reimport_*`、`test_delete_document_*`（含“仅删 originals，markdown 归工作流”断言与异常保留记录） |
| 10 | `GET /api/tasks/{id}` 字段完整；`trace_url` 仅在 `trace_id` 与模板都存在时生成 | ✅ | `test_task_endpoint_fields_and_trace_url`、`test_task_error_serialization` |
| 11 | 导入页完整实现第 9 节交互；动态内容防 XSS | ✅ | `index.html`/`app.css`/`app.js` 实现页签、三入口、粘贴、6 步进度+1s 轮询、列表/搜索/筛选/分页、详情/MD/chunk 分页/展开、重导、删除 confirm、退出、跳检索、toast；`test_frontend_has_no_dynamic_html_injection` 与 grep 无动态 HTML API |
| 12 | 视觉符合 `contracts/ui-spec.md` 与共享 `base.css`；≥1024 正常，窄屏不横向溢出 | ✅（静态验证） | 引入 `/static/common/base.css` 复用 tokens/`.btn/.badge/.form-field`；`app.css` 媒体查询 1023/767、`min-width:0`、表格 `overflow-x:auto`、弹窗全宽；未做浏览器截图自动化（§4.4） |
| 13 | `WORKFLOW_MODE=mock` 页面全流程可演示（无需 A）；`real` 真实调用 `processor.import_processor.service.run_import/delete_document` 并跑通（或记录 A 未就绪阻塞） | ✅（A 未就绪已记录） | mock 集成测试 + 8101 实跑全流程 PASS；real 适配调用离线属性转换测试 + 8101 real 探针失败映射 PASS；real 成功链路因 A 未合并跳过（见 §8） |
| 14 | 离线单测通过；集成测试记录结果；`git diff --name-only` 只含所有权路径 | ✅ | 83 passed / 2 deselected；integration 1 passed / 1 skipped（A 未合并）；提交路径仅 `web/import_server/**`、`tests/web/import_server/**`、`docs/reports/import-server.md`、`docs/change-requests/import-server.md` |
| 15 | 未改共享层/契约/`pyproject.toml`/`.env`/其他子树；未打印密钥 | ✅ | `git diff --name-only main...HEAD` 仅所有权路径；`.env` 未跟踪未提交；报告/日志不含密钥值 |
| 16 | 分支已提交并推送；`docs/reports/import-server.md` 已写 | ✅ | 见最终 git 提交记录与 `origin/feat/import-server` 推送记录 |

## 7. 对接说明

- **与 Worker A（`processor.import_processor.service`）**：
  - 接口：`run_import(doc_id, original_object_key, file_type, filename, task_id, progress_cb) -> ImportResult`；`delete_document(doc_id) -> None`。适配层按属性读取 `status/chunk_count/md_object_key/metadata/warnings/error_code/error_message/duration_ms/trace_id`，不依赖对方 dataclass 类型。
  - 进度：适配层把 `progress_cb(stage, progress, message)` 原样传入；执行器只接受 `converting|cleaning|metadata|chunking|embedding|indexing` 并落库同步 `documents.status`，忽略 `completed`；完成时由 import_server 写 `completed/100`。
  - 错误口径：业务失败返回 `status="failed"` + `error_code/error_message`（`MILVUS_WRITE_FAILED`/`MONGO_WRITE_FAILED` 会让 import_server 把 `chunk_count` 清 0）；未捕获异常/模块未就绪统一映射为 `INTERNAL_ERROR` + 通用中文提示。
  - 删除职责：`delete_document(doc_id)` 负责 Mongo `chunks`、Milvus、MinIO `markdown/{doc_id}/`（含 images）；`originals/{doc_id}/` 与 `documents`/`import_tasks` 由 import_server 删除。
  - 合并后验收：`git merge main` 后在 `WORKFLOW_MODE=real` 下执行 `python -m pytest tests/web/import_server/test_integration.py -m integration -k real`（或 supervisor 集成脚本），会自动跑真实 PDF 上传 → completed → 详情 MD/chunks → 重导不翻倍 → 删除后校验 Mongo/MinIO/Milvus 清理；当前该用例在 A 未合并时自动 skip。
- **与前端/共享层**：登录与角色门禁全部走共享 `web/common/auth.py`；顶栏「前往检索」取 `/api/auth/me` 的 `links.retrieval`；静态路径 `/static/common/*`（共享）与 `/static/*`（导入页）已挂载。

## 8. 未解决阻塞与后续

1. **Worker A 尚未合并（唯一功能阻塞）**：本分支无 `processor/import_processor/service.py`，因此 `WORKFLOW_MODE=real` 下导入任务会按设计失败为 `INTERNAL_ERROR`（模块未就绪），`DELETE` 在 real 模式下会返回 500「删除文档数据失败，请稍后重试」且保留记录；real 集成测试自动 skip。待 `main` 合并 Worker A 后 `git merge main`，再执行 real 集成测试与 `scripts/preflight.py`/验收脚本即可闭环（代码无需改动；若 A 的删除职责与 CR-001 口径不同，按 CR 结论微调 `delete_document` 路由即可）。
2. **浏览器自动化验证未执行（非阻塞）**：见 §4.4；如需截图证据，可在非沙箱环境用浏览器打开 `http://127.0.0.1:8101/` 走查 mock 流程。
3. **CR-001/002/003**：均为口径确认，不阻塞当前功能；等待 supervisor 评审结论。
