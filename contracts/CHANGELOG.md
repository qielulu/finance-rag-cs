# contracts CHANGELOG

All contract changes go through a change request (`docs/change-requests/<agent>.md`) reviewed by the supervisor on `main`.
Version bump: minor +0.1 per approved CR; frozen baseline entered at Phase 0.

## v1.3 (2026-12-21) — Phase 1 CR 裁决

| CR | 提出人 | 内容摘要 | 裁决 | 影响文件 | 执行 |
|---|---|---|---|---|---|
| CR-1 | Worker A | `delete_document(doc_id)` 是否删除 MinIO `originals/{doc_id}/`（PRD 02 §5.7 vs 契约） | **APPROVED**（统一为双保险幂等清理） | `api.md` §2.1、`data-model.md` §5 | 契约已改；无代码返工（A 已同时删两个前缀；C 在服务端删 `originals/`，幂等） |
| CR-001 | Worker C | 同上：删除文档时 `originals/` 清理归属 | **APPROVED**（同 CR-1） | 同上 | 契约明确主责在 import_server，`delete_document` 兜底；C 无需改代码 |
| CR-2 | Worker A | `effective_date` 未知值统一 `null` 还是 `""` | **APPROVED**：统一为 `""`（空字符串），LLM 返回 `null`/空串归一为 `""` | `api.md` §2.1、`data-model.md` §2.2 | 契约已改；**RW-001 → import-server**（新建文档初始值 `None` → `""`）；query_processor 不暴露该字段无需改 |
| CR-002 | Worker C | 重新导入是否需要二次确认 | **REJECTED**：按 PRD 04 §9.3，仅删除需二次确认，重新导入直接 POST | `ui-spec.md` §3.4 | 已删除 ui-spec 中「确认后」措辞；C 无需改代码 |
| CR-003 | Worker C | 上传 0 个文件时的错误文案 | **REJECTED**：保持 PRD 04 §8.2 原文（0 个与超限共用 `reason="一次最多上传 N 个文件"`；前端已拦截空提交） | 无 | 无代码改动 |
| CR-QS-01 | Worker D | `conversations.title` 截断规则（契约 ≤30 vs PRD 05 §7.3 的 24 字 + `…`） | **APPROVED**：采用 PRD 05 规则（折叠空白；>24 字取前 24 + `…`） | `data-model.md` §2.5 | 契约已改；D 实现已符合，无需改代码 |
| CR-QS-02 | Worker D | 检索页文案与 PRD 05 §9 定稿不一致（空列表/欢迎语/品牌/拒答徽标等） | **APPROVED**：以 PRD 05 §9 定稿为准 | `ui-spec.md` §4 | 契约已改；D 实现已符合，无需改代码 |

- Worker B 无 CR；其实现口径说明经确认写入 `api.md` §2.2：`filters` 值为空字符串视为未设置（等同 `None`，不抛 `INVALID_FILTER`）；Langfuse 在 `LANGFUSE_HOST` + `LANGFUSE_PUBLIC_KEY` + `LANGFUSE_SECRET_KEY` 非占位符时即启用（不要求 `LANGFUSE_TRACE_URL_TEMPLATE`）。
- 说明：`docs/prds/**` 为冻结文档不改；02 PRD §5.7 / 04 PRD §5.3 / 05 PRD §7.3、§9 的表述与本版契约经上述裁决后视为一致（契约优先，冲突处以本版契约为准）。
- 返工单：`docs/rework/import-server.md` RW-001（`effective_date` 初始值 `""`）。

## v1.2 (2026-12-21) — Phase 0 frozen baseline

- 部署改回本机 VM `192.168.10.50`（MongoDB / MinIO / Milvus / Langfuse 四件套）；阿里云 ECS（2C2G）不参与。
- env 对齐现有 `ragproject`：`MinerU`（`MINERU_*`）、`OPENAI_API_KEY`/`OPENAI_API_BASE`（DashScope 兼容模式）、本地 `BGE_*`、`MILVUS_URL`、`MONGO_URL`、`MINIO_*`、`LANGFUSE_*`；数据隔离为新库 `finance_rag` / 新集合 `fin_chunks_v1` / 新桶 `finrag-kb`。
- 新增风险等级推断规则说明（基金公告常不写 R 级时按产品类型与风险收益特征保守映射，manifest 中 R 级来自基金档案，仅作验收对照）。
- 补充 Orca 工作树逐步操作与 `data/seed/` 23 份语料说明。
- 契约落盘：`data-model.md`、`api.md`、`ui-spec.md`、`CHANGELOG.md` 四份文件冻结。
- Phase 0 实现说明补充进 `api.md`：`settings.validate_required()` 延迟校验；`OPENAI_API_KEY` 未展开 `${QWEN_API_KEY}` 时回退进程环境 `QWEN_API_KEY`；`LANGFUSE_TRACE_URL_TEMPLATE` 兼容 `{{trace_id}}`；Langfuse SDK 5.3.0 取 `observation.trace_id`。
- 新增共享层辅助函数（向后兼容，不破坏 v1.2 最小契约）：`utils.minio_utils.{image_key,object_exists,list_prefix,delete_prefix,bucket_name}`；`utils.milvus_utils.{build_hybrid_requests,get_rrf_ranker}`；`utils.llm_utils.strip_json_fence`；`utils.embedding_utils.{is_model_loaded,reset_embedding_model}`。

## v1.1 (2026-12-21)

- 基于 v1.0 修订：MinerU 解析（PDF/DOC/DOCX 走云端 API v4，MD/TXT 直读）、本地 BGE-M3（进程内懒加载）、单工程 uv 架构与共享层（`config/` `utils/` `web/common/`）、Git/Orca 工作树协作、env/接口/错误码更新。

## v1.0 (2026-12-21)

- 初始版本：总 PRD 与 5 份智能体任务书。
