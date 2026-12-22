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
