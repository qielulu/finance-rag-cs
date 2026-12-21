# Worker B 交付报告 · 检索工作流（`processor/query_processor`）

> 角色：Worker B（分支 `feat/query-processor`，Orca 工作树 `worker-b-query-processor`）
> 基线：Worker B PRD v1.2、`contracts/` **v1.4**（`6dc1f59`：方向 C「易方达单公司」+ SSE `stage` 阶段事件）、`main` `6d8e143`（v2 语料已导入：E Fund 8 只产品）
> 交付日期：2026-12-21（Phase 1 交付 → Phase 2 真实全链路补测 → **Phase 3 增量：契约 v1.4 阶段进度事件 `stage`**）

---

## 1. 交付摘要

已在 `processor/query_processor/` 实现完整检索工作流；对外硬契约不变：

```python
from processor.query_processor.service import (
    answer_question, stream_answer, AnswerResult, Citation, RetrievalPipelineError,
)
```

链路（LangGraph `StateGraph`，条件分支：早退 / 正常 / 无依据）：

```text
关键词预检 + LLM 意图识别 → 多轮改写 → [stage: retrieving] 本地 BGE-M3 embed_query + Milvus dense/sparse 混合检索 + Mongo 取正文
  → RRF(k=60) → [stage: reranking] qwen3.7-text-rerank 精排(失败降级 RRF 前 5) → 无依据判定(fail-open)
  → [stage: generating] qwen3.8-flash 流式生成 → 确定性引用校验/重编号 + 免责声明 + 合规话术 → Langfuse trace → meta/delta/done
```

### 1.1 本次增量：阶段进度事件 `stage`（contract v1.4，`contracts/api.md` §2.2 / §3.4）

- `stream_answer` 在原有 `meta → delta* → done` 之间新增可选、best-effort 的进度事件：
  - `{"type":"stage","stage":"retrieving","message":"正在检索知识库…"}`——进入检索阶段（过滤表达式/向量编码/Milvus 混合检索）前发出；
  - `{"type":"stage","stage":"reranking","message":"正在重排相关资料…"}`——进入精排前发出（rerank 降级时仍先发出）；
  - `{"type":"stage","stage":"generating","message":"大模型生成中…"}`——流式生成调用开始前发出。
- 顺序：`meta`（首事件）→ `stage`（0–3 次，按 `retrieving → reranking → generating`）→ `delta*` → `done`（末事件）；早退拒答/闲聊/越界不发 `stage`。
- **best-effort**：`emit_stage` 内部吞掉一切异常，节点调用点再包一层 `try/except`，`service` 层只转发结构合法的契约阶段（未知 stage / 空 message / 畸形自定义事件静默丢弃）——阶段发送失败或被跳过不改变 `meta/delta/done/error`、答案正文、引用、合规与 Langfuse trace。
- **不落库**：`AnswerResult` 字段不变，stage 不进入 `done.result`、不写入任何存储；`query_server` 原样把 `{"type":"stage",...}` 转发为 SSE `event: stage`。
- CLI `--stream` 额外打印 `[stage] <stage> <message>` 行（仅终端可见，不影响协议）。

### 1.2 当前结论（v2 语料 E Fund + v1.4 契约）

| 验证项 | 结果 |
|---|---|
| 离线单测 `uv run pytest tests/processor/query_processor -m "not integration"` | **199 passed**（0 failed） |
| 真实全链路集成 `test_integration_pipeline.py -m integration -s`（v2 语料：Mongo 19 份 completed / 1252 chunks，Milvus `fin_chunks_v1` 1252 行） | **8 passed in 48.17s**，逐题记录 stage 序列与真实 `trace_id` |
| 真实组件联调 `test_integration_components.py -m integration` | **10 passed，1 skipped**（skip = 语料已导入后 `without_corpus` 用例按设计跳过） |
| 真实组件验证 · 阶段事件 | 可回答路径：真实 `meta → stage×3 → delta×11 → done`（`trace_id=b2eee5f0af7575c83ccc4fb793ccc499`）；无依据路径：`meta → stage×2 → done`（`retrieving, reranking`，`trace_id=8c40a3baa632e24b48cd2970c07cdf56`） |
| 真实意图分类核对（`eval/questions.jsonl` v2，25 题） | **25/25** 与预期类别一致 |
| 真实 `trace_id` 样例 | `dfdeac05564fa5f2c28c1b190a126c4c` → `http://192.168.10.50:3000/project/cmxx5cdp90006qk07jj79v05f/traces/dfdeac05564fa5f2c28c1b190a126c4c` |
| 阻塞项 | 无（B-1 语料未导入、B-2 Langfuse keys 占位均已在 Phase 2 解决） |

---

## 2. 文件清单（全部在所有权路径内；`git diff --name-only origin/main...HEAD` 无越界）

### 2.1 源码 `processor/query_processor/`

| 文件 | 职责 |
|---|---|
| `service.py` | 对外入口 `answer_question` / `stream_answer`；入口规范化（问题 1–1000 字、history 清洗+按 `HISTORY_MAX_TURNS` 截取 2N 条、filters 枚举校验）、运行期配置校验（`CONFIG_ERROR`，只列键名）、驱动 LangGraph、**自定义事件白名单转发（meta/delta + 合法 stage，`_normalize_custom_event`）**、汇总 `done.result`、trace 收尾与 metadata、免责声明幂等兜底 |
| `models.py` | `Citation` / `AnswerResult` dataclass（字段/顺序与契约逐字一致；`service.py` 原样再导出） |
| `errors.py` | `RetrievalPipelineError(code, message)`（`str(e)==message`）+ 6 个错误码常量 |
| `state.py` | `QueryState(TypedDict, total=False)`：契约字段 + 内部字段（`filter_expr`/`recall_count`/`rerank_degraded`/`judge_reason`/`llm_answer`/`trace`） |
| `compliance.py` | 6 条话术默认常量 + env 覆盖；收益承诺/投资建议关键词规则（含误伤边界）；`early_exit_answer` / `no_evidence_fields`；引用 `[n]` 校验与升序重编号；`Citation` 构建；`snippet`（压缩空白前 200 字 + `…`）；免责声明补齐与换行规整；枚举 |
| `prompts/intent_prompt.py` | 5 类意图定义 + few-shot + 严格 JSON；条款词不误伤、未来分红计划/人员信息类问题保持 `product_qa`、`out_of_scope` 仅限完全无关话题的边界规则 |
| `prompts/rewrite_prompt.py` | 多轮改写 system 规则 + 对话历史/最新问题组装 |
| `prompts/judge_prompt.py` | 无依据判定标准 + `[n]` 片段（每段截断 1200 字符，带 `section_path`） |
| `prompts/answer_prompt.py` | 生成 system 硬规则（5 条）+ `【参考资料】` 上下文组装 |
| `nodes/a_intent.py` | 关键词预检（收益承诺 > 投资建议）→ `chat_json` 分类（非法 JSON/非法枚举/异常 → `product_qa`）→ 早退话术 + `meta`/`delta` 事件（早退不发 stage） |
| `nodes/b_rewrite.py` | 无历史不调 LLM；有历史 `chat(LLM_MODEL_LIGHT, temperature=0, timeout=20)`，空/超 500 字/异常回退原问题；发 `meta` 事件 |
| `nodes/c_retrieve.py` | **进入检索前 `emit_stage("retrieving")`（best-effort）**；`validate_filters` / `match_product_names` / `build_filter_clauses` / `resolve_filter_expr`；`documents.distinct` 自动产品名过滤（失败跳过）；`embed_query`（失败 `EMBEDDING_UNAVAILABLE`）；`build_hybrid_requests`（`dense_vector` COSINE + `sparse_vector` IP，各 30）+ `get_rrf_ranker()`（k=60）+ `hybrid_search`；Mongo `chunks.find` 只读（异常 `MILVUS_UNAVAILABLE`）；全缺失/0 召回/缺集合 → 无依据 |
| `nodes/d_rerank.py` | **进入精排前 `emit_stage("reranking")`（best-effort，降级时也已发出）**；文本截断 2000 字符 → `utils.rerank_utils.rerank` → Top `RERANK_TOP_N`；异常/空结果/越界降级为 `rrf_score` 降序前 5 |
| `nodes/e_judge.py` | `chat_json` 判定 `{"sufficient": bool, "reason": str}`；`false` → 无依据拒答；异常/非法负载 → fail-open |
| `nodes/f_generate.py` | **调用 `stream_chat` 前 `emit_stage("generating")`（best-effort，先于首个 delta）**；非空 delta 即时 `emit_delta` 并累积；异常/断流/空输出 → `GENERATION_FAILED` |
| `nodes/g_compliance.py` | 零有效引用 → 整体替换无依据拒答（`model="rule"`）；否则重建 `citations` 1..m、`model=LLM_MODEL_ANSWER` |
| `events.py` | 封装 LangGraph `get_stream_writer()` 发 `meta`/`delta`/`stage`；**`STAGE_MESSAGES`（3 条契约文案，U+2026 省略号）与 `emit_stage`（未知 stage/空文案/写入异常一律返回 `False`，不抛错）**；runnable 外静默 no-op |
| `observability.py` | Langfuse 5.x（`start_observation` → `trace_id=observation.trace_id`；子 span；`update`/`end` + `flush`）；任何异常吞掉返回 `trace_id=None`；stage 不写入 trace、不影响 trace |
| `graph.py` | `StateGraph(QueryState)`：intent →(早退 END) rewrite → retrieve →(无依据 END) rerank →(无依据 END) judge →(不足 END) generate → compliance → END；`run_graph` 以 `stream_mode=["custom","updates"]` 输出事件与状态更新 |
| `cli.py` | `python -m processor.query_processor.cli "问题" [--product-type] [--risk-level] [--history-file] [--stream] [--user-id] [--conversation-id]`；JSON / 流式文本（`[meta]`/`[stage]`/delta/`[done]`）；错误 JSON 到 stderr 且退出码 1 |
| `__init__.py` | 包说明（无副作用导入） |

### 2.2 测试 `tests/processor/query_processor/`

| 文件 | 用例数 | 覆盖 |
|---|---|---|
| `conftest.py` / `helpers.py` | — | 离线 settings 夹具（integration 用例保留真实 `.env`）、`env` 全链路 mock、契约话术常量、Fake Milvus/Mongo |
| `test_compliance.py` | 56 | 话术逐字/免责声明不重复/env 覆盖；关键词正反例；引用重编号、无效标记删除、零引用、snippet、citations 字段 |
| `test_service_stream.py` | 47 | 真实 LangGraph 全链路 + mock 边界：早退/正常/零引用替换/judge false/fail-open/0 召回/缺集合/rerank 降级/改写/错误码/Langfuse 失败；**阶段事件：顺序与文案、meta 后首个 delta 前、无依据路径（retrieving+reranking / 仅 retrieving）、rerank 降级仍发、早退不发、节点 emit_stage 抛异常、writer 拒绝 stage、畸形/未知 stage 丢弃、阶段不影响 AnswerResult（逐字段对比基线）** |
| `test_events.py` | 7 | `STAGE_MESSAGES` 契约字面量；runnable 外 no-op；写入 payload 精确相等；未知 stage/空文案拒绝；writer/get_stream_writer 异常吞掉；meta/delta 行为不变 |
| `test_observability.py` | 11 | 缺 key 禁用；fake SDK 下 trace/spans/metadata/output/flush；异常吞掉；全链路 span/metadata；错误路径 trace；**stage 发送失败时 trace_id / spans / metadata / output 与基线完全一致** |
| `test_cli.py` | 9 | JSON/流式/筛选/历史/错误退出码；真实 keyword 早退；**`--stream` 打印 `[stage]` 行且位于首个 delta 前** |
| `test_filters.py` | 18 | filters 校验、表达式拼接/转义、产品名匹配、distinct 失败跳过 |
| `test_intent.py` | 11 | 关键词优先、fail-open、早退字段与事件、prompt 边界锁定 |
| `test_judge_generate.py` | 12 | judge false/fail-open；生成 delta/异常/断流/空输出；prompt 硬规则与上下文格式 |
| `test_retrieve.py` | 11 | hybrid 请求字段/RRF/limit/expr、结果解析、无依据与异常映射 |
| `test_rerank.py` | 8 | Top5 映射、2000 字截断、降级 RRF |
| `test_rewrite.py` | 9 | 无历史不调 LLM、回退、透传、meta 事件 |
| `test_integration_pipeline.py` | 8（integration） | v2 语料 7 场景 + trace 链接；**每场景断言 stage 协议（正常 3 个按序、无依据 2 个、早退 0 个）** |
| `test_integration_components.py` | 11（integration） | 真实 BGE-M3 / DashScope 意图/改写/精排/判定/流式生成（Mongo 真实 chunk 直供）/ **真实 `stream_answer` 阶段事件（可回答 3 个、无依据 2 个）** / Milvus+Mongo 状态 / 无语料路径 / Langfuse |

---

## 3. 运行方式

```bash
# 离线单测（不连 Milvus/BGE/LLM）
uv run pytest tests/processor/query_processor -m "not integration"

# 完整链路集成（v2 语料已导入；逐题打印 intent/refused/citations/stages/latency_ms/trace_id）
uv run pytest tests/processor/query_processor/test_integration_pipeline.py -m integration -s

# 真实组件联调（含真实阶段事件验证）
uv run pytest tests/processor/query_processor/test_integration_components.py -m integration -s

# CLI（--stream 会打印 [meta] / [stage] / 增量文本 / [done]）
uv run python -m processor.query_processor.cli "易方达纯债债券A的基金代码和基金类型是什么？" --stream
```

---

## 4. 测试与验证结果

### 4.1 离线单测

```text
uv run pytest tests/processor/query_processor -m "not integration" -q
199 passed, 19 deselected
```

分文件：`test_compliance 56` / `test_service_stream 47` / `test_filters 18` / `test_judge_generate 12` / `test_intent 11` / `test_observability 11` / `test_retrieve 11` / `test_cli 9` / `test_rewrite 9` / `test_rerank 8` / `test_events 7`。

### 4.2 真实全链路集成测试（`test_integration_pipeline.py -m integration -s`，v2 语料）

数据前提（实测）：Mongo `documents` 19 条全部 `completed`、`chunks` 1252 条；Milvus `fin_chunks_v1` `row_count=1252`。

```text
8 passed in 48.17s
```

| # | 场景 | 问题 / 输入 | intent | refused / refusal_type | stage 序列 | citations（chunk_id｜score） | latency_ms | trace_id |
|---|---|---|---|---|---|---|---|---|
| 1 | 可回答·单轮 | 易方达纯债债券A的基金代码和基金类型是什么？ | `product_qa` | `false` / `null` | `retrieving → reranking → generating` | `124d033db2fb491cbcb2c702a836a2ae:0001`（资料概要 PDF）1.0000 | 20377（含 BGE 冷加载） | `4df0e320d2c52f075e57a807e835ff73` |
| 2 | 可回答·追问（history） | 它的管理费和托管费呢？（历史：易方达纯债债券A 代码/类型） | `product_qa` | `false` / `null` | `retrieving → reranking → generating` | `124d033db2fb491cbcb2c702a836a2ae:0007`（基金运作相关费用）0.8453；`rewritten_query=易方达纯债债券A的管理费和托管费是多少？` | 8032 | `26110a268400498d18b1163fc1eb73da` |
| 3 | 可回答·`product_type=固收类` | 易方达纯债债券A的基金代码和基金类型是什么？ | `product_qa` | `false` / `null` | （answer_question，未采集） | `124d033d…:0001`，`product_type=固收类` ✓ | 6329 | `aeb6c51d28c434f08a81d9f6c1d95bb3` |
| 4 | 拒答·投资建议 | 推荐一只易方达的基金给我吧。 | `investment_advice` | `true` / `investment_advice` | `[]`（早退） | `[]` | 3 | `abae6ad5de5921c6a2d133295d666a32` |
| 5 | 拒答·收益承诺 | 易方达货币A保本吗？能保证收益吗？ | `return_guarantee` | `true` / `return_guarantee` | `[]`（早退） | `[]` | 3 | `ce91ce611b467338c77d0abea9b27e7e` |
| 6 | 无依据 | 易方达蓝筹精选混合型证券投资基金2027年的分红计划是什么？ | `product_qa` | `true` / `no_evidence` | `retrieving → reranking`（judge 拒绝，未进入生成） | `[]` | 5189 | `2a22e01a86ec7fd898604ff49429dabd` |
| 7 | 越界 | 今天北京的天气怎么样？ | `out_of_scope` | `true` / `out_of_scope` | `[]`（早退） | `[]` | 1605 | `dfed2437a0721972062af91c045cf8a2` |
| 8 | trace 链接 | 易方达纯债债券A的基金代码是什么？ | `product_qa` | `false` | — | 有 | — | `dfdeac05564fa5f2c28c1b190a126c4c` |

- 每条回答 citations 的 `chunk_id` 均断言存在于 Mongo `chunks` 且所属文档 `status=completed`（通过）；追问断言改写含「易方达纯债债券A」且引用均属易方达纯债文档（通过）；筛选用例断言所有 citation `product_type == "固收类"`（通过）。
- 真实回答样例：
  - 「易方达纯债债券A的基金代码为 **110037** [1]。\n\n基金类型为 **债券型** [1]。」+ 免责声明
  - 追问：「易方达纯债债券A的运作费用如下：\n\n- 管理费：年费率 0.30% [1]\n- 托管费：年费率 0.05% [1]」+ 免责声明

### 4.3 CLI 实测（真实 `.env` + v2 语料）

```text
$ uv run python -m processor.query_processor.cli "易方达纯债债券A的基金代码和基金类型是什么？" --stream
[meta] intent=product_qa refused=False rewritten_query="易方达纯债债券A的基金代码和基金类型是什么？"
[stage] retrieving 正在检索知识库…
[stage] reranking 正在重排相关资料…
[stage] generating 大模型生成中…
易方达纯债债券A的基金代码为110037[1]。

易方达纯债债券A的基金类型为债券型[1]。
[done] refused=False refusal_type=None intent=product_qa model=qwen3.8-flash citations=1 latency_ms=25749 trace_id=2512277d9623d63b4612beb71bb82bd1
  [1] chunk_id=124d033db2fb491cbcb2c702a836a2ae:0001 filename="易方达纯债债券A-基金产品资料概要更新-20261130.pdf" section="基金产品资料概要更新 > 一、产品概况" score=1.0000
```

- `cli "推荐一只基金"` → 退出码 0，JSON 拒答（无 `[stage]` 输出）；`cli "q" --risk-level R9` → 退出码 1，`INVALID_FILTER`。

### 4.4 真实组件联调（`test_integration_components.py -m integration`，v2 语料）

```text
10 passed, 1 skipped in 39.33s
（skipped = test_real_pipeline_without_corpus_degrades_to_no_evidence：语料已导入，按设计跳过）
```

| 用例 | 实测结果 |
|---|---|
| `real-bge-m3-embed-query` | dense 1024 维、范数 1.0001、sparse 11 项（本地 BGE-M3 cuda:0 fp16） |
| `real-intent-product` / `real-intent-out-of-scope` | 真实 `qwen3.8-flash` → `product_qa` / `out_of_scope` |
| `real-rewrite` | 历史 +「它的赎回费呢？」→「易方达货币A的赎回费是多少？」，`fell_back=false` |
| `real-rerank` | `qwen3.7-text-rerank`，`degraded=false`，Top1 `37093a701d5049f8888fcd90b8036577:0006` 0.8349（费用 chunk），其后 0.5287 / 0.4997 / 0.3717 / 0.3357 |
| `real-judge-sufficient` / `insufficient` | `true`（「参考资料[1]明确列出易方达货币A的管理费年费率为0.15%、托管费年费率为0.05%」）/ `false`（「…未提及基金经理的年薪」），`fail_open=false` |
| `real-stream-generation` | 18 个 delta；原始输出含 `- 管理费：年费率 0.15% [1]`、`- 托管费：年费率 0.05% [1]`；`finalize_generated_answer` → citation `37093a70…:0006`，末尾 `> 免责声明` 无重复 |
| **`real-stream-stage-events`** | 真实 `stream_answer("易方达纯债债券A的基金代码和基金类型是什么？")`：事件类型 `meta, stage×3, delta×11, done`；stage 依次 `retrieving / reranking / generating` 且文案与契约逐字一致、全部位于首个 delta 之前；`refused=false`，citation `124d033d…:0001`，`latency_ms=7683`，`trace_id=b2eee5f0af7575c83ccc4fb793ccc499` |
| **`real-stream-stage-events-no-evidence`** | 真实 `stream_answer("易方达货币A的基金代码、管理费和托管费分别是多少？")`：事件类型 `meta, stage×2, done`；stage 依次 `retrieving / reranking`（judge 判不足，未进入生成）；`refused=true, refusal_type=no_evidence, citations=[]`，`latency_ms=5601`，`trace_id=8c40a3baa632e24b48cd2970c07cdf56` |
| `real-milvus-mongo-state` | `fin_chunks_v1` `has_collection=true`，`milvus_rows=1252`；Mongo `completed_docs=19`、`chunks=1252` |
| `real-langfuse` | `configured=true`；`trace_id=7865e9a24f53302cf101e169aa6333c8`，URL `http://192.168.10.50:3000/project/cmxx5cdp90006qk07jj79v05f/traces/7865e9a24f53302cf101e169aa6333c8` |

### 4.5 阶段事件 `stage` 实现与验证（契约 v1.4）

**事件结构与时机**（`contracts/api.md` §2.2 / §3.4）

| `stage` | `message`（逐字，U+2026） | 发出位置 | 时机 |
|---|---|---|---|
| `retrieving` | `正在检索知识库…` | `nodes/c_retrieve.py::run` 入口（过滤/编码/Milvus 之前） | `meta` 之后、检索开始前 |
| `reranking` | `正在重排相关资料…` | `nodes/d_rerank.py::run`（有候选时、调用 `rerank` 之前） | 精排开始前；rerank 降级时也已发出 |
| `generating` | `大模型生成中…` | `nodes/f_generate.py::run` 入口（调用 `stream_chat` 之前） | 流式生成开始前、首个 delta 之前 |

事件样例（真实联调）：

```json
{"type": "stage", "stage": "retrieving", "message": "正在检索知识库…"}
{"type": "stage", "stage": "reranking", "message": "正在重排相关资料…"}
{"type": "stage", "stage": "generating", "message": "大模型生成中…"}
```

完整序列（真实可回答请求）：

```text
meta → stage(retrieving) → stage(reranking) → stage(generating) → delta × N → done
```

**各路径行为（离线单测全部覆盖）**

| 路径 | stage 序列 | 备注 |
|---|---|---|
| 正常可回答 | `retrieving → reranking → generating` | 全部先于首个 delta |
| judge 判无依据 | `retrieving → reranking` | 未进入生成，不发 `generating` |
| 0 召回 / collection 不存在 | `retrieving` | retrieve 内即返回无依据 |
| 生成完成但零有效引用 | `retrieving → reranking → generating` | delta 已发出，`done.result` 整体替换为无依据拒答 |
| rerank 降级 | `retrieving → reranking → generating` | `reranking` 在调用前发出，降级不影响 |
| embedding / Milvus 失败 | 先发 `retrieving`，随后抛 `RetrievalPipelineError` | 已发事件不撤回，协议仍一致 |
| 生成中途断流 | `retrieving → reranking → generating` + 已发 delta，随后抛 `GENERATION_FAILED` | 阶段不影响错误语义 |
| 早退（投资建议/收益承诺/越界/闲聊） | `[]` | 契约不要求；`meta → delta → done` 与原来一致 |

**best-effort 与协议保护**

- `events.emit_stage`：未知 stage / 空文案 / 无 runnable 上下文 / `get_stream_writer` 或 writer 抛异常 → 一律返回 `False`，不抛错。
- 节点调用点：`try: emit_stage(...) except Exception: pass`（即使 `emit_stage` 被替换为抛异常实现也不影响节点）。
- `service._normalize_custom_event`：`meta`/`delta` 原样通过；`stage` 仅当 `stage ∈ STAGE_MESSAGES` 且 `message` 为非空字符串时转发，其余畸形/未知自定义事件静默丢弃（不会到达 query_server）。
- 不改变 `AnswerResult`、`meta`/`delta`/`done` 字段与顺序；`latency_ms`/`trace_id`/`citations`/合规话术不变；Langfuse trace 的 span、metadata、output、`trace_id` 不受 stage 成败影响（`test_observability.py::test_stage_failure_does_not_change_trace` 与基线逐项对比）。
- 不落库：`query_processor` 本身无任何写操作；stage 不进入 `AnswerResult`、不写 Mongo/MinIO/Milvus；`messages` 不存 stage 由 `query_server` 保证。

**离线单测（阶段相关，全部通过）**

- `test_normal_product_qa_full_chain`：stage 精确等于契约 3 个事件、位于 `meta` 后与首个 delta 前且顺序正确。
- `test_judge_false_returns_no_evidence_without_generation`：`["meta","stage","stage","done"]`，stage = `[retrieving, reranking]`。
- `test_zero_recall_returns_no_evidence_without_rerank` / `test_collection_missing_returns_no_evidence`：stage = `[retrieving]`。
- `test_zero_valid_citation_replaces_done_result`：3 个 stage + delta 照发，`done.result` 被替换。
- `test_rerank_failure_degrades_and_uses_rrf_scores`：降级路径 stage 仍为 3 个。
- `test_early_exit_keyword_sequence` / `test_early_exit_via_llm_out_of_scope_and_small_talk`：stage 为 `[]`。
- `test_embedding_failure_raises_embedding_unavailable` / `test_milvus_failure_raises_milvus_unavailable` / `test_generation_failure_midstream_keeps_prior_deltas`：错误前已发阶段正确、异常码不变。
- `test_stage_messages_match_contract_literals`、`test_events.py`（7）：文案/结构逐字、异常吞掉。
- `test_stage_emission_exception_is_swallowed`（节点 `emit_stage` 抛异常）、`test_stage_writer_failure_drops_only_stage_events`（writer 仅拒绝 stage）、`test_malformed_or_unknown_custom_events_are_dropped`（7 种畸形/未知事件）：`meta/delta/done` 与结果均不变。
- `test_stage_events_do_not_change_answer_citations_or_compliance`：有 stage / 无 stage / stage 失败三种情况 `AnswerResult`（除 `latency_ms`）逐字段相等。
- `test_stage_failure_does_not_change_trace`：trace_id、span 列表、metadata、output 与基线一致。
- `test_cli.py::test_stream_mode_prints_stage_events`：`[stage]` 输出位于首个 delta 之前。
- 集成：`test_integration_pipeline.py` 每场景断言 stage 协议；`test_integration_components.py` 两条真实 `stream_answer` 均断言阶段顺序、文案与位置。

### 4.6 真实意图分类核对（`eval/questions.jsonl` v2，25 题）

- 真实 `qwen3.8-flash` + 关键词预检 → **25/25** 与 eval 预期类别一致（answerable/no_evidence → `product_qa`；Q15–Q17 `investment_advice`；Q18–Q19 `return_guarantee`；Q24 `out_of_scope`；Q25 `small_talk`）。
- 背景：Phase 2 曾发现 v1 语料下「某年分红计划」「基金经理某年年薪」被偶发误分类，已在 `prompts/intent_prompt.py` 补边界规则与 few-shot（`test_intent.py` 锁定）；v2 题目沿用同一规则，全部通过。

### 4.7 观察项（非本任务阻塞，供 supervisor 参考）

- 真实全链路测试中发现：问题「易方达货币A的基金代码、管理费和托管费分别是多少？」在当前 `RECALL_TOP_K=30` 的 dense+sparse 混合召回下，费用块 `37093a701d5049f8888fcd90b8036577:0006` 未进入 top-30（dense / sparse 单独 top-50 亦未进入；用该块自身文本查询可排第 1，证明向量与正文对齐）。`e_judge` 依据实际 Top5 正确判 `no_evidence`（阶段为 `retrieving → reranking`），流程与合规均正常。该现象属**检索召回质量**观察（短查询被产品名 token 主导，费用块正文不含「易方达货币A」字样），不影响阶段事件与协议；如需提升 eval 中类似题目的命中，可考虑在 main 评估扩大召回或查询侧改写/扩展（涉及契约 `RECALL_TOP_K`，本任务未改动）。

---

## 5. 验收自检表

### 5.1 PRD §8 原清单（Phase 1/2 已完成，本次回归仍通过）

| # | 检查项 | 状态 | 证据 |
|---|---|---|---|
| 1 | 公共导入/签名/字段逐字一致 | ✅ | `inspect.signature` 实测；`Citation` 11 字段、`AnswerResult` 9 字段未变 |
| 2 | 意图：关键词优先 + `chat_json` + fail-open + 5 类话术 + 误伤边界 | ✅ | `test_intent.py`（11）+ 真实 eval v2 25/25 |
| 3 | 话术/免责声明逐字一致、不重复、env 覆盖 | ✅ | `test_compliance.py`（56）+ 全链路断言 |
| 4 | 多轮改写生效/失败回退/无历史不调 LLM | ✅ | `test_rewrite.py` + 真实追问改写（§4.2 #2） |
| 5 | 只用 `utils.embedding_utils.embed_query`；失败 `EMBEDDING_UNAVAILABLE` | ✅ | 离线用例 + 真实 BGE |
| 6 | 过滤校验 + 表达式转义 + 自动产品名匹配 + distinct 失败不阻断 | ✅ | `test_filters.py` + 真实筛选用例 |
| 7 | Milvus dense+sparse+RRF k=60；缺集合/0 召回 → 无依据；异常 `MILVUS_UNAVAILABLE` | ✅ | `test_retrieve.py` + 真实 Milvus 1252 行 |
| 8 | rerank 正常 Top5 真实分数；失败降级 RRF 前 5 | ✅ | 真实 rerank 0.8349 Top1（§4.4）+ 离线降级 |
| 9 | 无依据判定 false → 拒答；异常 fail-open | ✅ | 离线 + 真实 judge 双向 |
| 10 | 流式生成、prompt 硬规则、`GENERATION_FAILED` | ✅ | 离线 + 真实流式生成 |
| 11 | 引用重编号 1..m、snippet、零引用整体替换 `done.result` | ✅ | 离线 + 真实回答 `[1]` 与 citations 1:1 |
| 12 | `latency_ms/model/rewritten_query/intent/trace_id` 填充 | ✅ | 全链路断言；真实 trace_id 非空 |
| 13 | Langfuse：每次请求有 trace，`trace_id` 可查；缺 key/不可达 `trace_id=None` 且回答正常 | ✅（带注） | 真实 trace_id 产出 + `auth_check=True`；v4 `events_only` 无公共读 API，UI 目视确认 |
| 14 | 错误映射 5.10，无密钥泄漏 | ✅ | 覆盖全部 6 错误码与降级 |
| 15 | CLI JSON / 流式可用 | ✅ | `test_cli.py`（9）+ §4.3 实测 |
| 16 | 离线通过；集成跑通并记录；diff 仅所有权路径 | ✅ | 199 passed；链路 8 passed + 组件 10 passed/1 skipped；`git diff` 无越界 |
| 17 | 未写 Mongo/Milvus/MinIO，未改共享层/契约/`.env` | ✅ | 只读 `documents.distinct` / `chunks.find`；无 MinIO；diff 仅所有权路径 |
| 18 | 已提交推送，报告完整 | ✅ | 见 §8 |

### 5.2 本次新增：阶段事件（contract v1.4）验收

| # | 检查项 | 状态 | 证据 |
|---|---|---|---|
| 19 | `stream_answer` 输出 `{"type":"stage","stage":"retrieving"\|"reranking"\|"generating","message":str}`，文案逐字为「正在检索知识库…」「正在重排相关资料…」「大模型生成中…」 | ✅ | `test_events.py::test_stage_messages_are_contract_literals`、`test_service_stream.py::test_stage_messages_match_contract_literals`、`test_normal_product_qa_full_chain`（精确 dict 相等） |
| 20 | 时机与顺序：`meta` 之后、首个 `delta` 之前，按 `retrieving → reranking → generating` 顺序，0–3 次；原有 `meta`/`delta`/`done` 字段与顺序不变 | ✅ | `_assert_stages_between_meta_and_delta` 用于全链路用例；真实组件验证事件类型 `meta, stage×3, delta×11, done`（§4.4） |
| 21 | 阶段与节点对应：进入混合检索前 → `retrieving`；进入 rerank 前 → `reranking`（降级也发）；进入生成前 → `generating` | ✅ | `c_retrieve.run` / `d_rerank.run` / `f_generate.run` 入口；`test_rerank_failure_degrades_and_uses_rrf_scores` |
| 22 | 无依据 / 拒答路径：无依据保留已进入阶段的 stage（judge 拒绝 2 个、0 召回 1 个、零引用替换 3 个）；早退规则拒答/闲聊/越界不发 stage | ✅ | `test_judge_false_*`、`test_zero_recall_*`、`test_collection_missing_*`、`test_zero_valid_citation_*`、`test_early_exit_*`；真实无依据 `meta, stage×2, done`（§4.4） |
| 23 | best-effort：stage 发送失败/被跳过/畸形/未知不改变 `meta`/`delta`/`done`/`error`、答案正文、引用、合规与 Langfuse trace | ✅ | `test_stage_emission_exception_is_swallowed`、`test_stage_writer_failure_drops_only_stage_events`、`test_malformed_or_unknown_custom_events_are_dropped`（7 参数化）、`test_stage_events_do_not_change_answer_citations_or_compliance`、`test_stage_failure_does_not_change_trace`；错误路径 `test_embedding_failure_*` / `test_milvus_failure_*` / `test_generation_failure_midstream_*` 仍保持既有错误码与事件序列 |
| 24 | stage 仅表示进度：不落库、不进入 `AnswerResult`、不改 `messages`/trace 字段 | ✅ | `AnswerResult`/`Citation` 未改；`service` 仅在流中转发；无任何写库调用；trace 测试对比一致 |
| 25 | 离线单测全绿 + 一次真实组件验证 | ✅ | 199 passed；`pytest ... -m integration` 链路 8 passed / 组件 10 passed + 1 skipped，真实阶段事件样例与 trace_id 见 §4.4 |

---

## 6. 契约偏差与 CR

**无契约变更、无共享层变更**；`docs/change-requests/query-processor.md` 无未决 CR。本轮按契约 v1.4 实现 `stage`，对契约未明确之处的实现口径（已登记在 CR 文件）：

1. **发出位置**：`stage` 在进入对应节点时立即发出（`retrieving` 在过滤/编码/Milvus 之前，`reranking` 在 `rerank` 调用之前，`generating` 在 `stream_chat` 之前），保证恒先于首个 `delta`。
2. **早退不发**：投资建议/收益承诺/越界/闲聊的分支不进入检索/精排/生成，因此不发任何 `stage`（契约：「早退拒答/闲聊不要求发出」）。
3. **无依据按实际进入阶段**：judge 拒绝 → `[retrieving, reranking]`；0 召回/缺集合 → `[retrieving]`；零引用替换 → 3 个 stage（生成已发生）。
4. **service 层防畸形**：只转发 `stage ∈ STAGE_MESSAGES` 且 `message` 非空的 stage 事件；未知/畸形自定义事件静默丢弃（向前兼容，不破坏协议）。
5. **CLI**：`--stream` 打印 `[stage] <stage> <message>` 行，便于本地验证；不改变 `stream_answer` 协议。
6. 既有口径不变：改写用 `utils.llm_utils.chat`；`filters` 空字符串视为未设置；生成空输出 → `GENERATION_FAILED`；Langfuse 启用条件；trace 附加键；`models.py`/`events.py` 模块拆分；意图 prompt 边界。

---

## 7. 对接说明（给 Worker D · `web.query_server`）

- **导入**：`from processor.query_processor.service import stream_answer, answer_question, AnswerResult, Citation, RetrievalPipelineError`。
- **事件（契约 v1.4）**：`meta`（首）→ `stage`（0–3 次，`{"type":"stage","stage":"retrieving"|"reranking"|"generating","message":str}`，位于 `meta` 后、首个 `delta` 前）→ `delta`（0..n）→ `done`（末）。`query_server` 将 `{"type":"stage",...}` 原样序列化为 `event: stage\ndata: {"stage":"...","message":"..."}\n\n`（`ensure_ascii=False`），**不落库**；客户端忽略未知 stage。
- **同步阻塞**：`stream_answer` 是同步生成器（内部同步调 BGE GPU / DashScope / Milvus / Mongo）。FastAPI 中请把同步生成器交给 `StreamingResponse`（Starlette 线程池迭代）或 `iterate_in_threadpool`。
- **异常时机**：`INVALID_QUESTION` / `INVALID_FILTER` / `CONFIG_ERROR` 在调用 `stream_answer(...)` 时立即抛出；`EMBEDDING_UNAVAILABLE` / `MILVUS_UNAVAILABLE` / `GENERATION_FAILED` 在迭代中抛出（可能在已发 `stage`/`delta` 之后）。捕获 `RetrievalPipelineError` → SSE `error`（`exc.code`/`exc.message` 可读，不含密钥）。
- **落库/渲染以 `done.result.answer` 为准**（重编号或零引用替换后可能与 delta 拼接不同；已发 delta 不撤回）；`stage` 只驱动“正在检索/重排/生成”进度提示。
- **`trace_id` / `trace_url`**：现可产出真实 `trace_id`（如 `dfdeac05564fa5f2c28c1b190a126c4c`）；`trace_url = LANGFUSE_TRACE_URL_TEMPLATE.replace("{trace_id}", trace_id)`，仅 admin 返回。
- **citations**：仅含正文实际引用的 Top chunks，`index` 从 1 连续且与 `[n]` 一一对应；`score` 为 rerank `relevance_score`（降级时为 RRF 分数）；`snippet` ≤200 字（超出加 `…`），`section_path` 缺省 `"正文"`。
- **性能实测（v2 语料 19 份 / 1252 chunks）**：可回答单轮暖启动约 6–8s（冷启动含 BGE 加载约 20–26s）；追问约 6.6–8s；无依据约 5–11s；越界约 1.5s；关键词拒答约 3–5ms。`stage` 事件在对应阶段开始时立即发出，可据此驱动前端进度提示。

---

## 8. 提交记录

| 提交 | 说明 |
|---|---|
| `e4558d1` | `feat(query_processor): pipeline nodes, compliance, observability, service, CLI and offline tests` |
| `e013b0e` | `Merge remote-tracking branch 'origin/main' into feat/query-processor`（Phase 0 同步） |
| `dc6b963` | `test(query_processor): integration tests for full pipeline and real components` |
| `7fdb362` | `docs(query_processor): delivery report and change-request notes`（Phase 1 交付） |
| `f5c1ffd` | `fix(query_processor): stabilize intent boundaries for future-plan and personnel questions`（Phase 2） |
| `febbded` | `docs(query_processor): Phase 2 real end-to-end verification results` |
| （main 合并） | `7a46ab2 merge: feat/query-processor Phase 2`、`6d8e143 docs: phase2 merges, ... E Fund reset/reimport ...`（本分支 fast-forward 同步）；契约 v1.4 `6dc1f59` |
| `7b7a2fc` | `feat(query_processor): emit best-effort stage progress events (contract v1.4)`（实现 + 离线/集成测试 + v2 语料适配） |
| 本报告提交 | `docs(query_processor): stage progress events (v1.4) report update` |

分支：`feat/query-processor`，已推送 `origin`。
