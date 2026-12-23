# Contracts CHANGELOG

本文件记录 `api.md`、`data-model.md`、`ui-spec.md` 的版本演进。
版本号规则：次版本号 +0.1；接口或数据模型变更须同步更新对应契约与测试。

## v2.4 (2026-12-22) — 多产品客观对比与单选澄清边界

- 显式点名 ≥2 只目录基金且包含客观比较语义（区别/不同/差异/对比/比较/相比/分别/各自/哪个更/高低/一样吗/是否相同/vs 等）的 `product_qa`，在 `product_qa` 范围内比较客观属性（费率、风险等级、投资范围、代码、规则等）时，走正常多产品意图规范化/重写/检索/精排/生成路径，返回并列客观信息与可追溯引用；不得进入单选澄清（`ambiguous_product`）早退，不得删除任一产品，不得硬编码答案。
- 缺产品、持仓多选且无比较语义、份额歧义、重名区县、天气澄清及其恢复语义保持原行为；`pending_clarification.kind` 不新增枚举；多产品对比轮 `pending_clarification=null`、`intent=product_qa`、`answer_source=kb`（有引用时）、`refused=false`、`queried_funds` 可按首次出现列出多款目录基金；显式对比轮不得错误覆盖单产品 `slots.fund_code` 或裁剪问题中已显式出现的另一产品。
- 本版不新增 API/SSE 字段、不改前端、不改共享层/配置/数据库 schema。

## v2.3 (2026-12-22) — 未登录访问策略（guest 能力门）

- 登录可选与页面匿名访问保持不变；guest 可正常使用 product_qa RAG，但 weather / general_qa / small_talk 在意图分类后、进入强制重写/天气/通用/搜索/生成节点前统一短路为固定登录引导。
- 新增 workflow/service 内部 `is_authenticated: bool = True`（query_server 只能由 RequestIdentity.authenticated 派生）；guest 为 false，客户端 body/Message/浏览器字段不可覆盖。
- 新增 `AnswerResult.login_required: bool=False`、assistant Message `login_required` 与 `answer_source="login_required"`；固定文案「登录后可使用天气查询、通用问答与闲聊等更多功能。请点击“去登录”继续。」。
- SSE 不新增事件/字段；前端在登录引导气泡内显示中性登录卡与「去登录」链接；不恢复 `user_feedback` 写回。

## v2.2 (2026-12-22) — Langfuse 原生 user/session 顶层字段

- Langfuse trace 使用官方 `propagate_attributes(user_id=..., session_id=...)` 写入原生顶层字段，并保留 metadata 字段；传播不可用时降级，不阻断问答。
- 仅补充观测字段说明：不修改 HTTP API、SSE、前端、意图/改写/检索语义或环境变量。

## v2.1 (2026-12-22) — 规范化问法、意图后强制重写与赞踩边界

- 固定处理顺序为 `raw_question` → 原文安全预检 → 意图节点规范化/槽位/情绪/置信度 → 可回答意图无论单轮/多轮均强制轻量重写 → 下游统一使用 `rewritten_query`。拒答、handoff、注入安全和规则澄清早退可跳过；重写失败回退非空 `normalized_question`。
- 新增内部/观测字段：`raw_question`、`normalized_question`、`rewritten_query`、`rewrite_reason`、`rewrite_skipped`、`normalization_reason`、`intent_confidence`、`safety_flags`；仅写入 Langfuse metadata，不进入 HTTP/SSE/Message/Conversation/DOM。
- 仅无历史 `product_qa` 可并行 normalized embedding；只有预取 query 与最终 `rewritten_query` 文本完全一致才复用。
- 赞踩仅更新 Mongo `messages.feedback` 供页面展示/刷新恢复，不计入评估数据，不写 Langfuse `user_feedback` score。

## v2.0 (2026-12-22) — 身份/持仓、多轮槽位、模拟转人工、基金链接与评估观测

- 匿名访问与身份隔离：检索页 `/` 与问答/会话接口允许 guest；HttpOnly `finrag_guest` cookie，owner 为 `guest:<uuid>`；guest 与登录用户历史隔离。导入页及导入 API 仅 admin。
- 种子与持仓：三账号 `admin/admin123`（无持仓）、`user/user123`（3 只）、`user2/user2123`（无持仓）；users 增加内部 `account_id`，任何接口/页面均不返回；新增 `holdings` 与共享 `config.fund_catalog`（8 只易方达基金）；`GET /api/holdings` 按当前主体返回。
- 聊天与多轮状态：`ChatRequest.selected_products:list[str]=[]` 仅登录有效并按本人 holdings 过滤；工作流新增 `selected_products`/`dialogue_state` 输入与更新 state、`queried_funds`/`emotion`/`handoff_suggested`/`handoff_requested` 输出；`conversations.dialogue_state` 每轮读写；冻结槽位及缺产品/多产品/份额/重名区县澄清和下一轮补槽。
- 情绪与模拟人工：`emotion` 枚举、`intent=handoff`、`answer_source=handoff`、SSE `stage=handoff`；输入含 `HANDOFF_KEYWORD`（默认「转人工」）时跳过检索/LLM/事实合规并创建本地演示工单；强负面/投诉返回 `handoff_suggested=true`，用户点击 `POST /api/handoff` 才创建。工单号 `HD-YYYYMMDD-0001`、模拟工牌 `CS-1024`；公共字段不含 `account_id`。
- 模拟基金链接：登录用户问到未持有目录基金时 assistant Message 新增 `fund_links`；公共 `GET /mock/fund/{fund_code}` 返回站内演示 HTML，未知 code 404。
- Langfuse：trace metadata 增加 user_id、session_id、selected_products、slots、emotion、handoff_suggested、handoff_requested、queried_funds、触发时的 ticket_no。
- 兼容性：v1.6 事件/`done` 终稿、原 6 类意图、8+8 输出、现有 citations/answer_source/admin trace_url 均保持；新增请求字段可缺省、响应字段有旧数据回退。

## v1.6 (2026-12-22) — 流式输出守卫早停（delta 临时预览 / done 终稿）

- 生成过程中对增量文本执行输出守卫，命中即停止生成、跳过事后 compliance 替换，最终结果由 `done` 覆盖；不新增事件/字段。
- `delta` 为临时预览文本；客户端必须以 `done` 携带的最终 `answer` / `assistant_message` 覆盖已渲染内容。
- 早停不产生 `error` 事件：`guarantee` → `return_guarantee`，`advice` → `investment_advice`，`leak` → 安全回复；零引用/无效引用仍由事后 compliance 在 `done` 中替换为 `no_evidence` 拒答。
- `/api/chat` 同步接口语义不变；admin/user 拒答徽标规则不变。

## v1.5.1 (2026-12-22) — 口径澄清与共享层修复

- 天气区县名优先级修复：已命中区县名时，短城市名匹配跳过「短名是已命中区县名子串」的候选；`朝阳区` 返回重名区县澄清，`宝安区` 映射深圳市。
- 评估口径：Q24 天气改为 `category=weather`、`expected_answer_source=weather`；拒答准确率分母仅含 `investment_advice` + `return_guarantee` + `no_evidence`；Q25 small_talk 期望 `answer_source=general` 并含通用提醒。
- `AnswerResult.model`：生成路径取 `LLM_MODEL_ANSWER` 实际模型名；规则/拒答/天气为 `"rule"`。
- web 引用 `hostname` 为来源站点展示名，不要求域名。

## v1.5 (2026-12-21) — 外部工具与通用问答（天气 / 联网搜索 / 通用问答 / 注入防护）

- 意图新增 `weather`；`out_of_scope` 改为 `general_qa`；`refusal_type` 移除 `out_of_scope`；`small_talk` 允许回答并附通用提醒；`investment_advice` / `return_guarantee` 始终最先拒答。新增 `answer_source`：`kb|web|weather|general|refusal`。
- `web_search=false`：product_qa 走原 RAG；weather 走天气工具；general_qa/small_talk 用模型自身知识回答并附固定提醒；投资建议/收益承诺拒答。
- `web_search=true`：除两类拒答始终最先外其余可答；product_qa = 知识库 + 联网搜索合并证据；general_qa 可用联网补充；搜索失败/超时降级；开/关联网均须提示词注入防护。
- 联网搜索：百炼 EnhancedSearch MCP（`search_pro`）；共享 `utils/web_search_utils.py`；新增 `MCP_DASHSCOPE_BASE_URL`、`WEB_SEARCH_TIMEOUT_SECONDS=8`、`WEB_SEARCH_TOP_N=5`、`WEB_SEARCH_CATEGORY=`。
- 天气：共享 `utils/weather_utils.py`（Open-Meteo 主 + wttr.in 城市级兜底；本地行政区划映射）；支持今天/明天/后天/大后天，「未来三天」=明天、后天、大后天；区县级注明参考所在城市预报；固定天气免责声明。
- API/UI：`/api/chat`、`/api/chat/stream` 新增 `web_search: bool=false`；Message 新增 `answer_source`；citations 新增 `source` 与 web 字段 `title/url/snippet/hostname`；SSE `stage` 新增 `weather` 与 `web_search`；前端新增「联网搜索」开关默认关闭。
- 提示词注入防护规范：系统提示词硬规则、外部内容包裹为不可信数据、生成后输出校验、中英文注入用例。
- 评估：核心 25 题保留；新增 `eval/tool_cases.jsonl`；`run_eval.py` 支持 `--web-search`、`--tool-cases` 与 `answer_source` 统计；`preflight.py` 增加 Open-Meteo + EnhancedSearch MCP 检查。

## v1.4 (2026-12-21) — 单公司品牌统一与页面/SSE 修订

- 项目方向改为「易方达基金智能客服」（单公司 · 8 只易方达产品）；界面/标题/空态/欢迎语统一品牌；主题蓝色 tokens 不变。
- 导入页改为「上导入工作台、下全宽文档列表」单列纵向布局，删除确认不用原生 `confirm()`。
- 检索页欢迎语/空态/示例问题改为易方达 8 只产品；拒答徽标仅 admin 渲染；会话删除改为锚定触发按钮的小气泡确认；流式解析支持 `stage` 并忽略未知 stage/event。
- `api.md` 新增 SSE `stage` 事件（`retrieving`/`reranking`/`generating`）；best-effort、不落库。

## v1.3 (2026-12-21) — 接口与边界澄清

- 删除文档：`delete_document(doc_id)` 清理 Mongo `chunks`、Milvus 实体、MinIO `markdown/` 与 `originals/`（防御性兜底）；`originals/` 清理主责在 import_server；两边幂等。
- `effective_date` 未知统一为 `""`（空字符串），不使用 `null`。
- 重新导入直接 `POST /api/documents/{doc_id}/reimport`，仅删除需二次确认；上传 0 个文件与超限共用错误文案「一次最多上传 N 个文件」。
- `conversations.title` 截断：连续空白折叠为单空格；>24 字取前 24 + `…`，后续消息不改标题。
- Langfuse 在 `LANGFUSE_HOST` + `LANGFUSE_PUBLIC_KEY` + `LANGFUSE_SECRET_KEY` 非占位符时启用（不要求 `LANGFUSE_TRACE_URL_TEMPLATE`）；`filters` 值为空字符串视为未设置。

## v1.2 (2026-12-21) — 基线冻结

- 部署使用本机 VM（MongoDB / MinIO / Milvus / Langfuse）；env 对齐现有环境（`MINERU_*`、`OPENAI_API_KEY`/`OPENAI_API_BASE`、本地 `BGE_*`、`MILVUS_URL`、`MONGO_URL`、`MINIO_*`、`LANGFUSE_*`）；数据隔离为 `finance_rag` / `fin_chunks_v1` / `finrag-kb`。
- 风险等级推断规则：公告未写 R 级时按产品类型与风险收益特征保守映射。
- 契约四份文件冻结：`data-model.md`、`api.md`、`ui-spec.md`、`CHANGELOG.md`。
- 共享层辅助函数补齐：MinIO 键/存在/前缀清理、Milvus hybrid/RRF、LLM JSON 去围栏、embedding 模型状态重置。

## v1.1 (2026-12-21)

- MinerU 解析（PDF/DOC/DOCX 走云端 API v4，MD/TXT 直读）、本地 BGE-M3（进程内懒加载）、单工程 uv 架构与共享层（`config/` `utils/` `web/common/`）、env/接口/错误码更新。

## v1.0 (2026-12-21)

- 初始版本：接口、数据模型与 UI 规格基线。
