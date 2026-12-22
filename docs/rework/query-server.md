# Rework 返工单 · query-server（Worker D）

> 来源：Supervisor（`main`）　｜　提出日期：2026-12-22　｜　契约基线：v1.5.1
> **状态：✅ VERIFIED / CLOSED（2026-12-22；修复 `2614b41` 合并 `149479b`；`tests/web/query_server` 36 passed；8 工具/注入功能冒烟 8/8 + SSE `stage` / weather / web 引用 / `answer_source` / citations 落库与旧数据回退真实复验通过；详见 `docs/reports/query-server.md` §8 与 `docs/reports/supervisor.md`）**
> 原状态：OPEN（P0，2026-12-22）— 曾阻断 8+8 冒烟与 25+25 全量评测。
> **评测证据（旧后端，08:56–09:04）**：`eval/report.md` 基线 25 题 FAIL（answer_source 全 25 题 None、1 个请求错误）；`eval/tool_report.md` 2/25（仅 TI02/TI05 通过；TW01/TW02/TW06 返回「服务暂时不可用」；TS02/TS03/TS05 无 web 引用；25 题 answer_source 全 None）。根因即本单。
> 背景：D 的 v1.5 提交（`6629ad5` / `e309e91` / `d608293`，合并 `eca1acc`）只覆盖 `web/query_server/static/**` 与测试；报告 §4.6「v1.5 后端联调边界」已如实说明后端未改。但 B v1.5 合并（`1fef36a`）后，query_server 后端与契约 v1.5 的 Message/SSE/请求不兼容，真实 HTTP 链路出现 **503 崩溃** 与字段丢失，必须补齐（均属 Worker D 所有权路径；supervisor 不代改）。

## RW-003 query_server 后端补齐契约 v1.5（web_search / stage 转发 / answer_source / 多来源 citations）

### 复现与证据（main = `eca1acc` 合并后，真实服务 8002 + 真实 B 工作流 1fef36a）

1. **天气/网页引用导致 503**：`POST /api/chat {"question":"宝安区明天天气怎么样？","web_search":false}` → **HTTP 503** `{"detail":"服务暂时不可用，请稍后重试。"}`。
   - 服务端日志：`web/query_server/services/workflow_adapter.py:58 _convert_citation` → `score=float(_read(citation, "score", 0.0))` → `TypeError: float() argument must be a string or a real number, not 'NoneType'`。
   - 原因：B v1.5 的 `web`/`weather` Citation 为 `score=None`、`chunk_id=None`、`doc_id=None`（契约允许，非 KB 引用没有这些字段）；D 的 `CitationView` 仍强制 `float(score)` / `str(chunk_id)`。
2. **Message JSON 缺 `answer_source`**：同一服务对「朝阳区明天天气怎么样？」（clarify，无引用）与「你好，你是谁？」返回 200，但 `assistant_message` 字段无 `answer_source`（且无新 citation 字段）→ 前端只能回退显示「知识库回答」标签，天气/通用/网页回答的 `answer_source` 语义丢失；Mongo `messages` 未存 `answer_source`。
3. **`web_search` 未传递**：`web/query_server/schemas.py::ChatRequest` 为 `extra="ignore"` 且无 `web_search` 字段；`routes/chat.py` → `services/chat.py` → `workflow_adapter.answer_question/stream_answer` 均未接收/透传 `web_search`。真实 HTTP 开启联网（`web_search=true`）仍按 `false` 执行工作流，无法得到网页引用。
4. **`stage` 未转发**：`workflow_adapter._real_stream_answer` 仅处理 `meta/delta/done`（`stage` 被忽略）；`services/chat.py` SSE 生成器仅识别 `meta/delta/done`。真实 SSE 不出现 `retrieving/reranking/generating/web_search/weather`，页面只能一直显示「正在思考…」直到首个 delta。
5. **citations 新字段丢失**：`CitationView` / `_citation_dict` 只保留 kb 字段；`source/url/hostname/provider/score=None` 被丢弃或强制转换（web 卡片无法获得 url/hostname，weather 卡片无 provider）。

（前端静态侧已验证可消费上述字段：联网胶囊、`stageMessage`、`citation-card.js` web/weather 卡片、admin/user 徽标规则；缺的是后端收发与序列化。）

### 期望修改（均限 `web/query_server/**`、`tests/web/query_server/**`、报告）

1. **`schemas.py`**：`ChatRequest` 增加 `web_search: bool = False`（布尔严格或可强制转换；非法类型 422/400）。
2. **`routes/chat.py` + `services/chat.py`**：同步与流式路径将 `request.web_search` 传入 `workflow_adapter.answer_question/stream_answer(..., web_search=...)`（mock/real 均接收；mock 可忽略）。
3. **`services/workflow_adapter.py`**：
   - `AnswerResultView` 增加 `answer_source: str = "kb"`；`_convert_result` 读取 `_read(result, "answer_source", "kb")`（旧工作流对象无该属性时回退 `"kb"` 或按 `refused` 回退 `"refusal"`）。
   - `CitationView` 增加 `source: str = "kb"`、`url: str | None = None`、`hostname: str | None = None`、`provider: str | None = None`；`score: float | None = None`；`chunk_id/doc_id` 允许 `None`/空串。`_convert_citation` 兼容 `None`（`score` 为 None 不得 `float(None)`；`chunk_id` 为 None 不得变成 `"None"` 字符串）。
   - `_real_answer_question` / `_real_stream_answer` 增加 `web_search: bool = False` 并透传给真实工作流。
   - `_real_stream_answer` 增加 `elif event_type == "stage": yield {"type": "stage", "stage": ..., "message": ...}`（原样透传合法字段）。
4. **`services/chat.py`**：SSE 生成器增加 `if event_type == "stage": yield sse_frame("stage", {"stage": ..., "message": ...})`（位于 meta 后/delta 前；不落库；未知 event 忽略）。同步/流式落库的助手消息写入 `answer_source` 与新 citations。
5. **`services/conversations.py`**：
   - `make_assistant_message` 写入 `answer_source`（取 `result.answer_source`，缺省按 `refused` 回退 `"refusal"`/`"kb"`）；错误助手消息写 `answer_source="refusal"`。
   - `serialize_message` 返回 `answer_source`（历史消息缺失时回退：`refused=true`→`"refusal"` 否则 `"kb"`）；`_citation_dict` 输出 `source`（默认 `"kb"`）与 `url/hostname/provider/score`（web/weather 保留字段；旧 kb 记录的 `source` 缺省补 `"kb"`）。
6. **`services/mock_adapter.py`**（如适用）：返回对象带 `answer_source` 与 citations `source="kb"`，保持 mock 可测。
7. **测试**：更新/新增离线用例：`web_search` 字段透传、stage 转发与未知忽略、天气/网页 Citation（`score=None`）转换不崩溃、`answer_source` 序列化与旧数据回退、SSE `stage` 帧；`tests/web/query_server` 全绿；mock 回归。
8. **真实复验**（supervisor 合并后复跑，**先冒烟后全量**）：
   - 先跑 8+8 冒烟（`eval/smoke/core.jsonl`、`eval/smoke/tools.jsonl`，`run_eval.py` 冒烟模式由 S2 落地）→ 冒烟全绿；
   - 重点取证：TW01 宝安区明天、TW02 深圳未来三天、TW06 宝安区未来三天 → 200，`answer_source="weather"`，`citations[0].source="weather"` 且含 `provider/title/url/snippet`；
   - 朝阳区明天 → 200，`answer_source="weather"`、`refused=false`、`refusal_type=null`、`citations=[]`；
   - `web_search=true` 的 general_qa（官网网址）→ 200，citations 含 `source="web"`（title/url/snippet/hostname）；
   - `POST /api/chat/stream` 事件序列含 `meta → stage*（retrieving/reranking/generating 或 weather/web_search）→ delta → done`；
   - admin 可见拒答徽标仅限 `investment_advice/return_guarantee/no_evidence`；user 无徽标；天气/通用/网页回答 `refusal_type=null`；
   - 冒烟全绿后，再由 S 恢复 25+25 全量：`uv run python eval/run_eval.py --suite full` 与 `--suite full --tool-cases eval/tool_cases.jsonl`（目标题本 25/25 通过，且答案 `answer_source` 不再全 None）。

### 完成要求

- 只改 `web/query_server/**`、`tests/web/query_server/**`、`docs/reports/query-server.md`、`docs/change-requests/query-server.md`；`git merge origin/main` 后小步提交并 push。
- 在 `docs/reports/query-server.md` 追加 `RW-003 RESOLVED: 改动文件 + 验证输出`；supervisor 复验后在 `docs/reports/supervisor.md` 写 `VERIFIED` 并复跑 eval/tool_cases。
- **优先级**：P0 / 高（阻断 v1.5 天气/联网/通用问答端到端、SSE 进度、8+8 冒烟与 25+25 评测）。

## O3 前端验证（Supervisor，2026-12-22 11:55）

- 契约 v1.6（O3 流式输出守卫早停：`delta` 临时预览、`done` 终稿）前端核查：✅ 符合契约、**零代码改动**（D 提交 `e65cb9b` → cherry-pick `0daad8b`；证据见 `docs/reports/query-server.md` §9：`done` 经 `replacePending` 整条替换并重建消息区、早停无错误 toast、admin/user 拒答徽标规则不变、`delta` 不更新终稿字段；mock 8102 + 无头浏览器三场景 `override=true`/`toast_hidden=true`/`js_errors=0`；`tests/web/query_server` 36 passed / 3 deselected）。
