# Worker B 变更请求（`docs/change-requests/query-processor.md`）

> 角色：Worker B（`feat/query-processor`）　｜　基线：`contracts/` v1.4（`6dc1f59`：方向 C 易方达单公司 + SSE `stage` 阶段事件）
> 说明：本文件用于向 supervisor 提单契约/共享层变更；**当前无必须变更项，无未决 CR**。

## 未决 CR

无。

## 契约 v1.4 执行记录（阶段进度事件 `stage`）

按 `contracts/api.md` §2.2 / §3.4（`contracts/CHANGELOG.md` v1.4）在 `stream_answer` 流式链路中新增 best-effort 阶段事件，实现口径如下（均未改契约/共享层）：

| `stage` | `message` | 发出位置 | 说明 |
|---|---|---|---|
| `retrieving` | `正在检索知识库…` | `nodes/c_retrieve.py::run` 入口（过滤/编码/Milvus 之前） | 进入检索阶段前 |
| `reranking` | `正在重排相关资料…` | `nodes/d_rerank.py::run`（有候选、调用 `rerank` 之前） | rerank 降级时也已发出 |
| `generating` | `大模型生成中…` | `nodes/f_generate.py::run` 入口（`stream_chat` 之前） | 恒先于首个 `delta` |

- 事件形态：`{"type":"stage","stage":<str>,"message":<str>}`；顺序 `meta` → `stage`（0–3 次，按 `retrieving → reranking → generating`）→ `delta*` → `done`；原有 `meta`/`delta`/`done` 字段与顺序不变。
- 早退路径（投资建议/收益承诺/越界/闲聊）不发 `stage`；无依据路径保留实际进入阶段的 stage（judge 拒绝 → `retrieving, reranking`；0 召回/缺集合 → `retrieving`；生成后零有效引用替换 → 3 个）。
- best-effort：`events.emit_stage` 吞掉一切异常；节点调用点再加 `try/except`；`service._normalize_custom_event` 仅转发 `stage ∈ STAGE_MESSAGES` 且 `message` 非空的事件，未知/畸形自定义事件静默丢弃；不改变答案正文、引用、合规与 Langfuse trace。
- `stage` 仅表示进度，不落库、不进入 `AnswerResult`；`query_server` 负责把 `{"type":"stage",...}` 原样转发为 SSE `event: stage`（不落库）。
- CLI `--stream` 额外打印 `[stage] <stage> <message>` 行（仅本地调试展示）。
- 验证：离线单测 199 passed（新增 `test_events.py` 7 项 + `test_service_stream.py` 阶段用例 + `test_observability.py` trace 不受影响用例 + `test_cli.py` 阶段输出用例）；真实全链路 8 passed（48.17s）与真实组件联调 10 passed/1 skipped（39.33s），真实阶段事件样例与 `trace_id` 见 `docs/reports/query-processor.md` §4.4/§4.5。
- 备注（观察项，非 CR）：v2 语料下短问题「易方达货币A的基金代码、管理费和托管费分别是多少？」在 `RECALL_TOP_K=30` 下未召回费用块（`37093a70…:0006`），`e_judge` 正确判 `no_evidence`；属检索召回质量观察，如需调整召回策略请 supervisor 在 main 评估（涉及契约 `RECALL_TOP_K`）。

## 阻塞登记（Phase 2 更新：B-1 / B-2 均已解决）

| 编号 | 阻塞项 | 状态 | 证据 / 解除记录 |
|---|---|---|---|
| B-1 | 种子语料未导入 | ✅ **已解决（2026-12-21）** | Phase 2：main 合并 Worker A 并导入 v1 语料（23 docs / 1114 chunks），全链路 8 passed in 52.26s。Phase 3：语料切换为方向 C「易方达单公司」v2（Mongo `documents(completed)=19`、`chunks=1252`，Milvus `fin_chunks_v1` `row_count=1252`），集成测试已适配 v2 并复跑 **8 passed in 48.17s**（`test_integration_pipeline.py -m integration -s`；摘要见 `docs/reports/query-processor.md` §4.2） |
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
