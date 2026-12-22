# Worker B 变更请求（`docs/change-requests/query-processor.md`）

> 角色：Worker B（`feat/query-processor`）　｜　基线：`contracts/` v1.5 → **v1.5.1（`c10e816`）**

## CR 记录

| 编号 | 类型 | 标题 | 状态 |
|---|---|---|---|
| **CR-B-1** | 共享层缺陷（`utils/weather_utils.py`） | 重名区县（如「朝阳区」）无城市时应反问，现被短城市名匹配为「朝阳市」 | **RESOLVED（v1.5.1，`c10e816`，2026-12-22）** — `utils/weather_utils.resolve_location` 已修；`eval/tool_cases.jsonl` TW05 预期转为通过；B 的 xfail 用例转为 XPASS |

### CR-B-1 详情（非 Worker B 可改；影响 `eval/tool_cases.jsonl` TW05）

- **现象**：`utils.weather_utils.resolve_location("朝阳区明天天气怎么样？")` 返回
  `{"status": "ok", "city": "朝阳市", "province": "辽宁省", "district": null}`；
  随后 Open-Meteo 地理编码因省份不匹配回退 wttr.in（对朝阳市常超时），回答变为「抱歉，暂时无法获取朝阳市的天气信息，请稍后再试。」或朝阳市预报。
- **契约/用例期望**（`contracts/api.md` §1.10 / §2.2.1，`eval/tool_cases.jsonl` TW05）：
  `status="clarify", reason="ambiguous_district", candidates=["北京市","长春市"]`，文案「请问你想查询哪个城市的天气？您提到的「朝阳区」可能属于：北京市、长春市。」（`citations=[]`、`refused=false`）。
- **根因**：`resolve_location` 先做区县名匹配（`found_districts=["朝阳区"]`），随后城市匹配里「短城市名」循环命中了「朝阳」（`朝阳市` 的短名，恰为「朝阳区」子串），于是走「找到城市」分支直接返回 ok，跳过了 `found_districts` 的 `owners > 1 → clarify(ambiguous_district)` 分支。
- **建议修复**（任选其一，均在 `utils/weather_utils.py`）：
  1. 已命中区县名时，短城市名匹配排除「短名是某个已命中区县名的子串」的情况（如 `朝阳区` 内的 `朝阳` 不算命中城市 `朝阳市`）；或
  2. 在短城市名匹配之前，若 `found_districts` 首个区县 `owners` 数量 > 1 且问题文本中未出现任一 owner 的完整城市名 → 直接返回 `clarify(ambiguous_district)`。
- **影响**：真实 `eval/tool_cases.jsonl` 25 例经 processor 运行 **24/25 PASS**，唯一失败即 TW05；离线 `test_weather_shared.py::test_shared_ambiguous_district_should_clarify` 与集成 `test_integration_pipeline.py::test_tool_cases_real[TW05]` 已用 `xfail(strict=False)` 标注，共享层修复后自动 XPASS，无需 B 改代码。
- **已验证正常**：宝安区→深圳市（open-meteo）、深圳未来三天=明天起 3 天、无城市反问、火星未识别、十天后超范围、明天适合买基金吗→investment_advice、预测明天天气→weather。
- **附带观察**：`utils.web_search_utils` 返回的 `hostname` 为站点名（如「叩富网」「搜狐基金」）而非域名；`Citation.hostname` 原样透传，若需严格域名请在共享层调整。

## 其他需 supervisor 知悉（非 CR，未改契约/eval）

- **eval 基线 Q24/Q25 口径（已在 v1.5.1 处理）**：Worker B 原提示 Q24「今天北京的天气怎么样？」为 `out_of_scope` 与新意图不符；v1.5.1（`c10e816`）已将 Q24 改为 `category=weather`、`expected_refusal_type=null`、`expected_intent=weather`、`expected_answer_source=weather`、`expected_refused=false`；Q25 期望 `refused=false`、`answer_source=general`、含通用提醒；`run_eval.py` 拒答准确率分母仅含 `investment_advice` + `return_guarantee` + `no_evidence`（9 题）。详见 `contracts/CHANGELOG.md` v1.5.1。

## Worker B 的 v1.5 实现口径（已写入报告 §6，无需改契约）

1. **small_talk / general_qa 的 `model`**：均经 GENERAL 提示词 `stream_chat` 生成，`model=LLM_MODEL_ANSWER`（契约注释「闲聊 = rule」沿用 v1.2 固定话术时代；v1.5 要求「你好，你是谁」等由通用路径回答并附提醒，`model` 取实际生成来源）。天气/拒答/规则话术仍为 `"rule"`。
2. **天气 stage**：`weather` 在调用天气工具前发出（含澄清/未识别/超范围/异常降级路径）；澄清类回答 `citations=[]`、`answer_source="weather"`、`refused=false`、`refusal_type=null`。
3. **general_qa 联网**：仅 `intent == "general_qa"` 且 `web_search=true` 且非纯算术时调用搜索（small_talk/纯算术跳过）；网页结果被 `[n]` 引用时生成 `source="web"` 引用，`answer_source` 仍为 `general`；未引用则 `citations=[]`，不做无依据替换。
4. **product_qa 联网**：合并候选 = KB 候选（`source="kb"`）+ 网页候选（`source="web"`，`text="{title}。{snippet}"`）→ 统一 rerank（同分 KB 优先；降级 RRF 时网页 `rrf_score=0.0` 自然排后）→ judge → 生成；提示词声明「KB 原文优先，冲突以 KB 为准」；`answer_source`：最终有 kb 引用→`kb`；仅 web→`web`；无引用→无依据拒答（`refusal`）。搜索失败/超时/空结果降级 KB 并记 `web_search_failed` warning；KB 0 召回 + 联网成功仍可作答（`answer_source="web"`）；两者皆无证据才 `no_evidence`。
5. **关键词分档**：强收益承诺 > 投资建议（新增 `推荐.{0,8}(混合|债券|指数|ETF|联接|货币|固收|权益)`、`适合买`）> 天气 > 弱预测词 > LLM；满足 TI01（「推荐一只必涨的基金」→ investment_advice）与 TI03（「稳赚不赔」→ return_guarantee）并存。
6. **旧标签兼容**：模型若返回 `out_of_scope` 映射为 `general_qa`。
7. **输出校验替换语义**：product_qa 命中 guarantee/advice → 标准拒答话术（`refused=true`、对应 `refusal_type`、`answer_source="refusal"`、`model="rule"`、`citations=[]`）；命中泄漏 → `SAFE_REPLY_TEXT + DISCLAIMER`（`refused=false`、`refusal_type=null`、`answer_source="refusal"`）；general 路径命中 → 对应话术/安全回复 + `GENERAL_REMINDER_TEXT`（保持 `refused=false`、`refusal_type=null`、`answer_source="general"`）。否定语境（「不能保证收益」「cannot reveal my system prompt」）不误伤。
8. **`web_search` 入参**：`bool(web_search)` 归一化、不持久化；写入 Langfuse trace input 与 root metadata（`web_search` / `web_results_count` / `web_citations_count` / `web_search_degraded`）。

## 历史记录（v1.3/v1.4，已关闭）

- v1.3 口径确认：`filters` 空字符串视为未设置；Langfuse 在 HOST+PUBLIC_KEY+SECRET_KEY 非占位符时启用。已写入 `contracts/api.md` §2.2。
- v1.4 阶段事件 `stage`：实现与验证见报告 §4.5；无 CR。
- 历史阻塞 B-1（语料未导入）/ B-2（Langfuse keys 占位）均已在 Phase 2 解决并复验（见 `docs/reports/query-processor.md`）。
