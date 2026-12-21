# Worker C · 变更请求（CR）与契约说明

> 分支：`feat/import-server`　｜　基线：`contracts/` v1.2　｜　最后更新：2026-12-21

## 状态总览

- **无共享层 / 契约代码变更请求**：本任务未修改 `config/`、`utils/`、`web/common/`、`contracts/`、`pyproject.toml`、`.env`、`docs/prds/`、`data/seed/`，也不需要在共享层新增能力。
- 下列为任务书 / 契约文字不一致处的实现口径说明，供 supervisor 评审确认；均**不阻塞**当前交付。

## CR-001（文档口径说明，非阻塞）：删除文档时 `originals/` 的清理归属

- **不一致点**：
  - `docs/prds/04-import-server-agent-prd.md` §5.3 写「删除时 MinIO 对象（`originals/{doc_id}/` 与 `markdown/{doc_id}/` 含图片）由 `delete_document(doc_id)`（适配层 → 工作流）负责，本服务不重复删」。
  - `contracts/data-model.md` §5 写「`import_processor` 的 `delete_document(doc_id)` 负责清理 `chunks` + Milvus + MinIO `markdown/{doc_id}/`；`originals/{doc_id}/` 与 `documents`/`import_tasks` 由 import_server 删除（见 `api.md` 删除流程）」；`contracts/api.md` §2.1 同样明确 `delete_document` **不删** `originals/{doc_id}/`。
- **当前实现**：按冻结契约 `contracts/data-model.md` §5 + `contracts/api.md` §2.1 执行：`DELETE /api/documents/{doc_id}` 先 `await asyncio.to_thread(adapter.delete_document, doc_id)`，成功后再调用 `minio_utils.delete_prefix(bucket, f"originals/{doc_id}/")`，最后删除 `documents` 与 `import_tasks`。若适配层抛异常则 500 且不删 Mongo 记录。
- **请求**：后续修订 PRD 04 §5.3 文案，与 `contracts/data-model.md` / `contracts/api.md` 对齐（无需改代码；如 supervisor 决定改由工作流清理 `originals/`，请明确后我方可去掉本服务该行清理）。

## CR-002（交互口径确认，非阻塞）：重新导入是否需要二次确认

- **不一致点**：`contracts/ui-spec.md` §3.4 写「重新导入 → 确认后 `POST /api/documents/{doc_id}/reimport`」；`docs/prds/04-import-server-agent-prd.md` §9.3 仅对删除要求 `confirm(...)`，重新导入描述为「POST 后加入进度区并刷新」。
- **当前实现**：按任务书 PRD 04 §9.3：删除有二次确认（文案 `确定删除《文件名》？将同时清理其分块、图片与向量，且不可恢复。`）；重新导入直接 `POST` 后加入进度区并刷新文档列表，409/500 显示后端 `detail`。
- **请求**：确认是否需要在重新导入前增加 `confirm`；若需要，我方按返工单补充一行确认弹窗即可。

## CR-003（实现口径说明，非阻塞）：上传 0 个文件时的错误文案

- PRD 04 §8.2 将「数量 0 或超限」合并为同一错误体 `errors[0].reason = "一次最多上传 N 个文件"`。当前实现按原文对该两种情形返回同一 `reason`；若希望 0 个文件使用更贴切的「请至少选择一个文件」，请确认后调整（不影响状态码 400 与 `detail="文件校验失败"`）。

## 未请求变更的共享能力清单

- 登录/JWT/Cookie/登录页：全部复用 `web.common.auth.build_auth_router()`、`require_admin`、`get_optional_user`、`LOGIN_HTML`、`SHARED_STATIC_DIR`。
- 配置、Mongo/MinIO 客户端、key 规则、日志：全部复用 `config.settings.settings`、`utils.mongo_utils`、`utils.minio_utils`、`utils.logger`。
