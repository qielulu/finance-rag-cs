# Worker L 报告 · Q013 只读根因诊断 + 高延迟/低上下文初步定位

## 0. 结论摘要

- **P2-Q013 根因已用代码 + 离线复现 + Langfuse trace 三方确认**：不是 `a_intent` 意图/槽位模型
  丢失比较语义，而是 `service.stream_answer` 在进入 LangGraph 之前先调用确定性的
  `dialogue.prepare_turn`；`resolve_products` 对显式命中 ≥2 只目录基金只返回
  `ambiguous_product`，`prepare_turn` 不区分「明确比较」与「未指定单产品」，直接生成
  「您提到了多只基金，请问本次想查询哪一只？」并在 `shortcut=True` 分支早退。Q013 因此
  从未调用意图/改写/检索/精排/判定/生成，0 引用、`latency_ms=0`；下游
  `c_retrieve`/`d_rerank` 与 `query_normalization` 实际已具备多产品支持但不可达。
- **最小修复方向**：在 `dialogue.py` 的多产品分支前增加「显式多产品客观比较」判定，命中时
  不早退、保留问题原文进入正常链路，并正确记录 `queried_funds`/避免单产品槽覆盖；缺产品、
  持仓多选、份额歧义等既有澄清保持不变。已附 CR 提案
  `docs/change-requests/worker-l-q13-diagnosis.md`（多产品客观对比 vs 单选澄清边界）。
- **高延迟**：抽样 8 条已有 Langfuse trace（仅 Q001/Q006/Q007/Q009/Q010/Q011/Q012/Q013，
  非批量导出）显示 top 4 题耗时主因是**生成（Q007 29.95s/69%、Q012 25.64s/75%）**、
  **evidence_judge（Q009 14.14s/40%）**、**intent/rewrite 每次各约 2–6s 的串行 LLM 调用**。
  Q001 的 rewrite span 15.42s 主要来自 `_prefetch_embedding` 在 rewrite 线程等待期间同步加载
  本地 BGE-M3 冷启动，而非改写 LLM 本身。Milvus/embedding/rerank 合计 <5%（top 题 0.7–4.7%）。
- **低上下文指标**：首要怀疑是**评估输入口径**而非业务检索失败——
  `collect_predictions.py:33-44,134` 把 `retrieved_contexts` 取自 `citations[].snippet`，
  而 `compliance.make_snippet` 固定截断 **200 字符**（`compliance.py:363-368,413-437`），
  且只含被回答引用的 chunk，不含未引用 top-5 或 chunk 全文；RAGAS Context Precision/Recall
  正是在这些 ≤201 字符片段上计算（`run_ragas.py:98-125,180-196`）。Q009（Recall 0.1 = 10 只
  重仓股仅首只在前 200 字符内）、Q010、Q006、Q007、Q011、Q012 的低分均可由「片段截断 /
  仅引用 chunk / 元数据不入 context / 个别生成截断」高度解释。partial 分数不作最终门槛。

只读声明：本轮未改业务/评估/契约/配置/测试/数据库/服务，未重启 8001/8002，未运行 RAGAS、
未调用真实 LLM（离线复现均命中规则早退）；只读访问现有 Langfuse trace 8 条与 `.env` 配置
（不打印密钥）。本轮仅新增本报告与一份 CR 文档。

---

## 1. P2-Q013 只读根因

### 1.1 基线现象（`baseline-v22-20261222`）

- 题面：`易方达纯债债券A和易方达增强回报债券A的管理费与风险等级有什么区别？`
- 实际回答：`您提到了多只基金，请问本次想查询哪一只？可选：易方达纯债债券A（110037）、
  易方达增强回报债券A（110017）。`（末尾附标准免责声明）
- 字段：`intent=product_qa`、`answer_source=kb`、`refused=false`、`refusal_type=null`、
  `citations=[]`、`retrieved_contexts=[]`、`latency_ms=0`、`client_wall_ms=38`、
  trace 前缀 `27971c7f`。
- Langfuse trace `27971c7f...`：只有 1 个 root `chat-answer` span（start=end），
  metadata 含 `rewrite_skipped=true`、`rewrite_reason=fallback`、`citations_count=0`；
  无 `intent`/`rewrite`/`embedding`/`milvus_search`/`rerank`/`evidence_judge`/`generation`
  任何子 span，直接印证规则澄清早退。

### 1.2 调用链证据（file:line）

| 顺序 | 位置 | 行为与问题 |
|---|---|---|
| 1 | `processor/query_processor/service.py:540-545` | `stream_answer` 在返回迭代器前先调用 `dialogue.prepare_turn`；**确定性的澄清判断发生在意图 LLM 之前**。 |
| 2 | `processor/query_processor/dialogue.py:378-427` | `resolve_products` 最长别名优先匹配；命中两只目录基金时 `len(products) > 1` → 返回 `ProductResolution("ambiguous_product", products, explicit=True)`（412-413）。函数只返回「多产品」，**没有任何比较语义字段或判断**。 |
| 3 | `processor/query_processor/dialogue.py:864-886` | `prepare_turn` 对 `resolution.kind == "ambiguous_product"` **无条件**构造「您提到了多只基金，请问本次想查询哪一只？可选：…」（871），写入 `pending_clarification`（872-877），`base.shortcut=True`（881），`shortcut_state` 为 `_clarification_shortcut("ambiguous_product", ..., intent="product_qa", answer_source="kb")`（882-884，定义见 582-600），然后 `return base`（886）。 |
| 4 | `processor/query_processor/dialogue.py:865-869` | `aspect_slots` 虽提取了 `fee_type=管理费` 等，但只存入 `pending_clarification.slots`，**没有写入 `state["slots"]`**；因此本轮返回 `slots={}`，且 `resolved_funds=[]`、`queried_funds=[]`。 |
| 5 | `processor/query_processor/service.py:328-402` | `_stream_impl` 命中 `prepared.shortcut` 后直接构造 `merged`、`_build_result`、`trace.set_metadata(rewrite_skipped=True...)`、发 `meta → delta → done` 并 `return`，**永远不会调用 `run_graph`**。`latency_ms` 在 `_build_result`（service.py:157）计算，规则早退仅几毫秒，基线记录为 0。 |
| 6 | `processor/query_processor/compliance.py` / `service.py:134-142,156` | 回答末尾免责声明由 `_finalize_answer_text` 追加；`_clarification_shortcut` 的 `model="rule"`、`citations=[]`、`answer_source="kb"` 与基线字段一致。 |
| 7 | `processor/query_processor/graph.py:46-63,95-150` | 即使进入图，`route_after_intent` 也只在 `a_intent.run` 后路由；Q013 从未到达 `intent` 节点。 |

补充：`a_intent.py:59-123` 与 `prompts/intent_prompt.py:11,21` 明确把「事实对比」归入
`product_qa` 并要求规范化保留「比较条件」；`prompts/rewrite_prompt.py:13` 与
`query_normalization.py:162-190` 也保留比较条件并要求改写前后目录产品代码集合一致。
因此**比较语义并非在意图/槽位阶段丢失——意图与槽位阶段根本没有执行**；问题出在
`prepare_turn` 的多产品澄清策略粒度过粗：把「显式点名两产品并比较」与「未指定单产品」等同处理。

下游其实已为多产品准备：
- `c_retrieve.py:149-199` `match_products` 保留全部命中产品（含份额简称别名），
  `653-673` 多产品执行 `product_name in [...]` 主召回 + 逐产品召回 + 逐产品扩展召回；
  已有测试 `tests/processor/query_processor/test_rw005_recall.py:132-137,296-353` 直接使用
  Q013 原题验证两产品都命中、过滤表达式为 `product_name in [...]`。
- `d_rerank.py:106-149,163-169` 多产品分池精排 + round-robin 合并；测试见
  `test_rw005_recall.py:435-488`（也直接使用 Q013 原题）。
- `c_retrieve.py:248-264` 会为 Q013 生成 2 个扩展短语与 `aspect_keywords=["管理费","风险等级"]`
  （测试 `test_rw005_recall.py:166-174`）。
- 集成测试 `tests/processor/query_processor/test_integration_pipeline.py:483-515` 的
  RW005 Q13 已期望回答包含两产品引用与 `0.30`/`0.65`/`R2`/`R3`；该文件带
  `pytestmark = pytest.mark.integration`（第 29 行），默认 `-m "not integration"` 不运行，
  因此该期望与 v2.0 对话澄清早退的冲突未被离线门禁暴露（静态发现；本轮按边界未运行集成测试）。

### 1.3 离线复现（无真实 LLM / 无服务调用）

复现 1（纯函数，最小）：

```powershell
# 使用主仓库已安装 venv 的 python（不复制 .env，不输出密钥）；在 worker-l worktree 下
$env:PYTHONPATH='.'
& 'D:/2_study/ai全能开发/step4/finance-rag-cs/.venv/Scripts/python.exe' -c @"
from processor.query_processor import dialogue
q='易方达纯债债券A和易方达增强回报债券A的管理费与风险等级有什么区别？'
r=dialogue.resolve_products(q)
print(r.kind, [(p.fund_code, p.short_name) for p in r.products], r.explicit)
p=dialogue.prepare_turn(q)
print(p.shortcut, p.shortcut_state['answer'].splitlines()[0])
print(p.dialogue_state['slots'], p.queried_funds)
print(p.dialogue_state['pending_clarification']['kind'])
"@
```

脱敏输出摘要（2026-12-22 本机实际运行）：

```
ambiguous_product [('110037', '易方达纯债债券A'), ('110017', '易方达增强回报债券A')] True
True 您提到了多只基金，请问本次想查询哪一只？可选：易方达纯债债券A（110037）、易方达增强回报债券A（110017）。
{} []
ambiguous_product
```

复现 2（服务层 `stream_answer`，使用无效占位 Langfuse 配置避免上报；仅命中规则早退）：

```
event_types=['meta','delta','done']
intent=product_qa answer_source=kb refused=False refusal_type=None
citations=0 latency_ms=<毫秒级> model=rule
pending_kind=ambiguous_product queried_funds=[]
```

同一离线脚本同时确认保留行为：
- 「管理费是多少？」→ `missing_product` 澄清；
- `selected_products=['005827','110006']` +「我的基金风险等级是什么？」→ `ambiguous_product`
  澄清（多只持仓单选）；
- 「易方达货币A和易方达蓝筹精选混合A哪个管理费低？」→ 当前也落入 `ambiguous_product`
  单选澄清（这是既有测试期望，见 §2.3，需按新边界裁决）。

本轮还只读运行了相关离线测试（未改测试，`-p no:cacheprovider`）：

```powershell
PYTHONPATH=. "D:/2_study/ai全能开发/step4/finance-rag-cs/.venv/Scripts/python.exe" `
  -m pytest -p no:cacheprovider -q `
  tests/processor/query_processor/test_dialogue_v2.py `
  tests/processor/query_processor/test_rw005_recall.py `
  tests/processor/query_processor/test_filters.py `
  tests/processor/query_processor/test_retrieve.py `
  tests/processor/query_processor/test_rerank.py
# -> 81 passed
```

---

## 2. 最小修复建议（不直接改代码）

### 2.1 建议修改点与判断条件

1. **`processor/query_processor/dialogue.py`（核心，最小单点）**
   - 新增纯函数（如 `_is_explicit_comparison(text: str) -> bool`），词表建议取明确比较/并列语义：
     `区别/不同/差异/对比/比较/相比/分别/各自/哪个/哪一个/哪种/更/高低/一样吗/是否相同/优劣/vs/versus`
     等；避免仅凭「和/与」判定（单独连词不足以表达比较）。
   - 在 `prepare_turn` 的 `if resolution.kind == "ambiguous_product":`（864 行）**之前**加边界：
     仅当 `resolution.explicit` 且 `len(resolution.products) >= 2` 且问题文本命中显式比较语义
     时，不走澄清早退；保留 `base.shortcut=False`；`base.graph_question = question`（完整保留
     两个产品名与比较条件）；清空 `pending_clarification`（若是恢复轮）；不写入单产品
     `fund_code`/`product_name` 槽，只把 `extract_non_product_slots(question)`（如
     `fee_type=管理费`）并入非产品槽。
   - 多产品对比轮设置 `base.resolved_funds = list(resolution.products)`、
     `base.queried_funds = [_fund_record(p) for p in resolution.products]`，保证
     `AnswerResult.queried_funds` 按首次出现列出两只基金（符合契约 v2.0「本轮解析并实际指向的
     具体目录基金」口径）。
   - `finalize_turn`（1159-1174 行）目前只对 `resolved.kind == "ok"` 更新单产品
     slots/last_products；需确保对比轮不被意图 LLM 返回的单一 `fund_code/product_name` 覆盖
     或裁剪（`merge_intent_slots` 1243-1245 行会把合法 `fund_code` 写入单产品槽，建议在显式
     对比轮跳过单一产品槽覆盖，或明确记录多产品上下文）。最小实现可先用 `prepared.resolved_funds`
     支撑 `queried_funds`，并把「多产品 follow-up 槽位」列为后续单列事项。
2. **`processor/query_processor/nodes/b_rewrite.py` / `query_normalization.py`**
   - 无需改逻辑即可工作：`validate_rewritten_query` 用 `catalog_codes` 比对改写前后目录产品集合，
     丢失任一产品或比较条件的改写会被拒绝并回退 `normalized_question`；`complete_from_slots`
     在对比轮无单产品 `fund_code` 时不会误加单产品前缀。
   - 建议 P1 worker 补测试而不是改 prompt 语义；可评估 `REWRITE_SYSTEM_PROMPT` 已含
     「保留…比较条件」（`rewrite_prompt.py:13`）是否足够。
3. **`c_retrieve.py` / `d_rerank.py`**
   - 复用既有 `match_products` 多产品路径（653-673 行）与分产品 round-robin 精排
     （106-149 行），**不需要修改核心检索/精排逻辑**。注意 Q013 这类带份额简称别名的多产品
     问题会触发 `via_alias=True` → `soft_filter_merged_unfiltered`（多一次无过滤补充召回），
     属于既有 RW-005 设计，不是错误；P3 性能阶段可再评估搜索次数。
4. **`e_judge.py` / `f_generate.py` / `answer_prompt.py`**
   - 现有判定与生成提示词按参考资料作答，多产品 top-5 若同时包含两产品费用/风险条款，
     无需硬编码；P1 验收必须验证回答同时覆盖两产品且引用来自两产品对应文档，禁止通过放宽
     证据判定或删比较条件过关。
5. **不要做的改动**：不要修改 `resolve_products` 对多产品返回 `ambiguous_product` 的既有
   行为（`test_dialogue_v2.py:60-75` 锁定）；不要在业务代码硬编码 Q013 答案；不要放宽拒答或
   让无引用回答通过；不要删除/重算 `retrieved_contexts` 口径来掩盖问题。

### 2.2 需保留的既有澄清用例与新增测试矩阵

保留（现有离线测试均通过，P1 不得回归）：
- `test_dialogue_v2.py:168-185` 缺产品（「管理费是多少？」/「这个基金的管理费是多少？」）澄清；
- `test_dialogue_v2.py:132-142` 多只持仓 `selected_products` 无比较语义时仍单选澄清；
- `test_dialogue_v2.py:224-237` 份额歧义 `C类` → `ambiguous_share_class`，回复 `A类` 恢复；
- `test_dialogue_v2.py:188-221` 澄清恢复继承费用/日期槽，`test_dialogue_v2.py:241-278` 天气澄清；
- `test_dialogue_v2.py:335-348` 澄清轮不转 `no_evidence`；
- `test_guest_policy.py:124` guest 天气澄清门控。

需按新边界更新的既有用例（回归风险点）：
- `test_dialogue_v2.py:182-185` 把「易方达货币A和易方达蓝筹精选混合A哪个管理费低？」期望为
  `ambiguous_product` 澄清；该题含明确比较词「哪个…低」，按 CR 边界应回答两款并列信息。
  这是**有意的口径变更**，需 Supervisor 裁决 CR 后在 P1 更新断言。
- `test_rw005_recall.py:60-75` 仅断言 `resolve_products` 返回 `ambiguous_product`，若保留
  `resolve_products` 语义则无需改动。
- `test_integration_pipeline.py:483-515` RW005 Q13 期望与新边界一致（默认离线门禁不运行）。

建议新增测试矩阵（P1 worker，离线 mock/Fake env 优先 + 集成至少 Q013）：

| 输入/场景 | 期望 |
|---|---|
| Q013「易方达纯债债券A和易方达增强回报债券A的管理费与风险等级有什么区别？」 | `prepare_turn.shortcut=False`、`pending_clarification=None`、`graph_question` 保留两产品；正常链路后 `citations>0`、引用覆盖两产品文档、回答含 `0.30%`/`0.65%`/`R2`/`R3`、`answer_source=kb`、`refused=false`、`queried_funds` 两代码 |
| 「易方达货币A和易方达蓝筹精选混合A哪个管理费低？」 | 显式比较 → 正常回答并比较两款（更新旧断言） |
| 「易方达纯债债券A和易方达增强回报债券A的区别？」 | 显式比较（无具体方面）→ 应回答或按最终 CR 明确边界；默认正常回答并列概述 |
| 「易方达纯债债券A和易方达增强回报债券A」无比较词无属性 | 仍 `ambiguous_product` 澄清（保留单选行为） |
| 多只持仓「我的基金风险等级是什么？」 | 仍 `ambiguous_product` 澄清 |
| 缺产品 / 代词「这只基金」/ 份额 `C类` | 原澄清/恢复行为不变 |
| 单产品 vs 未知非目录基金比较 | 不编造、不静默丢失比较语义；建议澄清或谨慎降级（测试锁定） |
| 改写丢失两产品之一 / 丢失「区别」 | `validate_rewritten_query` 拒绝并回退 `normalized_question` |
| guest 发送 Q013 | guest product_qa 正常回答（不触发 login_required） |
| 多产品对比后追问「那风险等级呢」 | 明确当前行为（可能仍澄清）；若要求延续比较，单列为后续增强，不阻塞 P1 |

### 2.3 回归风险与契约/口径影响

- 最大风险是「多产品澄清」与「客观对比」的边界过宽/过窄：过宽会把真正需要单选澄清的多产品
  问题放行（可能召回混合、回答含糊）；过窄则 Q013 仍命中早退。建议用明确比较词表 +
  显式目录多产品命中，不把单纯「和/与」或持仓多选视为比较。
- 若 `slots`/`last_products` 处理不当，可能在对比轮留下上一轮单产品槽或只记录一只产品，
  影响 `queried_funds`、trace metadata 与后续轮次；P1 需测试上一轮单产品 → 下一轮多产品对比
  的槽位清理。
- 现有契约 v2.0 只写「多产品…均可反问」，未说明显式对比例外；本轮已写 CR 提案
  `docs/change-requests/worker-l-q13-diagnosis.md`，需 Supervisor 裁决后同步
  `contracts/api.md` §2.2 / `contracts/data-model.md` §1.6（不改结构/枚举/API/SSE）。

---

## 3. 高延迟初步定位（只读，仅方向）

### 3.1 证据与范围

只读查看已有 Langfuse trace 8 条（Q001/Q006/Q007/Q009/Q010/Q011/Q012/Q013），按 trace
前缀脱敏；无批量导出。top 4 题均有 9 个子 span（intent/rewrite/embedding/milvus_search/
fetch_chunks/rerank/evidence_judge/generation/compliance），Q013 仅 root。耗时取各 span
start/end 差值（ms），占比分母为 predictions 的 `latency_ms`。未记录的间隙为 span 间开销/采样
误差。冷启动 BGE 加载耗时来自 trace 时间线推断（服务日志未随本轮只读范围采集），标注为推断。

### 3.2 top 4 耗时拆解

| 题号（trace 前缀） | latency_ms | intent | rewrite | 检索合计（embedding+milvus+fetch+rerank） | evidence_judge | generation | 主要瓶颈 |
|---|---:|---:|---:|---:|---:|---:|---|
| P2-Q007（`46ce34a7`） | 43438 | 5999 (13.8%) | 2012 (4.6%) 超时回退 | 322 (0.7%) | 5139 (11.8%) | **29954 (69.0%)** | 生成 |
| P2-Q009（`0d8b418c`） | 35056 | 6197 (17.7%) | 2014 (5.7%) 超时回退 | 282 (0.8%) | **14144 (40.3%)** | 12409 (35.4%) | judge + 生成 |
| P2-Q012（`1ec064f5`） | 34207 | 2220 (6.5%) | 2015 (5.9%) 超时回退 | 353 (1.0%) | 3971 (11.6%) | **25635 (74.9%)** | 生成 |
| P2-Q001（`b06d2438`） | 27394 | 2992 (10.9%) | **15422 (56.3%)**（含 BGE 冷加载预取） | 1263 (4.6%) | 4144 (15.1%) | 3220 (11.8%) | 冷启动预取 |

补充 span 细节：
- **Q007**：rewrite `timed_out=true, fallback=true, reason=fallback`，耗时 2012ms；
  intent 5.999s；judge 5.139s；generation 29.953s，输出 847 字符/186 deltas，引用 3 chunks
  （含重复费用表片段）；compliance 后 880 字符。检索 `search_count=3`、`recall_count=43`、
  rerank 236ms，`warnings=["rewrite_fallback","soft_filter_merged_unfiltered"]`。
- **Q009**：intent 6.197s；rewrite 2014ms 超时回退；judge 14.144s（`sufficient=true`，
  fail_open=false，5 chunks 输入）；generation 12.407s，402 字符/81 deltas，引用 1 chunk；
  rerank 257ms；`normalization_fallback` warning 同时存在。
- **Q012**：intent 2.220s；rewrite 2015ms 超时回退；judge 3.971s；generation 25.633s，
  1561 字符/252 deltas，answer 在 900 token 上限处截断（见 §4）；rerank 267ms。
- **Q001**（采集首题，08:36:19 起）：rewrite span 15422ms 但 `timed_out=false`、
  `fallback=true`、`reason=fallback`，`prefetch_used_candidate` 为规范化问题；随后
  `embedding` span 仅 1ms（复用预取），milvus 724ms，intent 2.992s，judge 4.144s，
  generation 3.218s（73 字符/18 deltas）。推断：`b_rewrite.py:103-146` 在 worker 启动后
  `join(0.05s)`，随后同步执行 `_prefetch_embedding`（`b_rewrite.py:91-100,137-138,177`），
  首次调用触发本地 BGE-M3 模型冷加载（`utils/embedding_utils.py` 懒加载），阻塞约 13–15s，
  超过 2s 截止时间后才检查 worker；LLM 已在期间超时返回并记为 `fallback=true`。后续题
  embedding 仅 0–25ms，与冷/热态差异一致。

### 3.3 可优化面（只给方向，不在 P0 改性能）

1. **生成（最大项）**：top 4 中 Q007/Q012 生成占 69–75%，且 Q007/Q012 输出较长（847/1561
   字符，186/252 deltas）。方向：检查 `answer_prompt` 5 chunks × 2000 字符上下文是否过长/
   重复（`f_generate.py:106`、`answer_prompt.py:46-57`），评估减少重复 chunk、
   精简引用表、控制 `MAX_ANSWER_TOKENS=900`（`f_generate.py:38`）但不得牺牲完整性；
   记录 provider 首 token/每 token 分布以区分模型波动。
2. **evidence_judge（Q009 14.1s、Q010 10.8s 异常高）**：`e_judge.py:24,29` 将 5 chunks 各截
   1200 字符交给 `chat_json`（`utils/llm_utils.py:88-112`，默认 timeout=20s，无重试）；
   方向：缩短 judge 输入、按问题聚焦片段、或评估更轻量 prompt/模型；需先确认是否外部 API
   波动（同批 Q012 judge 仅 3.97s、Q001 4.14s，跨度 4–14s，**外部服务波动未验证**）。
3. **intent / rewrite 串行 LLM**：每个可回答问题固定先 intent（2–6s）再 rewrite（2s 超时
   回退）。top 4 中 rewrite 几乎全部超时回退（2012–2015ms），说明该模型/网络下 2s 内常
   无法完成，2s 被稳定消耗却无改写收益。方向（P3 且需评估契约 v2.1「强制重写」约束）：
   优化 rewrite prompt/输出上限、确认 light model 延迟分布、评估更快模型或合理超时；不能
   静默删除强制重写语义。
4. **冷启动**：Q001 rewrite span 的 BGE 预取阻塞暴露冷启动未预热问题。方向：服务启动时
   预热 BGE-M3 / 将预取移出截止路径（但 `b_rewrite.py` 的 2s 截止逻辑需保持不阻塞超时）；
   冷/热态应分开统计（首题 vs 后续），否则 P95 被偶发冷启动放大。
5. **检索/embedding/rerank 不是 top 题瓶颈**：合计 0.7–4.7%（top 题）；Q001 milvus 724ms
   亦非主因。多产品修复后 Q013 路径检索次数会增多（Q013 类多产品预计主召回+逐产品+扩展+
   补充多次），P1 验收需观察延迟，但不在 P0 优化。
6. **未验证项**：DashScope/外部 API 抖动、co-tenancy（同机其他服务/Worker K 评估并发）、
   服务进程是否长期运行导致 GPU 状态变化等均未在 trace 中记录；以上方向需 P3 采集连续
   trace 复测后再立项。

---

## 4. 低上下文指标初步定位（partial 线索，不作最终门槛）

### 4.1 首先确认评估输入口径（强证据，影响全部 CP/CR）

1. `eval/phase2/exam25/collect_predictions.py:33-44,128-143`：`retrieved_contexts` 由
   `contexts_from_citations(citations)` 生成，只取响应 `assistant_message.citations[]` 中
   `source == "kb"` 的 `snippet` 字符串；**不是**检索 top-5 chunks 的全文，也未包含未被回答
   引用（`[n]`）的 top chunks。
2. `processor/query_processor/compliance.py:363-368` `make_snippet(text, limit=200)`：
   空白压缩后截断为 **200 字符 + `…`**；`_kb_citation`（413-437）用它生成 citation snippet；
   `build_citations`（466-479）只为答案实际引用的索引生成 citation。
3. `eval/phase2/run_ragas.py:98-125,180-196` 直接把上述列表作为 RAGAS `retrieved_contexts`，
   Context Precision/Recall 评分输入即这些 ≤201 字符片段（参考文本是 dataset
   `reference_contexts.excerpt` 拼接）。
4. 实测 `predictions.jsonl` 中所有候选题 `retrieved_contexts` 长度均为 201 或更短（如 Q006
   2 条各 201、Q007 201/201/135、Q009 1 条 201、Q010 1 条 201），与代码完全一致。

**结论**：Context Precision/Recall 的低分至少有很强的「测量口径」成分——当答案事实位于
chunk 前 200 字符之后、或仅靠未引用 top chunk/元数据（如 risk_level）支撑时，RAGAS 看到的
context 缺少该事实，LLM 裁判会把该 context 判为不相关/不完整，导致 Precision 0、Recall 偏低。
同时生成阶段实际拿到的是完整 top-5 chunk（生成答案含片段之外的精确数字可证），
因此低 Context 分不等于业务检索完全失败。**验证方式**：P0/Worker K 在完整 20 题卷中建议同时
记录 top-5 chunk 全文（或其长度/文本哈希）与完整引用 chunk 文本用于对照；不要覆盖旧基线；
在确认前不据 partial CP/CR 调整检索阈值或分块。

### 4.2 逐题归因假设（含对照证据）

| 题号 | CP / CR | 引用/上下文与 snippet 证据 | 最可能原因（假设） | 建议验证方式 |
|---|---|---|---|---|
| **P2-Q009** | 0.0 / 0.1 | 1 条 context（chunk `...:0017`，201 字符）为 `## 5.2.1 …境内股票投资组合` + 表头 + 首行「1 贵州茅台」；reference 要求 10 只重仓股；答案完整列出 10 只及占比 | **截图截断 + 仅引用 1 chunk 主导**：Recall 0.1 与「10 只只露出 1 只」一致；完整 chunk 必含其余 9 只（答案含精确占比）。次因：`section_path`/标题为「5.2.1 行业分类」但表头列是「股票代码/股票名称/…/占净值比例」，与 5.3.1 前十名表特征不符（疑似解析/分块章节归属漂移）；rerank top5 还含产品目录/其他 ETF 补充命中（soft filter 补充） | 读该 chunk 全文确认 10 行与 `section_path`；核对入库 Markdown 是否有 5.3.1 标题；以 top-5 全文重算 CP/CR 对照 |
| **P2-Q006** | 0.0 / 0.143 | 2 条 context 各 201 字符：chunk `cf66...:0002` §1 重要提示（基金简称/代码，未见 R3 文字）；chunk 概要 `...:0002` 投资目标 + 投资范围开头（未见 80%/20%/5% 比例）；答案含 R3 与三档比例 | **截断 + 元数据不入 context**：R3 出现在 citation 元数据 `risk_level=R3` 与完整 chunk，未在 201 字符 snippet；投资范围/比例在 200 字符后。Recall 0.143（约 1/7）与仅露出少量片段一致 | 读两个完整 chunk，确认 R3 在正文还是仅 metadata；对「risk_level 元数据是否应纳入评估 context」在 P0 卷中明确口径 |
| **P2-Q010** | 0.0 / 0.25 | 1 条 context（chunk `...:0006`，201 字符）为 `## 3.1 主要财务指标` 表头 + 份额类列 + 「1.本…」；三个净值数字均未在前 200 字符；答案完整给出 A/C/Y 三个精确净值 | **截断主导**：关键数字在 200 字符后；该题仅 1 条 context（只引用了 [1]），其余 top-5 未进入评估 context。次因：rerank top5 第 4/5 条为无过滤补充召回的其他产品（纯债/增强回报，`soft_filter_merged_unfiltered`，因份额别名触发） | 读 `...:0006` 全文确认三数字位置；评估 top-5 中其他产品补充 hit 是否需降低优先级；以全 chunk 对照 |
| **P2-Q007** | 0.0 / 0.5 | 3 条 context：概要费用表 201 字符（仅露出申购费前几行）、招募说明书申购费率表 201 字符、费用承担说明 135 字符；赎回费各档未出现在 snippet；答案含完整申购/赎回档位（引自完整 chunk [1]） | **截断主导**：Recall 0.5 与「申购部分可见、赎回部分不可见」一致；Precision 0 可能因裁判在截断片段下认为未回答「申购费**和**赎回费规则」。次因：答案「0天为1.50%」表述与 ground truth「0天<N≤6天」略不一致（生成细节，不影响 context 归因） | 读概要 chunk 全文核对赎回表位置；P0 新卷改为全 chunk 或补充赎回段落 |
| **P2-Q011** | 1.0 / 0.5 | 5 条 context 各 201/201/201/91/201 字符：季度报告 §1（代码 513050）、概要产品概况（代码）、概要投资策略（范围开头）、招募说明书上市信息、招募说明书重要提示；风险 R5 在 citation 元数据 `risk_level=R5` 但 snippet 未见；90%/80% 比例未必在前 200 字符；答案含代码、R5、范围与比例 | **截断 + 元数据不入 context**：代码与部分范围可见支撑 Precision 1.0；R5/比例缺失致 Recall 0.5。另含 2 条与风险/范围关系弱的上下文（上市信息/重要提示）稀释 precision 但本项未降分 | 读 5 个完整 chunk 核对 R5/比例位置；确认 P0 是否将 metadata risk_level 注入 context 文本 |
| **P2-Q012** | 1.0 / 0.5 | 4 条 cited context（201/201/201/201）覆盖原则、开放日、清算交收、对价费用；答案提到原则/开放日/对价等，未见最小 100 万份/受理当日确认；答案在「可卖出、可赎回及账户要求…清算交收完成」处中断，`answer_chars=1561`、`MAX_ANSWER_TOKENS=900`、`delta_count=252` | **三因叠加假设**：① cited-only + 200 字符截断；② 第 5 top chunk（rerank 返回 5 条、回答仅引用 4 条）或后续章节含最小申赎单位，未入 context/未被引用；③ 生成在 900 token 上限截断，末尾内容丢失（`f_generate.py:38,122-127`），影响答案完整性与 recall 对应的答案侧 | 看 trace rerank 第 5 个 chunk id 与全文、验证 100 万份所在 chunk 是否召回/cited；检查生成 completion token 是否达 max_tokens=900；P2 阶段再决定调 prompt 还是分段生成 |

共同结论：上述 6 题的低 Context 指标均**不能用 partial 分数直接推断检索失败**；先修正/明确
评估 contexts 口径（全 chunk、top-5、是否含元数据），再在完整 20 题评分后复核。业务侧可独立
验证的次因：
- 别名/份额过滤触发 `soft_filter_merged_unfiltered` 时，无过滤补充命中的其他产品 chunk 会
  进入 rerank top-5（Q010 第 4/5 条、Q009 第 4/5 条），在完整 top-5 口径下可能拉低 Context
  Precision；`SOFT_SUPPLEMENT_PENALTY=0.15`（`d_rerank.py:34`）与 hard filter 优先策略可复核，
  但不在本轮调参。
- 多产品对比（Q013）修复后其 context 会有两产品 chunk；评估时同样受 200 字符 snippet 截断
  影响，需前置关注 P0 卷 contexts 采集方式。
- Q009 `section_path` 与表格类型不一致，建议仅做只读核对后再决定是否改分块/解析（不属本轮）。

---

## 5. 未验证项、数据局限与遗留

- **未验证**：
  - 未直接读取 Mongo chunks 全文（遵守任务允许的只读资料边界，仅依据 predictions、dataset
    与 trace 推断；Q009/Q010/Q006/Q007/Q011/Q012 完整 chunk 内容未逐字核对）。
  - 未运行 RAGAS、未重算任何指标；未查看 RAGAS judge 单条裁决明细（报告只存指标与错误）。
  - 未运行旧 25+25/集成测试/RW005 集成用例（仅静态确认 `pytestmark=integration` 默认不跑）；
    因此 `test_integration_pipeline.py` Q13 在当前 main 是否失败未实测（按代码静态应命中澄清）。
  - 高延迟的外部 API 波动、GPU 冷加载具体耗时、同机并发影响未实测；Q001 BGE 冷加载是
    基于 span 时间线与 `b_rewrite.py` 代码的强推断。
  - Q013 修复后的实际 token/引用/答案内容未验证（本轮只读不改业务）；意图 LLM 对 Q013 的
    规范化/槽位输出未真实调用。
- **数据局限**：baseline 的 Faithfulness/AnswerCorrectness 各有 7 条裁判缺项，partial 均值
  不代表最终质量；本轮未将其当门槛。predictions 中 `retrieved_contexts` 被 200 字符截断且
  仅含引用，不能代表生成时完整上下文。
- **遗留**：P1 修复后需用新 run-id（如纯 RAG 20 题卷）复测 Q013 与完整指标；若裁决要求多产品
  对比后续追问（如「那风险等级呢」）继续对比上下文，需要另行设计了多产品槽位/状态口径
  （可能涉及 `dialogue_state` 扩展，需独立 CR），不在最小修复范围。

---

## 6. 只读声明、所有权 diff 与提交

- 本轮未修改任何业务代码、评估数据/脚本/报告、契约、配置、数据库、服务、测试或旧 A–K
  工作树/分支；未重启/启动服务；未写 Mongo/Milvus/MinIO；未运行导入/重导/reset；
  未运行真实 LLM/RAGAS；未调用大量外部请求（Langfuse 只读查询 8 条已有 trace，不导出）。
- 仅新增/修改允许路径：
  - `docs/reports/worker-l-q13-diagnosis.md`（本报告）
  - `docs/change-requests/worker-l-q13-diagnosis.md`（CR 提案，待裁决）
- 验收：`git diff --name-only main...HEAD` 仅含上述两份文档；报告无密钥/密码/cookie/
  account_id/原始用户标识/敏感 trace 输入（trace 仅写 8 位前缀与 span 耗时/计数）。
- 下一阶段建议：
  1. Supervisor 裁决 CR-L-Q013-COMPARE-01（多产品客观对比 vs 单选澄清边界）。
  2. P1 独立业务 worker 按本报告 §2 最小修复并补测试；验收 Q013 两产品并列答案 + 引用，
     缺产品/持仓多选/份额歧义/澄清恢复不回归；更新 `test_dialogue_v2.py:182-185` 断言。
  3. P0 Worker K 在完整 20 题卷中考虑同时保留 top-5/完整 chunk 上下文（或至少明确 contexts
     截断对 CP/CR 的影响），完整评分后再决定 P2 检索/分块/生成质量改动。
  4. P3 在质量门稳定后按 trace 证据优化生成、judge 输入/模型、rewrite 超时与 BGE 预热。
