# Worker B 变更请求（`docs/change-requests/query-processor.md`）

> 角色：Worker B（`feat/query-processor`）　｜　基线：`contracts/` v1.3（`421a094`）
> 说明：本文件用于向 supervisor 提单契约/共享层变更；**当前无必须变更项，无未决 CR**。

## 未决 CR

无。

## 阻塞登记（Phase 2 更新：B-1 / B-2 均已解决）

| 编号 | 阻塞项 | 状态 | 证据 / 解除记录 |
|---|---|---|---|
| B-1 | 种子语料未导入 | ✅ **已解决（2026-12-21）** | main 合并 Worker A 并完成导入：Mongo `documents(completed)=23`、`chunks=1114`，Milvus `fin_chunks_v1` `row_count=1114`。`uv run pytest tests/processor/query_processor/test_integration_pipeline.py -m integration -s` → **8 passed in 52.26s**（7 场景 + trace 链接，逐题摘要见 `docs/reports/query-processor.md` §4.2） |
| B-2 | Langfuse keys 为占位符 | ✅ **已解决（2026-12-21）** | `.env`（不提交）中 `LANGFUSE_PUBLIC_KEY` / `LANGFUSE_SECRET_KEY` / `LANGFUSE_TRACE_URL_TEMPLATE` 已填真实值；`Langfuse.auth_check() == True`、`flush()` 正常；全链路每次请求返回真实 `trace_id`（样例 `c134532f0c37547e8826b4ad4ff59a03`）。**验证限制**：该 Langfuse 为 v4 `events_only` 部署，公共查询接口 `/api/public/traces/{id}` 返回 404（提示 events_only 模式不支持），无法用 API 回读交叉验证；UI 可查性请 admin 用 `LANGFUSE_TRACE_URL_TEMPLATE` 链接目视确认 |

## Phase 1 CR 裁决（contracts v1.3）与 Worker B 的实现口径

`contracts/CHANGELOG.md` v1.3 记录：Worker B 无 CR；其实现口径说明已确认写入 `contracts/api.md` §2.2：

- `filters` 值为空字符串视为未设置（等同 `None`，不抛 `INVALID_FILTER`）；
- Langfuse 在 `LANGFUSE_HOST` + `LANGFUSE_PUBLIC_KEY` + `LANGFUSE_SECRET_KEY` 非占位符时即启用（不要求 `LANGFUSE_TRACE_URL_TEMPLATE`）。

其余实现边界说明（均已在 v1.3 口径内，无需改契约）：

1. **改写调用 `utils.llm_utils.chat`**（`model=LLM_MODEL_LIGHT, temperature=0.0, timeout=20`）：PRD §5.2 允许「`chat_json`（或 `chat`…）」；strip 后为空 / 超 500 字符 / 异常 → 回退原问题。
2. **生成空输出**：`stream_chat` 正常结束但累计文本为空 → `RetrievalPipelineError("GENERATION_FAILED", "生成失败：模型未返回内容")`；有文本但零有效引用才走无依据替换。
3. **trace 根 metadata 额外键**：除契约 9 键外追加 `citation_chunk_ids`、`rerank_degraded`（纯增量）。
4. **`filters` 校验在 `service` 入口立即执行**（调用 `stream_answer(...)` 时抛 `INVALID_FILTER`）；`c_retrieve` 内部再校验一次以支持单节点单测。
5. **模块拆分**：新增 `models.py`（`Citation` / `AnswerResult`，`service.py` 再导出同一类对象）与 `events.py`（LangGraph custom stream 写 `meta`/`delta`）；未新增第三方依赖。
6. **意图 prompt 边界（Phase 2 真实模型核对后补强）**：未来分红计划/安排、产品相关人员（基金经理/管理人/托管人）信息类询问保持 `product_qa`（未披露时由 `e_judge` 判 `no_evidence`）；`out_of_scope` 仅限与银行理财/公募基金产品完全无关的话题。原因：`qwen3.8-flash` 真实调用中曾偶发把「2027年的分红计划」判为 `return_guarantee`、把「基金经理2026年的年薪」判为 `out_of_scope`；补强后 `eval/questions.jsonl` 25 题意图核对 25/25，且两题各复测 3 次稳定。

## 给共享层的可选建议（不阻塞，未修改 `utils/`）

- `utils.llm_utils.chat` 默认 `timeout=60`，PRD §5.2 表述「超时由 utils 默认 20s 控制」；本模块调用时显式传 `timeout=20` 与之对齐。若希望 `chat_json` 与 `chat` 默认一致，可在 `main` 调整。
- `utils.rerank_utils.rerank` 在 `documents` 为空时返回 `[]`；本模块在 0 候选时不会调用 rerank。
