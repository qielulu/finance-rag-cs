<div align="center">

# 易方达基金智能客服 · RAG 问答系统

**面向基金产品的多轮 RAG 客服 Demo：混合检索 · 引用溯源 · 合规拒答 · 全链路可观测**

[![Python](https://img.shields.io/badge/Python-3.11-3776AB?style=flat-square&logo=python&logoColor=white)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.165+-009688?style=flat-square&logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)
[![LangGraph](https://img.shields.io/badge/LangGraph-1.2-1C3C3C?style=flat-square)](https://github.com/langchain-ai/langgraph)
[![Milvus](https://img.shields.io/badge/Milvus-3.0-00A1EA?style=flat-square)](https://milvus.io/)
[![BGE-M3](https://img.shields.io/badge/BGE--M3-local%20embedding-5B5BD6?style=flat-square)](https://github.com/FlagOpen/FlagEmbedding)
[![Qwen](https://img.shields.io/badge/Qwen-DashScope-615CED?style=flat-square)](https://help.aliyun.com/zh/model-studio/)
[![License](https://img.shields.io/badge/License-MIT-green?style=flat-square)](LICENSE)

</div>

> ⚠️ **免责声明**：本项目为学习 / 作品集用途的技术 Demo，与易方达基金管理有限公司无任何关联，非官方产品。页面中的品牌名称与产品信息仅用于演示，不构成任何投资建议。

## 项目简介

`finance-rag-cs` 是一个「单公司」方向的金融产品智能客服 RAG Demo：把基金公告导入知识库，用混合检索 + 重排 + 流式生成回答用户的产品咨询，并且**答必带引用、该拒的必拒**。

- **多轮多角色**：匿名访客、普通用户、管理员三种身份；登录用户可带持仓上下文追问，槽位与澄清由服务端持久化。
- **检索链路**：BGE-M3 dense + sparse → Milvus 混合检索 → RRF → Qwen rerank → 无依据判定 → 流式生成 → 引用校验 / 合规后处理。
- **合规优先**：投资建议、收益承诺类问题在意图节点即拒答；生成过程有增量守卫，命中即停，终稿由 `done` 覆盖。
- **可观测 + 可评估**：每条回答落 Langfuse trace；离线单测 847 通过、8+8 功能冒烟 16/16、RAGAS 基线已采集（评估进行中）。

## 演示截图

| 导入工作台（admin） | 检索页 · 持仓上下文与引用溯源（user 视角） |
|---|---|
| ![导入工作台](docs/screenshots/01-import.png) | ![检索页问答](docs/screenshots/02-query.png) |
| **检索页 · admin 视角（查看链路入口）** | **Langfuse Trace（chat-answer → intent → weather_tool）** |
| ![admin 链路](docs/screenshots/03-admin-trace.png) | ![Langfuse trace](docs/screenshots/04-langfuse.png) |

## 系统架构

```mermaid
flowchart TD
    subgraph Client["浏览器"]
        A1["导入工作台<br/>localhost:8001 · admin"]
        A2["检索页<br/>localhost:8002 · guest / user / admin"]
    end

    subgraph Web["FastAPI 服务层（web.*）"]
        C["import_server<br/>上传 / 任务轮询 / 文档管理"]
        D["query_server<br/>JWT + 访客 Cookie / SSE 流"]
    end

    subgraph Workflow["LangGraph 工作流（processor.*）"]
        A["import_processor<br/>a_parse → b_clean → c_metadata → d_chunk → e_embed → f_index"]
        B["query_processor<br/>prepare_turn 规则层 → a_intent → b_rewrite → c_retrieve → d_rerank → e_judge → f_generate → g_compliance<br/>旁路：h_weather / i_general / j_web_search / handoff"]
    end

    subgraph Shared["共享层"]
        S1[("MongoDB<br/>documents · chunks · import_tasks")]
        S2[("MinIO<br/>originals/ · markdown/")]
        S3[("Milvus fin_chunks_v1<br/>dense 1024 + sparse")]
        S4["BGE-M3<br/>本地 cuda fp16"]
        S5["utils：llm / rerank / 天气 / 联网工具"]
    end

    subgraph Ext["外部服务"]
        E1["MinerU API v4<br/>PDF / DOC / DOCX 解析"]
        E2["阿里云百炼 DashScope<br/>Qwen 生成 · 重排 · MCP 联网搜索"]
        E3["Open-Meteo / wttr.in"]
        E4["Langfuse<br/>全链路 trace"]
    end

    A1 --> C --> A
    A2 --> D --> B

    A --> S1 & S2 & S3
    A --> S4
    A --> E1

    B --> S1 & S3 & S4
    B --> S5
    S5 --> E2 & E3

    A -.->|trace| E4
    B -.->|trace| E4
```

- **导入链路**：上传 / 粘贴 → 原文存 MinIO → MinerU 解析（PDF/DOC/DOCX）或直接解码（MD/TXT）→ 清洗 → 元数据 6 键（规则 + LLM）→ 结构分块（800/120/1200）→ 本地 BGE-M3（dense 1024 + sparse）→ 写 Mongo `chunks` + Milvus → 规范化 MD 存 MinIO。
- **检索链路**：规则层（转人工 / 天气澄清 / 产品补槽）→ 意图识别 → 强制改写 → Milvus 混合检索（各 30）+ 元数据过滤 → RRF(k=60) → `qwen3.7-text-rerank` Top 5 → 无依据判定 → `qwen3.8-flash` 流式生成 → 合规与引用校验 → Langfuse。

## 功能矩阵

| 能力 | 说明 | 关键实现 / 口径 |
|---|---|---|
| 文档导入管线 | 管理员上传 / 拖拽 / 粘贴，前端实时看到 6 阶段进度，可查看元数据、规范化 MD 预览与 chunk 列表 | MinerU API v4 · 规则 + LLM 元数据 · 结构分块 800/120/1200 · BGE-M3 双向量 · Mongo + Milvus + MinIO 覆盖式幂等写入 |
| RAG 问答 | 基金产品咨询基于知识库回答，SSE 流式输出 | BGE-M3 dense + sparse 混合检索 → RRF → Qwen rerank → 无依据判定 → 流式生成 |
| 引用溯源 | 回答附引用卡片，`chunk_id` 可回溯到库内 chunk 与来源文档 | 引用校验重编号；`citation_traceability = 1.0`；来源区分 kb / web / weather / general |
| 多轮槽位 | 追问、指代、方言问法（如「呢只蓝筹A管理废几多？」）可被规范化与改写；槽位、澄清状态服务端持久化 | `conversations.dialogue_state`；`raw_question` → `normalized_question` → `rewritten_query` |
| 登录 / 持仓 | 匿名访客即可用 RAG；登录用户可勾选本人持仓作为追问上下文；访客问天气 / 通用 / 闲聊返回登录卡 | JWT Cookie + HttpOnly 访客 Cookie；`user` 3 只演示持仓，`user2` 无持仓，`admin` 不显示持仓选择器 |
| 转人工模拟 | 输入「转人工」或在强负面回答上点击建议胶囊 → 创建本地演示工单，返回模拟人工客服卡片 | 工单只写本地演示集合，不接真实坐席，不向任何接口暴露内部 `account_id` |
| 联网 / 天气 / 通用问答 | 输入框「联网搜索」开关（默认关闭）；天气走天气工具；通用 / 闲聊由模型回答并附固定温馨提示 | 百炼 EnhancedSearch MCP（失败 / 超时降级）；Open-Meteo 主 + wttr.in 兜底；固定温馨提示 |
| 合规拒答 | 投资建议、收益承诺始终最先拒答；无依据不答；流式生成过程增量守卫，命中即早停 | 意图节点规则拒答；O3 增量守卫（`delta` 仅预览、`done` 终稿覆盖）；`g_compliance` 事后兜底 + 免责声明 |
| 评估基线 | 冒烟优先、再扩题的评测体系；离线单测 + 功能冒烟 + RAGAS 基线 | 自研 `run_eval.py`（8+8 冒烟 / 25+25 全量）；RAGAS 0.4.4 基线 `baseline-v22`、`pure-rag20-v1`（均为 incomplete） |

## 技术栈

| 层次 | 选型 | 用途 |
|---|---|---|
| 服务 | FastAPI + Uvicorn | 导入服务（:8001）、检索服务（:8002）、SSE 流式 |
| 编排 | LangGraph | 导入 6 节点线性管线、检索多分支状态图 |
| 检索 | Milvus | `fin_chunks_v1`：dense 1024 + sparse，RRF 融合 |
| 存储 | MongoDB · MinIO | 文档 / 任务 / chunk 事实源 · 原文与规范化 MD / 图片 |
| 向量模型 | BGE-M3（FlagEmbedding · PyTorch CUDA 12.8） | 本地 cuda fp16 推理，dense + sparse |
| 大模型 | Qwen（阿里云百炼 DashScope） | `qwen3.8-flash` 生成 · `qwen3.7-text-rerank` 重排 · 轻量模型做意图 / 元数据 |
| 文档解析 | MinerU API v4 | PDF / DOC / DOCX → Markdown + 图片 |
| 观测 | Langfuse | `import-pipeline` / `chat-answer` trace，原生 user / session 维度 |
| 评估 | RAGAS 0.4.4 · pytest · 自研 `run_eval.py` | 离线单测、功能冒烟、25+25 回归、RAGAS 指标 |
| 环境 | Python 3.11 · uv | `uv sync` 单工程，依赖与 eval 组由 `pyproject.toml` 锁定 |

## 快速开始

**前置条件**：Python 3.11 + uv ≥ 0.5；NVIDIA GPU（本地加载 BGE-M3）；可访问的 MongoDB / MinIO / Milvus / Langfuse；本地 BGE-M3 模型目录；DashScope API Key 与 MinerU API Token。逐项说明见 [docs/operations.md](docs/operations.md)。

```powershell
# 1) 安装依赖（自动使用 .python-version → Python 3.11；含 CUDA 12.8 版 torch）
uv sync

# 2) 复制并填写环境变量（.env 已 gitignore，不要提交）
Copy-Item .env.example .env

# 3) 环境预检：列出缺失的键名，检查基础设施、LLM / Rerank、BGE-M3、MinerU、种子语料
uv run python scripts/preflight.py

# 4) 初始化演示账号、演示持仓与 Phase 2 索引（幂等）
uv run python scripts/seed_users.py

# 5) 启动两个服务（或按 docs/operations.md 分别用 uvicorn 启动）
powershell -ExecutionPolicy Bypass -File scripts\start_all.ps1

# 6) 健康检查
uv run python scripts/check_health.py
```

| 入口 | 地址 | 说明 |
|---|---|---|
| 导入工作台 | <http://localhost:8001> | 仅 admin 可上传 / 管理文档 |
| 检索页 | <http://localhost:8002> | 匿名访客可直接进行 RAG 问答；登录后解锁持仓、天气、通用问答 |

| 演示账号 | 密码 | 角色 | 说明 |
|---|---|---|---|
| `admin` | `admin123` | 管理员 | 导入工作台；检索页不显示持仓选择器，可看「查看链路」 |
| `user` | `user123` | 登录用户 | 带 3 只演示持仓：`005827`、`110006`、`513050` |
| `user2` | `user2123` | 登录用户 | 可登录，无持仓 |
| 访客 | — | guest | 直接打开 :8002，服务端下发 HttpOnly `finrag_guest` |

> 演示账号仅用于本地演示，可用 `.env` 覆盖。浏览器请统一使用 `localhost`（不要与 `127.0.0.1` 混用，否则两个服务不共享登录 Cookie）。完整环境变量表、8 步演示脚本与 FAQ 见 [docs/operations.md](docs/operations.md)。

## 评估结果

截至 2026-12-22（契约 v2.3），所有数字均可在 `eval/` 与 `docs/reports/` 中复核：

| 项目 | 结果 |
|---|---|
| 离线单测 `uv run pytest -m "not integration"` | **847 passed**, 78 deselected |
| Phase 2 评估脚本自测 | 21 passed |
| 功能冒烟（8 核心 + 8 工具 / 注入，真实服务 `WORKFLOW_MODE=real`） | **16/16 PASS**，`citation_traceability = 1.0` |
| Phase 2 实机功能验收 | 28/28 PASS |
| 知识库规模 | 20 份已入库文档 · 1575 chunks（Milvus live 同） |
| RAGAS 基线 | `baseline-v22-20261222`：eligible 14 / scored 13（Q013 缺引用）；`pure-rag20-v1`：eligible 20 / scored 19。两轮均存在裁判结构化输出缺项 / 外部 API 阻塞，属 **incomplete baseline**，仅作诊断线索，不据此冻结门槛 |

```powershell
uv run pytest -m "not integration"                                   # 离线单测
uv run python eval/run_eval.py                                       # 8 核心冒烟
uv run python eval/run_eval.py --tool-cases eval/smoke/tools.jsonl   # 8 工具 / 注入冒烟
uv run python eval/run_eval.py --suite full                          # 25 核心全量（冒烟全绿后再跑）
```

评测口径、产物隔离与 RAGAS 说明见 [docs/operations.md](docs/operations.md) 第 6 节与 [docs/evaluation/roadmap.md](docs/evaluation/roadmap.md)。

### 已知限制

- **仅本地演示部署**：依赖单机 GPU 与独立主机上的 MongoDB / MinIO / Milvus / Langfuse；启动脚本为 PowerShell，未做容器化与 Linux 适配，也未验证云上部署。
- **合规拒答覆盖范围有限**：流式增量守卫只处理收益承诺 / 投资建议 / 提示词与密钥泄露；零引用或无效引用仍由事后 `g_compliance` 在 `done` 时整段替换。
- **首 token 延迟偏高**：评估记录 P95 约 25–47s，属于路线图 P3 的优化范围。
- **外部依赖可降级或不可用**：MinerU、DashScope、Langfuse 任一不可用时功能降级（如无 trace、元数据回退规则抽取）；新文档导入、联网回答与 RAGAS 裁判依赖外部配额。
- **RAGAS 基线不完整**：裁判结构化输出缺项与 Q013 缺引用尚未消除，RAGAS partial 均值仅作诊断线索，不作为质量门槛。
- **演示性组件**：转人工为本地模拟工单（不接真实坐席）；「模拟基金页」为站内 `/mock/fund/{code}` 演示页；演示账号为明文种子密码，仅限本地使用；项目品牌为演示场景设定，非官方产品。

## 路线图

| 优先级 | 工作 | 出口 / 说明 |
|---|---|---|
| **P0** | 评估器完整性与纯 RAG 20 题评分卷 | 20 条真实预测与参考文献可复核；RAGAS 20/20 可评分，或明确记录无法消除的外部阻塞；缺项不补 0 |
| **P1** | Q013 多产品对比 / 澄清边界修复 | 比较题正确回答两款产品、引用完整，不误转单选澄清（CR-L-Q013-COMPARE-01 待裁决） |
| **P2** | 检索 / 分块 / 生成质量优化 | 在完整 20 题基线上按题归因、单变量修改、复测，质量不回归 |
| **P3** | 延迟优化 | 质量与功能门禁稳定后，再优化 rewrite / 检索 / 生成耗时（当前首 token P95 约 25–47s） |
| Backlog | O6 双进程 BGE-M3 · Neo4j GraphRAG | 独立后续阶段，不与 P0–P3 混做；详见 [docs/evaluation/roadmap.md](docs/evaluation/roadmap.md) |

## 目录结构

```text
finance-rag-cs/
├── config/          # settings.py 唯一配置源 · fund_catalog.py（8 只基金目录）
├── utils/           # mongo / minio / milvus / embedding / llm / rerank / weather / web_search / logger
├── processor/       # import_processor（导入工作流）· query_processor（检索工作流）
├── web/             # common（鉴权 + 登录页）· import_server（:8001）· query_server（:8002）
├── tests/           # pytest：离线单测 + integration 标记
├── scripts/         # preflight / seed_users / reset_kb / check_health / start_all.ps1 / stop_all.ps1
├── eval/            # 冻结 25+25、8+8 冒烟、run_eval.py、phase2/ 评估资产与基线产物
├── data/seed/       # 语料与 manifest.json
├── contracts/       # api.md · data-model.md · ui-spec.md · CHANGELOG.md（v2.3）
├── docs/            # 运维手册、评估路线图、截图与报告（导航见下）
└── pyproject.toml / uv.lock / .env.example / README.md
```

## 文档导航

| 文档 | 内容 |
|---|---|
| [docs/operations.md](docs/operations.md) | 环境变量全表、前置条件详表、8 步演示脚本、FAQ、多工作树协作说明、评测口径细节 |
| [contracts/CHANGELOG.md](contracts/CHANGELOG.md) | 契约版本与变更（当前 v2.3） |
| [docs/evaluation/roadmap.md](docs/evaluation/roadmap.md) | 评估与优化阶段路线图（P0–P3 / Backlog） |
| [docs/evaluation/phase2-plan.md](docs/evaluation/phase2-plan.md) | Phase 2 收口后的执行计划与首轮基线口径 |
| [docs/prds/](docs/prds/) | 产品需求文档（总 PRD 与各模块 PRD） |
| [docs/reports/](docs/reports/) · [docs/development-progress.md](docs/development-progress.md) | 阶段报告、评估基线与进度台账 |
| [eval/archive/README.md](eval/archive/README.md) | 冻结题库、哈希与冒烟口径 |
| [data/seed/manifest.json](data/seed/manifest.json) | 种子语料清单（8 只产品 + 产品目录） |

## License

[MIT](LICENSE) © 2026 qielulu
