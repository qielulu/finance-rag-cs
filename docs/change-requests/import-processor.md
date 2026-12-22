# Change Requests · import-processor（Worker A）

> 提交至 `feat/import-processor` 分支，等待 supervisor 在 `main` 处理。处理前本分支按“临时处理”一列实现。

## CR-1：`delete_document(doc_id)` 的 MinIO 清理范围（`originals/` 前缀）待对齐

- **现状**
  - `docs/prds/02-import-workflow-agent-prd.md` §5.7 与 `docs/prds/00-master-prd.md` §5.3 要求：`delete_document(doc_id)` 清理 MinIO `originals/{doc_id}/` 与 `markdown/{doc_id}/` 前缀下全部对象，再清 Mongo `chunks` 与 Milvus。
  - `contracts/api.md` §2.1 与 `contracts/data-model.md` §5 则写明：`delete_document(doc_id)` 只删 `markdown/{doc_id}/`、Mongo `chunks`、Milvus 该 `doc_id` 实体；`originals/{doc_id}/` 与 `documents` / `import_tasks` 由 `import_server` 删除。
- **期望**：统一口径，明确 `delete_document` 是否负责 `originals/{doc_id}/`。
- **原因**：两处文档冲突。若 import_processor 不删 `originals/` 而 import_server 也未删，会造成原文残留（违反总 PRD 验收 B6）；若两边都删，`delete_prefix` 幂等、无副作用。
- **影响模块**：`processor/import_processor`（`service.delete_document` / `cli --delete`）、`web/import_server`（删除文档流程）、`contracts/api.md` §2.1、`contracts/data-model.md` §5、总 PRD §5.3 / 02 PRD §5.7。
- **本分支临时处理**：按 02 PRD §5.7 实现——`delete_document` 同时删除 `originals/{doc_id}/` 与 `markdown/{doc_id}/`（均幂等；bucket 不存在时 `list_prefix` 吞 `S3Error` 返回空）。`import_server` 再删一次 `originals/` 不会有副作用。若 supervisor 裁定只删 `markdown/`，改动点仅 `nodes/f_index.py::delete_document` 两行即可。
- **状态**：**已处理（contracts v1.3 裁定 APPROVED）**——`api.md` §2.1 / `data-model.md` §5 已改为双方幂等清理：`originals/{doc_id}/` 主责在 import_server，`delete_document` 作为防御性兜底同时清理；本分支既有实现（两个前缀都删）无需改动。

## CR-2：`effective_date` 未知值的表示（`null` vs `""`）

- **现状**
  - `docs/prds/02-import-workflow-agent-prd.md` §5.3 写“无法确定 → `null`”，§5.4 chunk 示例写 `"effective_date": "YYYY-MM-DD 或 null"`。
  - `contracts/api.md` §2.1 写 metadata 6 键默认 `effective_date`（`YYYY-MM-DD` 或 `""`）；`contracts/data-model.md` §2.2 / §2.4 中 `effective_date` 类型为 `str`，默认 `""`。
- **期望**：统一 metadata / `chunks.effective_date` 的未知值形态（建议统一为 `""`，与 `data-model.md` 的 `str` 类型一致）。
- **原因**：`null` 与 `""` 混用会导致下游（Mongo 过滤、前端展示、Milvus 标量、评测断言）出现两种空值判断。
- **影响模块**：`processor/import_processor`（`c_metadata` / `d_chunk`）、`web/import_server`（写入 `documents.effective_date`）、`processor/query_processor`（citation 不暴露该字段，基本无影响）、`contracts/api.md` / `data-model.md` / 02 PRD。
- **本分支临时处理**：遵循契约 `api.md` §2.1，未知时输出 `""`（metadata 与 chunk 文档一致）；接受 LLM 返回 `null`/空串并归一为 `""`。若裁定改为 `None`，改动点为 `c_metadata.EMPTY_EFFECTIVE_DATE` 及 `_finalize_metadata`。
- **状态**：**已处理（contracts v1.3 裁定 APPROVED）**——统一为 `""`（空字符串），LLM 返回 `null`/空串归一为 `""`；本分支实现与裁定一致（`EMPTY_EFFECTIVE_DATE = ""`）。RW-002 v2 补充：优先文档自身日期（报告送出/更新/公告/编制日期或文件名日期），解析中文数字日期，仅找不到文档日期时才回退基金合同生效日并写 warning；未知仍输出 `""`。

## 说明（非契约变更请求，供评审/下游知悉）

1. **Milvus 可见性**：真实联调发现 Milvus 默认最终一致性会让刚插入/刚删除的实体在立即查询时不可见。`f_index` 在 `insert` 后与 `delete`（含旧版本清理、失败清理、`delete_document`）后调用 `client.flush(collection)`，flush 失败只记 warning 不影响导入结果。未改动 `utils/milvus_utils.py`（`pymilvus.MilvusClient.flush` 直接可用）。下游 `query_processor` 导入完成后可立即检索到数据。
2. **顺序编排**：`graph.py` 采用等价的顺序 runner（`PIPELINE` 元组 + `run_pipeline`），未使用 LangGraph `StateGraph`；PRD §3 允许“或等价 runner，保持节点可单测”，每个节点签名为 `node(state, progress_cb=None) -> partial_update`。
3. **`.doc` 原生支持（已实测）**：`.env` 与主仓库同步后，真实 MinerU API v4 已成功解析 PDF 与 `.doc` 样本（PDF：12 chunks / 6 张图片；`.doc`：5 chunks，MinerU 接受并原生解析 `.doc`，未返回 `failed`，故未触发 `MINERU_UNSUPPORTED_FORMAT`，该映射仍由离线单测覆盖）。详见 `docs/reports/import-processor.md` §4.5。
4. **新增依赖**：无（仅使用 `requests`、`langfuse`、`pymongo`、`pymilvus` 等 `pyproject.toml` 既有依赖）。
