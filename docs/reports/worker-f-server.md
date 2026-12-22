# Worker F 交付报告 · 检索服务端 v2.0

## 1. 交付摘要

- 分支：`feat/identity-handoff-server`
- 实现提交：`42fdb4d`
- 范围：检索服务端的 guest/登录主体隔离、持仓、`selected_products`、对话 state、
  新 Message 字段、模拟转人工、模拟基金页、基金链接及 Langfuse best-effort 桥接。
- 未修改静态前端、共享层、配置、processor、契约、eval 或其他 worker 文件。

## 2. 文件清单（均在 Worker F 所有权内）

```text
web/query_server/main.py
web/query_server/schemas.py
web/query_server/routes/chat.py
web/query_server/routes/conversations.py
web/query_server/routes/handoff.py
web/query_server/routes/holdings.py
web/query_server/routes/pages.py
web/query_server/services/chat.py
web/query_server/services/conversations.py
web/query_server/services/handoffs.py
web/query_server/services/holdings.py
web/query_server/services/mock_adapter.py
web/query_server/services/observability.py
web/query_server/services/workflow_adapter.py
tests/web/query_server/conftest.py
tests/web/query_server/test_chat_stream.py
tests/web/query_server/test_conversations.py
tests/web/query_server/test_feedback.py
tests/web/query_server/test_pages_auth.py
tests/web/query_server/test_v2_features.py
docs/reports/worker-f-server.md
docs/change-requests/worker-f-server.md
```

`tests/web/query_server/test_static_ui.py` 未修改。

## 3. 接口与状态流

```mermaid
flowchart LR
  R[HTTP 请求] --> I[get_request_identity]
  I -->|登录| U[username + 内部 account_id]
  I -->|guest| G[guest:UUID v4]
  U --> C[Conversation owner]
  G --> C
  C --> S[读取 dialogue_state]
  U --> H[Holdings 校验 selected_products]
  H --> W[workflow adapter]
  S --> W
  W --> F[finalize 终稿]
  F --> T[handoff_requested? 创建模拟工单]
  F --> L[queried_funds? 生成 fund_links]
  F --> Q[guest 固定登录提示]
  T --> M[Message + ticket]
  L --> M
  Q --> M
  F --> P[原子写回 dialogue_state]
```

### 3.1 身份、会话与 holdings

- `/` 对 guest 返回 200，并设置共享 HttpOnly `finrag_guest`；不再跳登录。
- 会话、消息、feedback、chat 与 handoff 全部依赖共享 `get_request_identity`。
  Conversation/Message 的 owner 只使用 `username` 或 `guest:<uuid>`，跨主体读取、切换和删除
  统一返回 404。
- `GET /api/holdings`：guest 精确返回 `{"authenticated":false,"items":[]}`；登录用户只返回
  目录规范化的本人四字段，不含 `username`、`account_id`。
- 应用启动时幂等创建 `holdings` 与 `handoff_tickets` 索引，名称与 seed 一致：
  `uniq_holding_user_fund`、`uniq_handoff_ticket_no`、
  `idx_handoff_conversation_created`、`idx_handoff_account_created`。
- 所有 Message/Conversation 序列化显式排除 `dialogue_state`、`handoff_requested`、
  `rewritten_query`、内部 owner 与 `account_id`。

### 3.2 Chat 与 dialogue_state

- `ChatRequest.selected_products` 缺省 `[]`。登录时仅保留本人 holdings 中存在的 code，
  去重保序；未知或非本人 code 忽略，只记录不含 code 的 warning；guest 强制 `[]`。
- sync 与 SSE 都把清理后的 `selected_products` 和现有 state 传给 workflow。
- 新会话写入标准空态；旧会话缺失时读取标准空态。每轮结束时用单次
  `find_one_and_update` 把 Message count、更新时间和返回 state 写回 Mongo。
- `last_selected_products`、`last_question`、`last_intent` 和 `updated_at` 由服务端兜底更新；
  slots 仅保留契约字段并移除 `null`/空值。guest 同样持久化。
- workflow adapter 延迟导入 E，并通过签名探测兼容尚未合并 v2 参数的旧 processor；
  v2 参数就绪时透传两项输入，并接收 `dialogue_state`、`queried_funds`、`emotion`、
  `handoff_suggested`、`handoff_requested`。

### 3.3 Message、提示与模拟转人工

- Message 新写入并序列化：
  `handoff_suggested`、`handoff`、`fund_links`；旧数据回退为
  `false`、`null`、`[]`。`handoff_requested` 仅留作内部记录。
- 所有成功 guest assistant 终稿（普通回答、拒答、澄清、关键词/手工模拟人工）在落库前
  末尾追加固定登录提示一次；流式 `done` 和刷新读取同一落库正文。error 不追加。
- 仅 `handoff_requested=true` 或 `POST /api/handoff` 创建工单；
  `handoff_suggested=true` 不自动建单。
- 关键词工单同步/SSE 均正常返回固定正文、CS-1024 与 `simulated=true`，不发 SSE error；
  SSE 允许转发 `stage=handoff`。
- 工单号按 UTC 日期生成 `HD-YYYYMMDD-0001`；写入遇唯一键冲突时重新计算并重试。
  `context` 最多取 12 条消息，并附最后意图、slots、selected、问题和 trace；常见
  password/token/secret/Authorization 等凭据会脱敏。
- 登录工单内部 `account_id` 取 `CurrentUser.account_id`，guest 取 `guest:<uuid>`。
  该值只存在工单文档；公共响应、Message 和日志均不输出。

### 3.4 基金链接与观测

- `queried_funds` 经 `config.fund_catalog` 和当前 holdings 二次规范化；仅登录且未持有的
  目录基金生成固定 `fund_links`，按 code 去重。
- `GET /mock/fund/{fund_code}` 为公共安全 HTML，仅 8 个目录 code 返回 200；未知 code 返回
  404。页面只含目录文本和内联样式，带 `nosniff` 与无外链 CSP。
- Mongo feedback 成功后，best-effort 调用 E 的
  `record_user_feedback(trace_id, value, user_id=...)`；Mongo 失败不调用，Langfuse 失败
  不改变 HTTP 200。工单创建后同样 best-effort 调用
  `update_trace_metadata(trace_id, ticket_no=...)`。
- E 并行阶段函数通过延迟导入 wrapper 接入，当前未合并时返回 false，不复制 processor
  实现，也不发真实 Langfuse 事件。

## 4. 脱敏协议样例

### 4.1 关键词转人工 SSE（示意）

```text
event: meta
data: {"conversation_id":"<conversation-id>","user_message_id":"<user-message-id>","assistant_message_id":"<assistant-message-id>"}

event: stage
data: {"stage":"handoff","message":"正在转接人工客服（模拟）…"}

event: done
data: {"assistant_message":{"id":"<assistant-message-id>","role":"assistant","content":"您好，您已进入人工客服演示。工单号：HD-20261222-0001，人工客服工牌号：CS-1024。当前为模拟服务，不会接入真实坐席。请保留工单号以便后续演示。","citations":[],"refused":false,"refusal_type":null,"intent":"handoff","answer_source":"handoff","handoff_suggested":false,"handoff":{"ticket_no":"HD-20261222-0001","agent_badge_no":"CS-1024","agent_name":"人工客服（模拟）","simulated":true},"fund_links":[]},"conversation":{"id":"<conversation-id>","title":"转人工","message_count":2,"updated_at":"2026-12-22T07:00:00.000Z"}}
```

样例省略与本主题无关的 Message 字段；无 `error`、`account_id`、`user_id`、`dialogue_state`
或工单 `context`。

### 4.2 内部工单（脱敏示意）

```json
{
  "_id": "<ticket_id>",
  "ticket_no": "HD-20261222-0001",
  "conversation_id": "<conversation_id>",
  "user_id": "<current-owner>",
  "account_id": "<redacted-internal-account-id>",
  "agent_badge_no": "CS-1024",
  "agent_name": "人工客服（模拟）",
  "simulated": true,
  "trigger": "keyword",
  "status": "open_simulated",
  "context": {
    "recent_turns": [{"role": "user", "content": "请转人工"}],
    "last_intent": "handoff",
    "slots": {"fund_code": "110006"},
    "selected_products": ["110006"],
    "last_question": "请转人工",
    "trace_id": "<trace-id-or-null>"
  }
}
```

以上仅为报告示意；自动化测试只写 FakeDatabase，不写 `finance_rag`，不打印 `.env`。

## 5. 验证结果

```text
uv run pytest tests/web/query_server -m "not integration" -q
49 passed, 3 deselected

uv run pytest -m "not integration" -q
770 passed, 78 deselected
```

覆盖：guest CRUD 隔离、holdings 投影、`selected_products` 过滤、state 缺省/往返、内部字段
不泄漏、fund links 去重与持有跳过、mock fund 404/CSP、guest 提示普通/拒答/手工人工/error、
关键词 sync+SSE、手工工单、context 上限与脱敏、每日编号/冲突重试/跨日重置、feedback
Langfuse 成功与降级、启动索引名。

## 6. 所有权自检

实现提交 `42fdb4d` 的路径全部属于任务书允许范围；未出现
`web/query_server/static/**`、`web/common/**`、`config/**`、`utils/**`、`processor/**`、
`contracts/**`、`eval/**`、旧 worker 文件或 `test_static_ui.py`。`.env` 仅按任务书从共享
位置复制且保持忽略，不进入提交或报告。

## 7. CR 与遗留

- 无新增 CR，亦无契约外公共字段修改；见 `docs/change-requests/worker-f-server.md`。
- E 的 `record_user_feedback` / `update_trace_metadata` 由并行任务交付。当前分支通过延迟
  import 和函数探测接入；合并 E 后无需修改 F 调用方即可生效，建议合并阶段跑一次真实
  processor 的离线适配与 guest/登录工单观测冒烟。
- 本轮按约束未启动真实服务，未写真实 Mongo/Milvus/MinIO，未发真实 Langfuse 事件。

