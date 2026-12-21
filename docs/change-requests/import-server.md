# Worker C · 变更请求（CR）与契约说明

> 分支：`feat/import-server`　｜　基线：`contracts/` **v1.3**（Phase 1 CR 裁决后）　｜　最后更新：2026-12-21

## 状态总览

- **无共享层 / 契约代码变更请求**：本任务未修改 `config/`、`utils/`、`web/common/`、`contracts/`、`pyproject.toml`、`.env`、`docs/prds/`、`data/seed/`，也不需要在共享层新增能力。
- 3 条 CR 已由 Supervisor 在 `contracts/CHANGELOG.md` v1.3 裁决：**CR-001 APPROVED**，**CR-002 / CR-003 REJECTED**。本服务实现已与裁决后契约一致，仅按 CR-2（Worker A 提出、APPROVED）执行了返工 **RW-001**（`effective_date` 初始值 `""`，已 RESOLVED，验证见 `docs/reports/import-server.md` §9）。

## CR-001（删除文档时 `originals/` 清理归属）— **APPROVED（同 Worker A CR-1，v1.3）**

- **裁决内容**：`originals/{doc_id}/` 清理**主责在 import_server**（`DELETE /api/documents/{doc_id}` 在 `delete_document` 成功后调用 `delete_prefix(originals/{doc_id}/)`）；`import_processor.delete_document(doc_id)` 同时幂等清理该前缀作为防御性兜底；`documents` / `import_tasks` 仍由 import_server 删除。`contracts/api.md` §2.1 与 `contracts/data-model.md` §5 已更新为 v1.3 口径。
- **当前实现**：与裁决完全一致，无需改代码。`DELETE` 仍为：`await asyncio.to_thread(adapter.delete_document, doc_id)` → `delete_prefix(originals/{doc_id}/)` → 删 `documents` + `import_tasks`；任一步骤异常返回 500 且不删 Mongo 记录。real 模式联调已验证删除后 Mongo `chunks`、MinIO `originals/`+`markdown/`、Milvus 可查询实体均清理。

## CR-002（重新导入是否需要二次确认）— **REJECTED（v1.3）**

- **裁决内容**：按 PRD 04 §9.3，仅删除需要二次确认，重新导入直接 `POST`；`contracts/ui-spec.md` §3.4 已移除「确认后」措辞。
- **当前实现**：已是此行为（删除二次确认，重导直接 POST 后加入进度区并刷新；409/500 显示 `detail`），无需改代码。

## CR-003（上传 0 个文件时的错误文案）— **REJECTED（v1.3）**

- **裁决内容**：保持 PRD 04 §8.2 原文，0 个与超限共用 `errors[0].reason = "一次最多上传 N 个文件"`（前端已拦截空提交）。
- **当前实现**：已是此行为，无需改代码。

## 关联返工 RW-001（CR-2 裁决，已 RESOLVED）

- `effective_date` 未知值统一为 `""`（空字符串，不使用 `null`）：新建 queued 文档初始值 `""`；详情序列化对历史 `None` 兼容返回 `""`；完成元数据 `None` 归一为 `""`；相关测试已同步更新。详见 `docs/reports/import-server.md` §9。

## 未请求变更的共享能力清单

- 登录/JWT/Cookie/登录页：全部复用 `web.common.auth.build_auth_router()`、`require_admin`、`get_optional_user`、`LOGIN_HTML`、`SHARED_STATIC_DIR`。
- 配置、Mongo/MinIO 客户端、key 规则、日志：全部复用 `config.settings.settings`、`utils.mongo_utils`、`utils.minio_utils`、`utils.logger`。
