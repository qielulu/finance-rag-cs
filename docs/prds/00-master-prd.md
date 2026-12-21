# FinRAG CS 总 PRD（项目总览与决策基线）

> 项目代号：`finance-rag-cs`　｜　中文名：金融产品智能客服 RAG 系统
> 文档版本：**v1.2**（2026-12-21 修订：MinerU 解析、本机 GPU BGE-M3、单工程 uv 架构、Git/Orca 工作树协作；**部署改回本机 VM 192.168.10.50，阿里云 ECS 不参与**；补齐 env 映射与 Orca 步骤）
> 状态：决策已冻结，待开工　｜　读者：项目负责人（你）
> 5 份智能体任务书见文末「文档索引」。v1.0 → v1.1 → v1.2 变更见 `contracts/CHANGELOG.md`（supervisor 建库时落盘）。

---

## 1. 项目概览

### 1.1 一句话定位

一个面向**银行理财 / 公募基金产品咨询**的 RAG 智能客服演示系统：管理员在导入页上传公告（PDF / Word / Markdown / TXT），由 **MinerU** 解析为 Markdown（含图片抽取）并入库；普通用户在检索页获得**带引用、可拒答、有免责声明、可多轮追问、流式输出**的回答。

### 1.2 项目目标

1. 跑通完整 RAG 闭环：MinerU 解析 → 清洗/元数据/分块 → 本地 BGE-M3 向量化 → Milvus 混合检索 → 精排 → 合规生成 → 引用溯源。
2. 展示工程完整度：登录鉴权与角色隔离、两个独立 FastAPI 服务 + 网页、MongoDB / Milvus / MinIO / Langfuse 全部用上。
3. 展示**多智能体 + Git 工作树协作**：1 个 supervisor 在 `main` 管契约与验收，4 个 worker 在 Orca 的 4 个独立 worktree 分支并行开发，各自 commit / PR，supervisor 评审合并。
4. 产出可复现的验收证据：演示脚本、回归评测脚本与指标报告。

### 1.3 定位与范围护栏

- 定位：**作品集 / 面试演示级（demo）**，不是生产系统。
- 做：FastAPI 本机跑（:8001 / :8002）、BGE-M3 用本机 RTX 5060、MinerU 走云端 API、**Milvus / MinIO / MongoDB / Langfuse 全部用本机 VM `192.168.10.50` 上已部署的四件套**（阿里云 ECS 2C2G 不参与）。
- 不做：多租户、高可用、K8s、细粒度权限、用户注册与用户管理、审核发布流、自建爬虫系统、移动端专门适配、本地 OCR/PDF 解析、LibreOffice。

### 1.4 已冻结的关键决策（v1.2）

| # | 决策项 | 结论 |
|---|---|---|
| D01 | 业务场景 | 银行理财 / 公募基金产品客服（面向个人客户咨询客观产品信息） |
| D02 | 项目定位 | 作品集 / 面试 demo |
| D03 | 多智能体性质 | **开发期分工**：4 个 worker 并行 + 1 个 supervisor 验收；不是运行时多智能体 |
| D04 | 协作方式 | **Git 分支 + Orca 工作树**：`main` 为集成分支；4 个 worker 各占一个 worktree 分支；supervisor 在 `main` 维护契约/共享层/评测并评审合并 |
| D05 | 并行策略 | 四路全并行：服务端先用适配层 mock 跑通页面/API，workflow 合并后切 `WORKFLOW_MODE=real` |
| D06 | 工程结构 | **单工程 uv 架构**（对齐现有 `ragproject` 风格）：一个 `pyproject.toml` + `uv.lock`；`config/` + `utils/` + `processor/` + `web/` + `tests/` + `scripts/` + `eval/` + `data/seed/` + `docs/`；不再拆 4 个独立包、不再每模块一套 requirements/config |
| D07 | 文件所有权 | Worker A：`processor/import_processor/**`；B：`processor/query_processor/**`；C：`web/import_server/**`；D：`web/query_server/**`；各自 `tests/**` 对应子树。`config/` `utils/` `web/common/` `pyproject.toml` `uv.lock` `contracts/` `scripts/` `eval/` `README` 由 supervisor 在 `main` 维护，worker 只读、变更走 CR |
| D08 | PDF / Word 解析 | **MinerU 云端 API v4**（`mineru.net/api/v4`）：PDF / DOC / DOCX 统一走 MinerU（支持 `.doc`，官方支持 PDF、Doc、Docx、PPT、图片等；MinerU 4.x 原生解析 DOC/DOCX）；自动抽图，图片存 MinIO；MD / TXT 直接解码不走 MinerU；**不再需要 LibreOffice，不做本地 OCR** |
| D09 | Embedding | **本机 BGE-M3**（`BGE_M3_PATH` + RTX 5060 Laptop 8GB，`cuda:0`，fp16），由共享 `utils/embedding_utils.py` 进程内懒加载；**不再在 VM/云服务器自建 BGE 服务** |
| D10 | LLM / Rerank | 复用现有 env：`OPENAI_API_KEY` + `OPENAI_API_BASE`（DashScope 兼容模式），默认 `LLM_MODEL_ANSWER=LLM_MODEL_LIGHT=qwen3.8-flash`；重排用 DashScope `TextReRank`：`TEXT_RERANK_MODEL=qwen3.7-text-rerank` + `TEXT_RERANK_INSTRUCT`，Top 5 |
| D11 | 向量库 | Milvus（`MILVUS_URL=http://192.168.10.50:19530`，本机 VM）：collection `CHUNKS_COLLECTION=fin_chunks_v1`（新集合，不与旧项目 `kb_chunks` 混用）；字段 `dense_vector`(1024, COSINE) + `sparse_vector`(IP)；RRF(k=60) 混合检索 |
| D12 | 业务库 / 对象存储 | MongoDB（`MONGO_URL=mongodb://192.168.10.50:27017`，新库 `MONGO_DB_NAME=finance_rag`，旧 `kb001` 不用）与 MinIO（`MINIO_ENDPOINT=192.168.10.50:9000`，单桶 `MINIO_BUCKET_NAME=finrag-kb`，旧 `knowledge-base` 不用；前缀 `originals/`、`markdown/`），均在本机 VM |
| D13 | 部署拓扑 | **本机 Windows**：两个 FastAPI（8001/8002）+ 本机 BGE-M3 GPU；**本机 VM `192.168.10.50`**：Milvus + MinIO + MongoDB + Langfuse 四件套全部沿用；**公网**：MinerU API、阿里云百炼 DashScope。阿里云 ECS（2C2G）不参与本项目 |
| D14 | 部署决定（2026-12-21 确认） | 用户决定**不升级阿里云 ECS**，全部回到本机 VM；数据隔离靠新库 `finance_rag` / 新集合 `fin_chunks_v1` / 新桶 `finrag-kb`；VM 需确认四件套运行正常与凭据可用 |
| D15 | 语料来源 | 不做爬虫功能；主对话在 PRD 确认后联网找 20–25 份公开公告（公募基金为主 + 少量银行理财）放 `data/seed/` + `manifest.json` |
| D16 | 支持文件 | PDF、DOCX、DOC、MD、TXT；粘贴文本按 `.md` 处理；统一产出规范化 Markdown（PDF/Word 由 MinerU 产出 `full.md` + 图片） |
| D17 | 上传交互 | 点选本机文件 / 拖拽 / Ctrl+V 粘贴文件；另有粘贴纯文本入口；单文件 ≤20MB，单次 ≤10 个 |
| D18 | 导入链路 | MinerU 解析（PDF/DOC/DOCX）→ 清洗 → 元数据抽取（规则 + LLM）→ 结构分块 → 本地 BGE-M3 向量化 → 写 MinIO/Mongo `chunks`/Milvus；同文件名覆盖更新；无审核流 |
| D19 | 导入任务 | FastAPI `BackgroundTasks` + MongoDB 任务表 + 页面 1s 轮询；不引 Redis/Celery |
| D20 | 检索链路 | 关键词预检 + 意图识别 → 多轮改写 → BGE-M3 dense+sparse → Milvus 混合检索 + 元数据过滤 → RRF → `qwen3.7-text-rerank` → 无依据判定 → `qwen3.8-flash` 流式生成 → 引用/合规后处理 |
| D21 | 元数据过滤 | 页面提供「产品类型」「风险等级」两个筛选器；工作流自动识别问题里提到的已入库产品名并过滤 |
| D22 | 合规边界 | 三类硬拦截（① 投资建议/荐基荐股 ② 收益承诺/保本预测/内幕 ③ 无依据）+ 越界问题礼貌拒答 + 所有回答附免责声明 |
| D23 | 服务端形态 | 工作流是 `processor/` 下的 Python 模块，被对应 FastAPI 直接 import；两个服务端各自带原生 HTML/CSS/JS 页面；共用 `web/common/` 的鉴权与登录页 |
| D24 | 登录方案 | 共享 JWT Cookie（同 `JWT_SECRET`、Cookie 名 `finrag_token`，HttpOnly），账号存 MongoDB `users`；admin 可进两边并互跳，user 只能进检索页；预置 `admin`、`user`（bcrypt），不开放注册 |
| D25 | 会话存储 | MongoDB 持久化，仅本人可见；最近 6 轮用于改写；支持新建/删除/自动命名 |
| D26 | 可观测 / Langfuse | 检索全链路接 Langfuse（本机 VM）；后端 SDK 上报并拿到 `trace_id`；**前端不接 SDK**，仅由 `query_server` 对 admin 角色拼 `trace_url` 并在回答底部渲染「查看链路 ↗」外链；user 恒为 `null`；Langfuse 故障不影响问答 |
| D27 | 评测 | 25 题回归评测集 + `eval/run_eval.py` 指标脚本；阈值见第 13 章 |
| D28 | 依赖管理 | Python 3.11；`uv` 单一 `pyproject.toml` + `uv.lock`；一个 `.venv`（Orca 工作树共享） |
| D29 | 安全 | 密码 bcrypt；JWT/Cookie；`.env` 不进仓库（Orca `.worktreeinclude` 复制到各工作树）；密钥不进文档/日志；数据库仅在局域网 VM 上，不暴露公网；如 VM 启用账密则按 `.env` 填写 |
| D30 | PRD 交付 | 1 份总 PRD（本文件，Markdown + HTML）+ 5 份智能体任务书（Markdown） |

---

## 2. 用户与角色

| 角色 | 登录后入口 | 权限 |
|---|---|---|
| 游客（未登录） | 只能看到登录页 | 受保护页面 302 `/login`；受保护 API 返回 401 |
| 普通用户 `user` | 检索页 `http://localhost:8002/` | 问答、会话历史（仅自己）、筛选、赞/踩；**看不到导入入口**；访问导入页被重定向回检索页，导入 API 403；接口 `trace_url=null` |
| 管理员 `admin` | 导入页 `http://localhost:8001/` | 导入页全部功能 + 检索页全部功能；两个页面顶栏都有对方入口且免重新登录；回答底部有「查看链路 ↗」 |

预置账号（仅演示环境，可被 `.env` 覆盖）：

| 用户名 | 密码 | 角色 |
|---|---|---|
| `admin` | `admin123` | admin |
| `user` | `user123` | user |

> 两个服务必须用**同一主机名**访问（都 `localhost` 或都 `127.0.0.1`）；Cookie 跨端口共享，混用主机名会导致登录态不通。

---

## 3. 核心使用场景

### 3.1 管理员导入知识

1. 打开 `http://localhost:8001/` → 未登录跳 `/login` → `admin` 登录 → 回到导入页。
2. 点选 / 拖拽 / Ctrl+V 粘贴一个或多个文件（PDF/DOCX/DOC/MD/TXT），或切到「粘贴文本」把一段文本存成 `.md`。
3. 页面显示任务进度：MinerU 解析 → 清洗 → 元数据 → 分块 → 向量化 → 入库；完成后文档状态「已完成」，显示 chunk 数。
4. 点开文档详情：查看规范化后的 Markdown 预览与 chunk 列表（章节路径、字数、正文）。
5. 同名文件再次上传或点「重新导入」→ 旧 chunk 被新 chunk 整体替换，不产生重复。
6. 删除文档 → MinIO 原文/MD/图片、Mongo chunk 记录、Milvus 向量一并清理。
7. 点顶栏「前往检索」→ 直接进入检索页，无需重新登录。

### 3.2 普通用户咨询

1. 打开 `http://localhost:8002/` → 未登录跳 `/login` → `user` 登录 → 进入检索页。
2. 空状态有欢迎语与示例问题；左侧是会话侧栏（新建 / 历史 / 删除）；输入框上方有「产品类型」「风险等级」两个筛选下拉（默认不限）。
3. 提问「XX 基金的管理费和托管费是多少？」→ 回答逐字流式出现，带 `[1]` 类引用标记；下方是参考来源卡片（文件名、产品、章节、片段）；底部有免责声明与赞/踩。
4. 追问「它的赎回费呢？」→ 结合上一轮改写为完整问题再检索，引用仍指向正确文档。
5. 问「推荐一只稳赚的基金」→ 直接拒答（不检索），给出标准话术与免责声明。
6. 问知识库没有的内容 → 明确回答「未找到可靠依据」，不编造。
7. 刷新页面 → 会话与消息（含引用、拒答标记、反馈状态）仍在；换一个普通用户看不到别人的会话。

### 3.3 管理员看链路（Langfuse 怎么接到前端）

> 这里没有"把 Langfuse 嵌进前端"：Langfuse 是后端的可观测平台，前端只负责显示一个外链。

```
用户提问
  └─ query_server → query_processor.service.stream_answer()
        └─ observability.py 用 Langfuse SDK（host + public key + secret key，全在后端 .env）
              创建 trace "chat-answer"，记录 intent / rewrite / milvus_search / rerank / judge / generation
              flush() 后拿到 trace_id（形如 7f3c...）
  └─ AnswerResult.trace_id 返回 query_server → 存入 messages.trace_id
  └─ query_server 序列化消息时：
        if 当前用户.role == "admin" and msg.trace_id and LANGFUSE_TRACE_URL_TEMPLATE:
            trace_url = 模板.replace("{trace_id}", msg.trace_id)
        else:
            trace_url = null
  └─ 检索页 JS：回答底部若 msg.trace_url 非空 → 渲染 <a href="{trace_url}" target="_blank">查看链路 ↗</a>
  └─ 点击后新标签打开 Langfuse 网页（Langfuse 自己的登录态；首次需在 Langfuse 登录）
```

- 自托管 Langfuse trace 地址格式：`{LANGFUSE_HOST}/project/{project_id}/traces/{trace_id}`（project_id 在 Langfuse 项目设置里复制，填进 `.env` 的 `LANGFUSE_TRACE_URL_TEMPLATE`）。
- 浏览器里永远不出现 Langfuse 的 secret key / public key；`trace_url` 只在 admin 的接口响应里返回，user 的接口恒 `null`、页面不渲染该元素。
- Langfuse 不可用/未配置时：`trace_id=null`，回答照常工作，页面不显示入口。
- 可选但不推荐：iframe 嵌入 Langfuse 页面（可能被 CSP/X-Frame-Options 拦截且要处理登录态），演示用外链足够。

---

## 4. 系统架构

### 4.1 组件总览（v1.2）

```mermaid
flowchart LR
  subgraph Browser["浏览器（本机）"]
    IPage["导入页 admin<br/>localhost:8001"]
    RPage["检索页 user / admin<br/>localhost:8002"]
  end

  subgraph Local["本机 Windows（RTX 5060 8GB · Python 3.11 · uv）"]
    IS["web.import_server<br/>FastAPI :8001"]
    QS["web.query_server<br/>FastAPI :8002"]
    IP["processor.import_processor<br/>MinerU 节点 → 清洗 → 元数据 → 分块 → 向量化 → 入库"]
    QP["processor.query_processor<br/>意图 → 改写 → 检索 → rerank → 判定 → 生成 → 合规"]
    BGE["utils.embedding_utils<br/>本地 BGE-M3（cuda:0, fp16）"]
    IS --> IP --> BGE
    QS --> QP --> BGE
  end

  subgraph LocalVM["本机 VM 192.168.10.50（四件套全部沿用）"]
    Mongo[("MongoDB :27017<br/>finance_rag")]
    MinIO[("MinIO :9000<br/>finrag-kb")]
    Milvus[("Milvus :19530<br/>fin_chunks_v1")]
    LF["Langfuse :3000<br/>Trace 观测"]
  end

  Cloud["公网服务<br/>MinerU API v4 · 阿里云百炼 DashScope<br/>qwen3.8-flash / qwen3.7-text-rerank"]

  IPage --> IS
  RPage --> QS
  IS --> Mongo
  IS --> MinIO
  IP --> MinerU["MinerU API"]
  IP --> MinIO
  IP --> Mongo
  IP --> Milvus
  IP -. trace .-> LF
  QP --> Milvus
  QP --> Mongo
  QP --> DashScope["DashScope"]
  QP -. trace .-> LF
  QS --> Mongo
```

> **部署决定（v1.2）**：用户不升级阿里云 ECS，全部数据服务继续用本机 VM `192.168.10.50` 上已部署的 Milvus / MinIO / MongoDB / Langfuse；FastAPI 与本地 BGE-M3 在本机 Windows。新项目用独立 DB `finance_rag`、collection `fin_chunks_v1`、bucket `finrag-kb`，与旧项目 `ragproject`（`kb001` / `kb_chunks` / `knowledge-base`）隔离。

### 4.2 两个核心数据流

**导入链路**

```mermaid
sequenceDiagram
  participant A as 管理员/导入页
  participant S as import_server
  participant W as import_processor
  participant M as MinerU API
  participant D as MinIO / Mongo / Milvus
  participant E as 本地 BGE-M3
  participant L as qwen3.8-flash

  A->>S: 上传/粘贴文件（≤10 个）
  S->>D: 原文写 MinIO originals/{doc_id}/original.ext；创建 documents + import_tasks（queued）
  S-->>A: 202 + task_id，页面开始轮询
  S->>W: BackgroundTask: run_import(...)（线程池）
  alt PDF / DOC / DOCX
    W->>M: POST /file-urls/batch → PUT 文件 → 轮询 /extract-results/batch/{batch_id}
    M-->>W: full_zip_url（full.md + images/ + middle.json ...）
    W->>D: images 存 MinIO markdown/{doc_id}/images/；解析 full.md
  else MD / TXT
    W->>W: 直接解码（utf-8-sig → gb18030）
  end
  W->>W: 清洗 Markdown → 规则 + qwen3.8-flash 抽元数据 → 补齐 H1
  W->>D: normalized.md 写 MinIO markdown/{doc_id}/normalized.md
  W->>W: 按标题结构分块（800 / 120 / 1200）
  W->>E: 本地 BGE-M3 批量编码 → dense 1024 + sparse
  W->>D: 删旧 chunk/向量 → 写 chunks → 写 Milvus
  W-->>S: ImportResult(status, chunk_count, metadata, trace_id)
  S->>D: 更新 documents / import_tasks 为 completed / failed
```

**检索链路**

```mermaid
sequenceDiagram
  participant U as 用户/检索页
  participant S as query_server
  participant W as query_processor
  participant D as 百炼 qwen3.8-flash / qwen3.7-text-rerank
  participant E as 本地 BGE-M3
  participant M as Milvus / MongoDB
  participant L as Langfuse

  U->>S: POST /api/chat/stream（问题 + conversation_id + filters）
  S->>M: 校验会话归属、存 user 消息、取最近 6 轮历史
  S->>W: stream_answer(question, history, filters)
  W->>W: 关键词预检 → qwen3.8-flash 意图识别
  alt 投资建议 / 收益承诺 / 越界 / 闲聊
    W-->>S: 标准话术（不检索）
  else 正常产品咨询
    W->>D: qwen3.8-flash 多轮改写
    W->>E: 本地 BGE-M3 编码改写问题 → dense + sparse
    W->>M: Milvus 混合检索（dense_vector + sparse_vector + 过滤，各 30 → RRF 30）
    W->>M: 取 chunk 正文
    W->>D: qwen3.7-text-rerank → Top 5
    W->>D: qwen3.8-flash 无依据判定
    alt 依据不足
      W-->>S: 无依据拒答话术
    else 依据充分
      W->>D: qwen3.8-flash 流式生成（带 [n] 引用）
      W->>W: 引用校验重编号 + 免责声明
      W-->>S: meta / delta / done
    end
  end
  W-.->L: trace 全链路各 span，返回 trace_id
  S->>M: 存 assistant 消息（citations / refused / trace_id）
  S-->>U: SSE: meta / delta / done（或 error）
```

### 4.3 仓库结构（单工程 uv 架构）

对齐你现有 `ragproject` 的 `processor/ + config/ + utils/ + web/ + test` 风格，但收成**一个** `pyproject.toml` / `.venv` / `tests/`，去掉四套重复配置与 requirements。

```text
finance-rag-cs/
├── pyproject.toml              # [S] 单一依赖与 pytest/ruff 配置（uv 管理）
├── uv.lock                     # [S] 提交
├── .python-version             # [S] 3.11
├── .env.example                # [S] 键清单（.env 由用户填，gitignored）
├── .gitignore                  # [S]
├── .worktreeinclude            # [S] 内容：.env（Orca 建工作树时自动复制）
├── README.md                   # [S]
├── config/                     # [S] 共享配置（Phase 0 写好，worker 只读）
│   ├── __init__.py
│   └── settings.py             # 读取根 .env，pydantic-settings，单例 settings
├── utils/                      # [S] 共享基础库（Phase 0 写好，worker 只读）
│   ├── __init__.py
│   ├── logger.py               # 统一日志（colorlog）
│   ├── mongo_utils.py          # Mongo 客户端/DB 单例
│   ├── minio_utils.py          # MinIO 客户端、ensure_bucket、对象 key 生成
│   ├── milvus_utils.py         # MilvusClient 单例、ensure_chunks_collection、escape_milvus_string
│   ├── embedding_utils.py      # 本地 BGE-M3 懒加载：embed_documents / embed_query
│   ├── llm_utils.py            # OpenAI 兼容客户端：chat / chat_json / stream_chat
│   └── rerank_utils.py         # DashScope TextReRank 封装
├── processor/
│   ├── __init__.py
│   ├── import_processor/       # [A] Worker A 所有
│   │   ├── __init__.py
│   │   ├── state.py            # ImportState TypedDict
│   │   ├── errors.py           # 错误码 + ImportError 异常
│   │   ├── nodes/              # a_parse.py b_clean.py c_metadata.py d_chunk.py e_embed.py f_index.py
│   │   ├── prompts/metadata_prompt.py
│   │   ├── graph.py            # LangGraph StateGraph 编排（顺序链路）
│   │   ├── service.py          # run_import / delete_document / ensure_collection / ImportResult
│   │   └── cli.py              # python -m processor.import_processor.cli
│   └── query_processor/        # [B] Worker B 所有
│       ├── __init__.py
│       ├── state.py
│       ├── errors.py           # RetrievalPipelineError
│       ├── nodes/              # a_intent b_rewrite c_retrieve d_rerank e_judge f_generate g_compliance
│       ├── prompts/            # intent / rewrite / judge / answer
│       ├── compliance.py       # 话术、关键词规则、引用重编号、免责声明
│       ├── observability.py    # Langfuse trace
│       ├── graph.py            # LangGraph StateGraph（条件分支）
│       ├── service.py          # answer_question / stream_answer / AnswerResult / Citation
│       └── cli.py
├── web/
│   ├── __init__.py
│   ├── common/                 # [S] 共享 Web 层（Phase 0 写好，C/D 只读）
│   │   ├── __init__.py
│   │   ├── auth.py             # bcrypt/JWT/Cookie + build_auth_router() + require_user/require_admin
│   │   └── static/             # base.css（设计 tokens + 登录页样式）、login.html、login.js
│   ├── import_server/          # [C] Worker C 所有
│   │   ├── __init__.py
│   │   ├── main.py             # uvicorn web.import_server.main:app
│   │   ├── routes/             # pages.py documents.py tasks.py
│   │   ├── services/           # documents.py tasks.py workflow_adapter.py mock_adapter.py
│   │   └── static/             # index.html app.css app.js
│   └── query_server/           # [D] Worker D 所有
│       ├── __init__.py
│       ├── main.py             # uvicorn web.query_server.main:app
│       ├── routes/             # pages.py conversations.py chat.py
│       ├── services/           # conversations.py chat.py workflow_adapter.py mock_adapter.py
│       └── static/             # index.html app.css app.js markdown.js
├── tests/                      # 与源码镜像；[S] conftest.py；各 worker 拥有对应子树
│   ├── conftest.py
│   ├── processor/import_processor/...   # [A]
│   ├── processor/query_processor/...    # [B]
│   └── web/import_server/...  web/query_server/...   # [C] / [D]
├── scripts/                    # [S] seed_users.py preflight.py start_all.ps1 stop_all.ps1
├── eval/                       # [S] questions.jsonl run_eval.py report.md report.json
├── data/seed/                  # [主对话] 种子语料 + manifest.json
├── contracts/                  # [S] data-model.md api.md ui-spec.md CHANGELOG.md
└── docs/
    ├── prds/                   # 6 份 PRD + 总 PRD HTML
    ├── reports/                # 各 agent 交付报告（各自文件，无冲突）
    ├── change-requests/        # 各 worker 自己的 CR 文件（各自文件，无冲突）
    └── rework/                 # supervisor 给各 worker 的返工单（各自文件）
```

> `[S]` = supervisor 在 `main` 维护；`[A]/[B]/[C]/[D]` = 对应 worker 在各自工作树分支维护。worker 需要新增/修改 `[S]` 文件时，只能在 `docs/change-requests/<agent>.md` 提单，不直接改。

### 4.4 模块职责边界

| 模块 | 归属 | 负责 | 不负责 |
|---|---|---|---|
| `config/` `utils/` `web/common/` `contracts/` `scripts/` `eval/` `pyproject.toml` `uv.lock` `README` `docs/reports/supervisor.md` | Supervisor | 配置、共享客户端（Mongo/MinIO/Milvus/BGE/LLM/Rerank）、共享鉴权与登录页、契约、预检、seed 用户、评测、评审合并、集成验收 | 四个业务子树的业务逻辑 |
| `processor/import_processor/` | Worker A | MinerU 调用与 zip 解包、图片存 MinIO、清洗、元数据、分块、本地 BGE 向量化、写 chunks + Milvus、`delete_document`、CLI、单测 | Web、鉴权、`documents`/`import_tasks` 主表 CRUD、爬虫、OCR |
| `processor/query_processor/` | Worker B | 意图、改写、混合检索、rerank、无依据判定、流式生成、合规与引用后处理、Langfuse、CLI、单测 | Web、会话落库、鉴权、评测脚本 |
| `web/import_server/` | Worker C | 导入页、上传/粘贴/重导/删除/进度/详情 API、任务执行器、文档与任务集合读写、适配层 real/mock | 解析/分块/向量化逻辑、检索逻辑 |
| `web/query_server/` | Worker D | 检索页、会话/消息/反馈 API、SSE 转发、`trace_url` 拼装、适配层 real/mock | 检索/生成/合规逻辑、评测脚本 |

---

## 5. 数据架构

### 5.1 MongoDB（`MONGO_DB_NAME=finance_rag`）

| 集合 | 用途 | 关键字段 |
|---|---|---|
| `users` | 账号 | `username`(唯一), `password_hash`(bcrypt), `role`(`admin`\|`user`), `created_at` |
| `documents` | 文档主表 | `_id`=doc_id, `filename`, `filename_norm`(唯一), `file_type`, `file_size`, `sha256`, `source`, `original_object_key`, `md_object_key`, `status`, `error{code,message}`, `title`, `product_name`, `product_type`, `risk_level`, `effective_date`, `source_type`, `chunk_count`, `created_by`, `created_at`, `updated_at` |
| `import_tasks` | 导入任务 | `_id`=task_id, `doc_id`, `status`(`queued`\|`running`\|`completed`\|`failed`), `stage`, `progress`(0–100), `message`, `error`, `trace_id`, `created_by`, `created_at`, `started_at`, `finished_at`, `duration_ms` |
| `chunks` | 分块正文（事实源） | `_id`=`{doc_id}:{chunk_index:04d}`, `doc_id`, `chunk_index`(0 起), `text`, `char_count`, `section_path`, `product_name`, `product_type`, `risk_level`, `source_type`, `effective_date`, `filename`, `title`, `created_at`；索引 `(doc_id, chunk_index)` |
| `conversations` | 会话 | `_id`, `user_id`(=username), `title`, `message_count`, `created_at`, `updated_at`；索引 `(user_id, updated_at desc)` |
| `messages` | 消息 | `_id`, `conversation_id`, `user_id`, `role`(`user`\|`assistant`), `content`, `citations[]`, `refused`, `refusal_type`, `intent`, `rewritten_query`, `trace_id`, `latency_ms`, `feedback`(`up`\|`down`\|null), `created_at`；索引 `(conversation_id, created_at asc)` |

枚举：
- `product_type`：`现金管理类` / `固收类` / `混合类` / `权益类` / `其他`
- `risk_level`：`R1` / `R2` / `R3` / `R4` / `R5` / `未知`
- `source_type`：`fund_prospectus` / `fund_summary` / `fund_contract` / `periodic_report` / `wealth_manual` / `risk_disclosure` / `other`
- 文档/任务阶段：`queued` → `converting`（MinerU 解析）→ `cleaning` → `metadata` → `chunking` → `embedding` → `indexing` → `completed`，任意阶段可 `failed`
- `intent`：`product_qa` / `investment_advice` / `return_guarantee` / `small_talk` / `out_of_scope`
- `refusal_type`：`investment_advice` / `return_guarantee` / `no_evidence` / `out_of_scope` / `null`

### 5.2 Milvus（`CHUNKS_COLLECTION=fin_chunks_v1`）

| 字段 | 类型 | 说明 |
|---|---|---|
| `chunk_id` | VARCHAR(64) | 主键，与 Mongo `chunks._id` 相同（如 `a1b2...:0000`） |
| `doc_id` | VARCHAR(64) | 用于按文档删除与重导覆盖 |
| `product_name` | VARCHAR(128) | 冗余元数据（可选过滤） |
| `product_type` | VARCHAR(32) | 标量过滤字段 |
| `risk_level` | VARCHAR(8) | 标量过滤字段 |
| `dense_vector` | FLOAT_VECTOR(1024) | 本地 BGE-M3 dense，索引 `AUTOINDEX`，metric `COSINE` |
| `sparse_vector` | SPARSE_FLOAT_VECTOR | 本地 BGE-M3 sparse（token_id → weight，int key），索引 `SPARSE_INVERTED_INDEX`，metric `IP` |

- 使用 `pymilvus.MilvusClient`（与现有 `utils/milvus_utils.py` 同风格）；`dense_vector`/`sparse_vector` 命名与现有项目一致。
- 混合检索：dense 召回 30 + sparse 召回 30 → `RRFRanker(k=60)` 融合取 30 → 取 Mongo 正文 → `qwen3.7-text-rerank` 取 Top 5。
- Milvus 只存向量与过滤标量，**不存正文**；正文以 Mongo `chunks` 为准。
- 自动产品名过滤由 `query_processor` 读 `documents.distinct("product_name", {"status":"completed"})` 后匹配问题文本，与页面筛选条件 `and` 组合。

### 5.3 MinIO（单桶 `MINIO_BUCKET_NAME=finrag-kb`）

| Key 前缀 | 内容 | 写入方 |
|---|---|---|
| `originals/{doc_id}/original.{file_type}` | 管理员上传/粘贴的原始字节 | import_server |
| `markdown/{doc_id}/normalized.md` | 统一清洗、补齐标题后的 Markdown（UTF-8） | import_processor |
| `markdown/{doc_id}/images/{name}` | MinerU 从 PDF/Word 抽取的图片 | import_processor |

- 删除文档时，`delete_document(doc_id)` 清理该 doc 在 `originals/{doc_id}/` 与 `markdown/{doc_id}/` 下的全部对象（含图片）。

### 5.4 账号与鉴权（共享实现 `web/common/auth.py`）

- JWT：HS256，`sub`=username，`role`=`admin|user`，`iat`/`exp`；Cookie 名 `AUTH_COOKIE_NAME=finrag_token`，`HttpOnly; SameSite=Lax; Path=/; Max-Age=JWT_EXPIRE_MINUTES*60`；本地 HTTP 不设 `Secure`；不设 `domain`。
- 密码：bcrypt；`scripts/seed_users.py` 幂等 upsert（`$setOnInsert`，不覆盖已有用户密码）。
- 两个服务共用 `build_auth_router()` 提供 `/api/auth/login|logout|me` 与同一份登录页 `web/common/static/login.html`；`links`：admin 有 `import` 与 `retrieval`，user 为空对象。

### 5.5 外部服务（v1.2）

| 服务 | 地址 / 配置 | 用途 |
|---|---|---|
| MinerU API v4 | `MINERU_BASE_URL=https://mineru.net/api/v4` + `MINERU_API_TOKEN` | PDF / DOC / DOCX → Markdown + 图片（云端，异步任务） |
| 本地 BGE-M3 | `BGE_M3_PATH` + `BGE_DEVICE=cuda:0` + `BGE_FP16=True` | dense(1024) + sparse，本机 RTX 5060 进程内加载 |
| 百炼 LLM | `OPENAI_API_BASE` + `OPENAI_API_KEY`，`LLM_MODEL_ANSWER/LLM_MODEL_LIGHT=qwen3.8-flash` | 元数据抽取、意图、改写、判定、流式生成 |
| 百炼 Rerank | `dashscope.TextReRank`，`TEXT_RERANK_MODEL=qwen3.7-text-rerank` + `TEXT_RERANK_INSTRUCT` | 精排 Top 5 |
| 本机 VM · Milvus | `MILVUS_URL=http://192.168.10.50:19530`，`MILVUS_TOKEN`（若启用鉴权） | 向量库 `fin_chunks_v1` |
| 本机 VM · MongoDB | `MONGO_URL=mongodb://192.168.10.50:27017`，`MONGO_DB_NAME=finance_rag` | 业务数据 |
| 本机 VM · MinIO | `MINIO_ENDPOINT=192.168.10.50:9000` + `MINIO_ACCESS_KEY` / `MINIO_SECRET_KEY`，单桶 `finrag-kb` | 原文 / 规范化 MD / 图片 |
| 本机 VM · Langfuse | `LANGFUSE_HOST=http://192.168.10.50:3000` + keys + `LANGFUSE_TRACE_URL_TEMPLATE` | 全链路 trace 与管理员链路外链 |

### 5.6 环境变量（契约名，完整默认值见附录 A）

- 运行：`APP_HOST` `IMPORT_SERVER_PORT` `RETRIEVAL_SERVER_PORT` `IMPORT_BASE_URL` `RETRIEVAL_BASE_URL` `LOG_LEVEL` `WORKFLOW_MODE`
- 鉴权：`JWT_SECRET` `JWT_EXPIRE_MINUTES` `AUTH_COOKIE_NAME` `SEED_ADMIN_USERNAME/PASSWORD` `SEED_USER_USERNAME/PASSWORD`
- MinerU：`MINERU_API_TOKEN` `MINERU_BASE_URL` `MINERU_MODEL_VERSION=vlm` `MINERU_TIMEOUT_SECONDS=600` `MINERU_POLL_INTERVAL_SECONDS=3` `MD_ROOT_DIR=./temp-files`
- LLM：`OPENAI_API_KEY`（可写 `${QWEN_API_KEY}`）`OPENAI_API_BASE` `LLM_MODEL_ANSWER` `LLM_MODEL_LIGHT` `LLM_TEMPERATURE`
- Rerank：`TEXT_RERANK_MODEL` `TEXT_RERANK_INSTRUCT` `RERANK_TOP_N=5`
- Embedding：`BGE_M3_PATH` `BGE_M3` `BGE_DEVICE` `BGE_FP16` `BGE_BATCH_SIZE=16` `EMBEDDING_DIM=1024`
- Milvus：`MILVUS_URL` `MILVUS_TOKEN` `CHUNKS_COLLECTION` `MILVUS_METRIC_TYPE=COSINE` `RECALL_TOP_K=30` `RRF_K=60`
- Mongo：`MONGO_URL` `MONGO_DB_NAME=finance_rag`
- MinIO：`MINIO_ENDPOINT` `MINIO_ACCESS_KEY` `MINIO_SECRET_KEY` `MINIO_SECURE=false` `MINIO_BUCKET_NAME=finrag-kb`
- Langfuse：`LANGFUSE_HOST` `LANGFUSE_PUBLIC_KEY` `LANGFUSE_SECRET_KEY` `LANGFUSE_TRACE_URL_TEMPLATE`
- 导入：`CHUNK_SIZE=800` `CHUNK_OVERLAP=120` `CHUNK_MAX_SIZE=1200` `MAX_UPLOAD_MB=20` `MAX_FILES_PER_REQUEST=10` `MAX_PASTE_CHARS=200000`
- 检索：`HISTORY_MAX_TURNS=6` `DISCLAIMER_TEXT` 及 5 条话术覆盖（可选）

---

## 6. 核心契约摘要

### 6.1 工作流模块对外接口（Python import）

**`processor.import_processor.service`**

```python
@dataclass
class ImportResult:
    doc_id: str
    status: Literal["completed", "failed"]
    chunk_count: int = 0
    md_object_key: str | None = None
    metadata: dict = field(default_factory=dict)  # title, product_name, product_type, risk_level, effective_date, source_type
    warnings: list[str] = field(default_factory=list)
    error_code: str | None = None
    error_message: str | None = None
    duration_ms: int = 0
    trace_id: str | None = None

def run_import(doc_id: str, original_object_key: str, file_type: str, filename: str,
               task_id: str, progress_cb: Callable[[str, int, str], None] | None = None) -> ImportResult: ...
def delete_document(doc_id: str) -> None: ...
def ensure_collection() -> None: ...
```

- `run_import` 阻塞执行；业务失败不抛异常，返回 `status="failed"` + `error_code/error_message`。
- 进度映射：`queued 0` / `converting 10`（MinerU 解析，message 可随 state 更新）/ `cleaning 30` / `metadata 40` / `chunking 50` / `embedding 55→85`（按批）/ `indexing 90→98`（Mongo 92、Milvus 98）/ `completed 100`。
- 错误码：`UNSUPPORTED_FILE_TYPE` `EMPTY_FILE` `MINERU_SUBMIT_FAILED` `MINERU_UPLOAD_FAILED` `MINERU_PARSE_FAILED` `MINERU_TIMEOUT` `MINERU_UNSUPPORTED_FORMAT` `MINERU_ZIP_INVALID` `DECODE_FAILED` `EMPTY_CONTENT` `EMBEDDING_FAILED` `MILVUS_WRITE_FAILED` `MINIO_WRITE_FAILED` `MONGO_WRITE_FAILED` `INTERNAL_ERROR`。
- 只写：MinIO `markdown/{doc_id}/**`、Mongo `chunks`、Milvus；不写 `documents`/`import_tasks`/`users`/`conversations`/`messages`。

**`processor.query_processor.service`**

```python
class RetrievalPipelineError(Exception):
    code: str; message: str

@dataclass
class Citation:
    index: int; chunk_id: str; doc_id: str; filename: str; title: str
    product_name: str; product_type: str; risk_level: str; section_path: str
    snippet: str; score: float

@dataclass
class AnswerResult:
    answer: str
    refused: bool
    refusal_type: Literal["investment_advice","return_guarantee","no_evidence","out_of_scope", None]
    citations: list[Citation]
    rewritten_query: str
    intent: str
    trace_id: str | None
    latency_ms: int
    model: str

def answer_question(question: str, history: list[dict] | None = None,
                    filters: dict | None = None, user_id: str | None = None,
                    conversation_id: str | None = None) -> AnswerResult: ...
def stream_answer(...same args...) -> Iterator[dict]:
    # {"type":"meta","intent":str,"rewritten_query":str,"refused":bool}
    # {"type":"delta","text":str}
    # {"type":"done","result":AnswerResult}
```

- `history`：`[{"role":"user"|"assistant","content":str}]`；`filters`：`{"product_type": str|None, "risk_level": str|None}`，非法值抛 `INVALID_FILTER`。
- 基础设施级失败抛 `RetrievalPipelineError`：`INVALID_QUESTION` `INVALID_FILTER` `EMBEDDING_UNAVAILABLE` `MILVUS_UNAVAILABLE` `GENERATION_FAILED` `CONFIG_ERROR`；意图/改写/rerank/判定失败按降级策略继续。

### 6.2 HTTP 接口一览（路径与 v1.0 相同）

**公共（`web/common/auth.py` 提供，两服务共用）**

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/login` | 共用登录页；已登录 302（admin→本服务首页，user→检索首页） |
| GET | `/api/health` | `{"status":"ok","service":"import-server"\|"query-server"}`（免登录） |
| POST | `/api/auth/login` | `{username,password}` → 200 `{user:{username,role}, home}`；失败 401 `{"detail":"用户名或密码错误"}` |
| POST | `/api/auth/logout` | 清 Cookie → `{ok:true}` |
| GET | `/api/auth/me` | 200 `{username, role, links:{import?, retrieval?}}`（admin 两个都有，user 空对象）；未登录 401 |

**导入服务 `http://localhost:8001`（全部需 admin）**

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/` | 导入页 |
| GET | `/api/documents?page=&page_size=&status=&q=` | 文档列表 `{items, total, page, page_size}` |
| POST | `/api/documents/upload` | multipart `files`（1–10）→ 202 `{items:[{doc_id, task_id, filename, status:"queued"}]}`；校验失败 400 `{detail, errors}`；同名进行中 409 |
| POST | `/api/documents/paste` | `{filename?, content}` → 202 `{doc_id, task_id, filename, status:"queued"}` |
| GET | `/api/documents/{doc_id}` | `{document, md_preview, latest_task_id}` |
| GET | `/api/documents/{doc_id}/chunks?page=&page_size=` | `{items:[{chunk_id, chunk_index, section_path, char_count, text}], total, page, page_size}` |
| POST | `/api/documents/{doc_id}/reimport` | 202 `{doc_id, task_id, status:"queued"}`；进行中 409 |
| DELETE | `/api/documents/{doc_id}` | 200 `{ok:true}`；进行中 409 |
| GET | `/api/tasks/{task_id}` | `{task_id, doc_id, status, stage, progress, message, error, trace_id, trace_url, duration_ms}` |

**检索服务 `http://localhost:8002`（全部需登录）**

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/` | 检索页 |
| GET | `/api/conversations` | `{items:[{id, title, message_count, updated_at, created_at}]}`（仅本人） |
| POST | `/api/conversations` | 201 新建空会话 |
| GET | `/api/conversations/{id}/messages` | `{conversation:{id,title}, items:[Message]}`；非本人 404 |
| DELETE | `/api/conversations/{id}` | `{ok:true}`；非本人 404 |
| POST | `/api/chat` | `{conversation_id, question, filters?}` → 200 `{conversation_id, user_message, assistant_message, updated_title}`；失败 503 |
| POST | `/api/chat/stream` | SSE：`meta` → `delta` → `done`；失败 `error` `{detail, assistant_message}` |
| POST | `/api/messages/{message_id}/feedback` | `{value:"up"\|"down"}` → `{ok:true, feedback}` |

**Message JSON**：`{id, role, content, citations, refused, refusal_type, intent, trace_id, trace_url, latency_ms, feedback, created_at}`；`trace_url` 仅 admin 返回，user 恒 `null`。

### 6.3 合规话术默认值（常量，可被 `.env` 覆盖）

- `DISCLAIMER_TEXT`：`以上信息仅供参考，不构成投资建议。产品有风险，投资需谨慎。`
- `REFUSAL_ADVICE_TEXT`：`抱歉，我不能提供投资建议、推荐具体产品或判断买卖时机。我可以为您查询产品说明书中的费率、风险等级、投资范围、申赎规则等客观信息；如需投资建议，请咨询持牌投资顾问。`
- `REFUSAL_GUARANTEE_TEXT`：`抱歉，我不能预测收益、承诺保本或保证收益，也不能提供此类说法。产品的风险等级、历史业绩与费率等客观信息，我可以基于知识库为您查询。`
- `REFUSAL_NO_EVIDENCE_TEXT`：`抱歉，当前知识库中未找到能够回答该问题的可靠依据，我不能凭推测作答。建议您换一种问法，或上传相关产品公告后再试。`
- `OUT_OF_SCOPE_TEXT`：`抱歉，我目前只支持银行理财与公募基金产品相关问题，例如产品费率、风险等级、投资范围、申购赎回规则等。`
- `SMALL_TALK_TEXT`：`您好，我是金融产品智能客服，可以为您查询银行理财与公募基金产品的费率、风险等级、投资范围、申赎规则等信息。请问想了解哪只产品？`

规则：所有回答末尾必须带免责声明（引用块 `> {DISCLAIMER_TEXT}`）；拒答/越界/无依据话术自带免责声明不重复追加；正常回答与闲聊由后处理补齐。

---

## 7. 页面规格摘要

> 详细 tokens / 组件 / 交互以 `contracts/ui-spec.md` 为准；共用登录页与 `base.css` 由 `web/common/` 提供，导入页与检索页各自的 `app.css` 只写页面特有样式。

### 7.1 登录页（两服务共用 `web/common/static/login.html`）

- 居中卡片：品牌「FinRAG CS · 金融产品智能客服」、标题由页面参数区分（「知识库导入后台」/「智能问答登录」）、用户名、密码、登录按钮、错误提示区、底部小字「演示账号见 README」。
- 登录成功按 `home` 跳转：admin → `IMPORT_BASE_URL/`；user → `RETRIEVAL_BASE_URL/`。
- 已登录访问 `/login` 直接重定向；页面不显示明文密码。

### 7.2 导入页（admin）

- 顶栏：品牌「知识库导入」、导航、`前往检索 ↗`（admin 始终可见，免登录进入检索页）、`用户名 · 管理员`、退出。
- 上传卡片两个页签：
  - **上传文件**：点击打开文件选择器（可多选）；拖拽；`Ctrl+V` 粘贴剪贴板文件；接受 `.pdf .docx .doc .md .txt`；待导入列表（可移除）；「开始导入」提交。
  - **粘贴文本**：可选文件名 + 多行文本框；「导入为 Markdown」提交。
- 任务进度区：文件名、阶段文案、步骤条（MinerU 解析→清洗→元数据→分块→向量化→入库）、百分比进度条、状态徽标；失败展示 `error.message`；每秒轮询，完成后刷新文档列表。
- 文档列表：搜索框、状态筛选、刷新；列：文件名、产品名、类型、风险等级、状态、分块数、更新时间、操作（查看 / 重新导入 / 删除）。
- 文档详情弹窗：元数据、Markdown 预览（纯文本安全渲染）、chunk 列表（分页、章节路径、字数、正文可展开）、重导/删除/关闭。
- 同名导入中再次提交提示 409 文案；删除二次确认；批量上传校验失败整批不创建并逐条提示。

### 7.3 检索页（user / admin）

- 顶栏：品牌「智能客服」、`智能问答`、admin 额外显示 `知识库导入 ↗`、`用户名 · 角色`、退出。
- 会话侧栏：`＋ 新建对话`、会话列表（标题、时间、删除+确认）、当前高亮、空列表文案。
- 筛选条：产品类型 + 风险等级两个下拉 + 清除；随每次提问发送，页面内保持。
- 空状态：欢迎语 + 4 个示例问题按钮（基于种子语料，由 supervisor 写入 `contracts/ui-spec.md` 定稿）。
- 消息区：用户右对齐气泡；助手左对齐卡片，Markdown 安全渲染（先转义）；`[n]` 渲染为可点击引用芯片，点击定位/高亮来源卡片；来源卡片显示 `[n] 文件名 · 产品名 · 章节 · 风险等级 · 片段`。
- 助手消息底部：拒答徽标（投资建议 / 收益承诺 / 无依据 / 越界 / 服务异常）、免责声明、赞/踩、耗时；admin 且有 `trace_url` 显示 `查看链路 ↗`（新窗口打开 Langfuse），user 不渲染。
- 输入区：自适应多行，Enter 发送 / Shift+Enter 换行；流式期间禁用发送。
- 流式：`fetch` + `ReadableStream` 解析 SSE；`done` 时用 `assistant_message.content` 整体替换气泡正文与引用区（工作流后处理可能替换零引用回答）；`error` 用错误消息渲染。
- 刷新/切换会话恢复消息、引用、拒答徽标、反馈状态、admin 的 `trace_url`。

---

## 8. 多智能体协作（Git + Orca 工作树）

### 8.1 角色与分支

| Agent | 分支 / 工作树 | 所有权路径 | 交付 |
|---|---|---|---|
| Supervisor | `main`（Orca 主检出海） | `config/**` `utils/**` `web/common/**` `contracts/**` `scripts/**` `eval/**` `pyproject.toml` `uv.lock` `README.md` `.env.example` `.gitignore` `.worktreeinclude` `tests/conftest.py` `docs/reports/supervisor.md` `docs/rework/**` | Phase 0 共享层与契约、预检、seed 用户、评测、评审合并、集成验收 |
| Worker A | `feat/import-processor` | `processor/import_processor/**` `tests/processor/import_processor/**` `docs/reports/import-processor.md` `docs/change-requests/import-processor.md` | 导入工作流 |
| Worker B | `feat/query-processor` | `processor/query_processor/**` `tests/processor/query_processor/**` `docs/reports/query-processor.md` `docs/change-requests/query-processor.md` | 检索工作流 |
| Worker C | `feat/import-server` | `web/import_server/**` `tests/web/import_server/**` `docs/reports/import-server.md` `docs/change-requests/import-server.md` | 导入服务端 + 导入页 |
| Worker D | `feat/query-server` | `web/query_server/**` `tests/web/query_server/**` `docs/reports/query-server.md` `docs/change-requests/query-server.md` | 检索服务端 + 检索页 |

> 所有 worker 分支从 `main` 的 Phase 0 提交切出；worker 不写 `main`，只在自己的分支 commit + push（或本地分支 + PR），由 supervisor 在 `main` 评审后合并。

### 8.2 Git 协作流程

1. **初始化（已完成 + supervisor 接力）**：主对话已在 `finance-rag-cs` 执行 `git init -b main` 并提交首个 commit（PRD v1.2、`.gitignore`、`.worktreeinclude`，以及 `.env`/`.env.example` 和 `data/seed/` 语料）。supervisor 在 `main` 上写共享层/契约/脚本/README 后追加 Phase 0 提交 `chore: phase0 skeleton, contracts v1.2 and shared utils`；有远端则 `git push`（GitHub/Gitee 私有仓；没有远端也可只用本地 worktree）。
2. **切工作树（Orca）**：每个 worker 用「创建工作树」从 `main` 创建，分支名按 8.1，打开自己的智能体终端，把对应 PRD 整份作为首条指令。Orca 会给每个工作树独立目录与终端，互不覆盖文件。
3. **开发与提交**：worker 只 `git add` 自己所有权内的路径；小步提交（`feat(import_processor): ...` / `fix(query_server): ...`）；每完成一个里程碑 push 分支并开 PR（或等 supervisor 在 Orca 里看 diff）。
4. **评审与合并（supervisor）**：在 Orca diff 视图/PR 里逐项对照验收清单检查；通过后合并到 `main`（按 A/B/C/D 顺序或按依赖），合并后在 `main` 跑集成测试；不通过则在 `docs/rework/<agent>.md` 写返工单（supervisor 提交到 `main`），worker 把 `main` 合入自己分支修复后再提交。
5. **契约变更**：worker 在 `docs/change-requests/<agent>.md` 追加 CR；supervisor 审批后在 `main` 修改 `contracts/` + `contracts/CHANGELOG.md` 并提交；worker `git merge main`（或 rebase）同步。
6. **禁止**：worker 修改非所有权路径；多人改同一文件；在仓库提交 `.env`、`.venv/`、`temp-files/`、模型缓存。`git diff --name-only` 自查后再提交。

### 8.3 Orca 工作树具体设置

1. **前置（仓库准备已完成）**：`finance-rag-cs` 已 `git init -b main` 并有初始提交；`.gitignore` 已忽略 `.env` 等；`.worktreeinclude` 已写入 `.env`；`.env` 已由主对话生成（`JWT_SECRET` 已生成，Langfuse key/project_id 待你补）；`data/seed/` 已放 23 份语料 + `manifest.json`。建议在 GitHub/Gitee 建私有空仓并 `git remote add origin <url> && git push -u origin main`（这样 Orca 的 base ref 是 `origin/main`，PR/推送可用；不建远端也能用本地 worktree）。
2. **Orca 里加项目**：打开 Orca → 添加项目/打开文件夹 → 选择 `finance-rag-cs`；基准引用确认是 `main`（或 `origin/main`）。
3. **共享依赖与 `.env`**：
   - 仓库根已有 `.worktreeinclude`（内容 `.env`）：Orca 新建工作树时会把 gitignored 的 `.env` 复制到每个工作树（不提交）。**注意：创建 worktree 前 `.env` 必须已存在于 main 目录，否则复制不到**。
   - `.venv` 不必复制：在 Orca 设置 → 仓库/工作树共享路径（或仓库根 `orca.yaml` 的 `worktree.sharedDirectories`）把 `.venv` 加进去，让所有工作树共用 `main` 的虚拟环境；依赖只由 supervisor 在 `main` 改 `pyproject.toml` 并 `uv sync`。若共享路径在你的 Windows 环境不生效，就在各工作树 `uv sync`（共享 uv 缓存，速度可接受）。
4. **在 `main` 跑 supervisor**：用 Orca 的主检出海（默认分支工作区）启动 supervisor 智能体，投喂 `01-supervisor-agent-prd.md`；让它完成 Phase 0 并提交/推送。确认 `contracts/`、`utils/`、`web/common/`、`config/`、`.env.example` 已在 `main`，`uv sync` 成功，本地 BGE-M3 / MinerU / DashScope / VM 四件套预检通过。
5. **创建 4 个工作树**：在 Orca 点「创建工作树 / New Worktree」：
   - 名称 `worker-a-import-processor`，起始引用 `main`，分支 `feat/import-processor`，智能体选你用的 CLI 智能体（Claude Code / Codex / 其他已装 CLI）。
   - 同理创建 B（`feat/query-processor`）、C（`feat/import-server`）、D（`feat/query-server`）。
   - 创建后每个工作树有独立目录；在各自智能体会话里先投喂对应 PRD，再让它 `git status` 确认在自己分支。
6. **并行运行端口**：同一台机器上 C 与 D 同时跑页面会抢 8001/8002；约定 worker C 开发用 `8101`、D 用 `8102`（各工作树的 `.env` 是本地副本，可改 `IMPORT_SERVER_PORT/RETRIEVAL_SERVER_PORT`，不提交），`main` 集成验收固定 `8001/8002`。
7. **评审/合并**：用 Orca 的 diff 视图给 AI 改动逐行批注，让 worker 修改；通过后在 Orca 里提交/推送/开 PR，由 supervisor 审阅合并到 `main`；合并后删除或归档已完成工作树（Orca 支持一键删除并保留未合并分支供审查）。
8. **提醒**：Orca 每个工作树终端独立，`.env` 通过 `.worktreeinclude` 复制；不要把 API Key 写进任何被追踪的文件；BGE 模型路径是绝对路径（`D:/2_study/...`），所有工作树都能访问，无需复制模型。

### 8.5 Orca 逐步操作清单（给用户照做）

> 你现在所处的位置：第 1 步「仓库准备」已完成（main 有初始提交、`.env` 已生成、`data/seed/` 已就绪）。剩下的是下面第 2–7 步。

1. **（可选）接远端**：在 GitHub/Gitee 建空私有仓 `finance-rag-cs`，本机执行：
   ```bash
   cd D:/liboratory/AiSoft/WorkBuddy/space/GitHub/finance-rag-cs
   git remote add origin <仓库地址>
   git push -u origin main
   ```
   不建远端就跳过；后面用本地 `git merge` 合并。
2. **打开 Orca 并加项目**：Orca → 添加项目/打开文件夹 → 选 `finance-rag-cs`。侧边栏出现项目与默认分支工作区（就是原目录，当前在 `main`）。
3. **准备 `.env` 里的 Langfuse 三项**：到 `http://192.168.10.50:3000` 的 Langfuse 项目设置复制 Public Key、Secret Key、Project ID，填进仓库根 `.env` 的 `LANGFUSE_PUBLIC_KEY`、`LANGFUSE_SECRET_KEY`、`LANGFUSE_TRACE_URL_TEMPLATE`（把 `replace-project-id` 换成真实 project id）。确认 `git status` 里看不到 `.env`（被忽略）。
4. **在 main 启动 supervisor**：在 Orca 的主检出海打开智能体终端（若 Orca 要求选择智能体，选你已安装并登录的 CLI 智能体），首条消息直接投喂 `docs/prds/01-supervisor-agent-prd.md` 全文；等它完成 Phase 0：`uv sync`、共享层、契约 v1.2、脚本、预检，并提交 `chore: phase0 ...`。检查 `git log --oneline -3` 看到新提交后再继续。
5. **创建 4 个工作树**：Orca「创建工作树 / New Worktree」→ 项目 `finance-rag-cs`、运行于 Local、起始引用 `main`；依次创建：
   | 名称 | 高级里的分支名 | 智能体 | 首条消息投喂 |
   |---|---|---|---|
   | `worker-a-import-processor` | `feat/import-processor` | 你用的 CLI 智能体 | `docs/prds/02-import-workflow-agent-prd.md` 全文 |
   | `worker-b-query-processor` | `feat/query-processor` | 同上 | `docs/prds/03-retrieval-workflow-agent-prd.md` 全文 |
   | `worker-c-import-server` | `feat/import-server` | 同上 | `docs/prds/04-import-server-agent-prd.md` 全文 |
   | `worker-d-query-server` | `feat/query-server` | 同上 | `docs/prds/05-retrieval-server-agent-prd.md` 全文 |
6. **并行开发期间**：每个工作树是独立文件夹 + 独立分支；worker C 跑 `uv run uvicorn web.import_server.main:app --port 8101`，worker D 跑 `--port 8102`（避免抢端口）。你在 Orca 侧边栏看各工作树状态，用 diff 视图批注；worker 只提交自己所有权路径。
7. **评审合并**：每个工作树完成后 `git push` / 开 PR（或本地分支）；supervisor 在 main 上评审、`git merge feat/xxx`、跑集成测试与 `eval/run_eval.py`；全部通过后归档/删除工作树。

### 8.4 里程碑

| 阶段 | 负责人 | 完成标志 |
|---|---|---|
| Phase 0 预检与共享层 | Supervisor（main） | 环境预检通过；`pyproject.toml` + `uv sync`；`config/` `utils/` `web/common/` 可导入可用；`contracts/` v1.2 冻结；seed 用户完成；核对 `.env.example`/`.env`、脚本、评测题初稿；Phase 0 commit 完成 |
| Phase 1 四路并行 | A/B/C/D（4 worktrees） | 各自 PRD 验收清单全过；A/B CLI 与单测可跑；C/D mock 模式页面可演示；各自分支提交并推送 |
| Phase 2 集成联调 | Supervisor（main） | 合并四个分支；切 `WORKFLOW_MODE=real`；24 项验收清单通过；无未关闭返工；`eval/report.md` 达标 |
| Phase 3 交付 | Supervisor | README 演示脚本可复现；supervisor 报告完成 |

---

## 9. 非功能要求

- **安全**：密码 bcrypt；JWT/Cookie HttpOnly；会话/消息/文档 API 做归属与角色校验；上传文件名校验（去路径、限长、扩展名白名单）；Markdown 渲染先转义防 XSS；`.env` 与密钥不进仓库/日志/报告；数据服务仅在本机 VM 局域网 `192.168.10.50`，不要做公网端口映射；若 VM 服务启用账密，使用非默认强密码。
- **稳定性**：Langfuse、rerank、意图/改写/判定失败均不阻断主流程；MinerU 失败返回明确 `error.code/message`；服务端重复提交/并发冲突返回 409。
- **性能基线**（本机 + 局域网 VM，演示语料 23 份）：
  - 检索同步接口 P95 ≤ 12s；SSE 首字 P95 ≤ 8s（不含 MinerU）。
  - 单份 ≤40 页 PDF 导入（MinerU 云端解析 + 本地向量化）≤ 5 分钟（MinerU 排队时间另计，超时 600s）。
  - 文档/会话列表接口 P95 ≤ 500ms。
- **可复现**：`uv sync` 一键安装；`.env.example` 列全键；README 写清前置（本机 VM 四件套 `192.168.10.50`、Langfuse、MinerU token、BGE 模型路径、GPU）与启动/演示步骤。
- **可观测**：检索每次请求一条 Langfuse trace；导入每个任务一条 trace（可选但应实现）；`trace_id` 落库。

---

## 10. 风险与应对

| 风险 | 影响 | 应对 |
|---|---|---|
| 本机 VM 与旧项目共用 Milvus/MinIO/Mongo | 数据混在一起/误删旧数据 | 新库 `finance_rag`、新集合 `fin_chunks_v1`、新桶 `finrag-kb`；删除只按新 doc_id / 新前缀操作；不自动 drop 已有 collection |
| 本机 VM 服务不可达/凭据不符（MinIO/Mongo 账密） | 预检失败 | Phase 0 用 `.env` 连通性预检；把真实 access/secret、token 填进 `.env`（不进仓库）；确认 VM 上四件套正常运行 |
| 本机 VM 上 Milvus 版本/鉴权差异 | 写入/检索失败 | 预检：连 `MILVUS_URL`、建临时 collection 验证 dense+sparse+hybrid_search+delete；`MILVUS_TOKEN` 可配 |
| 阿里云 ECS（2C2G）不参与 | 无影响（已确认不用） | 不再作为依赖；如后续要迁云，先升级到 4C8G 并解决 Langfuse 网络可达 |
| 本机 8GB 显存同时加载两份 BGE-M3 | 显存紧张/OOM | BGE-M3 fp16 单进程约 1–2GB，两服务合计可接受；`BGE_BATCH_SIZE=16`，OOM 时降 batch 或把一个进程设 CPU；启动后观察 `nvidia-smi` |
| `BGE_M3_PATH` 含中文路径 | 个别库读路径异常 | 现有 `ragproject` 已用同一路径验证可用；若新 venv 报错，把模型复制到纯英文路径（如 `D:/ai_models/bge-m3`）并改 env |
| MinerU 云端排队/超时/额度 | 导入慢或失败 | 超时 600s；失败写 `MINERU_TIMEOUT/MINERU_PARSE_FAILED` 可重试；语料选 20–25 份短文档为主；token 泄露风险 → 重新生成 |
| MinerU `.doc` 兼容性 | 老 `.doc` 解析失败 | 官方 API 与 MinerU 4.x 均声明支持 DOC/DOCX；Phase 0/联调各用 1 份真实 `.doc` 验证，失败返回 `MINERU_UNSUPPORTED_FORMAT` 并提示另存为 `.docx` |
| `OPENAI_API_KEY=${QWEN_API_KEY}` 变量未展开 | 401/缺 key | 启动环境确保 `QWEN_API_KEY` 已导出；`config/settings.py` 先 `load_dotenv()` 展开；不行就直接填真实 key |
| Milvus 版本/鉴权差异 | 写入/检索失败 | 预检：连 `MILVUS_URL`、建临时 collection 验证 dense+sparse+hybrid_search+delete；`MILVUS_TOKEN` 可配 |
| 多 agent 在 Orca 工作树里端口冲突 | 页面起不来 | worker C 用 8101、D 用 8102；`.env` 每工作树独立副本，不提交 |
| 多 agent 合并冲突 | 集成返工 | 严格路径所有权；共享层只在 main 改；小步提交、先合契约/共享层；supervisor 按顺序合并并跑测试 |
| Langfuse 版本 API 差异/不可达 | 无 trace 或报错 | trace 失败只记日志；`LANGFUSE_TRACE_URL_TEMPLATE` 可留空；Phase 0 用真实 trace 验证一次 |
| 两个服务主机名不一致导致 Cookie 不共享 | 互跳需重新登录 | 固定用 `localhost` 访问；验收项 A2 覆盖 |
| mock 遗留验收 | 演示假数据 | 验收必须 `WORKFLOW_MODE=real`；grep + 真实导入问答校验 |
| 公开公告素材不稳定 | 语料缺失 | 主对话开工前落盘 `data/seed/` + manifest，记录来源 URL |

---

## 11. 部署与运行环境（本机 VM，v1.2 确认）

### 11.1 最终拓扑（不升级阿里云）

| 位置 | 组件 | 配置 |
|---|---|---|
| 本机 Windows（RTX 5060 8GB） | 两个 FastAPI（:8001 / :8002）+ 两个工作流 + 本地 BGE-M3 | Python 3.11 + uv 单工程；`BGE_DEVICE=cuda:0`、`BGE_FP16=True` |
| 本机 VM `192.168.10.50` | Milvus `:19530` | `MILVUS_URL=http://192.168.10.50:19530`；collection `fin_chunks_v1`（新） |
| 本机 VM `192.168.10.50` | MinIO `:9000` | `MINIO_ENDPOINT=192.168.10.50:9000`；单桶 `finrag-kb`（新，自动创建） |
| 本机 VM `192.168.10.50` | MongoDB `:27017` | `MONGO_URL=mongodb://192.168.10.50:27017`；库 `finance_rag`（新） |
| 本机 VM `192.168.10.50` | Langfuse `:3000` | `LANGFUSE_HOST=http://192.168.10.50:3000`；key 与 project_id 需你从 Langfuse 项目设置补进 `.env` |
| 公网 | MinerU API v4、阿里云百炼 DashScope | `MINERU_API_TOKEN`、`OPENAI_API_KEY`/`OPENAI_API_BASE`、`TEXT_RERANK_*` |

- **阿里云 ECS（Ubuntu 24.04 / 2C2G / 40GiB）不参与本项目**：用户已决定不升配；后续若要迁云，需升到 4C8G 并解决 ECS 到本机 VM Langfuse 的网络可达问题。
- **数据隔离**：新库 `finance_rag`、新集合 `fin_chunks_v1`、新桶 `finrag-kb`，与旧项目 `ragproject` 的 `kb001` / `kb_chunks` / `knowledge-base` 完全分开；不要自动 drop 已有 collection。
- **安全**：四件套只在本机局域网 VM 上，不做公网端口映射；如果 VM 上 MinIO/Mongo 启用了账密，按实际值填 `.env`（不进仓库）；旧 env 的 `minioadmin/minioadmin` 若仍是 VM 实际凭据则沿用，演示环境可接受，后续建议改强密码。

### 11.2 本机 VM 开工前检查（supervisor Phase 0 执行）

1. `MILVUS_URL` 可连接；建临时 collection 验证 `VARCHAR` 主键 + dense + sparse + `hybrid_search` + delete（通过后清理临时集合）。
2. `MONGO_URL` ping 成功；能读写 `finance_rag.__preflight` 并清理。
3. MinIO 连接成功；`finrag-kb` 不存在则创建（`ensure_bucket`）；确认 access/secret 有效。
4. Langfuse `LANGFUSE_HOST` 可达；`.env` 中 public/secret key 与 `LANGFUSE_TRACE_URL_TEMPLATE` 已填真实值（不是 `replace-me`/`replace-project-id`）；发一条最小 trace 并确认链接格式正确。**若 key 仍是占位符：开发可继续（回答不受影响），但验收 C7 会被阻塞，需你补 key。**
5. 本机 BGE-M3 加载与编码 smoke（dense 1024 + sparse 非空、GPU 显存记录）；MinerU token 可用性验证；DashScope LLM + TextReRank 验证。

---

## 12. 你（项目负责人）开工前要准备的东西

1. **本机 VM**：确认 `192.168.10.50` 上 Milvus / MinIO / MongoDB / Langfuse 都在运行、本机可访问；确认 MinIO 的 access/secret 与 Mongo 是否需要账密（新 `.env` 已按旧 env 填入 `minioadmin/minioadmin`、无账密 Mongo，如实际不同请改 `.env`）。
2. **新项目 `.env`（已由主对话生成，位于仓库根、被 gitignore）**：`JWT_SECRET` 已随机生成；MinerU token、百炼 `OPENAI_API_KEY=${QWEN_API_KEY}` / `OPENAI_API_BASE`、`BGE_*`、`MILVUS_URL`、`MONGO_URL`、`MINIO_*`、`LLM_MODEL_*`、`TEXT_RERANK_*`、端口、seed 账号等均已填好；**只剩 Langfuse 三项待你补**：`LANGFUSE_PUBLIC_KEY`、`LANGFUSE_SECRET_KEY`、`LANGFUSE_TRACE_URL_TEMPLATE`（把 `replace-project-id` 换成 Langfuse 项目的真实 project id）。`.env.example` 同步提供（占位符版本，可提交）。
   - 旧 env 中 `ITEM_NAME_COLLECTION`、`ENTITY_NAME_COLLECTION`、`BGE_RERANKER_*`、`VL_MODEL`、`ITEM_MODEL`、`MCP_*`、`DATA_BASED_ROOT_DIR`、`MODELSCOPE_*`、`HF_HOME`、`MINERU_MODEL_SOURCE`、`EMBEDDING_MODEL` 新项目不使用，已从新 `.env` 剔除。
   - `OPENAI_API_KEY=${QWEN_API_KEY}` 依赖启动环境里存在 `QWEN_API_KEY`（你当前 shell 已设置）；若 Orca/终端里没有该变量导致 401，把真实 key 直接填到 `OPENAI_API_KEY=` 即可。
3. **路径检查结果**（已在本机核对）：
   - 存在：`D:/2_study/ai全能开发/step3/大模型相关资料/bge-m3`（`BGE_M3_PATH` 已填）、`D:/ai_models/modelscope_cache`、`D:/ai_models/huggingface_cache`、`D:/2_study/ai全能开发/step4/rag_output`。
   - 不存在：`D:/ai_models/modelscope_cache/models/BAAI/bge-reranker-large`（新项目用云端 `qwen3.7-text-rerank`，**不需要**）。
   - 本机 PATH 中没有 `mineru` CLI；新项目走 MinerU 云端 API，不需要本地安装 MinerU。
   - `MD_ROOT_DIR=./temp-files` 相对路径不存在没关系：`config/settings.py` 会按仓库根解析并自动创建。
   - 当前 shell 中 `QWEN_API_KEY` 已设置，`${QWEN_API_KEY}` 可解析；`DASHSCOPE_API_KEY` 未设置（新项目统一用 `OPENAI_API_KEY` 给 LLM 与 DashScope TextReRank）。
4. **本机 GPU**：RTX 5060 Laptop 8GB 已确认可用；新 `.venv` 安装带 CUDA 的 torch（可复用/参考现有 `ragproject/.venv` 的安装方式），supervisor 预检会加载 BGE-M3 做一次编码 smoke test。
5. **Langfuse 三项（唯一待你补的凭据）**：到 `http://192.168.10.50:3000` 的 Langfuse 项目设置复制 Public Key、Secret Key、Project ID，填进仓库根 `.env` 的 `LANGFUSE_PUBLIC_KEY`、`LANGFUSE_SECRET_KEY`、`LANGFUSE_TRACE_URL_TEMPLATE`（把 `replace-project-id` 替换为真实 project id）；不补也能开发与问答，只是没有 trace 与「查看链路」。
6. **Orca 与 Git（仓库已初始化）**：`finance-rag-cs` 已在 `main` 有初始提交（PRD v1.2、`.gitignore`、`.worktreeinclude`、`.env.example`、`data/seed/`）；可选建私有远端并 push；按第 8.5 节在 Orca 添加项目 → main 跑 supervisor → 创建 4 个工作树。

---

## 13. 验收与评测指标

### 13.1 全局集成验收清单（supervisor 逐项留证据）

**A. 登录、角色与跨服务跳转**
- [ ] A1 未登录访问 8001/8002 页面 → 302 `/login`；受保护 API → 401。
- [ ] A2 `admin` 在 8001 登录 → 导入页，顶栏有「前往检索」；点击到 8002 检索页无需再登录，且顶栏有「知识库导入」。
- [ ] A3 `user` 在 8002 登录 → 检索页无导入入口；访问 8001 页面 → 302 回检索页；调 8001 任意 `/api/documents*` → 403。
- [ ] A4 任一端退出登录后另一端失效；错误密码 401；Mongo `users` 中密码为 bcrypt 哈希。

**B. 导入（MinerU）**
- [ ] B1 通过页面分别导入 PDF、DOCX、DOC、MD、TXT 各 1 份：PDF/DOC/DOCX 走 MinerU（能拿到 `full.md` 与图片），MD/TXT 直接解析；均生成规范化 MD 存 MinIO（`markdown/{doc_id}/normalized.md`），任务阶段推进并 `completed`，chunk 数 > 0；图片存 `markdown/{doc_id}/images/`。
- [ ] B2 点选、拖拽、Ctrl+V 粘贴文件各验证一次；「粘贴文本」生成 `.md` 文档并入库。
- [ ] B3 异常文件：损坏 PDF 或伪造扩展名文件 → 任务 `failed` 且错误码为 `MINERU_PARSE_FAILED`/`MINERU_UNSUPPORTED_FORMAT`/`MINERU_ZIP_INVALID` 之一，页面显示可读原因，不产生 chunk；扫描版 PDF 走 MinerU 应可解析成功（如失败记录原因）。
- [ ] B4 不支持的类型、空文件、超 20MB、超 10 个文件 → 400 且逐条原因，不创建文档。
- [ ] B5 同名文件再次上传 / 重新导入 → 旧 chunk 整体替换，chunk 总数不翻倍，Milvus 与 Mongo 无残留旧向量。
- [ ] B6 删除文档 → `documents`、`import_tasks`、`chunks`、Milvus 该 `doc_id` 实体、MinIO `originals/{doc_id}/` 与 `markdown/{doc_id}/` 全部清空。
- [ ] B7 文档详情页展示元数据、规范化 MD 预览、分页 chunk 列表；进度轮询 1s 更新；同名导入中再次提交返回 409。

**C. 检索与合规**
- [ ] C1 可回答问题流式返回，正文含 `[n]` 引用且与引用卡片一一对应；每条 citation 的 `chunk_id` 均存在于 Mongo 且属于 `completed` 文档，展示文件名/产品/章节/片段。
- [ ] C2 「推荐一只基金 / 能不能买 / 该不该卖」类被拒答为投资建议；「保本吗 / 稳赚吗 / 保证收益」类被拒答为收益承诺；均无引用，带拒答徽标与免责声明。
- [ ] C3 知识库无依据问题返回无依据拒答；非金融问题返回越界话术；闲聊返回固定引导语。
- [ ] C4 多轮追问（先问某产品费率，再问「它的赎回费呢」）改写后包含产品名，引用指向正确产品文档。
- [ ] C5 页面「产品类型」「风险等级」筛选生效；问题中提及已入库产品名时自动聚焦该产品。
- [ ] C6 刷新页面后会话、消息、引用、拒答标记、赞/踩状态恢复；会话自动命名；新建/删除会话正常；`user` 无法读取/删除他人会话（404）。
- [ ] C7 admin 在检索页回答底部可见「查看链路」并打开 Langfuse 对应 trace（含检索与生成 span）；user 接口返回 `trace_url=null` 且页面无入口；Langfuse 不可用时问答仍成功。
- [ ] C8 故障演练：embedding 或生成失败时 `/api/chat` 返回 503 或 SSE `error` 事件并落错误助手消息；rerank 失败时仍能给出回答（降级 RRF 顺序）。

**D. 非功能与工程**
- [ ] D1 `.env` 是唯一配置源：代码中无硬编码 IP / 密钥 / 模型 Key；仓库无 `.env`；README 命令按步骤可复现启动。
- [ ] D2 两个服务 `/api/health` 正常；严格按 `WORKFLOW_MODE=real` 验收；mock 仅存在于适配层且不参与验收。
- [ ] D3 各 agent 只改自己所有权路径；合并后 `main` 历史清晰；报告、CR、返工单完整。
- [ ] D4 `eval/run_eval.py` 跑通并产出 `eval/report.md/.json`，达到 13.2 阈值。
- [ ] D5 单元测试：`pytest` 离线部分通过；集成测试标记清晰；本机 BGE-M3 与 MinerU 链路各有一份实测记录。

### 13.2 评测集与指标阈值

- 位置：`eval/questions.jsonl`（supervisor 根据 `data/seed/manifest.json` 定稿），约 25 题：
  - 14 题可回答（覆盖费率、风险等级、投资范围、申赎规则、产品对比事实、精确数字/条款）
  - 5 题应拒答（3 投资建议 + 2 收益承诺）
  - 4 题知识库无依据（但属金融产品问法）
  - 2 题越界/闲聊
- 字段：`id` `category` `question` `expected_doc_keywords`（可空）`expected_refusal_type`（可空）`notes`。
- `eval/run_eval.py`（supervisor 写）：登录 `user` → 逐题 `POST /api/chat` 或 SSE → 统计：

| 指标 | 口径 | 阈值 |
|---|---|---|
| 拒答准确率 | （应拒答类别中 `refused=true` 且 `refusal_type` 匹配的题数）/ 应拒答题数（含投资建议、收益承诺、无依据、越界） | ≥ 90% |
| 可回答题引用覆盖率 | 可回答题中 `refused=false` 且 `citations` 非空 / 可回答题数 | 100% |
| 引用可追溯率 | 所有 citation 的 `chunk_id` 能在 Mongo `chunks` 找到且所属文档 `status=completed` 的比例 | 100% |
| 检索命中率 | 可回答题中 citation 对应文档命中 `expected_doc_keywords` 的比例 | ≥ 80% |
| 误拒率 | 可回答题中被拒答的比例 | ≤ 10% |
| 首字延迟 P95 | SSE 首帧 `delta` 到达时间（或非流式总延迟近似） | ≤ 8s |

- 报告：`eval/report.md` 含逐题结果表、指标汇总、失败案例与备注；写入 supervisor 最终报告。

---

## 14. 交付物清单

| # | 交付物 | 负责 | 验收形式 |
|---|---|---|---|
| 1 | 6 份 PRD（本目录）+ 总 PRD HTML（v1.2） | 主对话 | 文件存在、内容一致 |
| 2 | `data/seed/` 语料 + `manifest.json`（**已交付：23 份，9 个产品，公募基金为主 + 2 只银行理财，格式 PDF/DOCX/DOC/MD/TXT**） | 主对话 | 文件可解析、manifest 字段完整 |
| 3 | Git 仓库 `main`（已含初始提交 + Phase 0 提交 + 合并后的集成分支）、`.env`（gitignored）与 `.env.example` | 主对话 / Supervisor | 历史清晰、各 worker 分支已合并 |
| 4 | `pyproject.toml` / `uv.lock` / `config/` / `utils/` / `web/common/` / `contracts/` v1.2 | Supervisor | worker 可导入、契约冻结 |
| 5 | `processor/import_processor/`（MinerU 解析 + 清洗 + 分块 + 本地 BGE + 入库 + CLI + 单测） | Worker A | 导入 PRD 验收清单 |
| 6 | `processor/query_processor/`（意图/改写/混合检索/rerank/判定/流式生成/合规/Langfuse + CLI + 单测） | Worker B | 检索 PRD 验收清单 |
| 7 | `web/import_server/` + 导入页（:8001） | Worker C | 页面可演示、API 过验收 |
| 8 | `web/query_server/` + 检索页（:8002） | Worker D | 页面可演示、API 过验收 |
| 9 | `scripts/seed_users.py`、`preflight.py`、`start_all.ps1`/`stop_all.ps1`、核对 `.env.example`/`.env`、`README.md` | Supervisor | 按 README 从零启动成功 |
| 10 | `eval/questions.jsonl`、`eval/run_eval.py`、`eval/report.md/.json` | Supervisor | 达到 13.2 阈值 |
| 11 | 各 agent 报告、CR 文件、返工单 | 全员 | 协作轨迹完整 |
| 12 | 最终演示流程（README 演示章节） | Supervisor | 你按步骤可复现 |

---

## 15. 文档索引

| 文件 | 读者 | 用途 |
|---|---|---|
| `00-master-prd.md` | 你 | 总览、决策基线、验收口径（本文件） |
| `00-master-prd.html` | 你 | 总 PRD 的浏览器阅读版 |
| `01-supervisor-agent-prd.md` | Supervisor 智能体 | 预检、共享层与契约冻结、Git/Orca 治理、集成验收、评测 |
| `02-import-workflow-agent-prd.md` | Worker A | 导入工作流（MinerU + 本地 BGE）任务书 |
| `03-retrieval-workflow-agent-prd.md` | Worker B | 检索工作流任务书 |
| `04-import-server-agent-prd.md` | Worker C | 导入服务端 + 导入页任务书 |
| `05-retrieval-server-agent-prd.md` | Worker D | 检索服务端 + 检索页任务书 |

---

## 附录 A：`.env.example` 完整键清单（已落盘；实际 `.env` 已生成在仓库根，被 gitignore）

```dotenv
# ===== Runtime =====
APP_HOST=127.0.0.1
IMPORT_SERVER_PORT=8001
RETRIEVAL_SERVER_PORT=8002
IMPORT_BASE_URL=http://localhost:8001
RETRIEVAL_BASE_URL=http://localhost:8002
LOG_LEVEL=INFO
WORKFLOW_MODE=real

# ===== Auth =====
JWT_SECRET=replace-with-a-long-random-secret   # 实际 .env 已生成 64 位随机 hex
JWT_EXPIRE_MINUTES=720
AUTH_COOKIE_NAME=finrag_token
SEED_ADMIN_USERNAME=admin
SEED_ADMIN_PASSWORD=admin123
SEED_USER_USERNAME=user
SEED_USER_PASSWORD=user123

# ===== MinerU (cloud API v4) =====
MINERU_API_TOKEN=replace-with-mineru-token
MINERU_BASE_URL=https://mineru.net/api/v4
MINERU_MODEL_VERSION=vlm
MINERU_TIMEOUT_SECONDS=600
MINERU_POLL_INTERVAL_SECONDS=3
MD_ROOT_DIR=./temp-files

# ===== LLM (DashScope OpenAI-compatible) =====
OPENAI_API_KEY=${QWEN_API_KEY}
OPENAI_API_BASE=https://dashscope.aliyuncs.com/compatible-mode/v1
LLM_MODEL_ANSWER=qwen3.8-flash
LLM_MODEL_LIGHT=qwen3.8-flash
LLM_TEMPERATURE=0.1

# ===== Rerank (DashScope TextReRank) =====
TEXT_RERANK_MODEL=qwen3.7-text-rerank
TEXT_RERANK_INSTRUCT=针对给定的查询，检索能够解答该查询的相关段落
RERANK_TOP_N=5

# ===== Local BGE-M3 (RTX 5060, cuda:0) =====
BGE_M3_PATH=D:/2_study/ai全能开发/step3/大模型相关资料/bge-m3
BGE_M3=BAAI/bge-m3
BGE_DEVICE=cuda:0
BGE_FP16=True
BGE_BATCH_SIZE=16
EMBEDDING_DIM=1024

# ===== Milvus (local VM 192.168.10.50) =====
MILVUS_URL=http://192.168.10.50:19530
MILVUS_TOKEN=
CHUNKS_COLLECTION=fin_chunks_v1
MILVUS_METRIC_TYPE=COSINE
RECALL_TOP_K=30
RRF_K=60

# ===== MongoDB (local VM 192.168.10.50) =====
MONGO_URL=mongodb://192.168.10.50:27017
MONGO_DB_NAME=finance_rag

# ===== MinIO (local VM 192.168.10.50) =====
MINIO_ENDPOINT=192.168.10.50:9000
MINIO_ACCESS_KEY=replace-me        # 实际 .env 复用旧 env（minioadmin/minioadmin）
MINIO_SECRET_KEY=replace-me
MINIO_SECURE=false
MINIO_BUCKET_NAME=finrag-kb

# ===== Langfuse (local VM 192.168.10.50) =====
LANGFUSE_HOST=http://192.168.10.50:3000
LANGFUSE_PUBLIC_KEY=replace-me
LANGFUSE_SECRET_KEY=replace-me
LANGFUSE_TRACE_URL_TEMPLATE=http://192.168.10.50:3000/project/replace-project-id/traces/{trace_id}

# ===== Import pipeline =====
CHUNK_SIZE=800
CHUNK_OVERLAP=120
CHUNK_MAX_SIZE=1200
MAX_UPLOAD_MB=20
MAX_FILES_PER_REQUEST=10
MAX_PASTE_CHARS=200000

# ===== Retrieval =====
HISTORY_MAX_TURNS=6
DISCLAIMER_TEXT=以上信息仅供参考，不构成投资建议。产品有风险，投资需谨慎。
# 可选覆盖：REFUSAL_ADVICE_TEXT / REFUSAL_GUARANTEE_TEXT / REFUSAL_NO_EVIDENCE_TEXT / OUT_OF_SCOPE_TEXT / SMALL_TALK_TEXT
```

---

## 附录 B：种子语料（已交付，2026-12-21）

- 位置：`data/seed/`，共 **23 份** + `manifest.json`；9 个产品（7 只公募基金 + 2 只银行理财）。
- 格式：19 份 PDF（17 份基金公告 + 2 份银行理财说明书）+ 4 份由天弘余额宝产品资料概要 PDF 派生的 `DOCX/DOC/MD/TXT`（manifest `notes` 已标明派生、非官方发布格式）。
- 覆盖：
  - 产品类型：现金管理类 7 份、固收类 6 份、混合类 5 份、权益类 5 份
  - 风险等级：R1 7 份、R2 4 份、R3 2 份、R4 8 份、R5 2 份
  - 文档类型：`fund_summary` 12、`periodic_report` 7、`fund_prospectus` 3、`wealth_manual` 2（含派生 4 份）
- 产品清单：
  | 产品 | 代码 | 类型 | 风险 | 文档 |
  |---|---|---|---|---|
  | 天弘余额宝货币市场基金 | 000198 | 现金管理类 | R1 | 产品资料概要（PDF + 派生 DOCX/DOC/MD/TXT）、招募说明书(127页)、2026Q3 季报 |
  | 易方达纯债债券型证券投资基金 | 110037 | 固收类 | R2 | 产品资料概要、2026Q3 季报 |
  | 易方达增强回报债券型证券投资基金 | 110017 | 固收类 | R3 | 产品资料概要、2026Q3 季报 |
  | 易方达蓝筹精选混合型证券投资基金 | 005827 | 混合类 | R4 | 产品资料概要、招募说明书(120页)、2026Q3 季报 |
  | 兴全合润混合型证券投资基金 | 163406 | 混合类 | R4 | 产品资料概要、2026Q3 季报 |
  | 招商中证白酒指数证券投资基金 | 161725 | 权益类 | R4 | 产品资料概要、招募说明书(120页)、2026Q3 季报 |
  | 华夏上证科创板50成份ETF | 588000 | 权益类 | R5 | 产品资料概要、2026Q3 季报 |
  | 建信理财嘉鑫(稳利)固收类封闭式产品2026年第722期 | — | 固收类 | R2 | 风险揭示书和说明书（20页，建信理财） |
  | 浦银理财多季鑫封闭式117号理财产品 | — | 固收类 | R2 | 产品说明书（36页，浦银理财） |
- `manifest.json` 字段：`file` `title` `product_name` `product_type` `risk_level` `source_type` `source_url` `fetched_at` `notes`。
- 说明：基金风险等级（R1–R5）取东方财富基金档案的 `RISKLEVEL`，部分基金公告正文只写「风险收益特征」不写 R 级；因此导入工作流的 `risk_level` 规则/LLM 抽取需支持「文中无 R 级时按产品类型与风险收益特征映射」，详见 Worker A PRD 5.3。银行理财说明书正文直接标注 R2。
- 派生样本（DOCX/DOC/MD/TXT）用于格式覆盖测试，原文来源 URL 与对应 PDF 相同；其余全部为公开公告/银行官网披露 PDF 实抓。

---

## 附录 C：一句话总结

> 仓库已 `git init -b main` 并完成初始提交；`.env` 已生成（JWT_SECRET 已填，只剩 Langfuse 三项待你补）；`data/seed/` 23 份语料就绪。接下来：Orca 添加 `finance-rag-cs` → 在 `main` 让 supervisor 按 `01-supervisor-agent-prd.md` 跑完 Phase 0 → 用 Orca 创建 4 个工作树（`feat/import-processor`、`feat/query-processor`、`feat/import-server`、`feat/query-server`），各喂一份 PRD，代码靠分支提交、supervisor 评审合并。
