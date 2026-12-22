# Worker G 交付报告：检索页 Guest / 持仓 / 转人工 / 基金链接

## 1. 交付摘要

- 分支：`feat/identity-handoff-ui`
- 实现 commit：`a06f7c0`（`feat(web): add guest holdings and handoff UI`）
- 本报告与 `docs/change-requests/worker-g-web.md` 随后作为纯文档收口提交，不改变实现内容。
- 只修改 Worker G 所有权路径；未修改 F 后端、共享样式、契约或 Supervisor 维护的 `frontend_behavior.test.js`。
- 页面继续采用原生 HTML/CSS/JS；所有新增动态字段只用 `createElement` / `textContent`，未读取或写入匿名 cookie，未使用 `innerHTML`、`EventSource` 或浏览器持久存储。

## 2. 实现与 UI 状态矩阵

### 2.1 身份、顶栏与持仓

| 身份 | `/api/auth/me` 结果 | 顶栏 | `/api/holdings` | 持仓 chips | 聊天 `selected_products` |
|---|---|---|---|---|---|
| guest | `authenticated=false,user=null`，保持当前页 | `登录`（`/login?service=query`），无退出、无导入 | 不请求 | 不渲染 | 显式 `[]` |
| user | `authenticated=true,user={username,role:"user"}` | `{username} · 普通用户` + 退出，无导入 | 请求一次 | 非空时渲染，默认全不选 | 显式数组；按持仓 chip 的当前视觉顺序生成 |
| user2 | 同上，持仓为空 | 同 user | 请求一次 | 空列表不渲染、不保留空区 | 显式 `[]` |
| admin | `authenticated=true,user={username,role:"admin"}` | `{username} · 管理员` + 导入入口 + 退出 | 不请求 | 不渲染 | 显式 `[]` |

- 初始化先以 guest 安全态渲染，再读取 `/api/auth/me`；`/api/auth/me` 返回 401 时也不跳登录，只有用户主动点击顶栏登录链接才进入登录页。
- 身份和持仓均在展示前白名单归一化；`account_id`、内部所有者、`username` owner、`dialogue_state` 和 cookie 值不进入 DOM 或前端持久状态。
- chips 使用原生 `button`、`aria-pressed`、`data-code={fund_code}`，文本来自 `short_name`。选择在同一会话跨消息保持，新建、切换、刷新均清空；流式期间暂时禁用。
- `/api/chat` 与 `/api/chat/stream` 共用请求构造器，页面实际调用显式传入第 5/6 个参数，因此两种端点均生成 `selected_products`。为兼容已有只传旧参数的 Node 单测，旧四参数调用保留原形状；该兼容不改变实际页面请求或后端契约。

### 2.2 转人工、模拟卡片与基金链接

| 消息状态 | 页面行为 |
|---|---|
| `handoff_suggested=true`、无本消息 `handoff`、后续消息也无 handoff | 正文上方显示天气标签风格的「转人工」胶囊；仅渲染，不自动请求 |
| 用户点击后 | 按钮立即禁用并显示「转接中…」，只发送一次 `POST /api/handoff`，JSON 为 `{conversation_id}` |
| 请求失败 | 按钮恢复「转人工」并可重试，显示后端 `detail` 或统一失败 toast，不伪称已转接 |
| 请求成功 | 移除原建议，追加后端返回的 `assistant_message`；刷新后若存在后续 handoff 卡片，也不再次显示旧建议 |
| Message 带 `handoff` | 独立浅绿模拟卡片，固定显示「演示用途 · 模拟服务」「人工客服（模拟）」、`agent_name`、`ticket_no`、`agent_badge_no`；不读取 `account_id` / `user_id` |
| `fund_links` 非空 | 位于来源区之后、工具/反馈行之前；仅 `/mock/fund/{6 位数字}` 生成新标签站内链接，带 `noopener noreferrer` |
| `fund_links.url` 非法 | 标签降级为普通文本节点，不生成锚点；标签始终用 `textContent` |

### 2.3 SSE 与刷新恢复

- `stage=handoff` 映射为「正在转接人工客服（模拟）…」；未知 stage 与未知 event 静默忽略。
- 关键词转人工允许零个 `delta`，`done.assistant_message` 直接生成模拟卡片，不进入错误态、不弹 toast。
- `done` 仍对 pending 消息做整对象替换，正文、引用、拒答/来源字段、耗时、反馈、`handoff`、`fund_links`、`handoff_suggested` 均取终稿，不保留 delta 文本或旧引用/工具行。
- `/messages` 返回的 v2 字段走同一安全渲染路径；缺省旧数据自然回退为空建议、无卡片、无基金链接。
- 保留现有会话新建/切换/确认删除、筛选、联网胶囊、角色拒答徽标、引用芯片/卡片、反馈、O3 终稿覆盖、响应式与 a11y。

## 3. 文件清单

| 文件 | 变更 |
|---|---|
| `web/query_server/static/query-ui.js` | 新增身份归一化/顶栏、持仓 chips、转人工动作状态机、模拟卡片、基金链接白名单与安全渲染辅助 |
| `web/query_server/static/app.js` | 接入 guest 初始化、user-only 持仓、显式请求体、转人工动作、终稿/刷新字段与刷新后建议抑制 |
| `web/query_server/static/retrieval-state.js` | 新增 `handoff` stage/来源标签；聊天请求支持显式 `selected_products` |
| `web/query_server/static/index.html` | 增加 guest 登录链接、持仓选择区域、`query-ui.js` 脚本 |
| `web/query_server/static/app.css` | 新增持仓 chips、转人工胶囊、模拟客服卡片、基金链接与窄屏适配样式 |
| `tests/web/query_server/test_static_ui.py` | 新增静态边界断言与 Python 调 Node 的行为 fixture |
| `docs/reports/worker-g-web.md` | 本交付报告 |
| `docs/change-requests/worker-g-web.md` | 契约差异与遗留说明 |

所有权核对：`git diff --name-only main...HEAD` 只包含上表路径；越界 diff 为 0。

## 4. 自动化验证

```text
$ uv run pytest tests/web/query_server/test_static_ui.py -q
2 passed

$ node --test tests/web/query_server/frontend_behavior.test.js
9 passed

$ uv run pytest tests/web/query_server -m "not integration" -q
38 passed, 3 deselected

$ uv run pytest -m "not integration" -q
759 passed, 78 deselected
```

另已通过：

```text
node --check web/query_server/static/query-ui.js
node --check web/query_server/static/retrieval-state.js
node --check web/query_server/static/app.js
git diff --check
```

`test_static_ui.py` 的 Node fixture 覆盖：

- guest 初始化为正常页面态、登录链接站内、无退出/导入、无持仓请求；异常附带内部字段不会进入身份状态。
- user / user2 / admin 的持仓请求门控；空列表隐藏；三只 chips 的 `short_name`、`data-code`、`aria-pressed`。
- 先点第三只再点第一只后，请求仍按 chips 当前顺序产出 `["005827","513050"]`；同步和流式请求体均显式携带。
- 建议按钮在未点击时零请求；点击后禁用/「转接中…」、重复点击不重发；失败恢复，成功后移除建议并回传卡片。
- 模拟卡片固定含「演示用途/模拟」并忽略内部字段；合法基金链接属性正确，脚本/外站/错误路径只降级成文本。
- `stage=handoff`、未知 stage 忽略、`done` 对 pending 对象的完整终稿替换及 `handoff` / `fund_links` / `handoff_suggested` 同步。

## 5. 脱敏浏览器验证

使用无头 Edge 与临时随机本地端口启动纯 mock 静态/API 服务，未访问或占用 8001/8002，未写真实数据库；验证脚本只存在于临时过程并在完成后删除。

- guest：页面不跳转，顶栏为「登录」，无退出/导入、无 chips，实际 holdings 请求数为 0。
- user：顶栏为「user · 普通用户」；实际请求一次 holdings 并渲染三只 chips；按第三只→第一只选择后，请求体为 `selected_products:["005827","513050"]`。
- user2：实际请求 holdings，空列表使选择区保持隐藏且无 chip。
- admin：顶栏含导入与「管理员」，holdings 请求数为 0，无 chips。
- 转人工：点击前 handoff 请求数为 0；点击后仅 1 次，请求体为 `{conversation_id:"c1"}`；原建议移除，出现带工单号、模拟工牌及演示标识的卡片。
- 基金链接：合法项为 `a[href="/mock/fund/005827"][target="_blank"][rel="noopener noreferrer"]`；`javascript:` 项只生成 `span`，无 `img/script`。
- SSE：无 delta 的 `stage=handoff → done` 直接显示模拟卡片，toast 保持隐藏，输入区恢复；刷新 `/messages` 后两张模拟卡片和合法/非法链接降级均恢复，旧建议不重现。
- 浏览器运行时异常/console error：0。

## 6. CR、遗留与边界

当前无阻塞 CR，未修改契约。详细说明见 `docs/change-requests/worker-g-web.md`：

- F 后端尚未合并，因此本阶段不宣称完成真实后端联调；页面按 v2.0 固定 JSON/SSE 与 mock 验证。
- 既有 Node 套件被禁止修改，其旧四参数帮助函数调用不携带 `selected_products`；实际页面始终显式传入，sync/stream 新契约请求均已由 fixture 锁定。
- `/api/handoff` 成功后旧建议的持久字段若仍为 `true`，前端会用后续 handoff 卡片判定抑制旧建议，刷新不会重新提供重复转人工入口。

