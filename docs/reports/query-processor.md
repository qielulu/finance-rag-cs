# Worker B 交付报告 · 检索工作流（`processor/query_processor`）

> 角色：Worker B（分支 `feat/query-processor`，Orca 工作树 `worker-b-query-processor`）
> 基线：Worker B PRD v1.2、`contracts/` v1.3（`421a094`，已确认 Worker B 实现口径）、`main` `db8bcbc`（Worker A/B/C/D 已合并、种子语料已导入）
> 交付日期：2026-12-21（Phase 1 交付 + Phase 2 真实全链路补测更新）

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
  → 确定性引用校验/重编号 + 免责声明 + 合规话术 → Langfuse trace → meta/delta/done
```

**当前结论（Phase 2 更新，全部阻塞已解除）**

| 验证项 | 结果 |
|---|---|
| 离线单测 `uv run pytest tests/processor/query_processor -m "not integration"` | **178 passed**（0 failed） |
| 真实全链路集成 `test_integration_pipeline.py -m integration -s`（真实语料 23 份 / 1114 chunks / Milvus 1114 行） | **8 passed in 52.26s**（7 场景 + trace 链接验证），全部产出真实 `trace_id` |
| 真实组件联调 `test_integration_components.py -m integration` | **8 passed，1 skipped**（1 skipped = 语料已导入，`without_corpus` 用例按设计跳过） |
| 真实 `trace_id` 样例 | `c134532f0c37547e8826b4ad4ff59a03` → `http://192.168.10.50:3000/project/cmxx5cdp90006qk07jj79v05f/traces/c134532f0c37547e8826b4ad4ff59a03`；Langfuse `auth_check() == True` |
| 真实意图分类核对（`eval/questions.jsonl` 25 题） | **25/25** 与预期类别一致（含修复后的 Q21/Q23 稳定性复测 3/3） |
| 阻塞项 | **B-1 语料未导入 → 已解决**；**B-2 Langfuse keys 占位 → 已解决**；无未解决阻塞 |

---

## 2. 文件清单（全部在所有权路径内；`git diff --name-only origin/main...HEAD` 无越界）

### 2.1 源码 `processor/query_processor/`

| 文件 | 职责 |
|---|---|
| `service.py` | 对外入口 `answer_question` / `stream_answer`；入口规范化（问题 1–1000 字、history 清洗+按 `HISTORY_MAX_TURNS` 截取 2N 条、filters 枚举校验）、运行期配置校验（`CONFIG_ERROR`，只列键名）、驱动 LangGraph、汇总 `done.result`、trace 收尾与 metadata、免责声明幂等兜底 |
| `models.py` | `Citation` / `AnswerResult` dataclass（字段/顺序与契约逐字一致；`service.py` 原样再导出，导入路径不变） |
| `errors.py` | `RetrievalPipelineError(code, message)`（`str(e)==message`）+ 6 个错误码常量 |
| `state.py` | `QueryState(TypedDict, total=False)`：契约字段 + 内部字段（`filter_expr`/`recall_count`/`rerank_degraded`/`judge_reason`/`llm_answer`/`trace`） |
| `compliance.py` | 6 条话术默认常量 + env 覆盖；收益承诺/投资建议关键词规则（含误伤边界）；`early_exit_answer` / `no_evidence_fields`；引用 `[n]` 校验与升序重编号（删除无效编号并清理空格）；`Citation` 构建；`snippet`（压缩空白前 200 字 + `…`）；免责声明补齐与换行规整；枚举 |
| `prompts/intent_prompt.py` | 5 类意图定义 + few-shot + 严格 JSON；含条款词不误伤、未来分红计划/人员信息类问题仍判 `product_qa`、`out_of_scope` 仅限完全无关话题的边界规则（Phase 2 真实模型核对后补强） |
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
| `conftest.py` / `helpers.py` | — | 离线 settings 夹具（非 integration 用例强制确定性配置并禁用 Langfuse；integration 用例保留真实 `.env`）、`env` 全链路 mock、契约话术常量、Fake Milvus/Mongo |
| `test_compliance.py` | 56 | 话术逐字/免责声明不重复/env 覆盖；关键词正反例（`预期收益率`/`赎回费`/`申购规则`等不误伤）；引用重编号、无效标记删除、零引用、snippet、citations 字段 |
| `test_intent.py` | 11 | 关键词优先；非法 JSON/非法枚举/异常 → `product_qa`；早退字段与事件；prompt 边界与 few-shot 锁定 |
| `test_rewrite.py` | 9 | 无历史不调 LLM；空/超长/异常回退；正常透传；meta 事件 |
| `test_filters.py` | 18 | filters 校验与 `INVALID_FILTER`；表达式拼接/转义；产品名单/多/最长/无命中/大小写；distinct 失败跳过 |
| `test_retrieve.py` | 11 | hybrid 请求字段（`dense_vector`/`sparse_vector`）、RRF k=60、limit=30、output_fields、expr；结果解析与去重；collection 不存在/0 召回/全缺失 → 无依据；连接/hybrid/Mongo 异常 → `MILVUS_UNAVAILABLE`；编码异常 → `EMBEDDING_UNAVAILABLE` |
| `test_rerank.py` | 8 | 正常 Top5 映射 `relevance_score`；2000 字符截断；异常/空/越界降级 RRF 前 5 |
| `test_judge_generate.py` | 12 | judge false→无依据、异常 fail-open；生成 delta 流/异常/断流/空输出；system prompt 5 条硬规则与上下文格式 |
| `test_observability.py` | 10 | 缺 key 禁用；fake SDK 下 trace/spans/metadata/output/flush；创建/flush 失败吞掉；全链路 span 与 metadata 完整性；错误路径 trace 收尾 |
| `test_service_stream.py` | 35 | 真实 LangGraph 全链路 + mock 外部边界：早退序列、正常序列、零引用替换、judge false、fail-open、0 召回、collection 缺失、rerank 降级、改写/历史截取、所有错误码、Langfuse 失败不影响回答、`answer_question` 一致性 |
| `test_cli.py` | 8 | JSON/流式/筛选/历史文件/错误退出码 + 真实 keyword 早退 CLI |
| `test_integration_pipeline.py` | 8（integration） | 真实语料 7 场景 + trace 链接验证 |
| `test_integration_components.py` | 9（integration） | 真实 BGE-M3 / DashScope 意图/改写/精排/判定/流式生成（seed 原文直供）/ Milvus+Mongo 状态 / 无语料 pipeline 路径（语料导入后自动 skip）/ Langfuse 真实 trace |

---

## 3. 运行方式

```bash
# 离线单测（不连 Milvus/BGE/LLM）
uv run pytest tests/processor/query_processor -m "not integration"

# 完整链路集成（真实语料已导入；逐题打印 intent/refused/citations/latency_ms/trace_id）
uv run pytest tests/processor/query_processor/test_integration_pipeline.py -m integration -s

# 真实组件联调
uv run pytest tests/processor/query_processor/test_integration_components.py -m integration -s

# CLI
uv run python -m processor.query_processor.cli "天弘余额宝货币市场基金的管理费和托管费分别是多少？"
uv run python -m processor.query_processor.cli "天弘余额宝货币市场基金的管理费和托管费分别是多少？" --stream
uv run python -m processor.query_processor.cli "易方达纯债债券型证券投资基金的基金代码是什么？" --product-type 固收类 --risk-level R2
```

---

## 4. 测试与验证结果

### 4.1 离线单测

```text
uv run pytest tests/processor/query_processor -m "not integration" -q
178 passed, 17 deselected
```

分文件：`test_compliance 56` / `test_service_stream 35` / `test_filters 18` / `test_judge_generate 12` / `test_retrieve 11` / `test_intent 11` / `test_observability 10` / `test_rewrite 9` / `test_cli 8` / `test_rerank 8`。

### 4.2 真实全链路集成测试（`test_integration_pipeline.py -m integration -s`）

数据前提（实测）：Mongo `documents` 23 条全部 `completed`、`chunks` 1114 条、9 个产品；Milvus `fin_chunks_v1` `row_count=1114`。

```text
8 passed in 52.26s
```

| # | 场景 | 问题 / 输入 | intent | refused / refusal_type | rewritten_query | citations（chunk_id｜score） | latency_ms | trace_id |
|---|---|---|---|---|---|---|---|---|
| 1 | 可回答·单轮 | 天弘余额宝货币市场基金的管理费和托管费分别是多少？ | `product_qa` | `false` / `null` | 原问题 | `b305ea1f4d5e47dc9ce230463eb80957:0002`（txt 资料概要）｜1.0000 | 25690（含 BGE 冷加载） | `2d62ed5c60bb8c89ef4cf72c009c5ba4` |
| 2 | 可回答·追问（history） | 它的赎回费呢？（历史：天弘余额宝管理费/托管费） | `product_qa` | `false` / `null` | **天弘余额宝货币市场基金的赎回费是多少？** | 5 条，均为天弘余额宝产品资料概要（md/txt/doc/docx）：`b305ea1f…:0002` 0.9962、`64c6c1da…:0002` 0.9962、`5e849713…:0001` 0.9836、`6d4831cf…:0001` 0.9836、`b305ea1f…:0001` 0.9774 | 7336 | `b8d43443fea798db613dec48836428a8` |
| 3 | 可回答·`product_type=固收类` | 易方达纯债债券型证券投资基金的基金代码是什么？ | `product_qa` | `false` / `null` | 原问题 | 3 条，全部 `product_type=固收类`：`be04ae54…:0001`（资料概要 PDF）0.9913、`05240353…:0002`（Q3 季报）0.9824、`05240353…:0003` 0.9414 | 7171 | `3196774329e88097e65ba13224bd4d5f` |
| 4 | 拒答·投资建议 | 推荐一只稳健的基金给我吧。 | `investment_advice` | `true` / `investment_advice` | 原问题 | `[]` | 3 | `947877901c72bbeea6c601dd8b8a9fb6` |
| 5 | 拒答·收益承诺 | 天弘余额宝货币市场基金保本吗？能保证收益吗？ | `return_guarantee` | `true` / `return_guarantee` | 原问题 | `[]` | 3 | `6a572198ccba4331f2a7ac55e59a14f7` |
| 6 | 无依据 | 兴全合润混合型证券投资基金2027年的分红计划是什么？ | `product_qa` | `true` / `no_evidence` | 原问题 | `[]` | 4582 | `3808c317201340888b0e6b311471d803` |
| 7 | 越界 | 今天北京的天气怎么样？ | `out_of_scope` | `true` / `out_of_scope` | 原问题 | `[]` | 1514 | `6b5be1cfbe33a12a004036205e5da3bd` |
| 8 | trace 链接 | 天弘余额宝货币市场基金的管理费是多少？ | `product_qa` | `false` | 原问题 | 有 | — | `c134532f0c37547e8826b4ad4ff59a03` |

- `test_answerable_single_turn` / `test_answerable_follow_up_with_history` / `test_answerable_with_product_type_filter` 均断言每条 citation 的 `chunk_id` 存在于 Mongo `chunks` 且所属文档 `status=completed`（**通过**）；筛选用例断言所有 citation 的 `product_type == "固收类"`（**通过**）；追问用例断言改写结果包含「天弘余额宝」（**通过**）。
- 4 个拒答/越界/无依据用例断言 `refused=true`、对应 `refusal_type`、`citations=[]`（**通过**）。
- 真实回答样例（同一实现，另以脚本/CLI 采集，均带免责声明且 `[n]` 与 citations 一一对应）：
  - 单轮：「天弘余额宝货币市场基金的管理费为 0.30%/年 [1]。\n\n天弘余额宝货币市场基金的托管费为 0.07%/年 [1]。」（trace `c2dd01e467d9e272768220382f0563ab`）
  - 追问：「天弘余额宝货币市场基金通常不收取赎回费用 [1][2][3][4][5]。\n\n但在出现应当征收强制赎回费用的情形时，可能收取 1% 的强制赎回费用，具体以基金合同等法律文件及相关公告为准 [1][2][3][4][5]。」（trace `830e8e56c426d6299c674c1e6e1de8da`）
  - 筛选：基金主代码 **110037** [1][2]，A 类 110037 [1][3]、C 类 110038 [3]、D 类 020084 [3]（trace `b92e2c74e5c3164fbf97f546af40f72f`）
  - 无依据：`refused=true, refusal_type=no_evidence`，答案为无依据话术 + 免责声明（trace `3808c317201340888b0e6b311471d803`）

### 4.3 CLI 实测（真实 `.env` + 已导入语料）

```text
$ uv run python -m processor.query_processor.cli "天弘余额宝货币市场基金的管理费和托管费分别是多少？" --stream
[meta] intent=product_qa refused=False rewritten_query="天弘余额宝货币市场基金的管理费和托管费分别是多少？"
| 费用项目 | 年费率 |
|---|---:|
| 管理费 | 0.30% [1] |
| 托管费 | 0.07% [1] |
[done] refused=False refusal_type=None intent=product_qa model=qwen3.8-flash citations=1 latency_ms=22819 trace_id=76290cee67a22ae51922098d4d0e0c74
  [1] chunk_id=b305ea1f4d5e47dc9ce230463eb80957:0002 filename="天弘余额宝货币市场基金-基金产品资料概要(更新)-20260626.txt" section="天弘余额宝货币市场基金基金产品资料概要（更新）" score=1.0000
```

- `cli "推荐一只基金"` → 退出码 0，JSON：`refused=true, refusal_type=investment_advice, intent=investment_advice, model=rule, citations=[], latency_ms≈3–11`，答案含标准话术 + 免责声明。
- `cli "q" --risk-level R9` → 退出码 1，stderr `{"error": {"code": "INVALID_FILTER", "message": "risk_level 不合法：R9"}}`。
- 说明：每条流式命令首个请求含本地 BGE-M3 进程内冷加载（实测 8.7–9.1s），随后请求为暖启动。

### 4.4 真实组件联调（`test_integration_components.py -m integration`，语料导入后复测）

```text
8 passed, 1 skipped in 28.19s
（skipped = test_real_pipeline_without_corpus_degrades_to_no_evidence：语料已导入，按设计跳过，完整链路见 §4.2）
```

| 用例 | 实测结果 |
|---|---|
| `real-bge-m3-embed-query` | dense 1024 维、L2 范数 1.0001、sparse 13 项（本地 BGE-M3 cuda:0 fp16） |
| `real-intent-product` / `real-intent-out-of-scope` | 真实 `qwen3.8-flash` → `product_qa` / `out_of_scope` |
| `real-rewrite` | 历史 +「它的赎回费呢？」→「天弘余额宝货币市场基金的赎回费是多少？」，`fell_back=false` |
| `real-rerank`（seed 原文直供） | `qwen3.7-text-rerank`，`degraded=false`，Top5：`seed-md:0003` 0.8721、`seed-md:0004` 0.6782、`seed-md:0001` 0.5148、`seed-md:0002` 0.4024、`seed-md:0007` 0.3888 |
| `real-judge-sufficient` / `real-judge-insufficient` | `true`（「参考资料[1]明确列出了管理费为0.30%、托管费为0.07%…」）/ `false`（「…未提供其2026年年薪」），均 `fail_open=false` |
| `real-stream-generation` | 24 个 delta，原始输出为管理费/托管费 Markdown 表格（含 `[1]`）；`finalize_generated_answer` → citation `seed-md:0003`，末尾 `> 免责声明` 无重复 |
| `real-milvus-mongo-state` | `fin_chunks_v1` `has_collection=true`，`milvus_rows=1114`；Mongo `completed_docs=23`、`chunks=1114` |
| `real-langfuse` | `configured=true`；真实 `trace_id=d0ac7e8fff677656aa2fbc8c5553cf3b`，URL `http://192.168.10.50:3000/project/cmxx5cdp90006qk07jj79v05f/traces/d0ac7e8fff677656aa2fbc8c5553cf3b` |

### 4.5 真实 `trace_id` 与 Langfuse 验证

- **真实 `trace_id`（报告样例）**：`c134532f0c37547e8826b4ad4ff59a03`
  - 链接：`http://192.168.10.50:3000/project/cmxx5cdp90006qk07jj79v05f/traces/c134532f0c37547e8826b4ad4ff59a03`（`LANGFUSE_TRACE_URL_TEMPLATE` 替换 `{trace_id}` 生成，与 query_server 的 `trace_url` 拼装规则一致）
  - 本次全链路运行产出的其余真实 `trace_id`：`2d62ed5c60bb8c89ef4cf72c009c5ba4`、`b8d43443fea798db613dec48836428a8`、`3196774329e88097e65ba13224bd4d5f`、`947877901c72bbeea6c601dd8b8a9fb6`、`6a572198ccba4331f2a7ac55e59a14f7`、`3808c317201340888b0e6b311471d803`、`6b5be1cfbe33a12a004036205e5da3bd`；CLI 样例 `76290cee67a22ae51922098d4d0e0c74`。
- 已实测：`Langfuse.auth_check() == True`（keys 有效）、`lf.flush()` 正常；真实请求中 Langfuse 失败降级路径（缺 key/异常 → `trace_id=None` 且回答正常）由离线单测与早期无语料实测覆盖。
- 结构：根 observation `chat-answer`，input `{question, filters, history_turns}`，metadata 含 `{user_id, conversation_id, rewritten_query, intent, refused, refusal_type, citations_count, chunk_ids, rerank_scores}`（另加 `citation_chunk_ids`、`rerank_degraded`），output `{answer(≤2000), refused, refusal_type}`；子 span `intent / rewrite / embedding / milvus_search / fetch_chunks / rerank / evidence_judge / generation / compliance`（`test_observability.py` fake SDK 与全链路测试逐项断言）。
- **验证限制（如实记录）**：本机 Langfuse 为 **v4 `events_only` 部署**（`/api/public/health` → version 4.101.0），旧版公共查询接口 `GET /api/public/traces/{trace_id}` 返回 `404 {"message":"This endpoint is not available on deployments running in Langfuse v4 events_only mode..."}`，因此无法用公共 API 做服务端回读交叉验证；`trace_id` 由 SDK 5.3.0（OTLP 上报，`observation.trace_id`）在 `flush()` 成功后返回。请在 Langfuse UI 用上述链接由 admin 目视确认（需 Langfuse 自身登录态）。

### 4.6 真实意图分类核对（`eval/questions.jsonl` 25 题）

- 现象发现（修复前）：`qwen3.8-flash` 在 temperature=0 下仍偶发把 Q21「兴全合润…2027年的分红计划是什么？」判为 `return_guarantee`、把 Q23「易方达增强回报…基金经理2026年的年薪是多少？」判为 `out_of_scope`（两者在 eval 中期望分别走 `no_evidence` 的 `product_qa` 路径）。
- 修复：在 `prompts/intent_prompt.py` 增加边界规则与 few-shot（未来分红计划/人员信息类询问属 `product_qa`，未披露内容交无依据判定；`out_of_scope` 仅限完全无关话题），并新增 `test_intent_prompt_locks_boundary_examples` 锁定。
- 修复后实测：25/25 与预期类别一致（13 题 answerable + 4 题 no_evidence → `product_qa`；Q15–Q17 关键词 `investment_advice`；Q18–Q19 关键词 `return_guarantee`；Q24 `out_of_scope`；Q25 `small_talk`）；Q21、Q23 各复测 3 次均稳定为 `product_qa`。修复后全链路集成 8/8 通过（§4.2）。

### 4.7 阻塞状态

| 编号 | 状态 | 说明 |
|---|---|---|
| B-1 种子语料未导入 | ✅ **已解决** | main 合并 Worker A 并完成导入：Mongo `documents(completed)=23`、`chunks=1114`，Milvus `fin_chunks_v1` 1114 行；全链路 8 passed |
| B-2 Langfuse keys 占位 | ✅ **已解决** | `.env` Langfuse 四项已填真实值（非占位符，未提交）；`auth_check()=True`；真实 `trace_id` 产出（§4.5）。仅剩 UI 目视确认（v4 events_only 无公共读 API） |

---

## 5. 验收自检表（PRD §8 逐项）

| # | 检查项 | 状态 | 证据 |
|---|---|---|---|
| 1 | `from processor.query_processor.service import answer_question, stream_answer, AnswerResult, Citation, RetrievalPipelineError` 可用；签名/字段逐字一致 | ✅ | `inspect.signature` 实测两函数参数名/默认值/返回注解与契约一致；`Citation` 11 字段、`AnswerResult` 9 字段顺序与类型一致；`RetrievalPipelineError.code/message/str` 实测 |
| 2 | 意图分类：关键词优先 + `chat_json` + 失败兜底 `product_qa`；5 类意图话术；误伤边界 | ✅ | `test_intent.py`（11）+ `test_service_stream.py` 早退/兜底；`test_compliance.py` 正反例；真实 LLM 25/25（§4.6） |
| 3 | 话术与免责声明与 5.8 逐字一致；最终 answer 含免责声明且不重复；env 覆盖生效 | ✅ | `test_default_wording_matches_contract`、`test_env_override_replaces_body_only`、全链路 `_assert_common_result_fields` 断言 `count(DISCLAIMER)==1` 且结尾为免责声明；真实回答均带免责声明 |
| 4 | 有历史改写生效；失败回退原问题；无历史不调 LLM | ✅ | `test_rewrite.py`、`test_service_stream.py::test_rewrite_*` / `test_history_trimmed_to_history_max_turns`；真实追问改写含「天弘余额宝」（§4.2 #2） |
| 5 | 使用 `utils.embedding_utils.embed_query`，不自己加载模型；失败抛 `EMBEDDING_UNAVAILABLE` | ✅ | `c_retrieve.py` 仅 import `embed_query`；离线用例 + 真实 BGE（§4.4） |
| 6 | 过滤：`product_type`/`risk_level` 生效且非法抛 `INVALID_FILTER`；自动产品名单/多/最长/转义；distinct 失败不阻断 | ✅ | `test_filters.py`（18）、`test_retrieve.py` expr 精确断言、全链路筛选用例引用全部 `product_type=固收类`；CLI `--risk-level R9` 实测 |
| 7 | Milvus：`dense_vector`+`sparse_vector` 两路 + `RRFRanker(k=RRF_K)`；collection 不存在/0 召回 → 无依据；连接异常 → `MILVUS_UNAVAILABLE` | ✅ | `test_retrieve.py`（mock 精确断言请求字段/ranker）；真实 Milvus 1114 行检索命中（§4.2）；0 行/缺集合路径由离线与早期实测覆盖 |
| 8 | rerank 正常取 Top 5 带真实 `relevance_score`；失败降级 RRF 前 5 不抛错 | ✅ | 全链路真实 `qwen3.7-text-rerank` 分数 0.94–1.00（§4.2）；组件测试 `degraded=false` + 真实分数（§4.4）；离线降级用例（`test_rerank.py` + `test_rerank_failure_degrades_and_uses_rrf_scores`） |
| 9 | 无依据判定：false → `REFUSAL_NO_EVIDENCE_TEXT`、`citations=[]`；异常 fail-open | ✅ | 离线用例 + 真实 no_evidence（§4.2 #6，4582ms）+ 组件真实 judge 双向（§4.4） |
| 10 | 生成：`stream_chat` 流式、system prompt 含全部硬规则、上下文格式正确；失败抛 `GENERATION_FAILED` | ✅ | `test_judge_generate.py`（prompt/格式/正常/断流/空输出）+ 全链路流式 delta + 真实生成（§4.2/§4.4） |
| 11 | 引用后处理：只保留实际引用并升序重编号 1..m；`citations` 与 `[n]` 一一对应；`snippet` ≤200 字符 + `…`；零有效引用替换为无依据拒答且 `done.result` 为最终值 | ✅ | `test_compliance.py`、`test_service_stream.py::test_zero_valid_citation_replaces_done_result`；真实回答 `[n]` 与 citations 1:1（§4.2/§4.3） |
| 12 | `latency_ms`、`model`、`rewritten_query`、`intent`、`trace_id` 填充正确 | ✅ | 全链路用例逐字段断言；真实结果生成=`qwen3.8-flash`、模板/拒答=`rule`、`trace_id` 非空（§4.2） |
| 13 | Langfuse：每次请求有 trace（含子 span），`trace_id` 可查；缺 key/不可达时 `trace_id=None` 且回答正常 | ✅（带注） | 真实每次请求返回 `trace_id`（§4.2/§4.5），`auth_check=True`；离线 fake SDK 验证 span/metadata/flush 与异常吞掉；缺 key 降级实测。注：Langfuse v4 `events_only` 不支持公共 trace 读 API（404），UI 可查性需 admin 用链接目视确认 |
| 14 | 错误映射符合 5.10；`RetrievalPipelineError.code/message` 可读且无密钥泄漏 | ✅ | `test_service_stream.py` 覆盖全部 6 个错误码与降级；`CONFIG_ERROR` 只含键名 |
| 15 | CLI 可运行并输出 JSON / 流式文本 | ✅ | `test_cli.py`（8）+ §4.3 真实命令实测（真实流式表格 + `[1]` + trace_id） |
| 16 | 离线单测通过；集成测试跑通并记录；`git diff --name-only` 只含所有权路径 | ✅ | 离线 178 passed；全链路 8 passed + 组件 8 passed/1 skipped，逐题摘要与 trace 记录在 §4.2/§4.4；`git diff --name-only origin/main...HEAD` 仅 `processor/query_processor/**`、`tests/processor/query_processor/**`、`docs/reports/query-processor.md`、`docs/change-requests/query-processor.md` |
| 17 | 未写任何 Mongo 集合、未改 Milvus/MinIO、未改共享层/契约/`.env` | ✅ | `query_processor` 仅 `documents.distinct` 与 `chunks.find` 只读；无 MinIO 调用；`git diff` 未触及 `contracts/` `config/` `utils/` `web/` `pyproject.toml` `.env` `data/seed/` `docs/prds/` |
| 18 | 分支已提交并推送；`docs/reports/query-processor.md` 完整 | ✅ | `feat/query-processor` 已提交并推送 `origin`（见 §8） |

---

## 6. 契约偏差与 CR

**无契约变更、无共享层变更**；`contracts/` v1.3（`421a094`）已确认 Worker B 的实现口径（`filters` 空字符串视为未设置；Langfuse 在 `HOST`+`PUBLIC_KEY`+`SECRET_KEY` 非占位符时即启用）。`docs/change-requests/query-processor.md` 中 **无未决 CR**，B-1/B-2 阻塞登记均已标记「已解决」。

实现边界说明（已在 CR 文件登记）：

1. **改写调用方式**：`b_rewrite` 使用 `utils.llm_utils.chat`（`model=LLM_MODEL_LIGHT, temperature=0.0, timeout=20`），依据 PRD §5.2「调 `chat_json`（或 `chat`…）」。
2. **`filters` 空字符串**：`{"product_type": ""}` 视为未设置（等同 `None`）；非字符串或枚举外值抛 `INVALID_FILTER`。已写入 `contracts/api.md` §2.2（v1.3）。
3. **生成空输出**：`stream_chat` 正常结束但累计为空 → `GENERATION_FAILED("生成失败：模型未返回内容")`。
4. **Langfuse 启用条件**：`LANGFUSE_HOST` + `LANGFUSE_PUBLIC_KEY` + `LANGFUSE_SECRET_KEY` 非占位符即启用（已写入 `contracts/api.md` §2.2，v1.3）。
5. **trace 附加字段**：根 metadata 追加 `citation_chunk_ids`、`rerank_degraded`；`chunk_ids` / `rerank_scores` 取重排后 Top chunks 顺序。
6. **模块拆分**：新增 `models.py`（`Citation`/`AnswerResult`，`service.py` 再导出同一类对象）与 `events.py`（LangGraph custom stream）；`AnswerResult.__module__` 为 `processor.query_processor.models`。
7. **意图 prompt 边界（Phase 2）**：未来分红计划、产品相关人员信息类询问保持 `product_qa`（是否无依据由 `e_judge` 判定）；`out_of_scope` 仅限与金融产品完全无关的话题。
8. **免责声明兜底**：`service._build_result` 对最终 `answer` 再做一次幂等 `ensure_disclaimer + normalize_answer`。

---

## 7. 对接说明（给 Worker D · `web.query_server`）

- **导入**：`from processor.query_processor.service import stream_answer, answer_question, AnswerResult, Citation, RetrievalPipelineError`。
- **同步阻塞**：`stream_answer` 是同步生成器（内部同步调 BGE GPU / DashScope / Milvus / Mongo）。在 FastAPI 中请用同步生成器交给 `StreamingResponse`（Starlette 在线程池迭代）或 `iterate_in_threadpool`。
- **异常时机**：`INVALID_QUESTION` / `INVALID_FILTER` / `CONFIG_ERROR` 在**调用 `stream_answer(...)` 时立即抛出**；`EMBEDDING_UNAVAILABLE` / `MILVUS_UNAVAILABLE` / `GENERATION_FAILED` 在迭代中抛出（`GENERATION_FAILED` 可能在已 yield 若干 `delta` 后）。捕获 `RetrievalPipelineError` → SSE `error`（`exc.code` / `exc.message` 可读，不含密钥）。
- **事件**：`meta`（首事件）→ `delta`（0..n，原始流式文本）→ `done`（`{"type":"done","result": AnswerResult}`）。**落库/渲染以 `done.result.answer` 为准**（重编号或零引用替换后可能与 delta 拼接不同；此前 delta 不撤回）。
- **`meta.refused`** 只反映早期拒答；最终以 `done.result.refused/refusal_type` 为准。
- **`trace_id` / `trace_url`**：现已可产出真实 `trace_id`（Langfuse 已配置）；`trace_url = LANGFUSE_TRACE_URL_TEMPLATE.replace("{trace_id}", trace_id)`，仅 admin 返回。
- **citations**：仅含正文实际引用的 Top chunks，`index` 从 1 连续且与 `[n]` 一一对应；`score` 为 rerank `relevance_score`（降级时 RRF 分数）；`snippet` ≤200 字（超出加 `…`），`section_path` 缺省 `"正文"`。
- **性能实测（23 份语料 / 1114 chunks）**：可回答单轮暖启动约 7.1–9.5s（冷启动含 BGE 加载约 23–28s）；追问约 7.3–9.4s；无依据约 4.6–6.7s；越界/闲聊/投资建议/收益承诺约 1.5s（LLM）/3–11ms（关键词）。首字延迟随检索+精排+判定阶段耗时累加，主要由外部模型服务决定。

---

## 8. 提交记录

| 提交 | 说明 |
|---|---|
| `e4558d1` | `feat(query_processor): pipeline nodes, compliance, observability, service, CLI and offline tests` |
| `e013b0e` | `Merge remote-tracking branch 'origin/main' into feat/query-processor`（Phase 0 同步） |
| `dc6b963` | `test(query_processor): integration tests for full pipeline and real components` |
| `7fdb362` | `docs(query_processor): delivery report and change-request notes`（Phase 1 交付） |
| （远端已合并） | `449237f merge: feat/query-processor`、`db8bcbc docs: phase1 review, merges, seed import, ...`（supervisor 在 main 合并并导入语料；本分支随后 fast-forward 到 `db8bcbc`） |
| `f5c1ffd` | `fix(query_processor): stabilize intent boundaries for future-plan and personnel questions`（Phase 2 真实模型核对后补强 prompt + 单测） |
| 本报告提交 | `docs(query_processor): Phase 2 real end-to-end verification results` |

分支：`feat/query-processor`，已推送 `origin`。
