# Query Server 交付报告

> 分支：`feat/query-server`｜日期：2026-12-21｜角色：Worker D
>
> 实现提交：`96b0431`（应用与页面）、`c3a1dfa`（离线与集成测试）。本文档和 CR 单独提交。

## 1. 交付摘要

已交付 `web/query_server` FastAPI 应用和原生 HTML/CSS/JS 检索页，完整复用 `web/common/auth.py` 与共享登录页。会话、消息、历史截取、自动命名、反馈、归属校验、同步问答及 SSE 代理均由本服务实现，只有 admin 会在 Message JSON 中取得 `trace_url`，user 恒为 `null`。适配层只在入口按 `WORKFLOW_MODE` 选择 mock/real；mock 全流程已通过真实 uvicorn + Mongo + 无头浏览器验证，real 模式的懒加载、转换和受控失败已验证。当前分支未合并 Worker B，真实检索端到端及真实 Langfuse trace 仍需在 B/语料/Langfuse 就绪后复跑。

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
    ├── markdown.js                   # 仅用 DOM API 的受限 Markdown 渲染器
    └── favicon.svg                   # 避免浏览器默认 favicon 404 的轻量图标

tests/web/query_server/
├── conftest.py                       # 临时内存 Mongo 替身、认证依赖替身、SSE 解析助手
├── test_pages_auth.py                # 页面门禁、共享静态资源、角色 me/links
├── test_conversations.py             # CRUD、排序、归属、404、级联、序列化与 trace_url
├── test_chat_sync.py                 # 同步成功/失败、校验、历史、筛选、自动命名
├── test_chat_stream.py               # SSE 顺序、最终答案落库、异常、前置校验与角色 trace_url
├── test_feedback.py                  # 本人 assistant 限制、400/404、幂等与 up/down 切换
├── test_adapters.py                  # mock 行为和合成 real service 对象转换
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

当前分支没有 `processor/query_processor/service.py`。以 `WORKFLOW_MODE=real` 启动 8102 后，适配层正确懒加载并记录不含密钥的缺失模块错误；HTTP 行为为：

```json
{
  "sync_status": 503,
  "messages_after_sync": 0,
  "stream_events": ["meta", "error"],
  "persisted_messages": 2,
  "error_refused": true
}
```

同步失败严格满足“不落消息”；SSE 失败持久化用户消息和错误助手消息，最终会话计数一致。另用合成 `processor.query_processor.service` 模块验证了 `AnswerResult`/`Citation` 按属性转换、`done.result` 转换以及真实模式入口，不依赖对方 dataclass 类型判断。真实数据、真实 BGE/Milvus/百炼与真实 Langfuse trace 的端到端结果待 Worker B 合并、语料导入和 Langfuse 配置补齐后复跑；集成测试已就绪。

`trace_url` 的确定性单测样例为：模板 `http://langfuse.local/project/p1/traces/{trace_id}`、`trace_id=trace-123` 时 admin 得到 `http://langfuse.local/project/p1/traces/trace-123`，user 同消息得到 `null`；模板为空或 trace_id 为空均为 `null`。本工作树尚无真实 trace_id，因此未伪造“真实 trace_url”结果。

## 5. 契约偏差与 CR

未修改任何契约或共享层。已在 `docs/change-requests/query-server.md` 提交两项对齐请求：

1. `CR-QS-01`：`contracts/data-model.md` 的标题规则写为 ≤30 字符，与 Worker D 任务书/总 PRD 的“24 字符 + `…`”不一致；实现遵循后者。
2. `CR-QS-02`：`contracts/ui-spec.md` 的空列表、欢迎语、品牌和拒答徽标文案与 Worker D 任务书定稿不同；实现遵循任务书。

开发端口 8102 与共享配置默认 `RETRIEVAL_BASE_URL=...:8002` 的差异不需要改共享代码；开发进程通过环境变量覆盖 home URL，最终部署保持 8002。

## 6. 验收自检表

- [x] **启动与健康检查**：8102 真实 uvicorn 启动成功，`/api/health` 返回 `{"status":"ok","service":"query-server"}`；生产目标 8002 只由环境配置决定，代码未硬编码端口。
- [x] **共享登录/登出/me 与页面门禁**：使用 `build_auth_router()`、`LOGIN_HTML`、共享静态挂载；未登录 `/` 302 `/login?service=query`、未登录业务 API 401，已登录 `/login` 302 `/`，登出后 `me` 401。admin/user 在共享 `localhost` 主机下可使用同一 Cookie 配置。
- [x] **角色差异与 admin 会话隔离**：user 的 `links={}` 且页面无导入入口；admin `me.links` 含 `import/retrieval`，前端仅由该值创建导入链接；管理员会话查询同样按 username 过滤。
- [x] **会话与消息接口**：四个会话操作、排序、消息升序、本人过滤、越权统一 404、删除级联均通过单测和真实 Mongo 冒烟。
- [x] **自动命名与计数**：同步、流式正常和流式错误路径均增加正确 `message_count`；首条折叠空白，25 字截 24 + `…`，恰好 24 字不加省略号。
- [x] **同步问答**：成功落两条并返回完整 Message；空/超长/非法筛选 400、非本人会话 404；工作流异常 503 且不写消息。
- [x] **SSE 代理**：头与帧格式正确；正常 `meta → delta* → done`，事务以 `done.result.answer` 落库；异常发 `error` 并落错误助手消息；`next` 在线程中执行，不阻塞事件循环。
- [x] **历史截取**：按时间升序取最近 `HISTORY_MAX_TURNS*2` 条，只映射 role/content；单测确认不含当前问题，流式在保存新用户消息前完成截取。
- [x] **拒答、错误与引用字段**：拒答/错误标记、空引用、错误正文、intent/rewrite/trace/latency/feedback 默认值与完整 Citation 字段均有测试；正常工作流拒答由 mock 和 SSE 冒烟覆盖。
- [x] **trace_url 门控**：统一 `serialize_message`；admin 有 trace_id 且模板非空才拼接，user 恒 null，trace_id 原样保留；模板/ID 空时为 null。
- [x] **反馈**：仅本人 assistant 可改；非法值 400、他人/user 消息/不存在 404；同值幂等、up↔down 可切换，刷新状态恢复。
- [x] **检索页完整交互**：初始化、角色门禁、会话新建/切换/删除确认、筛选保持、欢迎示例、流式解码、`done` 整体替换、引用芯片/来源卡、拒答徽标、耗时、赞踩、admin trace 外链、错误提示与刷新恢复均已实现；浏览器自测覆盖主要路径。
- [x] **视觉与可访问性**：复用共享 tokens；桌面和 820/390 宽度无横向溢出；输入区可用；Enter/Shift+Enter 语义、禁用态、`aria-label`/`aria-pressed` 和抽屉均已落地。
- [x] **mock/real 适配**：mock 页面和全部 API 在真实进程跑通；real 懒加载、对象转换、缺失模块 503/SSE error 已验证。真实 B/语料/Langfuse 端到端受外部合并状态阻塞，已写成条件 skip 集成测试并在本报告记录。
- [x] **测试与所有权**：离线 28 项通过，集成 2 项按条件 skip；改动路径仅 `web/query_server/**`、`tests/web/query_server/**`、本报告和 Worker D CR。
- [x] **数据与安全边界**：服务层只访问 `conversations`/`messages`，鉴权由共享层读 `users`；未改 contracts/config/utils/web.common/pyproject/.env/docs.prds/data.seed；无直接 Milvus/BGE/MinerU/Langfuse SDK，前端无密钥、无 `innerHTML`、无 `EventSource`。
- [x] **提交与推送**：实现、测试分别小步提交；文档提交后推送 `origin/feat/query-server`。

## 7. 对下游的交接说明

- Worker B 只需按契约提供 `processor.query_processor.service.answer_question` 和 `stream_answer`；本服务按属性读取 `AnswerResult`/`Citation`，不会 `isinstance` 绑定 B 的类型。
- 联调时请确认 `stream_answer` 的最后一个事件带 `done.result`。若正常结束却无 `done`，本服务按流式异常落错误助手消息。
- 真实集成测试会在 B、Mongo chunks、Langfuse 未就绪时 skip，不产生伪绿结果。环境齐备后设置 `RUN_REAL_INTEGRATION=1` 并运行测试文件。
- mock 仅用于开发/自测，不包含检索、合规逻辑，也不写数据库；消息落库始终由 query_server 完成。
- 开发页面使用非 8002 端口时，在进程环境中同步设置 `RETRIEVAL_BASE_URL`；不要把本地端口覆盖写入被追踪文件。
