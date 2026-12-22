# Worker N 报告 · P1 Q013 多产品客观对比修复（契约 v2.4）

## 0. 结论摘要

- 按已批准的 **契约 v2.4 / CR-L-Q013-COMPARE-01（APPROVED）**，在
  `processor/query_processor/dialogue.py` 与 `query_normalization.py` 实现「显式点名 ≥2 只
  目录基金 + 客观比较语义」的多产品正常链路：`prepare_turn` 不再生成
  `ambiguous_product` 单选澄清 shortcut，完整保留问题进入意图/规范化/强制重写/多产品检索/
  分产品精排/判定/生成；对比轮 `pending_clarification=null`，不写入单产品
  `slots.fund_code`/`product_name`，`queried_funds`/`resolved_funds` 按首次出现列出两款
  目录基金，`finalize_turn`/`merge_intent_slots` 不被意图 LLM 的单产品槽覆盖或裁剪。
- 改写/规范化保真增强：显式多产品对比的目录产品集合、比较条件和客观比较属性在
  `validate_normalized_question` / `validate_rewritten_query` 中校验，丢失任一产品、比较词
  或属性时回退 `normalized_question`；`complete_from_slots` 不再把点名 ≥2 只目录基金的文本
  确定性补成单一产品。
- 根因、最小修复方向和保留澄清边界全部回指 Worker L 只读诊断
  （`docs/reports/worker-l-q13-diagnosis.md` §1/§2 与
  `docs/change-requests/worker-l-q13-diagnosis.md`）。**未改 `resolve_products` 既有
  `ambiguous_product` 返回语义**；未改契约/config/utils/web/检索核心；未新增 API/SSE/
  Message 字段；未硬编码 Q013 题面、答案、产品对或费率数字。
- 仅离线验证：新增 18 条离线测试（含 Q013 原题全链路 mock、旧多产品断言更新、澄清/拒答/
  guest 回归、改写保真、多轮槽位隔离、非硬编码静态检查），全量离线 **865 passed,
  78 deselected**（基线 847 passed, 78 deselected，+18 全通过、0 failed）。

## 1. 契约 v2.4 对应

| 契约要求（`contracts/api.md` §2.2 / `contracts/data-model.md` §1.6） | 实现 |
|---|---|
| 显式点名 ≥2 只目录基金且含客观比较语义的 `product_qa` 走正常多产品链路，不进单选澄清早退 | `dialogue.prepare_turn` 在 `ambiguous_product` 分支前识别并返回正常 `PreparedTurn`（`shortcut=False`, `comparison=True`） |
| 不得删除任一产品、不得编造、不得硬编码答案 | 原问题作为 `graph_question`/`effective_question` 传入；归一化/改写校验目录产品集合、比较词与客观属性；业务代码仅含通用比较词表与通用属性词表 |
| 多产品对比轮 `pending_clarification=null`、`intent=product_qa`、`answer_source=kb`（有引用时）、`refused=false` | 对比轮清空 `pending_clarification`；正常链路经意图/检索/生成/合规返回 kb 引用 |
| 不得写入单产品 `slots.fund_code`/`product_name`；不得被意图 LLM 单产品槽覆盖/裁剪 | 对比轮清理单产品槽；`merge_intent_slots` 识别对比轮跳过单产品槽；`finalize_turn` 再次清理并保留多产品 `last_products` |
| `queried_funds` 可按首次出现列出两款目录基金 | `prepare_turn` 写入 `resolved_funds`/`queried_funds`；`finalize_turn` 按 `resolved_funds` 输出 |
| 缺产品、持仓多选无比较、无比较双产品、份额歧义、天气澄清及恢复保持原行为 | 仅当 `resolution.explicit`、产品数 ≥2、比较语义命中、且份额类受支持时放行；其他分支未改 |
| 不新增 API/SSE 字段或 `pending_clarification.kind` 枚举 | 未改 `models.py`/`service.py`/`events.py`/`contracts/**` |

## 2. 根因回指与实现

### 2.1 根因（回指 Worker L）

`service.stream_answer` 在进入 LangGraph 前调用确定性 `dialogue.prepare_turn`；
`dialogue.resolve_products` 对显式命中 >1 只目录基金返回
`ProductResolution("ambiguous_product", products, explicit=True)`；旧 `prepare_turn`
无条件把该结果变成「您提到了多只基金，请问本次想查询哪一只？」的 `shortcut=True` 早退，
导致 Q013 从未调用意图/改写/检索/精排/判定/生成，0 引用、`latency_ms=0`。下游
`c_retrieve` 多产品过滤/逐产品召回与 `d_rerank` 分产品 round-robin 已具备但不可达。

### 2.2 修改文件与函数/分支

1. **`processor/query_processor/dialogue.py`**
   - 新增通用确定性比较检测（只含通用词汇，无题目硬编码）：
     - `has_comparison_semantics(text)`：识别 `区别/不同/差异/对比/比较/相比/优劣/异同/一样吗/
       是否相同/相同吗/哪个/哪一个/哪种/分别/各自/高低/更/vs/versus` 等；匹配前屏蔽属性名
       `业绩比较基准`（避免把“比较”误判为比较请求），并避免把“更新”的“更”当成比较词。
     - `is_explicit_objective_comparison(text)`：泛化区别词（区别/差异/对比/比较/相比/优劣/
       异同/一样吗/是否相同/vs 等）直接视为客观对比语义；选择/程度类词（哪个/分别/各自/更/
       高低等）需同时出现客观产品属性（费率/风险/投资范围/代码/类型/规则/管理人/托管人等）。
     - `is_multi_product_comparison(text)`：`resolve_products` 显式 ≥2 只目录基金 +
       客观比较语义 + 份额类受支持。
     - `comparison_aspect_terms(text)`：抽取已提及的客观属性词，供改写/规范化保真校验。
   - `PreparedTurn` 新增内部字段 `comparison: bool`（非 API/SSE/Message 字段）。
   - `prepare_turn` 的 `resolution.kind == "ambiguous_product"` 分支前新增对比放行分支：
     清理上一轮单产品 `PRODUCT_SLOT_FIELDS` 与 `fee_type`，写入当前问题非产品槽
     （Q013 为 `fee_type=管理费`），`pending_clarification=None`，
     `last_products` 记录两款产品，`resolved_funds`/`queried_funds` 按首次出现顺序列出两款
     目录基金，`graph_question=effective_question=question`，返回 `shortcut=False`。
   - `merge_intent_slots`：若 `normalized_question`/`raw_question` 为显式多产品对比轮，
     忽略意图 LLM 的单产品 `product_name`/`fund_code`/`share_class`/`product_type`/
     `risk_level`，只保留 `fee_type`/日期/地点等非产品槽；防止 `a_intent` 节点单产品槽进入
     重写与检索，也防止覆盖既有产品槽。
   - `finalize_turn`：对比轮再次剔除单产品槽，`last_products` 固定为两款目录基金，
     `queried_funds` 按 `resolved_funds` 顺序输出（不因意图 LLM 只给一只而裁剪）。
   - **未改** `resolve_products` 既有语义（多产品仍返回 `ambiguous_product, explicit=True`）。

2. **`processor/query_processor/query_normalization.py`**
   - `validate_normalized_question`：新增显式多产品对比保真校验——规范化候选必须保留比较
     语义与已提及的客观属性词；而目录产品代码集合已有原校验继续保证不丢任一产品；不满足回退
     原文。
   - `complete_from_slots`：若候选文本已显式命中 ≥2 只目录基金，直接返回原文，不做单产品/
     费用槽确定性补全，避免把多产品对比折叠成单产品。
   - `validate_rewritten_query`：新增显式多产品对比保真校验（改写须保留比较语义与已提及客观
     属性；目录产品集合仍要求与规范化问题完全一致；不满足回退 `normalized_question`）；
     单产品 `slots.fund_code` 校验仅对非多产品问题生效，避免过时单产品槽误拒多产品改写。

3. **未修改但复用的既有逻辑**
   - `c_retrieve` 多产品 `product_name in [...]` 过滤、逐产品及扩展召回、alias 软过滤补充；
   - `d_rerank` `_rerank_multi_product` 分产品子查询 `"{product} {aspect}"` 与 round-robin；
   - `a_intent` 意图/规范化、`b_rewrite` 强制重写、`e_judge`、`f_generate`、`g_compliance`
     的引用/拒答/免责声明逻辑；`service.py` 快捷早退分支只对 `prepared.shortcut` 生效，对比轮
     不再进入。

### 2.3 为何不是硬编码 Q013

- 识别逻辑只包含通用中文比较词汇与通用基金客观属性词，不含 Q013 完整题面、产品对或费率
  数字；检索/重排/生成完全沿用既有通用节点，不注入 Q013 固定答案。
- 测试 `test_business_code_does_not_hardcode_q013_question_or_answer` 扫描
  `processor/query_processor/**/*.py` 断言不含 Q013 原题与 `0.30`/`0.65` 字面量；
  `test_old_compare_question_pipeline_answers_both_products` 用另一组产品与不同 mock 费率
  验证同一通用路径同样返回两产品并列信息与双产品引用，证明不是针对 Q013 特判。

## 3. Q013 离线前后证据（无真实 LLM/服务/数据库）

复现脚本（仅纯函数 `dialogue.resolve_products` / `prepare_turn`，不调用外部服务）：

```powershell
uv run --no-sync python -c "from processor.query_processor import dialogue; q='易方达纯债债券A和易方达增强回报债券A的管理费与风险等级有什么区别？'; ..."
```

修复前（main/契约 v2.4 任务基线）：

```text
kind= ambiguous_product codes= ['110037', '110017'] explicit= True
shortcut= True
pending= ambiguous_product
slots= {}
queried= []
answer= 您提到了多只基金，请问本次想查询哪一只？可选：易方达纯债债券A（110037）、易方达增强回报债券A（110017）。
```

修复后（本工作树）：

```text
kind= ambiguous_product codes= ['110037', '110017'] explicit= True
shortcut= False comparison= True
pending= None
slots= {'fee_type': '管理费'}
graph_question= 易方达纯债债券A和易方达增强回报债券A的管理费与风险等级有什么区别？
queried= ['110037', '110017']
last_products= ['110037', '110017']
```

边界抽查（同一脚本）：

```text
易方达纯债债券A和易方达增强回报债券A -> shortcut=True comparison=False pending=ambiguous_product
易方达纯债债券A和易方达增强回报债券A的业绩比较基准是什么？ -> shortcut=True comparison=False pending=ambiguous_product
易方达纯债债券A和易方达增强回报债券A的管理费分别是多少？ -> shortcut=False comparison=True pending=None
易方达纯债债券A和易方达增强回报债券A的管理费谁低？ -> shortcut=False comparison=True pending=None
易方达纯债债券A和易方达增强回报债券A相比如何？ -> shortcut=False comparison=True pending=None
```

离线全链路（mock 意图/改写/embedding/Milvus/Mongo/rerank/判定/生成）由
`test_q013_pipeline_returns_both_products_with_citations` 覆盖：

- 检索/精排 mock 用两份可区分产品文档（易方达纯债债券型证券投资基金、
  易方达增强回报债券型证券投资基金，含管理费与风险等级文本）；
- 结果：`intent=product_qa`、`refused=false`、`refusal_type=null`、`answer_source=kb`、
  `citations` 两条且分别覆盖两产品文档、答案含两产品并列事实与免责声明、
  `pending_clarification=null`、`slots` 无 `fund_code`/`product_name`、
  `queried_funds=['110037','110017']`；
- 断言答案不含「您提到了多只基金，请问本次想查询哪一只」；断言完整 Q013 进入重写与 primary
  embedding，重排执行两次且子查询分别为 `"<产品全称> 管理费 风险等级"`；
- 同文件 `test_guest_q013_uses_normal_product_rag_not_login_gate` 验证 guest 发 Q013 走正常
  product_qa RAG、`login_required=false`、非登录引导；`test_q013_pipeline_ignores_single_product_intent_slots`
  验证意图 LLM 返回单一产品槽时仍保留两产品 `queried_funds`、`last_products` 且不写入单产品
  `slots`、重写已知槽位不含单产品 `fund_code`。

## 4. 测试矩阵与原始结果

### 4.1 新增/更新测试

| 场景 | 测试（`tests/processor/query_processor/`） | 断言要点 |
|---|---|---|
| Q013 原题 `prepare_turn` | `test_multi_product_compare.py::test_q013_prepare_turn_takes_normal_multi_product_path` | `shortcut=False`、`comparison=True`、`pending=None`、`graph_question` 保留两产品；`queried_funds`/`resolved_funds` 含 110037/110017；`resolve_products` 仍返回 `ambiguous_product` |
| Q013 原题离线全链路 | `test_multi_product_compare.py::test_q013_pipeline_returns_both_products_with_citations` | `refused=false`、`answer_source=kb`、两产品引用、`intent=product_qa`、`pending=None`、无澄清话术、双产品重排子查询、embedding 使用完整问题 |
| 旧断言「易方达货币A和易方达蓝筹精选混合A哪个管理费低？」 | `test_dialogue_v2.py:182`（更新）+ `test_multi_product_compare.py::test_old_compare_question_pipeline_answers_both_products` | 由 `ambiguous_product` 澄清改为显式对比正常链路，两产品并列与引用；同时保留「无比较双产品仍澄清」 |
| `resolve_products` 语义不变 | `test_dialogue_v2.py::test_catalog_resolution_prefers_longest_aliases_and_reports_multi_product`、`test_multi_product_compare.py::test_q013_prepare_turn_takes_normal_multi_product_path` | 多产品仍 `ambiguous_product, explicit=True`，产品顺序按首次出现 |
| 缺产品/代词 | `test_multi_product_compare.py::test_missing_product_and_share_clarifications_recover_unchanged`、`test_non_comparison_boundaries_short_circuit_without_retrieval` | `missing_product` 澄清、不触发检索、澄清轮不转 `no_evidence` |
| 持仓多选无比较 | `test_multi_product_compare.py::test_non_comparison_multi_product_and_attribute_name_still_clarify` / `test_non_comparison_boundaries_short_circuit_without_retrieval`、既有 `test_dialogue_v2.py:132` | `selected_products` 两只 +「我的基金风险等级是什么？」仍 `ambiguous_product` 单选澄清、0 检索 |
| 点名双产品无比较/无比较语义 | `test_multi_product_compare.py::test_non_comparison_multi_product_and_attribute_name_still_clarify` | 仍 `ambiguous_product`；`业绩比较基准` 不被误判为比较词 |
| 份额歧义及恢复 | `test_multi_product_compare.py::test_missing_product_and_share_clarifications_recover_unchanged`、既有 `test_dialogue_v2.py:224` | `C类` → `ambiguous_share_class`，回复 `A类` 恢复；双产品 + `C类` 保持原澄清 |
| 天气城市/重名区县澄清及恢复 | `test_multi_product_compare.py::test_weather_clarifications_and_recovery_are_unchanged`、既有 `test_dialogue_v2.py:241-278` | `missing_city`、`ambiguous_district`、`北京` 恢复原任务均不变 |
| 澄清轮不转 `no_evidence` | 既有 `test_dialogue_v2.py::test_clarification_round_is_not_turned_into_no_evidence`；新测试 `test_non_comparison_boundaries_short_circuit_without_retrieval` | `refused=false`、`answer_source=kb`、空引用澄清 |
| guest 能力门 | 既有 `test_guest_policy.py`；新增 `test_multi_product_compare.py::test_guest_q013_uses_normal_product_rag_not_login_gate` | guest Q013 正常 RAG；guest weather/general/small_talk 固定登录引导不变 |
| 投资建议/收益承诺拒答 | `test_multi_product_compare.py::test_multi_product_comparison_wording_keeps_refusal_intents` | 多产品比较措辞命中 `investment_advice`/`return_guarantee` 标准拒答，不检索 |
| 转人工 | 既有 `test_dialogue_v2.py::test_handoff_keyword_is_first_and_streams_without_delta` | 不变 |
| 改写/规范化保真 | `test_multi_product_compare.py::test_normalization_and_rewrite_preserve_products_comparison_and_aspects` / `test_complete_from_slots_never_folds_comparison_to_one_product` / `test_rewrite_losing_product_or_comparison_falls_back_end_to_end` | 丢失任一产品、比较词或属性被拒绝并回退原问题；确定性补全不折叠单产品；端到端回退后仍正常检索两产品 |
| 多轮单产品槽不影响下一轮对比 | `test_multi_product_compare.py::test_previous_single_product_state_does_not_leak_into_comparison_turn` / `test_multi_turn_single_product_then_comparison_does_not_inherit_slot` / `test_finalize_turn_ignores_single_product_intent_slot_on_comparison` | 上一轮 `005827` 槽/历史不泄漏到 Q013；意图 LLM 单产品槽不覆盖/裁剪 |
| 通用性/非硬编码 | `test_multi_product_compare.py::test_old_compare_question_pipeline_answers_both_products` / `test_business_code_does_not_hardcode_q013_question_or_answer` | 另一组产品与不同 mock 费率同样返回双产品引用；业务代码无 Q013 题面/费率字面量 |

### 4.2 运行结果（原始计数）

工作树初始无 `.venv`（`uv run --no-sync pytest` 报 `program not found`），已用本地缓存执行
`uv sync --frozen --offline` 安装依赖，未修改 `pyproject.toml`/`uv.lock`。以下均为离线
mock/Fake LLM，未调用真实服务/真实 LLM/数据库：

```text
uv run --no-sync pytest tests/processor/query_processor -m "not integration" -q
431 passed, 68 deselected in 1.99s

uv run --no-sync pytest tests/processor/query_processor/test_dialogue_v2.py tests/processor/query_processor/test_rw005_recall.py tests/processor/query_processor/test_guest_policy.py -q
64 passed in 0.43s

uv run --no-sync pytest -m "not integration" -q
865 passed, 78 deselected in 19.64s
```

- 基线：847 passed, 78 deselected；本次新增 18 条测试，865 = 847 + 18，0 failed，
  78 deselected 不变；未跳过/删除既有非相关测试。
- 未运行 `pytest -m integration` 的真实依赖用例、未启动/重启 8001/8002、未运行旧 25+25/
  benchmark/RAGAS、未调用真实 LLM、未写 Mongo/Milvus/Langfuse。

## 5. 保留澄清清单（未回归）

1. 缺产品：「管理费是多少？」/「这个基金的管理费是多少？」→ `missing_product`，0 检索。
2. 持仓上下文多选但无比较：「我的基金风险等级是什么？」+ `selected_products` 两只 →
   `ambiguous_product` 单选澄清，0 检索。
3. 点名 ≥2 产品但无比较语义：「易方达纯债债券A和易方达增强回报债券A」（以及仅含属性名
   「业绩比较基准」无比较词）→ 默认仍 `ambiguous_product` 单选澄清。
4. 份额歧义：「易方达蓝筹精选混合C类的风险等级？」→ `ambiguous_share_class`，回复 `A类`
   恢复；双产品 + 不支持份额类保持原澄清（不误走对比）。
5. 天气：缺城市/重名区县澄清、城市/日期恢复延续原行为。
6. 澄清轮不转 `no_evidence`；guest v2.3 能力门（guest weather/general/small_talk 登录引导，
   guest product_qa 正常 RAG）；投资建议/收益承诺标准拒答；关键词转人工均保持原行为。
7. `resolve_products` 对多产品仍返回 `ambiguous_product, explicit=True`（既有单元语义未改）。

## 6. 所有权 diff 与提交

- 分支：`feat/q13-multi-product-compare`（独立 worktree
  `worker-n-q13-compare`，基于含契约 v2.4 与 Worker N 任务书的 `3bcee51`）。
- 修改/新增路径：
  - `processor/query_processor/dialogue.py`
  - `processor/query_processor/query_normalization.py`
  - `tests/processor/query_processor/test_dialogue_v2.py`
  - `tests/processor/query_processor/test_multi_product_compare.py`
  - `docs/reports/worker-n-q13-compare.md`
- `git diff --name-only main...HEAD` 仅含上述允许路径；未改 `eval/**`、`contracts/**`、
  `config/**`、`utils/**`、`web/**`、`scripts/**`、`data/**`、`pyproject.toml`、`uv.lock`、
  `.env*` 或其他 worker 分支/文档；未访问/改动 Worker M worktree；未读取真实
  Mongo/Milvus/Langfuse 作为改动依赖。
- 未新增 CR（契约 v2.4 已批准；本实现严格落在批准边界内）。

## 7. 残余风险、遗留与待 Supervisor 真实复验

- **未验证真实模型/服务**：真实意图 LLM 对 Q013 的 `normalized_question`/`slots` 输出、
  真实检索（alias 软过滤补充与多产品多次搜索）、真实 rerank 分数、真实生成答案措辞及真实
  引用覆盖未在本轮运行（按要求不调用真实服务/LLM/数据库）；离线测试只证明确定性决策与
  mock 全链路行为。
- **待 Supervisor 合并后真实复验项**：
  1. 真服务 Q013：`intent=product_qa`、`answer_source=kb`、`refused=false`、引用覆盖两产品
     文档、答案并列两产品管理费与风险等级、无单选澄清话术、`pending_clarification=null`、
     `queried_funds` 两代码、状态槽无单产品 `fund_code`；
  2. 缺产品「管理费是多少？」、持仓多选「我的基金风险等级是什么？」、双产品无比较、
     `C类` 份额歧义及恢复；
  3. 天气缺城市/重名区县澄清、guest 能力门、投资建议/收益承诺拒答、转人工；
  4. 8+8 冒烟与既有 RW005 集成用例（`test_integration_pipeline.py` Q13 静态期望与新边界
     一致，本轮未运行真实集成）。
- **多产品对比后续追问**（如「那风险等级呢」）当前仍按既有 `last_products` 多产品路径
  进入 `ambiguous_product` 澄清，未扩展多产品延续槽位；Worker L 已列出为后续可选增强，
  需独立 CR，不阻塞 P1。
- **边界保守性**：仅「哪个/更/高低」等选择词但无客观属性词的模糊问题（如「哪个好」）仍按
  默认单选澄清；单目录产品 + 非目录产品比较未纳入 v2.4，保持既有单产品行为，不编造。
- **延迟**：Q013 修复后进入多产品检索（主召回 + 逐产品 + 扩展 + 软过滤补充）与分产品精排，
  延迟高于早退基线，属 P3 范围，本轮未优化/未测真实延迟。
- **份额类优先级**：多产品 + 不支持份额类仍先命中 `resolve_products` 既有
  `ambiguous_product`（保持既有返回语义），由对比检测的份额类守卫保持澄清，不改变
  `resolve_products` 本身行为。
