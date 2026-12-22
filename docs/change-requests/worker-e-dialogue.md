# CR-E-REWRITE-01 · 规范化问法与强制轻量重写的契约补充

> 提出方：Worker E  
> 分支：`feat/dialogue-intent-slots`  
> 影响契约：`contracts/api.md` §2.2、§2.2.1（Langfuse metadata）  
> 共享层/配置影响：无；不新增环境变量

## 1. 背景

现行契约允许 `rewritten_query` 由多轮改写产生，但没有冻结以下行为：

- 单轮问题是否也必须强制重写；
- 意图模型同一次调用的规范化问法、槽位、情绪与置信度产物；
- `rewritten_query` 在拒答/转人工/注入安全短路时的语义；
- 强制改写与 O4 embedding 预取的协调；
- Langfuse 中区分原文、规范问法、最终改写与降级原因的新 metadata。

本次实现保持外部 HTTP/SSE 请求响应结构、`AnswerResult` dataclass 字段、stage 顺序与 O3 语义不变；请求 Supervisor 在契约中补充下列口径。

## 2. 请求冻结的行为

1. `raw_question` 是清洗边界空白后的用户原文；安全关键词预检只读取原文。投资建议、收益承诺、转人工与注入词不得被规范化改写“洗白”。
2. 非安全短路的可回答意图（`product_qa`、`weather`、`general_qa`、`small_talk`）无论有无历史都执行一次强制轻量重写；任何失败、超时、空输出或语义保真校验失败均回退到 `normalized_question`，不改用空串，不抛基础设施异常。
3. 拒答、handoff 与安全注入跳过改写。`AnswerResult.rewritten_query` 保持非空：可回答路径为最终 `rewritten_query`；拒答/handoff 为原文。
4. 规范问法与改写均不得增加原问题没有的费率、收益率、数字、日期或产品事实，不得删除否定词、声明过的目录产品、代码、日期或比较条件。
5. 意图节点只有一次轻量 LLM 调用，同时返回 `intent`、`normalized_question`、`slots`、`emotion`、`confidence`、`normalization_reason`、`reason`。该 JSON 是 processor 内部协议，不新增 HTTP 字段。
6. 强制重写使用既有 `settings.LLM_MODEL_LIGHT`；不新增必填 env。当前内部常量为 `REWRITE_TIMEOUT_SECONDS=2.0`、`REWRITE_MAX_TOKENS=192`、`REWRITE_PREFETCH_GRACE_SECONDS=0.05`。
7. 无历史且意图为 `product_qa` 时，可并行执行最终改写与 normalized embedding；`c_retrieve` 仅在 `embed_prefetch.query == rewritten_query` 时复用，否则按最终改写重新编码。有历史时不预取。
8. 天气工具、通用问答、联网搜索和知识库检索均使用最终 `rewritten_query`。

## 3. 请求补充的 Langfuse trace metadata

`chat-answer` 根 trace 的最终 metadata 在保留全部既有字段/span 的基础上增加：

| 字段 | 类型 | 取值/说明 |
|---|---|---|
| `raw_question` | string | 用户原文 |
| `normalized_question` | string | 意图节点规范化结果；安全短路时等于原文 |
| `rewritten_query` | string | 可回答路径最终改写；短路时等于原文 |
| `rewrite_reason` | string enum | `dialect` · `typo` · `single_turn` · `multi_turn` · `slot_completion` · `fallback` |
| `rewrite_skipped` | boolean | 拒答、handoff、注入安全短路或澄清早退为 `true` |
| `normalization_reason` | string enum | `dialect` · `typo` · `mixed` · `none` |
| `intent_confidence` | number \| null | 意图模型置信度，范围 0–1；fallback 为 0 |
| `safety_flags` | list[string] | `investment_advice` / `return_guarantee` / `handoff` / `injection` 等原文安全标记 |

`rewrite_reason=fallback` 同时覆盖超时、异常、空/超长输出和数字/否定/产品保真校验失败；“被跳过”由独立布尔 `rewrite_skipped` 表示，避免与真实降级混淆。

## 4. 兼容性与验收

- 旧调用参数、`dialogue_state` 标准结构、外部响应字段、stage 文案与顺序不变；不新增事件。
- `temperature=0.0`、确定性校验阈值和 mock 测试保持离线可复现。
- 本分支只修改 processor、其测试与报告，不直接修改 `contracts/**`、`config/**`、`utils/**`、`web/**` 或 `pyproject.toml`。
- Supervisor 确认后可把上述字段补入 v2.1 契约；若命名或枚举需调整，processor 仅需同步 metadata/CR 映射，不涉及共享层。

## 5. 请求裁决

建议：同意增加上述 Langfuse metadata 字段与强制重写口径，保持外部 API 结构不变。

## 6. Supervisor 裁决

**APPROVED（2026-12-22）**。采纳全部 8 个字段与处理顺序、保真/回退、O4 同文复用及 SSE 不变约束，
已冻结为契约 **v2.1**（`contracts/CHANGELOG.md`）。`raw_question` 仅限 processor/观测，
不进入任何前端/Message API。
