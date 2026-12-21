# contracts CHANGELOG

All contract changes go through a change request (`docs/change-requests/<agent>.md`) reviewed by the supervisor on `main`.
Version bump: minor +0.1 per approved CR; frozen baseline entered at Phase 0.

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
