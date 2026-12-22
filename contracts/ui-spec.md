# contracts/ui-spec.md — 页面与交互规格（v2.3）

> 冻结版本：**v2.3**（2026-12-22）。新增 guest 能力门 UI：assistant Message `login_required=true` 时渲染中性登录卡片和「去登录」按钮；其余 v2.1/v2.0/v1.6 交互继续有效。原生 HTML / CSS / JS。
> 共享样式 `web/common/static/base.css` 定义设计 tokens 与公共组件；页面自己的 `app.css` 只写页面特有布局，**必须**先引入 `/static/common/base.css`。
> 安全底线：所有动态内容（文件名、标题、消息、引用、会话标题、报错文案）用 `textContent` / `createElement` 渲染；Markdown 渲染先整体转义再解析受限语法；**禁止**把用户输入或模型输出直接拼进 `innerHTML`。

---

## 0. 品牌规范（v1.4）

- **界面品牌统一为「易方达基金智能客服」**：所有页面 `<title>`、顶栏品牌、登录页品牌、空状态欢迎语、示例问题中不再出现 `FinRAG CS` / `FinRAG` / `FR` 字样（仓库名、PRD 文档代号不改；主题色保持现有蓝色 tokens 不变）。
- 浏览器 `<title>`：登录页「易方达基金智能客服 · 登录」；导入页「易方达基金智能客服 · 导入工作台」；检索页「易方达基金智能客服」。
- Logo：登录页与顶栏/空态使用「易」字标记或简洁图形（圆角主色块内「易」），**不使用 `FR`**。
- 页面知识库范围文案围绕易方达基金 8 只产品（见 `data/seed/manifest.json` 与《产品目录与能力说明》），示例问题与欢迎语不再出现旧产品（天弘余额宝 / 建信理财 / 华夏科创50 / 招商白酒 / 兴全合润 等）。

---

## 1. 设计 tokens（`web/common/static/base.css` 已实现）

| Token | 值 | 用途 |
|---|---|---|
| `--color-primary` | `#1D4ED8` | 主色（按钮、链接、选中态、引用芯片） |
| `--color-primary-hover` | `#1E40AF` | 主色 hover |
| `--color-primary-soft` | `#E8EFFD` | 主色浅底 |
| `--color-navy` / `--color-navy-2` | `#0F2547` / `#16325C` | 顶栏海军蓝 |
| `--color-bg` | `#F5F7FB` | 页面背景 |
| `--color-surface` | `#FFFFFF` | 卡片背景 |
| `--color-border` | `#E2E8F0` | 边框/分隔线 |
| `--color-text` / `--color-text-secondary` / `--color-text-muted` | `#0F172A` / `#475569` / `#94A3B8` | 文本层级 |
| `--color-info(-soft)` | `#1D4ED8` / `#E8EFFD` | 状态：进行中（蓝） |
| `--color-success(-soft)` | `#15803D` / `#E7F6EC` | 状态：完成（绿） |
| `--color-danger(-soft)` | `#DC2626` / `#FDECEC` | 状态：失败（红） |
| `--color-queued(-soft)` | `#64748B` / `#EEF2F7` | 状态：排队（灰） |
| `--radius` / `--radius-sm` / `--radius-pill` | `12px` / `8px` / `999px` | 卡片 / 控件 / 徽标圆角 |
| `--shadow-card` / `--shadow-pop` | 见 base.css | 卡片 / 弹窗阴影 |
| `--font-sans` | `"Segoe UI","PingFang SC","Microsoft YaHei",…` | 全局字体 |
| `--font-mono` | `"Cascadia Code","JetBrains Mono",Consolas,…` | 代码/数字 |
| `--header-height` | `56px` | 顶栏高度 |
| `--content-max-width` | `1200px` | 内容最大宽度 |

- 公共类：`.btn` `.btn-primary` `.btn-danger` `.badge` `.badge-info` `.badge-success` `.badge-danger` `.badge-queued` `.form-field`。
- 顶栏：海军蓝背景（`--color-navy`），白色文字，高度 56px，左侧品牌，右侧导航/用户/退出。
- 状态色映射：`queued` 排队灰；`converting/cleaning/metadata/chunking/embedding/indexing/running` 进行中蓝；`completed` 完成绿；`failed` 失败红。
- 拒答徽标色：投资建议/收益承诺用 `badge-warning` 风格（`--color-warning #B45309` / `--color-warning-soft #FDF3E3`），无依据用 `badge-danger`（v1.5：仅 admin 且真实 refusal_type 为三者之一时显示；服务异常错误气泡不显示徽标）。
- 字体大小：`--font-size-xs 12` / `sm 13` / `md 14` / `lg 16` / `xl 20` / `2xl 26`。

---

## 2. 登录页（`web/common/static/login.html` + `login.js`，两服务共用）

视觉：居中卡片（`max-width 400px`，圆角 12px，白底+`--shadow-card`），浅色径向渐变背景。

区块自上而下：
1. 品牌行：方形 Logo「易」（主色圆角块）+ 文字「易方达基金智能客服」。
2. 标题「易方达基金智能客服 · 登录」；副标题由 `?service=import` →「知识库导入后台」，`?service=query` →「智能问答登录」，无参数 →「请使用演示账号登录」。
3. 用户名输入（`autocomplete=username`）、密码输入（`type=password`，`autocomplete=current-password`）。
4. 主按钮「登录」（提交中禁用并显示「登录中…」）。
5. 错误提示区（`role=alert`，红色，登录失败显示后端 `detail`，如「用户名或密码错误」）。
6. 底部小字「演示账号见 README」。**不显示明文密码**。

交互：提交 `POST /api/auth/login`（JSON，`credentials: same-origin`）→ 成功 `location.href = data.home`；失败恢复按钮并显示错误；前端空值提示「请输入用户名和密码」。

---

## 3. 导入页（`web/import_server/static/`，admin 专用，`:8001`）

### 3.1 顶栏与页面布局（v1.4）
- 浏览器标题「易方达基金智能客服 · 导入工作台」。
- 顶栏左：Logo「易」+ 品牌「易方达基金智能客服」+ 导航「导入工作台」；右：`前往检索 ↗`（admin 始终可见，`href="{links.retrieval}/"`，同一 `localhost` 主机名免登录）、`{username} · 管理员`、`退出登录`（`POST /api/auth/logout` → 跳 `/login?service=import`）。
- **布局（v1.4）**：单列纵向，**上「导入工作台」、下全宽「文档列表」**——上部卡片包含上传/粘贴两个页签与任务进度区；下部文档列表卡片占满内容宽度（搜索、状态筛选、刷新、表格、分页）。不再使用左/右分栏。视觉细节（间距、卡片结构、断点）由 Worker C 按 tokens 实现。

### 3.2 上传卡片（两个页签）
- 页签「上传文件」：
  - 拖拽/点击投放区，提示「点击选择文件，或将文件拖拽到此处，也可 Ctrl+V 粘贴剪贴板中的文件」；接受 `.pdf .docx .doc .md .txt`；`<input type="file" multiple accept=".pdf,.docx,.doc,.md,.txt">` 隐藏由投放区触发。
  - 三个入口：点选（click）、拖拽（dragover/drop，阻止浏览器默认打开文件）、`Ctrl+V` 粘贴文件（`paste` 事件读 `clipboardData.files`；若剪贴板只有纯文本且不是文件则在「粘贴文本」页签提示）。
  - 待导入列表：每项显示文件名、大小、可移除（×）；超限/不支持的文件在加入前即标红提示原因。
  - 「开始导入」按钮：组装 `FormData` 字段名 `files`（可重复），`POST /api/documents/upload`；提交中禁用。202 后进入任务进度区并清空待导入列表；400 展开 `errors[]` 逐条显示；409 显示 `detail`。
  - 前端预校验：单文件 ≤20MB、单次 ≤10 个、扩展名白名单（与后端一致；最终以后端为准）。
- 页签「粘贴文本」：
  - 可选「文件名」输入（留空自动 `粘贴文本-YYYYMMDD-HHmmss.md`）、多行文本框（显示字数/上限 200000）、「导入为 Markdown」按钮 → `POST /api/documents/paste`（JSON）。失败显示 `detail`。

### 3.3 任务进度区（页面顶部或上传卡片下方）
- 每个进行中/刚结束的任务一张行卡片：文件名、阶段文案（`message`）、状态徽标、百分比进度条、步骤条。
- 步骤条 6 步：`MinerU 解析`（converting）→ `清洗`（cleaning）→ `元数据`（metadata）→ `分块`（chunking）→ `向量化`（embedding）→ `入库`（indexing）。当前步高亮蓝色，已完成步绿色，未开始灰色；`failed` 当前步红色。
- 失败展示 `error.message`（可读原因）与错误码小字。
- 轮询：每 **1s** `GET /api/tasks/{task_id}`（页面存在进行中任务时持续轮询；全部终态后停止）。`completed`/`failed` 后刷新文档列表（并移除该任务卡片或标记终态）。
- 状态徽标：`queued` 排队中（灰）、`running` 进行中（蓝）、`completed` 已完成（绿）、`failed` 失败（红）。

### 3.4 文档列表
- 工具栏：搜索框（`q`，占位「搜索文件名 / 产品名 / 标题」，回车或 300ms 防抖）、状态筛选下拉（全部 / 排队 / 进行中 / 已完成 / 失败）、「刷新」按钮。
- 表格列：文件名（截断+title）、产品名、类型（product_type）、风险等级、状态（徽标）、分块数、更新时间、操作（查看 / 重新导入 / 删除）。
- 分页：`page`/`page_size`（默认 20），底部「上一页 / 第 x / y 页 / 下一页」。
- 空列表文案：「暂无文档，请先上传或粘贴文本」。
- 操作：
  - 查看 → 打开文档详情弹窗。
  - 重新导入 → **直接** `POST /api/documents/{doc_id}/reimport`（不弹二次确认；仅删除需二次确认，CR-002 裁定）；202 进入进度区并开始轮询；409 显示 `detail`。
  - 删除 → 二次确认（自定义确认 UI，如锚定触发按钮的小气泡或模态框；**不使用原生 `confirm()`**；文案「确定删除《{filename}》？将同时清除其分块、向量与文件，不可恢复。」）；`DELETE /api/documents/{doc_id}`；成功刷新列表；409 显示 `detail`。

### 3.5 文档详情弹窗
- 头部：文件名 + 关闭（×）。
- 元数据区（键值网格）：标题、产品名、产品类型、风险等级、生效日期、文档类型（source_type）、文件类型、文件大小、状态、分块数、创建/更新时间、错误（若 failed）。
- Markdown 预览区：`md_preview` **纯文本安全渲染**（`textContent` + `white-space: pre-wrap`，不解析 HTML），限高滚动。
- Chunk 列表：分页（`GET /api/documents/{doc_id}/chunks?page=&page_size=`，默认 10/页），每项显示 `[chunk_index]`、章节路径、字数、正文（超过 200 字可展开/收起）。
- 底部操作：重新导入、删除、关闭。

### 3.6 响应式底线
- ≥1024px 桌面双栏/表格完整显示；768–1023px 表格横向滚动；<768px 上传卡片单列、表格可横向滚动、弹窗全宽（边距 12px）；顶栏右侧导航不换行溢出（可折叠为图标/省略）。

---

## 4. 检索页（`web/query_server/static/`，guest / user / admin，`:8002`）

> 文案定稿以 `docs/prds/05-retrieval-server-agent-prd.md` §9 为准（CR-QS-02 裁定，v1.3）：如下条目与任务书逐字一致。

### 4.1 顶栏
- 浏览器标题「易方达基金智能客服」。
- 左：Logo「易」+ 品牌「易方达基金智能客服」+ 导航「智能问答」（激活）。
- **v2.0 顶栏角色**：guest 右显示 `登录` 链接（`/login?service=query`），不显示用户名/退出；
  登录 user 显示 `{username} · 普通用户` + `退出登录`；登录 admin 额外显示
  `知识库导入 ↗` 并显示 `{username} · 管理员` + `退出登录`。
- 页面不得显示 `account_id`；前端初始化读取 `/api/auth/me`，`authenticated=false,user=null`
  是正常 guest 状态，**不得跳转登录**。只有用户主动点击「登录」才进入登录页。
- **user 不渲染导入入口**（DOM 中不存在）。

### 4.2 布局
- 左侧会话侧栏（默认宽 260px，可折叠）：`＋ 新建对话` 主按钮；会话列表（标题单行省略、短时间如今天 `HH:mm` 否则 `MM-DD`、悬浮删除按钮）；当前会话高亮；空列表文案「还没有会话」。
- **会话删除确认（v1.4）**：使用**锚定在触发按钮上的小气泡确认**（popover：文本「确定删除该会话？」+「取消」/「删除」按钮），**不使用原生 `confirm()`/`alert()`**；点击外部或按 Esc 关闭；确认后 `DELETE /api/conversations/{id}`，若删的是当前会话切到列表第一个或空状态。
- 右侧主区：筛选条 + 消息区 + 输入区。
- 筛选条（输入框上方，始终可见）：`产品类型` 下拉（全部 / 现金管理类 / 固收类 / 混合类 / 权益类 / 其他）、`风险等级` 下拉（全部 / R1–R5 / 未知）、`清除筛选`；「全部」不发该字段；选择值在页面生命周期内保持（跨多轮提问），刷新重置；随每次提问作为 `filters` 发送。
- **持仓选择器（v2.0）**：仅登录且 `role="user"` 时请求 `GET /api/holdings`。`items` 非空时在
  筛选条区域显示多选 chips（`button` + `aria-pressed`，文字用 `short_name`，`data-code` 用
  `fund_code`）；可多选且默认全不选。每次聊天请求显式发送
  `selected_products: string[]`，按 chips 当前勾选顺序生成。当前会话内保持选择；新建、切换
  会话或刷新后清空。`items=[]`（user2）不显示 chip；guest 不请求/不显示；admin 即使有
  holdings 也不请求/不显示。选择仅作为工作流持仓上下文，问题里明确写另一只基金时仍回答
  该明确基金。

### 4.3 空状态（无消息时）
- 空态 Logo：简洁「易」字标记（主色柔底圆形/圆角块，不用 `FR`）。
- 欢迎语：「您好，我是易方达基金智能客服」；说明文案：「我可以基于知识库为您查询易方达基金产品的费率、风险等级、投资范围、申赎规则等信息，所有回答均附来源与免责声明。」
- 4 个示例问题按钮（点击即发送；**v1.4 定稿，基于 `data/seed/manifest.json` 易方达 8 只产品**）：
  1. `易方达货币A的基金代码、管理费和托管费分别是多少？`
  2. `易方达蓝筹精选混合A的申购费和赎回费规则是怎样的？`
  3. `易方达中国互联网50ETF的风险等级和投资范围是什么？`
  4. `易方达基金智能客服目前收录了哪些产品，可以咨询哪些问题？`

### 4.4 消息区
- 用户消息：右对齐气泡（主色浅底/主色文字）；文本按纯文本渲染（保留换行）。
- 助手消息：左对齐白色卡片（圆角 12px、边框、阴影），结构自上而下：
  0. **转人工建议胶囊（v2.0，位于正文上方）**：仅
     `handoff_suggested=true` 且当前消息尚无 `handoff` 时显示，胶囊样式与天气/联网信息标签
     一致，按钮文字「转人工」，带 `aria-label`。按钮只表示建议，页面不得因此自动请求工单。
     点击后禁用并显示「转接中…」，调用 `POST /api/handoff {conversation_id}`；成功后追加一条
     新的模拟人工 assistant 消息，并把原建议按钮移除/禁用。失败恢复按钮并 toast：不伪称
     已转接。低置信度/普通拒答不出现该按钮。
  1. 正文：Markdown 安全渲染（先整体 HTML 转义；支持段落、换行、标题、列表、加粗、行内代码、引用块；`[n]` 渲染为可点击引用芯片 `<button class="cite-chip">[n]</button>`，点击定位并高亮下方对应来源卡片）。
  2. 来源卡片区（`citations` 非空时）：标题「参考来源（n）」，按 `citation.source` 渲染（v1.5）：
     - `source="kb"`（或缺省，旧数据兼容）：同 v1.4 —— `[n]`、`filename`、`product_name`（与文件名不同时）、`section_path`、风险等级、`snippet`（截断展示 + title 全量）。
     - `source="web"`：`[n]`、`title`（可点击外链 `url`，`target="_blank" rel="noopener"`）、`hostname`（来源站点展示名，如「叩富网」「搜狐基金」；按原文展示即可）、`snippet`；不显示章节/风险等级等 KB 字段。
     - `source="weather"`：`[n]`、`title`、provider 徽标（`open-meteo`→「Open-Meteo」/`wttr.in`→「wttr.in」，可点击 `url` 外链）、`snippet`。
     - `data-idx` 与正文引用芯片对应；点击正文芯片滚动并高亮对应卡片（约 1.5s）。
  3. 底部工具行：拒答徽标（**仅 admin 且真实 `refusal_type ∈ {investment_advice, return_guarantee, no_evidence}` 时渲染**（v1.5）：`investment_advice`→「已拒答 · 投资建议」、`return_guarantee`→「已拒答 · 收益承诺」、`no_evidence`→「无依据 · 未作答」；`out_of_scope` 不再产生（历史数据可兼容映射为「越界问题 · 已拒答」）；**天气/通用/网页/闲聊回答 `refusal_type=null` → 管理员与普通用户都不显示任何拒答徽标（含「无依据 · 未作答」红标）**；`refused=true` 且 `refusal_type=null`（服务异常错误消息）不再渲染「服务异常」徽标（错误气泡本身已表达）；**普通用户（user）不渲染任何拒答徽标，DOM 中不存在**）、耗时「`耗时 {latency_ms/1000 保留 1 位}s`」、`赞` / `踩` 按钮（active 高亮当前 `feedback`；点击 `POST /api/messages/{id}/feedback`，失败提示并回滚）、admin 且有 `trace_url` 时显示 `<a href="{trace_url}" target="_blank" rel="noopener">查看链路 ↗</a>`（**user 不渲染**）。
  4. 免责声明：正文/话术自带或在底部以引用块展示；服务端返回的 `content` 已含 `> 免责声明` 引用块时按 Markdown 渲染（不重复追加）。
- **模拟基金链接（v2.0）**：在来源区后、工具行前，若 assistant Message 的 `fund_links`
  非空，以安全链接列表显示每个 `label`；`a.href=link.url`（仅接受 `/mock/fund/{6位代码}`）、
  `target="_blank"`、`rel="noopener noreferrer"`；名称/标签只用 `textContent/createElement`。
  guest/已持有基金无链接，因此不显示空区。
- **模拟人工卡片（v2.0）**：assistant Message 带 `handoff` 时使用区别于普通回答的卡片，
  明确展示「人工客服（模拟）」、工单号 `ticket_no`、工牌号 `agent_badge_no` 与
  `simulated=true` 的「演示用途」标识；固定正文仍按安全 Markdown/纯文本渲染。不得渲染
  account_id、user_id 或“已接入真实坐席”字样。refresh 后仍保留卡片。
- **未登录能力门卡片（v2.3）**：assistant Message 的 `login_required=true` 时，气泡内渲染中性
  信息卡片，直接显示服务端固定正文「登录后可使用天气查询、通用问答与闲聊等更多功能。请点击
  “去登录”继续。」并显示 `去登录` 链接/按钮，目标固定 `/login?service=query`，同标签页进入
  现有登录流程；不自动跳转、不使用红色拒答样式、不显示引用/来源、拒答徽标、handoff 建议、
  基金链接或赞踩控件。页面只按 `login_required` 布尔字段渲染，不通过文案猜测。
  guest 正常 product_qa/拒答/转人工仍用普通消息卡片与既有 guest 登录提示；登录
  user/user2/admin 永不显示该卡片。旧数据缺省 `login_required=false`，保持原渲染。
- **等待中阶段进度（v1.4，v1.5 扩展）**：流式期间、收到首个 `delta` 之前，助手占位卡片显示阶段进度文案（来自 SSE `stage` 事件的 `message`）：`retrieving` →「正在检索知识库…」、`reranking` →「正在重排相关资料…」、`generating` →「大模型生成中…」、`web_search` →「正在联网搜索…」、`weather` →「正在查询天气…」、v2.0 `handoff` →「正在转接人工客服（模拟）…」；未收到 `stage` 时默认显示「正在生成…」；首个 `delta` 到达后以正文替换进度文案；`done`/`error` 后移除进度文案。关键词转人工可无 delta，`done` 直接显示模拟卡片，不报错、不 toast。未知 `stage` 值或未知 SSE `event` 一律忽略，不报错、不影响流。
- 流式期间：助手占位卡片逐字追加累积文本（`[n]` 暂为普通文本；**v1.6**：`delta` 仅为临时预览文本，不保证通过最终校验，不视为终稿）；发送按钮禁用并显示「生成中…」；输入区禁用；收到 `done` 后整体重渲染（整条替换）。
- **流式解析**：`fetch('/api/chat/stream', {method:'POST', headers:{'Content-Type':'application/json'}, credentials:'same-origin', body})`（body：`{conversation_id, question, filters, web_search, selected_products}`；guest 也发送 `selected_products:[]`）→ 读 `response.body.getReader()`，`TextDecoder` 累积缓冲，按 `\n\n` 切分 SSE 帧，解析 `event:` 与 `data:`（多行 data 拼接）。处理：
  - `meta`：记录 `assistant_message_id`（供反馈按钮使用）；
  - `stage`：更新等待中的阶段进度文案（`data.stage` / `data.message`，见上；best-effort，未知值忽略；不落库）；
  - `delta`：追加文本并触发 Markdown 增量渲染（同时移除阶段进度文案）；**v1.6**：仅临时预览，不视为终稿，不据此更新 `citations`/拒答徽标/工具行/落库态；
  - `done`：**用 `data.assistant_message` 整条替换当前助手消息**——以 `content` 与 `citations` 整体替换气泡正文与来源区，并以最终消息的 `refused`/`refusal_type`/`answer_source`、`latency_ms`、`trace_url`、`feedback` 重渲染底部工具行与拒答徽标（工作流输出守卫早停可能把回答替换为拒答/安全回复；事后 compliance 仍可能把零引用回答替换为无依据拒答）；**替换后不得残留旧预览文本或旧引用区**；更新会话标题/列表与 `message_count`；启用输入；**不弹错误 toast**；
  - `error`：用 `data.assistant_message.content` 渲染错误消息卡片（错误样式；v1.5 起不再渲染拒答/服务异常徽标），启用输入。
  - 非 2xx：解析 JSON `detail` 显示错误提示（如 401 跳登录）。
- **`done` 终稿覆盖（v1.6，O3）**：
  - `delta` 为临时预览文本（可能被输出守卫早停或事后 compliance 替换）；收到 `done` 必须用 `data.assistant_message` **整条替换**当前助手消息（正文 + 来源区 + 底部工具行），不能把 `delta` 拼接结果当终稿，不能在 `done` 后残留旧预览或旧引用。
  - 输出守卫早停不产生 SSE `error` 事件：页面不弹错误 toast、不进入错误态，正常以 `done` 渲染最终拒答/安全回复（或正常回答）。
  - 拒答徽标规则不变：早停 `refusal_type` 为 `investment_advice` / `return_guarantee` 时按既有角色规则显示（仅 admin 且真实 `refusal_type ∈ {investment_advice, return_guarantee, no_evidence}` 时渲染；普通用户恒不渲染）；`leak` 安全回复 `refusal_type=null` → 无拒答徽标。
- **v2.1 重写与赞踩边界**：`raw_question` / `normalized_question` / `rewrite_reason` / `confidence` /
  `safety_flags` 仅供服务端处理器与 Langfuse metadata，页面不得请求、渲染或持久化。赞/踩按钮
  仍保留 active 状态和刷新恢复，但只是页面交互/Mongo `feedback`；不得宣称用于评估，后端也不写
  Langfuse score。
- 刷新/切换会话：`GET /api/conversations/{id}/messages` 恢复消息、引用、拒答徽标、反馈状态、
  `fund_links`、`handoff` 模拟卡片与 admin 的 `trace_url`；不请求/显示 dialogue_state。

### 4.5 输入区
- **联网搜索胶囊按钮（v1.5）**：位于输入框左下角，胶囊样式（`aria-pressed`，active 高亮主色），默认**关闭**；点击切换开/关；页面会话内保持、刷新重置；每次提问随请求体发送 `web_search: true|false`（`/api/chat` 与 `/api/chat/stream` 均携带）。标签文案「联网搜索」。
- 自适应多行文本框（`textarea`，约最多 5 行）；占位「请输入您想了解的产品问题，例如：XX 基金的管理费是多少？」。
- Enter 发送 / Shift+Enter 换行；`发送` 按钮（流式期间禁用显示「生成中…」）；输入为空（去空白）不发送/禁用；>1000 字前端提示「问题过长（最多 1000 字）」。
- 发送时若当前无 `conversation_id`：先 `POST /api/conversations` 新建（201）再发送；会话建立后刷新侧栏；首条问题后自动命名（后端负责，前端用 `done.conversation.title` 更新）。
- v2.0 guest 同样可新建/切换/删除自己的会话，删除仍用气泡确认；cookie 由浏览器自动随
  `credentials:"same-origin"` 发送，前端不读取/写 `finrag_guest`。未登录回答末尾的固定提示由
  服务端 `content` 返回，前端不得再拼一次。

### 4.6 响应式底线
- ≥1024px：侧栏 260px + 主区；768–1023px：侧栏可折叠为抽屉；<768px：侧栏抽屉浮层、消息卡片全宽、筛选条换行、顶栏精简（不溢出）。
- 桌面推荐主区最大宽度 `--content-max-width`（1200px）居中。

### 4.7 模拟基金页 `/mock/fund/{fund_code}`（v2.0）

- 简单独立 HTML，允许匿名直接打开；显示目录中的基金全称、简称/份额、基金代码，
  并以醒目文案标注「本页面仅用于产品演示，不代表真实交易、净值或申购入口。」
- 页面不请求交易、不跳转外网、不引用用户 cookie 内容；未知代码返回 404 页面。
- 只由后端返回静态安全文本；检索页 `fund_links` 点击后新标签打开该站内路径。

---

## 5. 可访问性与文案

- 所有图标按钮带 `aria-label`；弹窗/确认框焦点可关闭（Esc）；按钮 hover/disabled 态清晰。
- 中文字段名与后端枚举对照：`product_type` 直接显示中文枚举值；`risk_level` 显示 `R1`–`R5`/`未知`；`source_type` 可显示为「产品资料概要 / 定期报告 / 招募说明书 / 理财产品说明书 / 风险揭示书 / 其他」。
- 错误文案统一中文、可读、不暴露堆栈；409/400/503 以后端 `detail` 优先。
