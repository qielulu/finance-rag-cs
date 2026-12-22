# contracts CHANGELOG

All contract changes go through a change request (`docs/change-requests/<agent>.md`) reviewed by the supervisor on `main`.
Version bump: minor +0.1 per approved CR; frozen baseline entered at Phase 0.

## v2.4 (2026-12-22) — 多产品客观对比与单选澄清边界（CR-L-Q013-COMPARE-01 APPROVED）

- `contracts/api.md` §2.2「槽位与澄清」与 `contracts/data-model.md` §1.6 补充：
  显式点名 ≥2 只目录基金且包含客观比较语义（区别/不同/差异/对比/比较/相比/分别/各自/
  哪个更/高低/一样吗/是否相同/vs 等）的 `product_qa`，在 `product_qa` 范围内比较客观属性
  （费率、风险等级、投资范围、代码、规则等）时，走正常多产品意图规范化/重写/检索/精排/
  生成路径，返回并列客观信息与可追溯引用；不得进入单选澄清（`ambiguous_product`）早退，
  不得删除任一产品，不得硬编码答案。
- 缺产品、持仓多选且无比较语义、份额歧义、重名区县、天气澄清及其恢复语义保持原行为；
  `pending_clarification.kind` 不新增枚举；多产品对比轮 `pending_clarification=null`、
  `intent=product_qa`、`answer_source=kb`（有引用时）、`refused=false`、`queried_funds`
  可按首次出现列出多款目录基金；显式对比轮不得错误覆盖单产品 `slots.fund_code` 或裁剪
  问题中已显式出现的另一产品。
- 本版不新增 API/SSE 字段、不改前端、不改共享层/配置/数据库 schema；实现由 P1 业务 worker
  在 `processor/query_processor/**` 与对应 tests 完成，并同步更新旧多产品单选澄清断言。

## v2.3 (2026-12-22) — 未登录访问策略（guest 能力门）

- 登录可选与页面匿名访问保持不变；guest 可正常使用 product_qa RAG，但 weather / general_qa /
  small_talk 在意图分类后、进入强制重写/天气/通用/搜索/生成节点前统一短路为固定登录引导。
- 新增 workflow/service 内部 `is_authenticated: bool = True`（query_server 只能由
  RequestIdentity.authenticated 派生）：旧调用默认 true，登录 user/user2/admin 行为完全不变；
  guest 为 false，客户端 body/Message/浏览器字段不可覆盖。
- 新增 `AnswerResult.login_required: bool=False`、assistant Message `login_required` 与
  `answer_source="login_required"`；旧结果/旧消息缺省 false。固定结果：
  `refused=false`、`refusal_type=null`、`citations=[]`、`model="rule"`，固定文案
  「登录后可使用天气查询、通用问答与闲聊等更多功能。请点击“去登录”继续。」。
- guest product_qa/澄清/no_evidence、投资建议/收益承诺标准拒答、handoff 模拟人工保持原语义；
  guest 正常 RAG 末尾既有登录提示不变，`login_required=true` 不再重复追加普通提示。
- SSE 不新增事件/字段：guest 能力门可由 workflow 发出 `meta → 一次规则 delta → done`，
  不产生天气/通用答案或生成 stage，不发 `error`；query_server 正常落库/返回
  `login_required`，旧数据回退 false。Langfuse metadata 增加 `login_required` bool。
- 前端在 `login_required=true` 的 assistant 气泡内显示中性登录引导卡片与「去登录」链接
  `/login?service=query`；无红标、引用、handoff/基金链接或反馈控件。
- 已撤销赞踩 score 的边界继续保持；不恢复 `user_feedback` 写回。

## v2.2 (2026-12-22) — Langfuse 原生 user/session 顶层字段

- Langfuse Python SDK 5.3.0 的 `start_observation` 不接受 `user_id/session_id`
  kwargs；`processor.query_processor.observability.start_trace` 改为使用官方
  `langfuse.propagate_attributes(user_id=..., session_id=...)` 包裹根 observation 创建。
- `user_id`（username 或 `guest:<uuid>`）与 `session_id`（conversation_id）同时作为
  Langfuse trace 顶层原生字段与既有 metadata 字段保留。原生 propagation 不可用或抛异常时
  只记录无密钥日志并继续创建带 metadata 的 trace，不阻断问答。
- 本版**仅补充观测字段说明**：不修改 HTTP API、ChatRequest/Message、前端、SSE
  `meta/delta/done`、AI 意图/改写/检索语义或环境变量。v2.1 的赞踩边界不变：
  赞踩不写 `user_feedback` score，也不进入评估数据。

## v2.1 (2026-12-22) — 规范化问法、意图后强制重写与赞踩边界

- **CR-E-REWRITE-01（APPROVED）**：固定处理顺序为 `raw_question` → 原文安全预检 → 意图节点
  规范化/槽位/情绪/置信度 → 可回答意图无论单轮/多轮均强制轻量重写 → 下游统一使用
  `rewritten_query`。拒答、handoff、注入安全和规则澄清早退可跳过；可回答路径最终
  `rewritten_query` 始终非空，重写失败回退非空 `normalized_question`，不抛基础设施异常。
- 采纳内部/观测字段：`raw_question`、`normalized_question`、`rewritten_query`、
  `rewrite_reason`、`rewrite_skipped`、`normalization_reason`、`intent_confidence`、
  `safety_flags`。它们写入 Langfuse metadata，不进入 HTTP/SSE/Message/Conversation/DOM；
  `AnswerResult` 公开字段与 SSE 事件结构不变。
- **O4 保真**：仅无历史 `product_qa` 可并行 normalized embedding；只有预取 query 与最终
  `rewritten_query` 文本完全一致才复用，否则按最终改写重算。规范化/改写不得新增事实、数字、
  日期或删除否定/产品/代码/比较条件。
- **`data-model.md` / `api.md` / `ui-spec.md`**：补 v2.1 内部字段、metadata 枚举、顺序与
  不暴露规则；明确 `raw_question` 仅内部/观测。
- **赞踩清理（用户确认）**：`POST /api/messages/{id}/feedback` 只更新 Mongo `messages.feedback`
  供页面展示/刷新恢复，不计入评估数据；query_server 移除 Langfuse feedback bridge 与调用，
  不再创建 `user_feedback` score。既有赞踩 UI、归属校验、幂等/切换行为和响应结构保留。

## v2.0 (2026-12-22) — 身份/持仓、多轮槽位、模拟转人工、基金链接与评估观测

- **匿名访问与身份隔离**：检索页 `/` 与问答/会话接口允许 guest；首次无登录访问生成
  HttpOnly `finrag_guest` UUID v4 cookie，owner 为 `guest:<uuid>`。guest 可新建/切换/删除
  自己的会话，和 username 历史永不合并、互不可见；导入页及导入 API 仍仅 admin。
  `/api/auth/me` guest 200 `{"authenticated":false,"user":null}`，登录返回兼容旧顶层字段并
  新增 `authenticated:true,user`。成功 guest 回答末尾由服务端固定追加
  「温馨提示：登录后可查询您已购买的基金产品与最新信息。」一次。
- **种子与持仓**：三账号 `admin/admin123`（无持仓）、`user/user123`（3 只）、
  `user2/user2123`（无持仓）；users 增加内部 `account_id`，任何接口/页面均不返回。
  新增 `holdings` 与共享 `config.fund_catalog`（8 只易方达基金）；`GET /api/holdings`
  按当前主体返回，guest 精确 `{authenticated:false,items:[]}`。
- **聊天与多轮状态**：`ChatRequest.selected_products:list[str]=[]` 仅登录有效并按本人 holdings
  过滤；未知/非本人 code 忽略并 warning。工作流新增 `selected_products`/`dialogue_state`
  输入与更新 state、`queried_funds`/`emotion`/`handoff_suggested`/`handoff_requested` 输出。
  `conversations.dialogue_state` 每轮读写，guest 同样持久化且不暴露前端。冻结槽位
  `product_name/fund_code/share_class/fee_type/product_type/risk_level/date_range/city/district`
  及缺产品/多产品/份额/重名区县澄清和下一轮补槽；显式基金优先于持仓上下文。
- **情绪与模拟人工**：`emotion` 枚举、`intent=handoff`、`answer_source=handoff`、SSE
  `stage=handoff`。输入含 `HANDOFF_KEYWORD`（默认「转人工」）时跳过检索/LLM/事实合规，
  query_server 建工单并用固定模拟客服消息正常 done；强烈负面/投诉等只返回
  `handoff_suggested=true`，不自动建单，用户点击 `POST /api/handoff` 才创建。
  `handoff_tickets` 保存最近 6 轮上下文及内部 account_id，工单号 `HD-YYYYMMDD-0001`、
  模拟工牌 `CS-1024`；所有公共字段/页面均不含 account_id。低置信度/普通拒答不自动转人工，
  投资建议/收益承诺拒答规则不变。
- **模拟基金链接**：登录用户问到未持有目录基金时 assistant Message 新增
  `fund_links[{fund_code,fund_name,short_name,url,label}]`；已持有/guest 不生成。
  公共 `GET /mock/fund/{fund_code}` 返回站内演示 HTML，未知 code 404，无外链交易。
- **Langfuse**：trace metadata 增加 user_id、session_id、selected_products、slots、emotion、
  handoff_suggested、handoff_requested、queried_funds、触发时的 ticket_no；Mongo feedback
  成功后 best-effort 写 `user_feedback` score（up=1/down=0，guest 可用），失败不影响回答。
- **兼容性**：v1.6 事件/O3 done 终稿、原 6 类意图、8+8 输出、现有 citations/answer_source/
  admin trace_url 均保持；所有新增请求字段可缺省、响应字段有旧数据回退。
- **`data-model.md` / `api.md` / `ui-spec.md`**：已同步 v2.0 字段、枚举、索引、固定文案、
  权限、SSE 和模拟页；实现任务 E/F/G、评估准备 H。共享层由 Supervisor 在 Phase 0 落地。

## v1.6 (2026-12-22) — O3 流式输出守卫早停（delta 临时预览 / done 终稿）

- **方案 A（用户已确认）— 生成过程中增量输出守卫**：对生成中的增量文本执行输出守卫，命中即停止生成、跳过事后 compliance 替换，最终结果由 `done` 覆盖；**只修订 SSE 语义，不新增事件、不新增字段、不改现有 `meta`/`delta`/`done`/`error` 结构**。
- **`delta` 为临时预览文本**：不保证通过最终校验（输出守卫可能早停、引用合规/compliance 可能替换）；客户端必须以 `done` 携带的最终 `answer` / `assistant_message` 覆盖已渲染内容（包括早停替换场景）。
- **早停不产生 `error` 事件**：事件序列仍为 `meta → stage* → delta*（已发出的前缀，可为 0..n 个）→ done`；`done` 中为最终拒答/安全回复，`refusal_type`/`answer_source` 与正常事后守卫一致：`guarantee` → `return_guarantee`（标准拒答 `refused=true`、`answer_source="refusal"`、`citations=[]`、`model="rule"`）；`advice` → `investment_advice`（同）；`leak` → 安全回复（`refused=false`、`refusal_type=null`、`answer_source="refusal"`，product_qa 附 `DISCLAIMER_TEXT`）；`general_qa`/`small_talk` 路径沿用既有语义（对应话术/安全回复 + `GENERAL_REMINDER_TEXT`，`refused=false`、`refusal_type=null`、`answer_source="general"`）。
- **零引用/无效引用仍由事后 compliance 在 `done` 中替换**为无依据拒答（`answer_source="refusal"`、`refused=true`、`refusal_type="no_evidence"`、`citations=[]`），同样以 `done` 为准。
- **`api.md`**：版本 v1.6；§2.2 `stream_answer` 事件与早停说明、§2.2.1 输出校验、§2.2.2 生成后输出校验、§3.3 `/api/chat/stream` 说明；新增 §3.5「SSE 流式输出守卫早停与 `done` 终稿语义（O3，v1.6 新增）」。`/api/chat` 同步接口语义不变。
- **`ui-spec.md`**：版本 v1.6；§4.4 前端要求——收到 `done` 必须整条替换当前助手消息（正文/引用/徽标/工具行），不得把 `delta` 当终稿、不得在 `done` 后残留旧预览；早停不弹错误 toast；admin/user 拒答徽标规则不变（早停 `refusal_type` 为 `investment_advice`/`return_guarantee` 时按既有角色规则显示）。
- **受影响任务**：B（`processor/query_processor` 流式增量输出守卫早停实现，与既有 `output_guard`/提示词口径一致）；D（`web/query_server` 透传/落库以 `done` 为准、前端 `done` 整条替换与早停不弹错误提示验证；无新事件/字段）。不涉及 A/C 与数据层，无 migration。

## v1.5.1 (2026-12-22) — 口径澄清与共享层修复

- **CR-B-1（Worker B 提出）— shared weather_utils ambiguous district precedence fixed**：`utils/weather_utils.resolve_location` 在已命中区县名时，短城市名匹配跳过「短名是已命中区县名子串」的候选（如 `朝阳区` 内的短名 `朝阳` 不再被当作朝阳市），`resolve_location("朝阳区明天天气怎么样？")` 返回 `{status:"clarify", reason:"ambiguous_district", candidates:["北京市","长春市"]}`，文案「请问你想查询哪个城市的天气？您提到的「朝阳区」可能属于：北京市、长春市。」。保留：宝安区→深圳市（区级）、北京(市)→北京市、深圳(市)→深圳市、无城市→clarify(missing_city)、火星→not_found、省份无城市→clarify(province)、多城市→clarify(ambiguous_city)、带城市限定（北京朝阳区/长春朝阳区）→ok。`eval/tool_cases.jsonl` TW05 现应通过（B 的 xfail 用例转为 XPASS）。
- **eval 基线口径（Q24）**：`eval/questions.jsonl` Q24「今天北京的天气怎么样？」由 `category=out_of_scope` 改为 `category=weather`、`expected_refusal_type=null`，补充 `expected_intent=weather`、`expected_answer_source=weather`、`expected_refused=false`（天气外部 API 波动容忍，不要求引用）；`eval/run_eval.py` 的拒答准确率分母仅含 `investment_advice` + `return_guarantee` + `no_evidence`（9 题），`weather`/`small_talk`/`general` 按非拒答 + `answer_source`/`refused`/`refusal_type`/通用提醒检查；Q25 small_talk 期望 `refused=false`、`refusal_type=null`、`answer_source=general`、含通用提醒。核心 25 题 RAGAS 统计方式不变。
- **`model` 取值说明**：`AnswerResult.model` —— `product_qa`/`general_qa`/`small_talk` 生成路径取 `LLM_MODEL_ANSWER` 实际模型名；规则话术/拒答/天气（`answer_source` 为 `rule`/`weather`/`refusal`）为 `"rule"`（替换 v1.2 时代“闲聊=rule”的旧注释；天气/拒答仍为 `"rule"`）。
- **web 引用 `hostname` 口径**：`hostname` 为 EnhancedSearch MCP 返回的**来源站点展示名**（如「叩富网」「搜狐基金」），契约不要求域名；如需域名另开 CR。共享代码与前端均按展示名处理。

## v1.5 (2026-12-21) — 外部工具与通用问答（天气 / 联网搜索 / 通用问答 / 注入防护）

- **意图与范围**：`intent` 新增 `weather`；`out_of_scope` 改为 `general_qa`（允许模型自身回答，不再拒答）；`refusal_type` 移除 `out_of_scope`（历史数据兼容读取，新写入禁止）；`small_talk` 同样允许回答并附通用提醒；`investment_advice` / `return_guarantee` 始终最先拒答（无论是否联网、是否遭遇注入）。新增 `answer_source`：`kb|web|weather|general|refusal`（旧消息缺失时读取回退）。
- **行为矩阵**（`api.md` §2.2.1）：
  - `web_search=false`：product_qa 原 RAG；weather 走天气工具；general_qa/small_talk 跳过向量检索与无依据判定，用模型自身知识回答（GENERAL 提示词）并固定附提醒「温馨提示：我是金融产品智能客服，以上为通用信息，仅供参考；如需查询易方达基金产品信息请直接提问。」（`GENERAL_REMINDER_TEXT`）；投资建议/收益承诺拒答。
  - `web_search=true`：除两类拒答始终最先外其余可答；product_qa = 知识库 + 联网搜索合并证据；general_qa 可用联网补充（small_talk/纯算术可跳过）；weather 仍走天气工具；所有回答附提醒/免责声明；搜索失败/超时降级（product_qa→KB，general→模型自身），无证据时才 `no_evidence`。开/关联网均须提示词注入防护。
- **联网搜索**：百炼 EnhancedSearch MCP（`search_pro`，Bearer `QWEN_API_KEY`）；新增共享 `utils/web_search_utils.py`（`web_search`/`is_web_search_configured`）与 env 键 `MCP_DASHSCOPE_BASE_URL`、`WEB_SEARCH_TIMEOUT_SECONDS=8`、`WEB_SEARCH_TOP_N=5`、`WEB_SEARCH_CATEGORY=`（空=综合，可选 `finance`）。
- **天气**：共享 `utils/weather_utils.py`（Open-Meteo 主 + wttr.in 城市级兜底；本地行政区划映射 `utils/data/admin_divisions.json` + 生成脚本 `scripts/build_admin_divisions.py`；城市名规范化；重名区县无城市反问；无城市反问「请问你想查询哪个城市或区的天气？」；默认今天，支持今天/明天/后天/大后天，**「未来三天」=明天、后天、大后天**；区县级注明「区级以所在城市预报为参考」；确定性模板 + 固定免责声明「天气信息仅供参考，请以当地气象部门最新发布为准。」）；env 键 `WEATHER_TIMEOUT_SECONDS=6`、`WEATHER_USER_AGENT`；citations `source:"weather", provider, title, url, snippet`，`answer_source:"weather"`、`refused=false`、`refusal_type=null`。
- **API/UI**：`/api/chat`、`/api/chat/stream` 请求新增 `web_search: bool=false`；Message JSON 新增 `answer_source`；citations 新增 `source`（kb/web/weather）与 web 字段 `title/url/snippet/hostname`；SSE `stage` 新增 `weather`（正在查询天气…）与 `web_search`（正在联网搜索…）；前端输入框左下新增「联网搜索」胶囊按钮默认关闭。**拒答徽标**：天气/通用/网页回答 `refusal_type=null` 无「无依据·未作答」红标（普通用户与管理员都不显示）；管理员仅在真实 `refusal_type ∈ {investment_advice, return_guarantee, no_evidence}` 时显示；普通用户始终不渲染。
- **提示词注入防护规范**（`api.md` §2.2.2）：系统提示词硬规则、外部内容包裹标注为不可信数据、生成后输出校验（不泄漏提示词/密钥、无违规荐基/收益承诺）、中英文注入用例（`eval/tool_cases.jsonl`，开/关联网均覆盖）。
- **eval/预检**：核心 `eval/questions.jsonl` 25 题保留（RAGAS 基线，web_search=false）；新增 `eval/tool_cases.jsonl`（天气/通用/联网开关/注入）；`eval/run_eval.py` 支持 `--web-search`、`--tool-cases` 与 `answer_source` 统计；`scripts/preflight.py` 增加 Open-Meteo + EnhancedSearch MCP 最小连通检查。
- **共享层**：`config/settings.py` 新增 `GENERAL_REMINDER_TEXT`、`MCP_DASHSCOPE_BASE_URL`、`WEB_SEARCH_TIMEOUT_SECONDS`、`WEB_SEARCH_TOP_N`、`WEB_SEARCH_CATEGORY`、`WEATHER_TIMEOUT_SECONDS`、`WEATHER_USER_AGENT`、`QWEN_API_KEY`（读进程环境）；`.env.example` 同步新增键。
- **受影响任务**：B（意图/通用/天气/联网/注入防护/SSE/测试）、D（联网开关 + web/weather 来源卡片 + 拒答徽标条件 + stage 展示 + query_server 转发 stage）；A 的 RW-002 v2 另行跟踪。

## v1.4 (2026-12-21) — 方向 C「易方达单公司」品牌统一与页面/SSE 修订

- **方向变更**：项目方向改为「易方达基金智能客服」（单公司 · 8 只易方达产品 21 份语料，见 `data/seed/manifest.json` v2）；仓库名与 PRD 文档代号不变。
- **`ui-spec.md`**：
  - 新增 §0 品牌规范：界面品牌统一「易方达基金智能客服」，界面/标题/空态/欢迎语去掉 `FinRAG CS`/`FinRAG`/`FR`；Logo 用「易」或简洁图形；主题蓝色 tokens 不变；浏览器 title：登录页「易方达基金智能客服 · 登录」、导入页「易方达基金智能客服 · 导入工作台」、检索页「易方达基金智能客服」。
  - 登录页品牌行/标题更新；导入页改为「上导入工作台、下全宽文档列表」单列纵向布局（视觉细节交 Worker C），删除确认不用原生 `confirm()`。
  - 检索页：欢迎语/空态 Logo/4 条示例问题改为易方达 8 只产品；**拒答徽标仅 admin 渲染，user 不渲染**；等待中按 SSE `stage` 显示阶段进度；会话删除确认改为锚定触发按钮的小气泡确认（不用原生 `confirm()`）；流式解析支持 `stage` 并忽略未知 stage/event。
- **`api.md`**：新增 SSE `stage` 事件（`event: stage`，`data: {"stage":"retrieving"|"reranking"|"generating","message":"正在检索知识库…"|"正在重排相关资料…"|"大模型生成中…"}`）；在对应阶段开始前发出、best-effort、不改变 meta/delta/done/error 语义、不落库、客户端忽略未知 stage/event。`stream_answer` 事件表同步新增 `{"type":"stage",...}`。
- **`data-model.md`**：无结构变更，版本号随契约为 v1.4。
- **共享层品牌**：`web/common/static/login.html`、`login.js`、`base.css` 注释更新为「易方达基金智能客服」（`auth.py` 无界面品牌引用，仅 cookie 名 `finrag_token` 按契约保留）；Worker C/D 页面文件的品牌/布局/交互改动由各自在新任务中完成。
- **受影响返工/任务**：B（`stage` 事件）、C（导入页品牌与布局改版 + 测试品牌断言更新）、D（检索页品牌/阶段进度/user 隐藏拒答徽标/气泡确认 + 测试更新）、A（新语料元数据 RW-002 v2）。

## v1.3 (2026-12-21) — Phase 1 CR 裁决

| CR | 提出人 | 内容摘要 | 裁决 | 影响文件 | 执行 |
|---|---|---|---|---|---|
| CR-1 | Worker A | `delete_document(doc_id)` 是否删除 MinIO `originals/{doc_id}/`（PRD 02 §5.7 vs 契约） | **APPROVED**（统一为双保险幂等清理） | `api.md` §2.1、`data-model.md` §5 | 契约已改；无代码返工（A 已同时删两个前缀；C 在服务端删 `originals/`，幂等） |
| CR-001 | Worker C | 同上：删除文档时 `originals/` 清理归属 | **APPROVED**（同 CR-1） | 同上 | 契约明确主责在 import_server，`delete_document` 兜底；C 无需改代码 |
| CR-2 | Worker A | `effective_date` 未知值统一 `null` 还是 `""` | **APPROVED**：统一为 `""`（空字符串），LLM 返回 `null`/空串归一为 `""` | `api.md` §2.1、`data-model.md` §2.2 | 契约已改；**RW-001 → import-server**（新建文档初始值 `None` → `""`）；query_processor 不暴露该字段无需改 |
| CR-002 | Worker C | 重新导入是否需要二次确认 | **REJECTED**：按 PRD 04 §9.3，仅删除需二次确认，重新导入直接 POST | `ui-spec.md` §3.4 | 已删除 ui-spec 中「确认后」措辞；C 无需改代码 |
| CR-003 | Worker C | 上传 0 个文件时的错误文案 | **REJECTED**：保持 PRD 04 §8.2 原文（0 个与超限共用 `reason="一次最多上传 N 个文件"`；前端已拦截空提交） | 无 | 无代码改动 |
| CR-QS-01 | Worker D | `conversations.title` 截断规则（契约 ≤30 vs PRD 05 §7.3 的 24 字 + `…`） | **APPROVED**：采用 PRD 05 规则（折叠空白；>24 字取前 24 + `…`） | `data-model.md` §2.5 | 契约已改；D 实现已符合，无需改代码 |
| CR-QS-02 | Worker D | 检索页文案与 PRD 05 §9 定稿不一致（空列表/欢迎语/品牌/拒答徽标等） | **APPROVED**：以 PRD 05 §9 定稿为准 | `ui-spec.md` §4 | 契约已改；D 实现已符合，无需改代码 |

- Worker B 无 CR；其实现口径说明经确认写入 `api.md` §2.2：`filters` 值为空字符串视为未设置（等同 `None`，不抛 `INVALID_FILTER`）；Langfuse 在 `LANGFUSE_HOST` + `LANGFUSE_PUBLIC_KEY` + `LANGFUSE_SECRET_KEY` 非占位符时即启用（不要求 `LANGFUSE_TRACE_URL_TEMPLATE`）。
- 说明：`docs/prds/**` 为冻结文档不改；02 PRD §5.7 / 04 PRD §5.3 / 05 PRD §7.3、§9 的表述与本版契约经上述裁决后视为一致（契约优先，冲突处以本版契约为准）。
- 返工单：`docs/rework/import-server.md` RW-001（`effective_date` 初始值 `""`）。

## v1.2 (2026-12-21) — Phase 0 frozen baseline

- 部署改回本机 VM `<infra-host>`（MongoDB / MinIO / Milvus / Langfuse 四件套）；阿里云 ECS（2C2G）不参与。
- env 对齐现有 `ragproject`：`MinerU`（`MINERU_*`）、`OPENAI_API_KEY`/`OPENAI_API_BASE`（DashScope 兼容模式）、本地 `BGE_*`、`MILVUS_URL`、`MONGO_URL`、`MINIO_*`、`LANGFUSE_*`；数据隔离为新库 `finance_rag` / 新集合 `fin_chunks_v1` / 新桶 `finrag-kb`。
- 新增风险等级推断规则说明（基金公告常不写 R 级时按产品类型与风险收益特征保守映射，manifest 中 R 级来自基金档案，仅作验收对照）。
- 补充 Orca 工作树逐步操作与 `data/seed/` 23 份语料说明。
- 契约落盘：`data-model.md`、`api.md`、`ui-spec.md`、`CHANGELOG.md` 四份文件冻结。
- Phase 0 实现说明补充进 `api.md`：`settings.validate_required()` 延迟校验；`OPENAI_API_KEY` 未展开 `${QWEN_API_KEY}` 时回退进程环境 `QWEN_API_KEY`；`LANGFUSE_TRACE_URL_TEMPLATE` 兼容 `{{trace_id}}`；Langfuse SDK 5.3.0 取 `observation.trace_id`。
- 新增共享层辅助函数（向后兼容，不破坏 v1.2 最小契约）：`utils.minio_utils.{image_key,object_exists,list_prefix,delete_prefix,bucket_name}`；`utils.milvus_utils.{build_hybrid_requests,get_rrf_ranker}`；`utils.llm_utils.strip_json_fence`；`utils.embedding_utils.{is_model_loaded,reset_embedding_model}`。

## v1.1 (2026-12-21)

- 基于 v1.0 修订：MinerU 解析（PDF/DOC/DOCX 走云端 API v4，MD/TXT 直读）、本地 BGE-M3（进程内懒加载）、单工程 uv 架构与共享层（`config/` `utils/` `web/common/`）、Git/Orca 工作树协作、env/接口/错误码更新。

## v1.0 (2026-12-21)

- 初始版本：总 PRD 与 5 份智能体任务书。
