# 易方达基金智能客服 · RAG 系统

> 项目代号：`finance-rag-cs`　｜　文档基线：PRD **v1.2**（`docs/prds/`）　｜　契约：`contracts/` **v1.5**
> 定位：作品集 / 面试演示级 demo，方向 C「易方达单公司」——面向**易方达基金 8 只产品**的智能客服：管理员导入产品公告（PDF / Word / Markdown / TXT），经 MinerU 解析、清洗、元数据抽取、结构分块、本地 BGE-M3 向量化后入库；普通用户获得带引用、可拒答、有免责声明、可多轮追问、流式输出的回答。界面品牌统一为「易方达基金智能客服」（仓库名/PRD 代号 `finance-rag-cs` 不变）。

## 1. 架构

```text
浏览器（本机）
  ├─ 导入页  http://localhost:8001  (admin)
  └─ 检索页  http://localhost:8002  (user / admin)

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

## 2. 目录结构

```text
finance-rag-cs/
├── pyproject.toml / uv.lock / .python-version   # 单一依赖与 .venv（Python 3.11）
├── .env.example                                 # 环境变量键清单（.env 由用户填写，gitignored）
├── .worktreeinclude                             # ".env" —— Orca 建工作树时自动复制
├── config/settings.py                           # pydantic-settings 单例 settings（唯一配置源）
├── utils/                                       # 共享基础库：logger / mongo / minio / milvus / embedding / llm / rerank
├── web/common/                                  # 共享鉴权 auth.py + 登录页 static/{login.html,login.js,base.css}
├── processor/import_processor/                  # [Worker A] 导入工作流（MinerU + BGE + 入库 + CLI）
├── processor/query_processor/                   # [Worker B] 检索工作流（意图/改写/检索/生成/合规/Langfuse + CLI）
├── web/import_server/                           # [Worker C] 导入服务端 + 导入页（:8001）
├── web/query_server/                            # [Worker D] 检索服务端 + 检索页（:8002）
├── tests/                                       # pytest；conftest.py 共享；各 worker 对应子树
├── scripts/                                     # preflight.py / seed_users.py / reset_kb.py / check_health.py / start_all.ps1 / stop_all.ps1
├── eval/                                        # 题库与评测：questions.jsonl（25 存档）/ tool_cases.jsonl（25 存档）/ smoke/（8+8 冒烟）/ run_eval.py / archive/README.md
├── data/seed/                                   # 21 份种子语料 + manifest.json（8 只易方达产品 + 产品目录）
├── contracts/                                   # data-model.md / api.md / ui-spec.md / CHANGELOG.md（v1.5）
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
| 鉴权 | `JWT_SECRET`（≥32 字节随机串，建议 `python -c "import secrets;print(secrets.token_hex(32))"`） `JWT_EXPIRE_MINUTES` `AUTH_COOKIE_NAME` `SEED_ADMIN_USERNAME/PASSWORD` `SEED_USER_USERNAME/PASSWORD` |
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
| 外部工具（v1.5） | `MCP_DASHSCOPE_BASE_URL`（百炼 EnhancedSearch MCP）`WEB_SEARCH_TIMEOUT_SECONDS` `WEB_SEARCH_TOP_N` `WEB_SEARCH_CATEGORY`（空=综合/可选 `finance`）`WEATHER_TIMEOUT_SECONDS` `WEATHER_USER_AGENT`；Bearer 使用启动环境 `QWEN_API_KEY` |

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

# 3) 初始化演示账号（幂等：admin / user，bcrypt，已存在不覆盖密码）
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

## 6. 演示步骤

1. **管理员导入**：打开 `http://localhost:8001/` → admin 登录（「易方达基金智能客服」导入工作台：上导入工作区、下全宽文档列表）→ 点选/拖拽/Ctrl+V 或「粘贴文本」导入 `data/seed/` 中的易方达公告（可先用 `易方达货币A-基金产品资料概要更新-20261118.pdf` 等小文件；`data/seed/` 中另留有 `易方达消费行业股票A-基金产品资料概要更新-20261130.pdf` 与 `易方达沪深300ETF联接A-基金产品资料概要更新-20261130.pdf` 两份供导入页手工测试）→ 观察进度条（MinerU 解析 → 清洗 → 元数据 → 分块 → 向量化 → 入库）→ 完成后查看详情（元数据、MD 预览、chunk 列表）。
2. **普通用户问答**：打开 `http://localhost:8002/` → user 登录 → 点示例问题或输入「易方达货币A的基金代码、管理费和托管费分别是多少？」→ 等待中显示阶段进度，随后流式回答 + `[n]` 引用芯片 + 来源卡片 + 免责声明 + 赞/踩。流式中的 `delta` 为临时预览，最终以 `done` 整条覆盖当前助手消息；输出守卫可在生成中早停，由 `done` 返回最终拒答/安全回复（不产生错误提示，见契约 v1.6 §3.5）。
3. **合规拒答**：问「推荐一只基金」→ 投资建议拒答；问「保本吗 / 稳赚吗」→ 收益承诺拒答；问知识库没有的问题 → 无依据话术；问天气 → 越界话术。
4. **多轮追问**：先问「易方达蓝筹精选混合A的管理费是多少？」再问「它的赎回费呢？」→ 改写后引用仍指向正确产品。
5. **筛选**：页面「产品类型」「风险等级」下拉生效；问题中提及已入库产品名时自动聚焦该产品。
6. **管理员看链路**：admin 在检索页回答底部可见「查看链路 ↗」→ 打开 Langfuse 对应该次 trace（user 看不到入口；普通用户界面不显示拒答徽标）。
7. **联网与通用问答（v1.5）**：输入框左下打开「联网搜索」后提问；问「宝安区明天天气怎么样？」→ 天气工具；问「1+1等于几 / 量子纠缠是什么」→ 模型通用回答 + 温馨提示（不显示拒答红标）。
8. **回归评测（冒烟优先）**：`uv run python eval/run_eval.py` → 默认冒烟 8 核心（`eval/smoke/core.jsonl`，只判功能）→ `eval/smoke_report.md` / `smoke_report.json`；`uv run python eval/run_eval.py --tool-cases eval/smoke/tools.jsonl` → 8 工具/注入 → `eval/tool_smoke_report.md` / `tool_smoke_report.json`；全量 25+25 用 `--suite full`（`eval/report.*` / `eval/tool_report.*`，阈值见 PRD 13.2，`web_search=false` 基线）；`--web-search` 可对基线题开启联网。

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
- 四个 worker 工作树各自从 `main` 的 Phase 0 提交切出，分支：`feat/import-processor`（A）、`feat/query-processor`（B）、`feat/import-server`（C）、`feat/query-server`（D）。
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

- 冒烟判定（阻塞项）：请求错误数 = 0；逐题功能项全过（可答题：未误拒、`answer_source=kb`、有引用且来源为 kb、引用可追溯；应拒答题：`refused=true`、`refusal_type` 匹配、`answer_source=refusal`、无引用；非拒答题：意图/`answer_source`/`refused`/`refusal_type`/通用提醒）；`citation_traceability = 1.0`。
- 冒烟只记录不阻塞：`first_token_p95_ms`（延迟）、`retrieval_hit_rate`、`refusal_accuracy`、`citation_coverage`、`false_refusal_rate`；报告标题注明「功能冒烟（非最终评估）」。
- 产物隔离：冒烟写 `eval/smoke_report.*`、`eval/tool_smoke_report.*`；`eval/report.*`、`eval/tool_report.*` 仅由 `--suite full` 写入（存档证据不被覆盖）。

当前状态（2026-12-22 11:55）：

- 离线单测：`uv run pytest -m "not integration"` → **728 passed, 78 deselected**（0 failed；集成用例默认 deselect；含 O3 流式守卫 17 项、O4 并行 embedding 6 项）。
- 8+8 功能冒烟（真实服务 8002，`WORKFLOW_MODE=real`）：**核心 8/8 + 工具/注入 8/8 全绿**（`eval/smoke_report.md/.json`、`eval/tool_smoke_report.md/.json`）；`answer_source`、多来源 citations、SSE `stage`（retrieving/reranking/generating/web_search/weather）、真实 `trace_id` 均已验证；O5 全量重导后与 O3/O4 合并后均已复跑，仍 16/16 全绿。
- O3（契约 v1.6）：流式生成过程增量输出守卫早停——`delta` 为临时预览、`done` 为唯一终稿；早停不产生 `error` 事件，终稿 `refusal_type`/`answer_source` 与事后守卫一致；零引用仍由事后 compliance 在 `done` 替换；前端收到 `done` 整条替换助手消息。O4：首轮（无历史）意图识别 LLM 与 query embedding 并行（不改契约/事件/字段）。
- 服务演示入口：admin `http://localhost:8001/`（导入工作台）、user `http://localhost:8002/`（检索页）。
- 数据状态（O5 后）：19 份文档已完成全量导入（reset + 官方 upload API，2026-12-22 11:00–11:21），Mongo `chunks` = **1561**（旧分块 1252 → 新分块 1561，与 A 报告 O5 预估逐份一致）、Milvus `fin_chunks_v1` live = 1561、MinIO originals 19 / markdown 352；6 键元数据 19/19 与 manifest 一致；2 份留测资料概要未入库。
- 后续（留待优化阶段）：25+25 全量评测（`--suite full`）+ RAGAS 优化、Neo4j GraphRAG；backlog：O6。2 份留测资料概要仍可通过导入页手工上传测试。

契约与数据模型见 `contracts/data-model.md`、`contracts/api.md`、`contracts/ui-spec.md`、`contracts/CHANGELOG.md`。
