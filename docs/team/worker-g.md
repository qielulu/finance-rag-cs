# Worker G 任务书 — 检索页 Guest/持仓/转人工/基金链接前端

## 1. 角色与 Orca 前言

你是第二阶段 **Worker G**，只负责检索页静态前端。按 Orca 前言用 `ask`、完成后用 `worker_done`；
汇报必须含 commit、静态/fixture/浏览器验证结果、所有权 diff、遗留/CR。

先运行 `git branch --show-current`，确认独有分支 `feat/identity-handoff-ui`。若工作树根无 `.env`，
只读执行：

```powershell
Copy-Item -LiteralPath "D:/2_study/ai全能开发/step4/finance-rag-cs/.env" -Destination ".env"
```

不要打印、提交或引用真实值。

## 2. 必读文件

- `docs/development-progress.md`、`docs/evaluation/roadmap.md`
- `contracts/ui-spec.md` v2.0 §0、§1、§4（重点 4.1–4.7）、§5
- `contracts/api.md` v2.0 §3.1、§3.3–3.5（固定 JSON/SSE/文案）
- `contracts/data-model.md` v2.0 §1.6、§2.9（只用于理解，不读取内部状态）
- `contracts/CHANGELOG.md` v2.0/v1.6
- `docs/reports/query-server.md`（前端历史验收）
- 现有 `web/query_server/static/**`、`tests/web/query_server/frontend_behavior.test.js`（只读参考）、
  共享样式 `web/common/static/base.css`

不得因后端 F 尚未合并而等待或改 F 代码；按固定契约用 mock fetch/SSE fixture 开发。

## 3. 所有权路径

**可改且只可改：**

- `web/query_server/static/**`
- `tests/web/query_server/test_static_ui.py`（可新建/自有；如已有同类静态测试也只限这一文件）
- `docs/reports/worker-g-web.md`
- `docs/change-requests/worker-g-web.md`

**禁止：** `web/query_server` Python/路由/schema/service、`tests/web/query_server/` 的其他文件
（尤其 `frontend_behavior.test.js` 由 Supervisor 维护）、`web/common/static/**`、contracts/config/
processor/eval/scripts/旧 worker。若现有 Node 测试因要求更新而起冲突，写 CR 并报告，不能越界修改。

## 4. 必须实现

1. **guest 直达**：初始化 `/api/auth/me`；`authenticated=false,user=null` 是正常状态，不跳登录。
   顶栏 guest 显示「登录」站内链接；user 显示用户名+普通用户+退出；admin 才显示导入入口和
   管理员。页面/DOM 永不出现 account_id。保留 `/login` 主动登录流程。
2. **持仓 chips**：只有 `authenticated=true && role=user` 才 GET `/api/holdings`；非空时渲染多选
   chips（short_name 文本、fund_code data、aria-pressed），默认不选；user2 空列表不渲染；guest/
   admin 不请求不渲染。选择在当前会话保持，新建/切换/刷新清空。sync 与 SSE 的聊天请求均显式带
   `selected_products`，请求 JSON 结构必须可被 Node 单测断言；客服问题仍由后端决定上下文优先级。
3. **转人工建议**：仅消息 `handoff_suggested=true` 且尚未 handoff 时，在正文上方渲染天气标签风格
   的「转人工」胶囊。点击才 POST `/api/handoff {conversation_id}`，按钮禁用/失败恢复，成功后追加
   后端返回的 assistant 模拟卡片并移除建议；绝不因检测到负面情绪自动请求。
4. **模拟客服卡片**：Message.handoff 存在时显示 agent_name、ticket_no、agent_badge_no 和明显
   「演示用途/模拟」标识；不要声称真实坐席，不展示 account_id/user_id。刷新可重建。
5. **基金链接**：`fund_links` 在来源区后/工具行前以站内链接渲染，仅接受
   `/mock/fund/{6位数字}`，新标签 + `noopener noreferrer`，label 用 textContent；拒绝/降级非法 URL。
   不清空现有引用、工具行和反馈功能。
6. **SSE/终稿兼容**：映射新 `stage=handoff`；关键词 handoff 可无 delta，done 直接显示卡片不 toast。
   done 仍整条替换 content/citations/tool row，并同步新字段 handoff/fund_links/handoff_suggested；
   未知 stage/event 忽略。刷新 `/messages` 恢复这些字段。
7. **安全与 old UI**：所有动态文本用 createElement/textContent；保持 Markdown 转义/URL 白名单；禁止
   innerHTML/EventSource 拼接。保留会话新建/切换/气泡删除、筛选、联网胶囊、admin/user 拒答徽标、
   引用芯片/卡片、反馈、O3 done、响应式、a11y。
8. **测试**：在自有 `test_static_ui.py` 用静态断言 + Python 调 Node 的小型 VM/fixture（若环境已有 node）
   覆盖 guest 初始化、chips 选择/请求体、建议点击两态、卡片/链接安全渲染、done 新字段与 stage。
   可拆分 static helper 脚本但全在 static 所有权内；不依赖 F 实际服务。

固定后端字段/文案以 v2.0 为准，不自造 `authenticated_guest` 等别名，不读/写 `finrag_guest` cookie。

## 5. 验收命令

```powershell
git branch --show-current
git diff --name-only main...HEAD
uv run pytest tests/web/query_server/test_static_ui.py -q
node --test tests/web/query_server/frontend_behavior.test.js
uv run pytest tests/web/query_server -m "not integration" -q
uv run pytest -m "not integration" -q
```

小范围页面验证使用 mock/fixture 或临时端口 `WORKFLOW_MODE=mock`（若 F 已可用），只访问自己的开发
端口，不抢占 8001/8002 用户服务，不写真实分类库；验证 guest、user 三只 chips、user2 空、admin、
pill 点击、卡片和链接即可。禁止跑 25+25/RAGAS。

## 6. 报告与提交

`docs/reports/worker-g-web.md` 写 UI 状态矩阵、文件清单、pytest/Node fixture/浏览器脱敏结果、越界 diff、
CR/遗留、commit。只提交自己路径，不合并/不 push main。

## 7. 禁止事项

- 不改后端/共享样式/契约/测试其他文件/旧 worker；不依赖 F 分支代码复制实现。
- 不把 account_id、username owner、dialogue_state、cookie 值放进 DOM/localStorage。
- 不用 innerHTML/HTML 字符串渲染新字段，不伪称真实人工，不自动建单、不提交 `.env`/密钥。

Placement: this machine (local), the user named the local Orca environment.
