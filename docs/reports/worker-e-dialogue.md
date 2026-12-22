# Worker E 交付报告 · 多轮意图 / 槽位 / 情绪与转人工

> 分支：`feat/dialogue-intent-slots`  
> 实现提交：`54420e5`（`feat: add dialogue state and handoff workflow`）  
> 范围：仅 `processor/query_processor/**`、`tests/processor/query_processor/**`、本报告  
> 契约基线：`contracts/` v2.0  
> 日期：2026-12-22

## 1. 实现摘要

- `AnswerResult` 保留全部旧字段及默认值，新增 `dialogue_state`、`queried_funds`、`emotion`、`handoff_suggested`、`handoff_requested`；`answer_question` / `stream_answer` 增加可选 `selected_products`、`dialogue_state`，旧调用方式不变。
- 新增纯本地、可分层测试的 `dialogue.py`：状态初始化/归一化、目录基金解析、槽位合并、缺项澄清与恢复、情绪阈值。工作流只接收调用方传入的状态并返回新状态，不读写 Mongo 持久层。
- 槽位覆盖 `product_name` / `fund_code` / `share_class` / `fee_type` / `product_type` / `risk_level` / `date_range` / `city` / `district`。产品元数据统一来自 `config.fund_catalog`；代码、全称、简称及目录派生的指数简称均可解析。
- 追问继承最近的目录基金，显式新基金覆盖旧产品；`selected_products` 只在“我的基金 / 我持有”等持仓语境使用，问题中显式写出的另一只基金优先。多产品、缺产品、不支持的份额、重名区县、缺城市及指代不明的日期均保存 `pending_clarification`，一次只问一个关键项。
- 关键词 handoff 是绝对第一分支，跳过配置校验、embedding、Milvus、rerank、LLM、web/weather 与事实 compliance；返回固定占位正文且不追加免责声明。流式序列为 `meta → stage(handoff) → done`，不要求 delta。
- 每轮 Langfuse metadata 保存 `user_id`、`session_id`、`selected_products`、`slots`、`emotion`、`handoff_suggested`、`handoff_requested`、`queried_funds`，并保留旧 metadata/span。
- `observability.update_trace_metadata(...) -> bool` 与 `record_user_feedback(trace_id, value, *, user_id=None) -> bool` 已实现；缺 key、未知 trace、非法反馈及 SDK/网络异常全部吞掉并返回 `false`，日志只记异常类型。反馈写 `user_feedback` / `NUMERIC` / up=1、down=0。

## 2. 状态结构、意图与优先级

`dialogue_state` 固定为 v2.0 标准结构：

```json
{
  "version": 1,
  "last_intent": null,
  "slots": {},
  "pending_clarification": null,
  "last_products": [],
  "last_selected_products": [],
  "last_question": "",
  "updated_at": "2026-12-22T00:00:00.000Z"
}
```

`pending_clarification` 严格使用 `{kind, prompt, slots, candidates}`；`last_products` 使用目录四字段对象；`last_selected_products` 仅保留目录内有效代码、按请求顺序去重；`queried_funds` 返回 `{fund_code, product_name, short_name}`，继承解析的“它”同样计入并按 code 去重。

处理优先级：

1. 规范化输入、读取调用方传入状态和有效的 `selected_products`。
2. `HANDOFF_KEYWORD`（空白配置回退 `转人工`，比较前忽略空白）直接 handoff。
3. 既有收益承诺 / 投资建议关键词拒答保持最高规则优先级，拒答正文和类型不变。
4. 天气澄清、城市/区县/日期槽位恢复；随后处理产品待澄清恢复。
5. 显式目录基金 > 显式非目录基金（不误用持仓覆盖）> “我的基金/我持有”对应的持仓上下文 > 指代/追问继承。
6. 无规则早退时继续原 LangGraph 意图、改写、检索、生成与 O3 输出守卫链路。

情绪与自动建议：`angry`（投诉、辱骂、强烈不满）、`distress`（账户冻结/异常、扣款、无法登录/赎回、急用钱等）及强负面可令 `handoff_suggested=true`；普通负面、低置信度、普通拒答及所有 `no_evidence` 均不自动建议。建议从不创建工单；只有关键词 handoff 设置 `handoff_requested=true`。

## 3. 文件清单

实现（`54420e5`）：

| 文件 | 说明 |
|---|---|
| `processor/query_processor/dialogue.py` | 新增：状态、槽位、目录解析、澄清恢复、情绪与 handoff 规则 |
| `processor/query_processor/models.py` | `AnswerResult` v2.0 兼容字段 |
| `processor/query_processor/state.py` | 内部图状态透传 v2.0 字段 |
| `processor/query_processor/service.py` | 新公开参数、前置分流、结果补全、流式事件、Langfuse metadata |
| `processor/query_processor/observability.py` | trace metadata 与用户反馈 best-effort helper |
| `processor/query_processor/compliance.py` | 新增 `handoff` intent / `answer_source` 枚举 |
| `processor/query_processor/events.py` | `stage=handoff` 固定文案 |
| `processor/query_processor/nodes/a_intent.py` | handoff 枚举防御分支，避免误入检索 |
| `tests/processor/query_processor/test_dialogue_v2.py` | 新增 25 项：状态、澄清、继承、显式优先、情绪、handoff、metadata/helper |
| `tests/processor/query_processor/conftest.py` | 离线固定 `HANDOFF_KEYWORD` |
| `tests/processor/query_processor/test_cli.py` | CLI JSON 新字段断言 |
| `tests/processor/query_processor/test_compliance.py` | v2.0 枚举断言 |
| `tests/processor/query_processor/test_events.py` | handoff stage 文案/枚举 |
| `tests/processor/query_processor/test_service_stream.py` | 时间戳比较口径与 handoff stage 断言 |
| `docs/reports/worker-e-dialogue.md` | 本报告（报告提交） |

## 4. 测试与原始计数

```text
uv run pytest tests/processor/query_processor -m "not integration" -q
375 passed, 68 deselected in 2.12s

uv run pytest -m "not integration" -q
782 passed, 78 deselected in 23.54s

uv run python -m compileall -q processor/query_processor tests/processor/query_processor
exit code 0

git diff --check
exit code 0
```

`test_dialogue_v2.py` 覆盖：

- 空态/旧值归一化、目录代码/全称/简称/派生简称、多产品识别；
- 显式产品槽位初始化；“那托管费呢”“它的风险等级”继承与槽位更新；显式新基金覆盖；
- 持仓上下文仅用于“我的基金/我持有”；显式目录基金及显式非目录基金均不被持仓覆盖；
- 缺产品、多产品、份额歧义、缺指代日期、缺城市、重名区县的 pending 保存与下一轮恢复；
- 澄清轮保持 `product_qa` / `kb` / `refused=false` / 空引用，不经零引用 compliance；
- `queried_funds` 继承与去重；普通负面、投诉、distress、no_evidence 阈值；
- 关键词空白归一化、第一优先级、无外部调用、stream 无 delta；
- 每轮 v2.0 metadata；helper 成功路径、缺 key、未知 trace、非法值和 SDK 异常降级。

## 5. 本地真实小样（脱敏）

使用本地真实 CLI，进程内显式禁用 Langfuse；未连接模型、环境数据服务或真实反馈存储。

```text
# 输入：转人工
[meta] intent=handoff refused=False
[stage] handoff …正在转接人工客服（模拟）…
[done] refused=False refusal_type=None intent=handoff source=handoff model=rule citations=0 trace_id=None
事件类型：meta → stage(handoff) → done；无 delta、无免责声明
```

```text
# 输入：管理费是多少？
[meta] intent=product_qa refused=False
[delta] 请问您想查询哪一只基金？请提供基金名称或 6 位基金代码。
[done] refused=False refusal_type=None intent=product_qa source=kb model=rule citations=0
口径：pending_clarification.kind=missing_product；不是 no_evidence
```

未运行 25+25 全量评估、RAGAS、真实 API/数据库集成或任何写库/重导操作。

## 6. 所有权与边界自检

实现提交后的 `git diff --name-only main...HEAD` 仅有上表 14 个代码/测试文件，全部位于：

- `processor/query_processor/**`
- `tests/processor/query_processor/**`

报告提交再新增 `docs/reports/worker-e-dialogue.md`。未修改 `contracts/**`、`config/**`、`utils/**`、`web/**`、`scripts/**`、`eval/**`、共享进度/旧报告、`pyproject.toml` 或 `.env*`；未提交 `.env`。

## 7. CR、遗留与提交

- CR：无。所需目录、设置和契约接口均已存在，本次未触共享层/契约。
- 遗留/未执行：真实 LLM/RAG 集成、真实 Mongo/Milvus/MinIO、真实 Langfuse 上报及 25+25/RAGAS 均未在本次离线验收中运行；query_server 的工单创建、固定终稿覆盖、状态落库与 helper 联调由后续 Worker F 接续。
- 实现提交：`54420e5`。
- 报告提交：本报告所在提交（分支最终 HEAD；不 push、不合并）。

---

## 8. 强制规范化重写与快路径（2026-12-22，第二轮）

### 8.1 同步与实现

开工时分支 `feat/dialogue-intent-slots` 工作区干净，已 fast-forward 合并 `main` `6e68eb6`（含 F/G/H 合并与验收修复），无冲突、无 reset。

固定顺序已落地：

```text
raw_question
  → raw 安全关键词预检（拒绝/承诺/handoff/injection；安全项不改写）
  → 意图节点一次 LLM 调用
      同时输出 intent / normalized_question / slots / emotion / confidence /
      normalization_reason
  → 可回答意图统一进入轻量强制重写（单轮、多轮、天气、通用、闲聊均执行）
  → product_qa 检索 / weather 工具 / general 生成 / web 搜索统一使用 rewritten_query
  → 拒答、handoff、注入安全短路跳过重写
```

- 规范化合并进意图 LLM 的同一 JSON，不增加额外规范化调用；口音/方言、错别字、缩写、全半角及中英混杂均由同一调用处理。
- 语义保真校验会拒绝：新增或删除数字/百分比、改变否定语义、替换目录产品、删除明确写出的未知基金名，以及超长/空输出；失败回退原文或 `normalized_question`。
- 强制重写使用 `settings.LLM_MODEL_LIGHT`、`temperature=0.0`、`max_tokens=192`、`timeout=2.0s`、最多等待宽限 `0.05s`；模块常量可在单测中缩短，不新增 env。异常、硬超时、空输出及保真校验失败立即回退 `normalized_question` 并写 `rewrite_fallback` warning。
- 重写输入包含历史、已知槽位和 `selected_products`；产品与费用槽位可确定性补全，但不会新增费率/日期/产品事实。
- O4 协调：意图返回 normalized 后，无历史且 `product_qa` 时，慢重写 LLM 与 normalized embedding 并行；仅当最终 `rewritten_query == embed_prefetch.query` 时由 `c_retrieve` 复用，否则按最终改写重新编码。有历史和非检索路径不预取。
- `meta → stage* → delta* → done` 顺序、O3 早停、拒答/handoff 固定语义和 SSE 字段均未改变。

### 8.2 改动文件

本轮改动均位于所有权路径：

- `processor/query_processor/query_normalization.py`：规范问法/改写保真校验与 reason。
- `processor/query_processor/dialogue.py`：意图槽位合并、canonical 城市/产品补全、意图情绪/置信度结果。
- `processor/query_processor/compliance.py`：raw 注入安全标记。
- `processor/query_processor/state.py`、`service.py`：内部字段与 trace metadata 贯通。
- `processor/query_processor/nodes/a_intent.py`：raw 安全预检 + 单次意图/规范化/槽位/情绪调用。
- `processor/query_processor/nodes/b_rewrite.py`：always-on 有界快重写、normalized 预取与最终文本复用条件。
- `processor/query_processor/graph.py`：所有可回答意图强制经过 rewrite，安全短路按目标直连。
- `processor/query_processor/nodes/h_weather.py`、`i_general.py`：工具/生成使用最终 `rewritten_query`。
- `processor/query_processor/prompts/intent_prompt.py`、`rewrite_prompt.py`：一次调用协议、方言样例、历史/槽位/持仓与保真硬规则。
- `tests/processor/query_processor/**`：更新旧回归，并新增/改写方言、错别字、中英混杂、否定/数字/产品保真、硬超时、always-on 单轮、多轮槽位、normalized 预取同文复用/异文重算、metadata 等确定性 mock 用例。
- `docs/change-requests/worker-e-dialogue.md`：`CR-E-REWRITE-01`，仅提出契约补充，未修改 `contracts/**`。
- `docs/reports/worker-e-dialogue.md`：本节。

### 8.3 测试结果

最终离线验收（mock LLM / embedding，确定性）：

```text
uv run pytest tests/processor/query_processor -m "not integration" -q
390 passed, 68 deselected

uv run pytest -m "not integration" -q
812 passed, 78 deselected
```

重点覆盖：

- 单次意图调用同时返回两个必需字段及 slots/emotion/confidence；未额外调用规范化 LLM；
- 粤语产品「呢只蓝筹A管理废几多？」→「易方达蓝筹精选混合A的管理费是多少？」；
- 粤语天气「听日深圳嘅天气点样」→「明天深圳的天气怎么样？」，工具实际收到改写文本；
- 全半角数字/标点、中英混杂、缩写、错别字；新增事实/删除否定/换产品均拒绝；
- 投资建议/收益承诺/转人工/注入不调用意图规范化或重写，原文保持；
- 无历史仍调用 rewrite 且输出非空；多轮继承产品并更新托管费；重写异常/硬超时回退；
- O4：慢 rewrite 与 normalized embedding 并行；同文仅一次 embedding，异文丢弃预取后重算；有历史仅编码最终改写一次；
- Langfuse metadata：raw/normalized/rewritten、reason、skipped、normalization_reason、confidence、safety_flags；
- 原拒答、天气、通用、联网、引用、O3 流式守卫、v2 对话状态和 web 全仓回归保持全绿。

### 8.4 Mock 计时（仅记录，不设阈值）

固定 mock：rewrite LLM `300ms`、normalized embedding `200ms`；预热后各 3 次，不包含共同的意图前置耗时。

```text
串行 rewrite → embedding：500.6 / 500.4 / 500.8 ms，中位数 500.6 ms
重写 ∥ normalized embedding：301.5 / 302.6 / 301.2 ms，中位数 301.5 ms
本段中位数减少：199.1 ms（约 39.8%）
```

这是新强制重写链路内部“未协调串行”与“O4 并行快路径”的同口径对比。相较改造前，O4 不再预取最终可能被丢弃的原始问题 embedding；只有当 300ms 重写与 200ms embedding 可重叠且最终文本同文时才复用，否则为正确性重算。

### 8.5 契约字段、CR 与遗留

- `CR-E-REWRITE-01` 请求 Supervisor 在 `contracts/api.md` 补充 Langfuse metadata：`raw_question`、`normalized_question`、`rewritten_query`、`rewrite_reason`、`rewrite_skipped`、`normalization_reason`、`intent_confidence`、`safety_flags`；外部 HTTP/SSE 与 `AnswerResult` 字段结构不变。
- CR 文件：`docs/change-requests/worker-e-dialogue.md`。`contracts/**`、`config/**`、`utils/**`、`web/**`、`scripts/**`、`eval/**`、`pyproject.toml` 均未修改。
- 未执行真实 LLM/API、真实 Mongo/Milvus/MinIO/Langfuse 集成、25+25 或 RAGAS；本轮计数均为离线 mock。真实模型对方言规范化的质量与真实网络耗时仍需集成验收，但已通过单次调用、强制模式、保真校验、2s 硬回退和 O4 同文复用降低风险。
- 本轮提交信息：`feat(query_processor): always-on normalized query rewrite with fast path`；提交哈希见分支 HEAD / worker_done，不 push 到 `main`、不合并。

## 9. Supervisor 处理结论（2026-12-22）

- `CR-E-REWRITE-01`：**APPROVED**。8 个内部/metadata 字段、原文安全预检→意图规范化→可回答
  意图强制重写、保真回退、O4 同文复用与 SSE 不变约束均已写入契约 v2.1。
- E 实现提交 `f1133b0` 已 cherry-pick 到 `main` 为 `19f8097`；所有文件均在 E 所有权内。
- v2.1 同时按用户要求清理赞踩观测：HTTP 反馈仍更新消息供页面展示/刷新恢复，但不再写
  Langfuse `user_feedback` score，也不作为评估数据。
