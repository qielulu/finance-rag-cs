# Worker G CR / 契约偏差说明

## 结论

无阻塞 CR，无需修改 `contracts/`。

## CR-G-01：无契约变更，记录旧 Node 测试的参数兼容

Worker G 不得修改 Supervisor 维护的 `tests/web/query_server/frontend_behavior.test.js`。该套件对
`FinRagRetrieval.chatRequestPayload` / `chatRequest` 的旧调用只传 4/5 个参数，并精确断言请求体不含
`selected_products`；v2.0 则要求实际聊天请求显式携带该数组。

前端采用参数个数兼容：

- 页面实际构造请求时始终传入完整参数，`/api/chat` 与 `/api/chat/stream` 都会显式生成
  `selected_products`（无选择时为 `[]`）。
- 仅当旧测试/旧调用仍使用历史参数个数时，帮助函数保留旧形状，避免越权修改 Supervisor 测试。

这是前端内部兼容措施，不改变 HTTP 契约；新行为由 `test_static_ui.py` 的 Node fixture 对 sync/stream
两种请求体锁定。

## 遗留与后续联调

1. Worker F 后端尚未合并：当前只按 v2.0 固定响应/mock 验证，不手工复制或依赖 F 分支实现。F 合并后应做一次
   真实 `guest → user/user2/admin → holdings → handoff → messages` 冒烟，重点确认旧建议消息的持久字段行为。
2. 若真实后端在 `POST /api/handoff` 后未清除原消息的 `handoff_suggested`，前端已按“存在后续 handoff
   卡片则抑制旧建议”兼容刷新；无需后端改契约。
3. 未修改共享样式或 `frontend_behavior.test.js`；旧套件 9 项全部保持通过。

