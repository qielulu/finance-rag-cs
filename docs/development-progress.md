# 开发进度 · finance-rag-cs（易方达基金智能客服）

> 本文件由 Supervisor 在 `main` 单独维护，每完成一个合并 / 裁决 / 状态变化即更新，只写状态、索引与操作，不复制 PRD 正文、不写任何密钥或真实凭据。

## 1. 顶部快照

| 项 | 值 |
|---|---|
| 最后更新时间 | 2026-12-21（v1.4 已合并复验；契约 **v1.5「外部工具与通用问答」** 已冻结、共享层/preflight/eval 就绪；A 正在做 RW-002 v2） |
| 当前阶段 | **方向 C「易方达单公司」** + 外部工具（天气/联网/通用问答/注入防护）；Phase 2 集成验收进行中 |
| main HEAD | 合并链：A `6904179` → B `449237f` → C `5204c56` → D `aafad4f` → B(P2) `7a46ab2` → C(P2) `7751bac` → D(P2) `b6f5e7c` → B(v1.4) `21b8b35` → C(v1.4) `c0f4568` → D(v1.4) `8f4d058`；契约 v1.3 `421a094`、v1.4 `6dc1f59`、v1.5 及本轮收尾见 `git log -1` |
| origin/main 同步状态 | 已推送 `origin/main`（push 遇 502 重试并在 `docs/reports/supervisor.md` 记录；以 `git rev-parse HEAD origin/main` 一致为准） |
| 一句话现状 | 四分支（含 v1.4）已合并；Langfuse 已打通；19 份易方达语料已入库（1252 chunks）；契约 v1.5 已冻结（天气/联网 MCP/通用问答/注入防护/answer_source/新 stage），共享 `utils/weather_utils.py`、`utils/web_search_utils.py`、行政区划映射、preflight/eval 已就绪；待 B/D 按 v1.5 开工、A 完成 RW-002 v2（进行中未 push）、之后合并→重启服务→验收与 eval |

## 2. 环境与配置状态（只写键名与是否就绪，不含值）

| 项 | 状态 | 说明 |
|---|---|---|
| 本机 VM `192.168.10.50` MongoDB :27017 | ✅ 就绪 | `finance_rag`；`users` 2 人保留 |
| 本机 VM MinIO :9000 | ✅ 就绪 | 桶 `finrag-kb`（`originals/` `markdown/`） |
| 本机 VM Milvus :19530 | ✅ 就绪 | collection `fin_chunks_v1` 1252 行；不触碰旧 `kb_chunks` |
| 本机 VM Langfuse :3000 | ✅ 就绪 | 用户已填真实 key；`auth_check=True`；真实 trace/外链已产出（C7 关闭） |
| 本地 BGE-M3（RTX 5060, cuda:0, fp16） | ✅ 就绪 | torch 2.11.0+cu128；dense 1024 + sparse |
| DashScope LLM / Rerank | ✅ 就绪 | `qwen3.8-flash`、`qwen3.7-text-rerank`；`OPENAI_API_KEY` 由 shell `QWEN_API_KEY` 回退展开 |
| MinerU API v4 | ✅ 就绪 | `MINERU_API_TOKEN` 已填；19 份真实导入通过 |
| 百炼 EnhancedSearch MCP（v1.5） | ✅ 就绪 | 主仓库与 4 工作树 `.env` 已加 `MCP_DASHSCOPE_BASE_URL`、`WEB_SEARCH_*`、`WEATHER_*` 键；preflight `search_pro` 可用 |
| Open-Meteo / wttr.in（v1.5） | ✅ 就绪 | 无需 key；preflight 天气工具与兜底可达；行政区划映射 宝安区→深圳市 通过 |
| `.env` 必填键 | ✅ 齐全 | 65 键与 `.env.example` 一致（新增 6 个外部工具键）；`OPENAI_API_KEY` 行保持 `${{QWEN_API_KEY}}` 由 settings 回退 |
| preflight | ✅ `verdict: OK` | `PASS=30 / INFO=4 / BLOCKED=0 / FAIL=0`（`docs/reports/preflight.json`） |
| 端口 | ⚠️ 用户旧进程占用 | 8001/8002 当前为用户早前启动的旧进程（未结束）；临时验证用 8011/8022 后已停止 |

## 3. 分支与报告索引

| Worker | 分支 | 分支 HEAD（最新评审） | 已 push | 越界文件 | 验收清单 | 合并状态 | 合并 commit | 报告 |
|---|---|---|---|---|---|---|---|---|
| A · import-processor | `feat/import-processor` | `07fe4d9`（**RW-002 v2 进行中未 push**） | ✅（旧 HEAD） | 无 | 新语料下元数据偏差 + 离线单测 10 失败 → RW-002 v2 | ✅ 已合并（旧） | `6904179` | `docs/reports/import-processor.md` |
| B · query-processor | `feat/query-processor` | `0fb4972`（v1.4 已合并） | ✅ | 无 | 离线 **199**；v1.4 SSE `stage` 已实现并复验；待 v1.5（意图/通用/天气/联网/注入/SSE/测试） | ✅ 已合并 | `449237f` / `7a46ab2` / `21b8b35` | `docs/reports/query-processor.md` |
| C · import-server | `feat/import-server` | `24b32f2`（v1.4 已合并） | ✅ | 无 | 离线 **84**；RW-001 VERIFIED；v1.4 导入页改版/品牌/布局/气泡确认 已复验 | ✅ 已合并 | `5204c56` / `7751bac` / `c0f4568` | `docs/reports/import-server.md` |
| D · query-server | `feat/query-server` | `afa7937`（v1.4 已合并） | ✅ | 无 | 离线 **32**（Node 6）；v1.4 品牌/示例/user 隐藏徽标/admin 保留/气泡确认/前端 stage 消费 已复验；**query_server SSE 转发 stage 缺失**；待 v1.5（联网开关/来源卡片/徽标条件/stage 展示与转发） | ✅ 已合并 | `aafad4f` / `b6f5e7c` / `8f4d058` | `docs/reports/query-server.md` |

## 4. 契约版本与 CR 裁决台账

当前契约版本：**v1.5**（`contracts/`：`data-model.md` `api.md` `ui-spec.md` `CHANGELOG.md`）

| CR / 变更 | 提出人 | 内容摘要 | 裁决 | 影响文件 | 执行 commit / 返工 | 需谁返工 |
|---|---|---|---|---|---|---|
| CR-1 | A | `delete_document` 是否删 `originals/{doc_id}/` | APPROVED：双保险幂等清理；主责在 import_server | `api.md` §2.1、`data-model.md` §5 | `421a094` | 无 |
| CR-001 | C | `originals/` 清理归属 | APPROVED（同 CR-1） | 同上 | `421a094` | 无 |
| CR-2 | A | `effective_date` 未知值 `null` vs `""` | APPROVED：统一 `""` | `api.md` §2.1、`data-model.md` §2.2 | `421a094` | C：RW-001 ✅ VERIFIED |
| CR-002 | C | 重导入是否加二次确认 | REJECTED：仅删除需确认 | `ui-spec.md` §3.4 | `421a094` | 无 |
| CR-003 | C | 上传 0 文件错误文案 | REJECTED：保持 PRD 04 原文 | 无 | — | 无 |
| CR-QS-01 | D | 会话标题截断规则 | APPROVED：>24 字取前 24 + `…` | `data-model.md` §2.5 | `421a094` | 无 |
| CR-QS-02 | D | 检索页文案与 PRD 05 §9 不一致 | APPROVED：以 PRD 05 §9 为准 | `ui-spec.md` §4 | `421a094` | 无 |
| v1.4 | 用户 / Supervisor | 方向 C 品牌统一 + 页面规则 + SSE `stage` + 示例问题易方达 8 只产品 | 已冻结并落地 | `ui-spec.md`、`api.md`、`data-model.md`、`CHANGELOG.md` | `6dc1f59`；B/C/D 实现 `21b8b35`/`c0f4568`/`8f4d058` | 遗留：D 转发 stage（并入 v1.5 D 任务） |
| **v1.5** | 用户 / Supervisor | 外部工具与通用问答：`weather`/`general_qa`/`answer_source`/联网搜索 MCP/天气/注入防护/SSE `web_search`+`weather`/联网胶囊/来源卡片/徽标条件 | **已冻结**（本轮收尾提交） | `data-model.md`（枚举/answer_source/citations）、`api.md`（§1.10、§2.2、§2.2.1、§2.2.2、§3.3、§3.4、§4–§6）、`ui-spec.md`（§4）、`CHANGELOG.md` v1.5、`config/settings.py`、`utils/weather_utils.py`、`utils/web_search_utils.py`、`utils/data/admin_divisions.json`、`scripts/build_admin_divisions.py`、`scripts/preflight.py`、`eval/tool_cases.jsonl`、`eval/run_eval.py`、`.env.example`、`README.md` | 本轮收尾提交 | **B（v1.5-B）**、**D（v1.5-D）** |

返工单：

| 返工单 | 对象 | 内容 | 文件 | 状态 |
|---|---|---|---|---|
| RW-001 | import-server（C） | 新建文档 `effective_date` 初始值 `None` → `""`；详情序列化恒为字符串 | `docs/rework/import-server.md` | ✅ **VERIFIED / 关闭**（`7751bac`，84 passed） |
| RW-002 v2 | import-processor（A） | 新语料（21 份）元数据偏差：`product_name` 3 份、`risk_level` 4 份、产品目录 md 4 键、`effective_date` 8 份（中文数字日期/文档日期优先）；离线单测适配（旧语料硬编码 + Langfuse 配置隔离）；旧 23 份语料的 RW-002 条目作废 | `docs/rework/import-processor.md` | **DOING**（Worker A 进行中，未 push） |

## 5. 任务清单

| # | 任务 | 负责方 | 前置条件 | 执行入口 / 命令 | 完成判据 | 状态 |
|---|---|---|---|---|---|---|
| 1 | B/C/D Phase 2 增量合并 + RW-001 复验 | Supervisor | 分支已 push | `git merge --no-ff` + 离线单测 | 合并 `7a46ab2`/`7751bac`/`b6f5e7c`；RW-001 VERIFIED | DONE |
| 2 | Langfuse 预检与真实 trace | Supervisor | 用户已填 key | `scripts/preflight.py`；B real_langfuse 测试；admin 提问 | verdict OK；真实 trace/外链；C7 关闭 | DONE |
| 3 | `scripts/reset_kb.py` 清库 | Supervisor | 用户确认清空 | `uv run python scripts/reset_kb.py --yes` | 计数正确；users 保留；旧库未动 | DONE |
| 4 | 导入新语料 19 份（留 2 份） | Supervisor | 清库完成 | 上传 API + 轮询 tasks（临时端口 8011） | 19/19 completed；chunks=1252=Milvus | DONE |
| 5 | 契约 v1.4 + 共享层品牌 | Supervisor | — | 编辑 `contracts/`、`web/common/static/*` | CHANGELOG v1.4；登录页品牌易方达 | DONE |
| 6 | eval 25 题重写 + README 更新 | Supervisor | 新 manifest | `eval/questions.jsonl`、`README.md` | 14/3/2/4/1/1；覆盖 8 只产品 + 目录题 | DONE |
| 7 | Worker A 返工 RW-002 v2 | Worker A | `git merge origin/main` | 修 `c_metadata.py` 规则 + 单测适配 + 重导入受影响文档 | 元数据与 manifest v2 一致；离线单测全绿；`RW-002 RESOLVED` | **DOING**（未 push） |
| 8 | Worker B：v1.4 SSE `stage`（v1.4） | Worker B | — | `processor/query_processor` | 事件按契约发出/best-effort；199 passed | DONE（`21b8b35`） |
| 9 | Worker C：导入页改版（v1.4） | Worker C | — | 品牌/布局/自定义确认 | 84 passed | DONE（`c0f4568`） |
| 10 | Worker D：检索页改版（v1.4） | Worker D | — | 品牌/徽标/气泡确认/前端 stage | 32 passed；**stage 转发待 v1.5** | DONE（`8f4d058`） |
| 11 | 契约 v1.5 + 共享层/extensions（天气/联网/preflight/eval） | Supervisor | 用户确认方向 | 见 §4 v1.5 影响文件 | 契约 v1.5 冻结；preflight PASS=30；tool_cases 25 例 | DONE |
| 12 | **Worker B：v1.5** | Worker B | `git merge origin/main`（契约 v1.5 + 共享 utils） | 意图新增 `weather` / `general_qa`（移除 `out_of_scope`）；行为矩阵（开/关联网）；天气工具调用 `utils.weather_utils`；联网 `utils.web_search_utils`（开联网 search_pro，失败降级）；GENERAL 提示词 + 固定提醒；注入防护（系统硬规则/外部内容包裹/输出校验）；`answer_source` + citations `source`/web 字段；SSE `stage` 新增 `weather`/`web_search`；`web_search` 参数；单测与 `eval/tool_cases.jsonl` 联调 | 契约 v1.5 §2.2 全项；离线单测全绿；tool_cases 通过（联网/注入开与关） | TODO |
| 13 | **Worker D：v1.5** | Worker D | `git merge origin/main`；B v1.5 合并后联调 | 输入框左下「联网搜索」胶囊（默认关，请求带 `web_search`）；query_server 请求模型/Schema 接收 `web_search` 并传给工作流；**补齐 SSE `stage` 转发**（含 `web_search`/`weather`）；Message 返回 `answer_source`（旧数据回退）；web/weather 来源卡片（title/url/hostname/provider/snippet）；拒答徽标仅 admin 且 `refusal_type ∈ {investment_advice, return_guarantee, no_evidence}`（天气/通用/网页 null 无红标）；测试更新 | 契约 v1.5 §3.3/§3.4 + `ui-spec.md` §4；离线单测全绿 | TODO |
| 14 | 合并 B/D v1.5、重启 8001/8002 | Supervisor | 12–13 push；用户同意重启旧进程 | `git merge --no-ff`；`scripts/stop_all.ps1`/`start_all.ps1` | 离线全绿（含 A 修复后）；服务以新代码运行 | TODO |
| 15 | 集成验收 A1–D5 + eval（基线 25 题 + tool_cases 25 例） | Supervisor | 14 完成；A RW-002 v2 | `uv run python eval/run_eval.py`；`uv run python eval/run_eval.py --tool-cases eval/tool_cases.jsonl`；`--web-search` 可选 | 24 项验收 + 两套评测通过/达阈值；`eval/report.*`、`eval/tool_report.*` | TODO |
| 16 | Supervisior 复验 RW-002 v2 并重导受影响文档 | Supervisor | Worker A RESOLVED | 复验元数据/单测，重新导入受影响文档 | `VERIFIED`；Mongo/Milvus 一致 | TODO |
| 17 | 最终交付（README、supervisor 最终报告） | Supervisor | 15–16 完成 | `docs/reports/supervisor.md` Phase 2/3 | 交付清单与演示步骤可复现 | TODO |

### 后期优化 backlog（契约 v1.5 之后）

| 项 | 负责方 | 前置/范围 | 说明 |
|---|---|---|---|
| **Neo4j GraphRAG** | S：契约/部署/验收；A：导入建图；B：图检索前置/补充 | 需契约 v1.6 设计、Neo4j 部署与数据同步方案 | 在图谱上做产品-条款-指标关系增强检索；后续再立项，不影响当前验收 |
| **RAGAS 评估优化** | S：维护数据集/报告；A/B：定向优化 | 基于 `eval/questions.jsonl`（RAGAS 基线）与 `eval/tool_cases.jsonl` | 已知检索召回问题（全量语料下 hybrid top30 漏召回费用表 chunk）纳入定向优化；迭代数据集与指标报告 |

## 6. 未解决阻塞与风险

| # | 现象 | 影响 | 负责方 | 解除条件 / 绕过方式 |
|---|---|---|---|---|
| ~~R-1~~ | Langfuse 占位符 | — | 用户 | ✅ 已关闭（真实 trace/外链已产出，C7 关闭） |
| R-2 | RW-002 v2：新语料元数据偏差 | 筛选（权益类/R4、固收类/混合类）与产品名自动聚焦、元数据展示；受影响文档需重导 | Worker A | 按 `docs/rework/import-processor.md` 修复 + supervisor 重导复核；当前离线 10 failed 随其关闭而清零 |
| R-3 | v1.4 遗留：query_server SSE 未转发 `stage`（B 已发出、D 前端已能消费） | 真实链路只显示「正在思考…」直到首个 delta；v1.5 新 stage（web_search/weather）同样需要转发 | D | 并入 v1.5-D 任务补齐 |
| R-3b | 全量语料检索召回问题（例：「易方达货币A的基金代码、管理费和托管费」hybrid top30 不含概要费用表 chunk → judge 判不足 → `no_evidence`） | eval/验收可答题可能误拒（Q01 等费率题） | B（优化） | 提高召回/融合或改写/精排策略；纳入 RAGAS 优化 backlog |
| R-4 | 契约 v1.5 业务实现未落地（B/D） | 天气/通用/联网/注入/answer_source/来源卡片/联网胶囊/徽标条件 未可用 | B / D | 按任务 12–13 完成并 push；合并后复验 |
| R-5 | 8001/8002 仍为用户早前启动的旧进程（旧代码/旧品牌/旧内存态） | 最终验收不可用旧进程 | 用户 / Supervisor | 验收前经用户同意重启两服务 |
| R-6 | 首次检索含 BGE 冷加载（约 7–10s）；冷启动首请求总耗时约 20–30s，热态约 6–8s | 冷启动首请求延迟高于 P95 ≤ 8s 目标 | Supervisor | eval 在服务常驻预热后测量；报告中如实说明口径 |
| R-7 | 离线单测中 Langfuse 已开启，未隔离的离线断言会真的发 trace（A 的 test_service 已暴露） | 离线单测不稳定/产生真实 trace | A（RW-002 v2 要求隔离） | 在测试夹具中关闭/替换 observability |
| R-8 | `OPENAI_API_KEY` 行仍为 `${{QWEN_API_KEY}}`（依赖 shell 环境回退）；MCP Bearer 也依赖 `QWEN_API_KEY` | 未导出该环境变量的终端启动服务会 401 / 联网搜索失败（降级） | 用户 | 在 `.env` 直接填真实 key 或改 `${QWEN_API_KEY}`；当前 shell 正常 |

## 7. 验证与测试状态

| 项 | 结果 | 备注 |
|---|---|---|
| preflight | ✅ `verdict: OK`（`PASS=30 / INFO=4 / BLOCKED=0 / FAIL=0`） | `docs/reports/preflight.json`；含 Langfuse auth_check/trace、Open-Meteo、wttr.in、EnhancedSearch MCP（search_pro）、行政区划映射 |
| Langfuse 真实 trace（B 测试 / 预检 / admin 外链） | ✅ | 预检 trace `17993d2c772ec36876aec1063ea6a0c9`；B 测试 `58ad777c...`；admin 提问 `6ccf0b0c...` trace_url 正确，user `trace_url=null` |
| 离线单测 · v1.4 合并后（当前 main） | **534 passed / 10 failed**（28 deselected） | 10 项均为 A 的 `test_seed_rules.py`(9)/`test_service.py`(1) → RW-002 v2；C/D 品牌断言已修复 |
| 离线单测 · 分模块 | B 199 / C 84 / D 32 passed | v1.4 合并后 |
| v1.4 复验 | ✅ B stage 顺序/兼容；C 导入页上工作台+下全宽/无空粉条/省略+操作列/气泡确认/品牌；D user 隐藏徽标/admin 保留/前端 stage 消费/气泡确认/品牌与示例 | 遗留：D 转发 stage（R-3） |
| v1.5 共享层自测 | ✅ `utils/weather_utils.py`（9+ 场景）；`utils/web_search_utils.py`（search_pro 返回 3 条含 hostname/url/title/snippet）；preflight 新检查全 PASS | 见 supervisor.md v1.5 节 |
| 新语料导入（上一轮） | ✅ 19/19 completed；documents=19、chunks=1252、Milvus=1252 一致；MinIO originals=19、markdown=352（19 md + 333 图） | 留 2 份资料概要未入库 |
| 检索冒烟（新语料） | ⚠️ 出现召回问题（R-3b）；部分问题可答（如目录、基金代码） | 待 B 优化 |
| v1.5 业务测试（B/D） | 待开工 | 完成后跑离线 + `eval/tool_cases.jsonl` |
| 24 项集成验收（A1–D5） | 部分：C7 ✅；其余待重启服务 + v1.5 合并后逐项取证 | — |
| eval（25 题基线 + 25 例 tool_cases） | 待跑 | 命令见 §8 |

## 8. 运行速查

```powershell
# 依赖 / 预检 / 用户 / 清库
uv sync
uv run python scripts/preflight.py
uv run python scripts/seed_users.py
uv run python scripts/reset_kb.py --yes      # 仅清 finance_rag(保留 users)/fin_chunks_v1/finrag-kb
# 启动 / 停止（main 集成固定 8001/8002；Worker C 开发 8101、D 开发 8102）
powershell -ExecutionPolicy Bypass -File scripts\start_all.ps1
powershell -ExecutionPolicy Bypass -File scripts\stop_all.ps1
uv run python scripts/check_health.py
uv run uvicorn web.import_server.main:app --host 127.0.0.1 --port 8001
uv run uvicorn web.query_server.main:app --host 127.0.0.1 --port 8002
# pytest
uv run pytest -m "not integration" -q
uv run pytest tests/processor/import_processor -m "not integration"
uv run pytest tests/processor/query_processor -m "not integration"
uv run pytest tests/web/import_server -m "not integration"
uv run pytest tests/web/query_server -m "not integration"
# Worker A 导入 CLI
uv run python -m processor.import_processor.cli --file <path>
uv run python -m processor.import_processor.cli --delete <doc_id>
uv run python -m processor.import_processor.cli --health
# Worker B CLI
uv run python -m processor.query_processor.cli "问题" [--product-type ...] [--risk-level ...] [--history-file ...] [--stream]
# 评测
uv run python eval/run_eval.py                                   # 基线 25 题（web_search=false）→ eval/report.md/.json
uv run python eval/run_eval.py --web-search                      # 基线题开启联网
uv run python eval/run_eval.py --tool-cases eval/tool_cases.jsonl # v1.5 工具/通用/联网/注入 25 例 → eval/tool_report.md/.json
# 其他维护脚本
uv run python scripts/build_admin_divisions.py                   # 重新生成 utils/data/admin_divisions.json（开源 pca-code 数据）
```

- 演示账号：`admin`（管理员，`http://localhost:8001/`）、`user`（普通用户，`http://localhost:8002/`）；密码见 README / `.env`（勿写入仓库）。
- 浏览器统一用 `localhost`；临时验证可用其他端口 + `RETRIEVAL_BASE_URL` 环境变量覆盖，不提交。
- 导入页手工测试留出文件：`data/seed/易方达消费行业股票A-基金产品资料概要更新-20261130.pdf`、`data/seed/易方达沪深300ETF联接A-基金产品资料概要更新-20261130.pdf`（未入库）。

## 9. 数据状态（方向 C · 易方达单公司）

| 项 | 值 | 备注 |
|---|---|---|
| `data/seed/` 语料 | 21 份 + `manifest.json`（8 只易方达产品 + 产品目录） | 20 PDF + 1 md；旧 23 份已移除（`50fc2c2`） |
| 清库结果（2026-12-21） | Mongo 删除：documents 23、import_tasks 23、chunks 1114、conversations 2、messages 10；Milvus `fin_chunks_v1` drop+重建（1329→0）；MinIO originals 23、markdown 299；**users 2 保留** | 旧 `kb001`/`kb_chunks`/`knowledge-base` 仅只读核验 |
| 已导入文档数（Mongo `documents`） | **19**（全部 `completed`，0 failed）；`import_tasks` 19 `completed` | 留 2 份资料概要未入库 |
| Mongo `chunks` 数 | **1252** | 与 Milvus `chunk_id` 集合完全一致（1252/1252） |
| Milvus `fin_chunks_v1` row_count | **1252** | — |
| MinIO `finrag-kb` | `originals/` 19；`markdown/` 352（19 `normalized.md` + 333 images） | 无缺失 normalized.md |
| chunk 数分布 | 目录 md 6；货币概要 11 / 季报 34 / 招募 216；纯债概要 12 / 季报 26 / 招募 244；增强回报概要 12 / 季报 39；安心回报概要 12 / 季报 42；蓝筹概要 11 / 季报 29 / 招募 215；消费行业季报 24；沪深300ETF联接季报 36；中国互联网50ETF概要 9 / 季报 28 / 招募 246 | — |
| 元数据对照 manifest | 8 份一致；11 份偏差（RW-002 v2 待 A 修复后重导） | 见 `docs/rework/import-processor.md` |
| 会话/消息 | 测试/验收期间产生的会话与消息保留在 `finance_rag`（仅本项目库） | 需要时可再跑 `reset_kb.py` |

## 10. 已知注意事项与踩坑记录

- **品牌规范（v1.4）**：界面/标题/空态不再出现 `FinRAG CS / FinRAG / FR`；仓库名与 PRD 代号不变。
- **工作树 `.env` 与 main 同步**：Langfuse 真实值 + v1.5 新增 6 键（MCP/WEATHER/WEB_SEARCH）已同步主仓库与 4 工作树 `.env`（不提交、不打印）。
- **Langfuse SDK 5.3.0**：`trace_id = observation.trace_id`（`.id` 是 span id）；`end()+flush()`；缺 key/异常时 `trace_id=None`。真实配置后离线单测需隔离（见 RW-002 v2）。
- **`.env` 中 `OPENAI_API_KEY=${{QWEN_API_KEY}}`** 不展开，`settings` 回退进程环境 `QWEN_API_KEY`；EnhancedSearch MCP Bearer 也取 `QWEN_API_KEY`（无该环境变量的终端会 401 / 联网失败降级）。
- **天气工具**：Open-Meteo 地理编码对中文“带市后缀”城市名返回空 → 必须先 `strip_city_suffix`（深圳市→深圳）；部分城市（如长春）Open-Meteo 结果不匹配省份 → 自动降级 wttr.in（城市级，约 3 天）；重名区县（朝阳区→北京市/长春市；南山区→深圳市/鹤岗市）无城市时反问；「未来三天」=明天、后天、大后天；「十天后/未来七天/周X」走范围说明。
- **行政区划数据**：`utils/data/admin_divisions.json` 由 `scripts/build_admin_divisions.py` 从开源 pca-code（modood/Administrative-divisions-of-China）生成；改数据请重跑脚本。
- **联网搜索**：MCP 端点为无状态 JSON-RPC（`tools/call` → `search_pro`），响应 `result.content[0].text` 是 JSON 字符串（`pages[]` 含 title/url/snippet/hostname）；`WEB_SEARCH_CATEGORY` 空=综合，可选 `finance`；失败/超时由 B 降级。
- **Milvus**：写入后需 flush；清库/重建 collection 后运行中旧进程需重启。
- **端口**：8001/8002 为用户早前旧进程（未随意 kill）；验证用 8011/8022 + `RETRIEVAL_BASE_URL` 覆盖；最终验收前需重启。
- **pytest**：`--import-mode=importlib` 已在 `pyproject.toml`；不要覆盖。注意同名 `test_integration.py`。
- **导入耗时**：MinerU 云端单份 25–75s（招募说明书 105–135s）；单请求多文件后台顺序执行，逐批上传（≤10）并轮询等待。
- **两张留出文件**：`易方达消费行业股票A-…资料概要…pdf` 与 `易方达沪深300ETF联接A-…资料概要…pdf` 不入库，供导入页手工测试；这两个产品目前仅靠季报回答。
- **SSE `stage`**：契约 v1.5 取值 `retrieving/reranking/generating/web_search/weather`；`query_server` 必须转发（v1.5-D 补齐）；客户端忽略未知 stage/event。
