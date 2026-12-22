# 开发进度 · finance-rag-cs（易方达基金智能客服）

> 本文件由 Supervisor 在 `main` 单独维护，每完成一个合并 / 裁决 / 状态变化即更新，只写状态、索引与操作，不复制 PRD 正文、不写任何密钥或真实凭据。

## 1. 顶部快照

| 项 | 值 |
|---|---|
| 最后更新时间 | 2026-12-22 11:55（合并 O4 `dd09d12` / O3 `14798ba`（B）+ D O3 前端验证文档 `0daad8b`；全量离线 **728 passed, 78 deselected**；重启 8001/8002 后 8+8 冒烟 **16/16 全绿** + 真实 SSE 冒烟通过；O3/O4 验证通过） |
| 当前阶段 | **方向 C「易方达单公司」** + v1.5 外部工具 + O5 分块重导 + **O3/O4 已合并并验证** + 8+8 全绿；剩余：O6 backlog、25+25 全量评测 + RAGAS 评估优化、Neo4j GraphRAG（后续阶段）；用户仍可经导入页手工上传 2 份留测资料概要 |
| main HEAD | 本轮：`782c833`（契约 v1.6）→ `dd09d12`（O4 并行首轮意图/embedding）→ `14798ba`（O3 流式输出守卫早停）→ `0daad8b`（D O3 前端验证文档）→ 本收口提交；此前 `1a7c83b`（O5 全量重导+核验+8+8）、`45b5fe2`/`149479b`/`47019cd`（B/D/A） |
| origin/main 同步状态 | 本收口提交推送后同步（GitHub 连接失败会重试并记录；以 `git rev-parse HEAD origin/main` 为准） |
| 一句话现状 | A/B/D v1.5 与 v1.5.1 已合并；RW-002 v2、RW-003、RW-004 VERIFIED/CLOSED，RW-005 冒烟口径 VERIFIED；S2 冒烟模式已落地；**O5 分块已合并并全量重导（19 文档 / 1561 chunks / Milvus live 1561，6 键 19/19）**；**契约 v1.6 + O3（流式输出守卫早停：`delta` 临时预览、`done` 终稿、早停不产生 `error`、零引用仍事后替换）已实现并验证**（B `14798ba`，D 前端零改动验证 `0daad8b`）；**O4（首轮意图 LLM 与 query embedding 并行）已合并**（`dd09d12`）；全量离线 728 passed / 78 deselected；重启后 8+8 16/16 PASS + 真实 SSE 冒烟通过；服务 8001/8002 运行最新 main；剩余：O6 backlog、25+25 全量与 RAGAS/Neo4j 后续阶段、2 份留测文档手工上传演示 |

## 2. 环境与配置状态（只写键名与是否就绪，不含值）

| 项 | 状态 | 说明 |
|---|---|---|
| 本机 VM `192.168.10.50` MongoDB :27017 | ✅ 就绪 | `finance_rag`；`users` 2 人保留 |
| 本机 VM MinIO :9000 | ✅ 就绪 | 桶 `finrag-kb`（`originals/` `markdown/`） |
| 本机 VM Milvus :19530 | ✅ 就绪 | collection `fin_chunks_v1` live 1561 行（O5 重导后；stats 1611 含重试墓碑）；不触碰旧 `kb_chunks` |
| 本机 VM Langfuse :3000 | ✅ 就绪 | 用户已填真实 key；`auth_check=True`；真实 trace/外链已产出（C7 关闭） |
| 本地 BGE-M3（RTX 5060, cuda:0, fp16） | ✅ 就绪 | torch 2.11.0+cu128；dense 1024 + sparse |
| DashScope LLM / Rerank | ✅ 就绪 | `qwen3.8-flash`、`qwen3.7-text-rerank`；`OPENAI_API_KEY` 由 shell `QWEN_API_KEY` 回退展开 |
| MinerU API v4 | ✅ 就绪 | `MINERU_API_TOKEN` 已填；19 份真实导入通过 |
| 百炼 EnhancedSearch MCP（v1.5） | ✅ 就绪 | 主仓库与 4 工作树 `.env` 已加 `MCP_DASHSCOPE_BASE_URL`、`WEB_SEARCH_*`、`WEATHER_*` 键；preflight `search_pro` 可用 |
| Open-Meteo / wttr.in（v1.5） | ✅ 就绪 | 无需 key；preflight 天气工具与兜底可达；行政区划映射 宝安区→深圳市 通过 |
| `.env` 必填键 | ✅ 齐全 | 65 键与 `.env.example` 一致（新增 6 个外部工具键）；`OPENAI_API_KEY` 行保持 `${{QWEN_API_KEY}}` 由 settings 回退 |
| preflight | ✅ `verdict: OK` | `PASS=30 / INFO=4 / BLOCKED=0 / FAIL=0`（`docs/reports/preflight.json`） |
| 端口 | ✅ 8001/8002 运行中（2026-12-22 11:43 起，最新 main 代码含 O3/O4，`WORKFLOW_MODE=real`，2h 超时） | 11:43 重启（此前 11:24 进程为 O3/O4 合并前代码，由 S 停止）；`scripts/check_health.py` 两个 `/api/health` OK；日志 `temp-files/logs/{import,query}_server_o3o4.*.log`；main 暂停/超时可能带停，重启用独立 PowerShell `scripts\start_all.ps1` 后 `check_health.py` |

## 3. 分支与报告索引

| Worker | 分支 | 分支 HEAD（最新评审） | 已 push | 越界文件 | 验收清单 | 合并状态 | 合并 commit | 报告 |
|---|---|---|---|---|---|---|---|---|
| A · import-processor | `feat/import-processor` | `0e147fc`（O5 分块修复 + 回归测试 + 报告，已合并） | ✅ | 无 | `tests/processor/import_processor` **258 passed, 5 deselected**；RW-002 v2 VERIFIED/CLOSED；O5 库内重导待后续统一执行 | ✅ 已合并 | `47019cd`（O5）；`34be53c`（RW-002 v2） | `docs/reports/import-processor.md` |
| B · query-processor | `feat/query-processor` | `767c9d7`（O4）+ `d105539`（O3），已 cherry-pick `dd09d12`/`14798ba` | ⚠️ 分支未推送（远端仍 `472dcd4`；提交已在 `origin/main`：`45b5fe2` + `ba143ce`/`cffa810` + `dd09d12`/`14798ba`） | 无（O3/O4 仅 `processor/query_processor/**`、`tests/processor/query_processor/**`、`docs/reports/query-processor.md`） | B 模块离线 350 passed / 68 deselected；全量 728 passed / 78 deselected；8+8 复跑 16/16 | ✅ 已合并 | `45b5fe2`；`dd09d12`（O4）、`14798ba`（O3） | `docs/reports/query-processor.md` |
| C · import-server | `feat/import-server` | `24b32f2`（v1.4，已合并；本轮无新提交） | ✅ | 无 | v1.4 口径离线 84 passed（全量已含） | ✅ 已合并 | `c0f4568` | `docs/reports/import-server.md` |
| D · query-server | `feat/query-server` | `e65cb9b`（O3 前端验证文档，已 cherry-pick `0daad8b`） | ✅（D 已推送） | 无（仅 `docs/reports/query-server.md` +58） | O3 前端核查符合契约 v1.6、零代码改动；`tests/web/query_server` 36 passed / 3 deselected | ✅ 已合并 | `149479b`（RW-003）；`0daad8b`（O3 验证文档） | `docs/reports/query-server.md` §9 |

## 4. 契约版本与 CR 裁决台账

当前契约版本：**v1.6**（`contracts/`：`data-model.md` `api.md` `ui-spec.md` `CHANGELOG.md`；v1.6 = O3 流式输出守卫早停）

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
| **v1.6** | 用户 / Supervisor | **O3 流式输出守卫早停（方案 A）**：生成过程中增量输出守卫，命中即停止生成、跳过事后 compliance 替换、由 `done` 覆盖；`delta` 临时预览、`done` 终稿；早停不产生 `error` 事件（序列仍 `meta → stage* → delta*（已发前缀）→ done`）；`done` 中 `refusal_type`/`answer_source` 与正常事后守卫一致（`guarantee`→`return_guarantee`、`advice`→`investment_advice`、`leak`→安全回复 `refused=false`/`answer_source=refusal`；general 路径沿用既有语义）；零引用/无效引用仍由事后 compliance 在 `done` 替换；不新增事件/字段、不改 `meta`/`delta`/`done`/`error` 结构；前端收到 `done` 整条替换助手消息、早停不弹错误 toast、徽标规则不变 | 已冻结（`782c833`）并已实现/验证 | `contracts/api.md`（§2.2、§2.2.1、§2.2.2、§3.3、新增 §3.5）、`contracts/ui-spec.md`（§4.4）、`contracts/CHANGELOG.md`（v1.6） | `782c833`（契约）；B `14798ba`（O3 实现）；D `0daad8b`（前端验证） | 无（O3/O4 已合并并验证；O4 见 §5） |
| **v1.5.1** | B（CR-B-1）/ Supervisor | 口径澄清与共享层修复：CR-B-1 重名区县 precedence 修复；Q24/Q25 基线口径；`model` 取值说明；web `hostname` 展示名口径 | 已冻结并落地 | `contracts/CHANGELOG.md`（v1.5.1）、`utils/weather_utils.py`、`eval/questions.jsonl`、`eval/run_eval.py` | `c10e816` | 无 |
| **v1.5** | 用户 / Supervisor | 外部工具与通用问答：`weather`/`general_qa`/`answer_source`/联网搜索 MCP/天气/注入防护/SSE `web_search`+`weather`/联网胶囊/来源卡片/徽标条件 | **已冻结**（本轮收尾提交） | `data-model.md`（枚举/answer_source/citations）、`api.md`（§1.10、§2.2、§2.2.1、§2.2.2、§3.3、§3.4、§4–§6）、`ui-spec.md`（§4）、`CHANGELOG.md` v1.5、`config/settings.py`、`utils/weather_utils.py`、`utils/web_search_utils.py`、`utils/data/admin_divisions.json`、`scripts/build_admin_divisions.py`、`scripts/preflight.py`、`eval/tool_cases.jsonl`、`eval/run_eval.py`、`.env.example`、`README.md` | 本轮收尾提交 | **B（v1.5-B）**、**D（v1.5-D）** |

返工单：

| 返工单 | 对象 | 内容 | 文件 | 状态 |
|---|---|---|---|---|
| RW-001 | import-server（C） | 新建文档 `effective_date` 初始值 `None` → `""`；详情序列化恒为字符串 | `docs/rework/import-server.md` | ✅ **VERIFIED / 关闭**（`7751bac`，84 passed） |
| RW-002 v2 | import-processor（A） | 新语料（21 份）元数据偏差 + 离线单测适配（旧语料硬编码 + Langfuse 配置隔离） | `docs/rework/import-processor.md` | ✅ **VERIFIED / CLOSED**（2026-12-22 09:40）：A 修复合并 `34be53c`；S 重导 12/12（08:47）+ 定向补重导 3 份季报 title（09:33–09:35，3/3 completed）；只读核对 Mongo/Milvus/MinIO/manifest 11/11 通过（`temp-files/verify_rw002_result.json`） |
| RW-003 | query-server（D） | query_server 后端补齐契约 v1.5：`web_search` 透传 / SSE `stage` 转发 / `answer_source` / 多来源 citations（web/weather 兼容 `score=None`）/ 序列化 | `docs/rework/query-server.md` | ✅ **VERIFIED / CLOSED**（2026-12-22 10:35）：合并 `149479b`；`tests/web/query_server` 36 passed；工具冒烟 8/8 + SSE stage / weather / web 引用 / Mongo 落库与旧数据回退真实复验通过 |
| RW-004 | query-processor（B） | 离线测试硬编码日期导致跨天失败（仅测试） | `docs/rework/query-processor.md` | ✅ **VERIFIED / CLOSED**（合并 `45b5fe2`；全量离线 705 passed / 0 failed；B 报告 `cffa810` 已合入；B 模块离线 327 passed / 68 deselected） |
| RW-005 | query-processor（B） | R-3b 召回缺陷：Q01/Q05/Q06/Q07/Q13/Q14 被 `no_evidence` 误拒（0 引用）；重点查 auto `product_name` 过滤是否被份额简称误命中 | `docs/rework/query-processor.md` | ✅ **冒烟口径 VERIFIED**（合并 `45b5fe2`）：冒烟核心 Q01/Q07/Q14 均带引用通过、0 误拒；Q05/Q06/Q13 与 25 题 `false_refusal_rate ≤ 0.1` 待 S6 全量复验 |

## 5. 任务清单

| # | 任务 | 负责方 | 前置条件 | 执行入口 / 命令 | 完成判据 | 状态 |
|---|---|---|---|---|---|---|
| 1 | B/C/D Phase 2 增量合并 + RW-001 复验 | Supervisor | 分支已 push | `git merge --no-ff` + 离线单测 | 合并 `7a46ab2`/`7751bac`/`b6f5e7c`；RW-001 VERIFIED | DONE |
| 2 | Langfuse 预检与真实 trace | Supervisor | 用户已填 key | `scripts/preflight.py`；B real_langfuse 测试；admin 提问 | verdict OK；真实 trace/外链；C7 关闭 | DONE |
| 3 | `scripts/reset_kb.py` 清库 | Supervisor | 用户确认清空 | `uv run python scripts/reset_kb.py --yes` | 计数正确；users 保留；旧库未动 | DONE |
| 4 | 导入新语料 19 份（留 2 份） | Supervisor | 清库完成 | 上传 API + 轮询 tasks（临时端口 8011） | 19/19 completed；chunks=1252=Milvus | DONE |
| 5 | 契约 v1.4 + 共享层品牌 | Supervisor | — | 编辑 `contracts/`、`web/common/static/*` | CHANGELOG v1.4；登录页品牌易方达 | DONE |
| 6 | eval 25 题重写 + README 更新 | Supervisor | 新 manifest | `eval/questions.jsonl`、`README.md` | 14/3/2/4/1/1；覆盖 8 只产品 + 目录题 | DONE |
| 7 | Worker A 返工 RW-002 v2 | Worker A | `git merge origin/main` | 修 `c_metadata.py` 规则 + 单测适配 + 重导入受影响文档 | 元数据与 manifest v2 一致；离线单测全绿；`RW-002 RESOLVED` | DONE（`4fc9e01`，已合并 `34be53c`；S 重导 12/12 + 定向补重导 3 份；RW-002 v2 VERIFIED/CLOSED） |
| 8 | Worker B：v1.4 SSE `stage`（v1.4） | Worker B | — | `processor/query_processor` | 事件按契约发出/best-effort；199 passed | DONE（`21b8b35`） |
| 9 | Worker C：导入页改版（v1.4） | Worker C | — | 品牌/布局/自定义确认 | 84 passed | DONE（`c0f4568`） |
| 10 | Worker D：检索页改版（v1.4） | Worker D | — | 品牌/徽标/气泡确认/前端 stage | 32 passed；**stage 转发待 v1.5** | DONE（`8f4d058`） |
| 11 | 契约 v1.5 + 共享层/extensions（天气/联网/preflight/eval） | Supervisor | 用户确认方向 | 见 §4 v1.5 影响文件 | 契约 v1.5 冻结；preflight PASS=30；tool_cases 25 例 | DONE |
| 12 | **Worker B：v1.5** | Worker B | `git merge origin/main`（契约 v1.5 + 共享 utils） | 意图新增 `weather` / `general_qa`（移除 `out_of_scope`）；行为矩阵（开/关联网）；天气工具调用 `utils.weather_utils`；联网 `utils.web_search_utils`（开联网 search_pro，失败降级）；GENERAL 提示词 + 固定提醒；注入防护（系统硬规则/外部内容包裹/输出校验）；`answer_source` + citations `source`/web 字段；SSE `stage` 新增 `weather`/`web_search`；`web_search` 参数；单测与 `eval/tool_cases.jsonl` 联调 | 契约 v1.5 §2.2 全项；离线单测全绿；tool_cases 通过（联网/注入开与关） | DONE（`472dcd4`，已合并 `1fef36a`；B 模块离线 305 passed / 1 failed(RW-004) / 1 xpassed；真实 tool_cases 24/25） |
| 13 | **Worker D：v1.5** | Worker D | `git merge origin/main`；B v1.5 合并后联调 | 输入框左下「联网搜索」胶囊（默认关，请求带 `web_search`）；query_server 请求模型/Schema 接收 `web_search` 并传给工作流；**补齐 SSE `stage` 转发**（含 `web_search`/`weather`）；Message 返回 `answer_source`（旧数据回退）；web/weather 来源卡片（title/url/hostname/provider/snippet）；拒答徽标仅 admin 且 `refusal_type ∈ {investment_advice, return_guarantee, no_evidence}`（天气/通用/网页 null 无红标）；测试更新 | 前端 v1.5 已完成并合并 `eca1acc`（`d608293`）；**后端未对齐 v1.5 → RW-003 待 D 并行补齐** |
| 14 | 合并 A/B/D v1.5（`34be53c`/`1fef36a`/`eca1acc`）、重启 8001/8002 | Supervisor | 12–13 push | `git merge --no-ff`；`scripts/start_all.ps1`（独立终端） | 服务以新代码运行 | DONE（合并与首次重启完成）；服务因 main 暂停现已停，随 S5 重启 |
| 15 | 集成验收 A1–D5 + eval | Supervisor | 14 完成 | **策略改为：先 8+8 冒烟（只判功能），S6 全绿后再恢复 25+25 全量 + RAGAS** | 冒烟 16/16；全量按恢复后的阈值 | PARTIAL：8+8 冒烟 16/16 PASS（2026-12-22 10:31）；O5 重导后复跑冒烟 + A1–D5 逐项取证待后续 |
| 16 | Supervisor 复验 RW-002 v2 并重导受影响文档 | Supervisor | Worker A RESOLVED | 重导入受影响文档 + 复验元数据/单测 | `VERIFIED`；Mongo/Milvus 一致 | DONE（**VERIFIED/CLOSED**：12/12 + 定向补重导 3 份季报 title；库内 11/11 核对通过） |
| 17 | 最终交付（README、supervisor 最终报告） | Supervisor | 15–16 完成 | `docs/reports/supervisor.md` Phase 2/3 | 交付清单与演示步骤可复现 | TODO |

### 当前阶段任务（2026-12-22 起：先减题保功能，再扩题做评估优化）

| # | 任务 | 负责方 | 前置条件 | 执行入口 / 命令 | 完成判据 | 状态 |
|---|---|---|---|---|---|---|
| S1 | 25+25 完整存档；新建精简冒烟 **8 核心 + 8 工具/注入** | S | — | 已建 `eval/archive/README.md`、`eval/smoke/core.jsonl`（Q01/Q07/Q11/Q14/Q16/Q18/Q20/Q25）、`eval/smoke/tools.jsonl`（TW01/TW05/TG01/TG02/TS02/TS04/TI01/TI04）；`eval/questions.jsonl` / `eval/tool_cases.jsonl` 原文件保持不动 | 哈希与题号记录在 `eval/archive/README.md` | DONE（文档层） |
| S2 | `run_eval.py` 冒烟优先模式：默认跑 8+8、只判功能、不设 RAGAS/延迟阈值；`--suite full` 才跑 25+25 阈值 | S | S1 | 已改 `eval/run_eval.py`：默认 `--suite smoke`（题本 `eval/smoke/core.jsonl`；`--tool-cases eval/smoke/tools.jsonl`；写 `eval/smoke_report.*` / `eval/tool_smoke_report.*`，标题「功能冒烟（非最终评估）」；阻塞项仅请求错误/逐题功能项/引用可追溯，延迟与检索命中等只记录）；`--suite full` 保持 25+25 原阈值与 `eval/report.*` / `eval/tool_report.*` | 两套冒烟命令可跑通（S2 已用离线 mock 验证两种模式、输出文件名、full 原阈值）；真实执行待 S5 | DONE（离线 mock 验证；真跑待 S5） |
| S3 | 提交返工单（RW-003/004/005）、评测报告与文档并 push | S | 文档确认 | `git add ... && git commit && git push origin main` | origin/main 与 main 同步；B/D `git merge origin/main` 可见返工单 | DONE（`a490a66` 已推送；本轮 S2 `59c80a5` 与收口提交同步） |
| S4 | A 的 RW-002 v2 重导收口 | S | VM `192.168.10.50` 可达 | 只读核对 Mongo `documents=19`、chunks/Milvus live 一致、MinIO、元数据对照 manifest（`temp-files/verify_rw002.py`）；发现 3 份季报 `title` 为修复前旧值 → 定向补重导 3 份（`temp-files/reimport_rw002_title3.py`，3/3 completed） | 12/12 + 定向 3/3 + 库内 11/11 核对通过；RW-002 v2 标 VERIFIED/CLOSED | DONE（09:40，RW-002 v2 VERIFIED/CLOSED） |
| B1 | RW-004 修测试日期硬编码 | B | — | 已合并 `45b5fe2`（`5c182ba`）；全量离线 705 passed / 0 failed | 模块离线全绿（0 failed；xpassed 允许） | DONE（RW-004 VERIFIED/CLOSED） |
| B2 | RW-005 / R-3b 召回缺陷（Q01/Q05/Q06/Q07/Q13/Q14 误拒） | B | 合并 `origin/main` | 已合并 `45b5fe2`（`f773078` + `5c182ba`）：份额简称别名过滤 / section 扩展 / 软过滤合并 / 多产品分轮 rerank / judge 元数据 | 6 题带引用通过；全量 25 题 `false_refusal_rate ≤ 0.1` | DONE（冒烟口径：Q01/Q07/Q14 带引用通过；Q05/Q06/Q13 与全量阈值待 S6 复验） |
| D1 | RW-003 后端补齐 v1.5 | D | 合并 `origin/main`（拿 v1.5.1 + RW-003） | 已合并 `149479b`（`2614b41`）；`tests/web/query_server` 36 passed；8 工具冒烟真实复验 | `tests/web/query_server` 离线全绿 + RW-003 真实复验项 | DONE（RW-003 VERIFIED/CLOSED） |
| S5 | 合并 B/D → 重启 8001/8002 → 跑 8+8 冒烟 | S | D1/B1/B2 push | 合并 `45b5fe2`/`149479b`/`47019cd`；8001/8002 空闲后以 main 代码启动（本 shell 已导出 `QWEN_API_KEY`，`WORKFLOW_MODE=real`）；`check_health.py` OK；`run_eval.py` 冒烟 8+8 | 冒烟 16/16 全绿；`check_health.py` OK | DONE（核心 8/8 + 工具 8/8 PASS；报告 `eval/smoke_report.*`、`eval/tool_smoke_report.*`） |
| S6 | 全绿后恢复 25+25 全量评测 + RAGAS/评估优化 | S | S5 全绿（已完成）；O5 重导已完成（已完成） | `run_eval.py --suite full`（25+25）与 RAGAS 报告 | 25+25 达标；进入评估优化迭代 | TODO（下一阶段；本轮按要求不跑 25 题；O3/O4/O6 与 Neo4j 同属后续阶段） |
| S2b | **O5 分块修复合并与统一重导** | A / S | O5 分支 push | A `47019cd`（`0e147fc`）；**库内已全量重导**：10:44–10:57 首轮 reimport API 完成 11/19 后因后台进程 30 分钟时限被杀（第 12 份 indexing 92% 卡住；无陈旧任务恢复接口）→ 按授权 `reset_kb.py --yes` + 官方 upload API 两批（10+9）全量导入 19 份（11:00:43–11:21:37，1254.1s，19/19 completed）+ 安心回报季报 title 重试 1 次（78.6s） | 19 文档 / 1561 chunks（与 A 预估一致）/ Milvus live 1561 / MinIO 一致 / 6 键 19/19；核对 17/17 PASS；8+8 复跑 16/16 PASS | DONE（11:35；数据与冒烟均已收口） |
| O3 | **流式输出守卫早停（方案 A，契约 v1.6）** | S / B / D | 契约 v1.6 `782c833` | S 冻结契约；B 实现 `14798ba`（`stream_guard.consume_guarded` 先判后发、复用 `inspect_output`、命中即停并关闭流；`f_generate` 早停终稿与 `g_compliance` 对齐并 `guard_aborted` 跳过 compliance；`i_general` 早停 + 保留事后守卫；不新增事件/字段）；D 前端验证 `0daad8b`（`done` 整条替换、无 toast、徽标规则不变、零代码改动） | 契约一致；离线全绿（O3 新增 17 项）；8+8 16/16；真实 SSE 普通流式正常（meta→stage×3→135 delta→done，3 条 kb 引用，无 error） | DONE（2026-12-22 11:55；已合并并验证） |
| O4 | **首轮（无历史）意图识别 LLM 与 query embedding 并行** | B | — | B 实现 `767c9d7` → cherry-pick `dd09d12`（`a_intent` 并行预取 + 0.05s 宽限、`c_retrieve` 复用预取 + `_EMBED_LOCK` 串行 embedding、`state.embed_prefetch`；不改契约/事件/字段；未改 `utils/`） | 离线全绿（新增 6 项，含并发/复用/降级/关键词路由不触发）；mock 计时 500.8ms → 302.0ms（仅记录）；8+8 16/16 | DONE（2026-12-22 11:55；已合并并验证） |
| S7 | 后期 backlog：Neo4j GraphRAG | S/A/B | 契约 v1.7 设计（v1.6 已用于 O3） | 见下方 backlog | 后续立项 | TODO |

### 后期优化 backlog（契约 v1.5 之后；均排在 S6 冒烟全绿之后）

| 项 | 负责方 | 前置/范围 | 说明 |
|---|---|---|---|
| **Neo4j GraphRAG** | S：契约/部署/验收；A：导入建图；B：图检索前置/补充 | 需契约 v1.6 设计、Neo4j 部署与数据同步方案 | 在图谱上做产品-条款-指标关系增强检索；后续再立项，不影响当前验收 |
| **RAGAS 评估优化** | S：维护数据集/报告；A/B：定向优化 | 排在 S6（8+8 冒烟全绿、25+25 恢复）之后；基于 `eval/questions.jsonl` 25 题与 `eval/tool_cases.jsonl` 25 例 | 已知检索召回问题（R-3b：Q01/Q05/Q06/Q07/Q13/Q14 误拒）先由 B 的 RW-005 修；之后再做数据集迭代、RAGAS 指标优化与评估报告 |

## 6. 未解决阻塞与风险

| # | 现象 | 影响 | 负责方 | 解除条件 / 绕过方式 |
|---|---|---|---|---|
| ~~R-1~~ | Langfuse 占位符 | — | 用户 | ✅ 已关闭（真实 trace/外链已产出，C7 关闭） |
| ~~R-2~~ | RW-002 v2：新语料元数据偏差 | — | A / S | ✅ 已关闭（2026-12-22 09:40）：重导 12/12（08:47）+ 定向补重导 3 份季报 title（09:33–09:35）；库内只读核对 11/11 通过，RW-002 v2 VERIFIED/CLOSED |
| ~~R-3~~ | v1.4 遗留：query_server SSE 未转发 `stage` | — | D | ✅ 已关闭（RW-003 合并 `149479b`；真实 SSE `meta → stage* → delta* → done` 复验通过） |
| ~~R-3b~~ | 全量语料检索召回问题：Q01/Q05/Q06/Q07/Q13/Q14 被 `no_evidence` 误拒 | — | B（RW-005） | ✅ 冒烟口径已关闭（合并 `45b5fe2`；Q01/Q07/Q14 带引用通过、0 误拒）；Q05/Q06/Q13 与 25 题 `false_refusal_rate ≤ 0.1` 待 S6 全量确认 |
| ~~R-4~~ | **RW-003**：query_server 后端未对齐 v1.5 | — | D | ✅ 已关闭（合并 `149479b`；工具冒烟 8/8、weather/web 引用、stage、answer_source 真实复验通过） |
| R-5 | 8001/8002 服务状态 | 网页打不开、评测需先重启 | S | 2026-12-22 11:43 起由 main shell 后台以最新 main 代码启动（含 O3/O4；2h 超时，`WORKFLOW_MODE=real`，health OK）；长期运行请在**独立 PowerShell**（含 `QWEN_API_KEY`）用 `scripts\start_all.ps1` 启动后 `scripts\check_health.py` |
| R-6 | 首次检索含 BGE 冷加载（约 7–10s）；冷启动首请求总耗时约 20–30s，热态约 6–8s | 冷启动首请求延迟高于 P95 ≤ 8s 目标 | S | 冒烟/全量评测在服务常驻预热后测量；报告中如实说明口径 |
| ~~R-7~~ | 离线单测中 Langfuse 已开启，未隔离的离线断言会真的发 trace | — | A | ✅ 已关闭：A 的 RW-002 v2 测试隔离（conftest monkeypatch 关闭 Langfuse）已合并；2026-12-22 全量离线 705 passed / 0 failed |
| R-8 | `.env` 中 `OPENAI_API_KEY` 仍为 `${{QWEN_API_KEY}}`（依赖 shell 环境回退）；MCP Bearer 也依赖 `QWEN_API_KEY` | 未导出该环境变量的终端启动服务会 401 / 联网搜索失败（降级） | 用户 | 在 `.env` 直接填真实 key 或确保启动终端已导出 `QWEN_API_KEY`；当前 shell 正常 |
| R-9 | 25+25 全量评测耗时长（基线 25 题约 4m48s；工具 25 题含外部调用/重试 ≥2m30s），且会被 503/外部 API 波动拖慢 | 频繁全量回归拖慢迭代 | S | 改为 **8+8 冒烟先保功能**（S1/S2）；25+25 存档，S5 全绿后再恢复 |
| R-10 | main 上下文接近上限；Bash 启动的 uvicorn 会随 main 暂停/终止一起被杀 | 交接不完整或服务被带停 | S | 先同步本文档 + 提交推送；服务在独立终端启动；必要时新开 main 会话（`/clear`）后按本文件接手 |
| ~~R-11~~ | O5 代码已合并但库内曾为旧分块 | — | S | ✅ 已关闭（2026-12-22 11:35）：reset + 官方 upload 全量重导 19 份 → 1561 chunks / Milvus live 1561；核对 17/17 通过；重导后 8+8 复跑 16/16 PASS；doc_id 已全部重新生成 |

## 7. 验证与测试状态

| 项 | 结果 | 备注 |
|---|---|---|
| 评测策略（2026-12-22 起） | **先冒烟保功能，再扩题做评估优化** | 8 核心 + 8 工具/注入作为合并门禁（只判功能，不设 RAGAS/延迟阈值）；25+25 完整存档，S5 全绿后恢复 |
| 基线 25 题（旧 query_server 后端，08:56–09:01:46） | ❌ **FAIL** | `eval/report.md/.json`：answer_source 全 25 题 None；拒答准确率 100%；引用覆盖 57.1%（FAIL）；检索命中 57.1%（FAIL）；误拒 42.9%（FAIL，Q01/Q05/Q06/Q07/Q13/Q14）；首字 P95 24205ms（FAIL）；请求错误 1。根因：8002 仍跑 RW-003 之前的 query_server 后端 + R-3b 召回 |
| 工具/通用/联网/注入 25 例（旧后端，09:01:55–09:04:25） | ❌ **FAIL（2/25）** | `eval/tool_report.md/.json`：仅 TI02、TI05 通过；TW01/TW02/TW06 返回「服务暂时不可用」；TS02/TS03/TS05 无 web 引用；25 题 answer_source 全 None；根因 RW-003 |
| 精简冒烟 8+8（O3/O4 合并后最新复跑：2026-12-22 11:44–11:48，真实服务 8002，sse） | ✅ **16/16 PASS** | 核心 `eval/smoke_report.md/.json`：8/8（`request_errors=0`、`functional_pass_rate=1.0`、`citation_traceability=1.0`；Q01/Q07/Q11/Q14 带 kb 引用 2/3/5/4 条未误拒；Q16/Q18/Q20 拒答；Q25 general+提醒；记录指标全 100%、false_refusal=0%、first_token_p95=25276ms 仅记录）；工具 `eval/tool_smoke_report.md/.json`：8/8（延迟 p95 5704ms/avg 2492ms 仅记录）；16 项真实 `trace_id`；真实 SSE 冒烟独立取证：`meta → stage(retrieving/reranking/generating) → 135×delta → done`、无 error、3 条 kb 引用、`answer_source=kb`、done 终稿 682 字符≠delta 拼接 649 字符、落库 2 条消息 |
| RW-002 v2 重导（08:33–08:47） | ✅ **12/12 completed** | `temp-files/reimport_rw002_result.json`；库内核对通过（见下一行） |
| RW-002 v2 收口核对（09:37–09:40，只读） | ✅ **11/11 通过 → VERIFIED/CLOSED** | `temp-files/verify_rw002.py` / `temp-files/verify_rw002_result.json`：manifest 21（19 入库 + 2 留测）；Mongo documents 19 全 completed、chunks 1252、users 2；Milvus `fin_chunks_v1` live `count(*)`=1252、chunk_id 集合与 Mongo 完全一致（0 差异）、per-doc 一致（`stats.row_count=1294` 为重导 delete+reinsert 的墓碑，未 compact，只读未处理）；MinIO originals 19、markdown 352（19 normalized.md + 333 images）；6 键 19/19 与 manifest v2 一致；无 manifest 外文档（无额外用户上传内容），2 份留测不在库。首轮核对发现 3 份季报（纯债/增强回报/安心回报 2026年第3季度报告）`title` 为 A 修复前旧值（缺「2026年第3季度报告」后缀）→ 09:32–09:35 临时 import_server 定向重导 3/3 completed（`temp-files/reimport_rw002_title3_result.json`），chunks 26/39/42 不变，重导后 19/19 一致 |
| 离线单测（含 O3/O4 合并后 main） | ✅ **728 passed, 78 deselected, 0 failed**（16.10s） | 新增 O3 `test_o3_stream_guard.py`（17）与 O4 `test_o4_parallel_embedding.py`（6）；B 模块 350 passed / 68 deselected；集成用例默认 deselect、未执行 |
| O5 分块修复合并 + 全量重导 | ✅ 代码/测试/报告合并 `47019cd`；库内重导完成（11:35）| 19 文档 / **1561 chunks**（A 预估 1561，逐份一致）；Milvus live 1561、stats 1611（重试删除墓碑）；import_tasks 20 全 completed；6 键 19/19 一致；8+8 重导后复跑 16/16；详见 `docs/reports/supervisor.md` |
| O3/O4 合并与验证（11:40–11:55） | ✅ **O3/O4 契约一致、离线全绿、8+8 全绿** | 合并 `dd09d12`（O4）/`14798ba`（O3）/`0daad8b`（D 验证文档）；`g_compliance` 与 `i_general` 事后守卫保留；`stream_guard` 复用既有 `inspect_output`、未新增事件/字段；D 前端核查符合 v1.6（`done` 整条替换、无 toast、徽标规则不变、零代码改动） |
| preflight（12-21 21:06 记录） | ✅ `verdict: OK`（`PASS=30 / INFO=4 / BLOCKED=0 / FAIL=0`） | `docs/reports/preflight.json`；v1.5 合并后未重跑 |
| 新语料导入（重导后终态 2026-12-22 11:21） | ✅ 19/19 completed；reset 后官方 upload 全量导入：documents=19、chunks=1561、Milvus live=1561 | 此前 12-21 导入 1252 chunks；O5 分块后 1561；2 份留测资料概要未导入；users 2 保留 |
| 集成验收 24 项（A1–D5） | 待做（冒烟阶段已过） | 8+8 功能冒烟 16/16 PASS 已覆盖主链路（SSE stage / answer_source / citations / 天气 / 联网 / 注入 / 拒答）；O5 重导后逐项取证与全量 25+25 一起做 |
| RAGAS / 评估优化 | 暂缓（S6） | 25+25 恢复后再跑 |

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
# 评测（2026-12-22 起：冒烟优先，再扩题；S2 已落地：默认 --suite smoke，只判功能）
uv run python eval/run_eval.py                          # 冒烟默认：8 核心（eval/smoke/core.jsonl）只判功能 → eval/smoke_report.*
uv run python eval/run_eval.py --tool-cases eval/smoke/tools.jsonl  # 冒烟：8 工具/注入 → eval/tool_smoke_report.*
# 全量回归（25+25 存档；S5 冒烟全绿后再跑）：显式 full，保留原阈值与存档报告名
uv run python eval/run_eval.py --suite full             # 25 核心基线（web_search=false）→ eval/report.*
uv run python eval/run_eval.py --suite full --tool-cases eval/tool_cases.jsonl  # 25 工具/注入 → eval/tool_report.*
uv run python eval/run_eval.py --suite full --web-search  # 基线题开启联网（可选）
# 注：冒烟阻塞项仅功能（请求错误=0、逐题功能项、引用可追溯）；延迟/RAGAS 类指标只记录；评测前先启动服务并预热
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
| 已导入文档数（Mongo `documents`） | **19**（2026-12-22 11:35 核对：19/19 `completed`；reset 后新 doc_id） | 留 2 份资料概要未入库（核对不在库）；无 manifest 外文档；users 2 保留；import_tasks 20 全 completed |
| Mongo `chunks` 数 | **1561**（2026-12-22 11:35 核对） | 与 19 份文档 `chunk_count` 逐份一致；与 Milvus live 1561/1561 一致；此前 O5 前为 1252 |
| Milvus `fin_chunks_v1` | **live `count(*)` = 1561**（chunk_id 集合与 Mongo 完全相同，per-doc 一致）；`stats.row_count` = 1611 | 1611 = 单文档 title 重试（安心回报季报 50 chunks delete+reinsert）的删除墓碑未 compact；以 live 与 chunk_id 集合为准 |
| MinIO `finrag-kb` | `originals/` 19；`markdown/` 352（19 `normalized.md` + 333 images） | 2026-12-22 11:35 核对：reset 后重建，doc_id 与 Mongo 19 份一一对应，无多余前缀 |
| chunk 数分布（O5 后） | 目录 md 6；货币概要 11 / 季报 43 / 招募 265；纯债概要 13 / 季报 36 / 招募 308；增强回报概要 14 / 季报 46；安心回报概要 13 / 季报 50；蓝筹概要 12 / 季报 38 / 招募 275；消费行业季报 32；沪深300ETF联接季报 43；中国互联网50ETF概要 10 / 季报 35 / 招募 311 | 合计 1561，与 A 报告 O5 预估逐份一致 |
| 元数据对照 manifest | ✅ **19/19 一致（2026-12-22 09:40 核对）** | 6 键（title/product_name/product_type/risk_level/effective_date/source_type）：19/19 与 manifest v2 一致；effective_date 按返工单期望（概要 2026-11-18 / 2026-11-30；季报 2026-10-27；招募 2026-06-26 / 2026-11-30 / 2026-11-30 / 2026-12-10；目录 `""`）；RW-002 v2 已 VERIFIED/CLOSED（见 `docs/rework/import-processor.md`） |
| 会话/消息 | 2026-12-22 11:00 reset 清空（messages 200 / conversations 98）；重导后 8+8 冒烟与验证新产生少量会话/消息保留在 `finance_rag` | 需要时可再跑 `reset_kb.py` |

## 10. 已知注意事项与踩坑记录

- **品牌规范（v1.4）**：界面/标题/空态不再出现 `FinRAG CS / FinRAG / FR`；仓库名与 PRD 代号不变。
- **工作树 `.env` 与 main 同步**：Langfuse 真实值 + v1.5 新增 6 键（MCP/WEATHER/WEB_SEARCH）已同步主仓库与 4 工作树 `.env`（不提交、不打印）。
- **Langfuse SDK 5.3.0**：`trace_id = observation.trace_id`（`.id` 是 span id）；`end()+flush()`；缺 key/异常时 `trace_id=None`。真实配置后离线单测需隔离（见 RW-002 v2）。
- **`.env` 中 `OPENAI_API_KEY=${{QWEN_API_KEY}}`** 不展开，`settings` 回退进程环境 `QWEN_API_KEY`；EnhancedSearch MCP Bearer 也取 `QWEN_API_KEY`（无该环境变量的终端会 401 / 联网失败降级）。
- **天气工具**：Open-Meteo 地理编码对中文“带市后缀”城市名返回空 → 必须先 `strip_city_suffix`（深圳市→深圳）；部分城市（如长春）Open-Meteo 结果不匹配省份 → 自动降级 wttr.in（城市级，约 3 天）；重名区县（朝阳区→北京市/长春市；南山区→深圳市/鹤岗市）无城市时反问；「未来三天」=明天、后天、大后天；「十天后/未来七天/周X」走范围说明。
- **行政区划数据**：`utils/data/admin_divisions.json` 由 `scripts/build_admin_divisions.py` 从开源 pca-code（modood/Administrative-divisions-of-China）生成；改数据请重跑脚本。
- **联网搜索**：MCP 端点为无状态 JSON-RPC（`tools/call` → `search_pro`），响应 `result.content[0].text` 是 JSON 字符串（`pages[]` 含 title/url/snippet/hostname）；`WEB_SEARCH_CATEGORY` 空=综合，可选 `finance`；失败/超时由 B 降级。
- **Milvus**：写入后需 flush；清库/重建 collection 后运行中旧进程需重启。重导（同 doc_id delete+reinsert 同主键）后 `get_collection_stats().row_count` 会包含未 compact 的删除墓碑（2026-12-22 核对：stats 1294 vs live `count(*)` 1252；以 live 查询与 chunk_id 集合为准，必要时在维护窗口 compact）。
- **O5 分块与数据口径（2026-12-22 11:35 更新）**：O5 代码已合并 `47019cd` 并**已完成库内全量重导**（reset + 官方 upload API，19 文档 / 1561 chunks，A 预估 1561 逐份一致；doc_id 已全部重新生成）。重导过程：首轮 reimport 完成 11/19 后被 harness 后台 30 分钟时限杀进程（蓝筹季报 indexing 92% 卡住，无官方恢复接口）→ 按授权 reset + 全量导入；安心回报季报 title 因 LLM 输出带连字符漂移，官方 reimport 重试 1 次后与 manifest 一致（建议 A 后续加固 title 标点归一）。重导后 8+8 冒烟 16/16 PASS，无 chunk 回归；`temp-files/{upload_o5_all19,verify_o5,reimport_o5_all19}.py` 与结果 json/log 留档（gitignored）。
- **RW-005 召回修复（2026-12-22）**：B 的共享份额简称别名过滤（如「易方达货币A」→ 基金全称）、section 扩展查询（费率/风险/概况）、软过滤合并、多产品分轮 rerank 已合并 `45b5fe2`；冒烟 Q01/Q07/Q14 带引用通过。核心冒烟记录首字 P95 47.4s（Q01 30.3s / Q07 47.4s，仅记录不阻塞），S6 全量/评估优化时排查检索扩展与生成耗时。
- **RW-002 v2 收口（2026-12-22）**：库内核对通过（19 文档 / 1252 chunks / Milvus live 1252 / MinIO 一致 / 6 键 19/19），RW-002 v2 已 VERIFIED/CLOSED；重导脚本留档 `temp-files/{reimport_rw002,reimport_rw002_title3,verify_rw002}.py`（gitignored，未提交）。
- **端口/服务启动（2026-12-22 11:55 更新）**：8001/8002 由 main shell 于 11:43 以最新 main 代码（含 O3/O4）后台启动（2h 超时，`WORKFLOW_MODE=real`，`check_health.py` OK）；main 暂停/超时时其 Bash 子进程会被终止。重启务必在**独立 PowerShell**（先确保已导出 `QWEN_API_KEY`）运行 `powershell -ExecutionPolicy Bypass -File scripts\start_all.ps1`，再 `scripts/check_health.py`；不要从 main 对话的 shell 常驻启动。
- **R-3b / RW-005（2026-12-22 10:35 更新）**：B 已合并 `45b5fe2`（份额简称别名过滤 / section 扩展 / 软过滤合并 / 多产品分轮 rerank / judge 元数据）；冒烟 Q01/Q07/Q14 带引用通过（0 误拒）；Q05/Q06/Q13 与全量 25 题 `false_refusal_rate ≤ 0.1` 待 S6 确认。
- **评测节奏（2026-12-22 起）**：全量 25+25 完整存档（`eval/archive/README.md`，原文件不改），日常合并门禁改用 8 核心 + 8 工具/注入冒烟（`run_eval.py` 默认 `--suite smoke`，只判功能，不设 RAGAS/延迟阈值；输出 `eval/smoke_report.*` / `eval/tool_smoke_report.*`）；冒烟全绿后再用 `--suite full` 恢复 25+25 做 RAGAS/评估优化。全量评测耗时长且受外部 API/503 影响，别频繁全量。
- **pytest**：`--import-mode=importlib` 已在 `pyproject.toml`；不要覆盖。注意同名 `test_integration.py`。
- **导入耗时**：MinerU 云端单份 25–75s（招募说明书 105–135s）；单请求多文件后台顺序执行，逐批上传（≤10）并轮询等待。
- **两张留出文件**：`易方达消费行业股票A-…资料概要…pdf` 与 `易方达沪深300ETF联接A-…资料概要…pdf` 不入库，供导入页手工测试；这两个产品目前仅靠季报回答。
- **SSE `stage`（2026-12-22 10:35 更新）**：契约 v1.5 取值 `retrieving/reranking/generating/web_search/weather`；RW-003 已合并 `149479b`，query_server 原样转发 stage、透传 `web_search`、落库/序列化 `answer_source` 与多来源 citations；真实 SSE 复验 `meta → stage* → delta* → done` 通过；客户端仍应忽略未知 stage/event。
- **O3/O4（2026-12-22 11:55）**：O3 流式输出守卫早停已按契约 v1.6 实现：`stream_guard.consume_guarded` 先判后发（复用既有 `output_guard.inspect_output`，未新增正则）、命中即停并 `close()` 生成器；product_qa 早停终稿字段与 `g_compliance` 对应分支一致且 `guard_aborted=True` 由图条件边跳过 compliance；general 路径早停保持 `answer_source="general"`/`refused=false`/`refusal_type=null` + 通用提醒；`g_compliance` 与 `i_general` 事后守卫仍保留作兜底；零引用仍由事后 compliance 在 `done` 替换。O4 仅首轮无历史且关键词未定性时并行预取 embedding（`_EMBED_LOCK` 串行化模型推理，不改契约/事件/字段）。
- **工作区异常记录（2026-12-22 11:40）**：发现根目录 `pyproject.toml` 被移动到 `data/pyproject.toml`（内容与 HEAD 完全一致，sha256 相同，原因未明，非本轮代码/测试所为）；已 `git checkout -- pyproject.toml` 恢复并删除重复文件，`git status` 干净（当时仅冒烟报告待提交），随后 728 项离线测试全绿。
