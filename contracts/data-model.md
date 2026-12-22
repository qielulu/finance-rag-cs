# contracts/data-model.md — 数据模型契约（v2.4）

> 冻结版本：**v2.4**（2026-12-22）。v2.4（CR-L-Q013-COMPARE-01）补充 `pending_clarification` 口径：显式点名 ≥2 只目录基金且包含客观比较语义的 product_qa 不进入单选澄清，`pending_clarification=null`；不新增字段/枚举，保留 v2.3 guest 能力门与 v2.2/v2.1/v2.0/v1.6 全部历史语义。基线：`docs/prds/00-master-prd.md` 第 5 章、第 6 章、附录 A。
> 变更必须走 CR（`docs/change-requests/<agent>.md`）→ supervisor 更新本文件 + `CHANGELOG.md`（版本 +0.1）。
> 所有服务与工作流只通过 `config.settings.settings` 读取地址/库名/集合名/桶名，不硬编码。

## 1. 通用约定

### 1.1 命名空间（数据隔离）

| 存储 | 命名空间 | 值 | 不触碰（旧项目 ragproject） |
|---|---|---|---|
| MongoDB | 数据库 | `MONGO_DB_NAME=finance_rag` | `kb001` |
| Milvus | collection | `CHUNKS_COLLECTION=fin_chunks_v1` | `kb_chunks`、`kb002_chunks` 等 |
| MinIO | bucket | `MINIO_BUCKET_NAME=finrag-kb` | `knowledge-base` |

- 永不自动 drop 已存在的 Milvus collection / Mongo 集合 / MinIO 桶；删除只按本项目 `doc_id` / `_id` / 前缀操作。

### 1.2 ID 规范

| 实体 | `_id` 形态 | 生成方 |
|---|---|---|
| `users` | `username` 字符串 | seed |
| `users.account_id` | `ACCT-2026-0001`…（仅内部） | seed；不得进入 HTTP/前端 |
| `holdings` | `{username}:{fund_code}` | seed |
| `documents` | `doc_id` = `uuid4().hex`（32 位小写十六进制） | import_server（CLI 可用 `cli-<12hex>`） |
| `import_tasks` | `task_id` = `uuid4().hex` | import_server |
| `chunks` | `{doc_id}:{chunk_index:04d}`（如 `a1b2…:0000`，长度 ≤ 37） | import_processor |
| `conversations` | `uuid4().hex` | query_server |
| `messages` | `uuid4().hex` | query_server |
| `handoff_tickets` | `ticket_id` = `uuid4().hex`；对外只返回 `ticket_no` | query_server |
| Milvus `chunk_id` | 与 Mongo `chunks._id` 完全相同 | import_processor |

### 1.3 时间与序列化

- 存储：Mongo 中使用 BSON `datetime`，一律 **UTC**（`utils.mongo_utils` 的客户端 `tz_aware=True`；写入使用 `datetime.now(timezone.utc)`）。
- 输出：HTTP JSON 中输出 **ISO 8601 UTC 带 `Z`**，如 `2026-12-21T09:30:00Z`（可选毫秒 `…:00.123Z`）；Mongo 读出的时间统一经 `iso_z(dt)` 转换（naive 视为 UTC）。
- 所有 `_id` 在 HTTP JSON 中字段名去掉下划线：文档/任务 `doc_id` / `task_id`，会话 `id`，消息 `id`；Mongo 原始 `_id` 不直接暴露为 `_id`。
- `chunks`: `created_at`；`documents`/`import_tasks`/`conversations`/`messages`/`users`: `created_at`，按表另有 `updated_at` / `started_at` / `finished_at`。

### 1.4 枚举（全局唯一口径）

| 枚举 | 取值 |
|---|---|
| `product_type` | `现金管理类` · `固收类` · `混合类` · `权益类` · `其他` |
| `risk_level` | `R1` · `R2` · `R3` · `R4` · `R5` · `未知` |
| `source_type` | `fund_prospectus` · `fund_summary` · `fund_contract` · `periodic_report` · `wealth_manual` · `risk_disclosure` · `other` |
| `documents.status` | `queued` · `converting` · `cleaning` · `metadata` · `chunking` · `embedding` · `indexing` · `completed` · `failed` |
| `import_tasks.status` | `queued` · `running` · `completed` · `failed` |
| `import_tasks.stage` | `queued` · `converting` · `cleaning` · `metadata` · `chunking` · `embedding` · `indexing` · `completed` |
| `file_type` | `pdf` · `docx` · `doc` · `md` · `txt` |
| `role`（users） | `admin` · `user` |
| `intent` | `product_qa` · `investment_advice` · `return_guarantee` · `small_talk` · `general_qa` · `weather` · `handoff`（v2.0 新增；`out_of_scope` 仍不产生） |
| `refusal_type` | `investment_advice` · `return_guarantee` · `no_evidence` · `null`（v1.5：`out_of_scope` 不再返回；历史数据可能含 `out_of_scope`，读取时按旧值兼容展示，新写入禁止） |
| `answer_source` | `kb` · `web` · `weather` · `general` · `refusal` · `handoff` · `login_required`（v2.3 新增；旧消息无此字段时读取回退：`refused=true` → `refusal`，否则 → `kb`） |
| `messages.role` | `user` · `assistant` |
| `feedback` | `up` · `down` · `null` |
| `emotion` | `neutral` · `positive` · `negative` · `angry` · `distress`（内部工作流/Langfuse 信号） |
| `handoff.trigger` | `keyword` · `user_action` |
| `handoff_tickets.status` | `open_simulated`（v2.0 仅演示态） |

- 元数据 `product_type` 非法/无法判断 → `其他`；`risk_level` 无法判断 → `未知`；`source_type` 无法判断 → `other`。
- 页面筛选器只允许枚举内值；`filters` 中的非法值由 `query_processor` 抛 `INVALID_FILTER`（查询参数非法时 query_server 返回 422/400，见 `api.md`）。

### 1.5 索引归属

| 集合 | 索引 | 创建方 |
|---|---|---|
| `users` | `username` 唯一（name `uniq_username`） | import_server（lifespan）与 `scripts/seed_users.py` 均幂等创建 |
| `documents` | `filename_norm` 唯一；`updated_at` desc；`status` | import_server |
| `import_tasks` | `doc_id` asc + `created_at` desc；`status` | import_server |
| `chunks` | `(doc_id asc, chunk_index asc)` | import_processor（`ensure_collection()` / f_index 节点） |
| `conversations` | `(user_id asc, updated_at desc)` | query_server |
| `messages` | `(conversation_id asc, created_at asc)` | query_server |
| `holdings` | `(username asc, fund_code asc)` 唯一（`uniq_holding_user_fund`） | `scripts/seed_users.py` / query_server 启动幂等兜底 |
| `handoff_tickets` | `ticket_no` 唯一；`(conversation_id asc, created_at desc)`；`(account_id asc, created_at desc)` | `scripts/seed_users.py` / query_server 启动幂等兜底 |

> Mongo 集合由首个写入方创建；`import_processor` 只写 `chunks`（+ 建其索引）+ MinIO `markdown/{doc_id}/**` + Milvus；**不写** `documents` / `import_tasks` / `users` / `conversations` / `messages`。
> `query_processor` 只读 `chunks` / `documents` / Milvus；**不写**任何 Mongo 集合。

### 1.6 身份、匿名 cookie 与对话状态（v2.0）

- 登录主体仍使用 `username`；匿名主体为 `guest:<uuid>`。`uuid` 为浏览器 HttpOnly cookie
  `finrag_guest` 中随机生成的 UUID v4，owner key 是 `guest:<uuid>`。
- `finrag_guest`：`HttpOnly=true`、`SameSite=Lax`、`Path=/`、无 Domain、本地 HTTP
  `Secure=false`，默认有效期 30 天（`GUEST_COOKIE_MAX_AGE_DAYS`）；值不合法时重新生成。
  登录后忽略 guest cookie，使用 `username`；退出后不得把登录历史并入 guest 历史。
- `users.account_id` 仅供后端模拟工单记录；**任何接口、日志输出、页面 DOM、前端状态均不得返回或展示**。
- `conversations.dialogue_state` 是服务端内部多轮状态，旧文档缺失时读为空态，绝不由
  Message/Conversation API 返回。标准结构如下（v2.0）：

```json
{
  "version": 1,
  "last_intent": null,
  "slots": {},
  "pending_clarification": null,
  "last_products": [],
  "last_selected_products": [],
  "last_question": "",
  "updated_at": "2026-12-22T00:00:00.000Z"
}
```

- `slots` 可含：`product_name` / `fund_code` / `share_class` / `fee_type` / `product_type`
  / `risk_level` / `date_range` / `city` / `district`。无值的槽不存 `null`，直接省略或删除。
- `pending_clarification` 为 `null` 或
  `{"kind": str, "prompt": str, "slots": dict, "candidates": list}`；`kind` 建议为
  `missing_product` / `ambiguous_product` / `ambiguous_share_class` / `missing_city` /
  `ambiguous_city` / `ambiguous_district` / `missing_detail`。下一轮补槽命中后清空。
  **v2.4 口径**：显式点名 ≥2 只目录基金且包含客观比较语义的 `product_qa`（多产品客观对比）
  不是澄清轮，`pending_clarification` 为 `null`，不得写入单产品 `slots.fund_code`；
  `queried_funds` 可按首次出现列出两款目录基金。缺产品、持仓多选且无比较语义、份额歧义、
  重名区县、天气澄清及其恢复仍按上述 `kind` 保存与恢复。枚举与结构不新增。
- `last_products[]` 为目录基金对象 `{fund_code, product_name, short_name, share_class}`；
  `last_selected_products` 为已校验基金代码列表（保持请求顺序并去重）。

### 1.7 规范化、强制重写与反馈边界（v2.1，CR-E-REWRITE-01）

- 处理顺序固定为：保留 `raw_question` → 原文安全关键词预检 → 意图节点返回规范化问法与槽位 →
  对可回答意图执行强制轻量重写 → 检索/天气/通用生成均使用最终 `rewritten_query`。
- 拒答（投资建议/收益承诺）、`handoff`、注入安全短路与规则澄清早退可跳过重写；
  可回答路径（`product_qa`/`weather`/`general_qa`/`small_talk`）无论有无历史均必须执行一次。
  重写超时、失败、空/超长输出或保真校验失败回退到非空 `normalized_question`（可用已知产品/
  费用槽确定性补全，不得丢已解析槽位），不抛基础设施异常。
- 内部状态/结果链路字段（不是 HTTP Message、Conversation 或前端字段）：

| 字段 | 类型 | 说明 |
|---|---|---|
| `raw_question` | str | 去边界空白后的用户原文；仅 processor/观测使用，不向前端返回 |
| `normalized_question` | str | 意图节点规范化后的标准问法；安全短路时等于原文 |
| `rewritten_query` | str | 最终检索/工具/生成查询；可回答路径始终非空，拒答/handoff 可为原文 |
| `rewrite_reason` | str | `dialect` · `typo` · `single_turn` · `multi_turn` · `slot_completion` · `fallback` |
| `rewrite_skipped` | bool | 安全短路/规则早退跳过重写为 true；与失败回退 `rewrite_reason=fallback` 独立 |
| `normalization_reason` | str | `dialect` · `typo` · `mixed` · `none` |
| `intent_confidence` | float \| null | 0–1；意图兜底可为 0 |
| `safety_flags` | list[str] | 如 `investment_advice` / `return_guarantee` / `handoff` / `injection` |

- 意图在规范化之后；强制重写在意图之后。意图同一次轻量 LLM 调用可同时返回 intent、
  normalized_question、slots、emotion、confidence 与 normalization_reason，但不得额外增加对用户可见字段。
- 规范化/改写不得凭空新增数字、日期、费率、收益率、产品事实，也不得删掉否定、产品、代码、日期
  或比较条件；失败回退并记 `rewrite_fallback` warning。
- O4 normalized embedding 预取只可用于无历史 `product_qa`；仅在
  `embed_prefetch.query == rewritten_query` 文本完全一致时复用，否则按最终改写重新编码。
- 上述 8 个字段写入 Langfuse `chat-answer` metadata；`raw_question` 仅内部/观测，不进入
  `meta`/`delta`/`done`、Message JSON、Conversation API 或页面 DOM。
- `messages.feedback` 仅保存页面赞/踩并用于刷新恢复；它不是评估数据，反馈接口不得写 Langfuse
  `user_feedback` 或其他 score。评估集与导出器不得把该 UI 状态当 ground truth/RAGAS 信号。

### 1.8 未登录访问策略（v2.3）

- `is_authenticated` 是 processor/service 调用的**内部布尔字段**，默认 `true` 兼容旧调用；
  query_server 只能由 `RequestIdentity.authenticated` 派生并传 workflow。它不来自 ChatRequest、
  Message、浏览器存储或用户输入，也不向前端返回。
- guest（`is_authenticated=false`）权限矩阵：

| 意图/路径 | guest 行为 |
|---|---|
| `product_qa` | 正常运行规范化/强制重写、RAG、引用、拒答/澄清；query_server 保留既有 guest 登录提示 |
| `weather` / `general_qa` / `small_talk` | 意图分类后立即规则短路为固定登录引导；不进强制重写、weather/general/搜索/生成节点，不返回天气/通用/闲聊答案 |
| `investment_advice` / `return_guarantee` | 仍按既有标准拒答，禁止被能力门替换或洗白 |
| `handoff` | 保持 v2.0 现有 guest 模拟工单/模拟客服行为 |

- 固定登录引导文案：
  **「登录后可使用天气查询、通用问答与闲聊等更多功能。请点击“去登录”继续。」**
- 登录引导结果字段：`intent` 保持分类结果；`answer_source="login_required"`、
  `login_required=true`、`refused=false`、`refusal_type=null`、`citations=[]`、`model="rule"`、
  `answer=固定文案`。它没有拒答红标，不调用天气/通用/搜索/答案生成，也不发这些节点的答案 delta。
- workflow 在 intent 分类后、强制重写和下游节点分流前应用能力门；SSE 仍为既有
  `meta → delta* → done`（规则回复可一次 delta 输出固定登录文案），无 `error`、无天气/生成 stage。
  `rewritten_query` 仍非空（可用规范化问题），`rewrite_skipped=true`。
- Langfuse trace metadata 增加 `login_required`（bool）；能力门命中为 true，其余 false；
  仍保留 v2.0/v2.1/v2.2 metadata 与原生 user/session。
- 登录用户（user/user2/admin）`is_authenticated=true`，天气、通用/闲聊、RAG、转人工与持仓上下文
  行为不变。

---

## 2. MongoDB 集合

数据库 `MONGO_DB_NAME`（`finance_rag`）。`*` 表示可缺省/默认值。

### 2.1 `users`

| 字段 | 类型 | 默认 | 说明 |
|---|---|---|---|
| `username` | str | 必填 | 唯一；`admin` / `user` 可被 `SEED_*` 覆盖 |
| `password_hash` | str | 必填 | bcrypt（`$2b$…`），由 `web.common.auth.hash_password` 生成 |
| `role` | str | 必填 | `admin` \| `user` |
| `account_id` | str | 必填（seed 后） | `ACCT-2026-0001`（admin）/ `0002`（user）/ `0003`（user2）；仅后端内部使用 |
| `created_at` | datetime(UTC) | now | |

- `scripts/seed_users.py` 用 `$setOnInsert` 保留已有密码/创建时间、用 `$set` 补齐
  `account_id`；输出不打印密码/哈希/account_id。`users.account_id` 建 `uniq_account_id`
  唯一稀疏索引。

### 2.2 `documents`

| 字段 | 类型 | 默认 | 说明 |
|---|---|---|---|
| `_id` | str | `doc_id` | `uuid4().hex` |
| `filename` | str | 必填 | 原始/显示文件名（去路径，限长 ≤ 200 字符） |
| `filename_norm` | str | 必填 | 归一化名（去路径、trim、连续空白折叠、小写）；**唯一**；同名覆盖判定用 |
| `file_type` | str | 必填 | `pdf` \| `docx` \| `doc` \| `md` \| `txt` |
| `file_size` | int | 必填 | 原始字节数（>0，≤ `MAX_UPLOAD_MB*1024*1024`） |
| `sha256` | str | 必填 | 原始字节 SHA-256 hex |
| `source` | str | 必填 | `upload` \| `paste` \| `reimport` |
| `original_object_key` | str | 必填 | `originals/{doc_id}/original.{file_type}` |
| `md_object_key` | str \| null | null | 完成后 `markdown/{doc_id}/normalized.md` |
| `status` | str | `queued` | 见枚举；`completed` / `failed` 为终态 |
| `error` | `{code, message}` \| null | null | 失败时 `{code: 错误码, message: 可读原因}`；成功后保持 null |
| `title` | str | `""` | 文档标题 |
| `product_name` | str | `""` | 产品名 |
| `product_type` | str | `其他` | 枚举 |
| `risk_level` | str | `未知` | 枚举 |
| `effective_date` | str | `""` | 生效/更新日期 `YYYY-MM-DD`；**未知统一为 `""`（空字符串，不使用 `null`；新建 queued 文档亦为 `""`）**——CR-2 裁定 |
| `source_type` | str | `other` | 枚举 |
| `chunk_count` | int | `0` | 当前文档 chunk 数 |
| `created_by` | str | 必填 | username（admin） |
| `created_at` | datetime(UTC) | now | |
| `updated_at` | datetime(UTC) | now | 任意状态更新时刷新 |

- 上传/粘贴：先写 `documents`（`status=queued`）与 `import_tasks`（`queued`），再入队 BackgroundTask。
- 导入完成/失败由 import_server 更新：`status`、`chunk_count`、`md_object_key`、元数据字段、`error`、`updated_at`。
- 同名（`filename_norm` 相同）且存在进行中（`status` 非 `completed`/`failed`）文档 → 上传返回 409；同名已完成后再次上传 → 覆盖更新同一 `doc_id`（服务端复用旧文档记录、旧 chunk 被新导入整体替换，见 `api.md`）。

### 2.3 `import_tasks`

| 字段 | 类型 | 默认 | 说明 |
|---|---|---|---|
| `_id` | str | `task_id` | `uuid4().hex` |
| `doc_id` | str | 必填 | |
| `status` | str | `queued` | `queued` \| `running` \| `completed` \| `failed` |
| `stage` | str | `queued` | 当前阶段（见枚举） |
| `progress` | int | 0 | 0–100 |
| `message` | str | `""` | 当前阶段文案 |
| `error` | `{code, message}` \| null | null | |
| `trace_id` | str \| null | null | 导入工作流可选 trace |
| `created_by` | str | 必填 | username |
| `created_at` | datetime(UTC) | now | |
| `started_at` | datetime(UTC) \| null | null | BackgroundTask 开始 |
| `finished_at` | datetime(UTC) \| null | null | 终态 |
| `duration_ms` | int \| null | null | 终态耗时 |

- `GET /api/tasks/{task_id}` 的 `error` 形态：`null` 或 `{"code": str, "message": str}`；`trace_url` 仅 admin 且 task.trace_id 与 `LANGFUSE_TRACE_URL_TEMPLATE` 可用时非空，否则 `null`（与其他接口一致）。

### 2.4 `chunks`（正文事实源）

| 字段 | 类型 | 默认 | 说明 |
|---|---|---|---|
| `_id` | str | `{doc_id}:{chunk_index:04d}` | 与 Milvus `chunk_id` 相同 |
| `doc_id` | str | 必填 | |
| `chunk_index` | int | 必填 | 0 起连续 |
| `text` | str | 必填 | 分块正文（Markdown 片段，已清洗） |
| `char_count` | int | 必填 | `len(text)` |
| `section_path` | str | `""` | 章节路径，如 `产品费率 > 申购费` |
| `product_name` | str | `""` | 冗余元数据 |
| `product_type` | str | `其他` | 冗余元数据（筛选） |
| `risk_level` | str | `未知` | 冗余元数据（筛选） |
| `source_type` | str | `other` | 冗余元数据 |
| `effective_date` | str | `""` | 冗余元数据 |
| `filename` | str | 必填 | 冗余元数据（引用展示） |
| `title` | str | `""` | 冗余元数据（引用展示） |
| `created_at` | datetime(UTC) | now | |

- 索引：`(doc_id asc, chunk_index asc)`。
- 重导覆盖：新 chunk 用同一 `doc_id`、从 `chunk_index=0` 重新编号；先写新 chunk（或先删旧再写），最终该 `doc_id` 的 chunk 集合与新分块完全一致，不保留旧 `chunk_index` 之外的多余记录；Milvus 同 `doc_id` 的旧实体全部删除。

### 2.5 `conversations`

| 字段 | 类型 | 默认 | 说明 |
|---|---|---|---|
| `_id` | str | `uuid4().hex` | |
| `user_id` | str | 必填 | username（归属校验） |
| `title` | str | `新对话` | 首条用户消息后自动命名：连续空白折叠为单空格；长度 > 24 → 取前 24 字符 + `…`，否则原样；后续消息不再改标题（CR-QS-01 裁定） |
| `message_count` | int | 0 | 会话内消息总数（user + assistant） |
| `dialogue_state` | dict | 空态（见 §1.6） | 服务端持久化多轮意图/槽位/澄清/产品上下文；guest 同样落库，不向前端返回 |
| `created_at` | datetime(UTC) | now | |
| `updated_at` | datetime(UTC) | now | 新消息/改标题时刷新 |

- 索引：`(user_id asc, updated_at desc)`。
- 非本人（`user_id` 不等于当前 username 或 `guest:<uuid>`）会话一律视为不存在（404）。

### 2.6 `messages`

| 字段 | 类型 | 默认 | 说明 |
|---|---|---|---|
| `_id` | str | `uuid4().hex` | |
| `conversation_id` | str | 必填 | |
| `user_id` | str | 必填 | 登录 username 或 `guest:<uuid>`（冗余，归属校验） |
| `role` | str | 必填 | `user` \| `assistant` |
| `content` | str | 必填 | 消息正文（assistant 为最终 `AnswerResult.answer`） |
| `citations` | list[dict] | `[]` | 见下；user 消息恒 `[]`；v1.5 支持 kb / web / weather 三种来源 |
| `refused` | bool | `false` | |
| `refusal_type` | str \| null | null | 枚举（v1.5：仅 `investment_advice`/`return_guarantee`/`no_evidence`/`null`；天气/通用/网页回答恒 `null`） |
| `intent` | str \| null | null | 枚举（v2.0 可含 `handoff`）；user 消息为 null |
| `answer_source` | str | `"kb"` | `kb` / `web` / `weather` / `general` / `refusal` / `handoff` / `login_required`；旧数据缺失时读取回退规则见 §1.4 |
| `rewritten_query` | str \| null | null | user 消息为 null；assistant 可回答消息记录最终非空查询，拒答/handoff 可为原文；接口 Message JSON 不返回 |
| `trace_id` | str \| null | null | |
| `latency_ms` | int \| null | null | assistant 消息耗时；user 消息 null |
| `feedback` | str \| null | null | `up` \| `down` \| null（仅 assistant 消息页面赞踩与刷新恢复；不进入评估数据、不写 Langfuse） |
| `handoff_suggested` | bool | false | 强烈负面/投诉/账户异常暗示时为 true；仅提示，不代表已建工单 |
| `handoff_requested` | bool | false | 服务端/内部记录本轮是否因关键词转入模拟人工；Message JSON 可省略 |
| `handoff` | object \| null | null | 已创建模拟工单时 `{ticket_no, agent_badge_no, agent_name, simulated}` |
| `fund_links` | list[dict] | `[]` | 登录用户问到未持有基金时生成的模拟页链接，见 §2.9 |
| `login_required` | bool | false | **v2.3**：仅 guest 被天气/通用/闲聊能力门拦截时为 true；assistant Message 返回/落库，user 消息恒 false，旧数据缺省回退 false |
| `created_at` | datetime(UTC) | now | |

`citations[]` 元素（与 `Citation` dataclass 对齐；v1.5 增加 `source` 与 web/weather 字段）：

- 公共：`index`（1 起连续，与正文 `[n]` 对应）、`source`（`kb` | `web` | `weather`；旧数据缺省视为 `kb`）、`snippet`。
- `source="kb"`（知识库引用，字段同 v1.4）：

```json
{"index": 1, "source": "kb", "chunk_id": "a1b2...:0000", "doc_id": "a1b2...", "filename": "…", "title": "…",
 "product_name": "…", "product_type": "固收类", "risk_level": "R2", "section_path": "…",
 "snippet": "…", "score": 0.87}
```

- `source="web"`（联网搜索结果；无 chunk_id/doc_id 等知识库字段，可为 null 或缺省）：

```json
{"index": 4, "source": "web", "title": "易方达基金管理有限公司官网", "url": "https://www.efunds.com.cn/",
 "snippet": "…", "hostname": "搜狐基金"}
```

- `source="weather"`（天气工具引用；无知识库字段）：

```json
{"index": 1, "source": "weather", "provider": "open-meteo", "title": "深圳市 2026-12-22 天气预报",
 "url": "https://open-meteo.com/", "snippet": "2026-12-22（周二）阴，10～19℃，降水概率 4%"}
```

（`provider` 取值 `open-meteo` | `wttr.in`；url 为 provider 链接；`hostname` 可省略。**`hostname` 口径（v1.5.1 澄清）**：web 引用的 `hostname` 为 EnhancedSearch MCP 返回的**来源站点展示名**（如「叩富网」「搜狐基金」，可能中文、非域名）；契约不要求域名，如需域名另开 CR。）

- 索引：`(conversation_id asc, created_at asc)`。

### 2.7 `holdings`（v2.0）

| 字段 | 类型 | 默认 | 说明 |
|---|---|---|---|
| `_id` | str | `{username}:{fund_code}` | seed 生成的确定性内部 ID |
| `username` | str | 必填 | 登录用户名 |
| `fund_code` | str | 必填 | 6 位基金代码，必须存在于 `config.fund_catalog` |
| `product_name` | str | 必填 | 基金全称 |
| `short_name` | str | 必填 | 展示简称 |
| `share_class` | str | 必填 | 份额，如 `A` / `无份额分级` |
| `product_type` | str | 必填 | 目录枚举值 |
| `risk_level` | str | 必填 | R1–R5 |
| `created_at` / `updated_at` | datetime(UTC) | now | |

- demo 固定数据：`user` 持有 `005827`、`110006`、`513050`；`admin` 与 `user2` 无持仓。
  seed 仅重置三个 demo username 的持仓，不触碰其他用户。
- API 返回仅 `{fund_code, product_name, short_name, share_class}`，不得包含 `username` /
  `account_id`。

### 2.8 `handoff_tickets`（v2.0，仅演示）

| 字段 | 类型 | 默认 | 说明 |
|---|---|---|---|
| `_id` | str | `uuid4().hex` | 内部 `ticket_id` |
| `ticket_no` | str | 必填，唯一 | `HD-YYYYMMDD-0001`，按当日递增 |
| `conversation_id` | str | 必填 | 工单所属会话 |
| `user_id` | str | 必填 | username 或 `guest:<uuid>`，仅供服务端归属/追踪 |
| `account_id` | str | 必填 | 登录用户为 `users.account_id`；guest 为 `guest:<uuid>`；永不返回值 |
| `agent_badge_no` | str | `CS-1024` | 模拟人工客服工牌号 |
| `agent_name` | str | `人工客服（模拟）` | 固定 |
| `simulated` | bool | true | 必须始终为 true |
| `trigger` | str | 必填 | `keyword` \| `user_action` |
| `status` | str | `open_simulated` | 仅演示态 |
| `context` | dict | 必填 | 最近 6 轮（最多 12 条历史消息）、最后意图/槽位/所选持仓/最后问题/trace_id 的脱敏摘要 |
| `created_at` | datetime(UTC) | now | |

- `context` 固定字段：`recent_turns[{role,content}]`、`last_intent`、`slots`、
  `selected_products`、`last_question`、`trace_id`；不得包含密码、token、密钥。
- 工单号同日并发靠唯一索引 + 冲突重试保证唯一；跨日自动从 `0001` 重新开始。
- 外部响应只能含 `ticket_no`、`agent_badge_no`、`agent_name`、`simulated`；内部
  `account_id` / `user_id` / `context` 不返回。

### 2.9 `fund_links`（assistant Message 的派生字段）

元素固定为 `{fund_code, fund_name, short_name, url, label}`：

- `fund_name` = 目录 `product_name`；`short_name` = 目录 `short_name`；
- `url` = `/mock/fund/{fund_code}`；`label` = `查看 {short_name} 模拟基金页`；
- 仅登录用户生成；guest 不生成。用户问到目录基金且该 code 不在本人 holdings 时生成；
  已持有时不生成；按 code 去重且保持首次出现顺序。

---

## 3. Milvus

- `MilvusClient(uri=MILVUS_URL, token=MILVUS_TOKEN or "")`，collection `CHUNKS_COLLECTION`（`fin_chunks_v1`）。
- Schema（`auto_id=False`，`enable_dynamic_field=False`）：

| 字段 | 类型 | 约束 / 索引 |
|---|---|---|
| `chunk_id` | VARCHAR(64) | 主键 |
| `doc_id` | VARCHAR(64) | |
| `product_name` | VARCHAR(128) | 可选过滤 |
| `product_type` | VARCHAR(32) | 标量过滤 |
| `risk_level` | VARCHAR(8) | 标量过滤 |
| `dense_vector` | FLOAT_VECTOR(1024) | `AUTOINDEX`，metric `MILVUS_METRIC_TYPE`（`COSINE`） |
| `sparse_vector` | SPARSE_FLOAT_VECTOR | `SPARSE_INVERTED_INDEX`，metric `IP`，params `{"inverted_index_algo": "DAAT_MAXSCORE", "normalize": true, "quantization": "none"}` |

- 只存向量 + 过滤标量，**不存正文**；正文以 Mongo `chunks` 为准。
- 幂等创建/加载由 `utils.milvus_utils.ensure_chunks_collection()` 提供（Phase 0 已在 pymilvus 3.0.5 实测建集合/插入/hybrid_search/delete 通过）。
- 删除：`client.delete(collection_name=CHUNKS_COLLECTION, filter=f'doc_id == "{escape_milvus_string(doc_id)}"')`（按文档）；`delete_document(doc_id)` 同时清理 Mongo 与 MinIO。
- 混合检索（query_processor）：dense `RECALL_TOP_K`（30）+ sparse 30（`utils.milvus_utils.build_hybrid_requests`）→ `RRFRanker(k=RRF_K=60)` → 取 30 条 `chunk_id` → Mongo 取正文 → `qwen3.7-text-rerank` 取 `RERANK_TOP_N=5`。
- 过滤表达式：`product_type == "…" and risk_level == "…"`（仅非空项），字符串必须用 `escape_milvus_string` 转义；自动产品名过滤使用 `product_name == "…"`。

---

## 4. MinIO

单桶 `MINIO_BUCKET_NAME`（`finrag-kb`），`MINIO_SECURE=false`。Key 规范：

| Key | 内容 | 写入方 | 删除时机 |
|---|---|---|---|
| `originals/{doc_id}/original.{file_type}` | 管理员上传/粘贴的原始字节 | import_server | 删除文档 / 同名覆盖重导时替换 |
| `markdown/{doc_id}/normalized.md` | 清洗、补齐 H1 后的规范化 Markdown（UTF-8，`text/markdown; charset=utf-8`） | import_processor | 删除文档 |
| `markdown/{doc_id}/images/{name}` | MinerU 抽取的图片（`image_prefix(doc_id)`） | import_processor | 删除文档 |

- 辅助函数（`utils.minio_utils`）：`original_key(doc_id, ext)`、`normalized_md_key(doc_id)`、`image_prefix(doc_id)`、`image_key(doc_id, name)`、`put_bytes(bucket, key, data, content_type)`、`get_bytes(bucket, key)`、`ensure_bucket()`、`list_prefix(bucket, prefix)`、`delete_prefix(bucket, prefix)`。
- 删除文档：`delete_prefix(bucket, f"originals/{doc_id}/")` + `delete_prefix(bucket, f"markdown/{doc_id}/")`（含 images）。
- 桶策略：不设置匿名读；一律经服务端读取。

---

## 5. 表/集合访问权限矩阵

| 集合 | import_server | import_processor | query_server | query_processor |
|---|---|---|---|---|
| `users` | 建唯一索引；auth 读 | — | auth 读 | — |
| `documents` | 读写 | —（仅 CLI 可不读） | 读（`distinct product_name` 在 processor 内直读 `documents`） | 读 |
| `import_tasks` | 读写 | — | — | — |
| `chunks` | 读（详情/删除） | 写（删旧+写新） | — | 读 |
| `conversations` | — | — | 读写 | — |
| `messages` | — | — | 读写 | — |
| `holdings` | — | — | 读（holdings API / chat 校验 / fund_links）；启动建索引 | — |
| `handoff_tickets` | — | — | 写（仅模拟转人工）；启动建索引 | — |

- `query_processor` 直接读 Mongo `chunks` / `documents`（共享 `utils.mongo_utils`），不经过 query_server。
- `query_server` 以 `CurrentUser.account_id` 或 guest owner key 写工单内部 `account_id`；
  该值只在服务端数据层流动，不得进入序列化对象、前端响应或日志正文。
- `import_processor` 的 `delete_document(doc_id)` 负责清理 `chunks` + Milvus + MinIO `markdown/{doc_id}/`，并幂等兜底清理 `originals/{doc_id}/`；`originals/{doc_id}/` 的清理主责在 import_server（`DELETE /api/documents/{doc_id}` 在 `delete_document` 成功后调用 `delete_prefix(originals/{doc_id}/)`），`documents` / `import_tasks` 由 import_server 删除（CR-1 / CR-001 裁定，v1.3）。
