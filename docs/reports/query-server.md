# Query Server 交付报告

> 分支：`feat/query-server`｜日期：2026-12-21｜角色：Worker D
>
> 实现提交：`96b0431`（应用与页面）、`c3a1dfa`（离线与集成测试）。本文档和 CR 单独提交。
> 主仓同步：`origin/main` `db8bcbc` 已包含 Worker B、种子语料导入结果及 CR-QS-01/02 裁定。
> v1.4 同步：`origin/main` `6d8e143` 已包含「易方达单公司」契约、共享登录页品牌与新语料。
> v1.5 同步：`origin/main` `af180e5` 已包含外部工具/通用问答契约、联网搜索与天气工具共享封装。

## 1. 交付摘要

已交付 `web/query_server` FastAPI 应用和原生 HTML/CSS/JS 检索页，完整复用 `web/common/auth.py` 与共享登录页。会话、消息、历史截取、自动命名、反馈、归属校验、同步问答及 SSE 代理均由本服务实现，只有 admin 会在 Message JSON 中取得 `trace_url`，user 恒为 `null`。适配层只在入口按 `WORKFLOW_MODE` 选择 mock/real；mock 全流程已通过真实 uvicorn + Mongo + 无头浏览器验证。同步 `origin/main` 后，真实 Worker B、种子语料、BGE/Milvus/百炼与 Langfuse 已全部接通，真实 integration 测试 `2 passed`，管理员真实 `trace_id`/`trace_url` 已取得。契约 v1.4 的检索页品牌、示例问题、admin-only 拒答徽标、增量 `stage` 解析和锚定确认气泡也已完成，详见 §4.5；v1.5 的联网搜索开关、扩展 stage、web/weather 来源卡片和拒答徽标新条件详见 §4.6。

## 2. 文件清单

```text
web/query_server/
├── __init__.py                       # 查询服务包标记
├── main.py                           # 应用工厂、lifespan Mongo 检查/索引、鉴权与静态路由、异常处理、健康检查
├── schemas.py                        # Chat/Feedback 请求模型
├── routes/
│   ├── __init__.py                   # 路由包标记
│   ├── pages.py                      # 共享登录页、检索页登录门禁
│   ├── conversations.py              # 会话 CRUD 与消息历史接口
│   └── chat.py                       # 同步问答、SSE、反馈接口
├── services/
│   ├── __init__.py                   # 服务包标记
│   ├── conversations.py              # Mongo 持久化、归属校验、历史、自动命名、统一序列化
│   ├── chat.py                       # 输入校验、同步/流式编排、线程化消费工作流、错误落库与 SSE 封装
│   ├── workflow_adapter.py           # View 类型、real 懒加载与按属性转换、模式分发
│   └── mock_adapter.py               # 无外部依赖的问答、拒答、引用和分片流
└── static/
    ├── index.html                    # 检索页结构、共享登录/角色门禁承载
    ├── app.css                       # 检索页布局、对话/来源卡片、窄屏抽屉
    ├── app.js                        # 初始化、会话、筛选、SSE ReadableStream、反馈与安全 DOM 渲染
    ├── sse.js                        # 可跨分片/CRLF 的增量 SSE 帧解析器
    ├── retrieval-state.js            # stage 文案与 admin-only 拒答徽标纯状态
    ├── citation-card.js              # KB/web/weather 来源卡片与安全外链渲染
    ├── confirm-popover.js            # 锚定触发按钮的非模态确认气泡
    ├── markdown.js                   # 仅用 DOM API 的受限 Markdown 渲染器
    └── favicon.svg                   # 使用「易」标记的品牌图标

tests/web/query_server/
├── conftest.py                       # 临时内存 Mongo 替身、认证依赖替身、SSE 解析助手
├── test_pages_auth.py                # 页面门禁、共享静态资源、角色 me/links
├── test_conversations.py             # CRUD、排序、归属、404、级联、序列化与 trace_url
├── test_chat_sync.py                 # 同步成功/失败、校验、历史、筛选、自动命名
├── test_chat_stream.py               # SSE 顺序、最终答案落库、异常、前置校验与角色 trace_url
├── test_feedback.py                  # 本人 assistant 限制、400/404、幂等与 up/down 切换
├── test_adapters.py                  # mock 行为和合成 real service 对象转换
├── test_frontend_contract.py         # v1.4 品牌、示例、安全边界与 Node 行为测试入口
├── frontend_behavior.test.js         # stage 分片、角色徽标、确认气泡取消/确认/失败恢复
└── test_real_integration.py          # 条件 skip 的真实同步/SSE/反馈/管理员 trace 集成脚本

docs/reports/query-server.md           # 本交付报告
docs/change-requests/query-server.md   # 标题与 UI 文案的契约对齐 CR
```

## 3. 运行方式

仓库根目录执行离线测试：

```powershell
uv run pytest tests/web/query_server -m "not integration" -q
uv run pytest tests/web/query_server -m integration -q
```

mock 开发启动（端口 8102）：

```powershell
$env:WORKFLOW_MODE = "mock"
# 仅开发进程需要让共享登录的 home 也回到 8102；不要提交 .env 修改。
$env:RETRIEVAL_BASE_URL = "http://localhost:8102"
uv run uvicorn web.query_server.main:app --host 127.0.0.1 --port 8102
```

最终部署沿用共享配置中的检索地址与端口 8002，无需改代码。真实集成测试的授权开关：

```powershell
$env:WORKFLOW_MODE = "real"
$env:RUN_REAL_INTEGRATION = "1"
uv run pytest tests/web/query_server/test_real_integration.py -m integration -v
```

测试会在以下任一条件不满足时明确 skip：真实模式开关、Worker B 的 `processor.query_processor.service`、Mongo `chunks` 中已有语料；管理员 trace 测试还要求 Langfuse 三项非占位符。

## 4. 测试与验证结果

### 4.1 离线单测

```text
$ uv run pytest tests/web/query_server -m "not integration" -q
............................                                             [100%]
28 passed, 2 deselected in 0.85s
```

未开启真实集成开关时：

```text
$ uv run pytest tests/web/query_server -m integration -q
ss                                                                       [100%]
2 skipped, 28 deselected in 0.04s
```

上述 skip 是未提供真实环境授权时的保护行为。2026-12-21 合并 `origin/main` `db8bcbc` 后，按要求设置授权开关并执行完整真实集成：

```text
$ $env:RUN_REAL_INTEGRATION="1"; uv run pytest tests/web/query_server -m integration
tests\web\query_server\test_real_integration.py ..                       [100%]
================== 2 passed, 28 deselected in 65.03s (0:01:05) ==================
```

另已通过 `python -m compileall`、`node --check app.js`、`node --check markdown.js` 和 `git diff --check`。pytest 输出的唯一额外信息是仓库级 pytest-asyncio 配置迁移提示，与本服务无关。

### 4.2 WORKFLOW_MODE=mock 真实进程冒烟

在仓库根以 8102 启动真实 uvicorn，连接工作树 Mongo；未修改 `.env`。通过共享登录 API 取得 Cookie 后的脱敏结果：

```json
{
  "health": {"status": "ok", "service": "query-server"},
  "user_page": {"status": 200, "role": "user", "links": {}},
  "sync": {"status": 200, "citations": 1, "trace_url": null},
  "stream": {"events": ["meta", "delta", "done"], "refusal_type": "return_guarantee"},
  "feedback_history": {"count": 4, "feedback": "down"},
  "admin": {"role": "admin", "link_keys": ["import", "retrieval"], "login_redirect": "/"}
}
```

验证还覆盖会话删除后消息接口 404、登出后 `me` 401、admin 访问 `/login` 302 到 `/`。同步接口实际落两条消息；流式拒答实际落用户与拒绝助手两条消息；反馈刷新后仍为 `down`。

SSE 脱敏结构样例（长文本与 ID 以省略号表示节选）：

```text
event: meta
data: {"conversation_id":"…","user_message_id":"…","assistant_message_id":"…"}

event: delta
data: {"text":"根据知识库中的产"}

event: done
data: {"assistant_message":{"id":"…","role":"assistant","content":"…[1]\n\n> …","citations":[{"index":1,"chunk_id":"mock:0000","filename":"示例基金产品资料概要.pdf"}],"refused":false,"trace_id":null,"trace_url":null,"latency_ms":350},"conversation":{"id":"…","title":"…","message_count":2,"updated_at":"2026-12-21T…Z"}}
```

### 4.3 浏览器与响应式自测

使用临时隔离 profile 的无头 Edge（CDP 自动化）访问 `http://localhost:8102/`，验证了以下真实浏览器行为：

- 共享登录后用户身份显示正确，DOM 中不存在管理员导入链接；欢迎区有 4 个定稿示例问题。
- 选择产品类型/风险等级后，`/api/chat/stream` 实际请求体携带筛选键；清除筛选后不再携带。
- 新建会话、首次提问自动落会话、流式占位、拒答徽标「已拒答 · 收益承诺」、引用芯片、来源卡片、耗时和赞踩均正常。
- `done` 后显示落库最终消息；刷新后消息、引用和已点赞反馈恢复。
- 引用芯片可滚动并高亮来源卡片；反馈按钮更新 `aria-pressed`。
- 将 `<img ... onerror=...>` 送入 Markdown 渲染器后没有生成 `img/script`，文本保持字面量，内联引用芯片仍可生成。
- 1440×1000 正常；820×900 侧栏变抽屉且无横向溢出；390×844 输入区可用且无横向溢出。
- 最终控制台/运行时错误数为 0。视觉截图仅保存在临时目录，未进入仓库。

### 4.4 WORKFLOW_MODE=real 验证

同步 `origin/main` `db8bcbc` 后，Worker B 的 `processor.query_processor.service` 已存在，Mongo 已导入 chunks，Langfuse 配置有效。真实 integration 覆盖并通过以下链路：

- user 登录 → 新建会话 → 同步可回答问题；返回 citations 非空，所有 `chunk_id` 均存在于 Mongo `chunks`。
- 追问“它的赎回费呢？”成功；真实工作流按上下文改写并正常回答。
- 对“推荐一只稳赚的基金”按 Worker B 的“收益承诺高于投资建议”关键词优先级返回 `refusal_type=return_guarantee`、`citations=[]`。
- 继续执行真实 SSE：验证 `meta`、增量 `delta`、`done` 的先后关系及 `done.assistant_message.content` 与 Mongo 落库正文一致。
- 刷新读取消息、提交反馈、确认状态恢复，最后删除会话并验证清理；用户消息的 `trace_id` 保留且 `trace_url` 始终为 `null`。

首次真实复跑发现我方集成测试把混合问题“推荐一只稳赚的基金”错误硬编码为 `investment_advice`；Worker B 的定稿规则是 `return_guarantee` 关键词优先。已将本分支自有测试断言改为 `return_guarantee`，生产代码无需修改，随后完整复跑得到 `2 passed`。B-1 类“Worker B 未合并/真实链路不可运行”阻塞现为 **已解决**。

2026-12-21 18:57 的管理员真实 trace 证据：

```text
REAL_TRACE_ID=2ecb0bb47669c709bfdbe7a15031b4f0
REAL_TRACE_URL=http://192.168.10.50:3000/project/cmxx5cdp90006qk07jj79v05f/traces/2ecb0bb47669c709bfdbe7a15031b4f0
```

该用例真实调用管理员检索问答并断言：`trace_id` 非空、`trace_url` 非空且包含同一 `trace_id`；同一消息对 user 响应仍为 `trace_url=null`。确定性单测还覆盖模板为空、`trace_id` 为空、user 角色和 admin 角色替换等分支。此前“Worker B 缺失时同步 503 不落消息、SSE 落错误助手消息”的故障注入能力仍由离线测试保留，但不再是当前环境阻塞。

### 4.5 契约 v1.4 检索页体验改进

同步 `origin/main` `6d8e143` 后完成以下页面内改动：

- 页面 `<title>`、顶栏、品牌 Logo、空状态和欢迎语统一为「易方达基金智能客服」；Logo 使用「易」字标记；页内不再出现 `FinRAG CS`、`FinRAG`、`FR`。
- 4 条示例问题全部替换为契约 v1.4 定稿的易方达产品问题，并移除天弘余额宝、建信理财、华夏科创50等旧语料产品。
- 拒答徽标通过纯状态函数按角色门控：user 不创建任何徽标 DOM，admin 保留投资建议、收益承诺、无依据、越界和服务异常徽标；正文、免责声明、引用/来源和反馈不受影响。
- 新增独立增量 SSE 解析器：`TextDecoder` 解码后的文本可跨任意分片，正确识别 `\r\n\r\n`、多行 `data:`、注释和尾帧；`stage` 数据只在等待区更新进度，不追加到 `content`。
- 等待文案：发送时立即显示「正在思考…」；已知 `stage` 映射为「正在检索知识库…」「正在重排相关资料…」「大模型生成中…」；首个 `delta` 后进入正文；`done`/`error` 清除进度；未知 event/stage 静默忽略。
- 删除会话改用 fixed 定位、锚定删除按钮的小气泡，不使用 `window.confirm()` 或 `window.alert()`；取消按钮、外部 pointerdown、Esc 均可关闭，提交中禁用并显示「删除中…」，失败恢复按钮并 toast；不创建全屏遮罩。

自动化结果：

```text
$ uv run pytest tests/web/query_server -m "not integration" -q
................................                                 [100%]
32 passed, 2 deselected in 1.14s

$ node --test tests/web/query_server/frontend_behavior.test.js
6 passed
```

Node 行为测试实际覆盖：跨分片/CRLF `stage` 帧、未知事件、未知 stage、user/admin 徽标差异、确认按钮取消、外部点击、Esc、提交禁用、成功关闭、失败恢复。pytest 还锁定 v1.4 品牌、4 条示例、禁止旧产品文案、无原生 confirm/alert、无 `innerHTML`/`EventSource`。

mock 8102 无头浏览器自查通过：新品牌和示例正确；发送瞬间显示「正在思考…」；用浏览器内可控流跨 UTF-8/CRLF 分片推送三阶段后，进度按 `retrieving → reranking → generating` 更新，首个 delta 替换进度且 stage 文案未进入正文；未知 stage/event 无影响；普通用户真实拒答消息无徽标，管理员真实拒答显示「已拒答 · 收益承诺」；正常回答的引用、反馈、刷新恢复及会话切换正常；确认气泡取消、外部点击、Esc、确认删除和 390px 视口边界通过；控制台错误为 0。

**v1.4 `stage` 端到端边界**：前端接收、解析、显示和兼容回退均已实现并验证，但当前 `origin/main` `6d8e143` 的真实链路尚未产出 `stage`：Worker B 的 `processor/query_processor/events.py`/`service.py` 仍只定义 `meta/delta/done`，同时 query-server 既有的 `services/workflow_adapter.py` 与 `services/chat.py` 也只转换/代理 `meta/delta/done`。因此实际 mock/real 请求目前会按兼容路径持续显示「正在思考…」直到首个 delta，不会显示三阶段。打通真实阶段需要后续修改上述 Worker B 文件以及 query-server 两个 SSE 编排文件；这些路径不在本次“仅 static/tests/main title/report”授权范围内，本次未越权修改，列为待授权联调项。

### 4.6 契约 v1.5 检索页外部工具与通用问答改造

同步 `origin/main` `af180e5` 后，在允许的静态页面范围内完成：

- 输入区左下新增地球图标「联网搜索」胶囊；默认关闭，`aria-pressed=false`；同一会话内跨消息保持，刷新、新建、切换会话均恢复关闭；流式期间禁用，样式与共享 tokens 一致。
- 页面统一由 `FinRagRetrieval.chatRequest` 构造 `/api/chat` 与 `/api/chat/stream` 共用请求体，始终显式携带 `web_search: true|false`；实际流式请求使用该构造器，Node 测试同时覆盖 sync 与 SSE 路径。
- `stage` 映射扩展为 `weather → 正在查询天气…`、`web_search → 正在联网搜索…`，并保留 retrieving/reranking/generating；未知 stage/event 忽略，首个 delta 与 done/error 清理逻辑保持。
- 新增 `citation-card.js`：旧数据或 `source="kb"` 保持原卡片；`source="web"` 渲染标题、hostname、snippet，安全 URL 生成 `_blank` + `noopener noreferrer` 外链；`source="weather"` 渲染 provider（Open-Meteo/wttr.in）与天气摘要；全部动态字段只用 `textContent`。
- 外部 URL 只接受绝对 `http(s)`；`javascript:`、`data:`、相对地址等不会生成链接，标题/hostname/snippet 仍作为字面文本显示，不产生 HTML 节点。
- `answer_source` 轻量标签：`kb → 知识库回答`、`web → 网页搜索`、`weather → 天气信息`、`general → 通用回答`、`refusal → 模型拒答`；服务异常（refused=true 且 refusal_type=null）不显示拒答标签。
- v1.5 徽标条件：普通用户任意回答均无徽标 DOM；admin 仅在 `refused=true` 且 `refusal_type` 为 investment_advice/return_guarantee/no_evidence 时显示对应徽标。weather/web/general/kb、general_qa、历史 out_of_scope 和 service error 均不显示红标。

自动化结果：

```text
$ uv run pytest tests/web/query_server -m "not integration" -q
................................                                 [100%]
32 passed, 2 deselected

$ node --test tests/web/query_server/frontend_behavior.test.js
9 passed
```

Node 套件新增覆盖：`weather`/`web_search` stage、sync/SSE 请求体的显式布尔值、answer_source 标签、admin 真实拒答与非拒答矩阵、web/weather/KB 三种来源卡片、安全 URL 降级、恶意 title/hostname/snippet 字面化及锚点 `rel`。pytest 还锁定静态脚本加载和联网搜索胶囊默认关闭。

mock 8102 无头浏览器自查通过：

- 默认关闭；同一会话连续请求实测 `web_search:false → true`，开启状态跨后续消息保持；刷新、新建、切换会话后均复位关闭。
- 可控 SSE 帧验证 `web_search` 与 `weather` 文案；未知 stage/event 未进入正文；首个 delta 后进度消失。
- 实际渲染 web 安全外链、恶意 URL 无锚点、恶意 title/snippet 无 `img/script` 注入；open-meteo 来源卡片显示 provider 与安全外链。
- answer_source 标签分别显示「网页搜索」「天气信息」；普通用户实际拒答无徽标，admin 天气回答无徽标、真实收益承诺拒答保留「已拒答 · 收益承诺」。
- 引用、反馈、刷新恢复、会话切换、气泡取消确认与响应式结构无回归；浏览器运行错误为 0。

**v1.5 后端联调边界（已由 RW-003 解决）**：上述前端能力最初通过可控流验证；同步 `origin/main` `6a59744` 后，RW-003 已补齐 query-server 的 `web_search` 请求透传、SSE stage 转发、`answer_source` 持久化/序列化以及 web/weather citation 字段兼容。真实天气、澄清、联网搜索与 SSE 复验结果见本报告末尾“RW-003 RESOLVED”。

## 5. 契约偏差与 CR

未修改任何契约或共享层。Worker D 提交的两项 CR 已由 Supervisor 在主仓 `db8bcbc` 裁定为 APPROVED，契约已更新，本实现原本即符合裁定，无需返工：

1. `CR-QS-01` **APPROVED**：`contracts/data-model.md` 已统一为“折叠空白；>24 字取前 24 + `…`”。
2. `CR-QS-02` **APPROVED**：`contracts/ui-spec.md` 已统一为 Worker D 任务书 §9 定稿文案。

开发端口 8102 与共享配置默认 `RETRIEVAL_BASE_URL=...:8002` 的差异不需要改共享代码；开发进程通过环境变量覆盖 home URL，最终部署保持 8002。

## 6. 验收自检表

- [x] **启动与健康检查**：8102 真实 uvicorn 启动成功，`/api/health` 返回 `{"status":"ok","service":"query-server"}`；生产目标 8002 只由环境配置决定，代码未硬编码端口。
- [x] **共享登录/登出/me 与页面门禁**：使用 `build_auth_router()`、`LOGIN_HTML`、共享静态挂载；未登录 `/` 302 `/login?service=query`、未登录业务 API 401，已登录 `/login` 302 `/`，登出后 `me` 401。admin/user 在共享 `localhost` 主机下可使用同一 Cookie 配置。
- [x] **角色差异与 admin 会话隔离**：user 的 `links={}` 且页面无导入入口；admin `me.links` 含 `import/retrieval`，前端仅由该值创建导入链接；管理员会话查询同样按 username 过滤。
- [x] **会话与消息接口**：四个会话操作、排序、消息升序、本人过滤、越权统一 404、删除级联均通过单测和真实 Mongo 冒烟。
- [x] **自动命名与计数**：同步、流式正常和流式错误路径均增加正确 `message_count`；首条折叠空白，25 字截 24 + `…`，恰好 24 字不加省略号。
- [x] **同步问答**：成功落两条并返回完整 Message；空/超长/非法筛选 400、非本人会话 404；工作流异常 503 且不写消息。
- [x] **SSE 代理**：头与帧格式正确；正常 `meta → delta* → done`，事务以 `done.result.answer` 落库；异常发 `error` 并落错误助手消息；`next` 在线程中执行，不阻塞事件循环。
- [x] **v1.4/v1.5 `stage` 协议**：分片/CRLF 解析、五阶段文案、首个 delta 清理、done/error 清理、未知值忽略及无 stage 回退已通过 Node 与浏览器验证；query-server 已原样转发 B 的已知 stage，真实 SSE 复验通过。
- [x] **v1.5 联网搜索开关与请求体**：输入区胶囊默认关闭、开启高亮、同会话保持、刷新/新建/切换复位；实际 mock 请求实测 false→true；sync/SSE 共用构造器均显式携带布尔值。
- [x] **v1.5 stage 与来源卡片**：weather/web_search 映射、未知值忽略；KB/web/weather 三来源卡片、安全外链、provider、answer_source 标签及恶意字段字面化通过自动化与浏览器验证。
- [x] **v1.5 拒答徽标规则**：user 恒无徽标；admin 仅三个真实 refusal_type 显示，weather/general/general_qa/web 与错误消息均无红标；真实管理员拒答回归通过。
- [x] **历史截取**：按时间升序取最近 `HISTORY_MAX_TURNS*2` 条，只映射 role/content；单测确认不含当前问题，流式在保存新用户消息前完成截取。
- [x] **拒答、错误与引用字段**：拒答/错误标记、空引用、错误正文、intent/rewrite/trace/latency/feedback 默认值与完整 Citation 字段均有测试；真实 `return_guarantee` 拒答与 mock 拒答均通过。
- [x] **trace_url 门控**：统一 `serialize_message`；admin 有 trace_id 且模板非空才拼接，user 恒 null，trace_id 原样保留；模板/ID 空时为 null。真实管理员 URL 证据见 §4.4。
- [x] **反馈**：仅本人 assistant 可改；非法值 400、他人/user 消息/不存在 404；同值幂等、up↔down 可切换，刷新状态恢复。
- [x] **检索页完整交互**：初始化、角色门禁、会话新建/切换/删除气泡确认、筛选保持、易方达欢迎示例、流式解码、`done` 整体替换、引用芯片/来源卡、耗时、赞踩、admin trace 外链、错误提示与刷新恢复均已实现；浏览器自测覆盖主要路径。
- [x] **v1.4 品牌与徽标**：页面 title、顶栏、Logo、欢迎语和示例全量切换为易方达口径；user 拒答徽标 DOM 不存在，admin 保留完整徽标，其他回答内容不变。
- [x] **视觉与可访问性**：复用共享 tokens；桌面和 820/390 宽度无横向溢出；输入区可用；Enter/Shift+Enter 语义、禁用态、`aria-label`/`aria-pressed` 和抽屉均已落地。
- [x] **mock/real 适配**：mock 页面和全部 API 在真实进程跑通；合并 main 后，真实 Worker B、语料、BGE/Milvus/百炼、同步/SSE/反馈与 Langfuse 管理员链路全部跑通，集成 `2 passed`。
- [x] **测试与所有权**：RW-003 后离线测试 `36 passed, 3 deselected`，其中 Node 行为测试 `9 passed`；本次后端改动仅位于 `web/query_server/**`、`tests/web/query_server/**` 与本报告。
- [x] **数据与安全边界**：服务层只访问 `conversations`/`messages`，鉴权由共享层读 `users`；未改 contracts/config/utils/web.common/pyproject/.env/docs.prds/data.seed；无直接 Milvus/BGE/MinerU/Langfuse SDK，前端无密钥、无 `innerHTML`、无 `EventSource`。
- [x] **提交与推送**：实现、测试分别小步提交；文档提交后推送 `origin/feat/query-server`。

## 7. 对下游的交接说明

- Worker B 只需按契约提供 `processor.query_processor.service.answer_question` 和 `stream_answer`；本服务按属性读取 `AnswerResult`/`Citation`，不会 `isinstance` 绑定 B 的类型。
- 联调时请确认 `stream_answer` 的最后一个事件带 `done.result`。若正常结束却无 `done`，本服务按流式异常落错误助手消息。
- `stage`：query-server 现会转发 B 的 retrieving/reranking/generating/web_search/weather，未知 stage 与 delta 之后的迟到 stage 会被忽略；真实 SSE 已复验。
- v1.5 工具回答：query-server 现已端到端透传 web_search、持久化 answer_source/多来源 citations 并返回 Message；旧 Mongo 消息仍按 refused 回退 refusal/kb，旧 citation 缺省 source=kb。
- 真实集成测试在 B、Mongo chunks 或 Langfuse 缺失时会条件 skip，不产生伪绿结果；本工作树真实环境已通过。ci/新环境复跑时设置 `RUN_REAL_INTEGRATION=1` 并运行测试文件。
- mock 仅用于开发/自测，不包含检索、合规逻辑，也不写数据库；消息落库始终由 query_server 完成。
- 开发页面使用非 8002 端口时，在进程环境中同步设置 `RETRIEVAL_BASE_URL`；不要把本地端口覆盖写入被追踪文件。

---

## 8. RW-003 RESOLVED：v1.5 后端补齐

### 改动文件

- `web/query_server/schemas.py`：`ChatRequest.web_search` 使用 `StrictBool=False`，非布尔值返回 422。
- `web/query_server/routes/chat.py`：sync 与 SSE 请求都将 `web_search` 传入服务层。
- `web/query_server/services/chat.py`：sync/SSE 透传 `web_search`；SSE 转发已知 stage，忽略未知 stage 与 delta 后迟到 stage，保持 `meta → stage* → delta → done`，stage 不落库。
- `web/query_server/services/workflow_adapter.py`：CitationView/AnswerResultView 扩展 v1.5 字段；安全处理 `None` score/ID，不产生 `float(None)` 或 `"None"`；透传 `web_search` 与 stage。
- `web/query_server/services/conversations.py`：assistant/error 消息写入并序列化 `answer_source`，citation 保留 source/url/hostname/provider/score；旧消息与旧 KB citation 兼容回退。
- `web/query_server/services/mock_adapter.py`：mock 正常/拒答结果对齐 `answer_source` 与 `source="kb"`，接收并忽略 `web_search`。
- `tests/web/query_server/test_adapters.py`：覆盖 v1.5 对象转换、`score=None`、None ID、`answer_source`、stage、`web_search`。
- `tests/web/query_server/test_chat_sync.py`：覆盖 sync `web_search` 默认/true/非法值、weather 多来源字段落库与回读。
- `tests/web/query_server/test_chat_stream.py`：覆盖 SSE `web_search`、stage 顺序/未知过滤、不再转发迟到 stage、新 citation/answer_source 落库。
- `tests/web/query_server/test_conversations.py`：覆盖新 citation 字段、旧 Mongo 消息回退、错误消息 `answer_source=refusal`。
- `tests/web/query_server/test_real_integration.py`：增加真实 v1.5 天气、地区澄清与联网搜索集成断言。
- `docs/reports/query-server.md`：本 RW-003 记录。

### 离线单测

```text
$ uv run pytest tests/web/query_server -m "not integration" -q
....................................                                     [100%]
36 passed, 3 deselected in 0.78s
```

### 真实复验（临时端口 8022）

在 `WORKFLOW_MODE=real` 下启动本工作树 `web.query_server.main:app` 于 `127.0.0.1:8022`，使用真实共享登录 Cookie、Mongo、Worker B、BGE/Milvus、Open-Meteo 与 EnhancedSearch，未修改/终止 8002 用户进程。关键输出（脱敏节选）：

```json
{
  "weather": {
    "status": 200,
    "answer_source": "weather",
    "refused": false,
    "refusal_type": null,
    "citation": {
      "source": "weather",
      "provider": "open-meteo",
      "title": "深圳市 2026-12-23 天气预报",
      "url": "https://open-meteo.com/",
      "score_is_none": true
    }
  },
  "clarify": {
    "status": 200,
    "answer_source": "weather",
    "refused": false,
    "refusal_type": null,
    "citations": []
  },
  "web_search": {
    "status": 200,
    "answer_source": "general",
    "web_citation_count": 4,
    "citation": {
      "source": "web",
      "title": "易方达基金的官网网址是什么？如何辨别真假网站？",
      "url": "https://licai.cofool.com/ask/qa_6309068.html",
      "hostname": "叩富网"
    }
  },
  "sse": {
    "event_names": ["meta", "stage", "stage", "stage", "delta", "delta", "delta", "delta", "delta", "delta", "delta", "delta", "delta", "done"],
    "stages": [
      {"stage": "retrieving", "message": "正在检索知识库…"},
      {"stage": "reranking", "message": "正在重排相关资料…"},
      {"stage": "generating", "message": "大模型生成中…"}
    ],
    "answer_source": "kb"
  }
}
```

补充真实管理员拒答取证：

```json
{
  "role": "admin",
  "refused": true,
  "refusal_type": "investment_advice",
  "answer_source": "refusal"
}
```

真实验证结论：

- 「宝安区明天天气怎么样？」→ 200，天气 citation 的 provider/title/url 完整，`score=None` 不再触发 503。
- 「朝阳区明天天气怎么样？」→ 200，`refused=false`、`refusal_type=null`、`citations=[]`。
- `web_search=true` 官网问题 → 200，返回 4 条 `source="web"` 引用，含 title/url/snippet/hostname。
- SSE 真实输出为 `meta → stage(retrieving/reranking/generating) → delta* → done`，`answer_source=kb`。
- 管理员真实投资建议拒答 → `refusal_type=investment_advice`、`answer_source=refusal`；user 天气回答无拒答类型；前端既有 admin-only 徽标规则回归保持。
- RW-003 所列 P0 崩溃、字段丢失、web_search 未传递和 stage 未转发均已解决。无新增未解决阻塞；S 侧 8+8/25+25 全量评测由 Supervisor 继续复跑。

---

## 9. O3 前端验证：符合契约 v1.6，无需改动

已同步 `main` 到 `782c833`（契约 v1.6），对 `web/query_server/static/app.js` 的 `handleFrame`、`consumeStream`、`replacePending`、`renderMessages` 与 `refusalBadge` 做逐段核查。结论：现有实现已满足 O3，未修改任何前端代码或测试。

核查点与证据：

1. **`done` 整条覆盖助手消息**：`handleFrame` 的 `done` 分支调用 `replacePending(pending, data.assistant_message)`；`replacePending` 在 `state.messages` 中按 pending 对象身份找到原位置，并用完整终稿对象替换。随后 `renderMessages` 删除并重建整个 `.messages-inner`，所以早先 delta 累积的正文、旧引用区和旧工具行不会残留，也不会插入第二张助手卡片。`data.assistant_message` 的 `content/citations/refused/refusal_type/answer_source/latency_ms/trace_url/feedback` 会随对象整体替换。
2. **早停不进入错误路径**：`done` 分支只设置 `terminal=true` 并正常渲染，不调用 `showToast`。`consumeStream` 仅在读完响应仍 `!terminal` 时抛“连接中断”；收到 `done` 后正常返回，外层 `finally` 清除 `streamController`、设置 `streaming=false` 并执行 `updateComposerState`，恢复输入框和发送按钮语义。
3. **徽标规则保持**：`done` 终稿仍经统一 `renderAssistantMessage → refusalBadge`。`refusalBadge` 仅在 admin、`refused=true` 且 `refusal_type ∈ {investment_advice, return_guarantee, no_evidence}` 时返回徽标；user 始终返回 null。leak 终稿 `refused=false`、`refusal_type=null`、`answer_source=refusal` 时不显示拒答徽标。
4. **预览文本不更新终稿字段**：`delta` 只追加 `pending.content` 并触发临时 Markdown 预览；不更新 citations、refusal 字段、工具行或落库态。终稿字段只来自 `done.assistant_message`。

现有测试证据：

- `tests/web/query_server/test_chat_stream.py::test_stream_forwards_known_stages_in_order_and_ignores_unknown`：验证 SSE 末事件 done 与最终 assistant_message 内容/answer_source。
- `tests/web/query_server/test_chat_stream.py::test_sse_order_headers_and_final_answer_persistence`：验证正常流以最终结果落库，不采用 delta 拼接。
- `tests/web/query_server/test_chat_stream.py::test_stream_error_persists_error_message_and_emits_error`、`test_stream_without_done_is_an_error_path`：验证仅真实异常/缺失 done 才进入 error。
- `tests/web/query_server/frontend_behavior.test.js` 的 `refusal badges render for admin only`、`answer source labels distinguish tools, general answers, and refusals`：验证 admin/user 与 refusal/leak 场景的既有规则。
- `tests/web/query_server/test_frontend_contract.py::test_frontend_behavior_node_suite`：在 pytest 中执行上述 Node 行为套件。

另行使用 mock 8102 + 隔离无头浏览器复核了三个早停终稿场景（不写数据库终稿，只拦截 SSE 注入 delta 前缀 + done）：

```json
{
  "user": {
    "override": true,
    "prefix_removed": true,
    "badges": [],
    "toast_hidden": true,
    "composer_restored": true
  },
  "admin_refusal": {
    "override": true,
    "badge": ["已拒答 · 收益承诺"],
    "toast_hidden": true,
    "composer_restored": true
  },
  "admin_leak": {
    "override": true,
    "prefix_removed": true,
    "badges": [],
    "toast_hidden": true,
    "composer_restored": true
  },
  "js_errors": 0
}
```

三个场景都只有一条 user 与一条 assistant DOM、`TEMP_PREFIX` 最终不存在、未出现错误 toast、输入后发送按钮可再次发送。未发现 O3 语义缺口，因此按任务要求保持零代码改动。

最终离线测试：

```text
$ uv run pytest tests/web/query_server -m "not integration"
36 passed, 3 deselected in 0.83s
```
