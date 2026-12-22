# Rework 返工单 · query-processor（Worker B）

> 来源：Supervisor（`main`）　｜　提出日期：2026-12-22　｜　契约基线：v1.5.1

## RW-004 离线测试硬编码日期导致跨天失败（仅测试；业务代码正确）

- **现象**：`uv run pytest tests/processor/query_processor -m "not integration"` 在 2026-12-22 执行：`305 passed, 1 failed, 1 xpassed`（xpass = CR-B-1 已修复，`test_shared_ambiguous_district_should_clarify` 正常 XPASS，符合预期）。
  - 失败：`tests/processor/query_processor/test_observability.py::test_weather_tool_trace_span_and_metadata`：
    `assert wm["dates"] == ["2026-12-22"]` → 实际 `["2026-12-23"]`（该用例对「宝安区明天天气怎么样？」走真实 `utils.weather_utils`，明天随当天日期变化；用例写于 2026-12-21，硬编码了次日的日期）。
- **影响**：仅离线单测在跨天运行时失败；真实功能正常（2026-12-22 实测：宝安区明天 → `2026-12-23`；深圳未来三天 → `2026-12-23 至 2026-12-25`）。
- **期望**：
  1. 该断言改为**日期无关**：按 `utils.weather_utils.TZ`（Asia/Shanghai）动态计算「今天的次日」`(datetime.now(TZ).date()+timedelta(days=1)).isoformat()`，或在测试中冻结/注入时间（monkeypatch `weather_utils.datetime`/`TZ` 对应的 today）；不要在测试中硬编码 `2026-12-22`。
  2. 顺手排查 `tests/processor/query_processor/` 与其他硬编码 `2026-12-2x` 的用例：凡是对真实 `weather_utils.get_weather_answer` 求值的断言必须日期无关；仅对 mocked 样例（conftest fixture）的断言可保留固定日期。
  3. 不改业务代码逻辑。
- **验证**：`uv run pytest tests/processor/query_processor -m "not integration"` → 全绿（期望 `306 passed, 1 xpassed`，0 failed；xpassed 不视为失败）；在 `docs/reports/query-processor.md` 追加 `RW-004 RESOLVED: 改动文件 + 验证输出`；`git merge origin/main` 后提交并 push。
- **优先级**：低（仅测试稳定性；阻塞「离线全绿」声明）。
- **状态**：VERIFIED / CLOSED（2026-12-22 10:35；修复 `5c182ba` 合并 `45b5fe2`；全量离线 705 passed / 0 failed；见 `docs/reports/query-processor.md`「RW-004 RESOLVED」）。

## RW-005 R-3b 全量语料召回缺陷：6 道可答题被 `no_evidence` 误拒（业务代码修复）

- **提出日期**：2026-12-22　｜　**优先级**：P1（不阻断 8+8 功能冒烟；阻断 25 题全量回归与 RAGAS/评估优化）
- **现象（证据）**：2026-12-22 08:56–09:01 基线 25 题（真实服务 8002 + 当前 main，`eval/report.md`）中 6 道 `answerable` 全部 `refused=true` / `refusal_type=no_evidence` / `citations=0` / 未命中期望文档关键词：
  - Q01：易方达货币A的基金代码、管理费和托管费分别是多少？
  - Q05：易方达增强回报债券A的管理费和托管费分别是多少？
  - Q06：易方达安心回报债券型证券投资基金的风险等级和投资范围是什么？
  - Q07：易方达蓝筹精选混合A的申购费和赎回费规则是怎样的？
  - Q13：易方达纯债债券A和易方达增强回报债券A的管理费与风险等级有什么区别？
  - Q14：易方达基金智能客服目前收录了哪些产品，可以咨询哪些问题？
  结果：可答 14 题中 6 题误拒（`false_refusal_rate=42.9%`），`citation_coverage=57.1%`、`retrieval_hit_rate=57.1%`。
- **排查线索（以实际 root cause 为准，不要只按线索改）**：
  1. 优先查检索链路中的 **auto `product_name` 过滤**是否被份额简称误命中：问题里是「易方达货币A」「易方达蓝筹精选混合A」「易方达增强回报债券A」等**份额简称**，而周边文档 `product_name` 是**基金全称**（如「易方达货币市场基金」），可能导致自动过滤把概要/招募的费用表、风险等级 chunks 全部滤掉（重点查 Q01/Q05/Q06/Q07）。
  2. 若过滤无误，继续查 hybrid top30 是否召回到费用表/风险等级 chunk、RRF/rerank 截断、judge 是否判不足；Q13（两产品对比）与 Q14（产品目录/能问什么）可能另有触发路径（多实体/目录类问题）。
  3. 只改 `processor/query_processor/**`、`tests/processor/query_processor/**`、`docs/reports/query-processor.md`；**不改** `eval/`、`contracts/`、`utils/`（若根因在共享层或契约，另提 CR，不自行改）。
- **期望 / 验收**：
  1. 6 题在真实服务上带有效引用通过（`refused=false`、`citations` 非空、关键词命中、`answer_source="kb"`）；
  2. 全量 25 题 `false_refusal_rate ≤ 0.1`（当前 42.9%），`citation_coverage` / `retrieval_hit_rate` 恢复；
  3. `uv run pytest tests/processor/query_processor -m "not integration"` 全绿（含 RW-004 一起修复）；受影响的产品场景/集成用例（如可跑）通过；
  4. 在 `docs/reports/query-processor.md` 追加 `RW-005 RESOLVED: 根因 + 改动文件 + 验证输出`；`git merge origin/main` 后提交并 push。
- **冒烟口径**：冒烟核心 8 题包含 Q01/Q07/Q14，先保证这 3 题通过；Q05/Q06/Q13 由 S 在合并后用全量 25 题确认（`run_eval.py --suite full`，S2 落地后）。
- **备注**：与 D 的 RW-003 可并行（不同分支/不同模块）；D 修的是 query_server 后端透传/序列化，B 修的是检索召回，不要互相等待。
- **状态**：冒烟口径 VERIFIED（2026-12-22 10:35；修复 `f773078` + 离线测试 `5c182ba` 合并 `45b5fe2`；冒烟核心 Q01/Q07/Q14 带引用通过、0 误拒；Q05/Q06/Q13 与 25 题 `false_refusal_rate ≤ 0.1` 待 S6 全量复验；见 `docs/reports/query-processor.md`「RW-005 RESOLVED」）。

## O3 / O4 状态（Supervisor，2026-12-22 11:55）

- **O3 流式输出守卫早停（契约 v1.6 §3.5，方案 A）**：✅ **DONE / 已验证**。B 实现 `d105539` → cherry-pick `14798ba`（`stream_guard.consume_guarded` 先判后发、复用既有 `output_guard.inspect_output`、命中即停并关闭流；`f_generate` 早停终稿与 `g_compliance` 对齐并 `guard_aborted=True` 跳过 compliance；`i_general` 早停保留通用提醒与 `answer_source=general` 语义；`g_compliance`/`i_general` 事后守卫保留；不新增 SSE 事件/字段）。D 前端验证 `e65cb9b` → cherry-pick `0daad8b`（`docs/reports/query-server.md` §9：`done` 整条替换、无错误 toast、徽标规则不变，**零代码改动**）。离线 `test_o3_stream_guard.py` 17 项通过；全量离线 728 passed；8+8 冒烟 16/16 + 真实 SSE 冒烟通过。
- **O4 首轮意图识别 LLM 与 query embedding 并行**：✅ **DONE / 已验证**。B 实现 `767c9d7` → cherry-pick `dd09d12`（仅无历史且关键词预检未定性时并行预取 embedding；`c_retrieve` 复用并 `_EMBED_LOCK` 串行模型推理；不改契约/事件/字段/`utils/`）。离线 `test_o4_parallel_embedding.py` 6 项通过；mock 计时 500.8ms → 302.0ms（仅记录）；8+8 冒烟通过。
- 详见 `docs/reports/query-processor.md`「O4」「O3」章节与 `docs/reports/supervisor.md`「2026-12-22 11:40–11:55」。
