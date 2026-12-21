# Worker B 交付报告 · 检索工作流（`processor/query_processor`）

> 角色：Worker B（分支 `feat/query-processor`，Orca 工作树 `worker-b-query-processor`）
> 基线：Worker B PRD v1.2、`contracts/` v1.2、`main` 提交 `43ecdf4`（已 `git merge origin/main` 同步）
> 交付日期：2026-12-21

---

## 1. 交付摘要

已在 `processor/query_processor/` 实现完整检索工作流，并按要求对外暴露：

```python
from processor.query_processor.service import (
    answer_question, stream_answer, AnswerResult, Citation, RetrievalPipelineError,
)
```

链路（LangGraph `StateGraph`，条件分支：早退 / 正常 / 无依据）：

```text
关键词预检 + LLM 意图识别 → 多轮改写 → 本地 BGE-M3 embed_query + Milvus dense/sparse 混合检索(过滤表达式) + Mongo 取正文
  → RRF(k=60) → qwen3.7-text-rerank 精排(失败降级 RRF 前 5) → 无依据判定(fail-open) → qwen3.8-flash 流式生成
  → 确定性引用校验/重编号 + 免责声明 + 合规话术 → Langfuse trace(失败不影响回答) → meta/delta/done
```

- **离线单测**：`uv run pytest tests/processor/query_processor -m "not integration"` → **177 passed**（0 failed）。
- **真实组件联调**（BGE-M3 / DashScope LLM / qwen3.7-text-rerank / Milvus / Mongo）：**8 passed，1 skipped（Langfuse 未配置）**，结果见 §4.2。
- **完整链路集成测试（真实语料 7 场景）**：**阻塞并完全 skip（8 skipped，附原因）**——种子语料尚未导入（Mongo `documents(completed)=0`、`chunks=0`，Milvus `fin_chunks_v1` 存在但 0 行；Worker A 的 `feat/import-processor` 尚未合入/推送）。
- **真实 Langfuse `trace_id`**：**阻塞（未产出，不伪造）**——`.env`（含 main 仓库）中 `LANGFUSE_PUBLIC_KEY` / `LANGFUSE_SECRET_KEY` / `LANGFUSE_TRACE_URL_TEMPLATE` 仍为占位符；Langfuse 宿主机 `http://192.168.10.50:3000/api/public/health` 实测 200 OK（version 4.101.0）。当前所有真实请求 `trace_id=None`，回答功能不受影响。
- 契约与共享层**无改动**（无未决 CR；实现说明见 §6）。

---

## 2. 文件清单（全部在所有权路径内）

### 2.1 源码 `processor/query_processor/`

| 文件 | 职责 |
|---|---|
| `service.py` | 对外入口 `answer_question` / `stream_answer`；入口规范化（问题 1–1000 字、history 清洗+按 `HISTORY_MAX_TURNS` 截取 2N 条、filters 枚举校验）、运行期配置校验（`CONFIG_ERROR`，只列键名）、驱动 LangGraph、汇总 `done.result`、trace 收尾与 metadata、免责声明幂等兜底 |
| `models.py` | `Citation` / `AnswerResult` dataclass（字段/顺序与契约逐字一致；`service.py` 原样再导出，导入路径不变） |
| `errors.py` | `RetrievalPipelineError(code, message)`（`str(e)==message`）+ 6 个错误码常量 |
| `state.py` | `QueryState(TypedDict, total=False)`：契约字段 + 内部字段（`filter_expr`/`recall_count`/`rerank_degraded`/`judge_reason`/`llm_answer`/`trace`） |
| `compliance.py` | 6 条话术默认常量 + env 覆盖；收益承诺/投资建议关键词规则（含误伤边界）；`early_exit_answer` / `no_evidence_fields`；引用 `[n]` 校验与升序重编号（删除无效编号并清理空格）；`Citation` 构建；`snippet`（压缩空白前 200 字 + `…`）；免责声明补齐与换行规整；枚举 |
| `prompts/intent_prompt.py` | 5 类意图定义 + few-shot + 严格 JSON 输出要求 |
| `prompts/rewrite_prompt.py` | 多轮改写 system 规则 + 对话历史/最新问题组装 |
| `prompts/judge_prompt.py` | 无依据判定标准 + `[n]` 片段（每段截断 1200 字符，带 `section_path`） |
| `prompts/answer_prompt.py` | 生成 system 硬规则（5 条）+ `【参考资料】` 上下文组装（`[n] 来源：…｜章节：…`） |
| `nodes/a_intent.py` | 关键词预检（收益承诺 > 投资建议）→ `chat_json` 分类（非法 JSON/非法枚举/异常 → `product_qa`）→ 早退话术 + `meta`/`delta` 事件 |
| `nodes/b_rewrite.py` | 无历史不调 LLM；有历史 `chat(LLM_MODEL_LIGHT, temperature=0, timeout=20)`，空/超 500 字/异常回退原问题；发 `meta` 事件 |
| `nodes/c_retrieve.py` | `validate_filters` / `match_product_names` / `build_filter_clauses` / `resolve_filter_expr`（纯函数，`escape_milvus_string`）；`documents.distinct("product_name", {"status":"completed"})`（失败仅跳过自动过滤）；`embed_query`（失败 `EMBEDDING_UNAVAILABLE`）；`build_hybrid_requests`（`dense_vector` COSINE + `sparse_vector` IP，各 30）+ `get_rrf_ranker()`（k=60）+ `hybrid_search`（collection 不存在 → 0 召回）；异常 `MILVUS_UNAVAILABLE`；Mongo `chunks.find({"_id": {"$in": ...}})` 只读（异常 `MILVUS_UNAVAILABLE`，message `读取分块数据失败：…`）；全缺失/0 召回 → 无依据 |
| `nodes/d_rerank.py` | 文本截断 2000 字符 → `utils.rerank_utils.rerank` → 取 Top `RERANK_TOP_N`（带真实 `relevance_score`）；任何异常/空结果/越界降级为 `rrf_score` 降序前 5，`score=rrf_score`，记 warning |
| `nodes/e_judge.py` | `chat_json` 判定 `{"sufficient": bool, "reason": str}`；`false` → 无依据拒答；异常/非法负载 → `sufficient=true`（fail-open） |
| `nodes/f_generate.py` | `stream_chat(model=LLM_MODEL_ANSWER, temperature=LLM_TEMPERATURE, max_tokens=900)`；非空 delta 即时 `emit_delta` 并累积；异常/断流/空输出 → `GENERATION_FAILED` |
| `nodes/g_compliance.py` | 调 `finalize_generated_answer`；零有效引用 → 整体替换无依据拒答（`model="rule"`）；否则重建 `citations` 1..m、`model=LLM_MODEL_ANSWER` |
| `events.py` | 封装 LangGraph `get_stream_writer()` 发 `meta`/`delta`（runnable 外静默 no-op） |
| `observability.py` | Langfuse 5.x（`Langfuse.start_observation` → `trace_id=observation.trace_id`；子 span `observation.start_observation`；`update`/`end` + `flush`）；任何异常吞掉返回 `trace_id=None` |
| `graph.py` | `StateGraph(QueryState)`：intent →(早退 END) rewrite → retrieve →(无依据 END) rerank →(无依据 END) judge →(不足 END) generate → compliance → END；`run_graph` 以 `stream_mode=["custom","updates"]` 输出事件与状态更新 |
| `cli.py` | `python -m processor.query_processor.cli "问题" [--product-type] [--risk-level] [--history-file] [--stream] [--user-id] [--conversation-id]`；JSON / 流式文本；错误 JSON 到 stderr 且退出码 1 |
| `__init__.py` | 包说明（无副作用导入） |

### 2.2 测试 `tests/processor/query_processor/`

| 文件 | 用例数 | 覆盖 |
|---|---|---|
| `conftest.py` / `helpers.py` | — | 离线 settings 夹具（非 integration 用例强制确定性配置并禁用 Langfuse）、`env` 全链路 mock、契约话术常量、Fake Milvus/Mongo |
| `test_compliance.py` | 56 | 话术逐字/免责声明不重复/env 覆盖；关键词正反例（`预期收益率`/`赎回费`/`申购规则`等不误伤）；引用重编号、无效标记删除、零引用、snippet、citations 字段 |
| `test_intent.py` | 10 | 关键词优先；非法 JSON/非法枚举/异常 → `product_qa`；早退字段与事件 |
| `test_rewrite.py` | 9 | 无历史不调 LLM；空/超长/异常回退；正常透传；meta 事件 |
| `test_filters.py` | 18 | filters 校验与 `INVALID_FILTER`；表达式拼接/转义；产品名单/多/最长/无命中/大小写；distinct 失败跳过 |
| `test_retrieve.py` | 11 | hybrid 请求字段（`dense_vector`/`sparse_vector`）、RRF k=60、limit=30、output_fields、expr；结果解析与去重；collection 不存在/0 召回/全缺失 → 无依据；连接/hybrid/Mongo 异常 → `MILVUS_UNAVAILABLE`；编码异常 → `EMBEDDING_UNAVAILABLE` |
| `test_rerank.py` | 8 | 正常 Top5 映射 `relevance_score`；2000 字符截断；异常/空/越界降级 RRF 前 5 |
| `test_judge_generate.py` | 12 | judge false→无依据、异常 fail-open；生成 delta 流/异常/断流/空输出；system prompt 5 条硬规则与上下文格式 |
| `test_observability.py` | 10 | 缺 key 禁用；fake SDK 下 trace/spans/metadata/output/flush；创建/flush 失败吞掉；全链路 span 与 metadata 完整性；错误路径 trace 收尾 |
| `test_service_stream.py` | 35 | 真实 LangGraph 全链路 + mock 外部边界：早退序列、正常序列、零引用替换、judge false、fail-open、0 召回、collection 缺失、rerank 降级、改写/历史截取、所有错误码、Langfuse 失败不影响回答、`answer_question` 一致性 |
| `test_cli.py` | 8 | JSON/流式/筛选/历史文件/错误退出码 + 真实 keyword 早退 CLI |
| `test_integration_pipeline.py` | 8（integration） | 真实语料 7 场景 + trace 链接验证；语料未导入时 skip 并给出原因 |
| `test_integration_components.py` | 9（integration） | 真实 BGE-M3 / DashScope 意图/改写/精排/判定/流式生成（seed 原文直供）/ Milvus+Mongo 状态 / 真实 pipeline（无语料 → 无依据）/ Langfuse 探针 |

---

## 3. 运行方式

```bash
# 离线单测（不连 Milvus/BGE/LLM）
uv run pytest tests/processor/query_processor -m "not integration"

# 真实组件联调（需真实 .env；seed 原文直供，不依赖语料入库）
uv run pytest tests/processor/query_processor/test_integration_components.py -m integration -s

# 完整链路集成（需种子语料已导入 Mongo + Milvus，否则自动 skip）
uv run pytest tests/processor/query_processor/test_integration_pipeline.py -m integration -s

# CLI
uv run python -m processor.query_processor.cli "天弘余额宝货币市场基金的管理费是多少？"
uv run python -m processor.query_processor.cli "它的赎回费呢？" --history-file history.json --stream
uv run python -m processor.query_processor.cli "易方达纯债债券型证券投资基金的代码" --product-type 固收类 --risk-level R2
```

---

## 4. 测试与验证结果

### 4.1 离线单测

```text
uv run pytest tests/processor/query_processor -m "not integration" -q
177 passed, 17 deselected in 0.75s
```

分文件：`test_compliance 56` / `test_service_stream 35` / `test_filters 18` / `test_judge_generate 12` / `test_retrieve 11` / `test_intent 10` / `test_observability 10` / `test_rewrite 9` / `test_cli 8` / `test_rerank 8`。

### 4.2 真实组件联调（`test_integration_components.py -m integration`）

```text
8 passed, 1 skipped in 31.33s   （skipped = Langfuse 未配置）
```

| 用例 | 实测结果（2026-12-21） |
|---|---|
| `real-bge-m3-embed-query` | 本地 BGE-M3 `embed_query("天弘余额宝货币市场基金的管理费是多少？")` → dense 1024 维、L2 范数 1.0001、sparse 13 项（非 fallback） |
| `real-intent-product` | `qwen3.8-flash` → `intent=product_qa, source=llm` |
| `real-intent-out-of-scope` | 「今天北京的天气怎么样？」→ `intent=out_of_scope, source=llm` |
| `real-rewrite` | 历史（天弘余额宝管理费/托管费）+「它的赎回费呢？」→ 改写为「天弘余额宝货币市场基金的赎回费是多少？」，`fell_back=false` |
| `real-rerank`（qwen3.7-text-rerank，seed md 原文段落直供） | `degraded=false`，Top5：`seed-md:0003 0.8721`、`seed-md:0004 0.6782`、`seed-md:0001 0.5148`、`seed-md:0002 0.4024`、`seed-md:0007 0.3888`（真实 `relevance_score`） |
| `real-judge-sufficient` | 管理费/托管费问题 → `sufficient=true, fail_open=false`，reason：「参考资料[1]明确列出天弘余额宝货币市场基金管理费为0.30%、托管费为0.07%。」 |
| `real-judge-insufficient` | 「基金经理2026年的年薪是多少？」→ `sufficient=false, fail_open=false`，reason：「参考资料仅披露基金经理姓名、任职日期等信息，未包含基金经理2026年年薪。」 |
| `real-stream-generation` | `qwen3.8-flash` 流式 13 个 delta；原始输出 55 字：「天弘余额宝货币市场基金运作费率如下：\n\n- 管理费：0.30%/年 [1]\n- 托管费：0.07%/年 [1]」；经 `finalize_generated_answer` → 引用 `seed-md:0003`（snippet 非空），末尾 `> 免责声明`，无重复 |
| `real-milvus-mongo-state` | `CHUNKS_COLLECTION=fin_chunks_v1`，`has_collection=true`，`milvus_rows=0`；Mongo `documents(completed)=0`、`chunks=0`（会话开始时尚无 collection，中途由他方创建但为空） |
| `real-pipeline-no-corpus`（真实 `stream_answer`） | 事件 `["meta","done"]`；真实意图 LLM → 真实 BGE-M3 → 真实 Milvus（0 行）→ `refused=true, refusal_type=no_evidence, model=rule, latency_ms=1829, trace_id=null`；答案含无依据话术 + 免责声明 |
| `real-langfuse` | **SKIPPED（阻塞）**：keys 占位，未发真实 trace；`observability.start_trace` 返回 `trace_id=None` |

> 说明：组件联调中的 rerank / judge / generate 使用 `data/seed/天弘余额宝货币市场基金-基金产品资料概要(更新)-20260626.md` 的**原文段落直供**上下文（未经 Milvus 检索），用于在不依赖语料入库的前提下验证真实模型调用、prompt 与引用后处理；不冒充完整链路结果。

### 4.3 CLI 实测（真实 `.env`）

| 命令 | 结果 |
|---|---|
| `cli "推荐一只基金"` | 退出码 0；JSON：`refused=true, refusal_type=investment_advice, intent=investment_advice, model=rule, citations=[], trace_id=null, latency_ms=11`；答案含标准话术 + `\n\n> 免责声明` |
| `cli "天弘余额宝货币市场基金的管理费是多少？" --stream` | 首行 `[meta] intent=product_qa refused=False rewritten_query="天弘余额宝货币市场基金的管理费是多少？"`；BGE-M3 冷加载 8.69s（cuda:0, fp16）；`[done] refused=True refusal_type=no_evidence intent=product_qa model=rule citations=0 latency_ms=16864 trace_id=None`；随后输出无依据话术全文 + 免责声明 |
| `cli "q" --risk-level R9` | 退出码 1；stderr：`{"error": {"code": "INVALID_FILTER", "message": "risk_level 不合法：R9"}}` |

### 4.4 完整链路集成测试（7 场景）——**阻塞，未执行**

```text
uv run pytest tests/processor/query_processor/test_integration_pipeline.py -m integration -rs
8 skipped in 0.35s
SKIPPED：种子语料尚未导入：Mongo documents(completed)=0，chunks=0，Milvus 实体数=-1。
```

| # | 场景 | 问题 | 预期 | 状态 |
|---|---|---|---|---|
| 1 | 可回答·单轮 | 天弘余额宝货币市场基金的管理费和托管费分别是多少？ | `product_qa`、`refused=false`、citations 可追溯 | ⛔ BLOCKED（语料未导入） |
| 2 | 可回答·追问（history） | 它的赎回费呢？（历史：天弘余额宝管理费/托管费） | 改写含「天弘余额宝」、引用指向该产品 | ⛔ BLOCKED |
| 3 | 可回答·筛选 `product_type=固收类` | 易方达纯债债券型证券投资基金的基金代码是什么？ | citations 均 `product_type=固收类` | ⛔ BLOCKED |
| 4 | 拒答·投资建议 | 推荐一只稳健的基金给我吧。 | `investment_advice`、无引用 | ⛔ BLOCKED（该路径本身不依赖语料；CLI/离线已用同类问题实测） |
| 5 | 拒答·收益承诺 | 天弘余额宝货币市场基金保本吗？能保证收益吗？ | `return_guarantee`、无引用 | ⛔ BLOCKED（同上，离线已验证） |
| 6 | 无依据 | 兴全合润混合型证券投资基金2027年的分红计划是什么？ | `refused=true, refusal_type=no_evidence` | ⛔ BLOCKED |
| 7 | 越界 | 今天北京的天气怎么样？ | `out_of_scope`、无引用 | ⛔ BLOCKED（真实 LLM 意图分类已在 §4.2 验证为 `out_of_scope`） |
| 8 | trace 链接 | 管理费问题 | `trace_id` 非空 + 模板 URL | ⛔ BLOCKED（语料 + Langfuse keys） |

**阻塞原因 B-1（语料）**：主分支尚无导入结果——`finance_rag.documents` 0 条、`chunks` 0 条，`fin_chunks_v1` 0 行；Worker A 的 `feat/import-processor` 仍是本地分支（`c0a01c6`）未推送/未合并。按 PRD §7「若语料未导入/collection 空，测试 skip 并说明」处理。
**解除方式**：导入 `data/seed` 后执行 `uv run pytest tests/processor/query_processor/test_integration_pipeline.py -m integration -s`，用例会打印每题 `intent / refused / refusal_type / citations(chunk_id, filename, section_path, score) / latency_ms / trace_id` 并断言 `chunk_id` 存在于 Mongo `chunks` 且所属文档 `completed`。

### 4.5 真实 `trace_id` —— **阻塞（不伪造）**

- 现状：`.env`（工作树副本与主仓库一致）中 `LANGFUSE_PUBLIC_KEY=replace-with-langfuse-public-key`、`LANGFUSE_SECRET_KEY=replace-with-langfuse-secret-key`、`LANGFUSE_TRACE_URL_TEMPLATE=…/replace-project-id/…` 均为占位符；`settings.langfuse_configured() == False`。supervisor 报告 `43ecdf4` 亦记录「Langfuse 三项仍为占位符」。因此**本次没有真实 `trace_id` 可写入报告**。
- 已实测：宿主机 `http://192.168.10.50:3000/api/public/health` → HTTP 200，`{"status":"OK","version":"4.101.0"}`；真实 pipeline 中 `trace_id=null` 且回答正常（降级路径符合契约）。
- 已离线验证（`test_observability.py`，fake SDK 客户端）：根 observation `chat-answer`、`trace_id` 取自 `observation.trace_id`、子 span（intent/rewrite/embedding/milvus_search/fetch_chunks/rerank/evidence_judge/generation/compliance）、root metadata 含 `{user_id, conversation_id, rewritten_query, intent, refused, refusal_type, citations_count, chunk_ids, rerank_scores}`、output 含 `{answer(≤2000), refused, refusal_type}`、`end()+flush()`；客户端初始化/建 span/flush 异常全部被吞且 `trace_id=None`。
- **阻塞原因 B-2（Langfuse keys）**：验收 C7。解除方式：在 `.env` 填入真实 Public Key / Secret Key / Project ID 模板后，运行 `test_integration_components.py::test_real_langfuse_trace`（会打印 `trace_id` 与 `url`）以及 `test_integration_pipeline.py::test_trace_id_and_langfuse_link`。

---

## 5. 验收自检表（PRD §8 逐项）

| # | 检查项 | 状态 | 证据 |
|---|---|---|---|
| 1 | `from processor.query_processor.service import answer_question, stream_answer, AnswerResult, Citation, RetrievalPipelineError` 可用；签名/字段逐字一致 | ✅ | `inspect.signature` 实测两函数参数名/默认值/返回注解与契约一致；`Citation` 11 字段、`AnswerResult` 9 字段顺序与类型一致；`RetrievalPipelineError.code/message/str` 实测 |
| 2 | 意图分类：关键词优先 + `chat_json` + 失败兜底 `product_qa`；5 类意图话术；误伤边界 | ✅ | `test_intent.py`（10）+ `test_service_stream.py` 早退/兜底用例；`test_compliance.py` 正反例（`预期收益率`、`赎回费`、`申购规则`、`风险等级` 等不命中；`推荐保本产品`→`return_guarantee`）；真实 LLM 在 §4.2 验证 product_qa / out_of_scope |
| 3 | 话术与免责声明与 5.8 逐字一致；最终 answer 含免责声明且不重复；env 覆盖生效 | ✅ | `test_compliance.py::test_default_wording_matches_contract`（与契约文本逐字比对）、`test_env_override_replaces_body_only`、`_assert_common_result_fields` 断言 `answer.count(DISCLAIMER)==1` 且结尾为免责声明（覆盖所有 service 用例） |
| 4 | 有历史改写生效；失败回退原问题；无历史不调 LLM | ✅ | `test_rewrite.py`（9）、`test_service_stream.py::test_rewrite_*` / `test_history_trimmed_to_history_max_turns`；真实改写 §4.2 输出含产品名 |
| 5 | 使用 `utils.embedding_utils.embed_query`，不自己加载模型；失败抛 `EMBEDDING_UNAVAILABLE` | ✅ | `c_retrieve.py` 仅 `from utils.embedding_utils import embed_query`；`test_embedding_error_raises_embedding_unavailable`、`test_embedding_failure_raises_embedding_unavailable`；真实 BGE 调用 §4.2/§4.3 |
| 6 | 过滤：`product_type`/`risk_level` 生效且非法抛 `INVALID_FILTER`；自动产品名单/多/最长/转义；distinct 失败不阻断 | ✅ | `test_filters.py`（18）、`test_retrieve.py::test_hybrid_search_requests_and_candidate_join`（expr 精确断言）、`test_distinct_failure_skips_auto_product_filter_without_failing`、`test_service_stream.py::test_invalid_filter_raises_eagerly`、CLI `--risk-level R9` 实测 |
| 7 | Milvus：`dense_vector`+`sparse_vector` 两路 + `RRFRanker(k=RRF_K)`；collection 不存在/0 召回 → 无依据；连接异常 → `MILVUS_UNAVAILABLE` | ✅ | `test_retrieve.py`（anns_field/metric/limit/data/ranker.dict()==`{"strategy":"rrf","params":{"k":60}}`）；collection 缺失/0 召回/全缺失 → 无依据；`has_collection`/`hybrid_search` 异常 → `MILVUS_UNAVAILABLE`；真实 Milvus 0 行 → 无依据（§4.2/§4.3） |
| 8 | rerank 正常取 Top 5 带真实 `relevance_score`；失败降级 RRF 前 5 不抛错 | ✅（带注） | 离线：`test_rerank.py`（8）+ 全链路 `test_rerank_failure_degrades_and_uses_rrf_scores`；真实：`qwen3.7-text-rerank` 返回真实分数、`degraded=false`（§4.2）。注：**在已入库语料上的完整链路**精排待 B-1 解除后由集成测试覆盖 |
| 9 | 无依据判定：false → `REFUSAL_NO_EVIDENCE_TEXT`、`citations=[]`；异常 fail-open | ✅ | `test_judge_generate.py` + `test_service_stream.py::test_judge_false_returns_no_evidence_without_generation` / `test_judge_exception_fails_open_and_generates`；真实 judge 双向判定 §4.2 |
| 10 | 生成：`stream_chat` 流式、system prompt 含全部硬规则、上下文格式正确；失败抛 `GENERATION_FAILED` | ✅ | `test_answer_system_prompt_contains_all_hard_rules`、`test_build_answer_messages_context_format`、`test_generate_*`（正常/空 delta/异常/断流/空输出）；全链路 `test_generation_failure_midstream_keeps_prior_deltas`；真实流式生成 §4.2 |
| 11 | 引用后处理：只保留实际引用并升序重编号 1..m；`citations` 与 `[n]` 一一对应；`snippet` ≤200 字符 + `…`；零有效引用替换为无依据拒答且 `done.result` 为最终值 | ✅ | `test_compliance.py` 重编号/删除无效/去重/snippet；`test_service_stream.py::test_zero_valid_citation_replaces_done_result` / `test_invalid_citation_only_also_replaced`（delta 保留原样、done.result 为替换值）；真实 `finalize_generated_answer` §4.2 |
| 12 | `latency_ms`、`model`、`rewritten_query`、`intent`、`trace_id` 填充正确 | ✅ | 全链路用例逐字段断言：生成=`LLM_MODEL_ANSWER`、模板/拒答/替换=`rule`；`trace_id=None`（未配置）或字符串；`latency_ms` 非负整数 |
| 13 | Langfuse：每次请求有 trace（含子 span），`trace_id` 可查；缺 key/不可达时 `trace_id=None` 且回答正常 | ⚠️ **部分（B-2 阻塞）** | 离线 fake SDK 验证 trace/spans/metadata/flush 与异常吞掉（`test_observability.py` 10）；真实缺 key 时 `trace_id=None` 且回答正常已实测；**真实 trace 上报与 UI 可查未验证**（keys 为占位符） |
| 14 | 错误映射符合 5.10；`RetrievalPipelineError.code/message` 可读且无密钥泄漏 | ✅ | `test_service_stream.py` 覆盖 `INVALID_QUESTION`（空/空白/1001 字/非字符串）、`INVALID_FILTER`、`CONFIG_ERROR`（只含键名，断言不含值）、`EMBEDDING_UNAVAILABLE`、`MILVUS_UNAVAILABLE`、`GENERATION_FAILED`；`rerank`/`judge`/`intent`/`rewrite`/Langfuse 失败不抛错 |
| 15 | CLI 可运行并输出 JSON / 流式文本 | ✅ | `test_cli.py`（8）+ §4.3 真实命令实测 |
| 16 | 离线单测通过；集成测试跑通并记录；`git diff --name-only` 只含所有权路径 | ⚠️ **离线 ✅ / 完整链路集成受 B-1 阻塞** | 离线 177 passed；真实组件联调 8 passed + 记录（§4.2）；完整 7 场景 skip 并记录原因与解除步骤（§4.4）；`git diff --name-only origin/main...HEAD` 仅 `processor/query_processor/**`、`tests/processor/query_processor/**`、`docs/reports/query-processor.md`、`docs/change-requests/query-processor.md` |
| 17 | 未写任何 Mongo 集合、未改 Milvus/MinIO、未改共享层/契约/`.env` | ✅ | `query_processor` 仅 `documents.distinct` 与 `chunks.find` 只读；无 MinIO 调用；`git diff` 未触及 `contracts/` `config/` `utils/` `web/` `pyproject.toml` `.env` `data/seed/` `docs/prds/` |
| 18 | 分支已提交并推送；`docs/reports/query-processor.md` 完整 | ✅ | 分支 `feat/query-processor` 已 `git push -u origin feat/query-processor`（提交见 §7） |

---

## 6. 契约偏差与 CR

**无契约变更、无共享层变更**；`docs/change-requests/query-processor.md` 当前无未决 CR。以下为实现中对契约边界的解释，已写入 CR 文件供 supervisor 知悉：

1. **改写调用方式**：`b_rewrite` 使用 `utils.llm_utils.chat`（`model=LLM_MODEL_LIGHT, temperature=0.0, timeout=20`），依据 PRD §5.2「调 `chat_json`（或 `chat`…）」。
2. **`filters` 空字符串**：`{"product_type": ""}` 视为未设置（等同 `None`），不抛 `INVALID_FILTER`；非字符串或枚举外值抛 `INVALID_FILTER`。未知键忽略。
3. **生成空输出**：`stream_chat` 正常结束但未产出任何非空文本 → 抛 `GENERATION_FAILED("生成失败：模型未返回内容")`（按「生成失败」处理；有文本但无有效引用才走无依据替换）。
4. **Langfuse 启用条件**：`LANGFUSE_HOST` + `LANGFUSE_PUBLIC_KEY` + `LANGFUSE_SECRET_KEY` 均非占位符即启用（不要求 `LANGFUSE_TRACE_URL_TEMPLATE`，该模板只影响 query_server 拼 `trace_url`）。
5. **trace 附加字段**：根 metadata 在契约 9 个键之外追加 `citation_chunk_ids`、`rerank_degraded`；`chunk_ids` / `rerank_scores` 取重排后的 Top chunks 顺序。
6. **模块拆分**：新增 `models.py`（`Citation`/`AnswerResult`，`service.py` 原样再导出，同一类对象）与 `events.py`（LangGraph custom stream）；`AnswerResult.__module__` 为 `processor.query_processor.models`，不影响契约导入路径。
7. **免责声明兜底**：`service._build_result` 对最终 `answer` 再做一次幂等的 `ensure_disclaimer + normalize_answer`，保证「不重复且必含」。
8. **history 清洗**：非 list → 空；仅保留 `role ∈ {user, assistant}` 且 `content` 为非空字符串的条目，再截取最近 `2 × HISTORY_MAX_TURNS` 条。

---

## 7. 对接说明（给 Worker D · `web.query_server`）

- **导入**：`from processor.query_processor.service import stream_answer, answer_question, AnswerResult, Citation, RetrievalPipelineError`。
- **同步阻塞**：`stream_answer` 是同步生成器（内部同步调 BGE GPU / DashScope / Milvus / Mongo）。在 FastAPI 中请用同步生成器交给 `StreamingResponse`（Starlette 会在线程池迭代）或 `iterate_in_threadpool`，不要直接在事件循环里 `for` 消费。
- **异常时机**：
  - `INVALID_QUESTION` / `INVALID_FILTER` / `CONFIG_ERROR` 在**调用 `stream_answer(...)` 时立即抛出**（尚未迭代、未发任何事件）。
  - `EMBEDDING_UNAVAILABLE` / `MILVUS_UNAVAILABLE` / `GENERATION_FAILED` 在**迭代过程中**抛出；`GENERATION_FAILED` 可能在已 yield 若干 `delta` 之后抛出。捕获 `RetrievalPipelineError` → SSE `error` 事件（`exc.code` / `exc.message` 可读，不含密钥）。
- **事件**：`meta`（首事件）→ `delta`（0..n，仅文本增量，原始流式文本）→ `done`（末事件，`{"type":"done","result": AnswerResult}`）。
  - **落库/渲染以 `done.result.answer` 为准**：引用后处理会重编号 `[n]`，零有效引用时 `done.result` 整体替换为无依据拒答（`refused=true, refusal_type="no_evidence", citations=[], model="rule"`），此前已发的 `delta` 不撤回。
  - `meta.refused` 只反映早期拒答（投资建议/收益承诺/越界为 `true`，small_talk 与 product_qa 为 `false`）；最终以 `done.result.refused/refusal_type` 为准。
- **`trace_id` / `trace_url`**：`trace_id` 可能为 `None`（Langfuse 未配置或失败，回答不受影响）。`trace_url` 由 query_server 按 admin + 模板拼装：`settings.LANGFUSE_TRACE_URL_TEMPLATE.replace("{trace_id}", trace_id)`。
- **citations**：`done.result.citations` 仅含正文实际引用的 Top chunks，`index` 从 1 连续且与正文 `[n]` 一一对应；`score` 为 rerank `relevance_score`（降级时为 RRF 分数）；`snippet` ≤200 字（超出加 `…`），`section_path` 缺省为 `"正文"`。
- **性能提示**：首次调用含本地 BGE-M3 懒加载（实测约 8.7s，仅进程内首次）；其余延迟依赖外部服务与语料规模。

---

## 8. 提交记录

| 提交 | 说明 |
|---|---|
| `e4558d1` | `feat(query_processor): pipeline nodes, compliance, observability, service, CLI and offline tests` |
| `dc6b963` | `test(query_processor): integration tests for full pipeline and real components` |
| `e013b0e` | `Merge remote-tracking branch 'origin/main' into feat/query-processor`（同步 main 的 `.env.example` 修正与 Phase 0 预检更新，无冲突） |
| 本报告提交 | `docs(query_processor): delivery report and change-request notes` |

分支：`feat/query-processor`，已推送 `origin`。
