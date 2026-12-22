# Worker J 任务书 — 未登录访问策略（guest 能力门）

## 1. 角色与 Orca 前言

你是评估阶段并行准备的 **Worker J**。Worker I 正在 8002 执行 25 题基线；你只在独立
worktree 完成 v2.3 契约代码和离线测试，**不得访问/重启/杀 8001/8002，不跑真实重活**。
Supervisor 会在 Worker I 完成并合并后做真实服务验收。

按 Orca dispatch 前言使用 `ask` / `worker_done`：

- 契约缺项、共享接口不足或无法离线确定行为时 `ask`，附最小证据与选项；
- 完成后 `worker_done` 汇报实现/报告 commit、测试数、所有权 diff、遗留/CR；
- 不伪报尚未做的真实服务验收。

开工先 `git branch --show-current`，确认在 `worker-j-guest-policy` /
`feat/guest-policy`。若根无 `.env`，从
`D:/2_study/ai全能开发/step4/finance-rag-cs/.env` 只读复制；不提交、不打印。不要在 worker
中启动真实 API 读取现有 DB；使用现有 FakeDatabase/FastAPI TestClient/mock。

## 2. 必读

- `docs/development-progress.md`
- `contracts/data-model.md` v2.3 §1.4、§1.8、§2.6
- `contracts/api.md` v2.3 §2.2、§2.2.1、§3.3、§3.4、§4、§6
- `contracts/ui-spec.md` v2.3 §4.1、§4.4–4.5
- `contracts/CHANGELOG.md` v2.3/v2.2/v2.1
- `docs/reports/supervisor.md` 最近评估前收尾
- processor：`a_intent.py`、`graph.py`、`state.py`、`service.py`、`compliance.py`、
  `models.py`、`events.py`、`observability.py`、`prompts/intent_prompt.py` 与对应 tests
- query_server：`services/chat.py`、`workflow_adapter.py`、`mock_adapter.py`、
  `schemas.py`、`conversations.py`、`static/app.js`、`static/query-ui.js`、
  `static/retrieval-state.js` 与对应 tests

## 3. 所有权

**可改且只可改：**

- `processor/query_processor/**`
- `tests/processor/query_processor/**`
- `web/query_server/**`
- `tests/web/query_server/**`
- `docs/reports/worker-j-guest-policy.md`
- `docs/change-requests/worker-j-guest-policy.md`

**禁止：** `contracts/**`、`config/**`、`utils/**`、`scripts/**`、`eval/**`（尤其
`eval/phase2/**`）、`data/**`、README/Supervisor/development-progress/其他 worker 文件。
不改 ChatRequest 增加认证字段，不做新 endpoint，不重启真实服务，不碰数据库/评估基线。

## 4. 功能契约

### 4.1 Workflow 内部身份

1. `answer_question` / `stream_answer` 及 adapter 路径增加
   `is_authenticated: bool = True`；QueryState 透传，旧调用/直接 CLI 默认 true。
   该字段是内部字段，不持久化、不返回前端、不能由 ChatRequest 覆盖。
2. 顺序保持 v2.1 保真：raw 安全预检（投资建议/收益承诺/handoff/注入）→ 意图规范化/分类 →
   v2.3 guest 能力门 → 可回答意图强制重写/检索/落地节点。
3. 仅当 `is_authenticated=false` 且意图为 `weather/general_qa/small_talk` 时短路。固定终稿：

```text
answer = 登录后可使用天气查询、通用问答与闲聊等更多功能。请点击“去登录”继续。
answer_source = "login_required"
login_required = true
refused = false
refusal_type = null
citations = []
model = "rule"
intent = 原分类值之一
rewrite_skipped = true
```

4. 能力门不得调用强制轻量 rewrite、weather 工具、general/small_talk LLM、web 搜索或答案生成；
   不发送 `weather/generating/web_search` stage，不泄露这些节点的答案 delta。SSE 维持原协议，
   可由 workflow/a_intent 直接产生一次固定登录文案 delta：
   `meta → delta(固定文案一次) → done`，不发 `error`。done.result 即最终规则结果。
5. product_qa 的 RAG/澄清/no_evidence 正常；investment_advice/return_guarantee 仍标准拒答；
   handoff 仍走现有模拟人工。它们不得被能力门替换。
6. `AnswerResult` 增加 `login_required: bool=false`，`answer_source` 加入 `login_required`；
   Langfuse metadata 增加 bool `login_required`（命中 true，其余 false），保留 v2.0/v2.1/v2.2。
7. 用户登录（user/user2/admin）`is_authenticated=true`，行为与 v2.2 完全一致。

### 4.2 Query Server

1. sync/SSE/real/mock 调用均从当前 `RequestIdentity.authenticated` 传
   `is_authenticated`；guest=false，任何登录角色=true。ChatRequest 不新增此字段。
2. AnswerResultView/mock result 增加 `login_required` 默认 false；assistant Message 落库并序列化
   `login_required`，旧 Mongo 消息缺省回退 false；user 消息也返回 false 以统一结构。
   `answer_source="login_required"` 是合法来源，旧历史回退规则不变。
3. guest 普通 product_qa/RAG/拒答/转人工仍按 v2.0 追加固定 guest 提示一次；
   `login_required=true` 的正文已经是登录引导，不再追加
   「温馨提示：登录后可查询您已购买的基金产品与最新信息。」以免重复。
4. SSE 仍只发既有 meta/stage/delta/done；done assistant_message 带
   `login_required=true`。不得因登录引导落 error 或泛化成服务异常。
5. mock adapter 行为对齐：guest 的 weather/general/small_talk login_required，user 正常；
   仅用于离线开发，不扩大业务语义。

### 4.3 前端

1. `message.login_required === true` 时在 assistant 气泡内渲染中性信息卡：服务端固定正文 +
   `去登录` 链接/按钮，目标 `/login?service=query`，同标签页进入现有登录流程；不自动跳转。
2. 该卡片不渲染拒答红标、引用/来源、handoff 建议、fund_links 或反馈异常/赞踩控件；保留
   安全 `textContent/createElement` 渲染。不用文案匹配代替字段判断。
3. 旧消息缺省 false 按原渲染；guest product_qa/拒答/转人工保留普通卡片与既有 guest 提示；
   登录 user/user2/admin 永不显示能力门卡。
4. 保留 guest 直达、持仓 chips、转人工、基金链接、O3 done 覆盖与旧 UI。

## 5. 离线测试

至少新增/覆盖：

- guest product_qa 正常（有引用/false hint 行为不变）；
- guest weather/general_qa/small_talk 三意图均 login_required=true、answer_source=login_required、
  refused=false/refusal_type=null/citations=[]/model=rule，**断言 weather/general/rewrite/生成函数
  未被调用**，没有对应答案 delta/stage/error；
- same inputs `is_authenticated=true`（user/user2/admin）正常进入天气/通用/闲聊；
- guest investment_advice/return_guarantee 原拒答；guest no_evidence 原拒答；guest handoff 原工单；
- `login_required` 落库、done、GET messages、旧数据 false 回退；普通 guest hint 只追加一次且能力门
  不重复；
- workflow adapter real+mock 参数传递、AnswerResult 兼容默认、Langfuse metadata；
- 前端 fixture：guest 卡片、链接 target、无红标/引用/反馈控件、user/admin 不触发、旧消息回退；
- 运行原全量离线测试与 Node 前端行为套件，不得跑真实 8001/8002、旧 25+25、exam25/RAGAS。

建议命令：

```powershell
uv run pytest tests/processor/query_processor -m "not integration" -q
uv run pytest tests/web/query_server -m "not integration" -q
node --test tests/web/query_server/frontend_behavior.test.js
uv run pytest -m "not integration" -q
```

可在 mock/TestClient 或用临时 8102 + `WORKFLOW_MODE=mock` 做轻量自查，但不能写真实库、
不能与 Worker I 的 8002 请求并发。

## 6. 报告与完成

`docs/reports/worker-j-guest-policy.md` 写实现矩阵、测试原始计数、所有权 diff、待 Supervisor
合并后的真实服务验收项、commit/遗留。确有契约缺口才写 CR；不要改契约迁就实现。
提交并 push 当前分支，push 失败在 `worker_done` 给 commit hash。不要合并 main。

Placement: this machine (local), the user named the local Orca environment.
