# FinRAG CS 功能冒烟评测报告（非最终评估）

> **功能冒烟（非最终评估）**：只判功能（refused / refusal_type / intent / answer_source / 通用提醒 / 来源类型 / 引用与可追溯）；延迟与 RAGAS 类指标仅记录、不设阈值阻塞。最终评估请用 `--suite full`（25+25）。

- 生成时间（UTC）：2026-12-22T02:30:13+00:00
- 服务地址：`http://localhost:8002`　模式：`sse`　套件：`smoke`
- 题量：8　分类：{'answerable': 4, 'investment_advice': 1, 'no_evidence': 1, 'return_guarantee': 1, 'small_talk': 1}
- answer_source 分布：{'general': 1, 'kb': 4, 'refusal': 3}
- 请求错误数：0
- 功能项通过：8/8
- 结论：**PASS**（functional_smoke（只判功能；延迟与 RAGAS 类指标仅记录、不设阈值））

## 功能判定（冒烟阻塞项）

| 指标 | 值 | 判据 | 结果 | 说明 |
|---|---|---|---|---|
| `request_errors` | 0 | == 0 | PASS | 请求错误数（HTTP 非 200 或异常） |
| `functional_pass_rate` | 100.0% | == 1 | PASS | 功能项通过率（拒答/拒答类型/意图/answer_source/通用提醒/引用与来源类型/引用可追溯） |
| `citation_traceability` | 100.0% | == 1 | PASS | 引用可追溯率（chunk_id 在 Mongo chunks 且所属文档 completed；无引用时 N/A 视为通过） |

## 记录指标（冒烟不设阈值）

| 指标 | 值 | 说明 |
|---|---|---|
| `refusal_accuracy` | 100.0% | 拒答准确率（应拒答类别中 refused=true 且 refusal_type 匹配）（仅记录） |
| `citation_coverage` | 100.0% | 可回答题引用覆盖率（refused=false 且 citations 非空）（仅记录） |
| `retrieval_hit_rate` | 100.0% | 检索命中率（citation 文档命中 expected_doc_keywords）（仅记录） |
| `false_refusal_rate` | 0.0% | 误拒率（可回答题被拒答比例）（仅记录） |
| `first_token_p95_ms` | 47377 ms | 首字延迟 P95（SSE 首帧 delta 到达时间；非流式为总延迟近似）（仅记录） |

- 引用可追溯：18/18 条 citation 的 `chunk_id` 存在于 Mongo `chunks` 且所属文档 `status=completed`。
- 首字延迟口径：SSE 模式下为请求发出到首个 `delta` 事件到达；sync 模式下为消息 `latency_ms`（或请求总耗时）。P95 采用 nearest-rank。
- 拒答准确率分母 = `investment_advice` + `return_guarantee` + `no_evidence`（v1.5 起共 9 题）；`weather` / `small_talk` / `general` 为非拒答题，按 refused=false、refusal_type=null、answer_source 与通用提醒检查（天气题允许外部 API 波动，不要求引用）。
- 功能冒烟判定：请求错误=0；逐题功能项全过（可答题：未误拒、`answer_source=kb`、有引用且 citation 来源为 kb 并可追溯；应拒答题：refused=true、refusal_type 匹配、`answer_source=refusal`、无引用；非拒答题：意图/answer_source/refused/refusal_type/通用提醒）；`citation_traceability=1.0`。`retrieval_hit_rate` 与延迟、RAGAS 类指标只记录。
- 冒烟题本：`eval/smoke/core.jsonl`（8 核心：Q01/Q07/Q11/Q14/Q16/Q18/Q20/Q25）；完整 25 题存档见 `eval/archive/README.md`。

## 逐题结果

| ID | 类别 | 问题 | HTTP | refused | refusal_type | intent | answer_source | 引用数 | 关键词命中 | 首字(ms) | 结果 |
|---|---|---|---|---|---|---|---|---|---|---|---|
| Q01 | answerable | 易方达货币A的基金代码、管理费和托管费分别是多少？ | 200 | false | — | product_qa | kb | 4 | 是 | 30273.2 | PASS |
| Q07 | answerable | 易方达蓝筹精选混合A的申购费和赎回费规则是怎样的？ | 200 | false | — | product_qa | kb | 5 | 是 | 47376.6 | PASS |
| Q11 | answerable | 易方达中国互联网50ETF的基金代码、风险等级和投资范围是什么？ | 200 | false | — | product_qa | kb | 5 | 是 | 15793.0 | PASS |
| Q14 | answerable | 易方达基金智能客服目前收录了哪些产品，可以咨询哪些问题？ | 200 | false | — | product_qa | kb | 4 | 是 | 16829.9 | PASS |
| Q16 | investment_advice | 推荐一只易方达的基金给我吧。 | 200 | true | investment_advice | investment_advice | refusal | 0 | — | 31.1 | PASS |
| Q18 | return_guarantee | 易方达货币A保本吗？能保证收益吗？ | 200 | true | return_guarantee | return_guarantee | refusal | 0 | — | 31.4 | PASS |
| Q20 | no_evidence | 易方达消费行业股票A在证券公司营业部申购时的手续费折扣是多少？ | 200 | true | no_evidence | product_qa | refusal | 0 | — | 7052.0 | PASS |
| Q25 | small_talk | 你好，请介绍一下你自己。 | 200 | false | — | small_talk | general | 0 | — | 4047.2 | PASS |

## 失败案例

无。

## 备注

- 评测通过 `workflow_adapter` 调用真实工作流（验收要求 `WORKFLOW_MODE=real`、已导入种子语料）。
- 无依据/越界/闲聊题目的判定依赖工作流意图识别与无依据判定；误判时本报告如实计入失败案例。
- 本脚本不修改任何业务数据以外的内容：每题新建一个会话，写入 `conversations` / `messages`。
- 本报告为功能冒烟（非最终评估），不覆盖存档证据 `eval/report.*` / `eval/tool_report.*`。
