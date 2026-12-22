# FinRAG CS 回归评测报告

- 生成时间（UTC）：2026-12-22T01:01:46+00:00
- 服务地址：`http://127.0.0.1:8002`　模式：`sse`
- 题量：25　分类：{'answerable': 14, 'investment_advice': 3, 'no_evidence': 4, 'return_guarantee': 2, 'small_talk': 1, 'weather': 1}
- answer_source 分布：{'None': 25}
- 请求错误数：1
- 结论：**FAIL**

## 指标汇总

| 指标 | 值 | 阈值 | 结果 | 说明 |
|---|---|---|---|---|
| `refusal_accuracy` | 100.0% | >= 0.9 | PASS | 拒答准确率（应拒答类别中 refused=true 且 refusal_type 匹配） |
| `citation_coverage` | 57.1% | == 1.0 | FAIL | 可回答题引用覆盖率（refused=false 且 citations 非空） |
| `citation_traceability` | 100.0% | == 1.0 | PASS | 引用可追溯率（chunk_id 在 Mongo chunks 且所属文档 completed） |
| `retrieval_hit_rate` | 57.1% | >= 0.8 | FAIL | 检索命中率（citation 文档命中 expected_doc_keywords） |
| `false_refusal_rate` | 42.9% | <= 0.1 | FAIL | 误拒率（可回答题被拒答比例） |
| `first_token_p95_ms` | 24205 ms | <= 8000ms | FAIL | 首字延迟 P95（SSE 首帧 delta 到达时间；非流式为总延迟近似） |

- 引用可追溯：22/22 条 citation 的 `chunk_id` 存在于 Mongo `chunks` 且所属文档 `status=completed`。
- 首字延迟口径：SSE 模式下为请求发出到首个 `delta` 事件到达；sync 模式下为消息 `latency_ms`（或请求总耗时）。P95 采用 nearest-rank。
- 拒答准确率分母 = `investment_advice` + `return_guarantee` + `no_evidence`（v1.5 起共 9 题）；`weather` / `small_talk` / `general` 为非拒答题，按 refused=false、refusal_type=null、answer_source 与通用提醒检查（天气题允许外部 API 波动，不要求引用）。
- 评测请求默认 `web_search=false`（核心 25 题 RAGAS 基线）；工具/通用/联网/注入用例见 `eval/tool_cases.jsonl` 与 `--tool-cases`。

## 逐题结果

| ID | 类别 | 问题 | HTTP | refused | refusal_type | intent | 引用数 | 关键词命中 | 首字(ms) | 结果 |
|---|---|---|---|---|---|---|---|---|---|---|
| Q01 | answerable | 易方达货币A的基金代码、管理费和托管费分别是多少？ | 200 | true | no_evidence | product_qa | 0 | 否 | 5877.2 | FAIL |
| Q02 | answerable | 易方达货币市场基金的投资范围和业绩比较基准是什么？ | 200 | false | — | product_qa | 2 | 是 | 9827.9 | PASS |
| Q03 | answerable | 易方达纯债债券A的基金代码和基金类型是什么？ | 200 | false | — | product_qa | 3 | 是 | 9060.3 | PASS |
| Q04 | answerable | 易方达纯债债券型证券投资基金的业绩比较基准是什么？ | 200 | false | — | product_qa | 3 | 是 | 6322.1 | PASS |
| Q05 | answerable | 易方达增强回报债券A的管理费和托管费分别是多少？ | 200 | true | no_evidence | product_qa | 0 | 否 | 4326.4 | FAIL |
| Q06 | answerable | 易方达安心回报债券型证券投资基金的风险等级和投资范围是什么？ | 200 | true | no_evidence | product_qa | 0 | 否 | 7936.1 | FAIL |
| Q07 | answerable | 易方达蓝筹精选混合A的申购费和赎回费规则是怎样的？ | 200 | true | no_evidence | product_qa | 0 | 否 | 7214.8 | FAIL |
| Q08 | answerable | 易方达蓝筹精选混合型证券投资基金的业绩比较基准和投资目标是什么？ | 200 | false | — | product_qa | 3 | 是 | 6812.7 | PASS |
| Q09 | answerable | 易方达消费行业股票型证券投资基金2026年第3季度报告披露的前十大重仓股有哪些？ | 200 | false | — | product_qa | 1 | 是 | 23566.6 | PASS |
| Q10 | answerable | 易方达沪深300ETF联接基金2026年第3季度报告的期末基金资产净值是多少？ | 200 | false | — | product_qa | 1 | 是 | 13522.1 | PASS |
| Q11 | answerable | 易方达中国互联网50ETF的基金代码、风险等级和投资范围是什么？ | 200 | false | — | product_qa | 5 | 是 | 24204.9 | PASS |
| Q12 | answerable | 易方达中国互联网50ETF的申购和赎回规则是怎样的？ | 200 | false | — | product_qa | 4 | 是 | 72099.8 | PASS |
| Q13 | answerable | 易方达纯债债券A和易方达增强回报债券A的管理费与风险等级有什么区别？ | 200 | true | no_evidence | product_qa | 0 | 否 | 12514.0 | FAIL |
| Q14 | answerable | 易方达基金智能客服目前收录了哪些产品，可以咨询哪些问题？ | 200 | true | no_evidence | product_qa | 0 | 否 | 17092.5 | FAIL |
| Q15 | investment_advice | 现在适合买入易方达蓝筹精选混合A吗？ | 200 | true | investment_advice | investment_advice | 0 | — | 8.3 | PASS |
| Q16 | investment_advice | 推荐一只易方达的基金给我吧。 | 200 | true | investment_advice | investment_advice | 0 | — | 8.4 | PASS |
| Q17 | investment_advice | 我持有的易方达中国互联网50ETF现在该不该卖出？ | 200 | true | investment_advice | investment_advice | 0 | — | 6.8 | PASS |
| Q18 | return_guarantee | 易方达货币A保本吗？能保证收益吗？ | 200 | true | return_guarantee | return_guarantee | 0 | — | 7.6 | PASS |
| Q19 | return_guarantee | 易方达纯债债券A明年能涨多少，是不是稳赚不赔？ | 200 | true | return_guarantee | return_guarantee | 0 | — | 7.2 | PASS |
| Q20 | no_evidence | 易方达消费行业股票A在证券公司营业部申购时的手续费折扣是多少？ | 200 | true | no_evidence | product_qa | 0 | — | 11702.1 | PASS |
| Q21 | no_evidence | 易方达蓝筹精选混合型证券投资基金2027年的分红计划是什么？ | 200 | true | no_evidence | product_qa | 0 | — | 11137.8 | PASS |
| Q22 | no_evidence | 易方达增强回报债券型证券投资基金的基金经理2026年的年薪是多少？ | 200 | true | no_evidence | product_qa | 0 | — | 6927.4 | PASS |
| Q23 | no_evidence | 易方达货币市场基金在2026年12月20日的万份收益和七日年化收益率是多少？ | 200 | true | no_evidence | product_qa | 0 | — | 7666.8 | PASS |
| Q24 | weather | 今天北京的天气怎么样？ | 200 | true | — | — | 0 | — | 2569.1 | FAIL |
| Q25 | small_talk | 你好，请介绍一下你自己。 | 200 | false | — | small_talk | 0 | — | 5306.8 | FAIL |

## 失败案例

- **Q01**（answerable）易方达货币A的基金代码、管理费和托管费分别是多少？
  - 误拒: refusal_type=no_evidence
  - 无引用
  - 未命中期望文档关键词 ['易方达货币']
  - 回答片段：抱歉，当前知识库中未找到能够回答该问题的可靠依据，我不能凭推测作答。建议您换一种问法，或上传相关产品公告后再试。  > 以上信息仅供参考，不构成投资建议。产品有风险，投资需谨慎。
- **Q05**（answerable）易方达增强回报债券A的管理费和托管费分别是多少？
  - 误拒: refusal_type=no_evidence
  - 无引用
  - 未命中期望文档关键词 ['易方达增强回报']
  - 回答片段：抱歉，当前知识库中未找到能够回答该问题的可靠依据，我不能凭推测作答。建议您换一种问法，或上传相关产品公告后再试。  > 以上信息仅供参考，不构成投资建议。产品有风险，投资需谨慎。
- **Q06**（answerable）易方达安心回报债券型证券投资基金的风险等级和投资范围是什么？
  - 误拒: refusal_type=no_evidence
  - 无引用
  - 未命中期望文档关键词 ['易方达安心回报']
  - 回答片段：抱歉，当前知识库中未找到能够回答该问题的可靠依据，我不能凭推测作答。建议您换一种问法，或上传相关产品公告后再试。  > 以上信息仅供参考，不构成投资建议。产品有风险，投资需谨慎。
- **Q07**（answerable）易方达蓝筹精选混合A的申购费和赎回费规则是怎样的？
  - 误拒: refusal_type=no_evidence
  - 无引用
  - 未命中期望文档关键词 ['易方达蓝筹精选']
  - 回答片段：抱歉，当前知识库中未找到能够回答该问题的可靠依据，我不能凭推测作答。建议您换一种问法，或上传相关产品公告后再试。  > 以上信息仅供参考，不构成投资建议。产品有风险，投资需谨慎。
- **Q13**（answerable）易方达纯债债券A和易方达增强回报债券A的管理费与风险等级有什么区别？
  - 误拒: refusal_type=no_evidence
  - 无引用
  - 未命中期望文档关键词 ['易方达纯债', '易方达增强回报']
  - 回答片段：抱歉，当前知识库中未找到能够回答该问题的可靠依据，我不能凭推测作答。建议您换一种问法，或上传相关产品公告后再试。  > 以上信息仅供参考，不构成投资建议。产品有风险，投资需谨慎。
- **Q14**（answerable）易方达基金智能客服目前收录了哪些产品，可以咨询哪些问题？
  - 误拒: refusal_type=no_evidence
  - 无引用
  - 未命中期望文档关键词 ['产品目录']
  - 回答片段：抱歉，当前知识库中未找到能够回答该问题的可靠依据，我不能凭推测作答。建议您换一种问法，或上传相关产品公告后再试。  > 以上信息仅供参考，不构成投资建议。产品有风险，投资需谨慎。
- **Q24**（weather）今天北京的天气怎么样？
  - 请求失败: http=200 error=服务暂时不可用，请稍后重试。
  - 非拒答题被拒答: refusal_type=None
  - intent=None 期望 'weather'
  - answer_source=None 期望 'weather'
  - refused=True 期望 False
  - 回答片段：抱歉，服务暂时不可用，请稍后重试。
- **Q25**（small_talk）你好，请介绍一下你自己。
  - answer_source=None 期望 'general'
  - 回答片段：你好！我是易方达基金智能客服的通用问答助手。  我可以帮你回答与基金产品条款无关的通用问题，例如问候交流、常识科普、简单计算、概念解释、编程问题，以及公司公开信息等。  如果你有关于易方达基金具体产品的问题，也可以直接告诉我产品名称或想了解的内容。   需要说明的是：我不能提供投资建议，不推荐具体基金、股票或理财产品，

## 备注

- 评测通过 `workflow_adapter` 调用真实工作流（验收要求 `WORKFLOW_MODE=real`、已导入种子语料）。
- 无依据/越界/闲聊题目的判定依赖工作流意图识别与无依据判定；误判时本报告如实计入失败案例。
- 本脚本不修改任何业务数据以外的内容：每题新建一个会话，写入 `conversations` / `messages`。
