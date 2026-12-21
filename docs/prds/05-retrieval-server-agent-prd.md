# 05 · Worker D 任务书：检索服务端（`web/query_server`）

> 项目：`finance-rag-cs`（金融产品智能客服 RAG 系统）　｜　角色：**Worker D · 检索服务端开发智能体**
> 文档版本：**v1.2**（2026-12-21）　｜　工作目录：`D:/liboratory/AiSoft/WorkBuddy/space/GitHub/finance-rag-cs`（你的工作树目录由 Orca 创建）
> 你只拥有 `web/query_server/**`、`tests/web/query_server/**`、`docs/reports/query-server.md`、`docs/change-requests/query-server.md`。**不改其他任何路径**，不直接改 `contracts/`、`config/`、`utils/`、`web/common/`、`pyproject.toml`、`.env`、`data/seed`、`docs/prds`。

---

## 0. 开工前必读

1. 本文件。
2. 仓库 `main` 上的 `contracts/data-model.md`、`contracts/api.md`、`contracts/ui-spec.md`；共享层 `config/settings.py`、`utils/mongo_utils.py`、`web/common/auth.py`、`web/common/static/*`、`.env.example`。
3. `docs/prds/00-master-prd.md` 第 3–7 章（尤其 3.3 Langfuse 与前端关系）。
4. `docs/reports/supervisor.md` Phase 0 记录。
5. 旧工程 `D:/2_study/ai全能开发/step4/ragproject/web/api/query_service.py`、`web/page/chat.html` 可只读参考（仅看风格，新项目接口契约以本 PRD 为准）。

---

## 1. 你的使命

交付 `web/query_server/`：**面向所有已登录用户（user 与 admin）**的 FastAPI 应用（`uvicorn web.query_server.main:app`，本机默认 `:8002`，工作树开发用 `8102`）+ 原生 HTML/CSS/JS 检索页。负责：复用 `web/common/auth.py` 的登录鉴权、会话与消息持久化、流式问答转发（SSE）、反馈、管理员 `trace_url` 拼装、适配层（`WORKFLOW_MODE=real|mock`）。

**成功标准**：`user` 登录后能新建/切换/删除会话，流式提问看到逐字回答、引用芯片与来源卡片、拒答徽标、赞/踩，刷新后恢复，无导入入口；`admin` 登录后额外看到「知识库导入」与每条回答的「查看链路 ↗」（外链跳 Langfuse）；`WORKFLOW_MODE=mock` 时无需 Worker B 可用即可完整演示页面与 API；切 `real` 后与 Worker B 的 `processor.query_processor.service` 无缝对接。

---

## 2. 范围与非范围

| 做 | 不做 |
|---|---|
| `web/query_server/` FastAPI 应用 + 静态页（检索页；登录页用共享的） | 意图/改写/检索/生成/合规逻辑（Worker B） |
| 复用 `web/common/auth.py`（登录/登出/me、`require_user`、`LOGIN_HTML`） | 重新实现 JWT/bcrypt/登录接口/登录页 |
| 会话/消息/反馈的 Mongo 落库与归属校验 | 文档导入、上传、删除（Worker C） |
| `/api/chat` 同步问答 + `/api/chat/stream` SSE 代理 | 直接调 BGE / Milvus / 百炼 / MinerU / Langfuse SDK |
| 历史截取、自动命名、`trace_url` 拼装（仅 admin） | 评测脚本（supervisor） |
| 适配层 real / mock（`services/workflow_adapter.py`、`services/mock_adapter.py`） | 修改共享层/契约/依赖（缺能力走 CR） |

---

## 3. 所有权、Git 与分支

- 分支：`feat/query-server`（Orca 工作树，从 `main` Phase 0 提交切出）。
- 你拥有的路径（只提交这些）：
  ```text
  web/query_server/**
  tests/web/query_server/**
  docs/reports/query-server.md
  docs/change-requests/query-server.md
  ```
- 提交规范（`feat(query_server): ...`）；提交前 `git status` 自查无越界/无 `.env`/无临时文件。开发启动：`uv run uvicorn web.query_server.main:app --host 127.0.0.1 --port 8102`（避开 Worker C 的 8101；`.env` 是工作树本地副本可改端口，不提交）；最终 `main` 用 `8002`。
- 不改 `pyproject.toml` / `utils/` / `config/` / `web/common/`；需要变更写 `docs/change-requests/query-server.md`，等 supervisor 在 `main` 处理，再 `git merge main`。
- 返工：合并 `main` 获取 `docs/rework/query-server.md`，修复后在报告写 `RW-xxx RESOLVED`；提交推送。
- 完成后写 `docs/reports/query-server.md`，提交并 push 分支，等 supervisor 评审合并。

### 建议结构

```text
web/query_server/
├── __init__.py
├── main.py                 # FastAPI、lifespan（Mongo ping/建索引、适配层检查）、include_router(build_auth_router())、
│                           #   挂载 /static/common 与 /static、页面与业务路由、/api/health
├── routes/
│   ├── __init__.py
│   ├── pages.py            # GET /login（共享登录页 + 已登录 302 /）、GET /
│   ├── conversations.py    # /api/conversations*
│   └── chat.py             # /api/chat, /api/chat/stream, /api/messages/{id}/feedback
├── services/
│   ├── __init__.py
│   ├── conversations.py    # 会话 CRUD、归属校验、自动命名、消息读写、序列化（含 trace_url）
│   ├── chat.py             # 同步/流式编排：校验、历史截取、落库、SSE 封装
│   ├── workflow_adapter.py # 按 WORKFLOW_MODE 选 real/mock
│   └── mock_adapter.py
├── schemas.py              # Pydantic 请求模型（chat、feedback）与校验
└── static/
    ├── index.html
    ├── app.css             # 检索页样式（引用 /static/common/base.css tokens）
    ├── app.js              # 会话/筛选/SSE/反馈/渲染
    └── markdown.js         # 轻量安全 Markdown 渲染器
```

---

## 4. 共享层用法（不要重复实现）

- `from config.settings import settings`：端口/URL、`MONGO_*`、`HISTORY_MAX_TURNS`、`LANGFUSE_TRACE_URL_TEMPLATE`、`WORKFLOW_MODE` 等。
- `from utils.mongo_utils import get_mongo_client, get_collection`：`users`（只读校验由共享 auth 完成）、`conversations`、`messages`；**不读写** `documents`/`import_tasks`/`chunks`/Milvus/MinIO。
- `from web.common.auth import (build_auth_router, require_user, get_optional_user, home_url, build_links, LOGIN_HTML, SHARED_STATIC_DIR)`：
  - `app.include_router(build_auth_router())` 提供 `/api/auth/login|logout|me`（admin 的 `home` 指向 `IMPORT_BASE_URL/`；user 指向 `RETRIEVAL_BASE_URL/`；`links` admin 含 `import`+`retrieval`，user 为 `{}`）。
  - `app.mount("/static/common", StaticFiles(directory=SHARED_STATIC_DIR), name="common-static")`。
  - `GET /login`：已登录（任意角色）→ 302 `/`；未登录 → `FileResponse(LOGIN_HTML)`。`GET /`：未登录 302 `/login`；已登录返回 `static/index.html`。
  - 业务 API 依赖 `user: CurrentUser = Depends(require_user)`：未登录 401 `{"detail":"未登录或登录已过期"}`（共享层抛出）。
- 启动 `lifespan`：`get_mongo_client().admin.command("ping")` 失败 fail fast；幂等建索引：`conversations (user_id asc, updated_at desc)`、`messages (conversation_id asc, created_at asc)`、`users.username` unique（幂等）；校验 `WORKFLOW_MODE in ("real","mock")`。**不连 Milvus/Langfuse**（避免服务端强依赖）。
- `GET /api/health`（免登录）→ `{"status":"ok","service":"query-server"}`。

---

## 5. 数据责任（MongoDB）

- 负责 `conversations`、`messages`；只读 `users`（共享 auth）；不碰其他集合与 Milvus/MinIO。
- 时间全部存 UTC aware `datetime`；API 输出 ISO 8601 UTC `Z`。
- `conversations`：
  ```json
  {"_id": "<uuid4().hex>", "user_id": "<username>", "title": "新对话", "message_count": 0,
   "created_at": "<UTC>", "updated_at": "<UTC>"}
  ```
- `messages`：
  ```json
  {"_id": "<uuid4().hex>", "conversation_id": "...", "user_id": "<username>",
   "role": "user|assistant", "content": "...",
   "citations": [{"index":1,"chunk_id":"...","doc_id":"...","filename":"...","title":"...",
                  "product_name":"...","product_type":"...","risk_level":"...",
                  "section_path":"...","snippet":"...","score":0.93}],
   "refused": false, "refusal_type": null, "intent": "product_qa|null",
   "rewritten_query": null, "trace_id": null, "latency_ms": null,
   "feedback": null, "created_at": "<UTC>"}
  ```
  - 用户消息：`citations=[]`、`refused=false`、`refusal_type=null`、`intent=null`、`rewritten_query=null`、`trace_id=null`、`latency_ms=null`、`feedback=null`。
  - `feedback`：`"up" | "down" | null`；`refusal_type`：`investment_advice` / `return_guarantee` / `no_evidence` / `out_of_scope` / `null`。
- **归属校验**：会话与消息的所有查询/更新/删除都必须带 `user_id == 当前用户`；不属于当前用户的会话/消息统一 404 `{"detail":"会话不存在"}` / `{"detail":"消息不存在"}`（不暴露存在性）。管理员也只能看自己的会话。

---

## 6. 适配层（并行开发关键）

```python
# services/workflow_adapter.py
@dataclass
class CitationView:
    index: int; chunk_id: str; doc_id: str; filename: str; title: str
    product_name: str; product_type: str; risk_level: str; section_path: str
    snippet: str; score: float

@dataclass
class AnswerResultView:
    answer: str
    refused: bool
    refusal_type: str | None
    citations: list[CitationView]
    rewritten_query: str
    intent: str
    trace_id: str | None
    latency_ms: int
    model: str

def answer_question(question, history=None, filters=None, user_id=None, conversation_id=None) -> AnswerResultView: ...
def stream_answer(question, history=None, filters=None, user_id=None, conversation_id=None) -> Iterator[dict]:
    # {"type":"meta","intent":...,"rewritten_query":...,"refused":...}
    # {"type":"delta","text":"..."}
    # {"type":"done","result": AnswerResultView}
```

- `real`：函数内**懒加载** `from processor.query_processor.service import answer_question as _answer, stream_answer as _stream, RetrievalPipelineError`；按属性把对方 `AnswerResult`/`Citation` 转成 `*View`（不 `isinstance` 依赖对方类型）；`stream_answer` 把 `done` 事件里的 `result` 也转换后再产出；`ImportError` 抛 `RuntimeError("检索工作流模块未就绪：...")` 由调用方转 503 / SSE error。
- `mock`（`services/mock_adapter.py`，仅开发/自测）：不访问任何外部服务。问题含「推荐」「该不该」「能不能买」→ 投资建议拒答话术；含「保本」「稳赚」→ 收益承诺拒答话术；否则固定回答（含 `[1]` 引用）+ 1 条假 `CitationView`（`chunk_id="mock:0000"`、filename「示例基金产品资料概要.pdf」、section_path「产品概况 > 费率结构」、snippet 等），`trace_id=None`、`model="mock"`、`latency_ms=350`；`stream_answer` 先 `meta`、把回答切 8–12 字一片 yield `delta`（可 `time.sleep(0.03)`）、最后 `done`；拒答路径 `meta(refused=true)` → 单个 `delta` → `done`。不写任何存储（落库由服务层完成）。
- 路由/服务层不得出现 `if WORKFLOW_MODE == "mock"` 分支；只在适配层入口切换。联调验收必须 `WORKFLOW_MODE=real`。

---

## 7. 核心业务规则

### 7.1 历史截取与改写输入

- 每次提问前，读取该会话已有消息按 `created_at` 升序，取最近 `settings.HISTORY_MAX_TURNS * 2` 条（默认 12 条 = 6 轮），映射 `[{"role": m["role"], "content": m["content"]}]`。
- **不包含**本次新问题；不把 citations 放进 history。
- 流式路径：必须在保存新用户消息**之前**完成历史截取；非流式路径在调用工作流前截取。

### 7.2 输入校验

- `question`：`strip()` 后长度 1–1000；空 → 400 `{"detail":"问题不能为空"}`；超长 → 400 `{"detail":"问题过长（最多 1000 字）"}`；传给工作流的是 `strip()` 后的问题。
- `filters`：可省略/`null`/`{}`；可含 `product_type`、`risk_level`（值可为 null/缺省）；有值时必须在合法枚举内：`product_type ∈ {现金管理类, 固收类, 混合类, 权益类, 其他}`、`risk_level ∈ {R1, R2, R3, R4, R5, 未知}`；非法 → 400 `{"detail":"筛选条件不合法"}`；传给工作流时只保留有值的键。
- `conversation_id`：必须存在且 `user_id == 当前用户`，否则 404 `{"detail":"会话不存在"}`。

### 7.3 自动命名

- 创建时 `title="新对话"`、`message_count=0`。
- 某会话第一条消息（`message_count == 0`）为 `question` 时：`title = collapse_ws(question)`，长度 >24 → 前 24 字符 + `"…"`，否则原样；后续消息不再改标题。
- `message_count` 每写入一条消息 `+1`（用户/助手/错误助手都算）；`updated_at` 每次写消息时更新为当前 UTC。

### 7.4 同步问答 `POST /api/chat`

请求 `{"conversation_id": str, "question": str, "filters": {"product_type": str|null, "risk_level": str|null} | 省略}`。
1. 校验登录、body、会话归属、filters、question。
2. 取最近 12 条历史。
3. `await asyncio.to_thread(adapter.answer_question, question, history=history, filters=norm_filters, user_id=username, conversation_id=conversation_id)`。
4. 适配层/工作流异常 → 记日志 → **503** `{"detail":"服务暂时不可用，请稍后重试。"}`；不写任何消息。
5. 成功：`now=utcnow()`；写用户消息（`created_at=now`）与助手消息（`created_at=now + 1ms` 或保证排序稳定）；更新会话：首条设标题、`$inc message_count by 2`、`updated_at=now`。
6. 响应 200：`{"conversation_id","user_message": Message,"assistant_message": Message,"updated_title"}`；`Message` 见 8.2。

### 7.5 流式问答 `POST /api/chat/stream`（SSE）

请求同 7.4；响应 `text/event-stream; charset=utf-8`，头加 `Cache-Control: no-cache`、`X-Accel-Buffering: no`、`Connection: keep-alive`。
1. 校验（401/400/404 以普通 JSON 返回，**不进入 SSE**）。
2. 取历史（最近 12 条，排除本次新问题）。
3. 保存用户消息（预生成 `user_message_id`，`created_at=now`），更新会话标题（首条时）、`message_count += 1`、`updated_at`。
4. 预生成 `assistant_message_id`。
5. 返回 `StreamingResponse`，生成器按序发：

| 事件 | data（JSON） | 说明 |
|---|---|---|
| `meta` | `{"conversation_id","user_message_id","assistant_message_id"}` | 首事件 |
| `delta` | `{"text":"..."}` | 逐增量透传工作流 `delta` |
| `done` | `{"assistant_message": Message, "conversation": {"id","title","message_count","updated_at"}}` | 正常结束（含拒答/无依据/闲聊） |
| `error` | `{"detail":"服务暂时不可用，请稍后重试。","assistant_message": Message}` | 异常结束，随后关闭流 |

SSE 帧：`event: <name>\ndata: <json ensure_ascii=False>\n\n`；每个事件立即 `yield`。
6. **正常 `done`**：取 `result` → 写助手消息：`content=result.answer`、`citations`、`refused`、`refusal_type`、`intent`、`rewritten_query`、`trace_id`、`latency_ms`、`feedback=null`、`created_at=now`；更新会话 `$inc message_count by 1`、`updated_at=now`；序列化助手 `Message`（按当前用户角色拼 `trace_url`）与会话后发 `done`。**必须以 `result.answer` 作为落库正文**（不要用 delta 累积文本，工作流后处理可能替换为零引用拒答话术）。
7. **异常处理**（工作流异常、适配层导入失败、迭代中途异常）：记日志；写错误助手消息：`content="抱歉，服务暂时不可用，请稍后重试。"`、`citations=[]`、`refused=true`、`refusal_type=null`、`intent=null`、`rewritten_query=null`、`trace_id=null`、`latency_ms=从请求开始到异常的毫秒数`、`feedback=null`、`created_at=now`；更新会话 `$inc message_count by 1`、`updated_at`；发 `event: error`，`data={"detail":"服务暂时不可用，请稍后重试。","assistant_message": Message}`；关闭流。
8. 实现提示：工作流 `stream_answer` 是同步生成器（内部阻塞调用本地 BGE/百炼）；用 `asyncio.to_thread(next, iterator, sentinel)` 逐事件拉取（或在同步生成器中由 FastAPI 线程池迭代），避免阻塞事件循环；`finally` 关闭 iterator。客户端断开时捕获异常并停止迭代（可接受不写半截助手消息）。

### 7.6 `trace_url` 拼装（Langfuse 与前端的关系）

- 前端**不接 Langfuse SDK、不接触任何 Langfuse key**；它只渲染后端给的链接。
- `serialize_message(doc, viewer_role)`：
  ```python
  trace_url = None
  if viewer_role == "admin" and doc.get("trace_id") and settings.LANGFUSE_TRACE_URL_TEMPLATE:
      trace_url = settings.LANGFUSE_TRACE_URL_TEMPLATE.replace("{trace_id}", doc["trace_id"])
  ```
- 所有接口（会话消息、同步问答、SSE `done`/`error`）中的 Message 都走同一序列化函数；user 角色 `trace_url` 恒 `null`（`trace_id` 字段保留原值）；模板为空/`trace_id` 为空时为 `null`。
- 模板形如 `http://192.168.10.50:3000/project/<project_id>/traces/{trace_id}`（自托管 Langfuse 格式）；点击后在新标签打开 Langfuse 页面（首次需登录 Langfuse 自己的账号）。

### 7.7 反馈 `POST /api/messages/{message_id}/feedback`

- Body `{"value": "up" | "down"}`；其他值 → 400 `{"detail":"反馈值不合法"}`。
- 只允许当前用户自己的 **assistant** 消息：`messages.find_one_and_update({"_id": message_id, "user_id": username, "role": "assistant"}, {"$set": {"feedback": value}})`；未命中 → 404 `{"detail":"消息不存在"}`。
- 200 `{"ok": true, "feedback": "up"|"down"}`；重复点同一值幂等；允许 up↔down 切换。

---

## 8. HTTP API 规格（全部需登录，除 `/api/health` 与 `/login`）

### 8.1 会话接口

| 方法 | 路径 | 行为 |
|---|---|---|
| GET | `/api/conversations` | 200 `{"items":[{id, title, message_count, updated_at, created_at}]}`，仅本人，`updated_at` 降序。 |
| POST | `/api/conversations` | 201 新建空会话 `{id, title:"新对话", message_count:0, created_at, updated_at}`；不限制空会话数量。 |
| GET | `/api/conversations/{id}/messages` | 归属校验 → 200 `{"conversation":{"id","title"}, "items":[Message...]}`（按 created_at 升序）；不存在/非本人 404 `{"detail":"会话不存在"}`。 |
| DELETE | `/api/conversations/{id}` | 归属校验 → 删会话 + 其全部消息 → 200 `{"ok": true}`；非本人 404。 |

### 8.2 Message JSON（所有接口统一）

```json
{
  "id": "<message _id>", "role": "user|assistant", "content": "...",
  "citations": [{"index":1,"chunk_id":"...","doc_id":"...","filename":"...","title":"...",
                 "product_name":"...","product_type":"...","risk_level":"...",
                 "section_path":"...","snippet":"...","score":0.93}],
  "refused": false, "refusal_type": null, "intent": "product_qa",
  "trace_id": "abc123", "trace_url": "http://...（仅 admin 且有 trace_id 与模板；否则 null）",
  "latency_ms": 2410, "feedback": null, "created_at": "2026-12-21T07:30:00Z"
}
```

### 8.3 问答与反馈

| 方法 | 路径 | 行为 |
|---|---|---|
| POST | `/api/chat` | 同步问答，见 7.4；异常 503 `{"detail":"服务暂时不可用，请稍后重试。"}`。 |
| POST | `/api/chat/stream` | SSE，见 7.5。 |
| POST | `/api/messages/{message_id}/feedback` | 见 7.7。 |

### 8.4 错误约定

401 `{"detail":"未登录或登录已过期"}`；404 具体资源文案；400 见 7.2/7.7；503 见 7.4；500 通用中文不暴露堆栈；FastAPI 422 可保留但前端兼容显示通用提示。

---

## 9. 检索页前端规格（`web/query_server/static/`，原生 HTML/CSS/JS）

> 所有动态内容（消息、引用、文件名、会话标题）必须转义或用 `textContent`；**禁止**未转义拼接 `innerHTML`。引用 `/static/common/base.css` 的 tokens/公共样式，自己的 `app.css` 只写检索页布局。

**初始化**
- `GET /api/auth/me` → 401 跳 `/login`；渲染用户名与角色（管理员/普通用户）；admin 渲染 `知识库导入 ↗`（`href=me.links.import`）；user **不渲染**导入链接（DOM 中不存在）。
- `GET /api/conversations`：非空默认选中第一个（最近更新）并加载消息；为空显示空状态。退出：POST `/api/auth/logout` → `/login`。

**布局**
- 顶栏：品牌「FinRAG CS · 智能客服」+ 导航 `智能问答`（激活）+（admin）`知识库导入 ↗`；右侧 `{username} · {角色}`、`退出登录`。
- 左侧会话栏（约 260px）：`＋ 新建对话` 主按钮；会话列表（标题单行省略、短时间、悬浮删除按钮）；当前高亮；空列表「还没有会话」。删除 `confirm("确定删除该会话？")` → DELETE → 若删的是当前会话切到列表第一个或空状态。
- 主区顶部筛选条：`产品类型` 下拉（全部/现金管理类/固收类/混合类/权益类/其他）、`风险等级` 下拉（全部/R1/R2/R3/R4/R5/未知）、`清除筛选`；「全部」不发该字段；页面生命周期内保持，刷新重置。
- 消息滚动区（自适应、自动滚底）；底部输入区：自适应高度 textarea（最多约 5 行，placeholder「请输入您想了解的产品问题，例如：XX 基金的管理费是多少？」）、`发送` 按钮（流式期间禁用显示「生成中…」）；Enter 发送、Shift+Enter 换行；空输入禁用发送。

**空状态**：欢迎语「您好，我是金融产品智能客服」+ 说明「我可以基于知识库为您查询银行理财与公募基金产品的费率、风险等级、投资范围、申赎规则等信息，所有回答均附来源与免责声明。」+ 4 个示例问题按钮（文案由 `contracts/ui-spec.md` 给定，点击即发送）。

**消息渲染**
- 用户消息：右对齐主色气泡（纯文本保留换行）。
- 助手消息：左对齐白卡片：
  - 正文用 `markdown.js` 轻量安全渲染：先整体 HTML 转义，再支持段落/换行、`**加粗**`、`` `行内代码` ``、围栏代码块、无序/有序列表、引用块 `>`（免责声明样式）、标题 `#`；禁止原始 HTML 透传。引用标记 `[n]`（n 在 citations 中）渲染为可点击芯片 `<button class="cite-chip" data-idx="n">[n]</button>`（用 DOM API 创建/绑定）。
  - 流式过程中只渲染累积文本（`[n]` 暂为普通文本），显示光标或「生成中…」；**收到 `done` 后必须用 `assistant_message.content` 整体重渲染正文、引用区、徽标、元信息与反馈**。
  - 引用区（有 citations 时）：标题「参考来源（n）」+ 每条卡片：`[index]`、`filename`、`product_name`（不同时）、`section_path`、`风险等级`、`snippet`；点正文芯片滚动并高亮对应卡片（`highlight` 类 1.5s 后移除）。
  - 拒答徽标：`investment_advice`→「已拒答 · 投资建议」、`return_guarantee`→「已拒答 · 收益承诺」、`no_evidence`→「无依据 · 未作答」、`out_of_scope`→「越界问题 · 已拒答」、`null` 且 `refused=true`→「服务异常」；无拒答不显示。
  - 底部元信息行：`耗时 {latency_ms/1000 保留 1 位}s`；**admin 且 `trace_url` 非空**显示 `<a href=trace_url target="_blank" rel="noopener">查看链路 ↗</a>`；user 不渲染该元素。
  - 反馈：所有助手消息底部 `赞` / `踩`（active 高亮当前 `feedback`）；点击调反馈接口更新本地状态；失败 toast。

**发送与 SSE 解析**
- 发送：trim 非空 → 若 `activeConversationId == null` 先 `POST /api/conversations` → 追加用户气泡 + pending 助手气泡 → 清空输入框、禁用发送 → `fetch('/api/chat/stream', {method:'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify({conversation_id, question, filters})})`。
- 非 2xx：解析 `detail`（401 → `/login`；404 会话不存在可刷新列表；其他 toast + pending 气泡显示错误文本）。
- 读取 `response.body.getReader()` + `TextDecoder('utf-8', {stream:true})`，按空行分隔 SSE 帧（兼容 `\r\n`），解析 `event:` / `data:`，`JSON.parse(data)`：
  - `meta`：记录 `assistant_message_id`（其余可忽略）；
  - `delta`：`text` 追加到当前助手累积文本并重渲染正文；
  - `done`：用 `data.assistant_message` 替换当前气泡（正文/引用/徽标/元信息/反馈状态）；用 `data.conversation` 更新标题并静默 `GET /api/conversations` 刷新排序；恢复发送按钮；
  - `error`：用 `data.assistant_message` 渲染错误气泡（缺失则显示 `detail` 文本）+ 错误 toast；刷新会话列表；恢复发送按钮。
- 网络中断/解析异常：pending 气泡显示「连接中断，请检查服务后重试」+ toast；恢复按钮；不伪造落库消息。
- 切换/新建会话时用递增 `streamToken` 忽略旧流后续事件，避免串台。

**展示**：会话侧栏时间今天 `HH:mm` 否则 `MM-DD`（ISO 转本地）；视觉按 `contracts/ui-spec.md` 与共享 `base.css`；≥1024 正常，<900 会话栏可折叠/抽屉，不横向溢出、输入可用。

---

## 10. 配置、依赖与运行

- 配置只用 `config.settings.settings`；不硬编码端口/地址/密钥；不直接读 `.env`。
- 依赖统一在根 `pyproject.toml`（fastapi[standard]、pymongo、PyJWT/bcrypt 等已在）；不写 requirements.txt；缺包走 CR。
- 启动（仓库根）：`uv run uvicorn web.query_server.main:app --host 127.0.0.1 --port 8002`（工作树开发用 `--port 8102`）。
- Python 3.11 兼容。

---

## 11. 测试要求

- 离线单测（`uv run pytest tests/web/query_server -m "not integration"`，FastAPI `TestClient` + 替身/临时 Mongo，不依赖 Milvus/BGE/百炼）：
  - 鉴权与门禁：`/api/conversations` 未登录 401；`GET /` 未登录 302 `/login`；`GET /login` 已登录 302 `/`。
  - 会话 CRUD 与归属：A 用户无法读/删 B 的会话与消息（404）；删除级联；排序。
  - 同步聊天（mock 适配器或 monkeypatch）：成功落两条消息、自动标题（24 字 + `…`）、`message_count` 递增、字段完整；失败 503 且不落消息；filters 非法/问题空/超长 400。
  - SSE（mock 适配器）：事件顺序 `meta → delta+ → done`；构造「delta 文本与最终 answer 不同」的假适配器验证服务端以 `result.answer` 落库；异常路径发 `error` 且落错误助手消息、`message_count` 正确；401/400/404 在 SSE 前返回 JSON。
  - `trace_url`：仅 admin 拼出且模板替换正确；user 为 null；模板/ trace_id 为空为 null。
  - 反馈：仅本人 assistant 可改；非法值 400；非本人/不存在 404；up↔down。
  - Message 序列化字段与 UTC `Z` 格式。
- 集成测试（`-m integration`，按条件 skip）：
  - `WORKFLOW_MODE=real`：`user` 登录 → 新建会话 → 同步可回答问题（citations 非空且 chunk_id 在 Mongo `chunks` 存在）→ 追问 → 拒答题 → 刷新读消息 → 反馈 → 删除会话；`admin` 登录 → `trace_url` 非空且格式正确；`user` 的 `trace_url=null`。
  - SSE 端到端：首字延迟、delta 拼接、done 最终消息一致。记录结果到报告。

---

## 12. 验收清单（逐项自检，写入 `docs/reports/query-server.md`）

- [ ] 仓库根 `uv run uvicorn web.query_server.main:app --host 127.0.0.1 --port 8002` 可启动；`/api/health` 返回 `{"status":"ok","service":"query-server"}`。
- [ ] 登录/登出/me 用共享层；`/login` 用共享登录页；未登录访问 `/` 302 `/login`；已登录访问 `/login` 302 `/`；Cookie 与导入服务共享（同主机 localhost 跨端口免登录）。
- [ ] `user` 登录 → 检索页无导入入口；`admin` 顶栏有「知识库导入 ↗」（href 来自 `me.links.import`）；admin 会话同样仅本人可见。
- [ ] 会话接口四个 + 消息接口字段/排序/归属校验（404）/删除级联正确。
- [ ] 自动命名（首条 24 字 + `…`）与 `message_count` 更新正确（同步/流式/错误路径一致）。
- [ ] `/api/chat`：成功落两条消息并返回完整响应；校验失败 400；会话不存在 404；工作流异常 503 且不落消息。
- [ ] `/api/chat/stream`：SSE 帧格式正确；顺序 `meta → delta* → done`；正常以 `result.answer` 落库并在 `done` 返回完整消息与会话；异常发 `error` + 错误助手消息并落库；流式不阻塞事件循环。
- [ ] 历史截取：最近 6 轮、时间升序、只含 role/content、不含当前问题；流式路径在存用户消息前截取。
- [ ] 拒答/无依据消息字段正确落库并返回；引用字段完整。
- [ ] `trace_url` 仅 admin 拼装、user 恒 null；`trace_id` 保留；模板为空时均 null。
- [ ] 反馈接口：仅本人 assistant、up/down 切换、非法值 400、非本人 404。
- [ ] 检索页完整实现第 9 节（初始化/顶栏角色差异/会话侧栏/筛选器/空状态示例问题/流式发送/SSE 解析/引用芯片与来源卡片/拒答徽标/耗时与链路入口 admin/赞踩/错误处理/刷新恢复）；`done` 后整体替换正文；动态内容防 XSS；无 Node 构建依赖。
- [ ] 视觉符合 `contracts/ui-spec.md` 与共享 `base.css`；≥1024 正常，窄屏不横向溢出；Enter/Shift+Enter 正确；流式期间发送禁用。
- [ ] `WORKFLOW_MODE=mock` 页面全流程可演示（含流式、引用卡片、拒答演示）；`real` 模式真实调用 `processor.query_processor.service` 并跑通（或记录 B 未就绪/语料未导入的阻塞）。
- [ ] 离线单测通过；集成测试记录结果（附样例输出与一个真实 `trace_url` 检查）；`git diff --name-only` 只含所有权路径。
- [ ] 未写其他集合/未直接访问 Milvus/BGE/MinerU/Langfuse；未改共享层/契约/`pyproject.toml`/`.env`；未打印密钥。
- [ ] 分支已提交并推送；`docs/reports/query-server.md` 已写。

---

## 13. 协作与交付

- 开始：读契约与共享层 → 确认在 `feat/query-server` 分支 → 用 mock 适配器先跑通页面与接口。
- 契约/共享层缺口：写 `docs/change-requests/query-server.md`；依赖未就绪（B 未合并、语料未导入）先用 mock 推进并记录。
- 返工：合并 `main` 获取 `docs/rework/query-server.md`，修复后在报告写 `RW-xxx RESOLVED`。
- 完成：写 `docs/reports/query-server.md`（模板同 Worker A），附 mock 与 real 验证结果、SSE 事件样例、页面自测说明；提交推送分支。

---

## 14. 禁止事项与常见坑

- 不重新实现 JWT/bcrypt/登录接口/登录页：一律用 `web/common/auth.py` 与共享静态文件；缺能力走 CR。
- 不在服务端做检索/生成/合规判定/引用重编号（全由 `processor.query_processor` 负责）；你只转发、落库、序列化。
- 不在路由层写 `if WORKFLOW_MODE == "mock"` 分支；只在适配层入口切换。
- **流式落库正文必须用 `done.result.answer`，不能用 delta 累积文本**；前端 `done` 时必须用 `assistant_message.content` 覆盖气泡。
- SSE 里 `delta` 只发文本增量；`done`/`error` 后必须结束生成器；开始流之前的校验错误以普通 JSON 返回。
- 用户消息与助手消息写入顺序/`created_at` 保证消息列表升序稳定（助手时间晚于用户）。
- 历史截取不要包含新问题、不要包含刚保存的用户消息。
- 所有会话/消息查询必须带 `user_id` 过滤，不能只按 `_id` 查。
- `trace_url` 绝不能在 user 角色响应里出现（序列化层按 viewer_role 判定，不靠前端隐藏）；`trace_id` 保留原值。
- 流式读取用 `fetch` + `ReadableStream` + `TextDecoder`（不要用 `EventSource`，它只支持 GET）；处理跨 chunk 半截帧与 `\r\n`。
- Markdown 先转义再做受控替换；引用芯片用 DOM API/数字索引，绝不把消息内容拼进 `innerHTML`。
- 切换/新建会话用 `streamToken` 丢弃旧流事件，避免消息串台。
- 前端不引入任何 Langfuse SDK/密钥；只渲染后端返回的 `trace_url`。
- 开发工作树用 `8102`，别和 Worker C 抢端口；`.env` 不提交。
- 不要用 Python 3.12+ 独有语法。
