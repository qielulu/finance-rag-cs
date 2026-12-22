# CR-L-Q013-COMPARE-01 · 多产品客观对比与单选澄清的契约边界

> 提出方：Worker L（只读诊断）  
> 分支：`feat/q13-diagnosis`  
> 影响契约：`contracts/api.md` §2.2「槽位与澄清（v2.0）」、`contracts/data-model.md` §1.6（`pending_clarification` 口径说明）  
> 共享层/配置影响：无；不新增环境变量、不修改 HTTP/SSE 字段
> 状态：**APPROVED（已纳入契约 v2.4，2026-12-22）**

## 1. 背景与问题

`contracts/api.md` §2.2 当前规定：

> 缺产品、多产品、份额歧义、重名区县均可反问并保存 `pending_clarification`，下一轮回答
> 补槽后继续原任务。一次只问当前最关键缺失/歧义项，不重复已经明确的槽。

§2.2 同时规定：

> 规范化/改写必须保留数字、日期、否定、产品、代码和比较条件，不得新增费率或产品事实。

`contracts/api.md` §2.2.1 的 `product_qa` 范围包含「事实对比」（`intent_prompt.py:11`）。
但「多产品」一词没有区分：

1. **显式客观对比**：用户在同一句里点名两只（或以上）目录基金，并明确要求比较客观属性，
   例如 P2-Q013「易方达纯债债券A和易方达增强回报债券A的管理费与风险等级有什么区别？」；
2. **未指定单产品的多基金上下文**：用户提到多只基金但没有比较关系，或通过持仓上下文/
   指代同时命中多只基金，需要反问本次查哪一只；
3. **真正单产品歧义**：缺产品、份额歧义、重名区县等既有澄清。

当前实现（`processor/query_processor/dialogue.py:378-427, 864-886`）把 1 和 2 都折算为
`ambiguous_product` 单选澄清，导致 P2-Q013 在检索前早退、0 引用，而下游
`c_retrieve`/`d_rerank` 已具备多产品过滤、分产品召回与 round-robin 精排能力
（`c_retrieve.py:653-673`、`d_rerank.py:106-169`），却不可达。

## 2. 请求冻结的行为边界

建议对 v2.0「槽位与澄清」作如下口径补充，**不改变既有澄清字段、API、SSE 与结构**：

1. **显式多产品客观对比优先回答，不进入单选澄清**：当用户问题同时满足
   - 文本中显式命中 ≥2 只目录基金（`resolve_products(...).explicit == True` 且产品数 ≥2）；
   - 文本包含明确比较语义（如「区别/不同/差异/对比/比较/相比/分别/各自/哪个/哪一个/
     更…/高低/一样吗/是否相同/vs」等，可维护确定性词表）；
   - 比较对象为 `product_qa` 范围内的客观属性（费率、风险等级、投资范围、代码、规则等）；
   则按多产品 `product_qa` 正常走意图规范化/重写/检索/精排/判定/生成，返回两款（或多款）
   的并列客观信息与可追溯引用；不得编造、不得删除任一产品，不得硬编码题目答案。
2. **以下情况仍保留单选澄清（`ambiguous_product`）**：
   - 缺少产品或仅泛指「这只基金」；
   - 通过持仓/复指上下文同时命中多只基金且无显式比较语义（如 `selected_products` 多只时
     问「我的基金风险等级是什么？」）；
   - 点名多只基金但没有任何比较语义/客观属性（是否反问由 P1 worker 按不回归原则决定，
     默认仍反问）。
3. **份额歧义（`ambiguous_share_class`）、缺产品（`missing_product`）、缺日期
   （`missing_detail`）、天气澄清（`missing_city`/`ambiguous_city`/`ambiguous_district`）
   与天气恢复、澄清恢复语义全部不变。**
4. **多产品对比轮的状态口径**：
   - 不得把多产品对比错误写成某一个单产品的 `slots.fund_code`/`last_products`；
   - `queried_funds` 可按首次出现顺序包含两款目录基金；
   - `pending_clarification` 应为 `null`（对比不是澄清轮）；
   - `intent=product_qa`、`answer_source=kb`（有 KB 引用时）、`refused=false`；
   - 若模型/意图槽位只给出单一产品槽，不得覆盖/裁剪问题中已显式出现的另一产品。
5. **多产品对比轮的改写保真**：`validate_rewritten_query` 现有
   `catalog_codes(normalized) == catalog_codes(rewritten)` 校验继续保证两个产品代码都保留；
   改写丢失任一产品或比较条件时回退 `normalized_question`。

## 3. 兼容性与影响

- `contracts/api.md` §2.2 的「多产品…均可反问」需补充「显式客观对比除外」；其余字段/
  SSE/前端不变。
- `pending_clarification.kind` 枚举不必新增；`data-model.md` §1.6 仅补充上述口径说明。
- 既有离线测试 `tests/processor/query_processor/test_dialogue_v2.py:182-185` 以
  「易方达货币A和易方达蓝筹精选混合A哪个管理费低？」期望 `ambiguous_product` 澄清，
  与上述边界冲突，P1 实现时需按裁决更新该用例；其余缺产品/份额歧义/持仓多只澄清用例保持。
- 集成测试 `tests/processor/query_processor/test_integration_pipeline.py:483-515` 的
  RW005 Q13 已按「两产品并列回答 + 引用 + 0.30/0.65/R2/R3」断言，新边界与该既有期望一致。
- 不涉及共享层、数据库 schema、配置或新依赖；无数据迁移。

## 4. 裁决

**APPROVED（2026-12-22，Supervisor）**：将「显式多产品客观对比」纳入 `product_qa` 正常
回答路径，仅对非比较的多产品/缺产品/份额等仍走单选澄清。契约已同步：
`contracts/api.md` §2.2、`contracts/data-model.md` §1.6、`contracts/CHANGELOG.md`（v2.4）；
不新增 API/SSE 字段、`pending_clarification.kind` 枚举或数据库 schema。由独立 P1 业务
worker 在 `processor/query_processor/**` 与对应 tests 实现，并更新
`tests/processor/query_processor/test_dialogue_v2.py:182-185` 旧单选澄清断言。
