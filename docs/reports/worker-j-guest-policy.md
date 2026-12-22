# Worker J 报告：未登录访问策略（v2.3 guest 能力门）

## 1. 范围与结果

- 分支：`feat/guest-policy`；独立 worktree：`worker-j-guest-policy`。
- 实现 commit：`d38b39602671a216d276e274824c8b5f93ad930b`
  （`feat(query): enforce guest capability policy`）。
- 本报告所在提交为报告 commit；worker_done 汇报最终 hash。未合并 `main`。
- 契约 v2.3 已冻结，实现过程中未发现需要变更契约的缺口，因此未新增 CR。
- 工作区原有 `.env` 存在；未读取、打印、修改或提交其中内容。
- 全程未访问/重启/杀 8001/8002，未连接真实数据库，未运行真实重活、旧 25+25、exam25 或
  RAGAS。

## 2. 实现矩阵

| 契约要求 | 实现位置 | 结果 |
|---|---|---|
| workflow 内部身份 `is_authenticated: bool = True`；QueryState/CLI 旧调用兼容；不由 ChatRequest 覆盖 | `processor/query_processor/service.py`、`state.py`、`web/query_server/services/workflow_adapter.py`、`web/query_server/services/chat.py` | `answer_question` / `stream_answer`、real/mock adapter 均透传；query_server 只取 `RequestIdentity.authenticated`；`ChatRequest` 未增加字段 |
| 顺序保持 raw 安全预检 → 意图规范化/分类 → guest 能力门 → 重写/下游 | `nodes/a_intent.py`、`graph.py`、`service.py` | `refusal`/`handoff` 先于能力门；仅 `is_authenticated=false` 且 `weather/general_qa/small_talk` 命中门；旧 guest 天气澄清 shortcut 也走同一规则结果 |
| 固定 `login_required` 终稿字段 | `compliance.py`、`models.py`、`service.py` | `answer_source="login_required"`、`login_required=true`、`refused=false`、`refusal_type=null`、`citations=[]`、`model="rule"`；保留原分类 intent 与非空规范化 query |
| 能力门不调用 rewrite/weather/general/web/生成，不发对应 stage/delta/error | `nodes/a_intent.py`、`graph.py`、`service.py`、mock adapter | 图在 intent 节点后结束；正常流为 `meta → delta(固定文案一次) → done`，无能力门下游调用与 stage |
| guest `product_qa`/RAG/澄清/no_evidence、拒答、handoff 保持原语义 | `nodes/a_intent.py`、`service.py`、`web/query_server/services/chat.py` | 仅截获三个 direct intent；product RAG 与澄清继续；两类拒答/no_evidence 继续；handoff 继续建模拟工单 |
| `AnswerResult` 兼容字段与 Langfuse metadata | `models.py`、`service.py` | `login_required` 默认 false；metadata 始终为 bool，命中 true、其余 false；保留 v2/v2.1 字段与 user/session 传递 |
| sync/SSE/real/mock 均透传当前身份 | `web/query_server/services/chat.py`、`workflow_adapter.py`、`mock_adapter.py` | 四个登录状态/角色路径覆盖；请求体伪造 `is_authenticated` 不影响当前身份 |
| Message 落库/序列化/旧数据回退/合法来源 | `web/query_server/services/conversations.py` | user/assistant/error 均返回 bool；旧消息缺省 false；`login_required` 为合法 `answer_source`；旧历史来源回退不变 |
| guest 固定提示只追加一次，能力门不重复 | `web/query_server/services/chat.py` | 普通 guest 回答/拒答/handoff 保持一次提示；`login_required=true` 正文不追加“温馨提示” |
| SSE 仍只用既有事件，done 带 `login_required=true`，不产生 error | `web/query_server/services/chat.py`、`conversations.py` | 登录门流保持 `meta → delta → done`；done assistant message、Mongo 与 GET messages 一致 |
| mock 对 guest direct intent 返回登录门，登录用户正常 | `web/query_server/services/mock_adapter.py` | weather/general_qa/small_talk 均对齐；用户结果不返回登录门 |
| 前端按字段单独渲染中性登录卡与同标签页 `/login?service=query` | `static/query-ui.js`、`static/app.js`、`static/app.css` | 只依据 `message.login_required === true` 且 guest 状态；服务端正文用 `textContent`，链接无 target；不自动跳转 |
| 登录卡无红标/来源/引用/handoff/fund_links/反馈控件；旧消息与登录角色不触发 | `static/app.js`、`static/query-ui.js`、`static/retrieval-state.js` | 登录卡分支在常规消息工具之前直接返回；user/user2/admin 永不触发；缺省/旧消息按普通消息渲染 |

## 3. 离线验证（原始计数）

以下均为最终工作树上的离线结果：

```text
uv run pytest tests/processor/query_processor -m "not integration" -q
413 passed, 68 deselected in 2.44s

uv run pytest tests/web/query_server -m "not integration" -q
63 passed, 3 deselected in 2.71s

node --test tests/web/query_server/frontend_behavior.test.js
tests 10; pass 10; fail 0

uv run pytest -m "not integration" -q
847 passed, 78 deselected in 20.23s
```

补充静态检查均通过：

- `uv run python -m compileall -q processor/query_processor web/query_server`
- `node --check`（`app.js` / `query-ui.js` / `retrieval-state.js`）
- `git diff --check`

新增与既有回归测试覆盖了：guest product_qa 正常 RAG、三个 direct intent 的固定字段与零下游调用、
三类登录账号的正常路径、guest 拒答/no_evidence/handoff、天气澄清 shortcut、身份透传与
请求体不可覆盖、落库/SSE/GET/旧数据回退、guest 提示、real/mock adapter、metadata 以及
前端登录中性卡与同标签页链接。

## 4. 所有权 diff

`f370336..d38b396` 共 21 个文件，全部位于任务授权范围：

- `processor/query_processor/**`：6 个实现文件；
- `tests/processor/query_processor/**`：3 个测试文件；
- `web/query_server/**`：8 个实现/静态文件；
- `tests/web/query_server/**`：4 个测试文件。

未修改 `contracts/**`、`config/**`、`utils/**`、`scripts/**`、`eval/**`、`data/**`、
README、Supervisor、development-progress 或其他 worker 文件。

## 5. Supervisor 合并后的真实服务验收项

本 worker 只完成契约代码和离线测试，以下项目仍应由 Supervisor 在 Worker I 结束并合并后执行：

1. 真实 `WORKFLOW_MODE=real` 下，分别以 user/user2/admin 验证 weather/general_qa/small_talk
   仍走原路径，结果 `login_required=false` 且不出现登录卡。
2. 同一服务对 guest 验证三类意图在 sync 与 SSE 均返回固定登录文案；无
   weather/generating/web_search stage、无 error、无天气/联网/答案生成调用；done、Mongo 与
   刷新后的 GET messages 均为 `login_required=true`。
3. guest 的 product_qa/RAG、澄清、no_evidence、两类拒答与关键词 handoff 实机复核；普通回答
   固定提示仅一次，handoff 工单与模拟客服卡保持，能力门正文不追加提示。
4. 浏览器实机核对 guest 中性卡、`/login?service=query` 同标签页、无自动跳转、无红标/引用/
   handoff/fund_links/赞踩；登录三角色、旧消息与刷新恢复不误触发。
5. 核对真实 Langfuse metadata：能力门 `login_required=true`，普通路径
   `login_required=false`，并保留 v2/v2.1 metadata 与原生 user/session。
6. 如需联调 `WORKFLOW_MODE=mock`，使用独立临时端口与隔离环境，不占 8001/8002、不写真实库。

## 6. Commit 与遗留

- 实现 commit：`d38b39602671a216d276e274824c8b5f93ad930b`。
- 报告 commit：本文件所在提交（worker_done 中给出最终 hash）。
- 已知功能遗留：无。
- Contract CR：无。
- 尚待完成：仅上述合并后的真实服务/浏览器/Langfuse 验收；不属于本离线 worker 的已完成范围。
