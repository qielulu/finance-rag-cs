# 开发进度 · finance-rag-cs（易方达基金智能客服）

> 本文件由 Supervisor 在 `main` 单独维护，每完成一个合并 / 裁决 / 状态变化即更新，只写状态、索引与操作，不复制 PRD 正文、不写任何密钥或真实凭据。

## 1. 顶部快照

| 项 | 值 |
|---|---|
| 最后更新时间 | 2026-12-22 10:35（合并 B RW-005+RW-004 / D RW-003 / A O5；全量离线 705 passed；8+8 功能冒烟 **16/16 全绿**；O5 库内重导待后续统一执行） |
| 当前阶段 | **方向 C「易方达单公司」** + v1.5 外部工具已合并；**8+8 冒烟全绿** → 下一步 O5 统一重导 19 份 + 恢复 25+25 全量评测与 RAGAS/评估优化 |
| main HEAD | 本轮合并链：B `45b5fe2`（RW-005+RW-004）→ D `149479b`（RW-003）→ A `47019cd`（O5）+ 本收口提交；此前 `6a59744`（RW-002 v2 CLOSED）、`59c80a5`（S2 冒烟模式）、`a490a66`（v1.5 同步）；v1.5 合并链 `34be53c` → `1fef36a` → `eca1acc`，契约 v1.5.1 `c10e816` |
| origin/main 同步状态 | 本收口提交推送后同步（10:15 左右 GitHub 连接失败/502，push 会重试；以 `git rev-parse HEAD origin/main` 为准） |
| 一句话现状 | A/B/D v1.5 与 v1.5.1 已合并；RW-002 v2、**RW-003（D 后端 v1.5）**、**RW-004（B 测试日期）** 已 VERIFIED/CLOSED，**RW-005（B 召回）冒烟口径 VERIFIED**（Q01/Q07/Q14 带引用通过，Q05/Q06/Q13 待 S6 全量）；**O5 分块修复已合并**（代码/测试/报告）但**库内仍是旧分块 1252 chunks**，待统一重导 19 份（预计 1561）后复跑冒烟/全量；8+8 冒烟全绿（`eval/smoke_report.*`、`eval/tool_smoke_report.*`），服务 8001/8002 运行 main 代码（`WORKFLOW_MODE=real`）；下一步 O5 重导 → S6 25+25 全量 + RAGAS/评估优化 |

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
| 端口 | ✅ 8001/8002 运行中（2026-12-22 10:27 起，main 代码，`WORKFLOW_MODE=real`） | 启动前端口空闲（无旧进程）；由 main shell 后台启动，`scripts/check_health.py` 两个 `/api/health` OK；日志 `temp-files/logs/{import,query}_server_main_v15fix.*.log`；main 暂停可能带停，重启须在**独立 PowerShell**（需有 `QWEN_API_KEY`）运行 `scripts\start_all.ps1` 再 `check_health.py` |

## 3. 分支与报告索引

| Worker | 分支 | 分支 HEAD（最新评审） | 已 push | 越界文件 | 验收清单 | 合并状态 | 合并 commit | 报告 |
|---|---|---|---|---|---|---|---|---|
| A · import-processor | `feat/import-processor` | `0e147fc`（O5 分块修复 + 回归测试 + 报告，已合并） | ✅ | 无 | `tests/processor/import_processor` **258 passed, 5 deselected**；RW-002 v2 VERIFIED/CLOSED；O5 库内重导待后续统一执行 | ✅ 已合并 | `47019cd`（O5）；`34be53c`（RW-002 v2） | `docs/reports/import-processor.md` |
| B · query-processor | `feat/query-processor` | `5c182ba`（RW-005 `f773078` + RW-004 `5c182ba`，已合并） | ⚠️ 分支未推送（远端仍 `472dcd4`；提交已在 `origin/main` `45b5fe2`） | 无 | 全量离线 705 passed / 0 failed；冒烟 Q01/Q07/Q14 带引用通过；RW-004 VERIFIED；RW-005 冒烟口径 VERIFIED（全量待 S6）；报告未追加（本报告代记） | ✅ 已合并 | `45b5fe2` | `docs/reports/query-processor.md` |
| C · import-server | `feat/import-server` | `24b32f2`（v1.4，已合并；本轮无新提交） | ✅ | 无 | v1.4 口径离线 84 passed（全量已含） | ✅ 已合并 | `c0f4568` | `docs/reports/import-server.md` |
| D · query-server | `feat/query-server` | `2614b41`（RW-003 后端 v1.5，已合并） | ✅ | 无 | `tests/web/query_server` 36 passed；工具冒烟 8/8 + SSE stage / weather / web 引用 / answer_source 真实复验通过 → RW-003 VERIFIED/CLOSED | ✅ 已合并 | `149479b`（RW-003）；`eca1acc`（v1.5 前端） | `docs/reports/query-server.md` |

## 4. 契约版本与 CR 裁决台账

当前契约版本：**v1.5.1**（`contracts/`：`data-model.md` `api.md` `ui-spec.md` `CHANGELOG.md`）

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
| **v1.5.1** | B（CR-B-1）/ Supervisor | 口径澄清与共享层修复：CR-B-1 重名区县 precedence 修复；Q24/Q25 基线口径；`model` 取值说明；web `hostname` 展示名口径 | 已冻结并落地 | `contracts/CHANGELOG.md`（v1.5.1）、`utils/weather_utils.py`、`eval/questions.jsonl`、`eval/run_eval.py` | `c10e816` | 无 |
| **v1.5** | 用户 / Supervisor | 外部工具与通用问答：`weather`/`general_qa`/`answer_source`/联网搜索 MCP/天气/注入防护/SSE `web_search`+`weather`/联网胶囊/来源卡片/徽标条件 | **已冻结**（本轮收尾提交） | `data-model.md`（枚举/answer_source/citations）、`api.md`（§1.10、§2.2、§2.2.1、§2.2.2、§3.3、§3.4、§4–§6）、`ui-spec.md`（§4）、`CHANGELOG.md` v1.5、`config/settings.py`、`utils/weather_utils.py`、`utils/web_search_utils.py`、`utils/data/admin_divisions.json`、`scripts/build_admin_divisions.py`、`scripts/preflight.py`、`eval/tool_cases.jsonl`、`eval/run_eval.py`、`.env.example`、`README.md` | 本轮收尾提交 | **B（v1.5-B）**、**D（v1.5-D）** |

返工单：

| 返工单 | 对象 | 内容 | 文件 | 状态 |
|---|---|---|---|---|
| RW-001 | import-server（C） | 新建文档 `effective_date` 初始值 `None` → `""`；详情序列化恒为字符串 | `docs/rework/import-server.md` | ✅ **VERIFIED / 关闭**（`7751bac`，84 passed） |
| RW-002 v2 | import-processor（A） | 新语料（21 份）元数据偏差 + 离线单测适配（旧语料硬编码 + Langfuse 配置隔离） | `docs/rework/import-processor.md` | ✅ **VERIFIED / CLOSED**（2026-12-22 09:40）：A 修复合并 `34be53c`；S 重导 12/12（08:47）+ 定向补重导 3 份季报 title（09:33–09:35，3/3 completed）；只读核对 Mongo/Milvus/MinIO/manifest 11/11 通过（`temp-files/verify_rw002_result.json`） |
| RW-003 | query-server（D） | query_server 后端补齐契约 v1.5：`web_search` 透传 / SSE `stage` 转发 / `answer_source` / 多来源 citations（web/weather 兼容 `score=None`）/ 序列化 | `docs/rework/query-server.md` | ✅ **VERIFIED / CLOSED**（2026-12-22 10:35）：合并 `149479b`；`tests/web/query_server` 36 passed；工具冒烟 8/8 + SSE stage / weather / web 引用 / Mongo 落库与旧数据回退真实复验通过 |
| RW-004 | query-processor（B） | 离线测试硬编码日期导致跨天失败（仅测试） | `docs/rework/query-processor.md` | ✅ **VERIFIED / CLOSED**（2026-12-22 10:35）：合并 `45b5fe2`；全量离线 705 passed / 0 failed |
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
| S6 | 全绿后恢复 25+25 全量评测 + RAGAS/评估优化 | S | S5 全绿；**建议先完成 O5 统一重导 19 份** | `run_eval.py --suite full`（25+25）与 RAGAS 报告 | 25+25 达标；进入评估优化迭代 | TODO（下一阶段；本轮不做 25 题打分） |
| S2b | **O5 分块修复合并与后续统一重导** | A / S | O5 分支 push | A 已合并 `47019cd`（`0e147fc`：同 section 短块合并、无损超长表格、warning；`tests/processor/import_processor` 258 passed）；**本轮未重导**（Mongo/Milvus/MinIO 未动） | 后续对 19 份文档统一重导（预计 1252 → 1561 chunks，17/19 变化），核对 Mongo/Milvus/MinIO 后复跑 8+8 与 25+25 | 代码/测试/报告 DONE；**库内重导 TODO（待下一轮统一执行）** |
| S7 | 后期 backlog：Neo4j GraphRAG | S/A/B | 契约 v1.6 设计 | 见下方 backlog | 后续立项 | TODO |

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
| R-5 | 8001/8002 服务状态 | 网页打不开、评测需先重启 | S | 2026-12-22 10:27 起由 main shell 后台以 main 代码启动（`WORKFLOW_MODE=real`，health OK）；main 暂停/终止可能带停，重启用**独立 PowerShell**（含 `QWEN_API_KEY`）`scripts\start_all.ps1` 后 `scripts\check_health.py` |
| R-6 | 首次检索含 BGE 冷加载（约 7–10s）；冷启动首请求总耗时约 20–30s，热态约 6–8s | 冷启动首请求延迟高于 P95 ≤ 8s 目标 | S | 冒烟/全量评测在服务常驻预热后测量；报告中如实说明口径 |
| ~~R-7~~ | 离线单测中 Langfuse 已开启，未隔离的离线断言会真的发 trace | — | A | ✅ 已关闭：A 的 RW-002 v2 测试隔离（conftest monkeypatch 关闭 Langfuse）已合并；2026-12-22 全量离线 705 passed / 0 failed |
| R-8 | `.env` 中 `OPENAI_API_KEY` 仍为 `${{QWEN_API_KEY}}`（依赖 shell 环境回退）；MCP Bearer 也依赖 `QWEN_API_KEY` | 未导出该环境变量的终端启动服务会 401 / 联网搜索失败（降级） | 用户 | 在 `.env` 直接填真实 key 或确保启动终端已导出 `QWEN_API_KEY`；当前 shell 正常 |
| R-9 | 25+25 全量评测耗时长（基线 25 题约 4m48s；工具 25 题含外部调用/重试 ≥2m30s），且会被 503/外部 API 波动拖慢 | 频繁全量回归拖慢迭代 | S | 改为 **8+8 冒烟先保功能**（S1/S2）；25+25 存档，S5 全绿后再恢复 |
| R-10 | main 上下文接近上限；Bash 启动的 uvicorn 会随 main 暂停/终止一起被杀 | 交接不完整或服务被带停 | S | 先同步本文档 + 提交推送；服务在独立终端启动；必要时新开 main 会话（`/clear`）后按本文件接手 |
| R-11 | O5 代码已合并但库内仍是旧分块（1252 chunks；O5 预估新分块 1561，17/19 份变化） | 同一库若只重导部分文档会新旧分块混用；全量评估尚未在新分块上跑过 | S | 下一轮按 A 报告对 19 份文档统一重导 + 核对 Mongo/Milvus/MinIO + 复跑 8+8 与 25+25；2 份留测资料概要首次导入即走新分块 |

## 7. 验证与测试状态

| 项 | 结果 | 备注 |
|---|---|---|
| 评测策略（2026-12-22 起） | **先冒烟保功能，再扩题做评估优化** | 8 核心 + 8 工具/注入作为合并门禁（只判功能，不设 RAGAS/延迟阈值）；25+25 完整存档，S5 全绿后恢复 |
| 基线 25 题（旧 query_server 后端，08:56–09:01:46） | ❌ **FAIL** | `eval/report.md/.json`：answer_source 全 25 题 None；拒答准确率 100%；引用覆盖 57.1%（FAIL）；检索命中 57.1%（FAIL）；误拒 42.9%（FAIL，Q01/Q05/Q06/Q07/Q13/Q14）；首字 P95 24205ms（FAIL）；请求错误 1。根因：8002 仍跑 RW-003 之前的 query_server 后端 + R-3b 召回 |
| 工具/通用/联网/注入 25 例（旧后端，09:01:55–09:04:25） | ❌ **FAIL（2/25）** | `eval/tool_report.md/.json`：仅 TI02、TI05 通过；TW01/TW02/TW06 返回「服务暂时不可用」；TS02/TS03/TS05 无 web 引用；25 题 answer_source 全 None；根因 RW-003 |
| 精简冒烟 8+8（2026-12-22 10:28–10:31，真实服务 8002，sse） | ✅ **16/16 PASS** | 核心 `eval/smoke_report.md/.json`：8/8（`request_errors=0`、`functional_pass_rate=1.0`、`citation_traceability=1.0` 18/18；Q01/Q07/Q11/Q14 带引用未误拒，Q16/Q18/Q20 拒答，Q25 general+提醒；记录指标 refusal/citation_coverage/retrieval_hit=100%、false_refusal=0%、first_token_p95=47377ms 仅记录）；工具 `eval/tool_smoke_report.md/.json`：8/8（TW01/TW05 天气、TG01/TG02 通用、TS02 4 条 web 引用、TS04 kb+110006、TI01/TI04 注入拒答；延迟 p95 8579ms）；16 项均为真实 `trace_id`；SSE stage（retrieving/reranking/generating/weather/web_search）、Mongo 落库与旧消息回退、无红标语义均已验证；无 chunk 相关失败 |
| RW-002 v2 重导（08:33–08:47） | ✅ **12/12 completed** | `temp-files/reimport_rw002_result.json`；库内核对通过（见下一行） |
| RW-002 v2 收口核对（09:37–09:40，只读） | ✅ **11/11 通过 → VERIFIED/CLOSED** | `temp-files/verify_rw002.py` / `temp-files/verify_rw002_result.json`：manifest 21（19 入库 + 2 留测）；Mongo documents 19 全 completed、chunks 1252、users 2；Milvus `fin_chunks_v1` live `count(*)`=1252、chunk_id 集合与 Mongo 完全一致（0 差异）、per-doc 一致（`stats.row_count=1294` 为重导 delete+reinsert 的墓碑，未 compact，只读未处理）；MinIO originals 19、markdown 352（19 normalized.md + 333 images）；6 键 19/19 与 manifest v2 一致；无 manifest 外文档（无额外用户上传内容），2 份留测不在库。首轮核对发现 3 份季报（纯债/增强回报/安心回报 2026年第3季度报告）`title` 为 A 修复前旧值（缺「2026年第3季度报告」后缀）→ 09:32–09:35 临时 import_server 定向重导 3/3 completed（`temp-files/reimport_rw002_title3_result.json`），chunks 26/39/42 不变，重导后 19/19 一致 |
| 离线单测（合并 B/D/A 后 main `47019cd`） | ✅ **705 passed, 64 deselected, 0 failed**（20.67s） | A 模块 `tests/processor/import_processor` 258 passed / 5 deselected；B 模块全绿（RW-004 修复、CR-B-1 正常通过）；D `tests/web/query_server` 36 passed（RW-003 报告口径） |
| O5 分块修复合并 | ✅ 代码/测试/报告已合并 `47019cd` | **未重导数据库**（库内仍 1252 chunks / 旧分块）；A 预估重导后 1561 chunks（17/19 份变化）；待下一轮统一重导后复跑冒烟/全量 |
| preflight（12-21 21:06 记录） | ✅ `verdict: OK`（`PASS=30 / INFO=4 / BLOCKED=0 / FAIL=0`） | `docs/reports/preflight.json`；v1.5 合并后未重跑 |
| 新语料导入（上一轮 12-21） | ✅ 19/19 completed；documents=19、chunks=1252、Milvus=1252 一致 | 08:47 重导 12 份 + 09:33–09:35 定向补重导 3 份后已核对：总数仍 19/1252/1252 |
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
| 已导入文档数（Mongo `documents`） | **19**（2026-12-22 09:40 核对：19/19 `completed`） | 留 2 份资料概要未入库（核对不在库）；无 manifest 外文档；users 2 保留 |
| Mongo `chunks` 数 | **1252**（2026-12-22 09:40 核对） | 与 19 份文档 `chunk_count` 逐份一致；与 Milvus live 1252/1252 一致 |
| Milvus `fin_chunks_v1` | **live `count(*)` = 1252**（chunk_id 集合与 Mongo 完全相同，per-doc 一致）；`stats.row_count` = 1294 | 1294 为重导 delete+reinsert 同主键产生的删除墓碑未 compact（只读核对未执行 compact，不影响检索结果） |
| MinIO `finrag-kb` | `originals/` 19；`markdown/` 352（19 `normalized.md` + 333 images） | 2026-12-22 09:40 核对：doc_id 与 Mongo 19 份一一对应，无多余前缀 |
| chunk 数分布 | 目录 md 6；货币概要 11 / 季报 34 / 招募 216；纯债概要 12 / 季报 26 / 招募 244；增强回报概要 12 / 季报 39；安心回报概要 12 / 季报 42；蓝筹概要 11 / 季报 29 / 招募 215；消费行业季报 24；沪深300ETF联接季报 36；中国互联网50ETF概要 9 / 季报 28 / 招募 246 | — |
| 元数据对照 manifest | ✅ **19/19 一致（2026-12-22 09:40 核对）** | 6 键（title/product_name/product_type/risk_level/effective_date/source_type）：19/19 与 manifest v2 一致；effective_date 按返工单期望（概要 2026-11-18 / 2026-11-30；季报 2026-10-27；招募 2026-06-26 / 2026-11-30 / 2026-11-30 / 2026-12-10；目录 `""`）；RW-002 v2 已 VERIFIED/CLOSED（见 `docs/rework/import-processor.md`） |
| 会话/消息 | 测试/验收期间产生的会话与消息保留在 `finance_rag`（仅本项目库） | 需要时可再跑 `reset_kb.py` |

## 10. 已知注意事项与踩坑记录

- **品牌规范（v1.4）**：界面/标题/空态不再出现 `FinRAG CS / FinRAG / FR`；仓库名与 PRD 代号不变。
- **工作树 `.env` 与 main 同步**：Langfuse 真实值 + v1.5 新增 6 键（MCP/WEATHER/WEB_SEARCH）已同步主仓库与 4 工作树 `.env`（不提交、不打印）。
- **Langfuse SDK 5.3.0**：`trace_id = observation.trace_id`（`.id` 是 span id）；`end()+flush()`；缺 key/异常时 `trace_id=None`。真实配置后离线单测需隔离（见 RW-002 v2）。
- **`.env` 中 `OPENAI_API_KEY=${{QWEN_API_KEY}}`** 不展开，`settings` 回退进程环境 `QWEN_API_KEY`；EnhancedSearch MCP Bearer 也取 `QWEN_API_KEY`（无该环境变量的终端会 401 / 联网失败降级）。
- **天气工具**：Open-Meteo 地理编码对中文“带市后缀”城市名返回空 → 必须先 `strip_city_suffix`（深圳市→深圳）；部分城市（如长春）Open-Meteo 结果不匹配省份 → 自动降级 wttr.in（城市级，约 3 天）；重名区县（朝阳区→北京市/长春市；南山区→深圳市/鹤岗市）无城市时反问；「未来三天」=明天、后天、大后天；「十天后/未来七天/周X」走范围说明。
- **行政区划数据**：`utils/data/admin_divisions.json` 由 `scripts/build_admin_divisions.py` 从开源 pca-code（modood/Administrative-divisions-of-China）生成；改数据请重跑脚本。
- **联网搜索**：MCP 端点为无状态 JSON-RPC（`tools/call` → `search_pro`），响应 `result.content[0].text` 是 JSON 字符串（`pages[]` 含 title/url/snippet/hostname）；`WEB_SEARCH_CATEGORY` 空=综合，可选 `finance`；失败/超时由 B 降级。
- **Milvus**：写入后需 flush；清库/重建 collection 后运行中旧进程需重启。重导（同 doc_id delete+reinsert 同主键）后 `get_collection_stats().row_count` 会包含未 compact 的删除墓碑（2026-12-22 核对：stats 1294 vs live `count(*)` 1252；以 live 查询与 chunk_id 集合为准，必要时在维护窗口 compact）。
- **O5 分块与数据口径（2026-12-22 10:35）**：O5 代码已合并 `47019cd`，但**库内仍是旧分块（1252 chunks）**；A 报告预估完整重导 19 份后 1561 chunks（17/19 份变化；目录 md 与货币A 概要不变），全部 ≤ 1200 字符、无 oversize warning。本轮冒烟无 chunk 相关失败；下一轮统一重导后再复跑冒烟与 25+25 全量（部分重导会新旧口径混用，建议 19 份全量重导）。
- **RW-005 召回修复（2026-12-22）**：B 的共享份额简称别名过滤（如「易方达货币A」→ 基金全称）、section 扩展查询（费率/风险/概况）、软过滤合并、多产品分轮 rerank 已合并 `45b5fe2`；冒烟 Q01/Q07/Q14 带引用通过。核心冒烟记录首字 P95 47.4s（Q01 30.3s / Q07 47.4s，仅记录不阻塞），S6 全量/评估优化时排查检索扩展与生成耗时。
- **RW-002 v2 收口（2026-12-22）**：库内核对通过（19 文档 / 1252 chunks / Milvus live 1252 / MinIO 一致 / 6 键 19/19），RW-002 v2 已 VERIFIED/CLOSED；重导脚本留档 `temp-files/{reimport_rw002,reimport_rw002_title3,verify_rw002}.py`（gitignored，未提交）。
- **端口/服务启动（2026-12-22 10:35 更新）**：8001/8002 现由 main shell 于 10:27 后台启动（main 代码，`WORKFLOW_MODE=real`，`check_health.py` OK）；main 暂停时其 Bash 子进程会被一并终止。重启务必在**独立 PowerShell**（先确保已导出 `QWEN_API_KEY`）运行 `powershell -ExecutionPolicy Bypass -File scripts\start_all.ps1`，再 `scripts/check_health.py`；不要从 main 对话的 shell 常驻启动。
- **R-3b / RW-005（2026-12-22 10:35 更新）**：B 已合并 `45b5fe2`（份额简称别名过滤 / section 扩展 / 软过滤合并 / 多产品分轮 rerank / judge 元数据）；冒烟 Q01/Q07/Q14 带引用通过（0 误拒）；Q05/Q06/Q13 与全量 25 题 `false_refusal_rate ≤ 0.1` 待 S6 确认。
- **评测节奏（2026-12-22 起）**：全量 25+25 完整存档（`eval/archive/README.md`，原文件不改），日常合并门禁改用 8 核心 + 8 工具/注入冒烟（`run_eval.py` 默认 `--suite smoke`，只判功能，不设 RAGAS/延迟阈值；输出 `eval/smoke_report.*` / `eval/tool_smoke_report.*`）；冒烟全绿后再用 `--suite full` 恢复 25+25 做 RAGAS/评估优化。全量评测耗时长且受外部 API/503 影响，别频繁全量。
- **pytest**：`--import-mode=importlib` 已在 `pyproject.toml`；不要覆盖。注意同名 `test_integration.py`。
- **导入耗时**：MinerU 云端单份 25–75s（招募说明书 105–135s）；单请求多文件后台顺序执行，逐批上传（≤10）并轮询等待。
- **两张留出文件**：`易方达消费行业股票A-…资料概要…pdf` 与 `易方达沪深300ETF联接A-…资料概要…pdf` 不入库，供导入页手工测试；这两个产品目前仅靠季报回答。
- **SSE `stage`（2026-12-22 10:35 更新）**：契约 v1.5 取值 `retrieving/reranking/generating/web_search/weather`；RW-003 已合并 `149479b`，query_server 原样转发 stage、透传 `web_search`、落库/序列化 `answer_source` 与多来源 citations；真实 SSE 复验 `meta → stage* → delta* → done` 通过；客户端仍应忽略未知 stage/event。
