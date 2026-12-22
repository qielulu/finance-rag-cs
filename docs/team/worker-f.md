# Worker F 任务书 — Guest/持仓/多轮状态/模拟转人工与基金链接后端

## 1. 角色与 Orca 前言

你是第二阶段 **Worker F**，只负责检索服务端后端，不负责静态前端，不做 Supervisor/合并/契约修改。
按 Orca 前言使用 `ask` 请求裁决、完成后用 `worker_done` 汇报；汇报必须含 commit、测试结果、
所有权自检、遗留/CR。需要交接而任务能继续时不要无谓阻塞。

先运行 `git branch --show-current`，确认独有分支 `feat/identity-handoff-server`。若工作树根无
`.env`，只读执行：

```powershell
Copy-Item -LiteralPath "D:/2_study/ai全能开发/step4/finance-rag-cs/.env" -Destination ".env"
```

`.env` 被忽略，不提交/不打印/不复制到报告。

## 2. 必读文件

- `docs/development-progress.md`、`docs/evaluation/roadmap.md`
- `contracts/data-model.md` v2.0 §1.2–1.6、§2.1、§2.5–2.9、§5
- `contracts/api.md` v2.0 §1.1、§1.9、§1.11、§2.2、§3.1、§3.3–3.5、§6
- `contracts/ui-spec.md` v2.0 §4（了解固定 JSON/前端消费）
- `contracts/CHANGELOG.md` v2.0/v1.6
- `docs/reports/query-server.md`、`docs/reports/query-processor.md`
- `web/common/auth.py`、`config/fund_catalog.py`、`config/settings.py`
- 现有 `web/query_server/{main.py,schemas.py,routes/**,services/**}` 与
  `tests/web/query_server/**`（不要改 `test_static_ui.py`）

## 3. 所有权路径

**可改且只可改：**

- `web/query_server/main.py`
- `web/query_server/schemas.py`
- `web/query_server/routes/**`
- `web/query_server/services/**`
- `tests/web/query_server/**`，**明确排除** `tests/web/query_server/test_static_ui.py`
- `docs/reports/worker-f-server.md`
- `docs/change-requests/worker-f-server.md`

**禁止：** `web/query_server/static/**`（G）、共享层 `web/common/**`、`config/**`、`utils/**`、
`processor/**`、`contracts/**`、`eval/**`、其他 worker/用户数据文件。共享层/契约不足就 CR。

## 4. 必须实现

1. **身份与隔离**：路由依赖共享 `get_request_identity`；`/` 对 guest 200，不再跳登录；导入服务
   不改。Conversation/Message owner 用 `username` 或 `guest:<uuid>`；guest 可新建/列出/读取/
   切换/删除自己的会话，互相和登录用户均 404。`/api/auth/me` 使用已更新的共享 router；
   任何响应不得带 `account_id`。
2. **holdings**：新增 `GET /api/holdings`，guest 精确 `{authenticated:false,items:[]}`；登录只
   返回本人四字段，不含 username/account_id。启动时幂等兜底 holdings/tickets 索引（与 seed 同名）。
3. **Chat 协议**：`ChatRequest.selected_products: list[str] = []`；登录时按 holdings 校验、去重
   保序，非本人/未知忽略并记无敏感 warning；guest 强制 `[]`。sync/SSE 透传
   `selected_products` 与对话 state，接收扩展 AnswerResult；旧调用兼容。
4. **dialogue_state**：新会话写空态；旧数据缺失读取空态；每轮取出给 workflow，将返回 state
   写回 Mongo；guest 同样持久化。任何 Conversation/Message 响应都不能包含该内部字段。
5. **新回答字段**：Message 序列化/落库并保留旧数据回退：`handoff_suggested=false`、
   `handoff=null`、`fund_links=[]`；保留 `handoff_requested` 仅内部记录时也不要外泄。
   同步、SSE `done` 和刷新读取一致；SSE v1.6 done 覆盖不变。
6. **guest 登录提示**：所有成功 assistant 终稿（含拒答/澄清/模拟人工，不含 error）对 guest 在末尾
   固定追加一次 `settings.DEFAULT_GUEST_LOGIN_HINT`；落库与响应一致，不前端拼接。
7. **模拟转人工**：
   - workflow `handoff_requested=true`：同步/SSE 都创建 `handoff_tickets`（trigger=keyword），
     用固定正文、CS-1024、人工客服（模拟）、simulated=true 覆盖最终 assistant；
     正常 done、不发 error；SSE 可转发 `stage=handoff`。
   - 新 `POST /api/handoff {conversation_id}`：按当前主体校验 404，创建 trigger=user_action 工单并
     追加模拟 assistant 消息，响应契约结构。只在此接口/关键词触发建单，`handoff_suggested` 不自动建单。
   - ticket_no 按日 `HD-YYYYMMDD-0001`，靠唯一索引+重试防并发重复；context 取最近 6 轮
     （最多 12 条）、last_intent/slots/selected_products/last_question/trace_id。内部 account_id：
     登录取 CurrentUser.account_id，guest 取 `guest:<uuid>`。绝不序列化/日志泄露 account_id。
   - 已建单的 Message 带 `handoff` 对象；固定话术/结构严格按 api.md §3.3/§4。
8. **假基金链接与页面**：E 返回 `queried_funds` 后，F 查当前主体 holdings（processor 不查），
   登录用户且未持有目录基金时生成并持久化 `fund_links`（guest 不生成；已持有不生成；admin 同样是
   登录用户且无持仓）。新增公共 `GET /mock/fund/{fund_code}`，仅目录 8 个 code 返回安全 HTML，
   显示全称/代码/演示说明，未知 404，不跳外网。
9. **Langfuse/反馈**：Mongo feedback 成功后 best-effort 调 E 契约的
   `record_user_feedback(trace_id,value,user_id=...)`，guest/登录均支持，失败不改 HTTP 成功；
   关键词/手工工单创建后把 `ticket_no` best-effort 写入相应 trace metadata。E 尚未合并的并行阶段
   可用延迟导入/清晰 wrapper + monkeypatch 测试，不复制 processor 实现；异常仅日志无密钥。
10. **兼容与测试**：保留原 chat/filter/web_search/SSE/stage/feedback/conversation/error 语义；
    补测 guest CRUD 隔离、holdings、selected 过滤、state 读写、非泄漏、两入口工单/context/唯一号、
    guest 提示一次、fund_links/mock 404、SSE、feedback fallback。修改 `main.py` 仅挂路由/启动索引。

## 5. 验收命令

```powershell
git branch --show-current
git diff --name-only main...HEAD
uv run pytest tests/web/query_server -m "not integration" -q
uv run pytest -m "not integration" -q
```

开发时用现有 FakeDatabase + FastAPI `TestClient` 做小范围协议联调（`WORKFLOW_MODE=mock` 可注入），
不得用真实 `finance_rag` 写测试数据。不得跑全量 25+25/RAGAS 或真实 RAGAS。

## 6. 报告与提交

`docs/reports/worker-f-server.md` 记录文件、接口/状态图、测试数、脱敏 SSE/Ticket 样例、所有权 diff、
CR/遗留、commit。只提交自己路径，不 push main、不合并。CR 若改变公共结构必须等 Supervisor，不可
自行改契约。

## 7. 禁止事项

- 不写/清理现有 Mongo/Milvus/MinIO、不重导；不把测试写进 `finance_rag`。
- 不改 static、共享层、contracts、processor、eval、旧 worker 文件。
- 不返回 `account_id`/内部 owner/`dialogue_state`，不展示真实用户数据，不接真实人工坐席。
- 不绕过共享认证另造 cookie/JWT，不提交/打印 `.env`/密钥，不发真实 Langfuse 事件作为离线测试。

Placement: this machine (local), the user named the local Orca environment.
