# Worker B 变更请求（`docs/change-requests/query-processor.md`）

> 角色：Worker B（`feat/query-processor`）　｜　基线：`contracts/` v1.2
> 说明：本文件用于向 supervisor 提单契约/共享层变更；**当前无必须变更项**，以下仅为实现边界说明与可选确认项。

## 未决 CR

无。

## 阻塞登记（非契约问题，供 supervisor 解除验收阻塞）

| 编号 | 阻塞项 | 现象 / 证据 | 解除方式 | 影响验收 |
|---|---|---|---|---|
| B-1 | 种子语料未导入 | Mongo `documents(completed)=0`、`chunks=0`；Milvus `fin_chunks_v1` 存在但 `row_count=0`；Worker A `feat/import-processor` 仍为本地分支（`c0a01c6`） | 合并 Worker A 并导入 `data/seed` 后运行 `uv run pytest tests/processor/query_processor/test_integration_pipeline.py -m integration -s` | PRD §7 完整链路 7 场景集成（当前 8 skipped 并给出原因）；C1/C4/C5 的端到端实测 |
| B-2 | Langfuse keys 为占位符 | `.env`（工作树与主仓库）中 `LANGFUSE_PUBLIC_KEY` / `LANGFUSE_SECRET_KEY` / `LANGFUSE_TRACE_URL_TEMPLATE` 仍为 `replace-with-*` / `replace-project-id`；宿主 `http://192.168.10.50:3000/api/public/health` 实测 200（version 4.101.0） | 用户填入真实 Public Key / Secret Key / Project ID 模板后运行 `test_integration_components.py::test_real_langfuse_trace`（打印 `trace_id` 与 `url`）与 `test_integration_pipeline.py::test_trace_id_and_langfuse_link` | 验收 C7 / 报告中「真实 trace_id」 |

## 实现边界说明（当前无需改契约；如 supervisor 希望收紧可回单返工）

1. **改写调用 `utils.llm_utils.chat`**（`model=LLM_MODEL_LIGHT, temperature=0.0, timeout=20`）：PRD §5.2 允许「`chat_json`（或 `chat`…）」，改写输出是纯文本问题，使用 `chat` 更稳健，结果仍按「strip 后为空 / 超 500 字符 / 异常 → 回退原问题」处理。
2. **`filters` 值为空字符串**：`{"product_type": ""}` 视为未设置（等同 `None`），不抛 `INVALID_FILTER`；非字符串或枚举外值抛 `INVALID_FILTER`；未知键忽略。若希望 `""` 也判为非法，请在 `contracts/api.md` 明确后返工。
3. **生成空输出**：`stream_chat` 正常结束但累计文本为空 → `RetrievalPipelineError("GENERATION_FAILED", "生成失败：模型未返回内容")`；有文本但零有效引用才走无依据替换。
4. **Langfuse 启用条件**：`LANGFUSE_HOST` + `LANGFUSE_PUBLIC_KEY` + `LANGFUSE_SECRET_KEY` 非占位符即启用（不要求 `LANGFUSE_TRACE_URL_TEMPLATE`）。`settings.langfuse_configured()` 仍是四项语义，未修改共享层。
5. **trace 根 metadata 额外键**：除契约 9 键外追加 `citation_chunk_ids`、`rerank_degraded`（纯增量）。
6. **`filters` 校验在 `service` 入口立即执行**（`stream_answer(...)` 调用时抛 `INVALID_FILTER`）；`c_retrieve` 内部再校验一次以支持单节点单测。
7. **模块拆分**：除 PRD 建议结构外新增 `models.py`（`Citation` / `AnswerResult`，`service.py` 再导出同一类对象）与 `events.py`（LangGraph custom stream 写 `meta`/`delta`）。所有文件均在 `processor/query_processor/**` 所有权内，未新增第三方依赖。

## 给共享层的可选建议（不阻塞，未修改 `utils/`）

- `utils.llm_utils.chat` 默认 `timeout=60`，PRD §5.2 表述「超时由 utils 默认 20s 控制」；本模块调用时显式传 `timeout=20` 与之对齐。若希望 `chat_json` 与 `chat` 默认一致，可在 `main` 调整。
- `utils.rerank_utils.rerank` 在 `documents` 为空时返回 `[]`；本模块在 0 候选时不会调用 rerank。
