# 易方达基金智能客服 · RAG 系统

> 项目代号：`finance-rag-cs`　｜　文档基线：PRD **v1.2**（`docs/prds/`）　｜　契约：`contracts/` **v2.3**
> 定位：作品集 / 面试演示级 demo，方向 C「易方达单公司」。匿名访客可直接问答，演示登录后可使用持仓上下文、多轮槽位、模拟人工与基金链接；管理员仍独占导入公告。界面品牌统一为「易方达基金智能客服」。

## 1. 架构

```text
浏览器（本机）
  ├─ 导入页  http://localhost:8001  (admin)
  └─ 检索页  http://localhost:8002  (guest / user / admin)

本机 Windows（RTX 5060 8GB · Python 3.11 · uv 单工程）
  ├─ web.import_server   FastAPI :8001  ──► processor.import_processor（导入工作流）
  ├─ web.query_server    FastAPI :8002  ──► processor.query_processor（检索工作流）
  └─ utils.embedding_utils   本地 BGE-M3（cuda:0, fp16）进程内懒加载

本机 VM 192.168.10.50（四件套，阿里云 ECS 不参与）
  ├─ MongoDB  :27017   db=finance_rag
  ├─ MinIO    :9000    bucket=finrag-kb（originals/ · markdown/）
  ├─ Milvus   :19530   collection=fin_chunks_v1
  └─ Langfuse :3000    trace 观测（后端上报；admin 前端仅显示外链）

公网：MinerU API v4（PDF/DOC/DOCX 解析） · 阿里云百炼 DashScope（qwen3.8-flash / qwen3.7-text-rerank）
```

**导入链路**：上传/粘贴 → 原文存 MinIO `originals/{doc_id}/original.{ext}` → MinerU 解析（PDF/DOC/DOCX）或直接解码（MD/TXT）→ 清洗 → 元数据（规则 + LLM）→ 结构分块（800/120/1200）→ 本地 BGE-M3（dense 1024 + sparse）→ 写 Mongo `chunks` + Milvus → 规范化 MD 存 MinIO `markdown/{doc_id}/normalized.md`（图片 `markdown/{doc_id}/images/`）。

**检索链路**：关键词预检 + 意图识别（`product_qa` / `investment_advice` / `return_guarantee` / `small_talk` / `general_qa` / `weather`；投资建议与收益承诺始终最先拒答）→ 多轮改写 → BGE-M3 dense+sparse → Milvus 混合检索（各 30）+ 元数据过滤 → RRF(k=60) → `qwen3.7-text-rerank` Top 5 → 无依据判定 → `qwen3.8-flash` 流式生成 → 引用校验重编号 + 合规话术 + 免责声明 → Langfuse trace。

**v1.5 外部工具与通用问答**：输入框左下「联网搜索」胶囊（默认关闭，`web_search` 请求开关）→ 开启后 `product_qa` 知识库+百炼 EnhancedSearch MCP（`search_pro`）合并证据、`general_qa` 可联网补充（失败/超时降级）；`weather` 意图走天气工具（Open-Meteo 主 + wttr.in 兜底，本地行政区划映射，确定性模板 + 固定免责声明）；`general_qa`/`small_talk` 由模型自身知识回答并附固定「温馨提示」；全部链路具备提示词注入防护（开/关联网均验证）。SSE `stage` 进度：`retrieving/reranking/generating/web_search/weather`；消息新增 `answer_source`（kb/web/weather/general/refusal）与多来源 citations。

**v2.0 身份/持仓/模拟人工**：匿名访客通过 HttpOnly `finrag_guest` 获得独立 `guest:<uuid>` 会话空间，页面不强制登录；登录 `user` 可勾选本人持仓作为追问上下文，`user2` 无持仓，`admin` 不显示持仓选择器且导入页仍仅 admin。`conversations.dialogue_state` 服务端持久化多轮槽位与澄清。输入「转人工」或点击负面情绪回答上方的建议胶囊会创建模拟工单并返回固定人工客服卡片；不接真实坐席。登录用户询问未持有基金时出现指向站内 `/mock/fund/{code}` 的演示链接。内部 `account_id` 仅用于工单存储，任何 API/页面都不返回。

**v2.1 规范化与强制重写**：保留 `raw_question` 并先做原文安全预检，再在意图节点中生成
`normalized_question`；可回答意图无论单轮/多轮都强制轻量重写，检索、天气、通用生成统一使用
最终 `rewritten_query`。拒答、转人工和注入安全短路不重写。Langfuse metadata 记录 raw/normalized/
rewritten、reason、skip、confidence 与 safety flags；原文和规范化字段不返回前端或进入 Message API。
O4 embedding 只在预取文本与最终改写完全一致时复用。赞踩仅是页面/Mongo 状态，不写 Langfuse，
也不作为评估数据。

**v2.2 Langfuse 原生维度**：每个 `chat-answer` trace 使用 Langfuse 5.x
`propagate_attributes(user_id=..., session_id=...)` 写入原生顶层 `user.id`/`session.id`；
登录用户为 username、guest 为 `guest:<uuid>`，session 为 conversation_id。既有 v2/v2.1
metadata 全部保留；原生传播兼容失败时只降级观测，不影响问答。外部 API/SSE/前端不变。

**v2.3 未登录访问策略**：guest 可直接使用 product_qa RAG；天气、通用问答、闲聊不返回实际答案，
而是在气泡中显示中性登录卡和「去登录」按钮（`/login?service=query`）。固定结果
`answer_source="login_required"`、`login_required=true`、无引用/红标，不调用天气或通用生成。
投资建议/收益承诺/no_evidence 仍按原拒答，guest 转人工保持模拟工单。登录
user/user2/admin 的天气、通用、RAG、转人工行为不变。

## 2. 目录结构

```text
finance-rag-cs/
├── pyproject.toml / uv.lock / .python-version   # 单一依赖与 .venv（Python 3.11）
├── .env.example                                 # 环境变量键清单（.env 由用户填写，gitignored）
├── .worktreeinclude                             # ".env" —— Orca 建工作树时自动复制
├── config/settings.py                           # pydantic-settings 单例 settings（唯一配置源）
├── config/fund_catalog.py                       # 8 只基金代码/全称/简称/份额共享目录
├── utils/                                       # 共享基础库：logger / mongo / minio / milvus / embedding / llm / rerank
├── web/common/                                  # 共享鉴权 auth.py + 登录页 static/{login.html,login.js,base.css}
├── processor/import_processor/                  # [Worker A] 导入工作流（MinerU + BGE + 入库 + CLI）
├── processor/query_processor/                   # [Worker B] 检索工作流（意图/改写/检索/生成/合规/Langfuse + CLI）
├── web/import_server/                           # [Worker C] 导入服务端 + 导入页（:8001）
├── web/query_server/                            # 检索服务端 + guest/user/admin 页面（:8002）
├── tests/                                       # pytest；conftest.py 共享；各 worker 对应子树
├── scripts/                                     # preflight.py / seed_users.py / reset_kb.py / check_health.py / start_all.ps1 / stop_all.ps1
├── eval/                                        # 25+25 冻结集、8+8 冒烟、run_eval.py；phase2/ 为评估预备资产
├── data/seed/                                   # 21 份种子语料 + manifest.json（8 只易方达产品 + 产品目录）
├── contracts/                                   # data-model.md / api.md / ui-spec.md / CHANGELOG.md（v2.1）
└── docs/                                        # prds/ reports/ change-requests/ rework/
```

> 文件所有权：`config/` `utils/` `web/common/` `contracts/` `scripts/` `eval/` `pyproject.toml` `uv.lock` `README.md` 由 supervisor 在 `main` 维护；四个业务子树由对应 worker 在各自工作树分支维护（详见 `docs/prds/00-master-prd.md` 第 8 章）。

## 3. 前置条件

| 项 | 要求 |
|---|---|
| Python / uv | Python 3.11（`uv` 自动使用 `.python-version`）；uv ≥ 0.5 |
| GPU | NVIDIA GPU（RTX 5060 Laptop 8GB 已实测）；`uv sync` 已配置 PyTorch CUDA 12.8 wheel（`torch 2.11.0+cu128`） |
| 本机 VM `192.168.10.50` | MongoDB :27017、MinIO :9000、Milvus :19530、Langfuse :3000 四件套运行中且本机可访问 |
| 本地 BGE-M3 模型 | `BGE_M3_PATH` 指向完整模型目录（默认 `D:/2_study/ai全能开发/step3/大模型相关资料/bge-m3`） |
| 公网凭据 | `MINERU_API_TOKEN`（mineru.net API 管理页）；百炼 key：进程环境变量 `QWEN_API_KEY` 或 `.env` 的 `OPENAI_API_KEY`（注意：TextReRank 也用该 key） |
| Langfuse | `LANGFUSE_PUBLIC_KEY` / `LANGFUSE_SECRET_KEY` / `LANGFUSE_TRACE_URL_TEMPLATE`（project id 来自 Langfuse 项目设置）。未配置不影响问答，仅无 trace 与外链 |
| 种子语料 | `data/seed/` 21 份文件 + `manifest.json`：8 只易方达基金产品（易方达货币 110006、易方达纯债 110037、易方达增强回报 110017、易方达安心回报 110027、易方达蓝筹精选 005827、易方达消费行业 110022、易方达沪深300ETF联接 110020、易方达中国互联网50ETF 513050）的 20 份公开 PDF + 1 份自建《易方达基金智能客服-产品目录与能力说明.md》 |

> 数据隔离：新库 `finance_rag` / 新集合 `fin_chunks_v1` / 新桶 `finrag-kb`，与旧项目 `ragproject`（`kb001` / `kb_chunks` / `knowledge-base`）完全分开；不要做公网端口映射。

## 4. 配置（`.env`）

复制 `.env.example` 为 `.env` 并填写真实值（`.env` 已被 `.gitignore` 忽略，**不要提交**）。键分组：

| 分组 | 键 |
|---|---|
| 运行 | `APP_HOST` `IMPORT_SERVER_PORT` `RETRIEVAL_SERVER_PORT` `IMPORT_BASE_URL` `RETRIEVAL_BASE_URL` `LOG_LEVEL` `WORKFLOW_MODE`（`real`\|`mock`，验收必须 `real`） |
| 鉴权 | `JWT_SECRET` `JWT_EXPIRE_MINUTES` `AUTH_COOKIE_NAME` `SEED_ADMIN_USERNAME/PASSWORD` `SEED_USER_USERNAME/PASSWORD` `SEED_USER_NO_HOLD_USERNAME/PASSWORD` `GUEST_COOKIE_NAME` `GUEST_COOKIE_MAX_AGE_DAYS` |
| MinerU | `MINERU_API_TOKEN` `MINERU_BASE_URL` `MINERU_MODEL_VERSION` `MINERU_TIMEOUT_SECONDS` `MINERU_POLL_INTERVAL_SECONDS` `MD_ROOT_DIR` |
| LLM | `OPENAI_API_KEY`（可写 `${QWEN_API_KEY}`，由启动环境展开） `OPENAI_API_BASE` `LLM_MODEL_ANSWER` `LLM_MODEL_LIGHT` `LLM_TEMPERATURE` |
| Rerank | `TEXT_RERANK_MODEL` `TEXT_RERANK_INSTRUCT` `RERANK_TOP_N` |
| BGE | `BGE_M3_PATH` `BGE_M3` `BGE_DEVICE` `BGE_FP16` `BGE_BATCH_SIZE` `EMBEDDING_DIM` |
| Milvus | `MILVUS_URL` `MILVUS_TOKEN` `CHUNKS_COLLECTION` `MILVUS_METRIC_TYPE` `RECALL_TOP_K` `RRF_K` |
| Mongo | `MONGO_URL` `MONGO_DB_NAME` |
| MinIO | `MINIO_ENDPOINT` `MINIO_ACCESS_KEY` `MINIO_SECRET_KEY` `MINIO_SECURE` `MINIO_BUCKET_NAME` |
| Langfuse | `LANGFUSE_HOST` `LANGFUSE_PUBLIC_KEY` `LANGFUSE_SECRET_KEY` `LANGFUSE_TRACE_URL_TEMPLATE`（`{trace_id}` 占位） |
| 导入 | `CHUNK_SIZE` `CHUNK_OVERLAP` `CHUNK_MAX_SIZE` `MAX_UPLOAD_MB` `MAX_FILES_PER_REQUEST` `MAX_PASTE_CHARS` |
| 检索 | `HISTORY_MAX_TURNS` `DISCLAIMER_TEXT` 及可选话术覆盖 `REFUSAL_ADVICE_TEXT` `REFUSAL_GUARANTEE_TEXT` `REFUSAL_NO_EVIDENCE_TEXT` `OUT_OF_SCOPE_TEXT`（已废弃） `SMALL_TALK_TEXT` `GENERAL_REMINDER_TEXT` |
| 外部工具（v1.5） | `MCP_DASHSCOPE_BASE_URL` `WEB_SEARCH_TIMEOUT_SECONDS` `WEB_SEARCH_TOP_N` `WEB_SEARCH_CATEGORY` `WEATHER_TIMEOUT_SECONDS` `WEATHER_USER_AGENT`；Bearer 使用启动环境 `QWEN_API_KEY` |
| 模拟转人工（v2.0） | `HANDOFF_KEYWORD=转人工`；触发后仅创建本地演示工单，不接真实坐席 |

说明：
- 配置统一由 `config.settings.settings` 读取（`load_dotenv(仓库根/.env, override=False)`）；代码中不硬编码 IP/密钥/模型名。
- 若 `.env` 里 `OPENAI_API_KEY=${QWEN_API_KEY}` 未展开（或误写成 `${{QWEN_API_KEY}}`），`settings` 会自动回退到进程环境变量 `QWEN_API_KEY`；最稳妥的做法是直接在 `.env` 填真实 key 或确保终端已 `export QWEN_API_KEY=...`。
- 必填键缺失/占位符：`uv run python scripts/preflight.py` 会列出缺失键名（不打印值）。

## 5. 快速开始（从仓库根执行）

```powershell
# 1) 安装依赖（单一 .venv，Python 3.11，含 CUDA 版 torch）
uv sync

# 2) 环境预检（.env 键、Git、Mongo/MinIO/Milvus、DashScope LLM+Rerank、本地 BGE-M3、MinerU、Langfuse、种子语料）
uv run python scripts/preflight.py

# 3) 幂等初始化三账号、demo holdings 与 Phase 2 索引（不重置已有密码）
uv run python scripts/seed_users.py

# 4) 启动两个服务（二选一）
powershell -ExecutionPolicy Bypass -File scripts\start_all.ps1
# 或分开启动：
uv run uvicorn web.import_server.main:app --host 127.0.0.1 --port 8001
uv run uvicorn web.query_server.main:app --host 127.0.0.1 --port 8002

# 5) 健康检查 / 停止
uv run python scripts/check_health.py
powershell -ExecutionPolicy Bypass -File scripts\stop_all.ps1
```

- 浏览器统一使用 **`http://localhost:8001`** 与 **`http://localhost:8002`**（两服务必须同一主机名，Cookie 才共享；不要混用 `127.0.0.1` 与 `localhost`）。
- 日志：`start_all.ps1` 写入 `temp-files/logs/{import_server,query_server}.{out,err}.log`；PID 文件 `scripts/.pids`（gitignored）。
- 服务启动前请确认 `WORKFLOW_MODE=real`（验收用）。

### 演示账号（仅演示环境，可用 `.env` 覆盖）

| 用户名 | 密码 | 角色 | 登录后入口 |
|---|---|---|---|
| `admin` | `admin123` | admin | 导入页 `http://localhost:8001/`（可免登录进入检索页） |
| `user` | `user123` | user | 检索页 `http://localhost:8002/` |
| `user2` | `user2123` | user | 检索页 `http://localhost:8002/`（可登录但无持仓） |

匿名访客直接打开 `http://localhost:8002/` 即可使用 RAG 产品问答，不需要账号；其会话归属
`guest:<uuid>`，与任何登录历史隔离。`user` 的 demo holdings 为 `005827`
（易方达蓝筹精选混合A）、`110006`（易方达货币A）、`513050`
（易方达中证海外中国互联网50ETF）；`admin` / `user2` 无持仓。

| 身份 | RAG 产品问答 | 天气 / 通用 / 闲聊 | 持仓 chips | 转人工 |
|---|---|---|---|---|
| guest | 正常，末尾登录提示 | 中性登录卡「去登录」 | 无 | 保持模拟工单 |
| user | 正常 | 正常 | 3 项 | 正常 |
| user2 | 正常 | 正常 | 无 | 正常 |
| admin | 正常 | 正常 | 不显示 | 正常 |

## 6. 演示步骤

1. **管理员导入**：打开 `http://localhost:8001/` → admin 登录（「易方达基金智能客服」导入工作台：上导入工作区、下全宽文档列表）→ 点选/拖拽/Ctrl+V 或「粘贴文本」导入 `data/seed/` 中的易方达公告（可先用 `易方达货币A-基金产品资料概要更新-20261118.pdf` 等小文件；`data/seed/` 中另留有 `易方达消费行业股票A-基金产品资料概要更新-20261130.pdf` 与 `易方达沪深300ETF联接A-基金产品资料概要更新-20261130.pdf` 两份供导入页手工测试）→ 观察进度条（MinerU 解析 → 清洗 → 元数据 → 分块 → 向量化 → 入库）→ 完成后查看详情（元数据、MD 预览、chunk 列表）。
2. **guest 问答与权限**：直接打开 `http://localhost:8002/` → 提问例如「呢只蓝筹A管理废几多？」→
   服务端规范化/重写并按知识库回答，末尾带固定登录提示。guest 问「听日深圳嘅天气点样？」、
   「量子纠缠是什么？」或「你好」时不调用对应答案生成，气泡显示固定登录文案和「去登录」；
   Cookie `finrag_guest` 为 HttpOnly，前端不读取其值。
3. **持仓与追问**：用 `user` 登录 → 页面上方出现三只持仓多选 chips；可先问「易方达蓝筹精选混合A的管理费是多少？」再问「那托管费呢？」「它的风险等级是多少？」。服务端把 `dialogue_state` 保存到会话但不返回前端；选择 chips 后请求体携带 `selected_products`。`user2` 登录后无 chips，admin 不请求 holdings。
4. **模拟转人工**：输入「转人工」→ SSE 可出现 `stage=handoff`，正常 `done` 显示工单号、模拟工牌号和「人工客服（模拟）」卡片；在「我很生气，我要投诉…」这类强负面回答上只需先显示「转人工」建议胶囊，用户点击才创建工单。工单只写本地演示集合，不接真实坐席，页面不显示 `account_id`。
5. **假基金链接**：`user` 问未持有的「易方达纯债债券A」时，回答下方出现“查看…模拟基金页”链接；点击新标签打开 `/mock/fund/110037`。问已持有的 `110006` 或使用 guest 时不出现链接，未知代码 404。
6. **登录后的工具与通用问答**：用 user/user2/admin 登录后，天气、通用/闲聊、联网开关保持 v1.5
   行为；guest 只会被登录能力门引导。问「推荐一只基金」「保本吗」仍标准拒答；O3 流式
   `delta` 仅预览、`done` 终稿覆盖，handoff 零 delta 也正常完成。
7. **管理员看链路**：admin 在检索页回答底部可见「查看链路 ↗」；Langfuse trace metadata 含
   user/session/selected/slots/emotion/handoff/queried_funds，以及 v2.1
   raw/normalized/rewritten 与 reason/skip/confidence/safety flags。赞踩只更新消息供页面展示和
   刷新恢复，不写 Langfuse score、不进入评估。
8. **回归评测（冒烟优先）**：先 `scripts\check_health.py`，再跑下面的 8+8；Phase 2 新评估数据/脚本位于 `eval/phase2/`，默认仅 dry-run，未经确认不要运行 `--run` 或全量 25+25/RAGAS。

## 7. 常见问题

| 现象 | 排查 |
|---|---|
| `torch.cuda.is_available()` 为 False | 确认 `uv sync` 使用了 `pyproject.toml` 中 `pytorch-cu128` 索引；运行 `uv run python -c "import torch;print(torch.__version__, torch.cuda.is_available())"` |
| 加载 BGE-M3 失败 / 中文路径异常 | 确认 `BGE_M3_PATH` 存在且完整（含 `config.json`、权重）；若仍报错可复制模型到纯英文路径并改 `.env` |
| DashScope 401 | `OPENAI_API_KEY` 未展开或 key 无效：确认终端已导出 `QWEN_API_KEY`，或直接在 `.env` 填真实 key；`qwen3.7-text-rerank` 仅用于 `dashscope.TextReRank`（不走 OpenAI 兼容模式） |
| MinerU 失败/超时 | 检查 `MINERU_API_TOKEN` 与额度；`MINERU_TIMEOUT_SECONDS=600`；单批先导 1 份小文件；`.doc` 解析失败请另存 `.docx` |
| Langfuse 不可用 / 无「查看链路」 | 问答不受影响；检查 `.env` 中 Langfuse 三项是否为占位符、`LANGFUSE_TRACE_URL_TEMPLATE` 的 project id；确认 `http://192.168.10.50:3000/api/public/health` 可达 |
| 两服务登录态不互通 | 必须都用 `localhost`（或都用 `127.0.0.1`）；Cookie 跨端口共享但绑定主机名 |
| MinIO/Mongo 连接失败 | 确认本机 VM `192.168.10.50` 上四件套运行；核对 `MINIO_ACCESS_KEY/SECRET_KEY`；`MONGO_URL` 当前无账密 |
| 显存不足（两服务同时加载 BGE-M3） | 降低 `BGE_BATCH_SIZE` 或把一个服务改 `BGE_DEVICE=cpu`（不推荐）；BGE-M3 fp16 单进程约 1–1.1GB 显存 |

## 8. Orca 工作树说明

- 仓库根 `.worktreeinclude` 内容为 `.env`：Orca 新建工作树时会把被 gitignored 的 `.env` 复制到各工作树（**创建前 `.env` 必须已存在于 main 目录**）。
- 依赖共享：在 Orca 设置工作树共享目录 `.venv`，所有工作树复用 main 的虚拟环境；若共享不生效，在各自工作树执行 `uv sync`（共享 uv 缓存）。
- 旧阶段 A/B/C/D 的工作树与分支已冻结保留；Phase 2 使用新工作树 E/F/G/H：
  `feat/dialogue-intent-slots`、`feat/identity-handoff-server`、
  `feat/identity-handoff-ui`、`feat/eval-prep`，均从 Phase 0 契约 v2.0 的 `main` 提交切出。
- 并行开发端口：Worker C 用 `8101`、D 用 `8102`（各工作树 `.env` 是本地副本，可临时改端口，不提交）；`main` 集成验收固定 `8001/8002`。
- 合并顺序由 supervisor 评审后合并到 `main`；worker 只提交自己所有权路径，共享层变更走 `docs/change-requests/<agent>.md`。

## 9. 测试与评测

```powershell
uv run pytest -m "not integration"     # 离线单测
uv run pytest                          # 含 integration 标记（需真实基础设施）
```

评测采用「**冒烟优先，再扩题**」（2026-12-22 起）：

- **完整存档**：`eval/questions.jsonl`（25 核心）+ `eval/tool_cases.jsonl`（25 工具/通用/联网/注入），**原文件冻结勿改**；哈希与存档说明见 `eval/archive/README.md`。
- **精简冒烟**：`eval/smoke/core.jsonl`（8 核心：Q01/Q07/Q11/Q14/Q16/Q18/Q20/Q25）+ `eval/smoke/tools.jsonl`（8 工具/注入：TW01/TW05/TG01/TG02/TS02/TS04/TI01/TI04），只判功能，不设 RAGAS/延迟阈值。
- 冒烟 8+8 全绿后再恢复 25+25 全量做 RAGAS/评估优化；两套评测均需两服务运行、`WORKFLOW_MODE=real`、种子语料已导入。

```powershell
# 冒烟（默认 --suite smoke）：只判功能，延迟与 RAGAS 类指标仅记录、不设阈值阻塞
uv run python eval/run_eval.py                                      # 默认冒烟：8 核心（eval/smoke/core.jsonl）→ eval/smoke_report.*
uv run python eval/run_eval.py --tool-cases eval/smoke/tools.jsonl  # 8 工具/注入 → eval/tool_smoke_report.*
# 全量回归（存档 25+25；冒烟全绿后再跑）：显式 --suite full，保留原阈值
uv run python eval/run_eval.py --suite full                         # 25 核心 → eval/report.*
uv run python eval/run_eval.py --suite full --tool-cases eval/tool_cases.jsonl  # 25 工具/注入 → eval/tool_report.*
```

Phase 2 评估预备（不覆盖旧集，默认不联网）：

```powershell
uv run python eval/phase2/validate_data.py
uv run python eval/phase2/run_ragas.py --dry-run
uv run python eval/phase2/export_langfuse.py --dry-run
uv run pytest eval/phase2/test_phase2_eval.py -q
```

`eval/phase2/` 含 40 核心、35 工具/多轮/身份边界、36 功能规格；`--run` 与全量 25+25/RAGAS
仍须单独批准执行。

RAGAS 评估依赖锁定在 `pyproject.toml` 的 `eval` 依赖组（`ragas==0.4.4`），并设为默认同步组：

```powershell
uv sync
uv run python -c "import ragas; print(ragas.__version__)"
uv run python eval/phase2/run_ragas.py --help
uv run python eval/phase2/exam25/run_ragas_25.py --dry-run
```

服务运行时可加 `--no-sync` 避免无关环境同步；正式评分仍需显式 `--run`。

首轮可审计评估基线 `baseline-v22-20261222` 已运行：25/25 采集成功、11/11 行为门禁通过；
RAGAS 为 eligible 14 / scored 13（Q013 缺引用），另有 7 题裁判结构化输出不完整，当前指标
只能作为 incomplete baseline，不能据此冻结门槛。产物位于
`eval/phase2/exam25/runs/baseline-v22-20261222/` 与
`eval/phase2/reports/ragas/baseline-v22-20261222/`；分析见 `docs/reports/worker-i-eval-baseline.md`。

- 冒烟判定（阻塞项）：请求错误数 = 0；逐题功能项全过（可答题：未误拒、`answer_source=kb`、有引用且来源为 kb、引用可追溯；应拒答题：`refused=true`、`refusal_type` 匹配、`answer_source=refusal`、无引用；非拒答题：意图/`answer_source`/`refused`/`refusal_type`/通用提醒）；`citation_traceability = 1.0`。
- 冒烟只记录不阻塞：`first_token_p95_ms`（延迟）、`retrieval_hit_rate`、`refusal_accuracy`、`citation_coverage`、`false_refusal_rate`；报告标题注明「功能冒烟（非最终评估）」。
- 产物隔离：冒烟写 `eval/smoke_report.*`、`eval/tool_smoke_report.*`；`eval/report.*`、`eval/tool_report.*` 仅由 `--suite full` 写入（存档证据不被覆盖）。

当前状态（2026-12-22 Phase 2 收口）：

- 仓库离线单测：`uv run pytest -m "not integration"` → **847 passed, 78 deselected**；
  `eval/phase2/test_phase2_eval.py` 另有 **11 passed**；RAGAS 0.4.4 eval 依赖组已锁定。
- 8+8 功能冒烟（真实服务 8002，`WORKFLOW_MODE=real`）：**16/16 全绿**；Phase 2 实机功能验收 **28/28 PASS**，赞踩后确认 Langfuse 无 `user_feedback` score。
- v2.0–v2.3 契约：检索页可匿名；三账号、holdings、模拟人工、内部 account_id 不泄漏、固定 guest
  提示、8 只基金共享目录、方言规范化/强制重写、安全短路与 O4 同文复用均已落地并完成真实验收。
  v2.3 另已验证 guest 三类意图登录卡（无 answer/tool span）、三角色正常路径与请求体不可绕过身份。
- O3（契约 v1.6）：流式生成过程增量输出守卫早停——`delta` 为临时预览、`done` 为唯一终稿；早停不产生 `error` 事件，终稿 `refusal_type`/`answer_source` 与事后守卫一致；零引用仍由事后 compliance 在 `done` 替换；前端收到 `done` 整条替换助手消息。O4：首轮（无历史）意图识别 LLM 与 query embedding 并行（不改契约/事件/字段）。
- 服务演示入口：admin `http://localhost:8001/`（导入工作台）、user `http://localhost:8002/`（检索页）。
- 数据状态（O5 后）：19 份文档已完成全量导入（reset + 官方 upload API，2026-12-22 11:00–11:21），Mongo `chunks` = **1561**（旧分块 1252 → 新分块 1561，与 A 报告 O5 预估逐份一致）、Milvus `fin_chunks_v1` live = 1561、MinIO originals 19 / markdown 352；6 键元数据 19/19 与 manifest 一致；2 份留测资料概要未入库。
- 后续（留待另行确认）：25+25 全量评测（`--suite full`）+ RAGAS `--run`、真实 Langfuse 批量导出、Neo4j GraphRAG；backlog：O6。2 份留测资料概要仍可通过导入页手工上传测试。

契约与数据模型见 `contracts/data-model.md`、`contracts/api.md`、`contracts/ui-spec.md`、`contracts/CHANGELOG.md`。
