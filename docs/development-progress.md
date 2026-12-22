# 开发进度 · finance-rag-cs（易方达基金智能客服）

> 本文件由 Supervisor 在 `main` 单独维护，每完成一个合并 / 裁决 / 状态变化即更新，只写状态、索引与操作，不复制 PRD 正文、不写任何密钥或真实凭据。

## 1. 顶部快照

| 项 | 值 |
|---|---|
| 最后更新时间 | 2026-12-22 评估 P0 收口；K/L 已合并（`72d7703`/`c9bfd25`）并完成 manifest 跨工作树修复 `344d0ec`；最后核验 `main == origin/main == 344d0ec`（本轮文档提交随后 push） |
| 当前阶段 | **评估优化 P0 已落盘（纯 RAG20 卷 + P0 裁判修复 + 有外部阻塞的 v1 基线）；Worker L 只读诊断完成，P1 Q013 待裁决/确认** |
| main HEAD | `344d0ec`（含 Worker K `feat/rag-exam20-p0`、Worker L `feat/q13-diagnosis` 与 RAG20 manifest 跨工作树哈希修复）；本轮文档提交随后 push |
| origin/main 同步状态 | 合并后尚未 push，本轮文档提交 push 后再次核对 |
| 一句话现状 | 业务/契约仍冻结 v2.3；纯 RAG20 卷（P2-Q001..Q014 原样 + Q041..Q046）与 P0 裁判修复已合入，20/20 采集成功（19 有引用，Q013 0 引用）；RAGAS v1 因裁判端 400 突发/超时按“有外部阻塞的未完成”收口（缺失不填 0、门槛未冻结）；Q013 根因与最小修复方案已留档，CR-L-Q013-COMPARE-01 待裁决。离线 **847 passed**、phase2 **21 passed**、validate PASS、validate_ragas20 PASS；**收口时 8001/8002 健康检查 502，未重启，待用户确认**。 |

## 2. 环境与配置状态（只写键名与是否就绪，不含值）

| 项 | 状态 | 说明 |
|---|---|---|
| 本机 VM `192.168.10.50` MongoDB :27017 | ✅ 就绪 | `finance_rag`；收口只读核对 documents=20（全 completed）/chunks=1575；users 3，holdings 3（仅 user）；含消费行业资料概要，沪深300联接资料概要未入库 |
| 本机 VM MinIO :9000 | ✅ 就绪 | 桶 `finrag-kb`（`originals/` `markdown/`） |
| 本机 VM Milvus :19530 | ✅ 就绪 | `fin_chunks_v1` 收口只读 live `count(*)`=1575，与 Mongo chunks 一致；不触碰旧 `kb_chunks` |
| 本机 VM Langfuse :3000 | ✅ 就绪 | 用户已填真实 key；`auth_check=True`；真实 trace/外链已产出（C7 关闭） |
| 本地 BGE-M3（RTX 5060, cuda:0, fp16） | ✅ 就绪 | torch 2.11.0+cu128；dense 1024 + sparse |
| DashScope LLM / Rerank | ✅ 就绪 | `qwen3.8-flash`、`qwen3.7-text-rerank`；`OPENAI_API_KEY` 由 shell `QWEN_API_KEY` 回退展开 |
| MinerU API v4 | ✅ 就绪 | 真实 PDF 解析链路就绪；当前库内 20 份（原 19 + 消费行业资料概要） |
| 百炼 EnhancedSearch MCP（v1.5） | ✅ 就绪 | 主仓库与 4 工作树 `.env` 已加 `MCP_DASHSCOPE_BASE_URL`、`WEB_SEARCH_*`、`WEATHER_*` 键；preflight `search_pro` 可用 |
| Open-Meteo / wttr.in（v1.5） | ✅ 就绪 | 无需 key；preflight 天气工具与兜底可达；行政区划映射 宝安区→深圳市 通过 |
| `.env.example` / 兼容性 | ✅ | v2.0 新增 `SEED_USER_NO_HOLD_*`、`GUEST_COOKIE_*`、`HANDOFF_KEYWORD`；真实 `.env` 不提交，新键均有 settings 默认值，现有环境无需改密文即可运行 |
| 评估依赖 | ✅ | `ragas==0.4.4` 锁定在默认 `eval` 依赖组；`run_ragas.py --help`、exam25 dry-run、`import ragas` 通过；不改变 OpenAI 3.74.1 主版本 |
| preflight | ✅ `verdict: OK` | `PASS=30 / INFO=4 / BLOCKED=0 / FAIL=0`（`docs/reports/preflight.json`） |
| 端口与运行终端 | ✅ 8001/8002 健康、真实模式 | 实际监听：8001 PID **33480**，8002 PID **38624**；由 `main` Supervisor 的独立隐藏 PowerShell 启动（非 worker 终端，不占 Orca worker terminal）。`scripts/.pids` 记录的是已退出的 venv shim，停止/重启时以实际端口监听进程为准。演示入口 admin `:8001`；guest/user `:8002` |

## 3. 分支与报告索引

| Worker | 分支 | 分支 HEAD（最新评审） | 已 push | 越界文件 | 验收清单 | 合并状态 | 合并 commit | 报告 |
|---|---|---|---|---|---|---|---|---|
| A · import-processor | `feat/import-processor` | `30fe18d`（title 标点归一加固 fix `813bb1f`/test `ee32ac5`/docs `30fe18d`，已 cherry-pick `d2e3c81`/`404b567`/`9b35e7a`） | ⚠️ 分支本地未推远端（提交已在 `origin/main`） | 无（仅 `c_metadata.py`、`test_metadata_node.py`、`docs/reports/import-processor.md`） | `tests/processor/import_processor` **281 passed, 5 deselected**；全量离线 751 passed / 78 deselected；O5 库内已重导 19/1561，title 加固后无需重导 | ✅ 已合并 | `47019cd`（O5）；`d2e3c81`/`404b567`/`9b35e7a`（title 加固） | `docs/reports/import-processor.md` |
| B · query-processor | `feat/query-processor` | `767c9d7`（O4）+ `d105539`（O3），已 cherry-pick `dd09d12`/`14798ba` | ⚠️ 分支未推送（远端仍 `472dcd4`；提交已在 `origin/main`：`45b5fe2` + `ba143ce`/`cffa810` + `dd09d12`/`14798ba`） | 无（O3/O4 仅 `processor/query_processor/**`、`tests/processor/query_processor/**`、`docs/reports/query-processor.md`） | B 模块离线 350 passed / 68 deselected；全量 728 passed / 78 deselected；8+8 复跑 16/16 | ✅ 已合并 | `45b5fe2`；`dd09d12`（O4）、`14798ba`（O3） | `docs/reports/query-processor.md` |
| C · import-server | `feat/import-server` | `24b32f2`（v1.4，已合并；本轮无新提交） | ✅ | 无 | v1.4 口径离线 84 passed（全量已含） | ✅ 已合并 | `c0f4568` | `docs/reports/import-server.md` |
| D · query-server | `feat/query-server` | `e65cb9b`（O3 前端验证文档，已 cherry-pick `0daad8b`） | ✅（D 已推送） | 无（仅 `docs/reports/query-server.md` +58） | O3 前端核查符合契约 v1.6、零代码改动；`tests/web/query_server` 36 passed / 3 deselected | ✅ 已合并 | `149479b`（RW-003）；`0daad8b`（O3 验证文档） | `docs/reports/query-server.md` §9 |
| E · dialogue | `feat/dialogue-intent-slots` | `f1133b0`（push 失败，本地 fetch） | — | 无 | E v2.1 离线 mock 报告 390/812；主仓最终 **814 passed** | ✅ 首轮 `1aa40de`；本轮 cherry-pick `19f8097` + 槽位回退 `2ecf6b7` | `19f8097` / `2ecf6b7`；契约 `b076c26` | `docs/reports/worker-e-dialogue.md` §9 |
| F · server | `feat/identity-handoff-server` | `42fdb4d` + `ed599e1` | — | 无 | query_server **49 passed / 3 deselected**；全仓当时 770 passed | ✅ 已合并；集成修复 `7d7f4c4` | `ac39246` | `docs/reports/worker-f-server.md` |
| G · web | `feat/identity-handoff-ui` | `a06f7c0` + `2eaffeb` | — | 无 | 自有 2 passed；旧 Node 9 passed；无头 mock 通过 | ✅ 已合并 | `cfd2fd9` | `docs/reports/worker-g-web.md` |
| H · eval-prep | `feat/eval-prep` | `dbc635f` + `d16f886` | — | 无（仅新增 `eval/phase2/**` 与 docs） | 11 passed；40+35+36 数据；默认 dry-run 不联网 | ✅ 已合并；源锁/导出字段由 `7d7f4c4` 加固 | `6e68eb6` | `docs/reports/worker-h-eval-prep.md` |
| I · eval-baseline | `feat/eval-baseline` | `97401ab` + `98b980a` | —（提交已入 main） | 无（仅 `eval/phase2/**` 与报告） | 25/25 采集；行为 11/11；RAGAS 13/14 scored；validate PASS | ✅ 已合并 | `6361df9`；文档 `209c4ec` | `docs/reports/worker-i-eval-baseline.md` |
| J · guest-policy | `feat/guest-policy` | `d38b396` + `60cc240` | —（提交已入 main） | 无（仅 processor/query_server、对应 tests、报告） | processor 413、web 63、Node 10、全仓 847；v2.3 真实验收 11/11 | ✅ 已合并 | `7400d77`；文档 `3a9fee9` | `docs/reports/worker-j-guest-policy.md` |
| K · rag-exam20-p0 | `feat/rag-exam20-p0` | `f065237` + `4e9238c` | ✅（已 push 分支） | 无（仅 `eval/phase2/**`、`docs/reports/worker-k-eval-p0.md`） | validate_data PASS、validate_ragas20 PASS、phase2 21 passed、全量 847；20/20 采集；RAGAS v1 外部阻塞留档 | ✅ 已合并 | `72d7703`；集成 `344d0ec` | `docs/reports/worker-k-eval-p0.md` |
| L · q13-diagnosis | `feat/q13-diagnosis` | `58e44ab` | ✅（已 push 分支） | 无（仅 `docs/reports/worker-l-q13-diagnosis.md`、`docs/change-requests/worker-l-q13-diagnosis.md`） | 只读诊断 + 离线复现 81 passed（未改代码/数据）；CR-L-Q013-COMPARE-01 PROPOSED | ✅ 已合并 | `c9bfd25` | `docs/reports/worker-l-q13-diagnosis.md` |

> A–J 均已完成并保留为冻结历史：**不再复用旧工作树/分支**；后续任务如需业务代码，应建立新 worker。K/L 为本阶段新 worker，同用 `claude` / `deepseek-flash[1m]` / `high`（dispatch `ctx_f021f0436d22` / `ctx_6f6e52da38f8`）。

## 4. 契约版本与 CR 裁决台账

当前契约版本：**v2.3**（guest 能力门、`is_authenticated`/`login_required` 与 `answer_source=login_required`；保留 v2.2 原生 Langfuse user/session、v2.1 重写/赞踩边界）

| CR / 变更 | 提出人 | 内容摘要 | 裁决 | 影响文件 | 执行 commit / 返工 | 需谁返工 |
|---|---|---|---|---|---|---|
| **v2.3** | 用户 / Supervisor | guest 仅开放 product_qa；weather/general/small_talk 规则返回固定登录引导与 `login_required=true`；SSE/落库/前端登录卡 | 已冻结并实现/验收；Worker J 无 CR | `contracts/**`、`processor/query_processor/**`、`web/query_server/**`、对应 tests | 契约 `f370336`；J `d38b396`；合并 `7400d77` | 完成 |
| **v2.1 / CR-E-REWRITE-01** | Worker E / Supervisor | 冻结 raw/normalized/rewritten、reason/skip/normalization/confidence/safety 8 字段；原文预检→意图规范化→可回答路径 always-on 重写；失败保槽回退、O4 仅同文复用；赞踩仅页面/Mongo | **APPROVED**，契约 `b076c26`；实现 `19f8097`/`2ecf6b7`，赞踩清理 `b2bb224` | `contracts/**`、`processor/query_processor/**`、`web/query_server/**`、对应测试 | 已完成 | 无 |
| **v2.0** | 用户 / Supervisor | guest cookie/身份隔离、三账号和内部 account_id/holdings、selected_products、dialogue_state/槽位/澄清、情绪与模拟工单、基金链接/mock 页、Langfuse metadata/score、guest 固定文案 | 已冻结并落地；E/F/G 均无新增 CR | `contracts/**`、`config/settings.py`、`config/fund_catalog.py`、`web/common/auth.py`、`scripts/seed_users.py` | Phase 0 `0cc7f1a`；E/F/G 合并 `1aa40de`/`ac39246`/`cfd2fd9` | 完成；真实 Mongo 投影与 H 导出 metadata 读取由 `7d7f4c4` 加固 |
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
| S6 | 恢复 25+25 全量评测 + RAGAS 评估优化（下一阶段） | S | 基础功能与 O3/O4/O5/title 加固均已收口（已完成） | 见 `docs/evaluation/roadmap.md`；入口 `run_eval.py --suite full`（25+25）与 RAGAS 报告 | 25+25 重建基线并达标；RAGAS/评估优化迭代 | TODO（下一阶段；本轮未跑 25 题） |
| S2b | **O5 分块修复合并与统一重导** | A / S | O5 分支 push | A `47019cd`（`0e147fc`）；**库内已全量重导**：10:44–10:57 首轮 reimport API 完成 11/19 后因后台进程 30 分钟时限被杀（第 12 份 indexing 92% 卡住；无陈旧任务恢复接口）→ 按授权 `reset_kb.py --yes` + 官方 upload API 两批（10+9）全量导入 19 份（11:00:43–11:21:37，1254.1s，19/19 completed）+ 安心回报季报 title 重试 1 次（78.6s） | 19 文档 / 1561 chunks（与 A 预估一致）/ Milvus live 1561 / MinIO 一致 / 6 键 19/19；核对 17/17 PASS；8+8 复跑 16/16 PASS | DONE（11:35；数据与冒烟均已收口） |
| O3 | **流式输出守卫早停（方案 A，契约 v1.6）** | S / B / D | 契约 v1.6 `782c833` | S 冻结契约；B 实现 `14798ba`（`stream_guard.consume_guarded` 先判后发、复用 `inspect_output`、命中即停并关闭流；`f_generate` 早停终稿与 `g_compliance` 对齐并 `guard_aborted` 跳过 compliance；`i_general` 早停 + 保留事后守卫；不新增事件/字段）；D 前端验证 `0daad8b`（`done` 整条替换、无 toast、徽标规则不变、零代码改动） | 契约一致；离线全绿（O3 新增 17 项）；8+8 16/16；真实 SSE 普通流式正常（meta→stage×3→135 delta→done，3 条 kb 引用，无 error） | DONE（2026-12-22 11:55；已合并并验证） |
| O4 | **首轮（无历史）意图识别 LLM 与 query embedding 并行** | B | — | B 实现 `767c9d7` → cherry-pick `dd09d12`（`a_intent` 并行预取 + 0.05s 宽限、`c_retrieve` 复用预取 + `_EMBED_LOCK` 串行 embedding、`state.embed_prefetch`；不改契约/事件/字段；未改 `utils/`） | 离线全绿（新增 6 项，含并发/复用/降级/关键词路由不触发）；mock 计时 500.8ms → 302.0ms（仅记录）；8+8 16/16 | DONE（2026-12-22 11:55；已合并并验证） |
| T1 | **title 标点归一加固（A）**：`_prefer_rule_title` 仅在标点/空白差异或前缀/简称+后缀时采用规则标题，无关 LLM 标题仍胜出 | A / S | — | A 提交 `813bb1f`/`ee32ac5`/`30fe18d` → cherry-pick `d2e3c81`/`404b567`/`9b35e7a`；只读核验 `_prefer_rule_title` 给定用例 True、无关标题 False；库内 19/19 title 与 manifest 一致（0 漂移） | 离线全绿（A 281 passed；全量 751 passed）；无需重导 | DONE（2026-12-22 14:10） |
| S7 | 后期 backlog：Neo4j GraphRAG + O6 双进程 BGE-M3 | S/A/B | 契约 v1.7 设计（v1.6 已用于 O3）；O6 触发条件见 roadmap | 见下方 backlog 与 `docs/evaluation/roadmap.md` §7 | 后续立项 | TODO |

### 评估优化阶段任务（2026-12-22 起）

| # | 任务 | 负责方 | 前置条件 | 执行入口 / 命令 | 完成判据 | 状态 |
|---|---|---|---|---|---|---|
| P0-K | 纯 RAG 20 题 + P0 裁判修复 + 重跑基线 | Worker K（`ctx_f021f0436d22`） | 任务书 `eabb518` | `eval/phase2/ragas20/**`；P0 修复 `run_ragas.py`；`pure-rag20-v1` 采集 20 题并跑 RAGAS 五项 | 20/20 卷与采集、缺项不填 0、报告/CSV 落盘 | DONE（有外部阻塞：RAGAS 裁判端 400 突发/超时，v1 部分缺项；v2 被用户终止无报告；合并 `72d7703`） |
| DIAG-L | Q013 只读根因 + 高延迟/低上下文初步定位 | Worker L（`ctx_6f6e52da38f8`） | 任务书 `eabb518` | 只读代码/基线/Langfuse；仅写报告与 CR | 根因 file:line + 离线复现 + 最小修复建议 | DONE（`58e44ab`，合并 `c9bfd25`；CR-L-Q013-COMPARE-01 PROPOSED） |
| P0-FIX | RAG20 manifest 哈希跨工作树可复现修复 | Supervisor | K/L 合并 | `eval/phase2/ragas20/{build_manifest.py,validate_ragas20.py,manifest.json}` 文本按 LF 规范化、PDF 原始字节 | main 与工作树校验均 PASS | DONE（`344d0ec`） |
| P1-Q013 | Q013 多产品对比/澄清边界修复 | 另开业务 worker（待用户确认） | 裁决 CR-L-Q013-COMPARE-01 + 确认进入 P1 | 见 L 报告 §2 与 phase2-plan §5 | Q013 两产品并列回答 + 引用；澄清用例不回归 | TODO（本轮不改业务代码） |

### 后期优化 backlog（契约 v1.5 之后；均排在 S6 冒烟全绿之后）

| 项 | 负责方 | 前置/范围 | 说明 |
|---|---|---|---|
| **Neo4j GraphRAG** | S：契约/部署/验收；A：导入建图；B：图检索前置/补充 | 需契约 v1.7 设计、Neo4j 部署与数据同步方案；触发条件：S6 全量评估达标、RAGAS 稳定后 | 在图谱上做产品-条款-指标关系增强检索；后续再立项，不影响当前验收（详见 `docs/evaluation/roadmap.md`） |
| **RAGAS 评估优化** | S：维护数据集/报告；A/B：定向优化 | 下一阶段（正式计划见 `docs/evaluation/roadmap.md`）；基于 `eval/questions.jsonl` 25 题与 `eval/tool_cases.jsonl` 25 例 + 新评估集 | 先重建 25+25 全量基线，再补齐 ground_truth/reference_contexts 与 RAGAS 指标、bad-case 诊断迭代；每轮 8+8 冒烟须保持全绿，禁止改 ground_truth 迁就答案 |

## 6. 未解决阻塞与风险

| # | 现象 | 影响 | 负责方 | 解除条件 / 绕过方式 |
|---|---|---|---|---|
| ~~R-1~~ | Langfuse 占位符 | — | 用户 | ✅ 已关闭（真实 trace/外链已产出，C7 关闭） |
| ~~R-2~~ | RW-002 v2：新语料元数据偏差 | — | A / S | ✅ 已关闭（2026-12-22 09:40）：重导 12/12（08:47）+ 定向补重导 3 份季报 title（09:33–09:35）；库内只读核对 11/11 通过，RW-002 v2 VERIFIED/CLOSED |
| ~~R-3~~ | v1.4 遗留：query_server SSE 未转发 `stage` | — | D | ✅ 已关闭（RW-003 合并 `149479b`；真实 SSE `meta → stage* → delta* → done` 复验通过） |
| ~~R-3b~~ | 全量语料检索召回问题：Q01/Q05/Q06/Q07/Q13/Q14 被 `no_evidence` 误拒 | — | B（RW-005） | ✅ 冒烟口径已关闭（合并 `45b5fe2`；Q01/Q07/Q14 带引用通过、0 误拒）；Q05/Q06/Q13 与 25 题 `false_refusal_rate ≤ 0.1` 待 S6 全量确认 |
| ~~R-4~~ | **RW-003**：query_server 后端未对齐 v1.5 | — | D | ✅ 已关闭（合并 `149479b`；工具冒烟 8/8、weather/web 引用、stage、answer_source 真实复验通过） |
| R-5 | 8001/8002 服务状态 | 网页打不开、评测需先重启 | S | 2026-12-22 13:40 起已停止（11:43 由 main shell 启动的进程达 harness 后台 2h 时限被终止）；重启用**独立 PowerShell**（含 `QWEN_API_KEY`）`scripts\start_all.ps1` 后 `scripts\check_health.py`；不要从 main 对话的 shell 常驻启动 |
| R-6 | 首次检索含 BGE 冷加载（约 7–10s）；冷启动首请求总耗时约 20–30s，热态约 6–8s | 冷启动首请求延迟高于 P95 ≤ 8s 目标 | S | 冒烟/全量评测在服务常驻预热后测量；报告中如实说明口径 |
| ~~R-7~~ | 离线单测中 Langfuse 已开启，未隔离的离线断言会真的发 trace | — | A | ✅ 已关闭：A 的 RW-002 v2 测试隔离（conftest monkeypatch 关闭 Langfuse）已合并；2026-12-22 全量离线 705 passed / 0 failed |
| R-8 | `.env` 中 `OPENAI_API_KEY` 仍为 `${{QWEN_API_KEY}}`（依赖 shell 环境回退）；MCP Bearer 也依赖 `QWEN_API_KEY` | 未导出该环境变量的终端启动服务会 401 / 联网搜索失败（降级） | 用户 | 在 `.env` 直接填真实 key 或确保启动终端已导出 `QWEN_API_KEY`；当前 shell 正常 |
| R-9 | 25+25 全量评测耗时长（基线 25 题约 4m48s；工具 25 题含外部调用/重试 ≥2m30s），且会被 503/外部 API 波动拖慢 | 频繁全量回归拖慢迭代 | S | 改为 **8+8 冒烟先保功能**（S1/S2）；25+25 存档，S5 全绿后再恢复 |
| R-10 | main 上下文接近上限；Bash 启动的 uvicorn 会随 main 暂停/终止一起被杀 | 交接不完整或服务被带停 | S | 先同步本文档 + 提交推送；服务在独立终端启动；必要时新开 main 会话（`/clear`）后按本文件接手 |
| ~~R-11~~ | O5 代码已合并但库内曾为旧分块 | — | S | ✅ 已关闭（2026-12-22 11:35）：reset + 官方 upload 全量重导 19 份 → 1561 chunks / Milvus live 1561；核对 17/17 通过；重导后 8+8 复跑 16/16 PASS；doc_id 已全部重新生成 |
| R-12 | 收口时 8001/8002 健康检查 502（连接被拒） | 无法继续真实采集/冒烟 | 用户 / S | K 采集与 v1 RAGAS 后曾 OK；约 20:00 后 502。按本轮边界未重启/未杀进程；需用户确认后在独立 PowerShell 终端恢复并 `check_health.py` |
| R-13 | RAGAS 裁判端外部阻塞（DashScope `qwen3.8-flash` 400 突发与慢响应超时） | 20 题 RAGAS 有缺项，不能冻结质量门槛 | 用户 / S | v1：263 次 HTTP 中 153 次 400（152 次集中 19:26）+ 超时，19 条中 14 条含 metric_errors；v2 被用户终止无报告。缺失均保留 missing 不填 0；待外部稳定后另开新 run-id 重跑，不擅自换裁判模型 |
| R-14 | 评估 contexts 口径偏窄：`collect_predictions` 仅取 citation snippet（200 字符片段、仅被引用 chunk） | ContextPrecision/Recall 低分含测量口径成分，不能直接归因为业务检索失败 | S / 后续评估 worker | 后续新 run 评估前明确/补充完整 top-5 chunk 上下文口径（不改旧基线、不据此调业务阈值）；先以 Worker L 报告 §4 证据复核 |

## 7. 验证与测试状态

| 项 | 结果 | 备注 |
|---|---|---|
| 评测策略（2026-12-22 起） | **先冒烟保功能，再扩题做评估优化** | 8 核心 + 8 工具/注入作为合并门禁（只判功能，不设 RAGAS/延迟阈值）；25+25 完整存档，S5 全绿后恢复 |
| 基线 25 题（旧 query_server 后端，08:56–09:01:46） | ❌ **FAIL** | `eval/report.md/.json`：answer_source 全 25 题 None；拒答准确率 100%；引用覆盖 57.1%（FAIL）；检索命中 57.1%（FAIL）；误拒 42.9%（FAIL，Q01/Q05/Q06/Q07/Q13/Q14）；首字 P95 24205ms（FAIL）；请求错误 1。根因：8002 仍跑 RW-003 之前的 query_server 后端 + R-3b 召回 |
| 工具/通用/联网/注入 25 例（旧后端，09:01:55–09:04:25） | ❌ **FAIL（2/25）** | `eval/tool_report.md/.json`：仅 TI02、TI05 通过；TW01/TW02/TW06 返回「服务暂时不可用」；TS02/TS03/TS05 无 web 引用；25 题 answer_source 全 None；根因 RW-003 |
| 精简冒烟 8+8（O3/O4 合并后最新复跑：2026-12-22 11:44–11:48，真实服务 8002，sse） | ✅ **16/16 PASS** | 核心 `eval/smoke_report.md/.json`：8/8（`request_errors=0`、`functional_pass_rate=1.0`、`citation_traceability=1.0`；Q01/Q07/Q11/Q14 带 kb 引用 2/3/5/4 条未误拒；Q16/Q18/Q20 拒答；Q25 general+提醒；记录指标全 100%、false_refusal=0%、first_token_p95=25276ms 仅记录）；工具 `eval/tool_smoke_report.md/.json`：8/8（延迟 p95 5704ms/avg 2492ms 仅记录）；16 项真实 `trace_id`；真实 SSE 冒烟独立取证：`meta → stage(retrieving/reranking/generating) → 135×delta → done`、无 error、3 条 kb 引用、`answer_source=kb`、done 终稿 682 字符≠delta 拼接 649 字符、落库 2 条消息 |
| RW-002 v2 重导（08:33–08:47） | ✅ **12/12 completed** | `temp-files/reimport_rw002_result.json`；库内核对通过（见下一行） |
| RW-002 v2 收口核对（09:37–09:40，只读） | ✅ **11/11 通过 → VERIFIED/CLOSED** | `temp-files/verify_rw002.py` / `temp-files/verify_rw002_result.json`：manifest 21（19 入库 + 2 留测）；Mongo documents 19 全 completed、chunks 1252、users 2；Milvus `fin_chunks_v1` live `count(*)`=1252、chunk_id 集合与 Mongo 完全一致（0 差异）、per-doc 一致（`stats.row_count=1294` 为重导 delete+reinsert 的墓碑，未 compact，只读未处理）；MinIO originals 19、markdown 352（19 normalized.md + 333 images）；6 键 19/19 与 manifest v2 一致；无 manifest 外文档（无额外用户上传内容），2 份留测不在库。首轮核对发现 3 份季报（纯债/增强回报/安心回报 2026年第3季度报告）`title` 为 A 修复前旧值（缺「2026年第3季度报告」后缀）→ 09:32–09:35 临时 import_server 定向重导 3/3 completed（`temp-files/reimport_rw002_title3_result.json`），chunks 26/39/42 不变，重导后 19/19 一致 |
| 离线单测（含 O3/O4/title 加固后 main） | ✅ **751 passed, 78 deselected, 0 failed**（16.60s） | 原 728 + title 加固新增 23 项；A 模块 `tests/processor/import_processor` 281 passed / 5 deselected；集成用例默认 deselect、未执行 |
| O5 分块修复合并 + 全量重导 | ✅ 代码/测试/报告合并 `47019cd`；库内重导完成（11:35）| 19 文档 / **1561 chunks**（A 预估 1561，逐份一致）；Milvus live 1561、stats 1561（14:10 核对，重试墓碑已 compact）；import_tasks 20 全 completed；6 键 19/19 一致；8+8 重导后复跑 16/16；详见 `docs/reports/supervisor.md` |
| O3/O4 合并与验证（11:40–11:55） | ✅ **O3/O4 契约一致、离线全绿、8+8 全绿** | 合并 `dd09d12`（O4）/`14798ba`（O3）/`0daad8b`（D 验证文档）；`g_compliance` 与 `i_general` 事后守卫保留；`stream_guard` 复用既有 `inspect_output`、未新增事件/字段；D 前端核查符合 v1.6（`done` 整条替换、无 toast、徽标规则不变、零代码改动） |
| title 标点归一加固（14:05–14:15） | ✅ **已合并并验证；库内无需重导** | 合并 `d2e3c81`（fix）/`404b567`（test）/`9b35e7a`（docs）；`_prefer_rule_title("…基金-2026年第3季度报告","…基金2026年第3季度报告") == True`，`LLM 标题`/`产品说明书` → False；只读核对 documents=19 全 completed、title 0 漂移、chunks 1561、Milvus live 1561/stats 1561；2 份留测不在库 |
| preflight（12-21 21:06 记录） | ✅ `verdict: OK`（`PASS=30 / INFO=4 / BLOCKED=0 / FAIL=0`） | `docs/reports/preflight.json`；v1.5 合并后未重跑 |
| 新语料导入（重导后终态 2026-12-22 11:21） | ✅ 19/19 completed；reset 后官方 upload 全量导入：documents=19、chunks=1561、Milvus live=1561 | 此前 12-21 导入 1252 chunks；O5 分块后 1561；2 份留测资料概要未导入；users 2 保留 |
| 集成验收 24 项（A1–D5） | 待做（冒烟阶段已过） | 8+8 功能冒烟 16/16 PASS 已覆盖主链路（SSE stage / answer_source / citations / 天气 / 联网 / 注入 / 拒答）；O5 重导后逐项取证与全量 25+25 一起做 |
| RAGAS / 评估优化 | 进行中：P0 已落盘（有外部阻塞） | 纯 RAG20 卷与 P0 修复已合并；RAGAS v1 缺项如实留档；P1 待确认 |
| 纯 RAG20 卷与 P0 裁判修复（2026-12-22） | ✅ **合并并验证** | `eval/phase2/ragas20/`（20 题：P2-Q001..Q014 原样 + Q041..Q046）；`validate_ragas20` PASS（20 份 allowlist，0 holdout 污染）；`run_ragas.py` 硬超时 90s/上限 120s、每指标最多 3 次尝试线性退避、指标级 `metric_errors` 尝试摘要、全局在飞 judge ≤2、missing 不填 0；phase2 tests **21 passed**；全量离线 **847 passed, 78 deselected**；合并 `72d7703`，跨工作树哈希修复 `344d0ec` |
| 纯 RAG20 真实采集 `pure-rag20-v1` | ✅ **20/20 请求成功** | 0 error、20 非空、20 `answer_source=kb`、19 有引用（仅 P2-Q013 0 引用/多产品澄清 bad case，`latency_ms=0`）；服务端延迟 mean 19709.5ms / P50 16676ms / P95 44600ms / max 72397ms；采集前/后/RAGAS 后 8001/8002 均 200 |
| RAGAS 20 题 `pure-rag20-v1` | ⚠️ **有外部阻塞的未完成** | eligible 20、ready/scored 19（Q013 precheck `missing_contexts`）；metric_errors 见下：faithfulness mean 0.458095（observed 5 / 报告内 missing 14；按 20 eligible 缺 15）、answer_relevancy 0.956000（9/10；缺 11）、answer_correctness 0.547398（6/13；缺 14）、context_precision 0.787037（9/10；缺 11）、context_recall 0.647619（10/9；缺 10）；19 条中 14 条含 metric_errors；外部证据 263 次 HTTP：110×200、153×400（152 次集中 19:26）+ 超时；缺失均未填 0、门槛未冻结；v2 尝试被用户终止、无报告；报告 `eval/phase2/reports/ragas/pure-rag20-v1/ragas_report.json/.md`，评分 `eval/phase2/ragas20/runs/pure-rag20-v1/score_rag20.csv`，摘要 `.../baseline_rag20_summary.json/.md` |
| Worker L Q013/延迟/上下文诊断 | ✅ **只读完成并合并** | 合并 `c9bfd25`；Q013 根因：`service.stream_answer` 先调 `dialogue.prepare_turn`，`resolve_products` 对显式两产品返回 `ambiguous_product`，`prepare_turn` 无比较语义判断即早退单选澄清；下游检索/精排已支持多产品；最小修复点在 `dialogue.py`；CR-L-Q013-COMPARE-01 PROPOSED；高延迟 top：Q007/Q012 generation 69–75%、Q009 judge 40%、Q001 rewrite span 含 BGE 冷加载；低上下文首因是评估只取 200 字符 citation snippet；详见 `docs/reports/worker-l-q13-diagnosis.md` |
| 收口服务健康（2026-12-22 约 20:00 后） | ❌ **502 未重启** | `scripts/check_health.py` 对 8001/8002 均返回 502/连接被拒；按边界未重启/杀进程，需用户确认后恢复 |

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
| 已导入文档数（Mongo `documents`） | **20**（阶段收口只读核对：20/20 `completed`） | 原 19 份 + **易方达消费行业股票A资料概要已上传入库**；易方达沪深300ETF联接A资料概要仍未入库；users 3 |
| Mongo `chunks` 数 | **1575**（阶段收口只读核对） | 原 19 份 1561 chunks + 消费行业资料概要 14 chunks |
| Milvus `fin_chunks_v1` | **live `count(*)` = 1575**（阶段收口只读核对） | 与 Mongo chunks 1575 一致；本轮只读验证，未写库/重导 |
| MinIO `finrag-kb` | 桶可用；当前文档含 20 份入库资料 | 本轮收口未修改/重导；精确 prefix 计数不是本次收口前置 |
| chunk 数分布（O5 后） | 目录 md 6；货币概要 11 / 季报 43 / 招募 265；纯债概要 13 / 季报 36 / 招募 308；增强回报概要 14 / 季报 46；安心回报概要 13 / 季报 50；蓝筹概要 12 / 季报 38 / 招募 275；消费行业季报 32；沪深300ETF联接季报 43；中国互联网50ETF概要 10 / 季报 35 / 招募 311 | 合计 1561，与 A 报告 O5 预估逐份一致 |
| 元数据对照 manifest | 原 O5 入库 19/19 已核对一致 | 当前新增消费行业资料概要已出现在 documents；本轮收口只读确认文档/分块数，未重做 20 份 6 键全量对照 |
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
- **title 标点归一加固（2026-12-22 14:10）**：A 的 `_prefer_rule_title` 加固已合并 `d2e3c81`（canonical 标题比较忽略空白/分隔标点但保留括号内容；仅标点差异、前缀、简称+同文档后缀时采用规则标题；无关 LLM 标题仍胜出）。现有 19 份库内数据 6 键已与 manifest 一致，**无需重导**；后续重导遇到带连字符等 LLM 标题时将稳定采用规则标题。下一阶段评估与优化见 `docs/evaluation/roadmap.md`。
- **RAG20 评估资产（2026-12-22）**：`eval/phase2/ragas20/` 使用独立 20 份文档 allowlist manifest（不新增/不改 `source_locks.json`）；P2-Q001..Q014 与 exam25 共享字段原样一致，Q041..Q046 为当前入库证据新题，未占用 holdout P2-Q026..Q040。manifest 文本哈希按 LF 规范化（PDF 用原始字节）以跨 Git 工作树稳定，`checkout_sha256` 记录本地原始字节哈希（`344d0ec`）。
- **RAGAS 裁判外部阻塞（2026-12-22）**：`qwen3.8-flash` 在 v1 运行窗口出现 DashScope HTTP 400 突发（19:26 一分钟 152 次）与慢响应硬超时，导致 14/19 条 metric_errors；已加硬超时（默认 90s、上限 120s）、每指标最多 3 次尝试线性退避、指标级错误捕获与全局在飞 judge ≤2；缺失保持 missing 不填 0，不改 ground truth、不删题、门槛未冻结；v2 重跑被用户终止无报告，证据保留 `pure-rag20-v2/`。后续重跑需新 run-id 并等外部裁判稳定，不擅自换裁判模型。
- **评估 contexts 口径（Worker L 发现）**：`collect_predictions` 的 `retrieved_contexts` 只来自 citation snippet（200 字符截断、仅被引用 chunk），RAGAS ContextPrecision/Recall 低分含测量口径影响；后续评估需明确/stage 完整 top-5 chunk 口径，不以 partial 指标直接调业务阈值。
- **历史工作区异常记录（2026-12-22 11:40）**：`pyproject.toml` 曾短暂移位后按 git 恢复；Phase 2 工作树未复现，本轮 `git diff --check` 与测试均正常。

## 11. Phase 2：契约 v2.0、身份/持仓/多轮/模拟人工与评估预备（2026-12-22）

### 11.1 合并与 Orca 记录

- Run：`run_0032d3a0d409`；Phase 0 契约/共享层/任务书 `0cc7f1a2ff35ff8e5a4a6879003d92fdee9bec2d`。
- E `ctx_80c1a96b230c`：实现 `54420e5`、报告 `0cd190b`，合并 `1aa40de`。
- F `ctx_966f7a5a593b`：实现 `42fdb4d`、报告 `ed599e1`，合并 `ac39246`。
- G `ctx_4729e15d7b0b`：实现 `a06f7c0`、报告 `2eaffeb`，合并 `cfd2fd9`。
- H `ctx_97cb4731dd34`：实现 `dbc635f`、报告 `d16f886`，合并 `6e68eb6`。
- 四路所有权 diff 均只含任务书路径，无越界、无新增 CR；旧 A/B/C/D 分支/工作树未复用。
- 集成修复 `7d7f4c4`：Mongo holdings 投影混用 inclusion/exclusion 改为只包含 `fund_code`；
  H Langfuse observations 显式请求 metadata 字段，并把可变 smoke report 从不可变源锁移除。

### 11.2 交付

- 匿名 guest：`finrag_guest` HttpOnly UUID cookie、`guest:<uuid>` owner、独立会话 CRUD、固定登录提示；
  登录/guest 隔离，导入服务仍 admin-only。
- 三账号与 holdings：`admin` 无持仓、`user` 三只、`user2` 无持仓；内部 `account_id` 不进入任何公共响应/DOM。
- 多轮：Mongo `dialogue_state`、9 类槽位、管理费→托管费→风险继承、缺产品/多产品/份额/重名区县澄清与恢复。
- 模拟人工：关键词优先级、情绪非强制建议、点击才建单、模拟客服卡片、ticket/context/内部 account_id；SSE handoff 正常 done。
- 基金链接：仅登录未持有基金生成 `/mock/fund/{code}`，已持有/guest 无链接，未知 code 404。
- Langfuse：trace metadata、ticket observation 在 v2.0 已真实写入；**v2.1 起赞踩不再写
  `user_feedback` score**，只保留页面/Mongo 状态（旧 v2.0 说明已被 v2.1 取代）。
- 评估预备：`eval/phase2/` 40 核心 / 35 工具边界 / 36 功能规格，RAGAS 与 Langfuse 导出默认 dry-run，不覆盖旧集。

### 11.3 验证

- `uv run pytest -m "not integration" -q` → **798 passed, 78 deselected**。
- `uv run pytest eval/phase2/test_phase2_eval.py -q` → **11 passed**；Node 旧行为套件 **9 passed**。
- `scripts/check_health.py` → 8001/8002 均 OK；原 8 核心 **8/8 PASS**、8 工具/注入 **8/8 PASS**。
- 独立实机脚本 28 项 → **28/28 PASS**：guest/隔离、三角色 holdings、selected、状态不泄漏、多轮、
  澄清恢复、关键词/点击 handoff、负面不自动建单、拒答不转人工、fund_links/mock、赞踩不写 score、
  trace metadata/ticket metadata。脚本与结果不提交，只保留脱敏摘要。
- 数据：19 份文档 / 1561 chunks / Milvus live 1561 未重导；幂等 seed 新增 `user2`、内部 account_id
  和 3 条 demo holdings。未运行全量 25+25、RAGAS `--run`、真实 Langfuse 批量导出。

### 11.4 新踩坑

- Mongo projection 不能同时写排除字段和包含字段；FakeCollection 需锁定投影形状，真实 Mongo 已回归。
- Langfuse SDK 5.x `observations.get_many` 默认只返回 core/basic，导出 metadata 必须显式传
  `fields=...metadata...`；嵌套 `slots` 在真实 OTEL metadata 中会表现为 `slots.*`。
- `smoke_report.*` 是运行产物，不能充当不可变源锁；H 校验只管 11 个不可变数据/代码/归档文件。

## 12. v2.1：强制规范化重写与赞踩边界（2026-12-22 收尾）

### 12.1 提交与裁决

- 从 `C:/Users/20165/orca/workspaces/finance-rag-cs/worker-e-dialogue` fetch
  `feat/dialogue-intent-slots`；`main..FETCH_HEAD` 仅 `f1133b0`，23 文件均在 E 所有权内。
- 当前 `main` 保留用户既有 `0a71401`（exam25 CSV 资产，不修改）；在其上 cherry-pick：
  `19f8097 feat(query_processor): always-on normalized query rewrite with fast path`。
- CR-E-REWRITE-01 **APPROVED**，契约 v2.1 提交 `b076c26`。
- 赞踩清理提交 `b2bb224`：query_server 不再 import/调用 feedback Langfuse bridge，反馈接口只写
  Mongo `messages.feedback`；页面赞踩、归属校验和刷新恢复保留。
- 真实三轮验收发现重写超时回退会丢掉已知产品槽，导致“那托管费呢”误判无依据；修复提交
  `2ecf6b7`：失败回退改为对 `normalized_question` 做确定性产品/费用槽补全，保持非空且不添事实。
  v2.1 契约同步明确“回退可使用已知槽补全，不能丢上下文”。

### 12.2 验证结果

- 全量离线：**814 passed, 78 deselected**；无 integration / 全量 25+25。
- 服务用独立 PowerShell 重启，`check_health.py` 8001/8002 均 OK。
- 原核心 8：**8/8 PASS**；原工具/注入 8：**8/8 PASS**（最终代码复跑）。
- Phase2 临时运行验收：**28/28 PASS**；`feedback_api_success` 后真实 Langfuse
  `user_feedback` 查询为 0，其他 guest/持仓/多轮/转人工/基金链接/metadata 全部通过。
- v2.1 方言/安全实机：
  - 「呢只蓝筹A管理废几多？」→ normalized/rewritten 含“易方达蓝筹精选混合A/管理费”，
    `rewrite_reason=dialect`、`rewrite_skipped=false`、2 条引用；首 delta 10.48s、总 10.96s（仅记录）；
  - 「听日深圳嘅天气点样？」→ rewritten 明确“明天深圳”，intent/answer_source=weather；
  - 蓝筹管理费→“那托管费呢？”均带引用，slots 保持 `005827 / 托管费 / R4`；
  - 转人工仍创建模拟工单/CS-1024；投资建议、收益承诺、注入均拒答且 `rewrite_skipped=true`；
  - no-history product_qa trace 含完整 8 个 v2.1 metadata 字段，`rewrite_skipped=false`。

### 12.3 下一步入口

仍不在本轮执行：全量 25+25、RAGAS `--run`、真实 Langfuse 批量导出；`eval/phase2` 未由本轮修改。
赞踩不再产生新的 score，评估数据只能使用回答/引用/人工标准或显式评测结果，不能把 UI 赞踩当标签。

## 13. 评估阶段前收尾与 Worker I 启动准备（2026-12-22）

- 评估依赖：`ragas==0.4.4` 加入默认 `eval` 依赖组并锁入 `uv.lock`；`import ragas`、
  H `run_ragas.py --help`、exam25 dry-run 均通过；OpenAI 3.74.1/LangChain Core 1.9.6 无需升级。
- 契约 v2.2：Langfuse 原生 `user_id/session_id` 通过 SDK 官方 `propagate_attributes` 写根 trace
  顶层字段，同时保留 metadata；仅观测变更，不改 API/SSE/前端；赞踩仍不写 score。
- 真实观测：user 与 guest 两条 product_qa trace 的原生 user/session 均匹配，v2/v2.1 metadata
  全保留。脱敏 trace 前缀与字段见 `docs/reports/supervisor.md` 本轮记录。
- 全量离线：**816 passed, 78 deselected**。
- `docs/team/worker-i.md` 已写：固定 run-id `baseline-v22-20261222`，先由 I 修正
  `functional_cases` 的旧赞踩 score 期望，再运行 exam25 25 题采集、14 题 RAGAS、行为基线与
  score CSV；禁止改 frozen/ground_truth/业务代码/服务进程，不跑旧 25+25。

## 14. 评估基线首轮：exam25 / RAGAS / bad cases（2026-12-22）

### 14.1 合并与产物

- Worker I dispatch `ctx_b0f14df9aa15`；实现/产物 `97401ab`、报告 `98b980a`；合并 `6361df9`。
- 采集服务版本：`056dc6b`；run-id：`baseline-v22-20261222`。
- 预测与评分表：
  `eval/phase2/exam25/runs/baseline-v22-20261222/{predictions.jsonl,predictions.csv,score_25.csv,baseline_summary.json/.md}`。
- 有效 RAGAS：
  `eval/phase2/reports/ragas/baseline-v22-20261222/ragas_report.json/.md`。
- 错误绑定 core27 的入口尝试单独留证：
  `eval/phase2/reports/ragas/baseline-v22-20261222.invalid-attempt-core27/`，不进入基线。
- `functional_cases` F029–F032 已改为“赞踩仅 Mongo/页面、无评估数据、无 Langfuse score”，
  F031 增 v2.2 原生 user/session；未改 ground truth/题面/frozen 源锁。

### 14.2 结果

- 采集：25/25 HTTP 成功、0 error；9 拒答、16 正常回答；14 answerable 非空，13 有引用，Q013 0 引用。
- 行为基线：11 条非 RAGAS（拒答/天气/闲聊）**11/11**。
- 服务延迟（25 题，仅记录）：mean 13887.2ms、P50 11653ms、P95 35056ms、max 43438ms。
- RAGAS：eligible 14、ready/scored 13、missing_contexts 1；
  - Faithfulness：0.337500（observed 6，报告 missing 7）
  - AnswerRelevancy：0.904067（13/0）
  - AnswerCorrectness：0.607999（6/7）
  - ContextPrecision：0.632479（13/0）
  - ContextRecall：0.666117（13/0）
- `IncompleteOutput/InstructorRetry` 导致 Faithfulness 7 条、AnswerCorrectness 7 条缺项；不得把
  missing 当 0 分，也不得把当前 partial 均值当最终门槛。
- Langfuse 只做三条 root 抽样（Q001/Q013/Q024）：原生 user/session 与 metadata 均存在；
  本轮无批量导出文件。完整抽样见 baseline_summary。

### 14.3 Bad cases 与优化优先级（仅建议，未改业务）

1. **P0 评估器完整性**：Q002/Q006/Q007/Q009/Q011/Q012/Q014 的
   Faithfulness/AnswerCorrectness 结构化输出/重试缺项，须先提升裁判调用/重试/模型配置使
   metrics 可完整比较；不得以缺项驱动业务调参。
2. **P1 P2-Q013**：两产品费用/风险比较误入“多只基金请选一只”澄清，0 引用。
   建议检查多产品比较槽位/澄清策略；在契约允许的澄清 vs 比较回答边界明确后再修复。
3. **P2 完成评分后的检索/生成质量**：当前 ContextPrecision 0.632、ContextRecall 0.666、观测到的
   Faithfulness 0.338，先在完整评分下按题归因检索/分块/生成，暂不冻结或放宽门槛。
4. **P3 延迟**：P95 35.1s、最大 43.4s，待功能/质量 baseline 固定后再分析 rewrite/RAG/生成耗时。

## 15. v2.3 未登录访问策略（Worker J）合并与真实验收

### 15.1 合并

- 契约/任务书：`f370336`；Worker J 实现 `d38b396`、报告 `60cc240`，合并 `7400d77`。
- 所有权只含 `processor/query_processor/**`、`web/query_server/**`、对应 tests 与本报告；
  未改 contracts/config/utils/scripts/eval/phase2/data；无 CR。
- 最终离线 **847 passed, 78 deselected**；phase2 脚本 11 passed、validate PASS、Node 10/10。

### 15.2 真实服务

- 旧 PID 文件只记录 venv shim，实际 uvicorn 子进程仍占用端口；日志出现 10048 bind 失败。
  Supervisor 按端口+命令行核验后终止旧 uvicorn（PID 16192/16744），重新启动后新监听为
  8001/33480、8002/38624，健康 OK，确认为 v2.3 代码。
- 原 8+8：**16/16 PASS**（登录 user 路径）。
- v2.3 三角色专项 **11/11 PASS**：
  - guest `/` 200；guest weather SSE 发送一次固定登录文案、无 error、无
    weather/generating/web_search stage、无 weather/generation/rewrite span；
  - guest 请求体伪造 `is_authenticated=true` 仍被能力门拦截；
  - guest general/small_talk sync 均 `login_required=true`/`answer_source=login_required`、
    refused=false/citations=[]；Message/Mongo/刷新后的 GET 一致；
  - guest product_qa 正常引用且普通登录提示一次；guest 投资建议拒答与转人工工单不变；
  - user/user2/admin 天气/通用/闲聊正常，`login_required=false`；
  - user holdings=3、user2/admin=0；user 未持有基金链接保留。
- 更新后的 Phase2 全量实机脚本 **28/28 PASS**，覆盖 guest RAG、状态/多轮、澄清、转人工、
  fund_links/mock、feedback score absent、metadata/ticket，以及 v2.3 guest greeting 登录门。
- 前端中性登录卡/同标签页 `/login?service=query` 由 Node fixture 锁定：无红标/引用/fund_links/
  赞踩，guest 才触发，user/user2/admin 与旧消息不误触发。

## 16. Phase 2 收口与后续入口（2026-12-22）

### 16.1 已完成

- 契约 v2.3：匿名 guest、三账号/内部 account_id、holdings/selected、`dialogue_state`/9 类槽位/
  澄清、情绪与模拟转人工、基金链接/mock 页、always-on 规范化重写/O4 同文复用、Langfuse 原生
  user/session、v2.3 guest 能力门与中性登录卡。
- 赞踩仅更新 `messages.feedback` 供页面/刷新，不写 Langfuse score、不进入评估数据。
- 评估预备与首轮 baseline：`baseline-v22-20261222`，25/25 请求成功、行为 11/11；
  RAGAS partial 结果与 bad cases 见 §14。
- 最终验证：全仓离线 **847 passed, 78 deselected**；8+8 **16/16**；Phase2 **28/28**；
  v2.3 三角色专项 **11/11**；Node 10/10；`validate_data` PASS。

### 16.2 当前运行与数据状态

- MongoDB：20 documents 全 completed、1575 chunks；消费行业资料概要已入库，沪深300联接概要未入库。
- Milvus `fin_chunks_v1` live 1575，与 Mongo 一致；MinIO 与四件套可用，本轮只读核验。
- 8001/8002 健康运行：PID 33480/38624，独立隐藏 PowerShell；不占 Orca worker terminal。
- 评估依赖：RAGAS 0.4.4，eval 默认依赖组；本地 BGE-M3 用于 embedding，须保持串行锁。
- 最新有效 worker：I/J 均 succeeded；无 in_progress；A–J 分支/工作树冻结保留，不复用。

### 16.3 已知问题与风险

- P2-Q013：多产品费用/风险对比误入“多选一只”澄清，0 引用。
- RAGAS 7 条 `IncompleteOutputException`/`InstructorRetryException`；Q013 为 missing_contexts；
  缺项不填 0，当前 partial 指标不能冻结为质量门槛。
- 延迟 P95 35.06s、最大 43.44s，未见性能突破前不做新阈值。
- GitHub push 偶发 502/连接重置，失败后重试并记录；服务依赖独立 PowerShell 保持，
  `scripts/.pids` 可能记录 venv shim 而非实际 uvicorn PID，运维时须核对端口监听。
- RAGAS 通过共享本地 BGE-M3 并发评分时缺乏保险会造成显存/重入问题，必须串行锁或单并发。

### 16.4 评估优化待办（本轮不执行）

1. **P0**：修 RAGAS 裁判完整性；建立纯 RAG 20 题评分卷（14 现有 + P2-Q041..P2-Q046），
   使用 qwen3.8-flash/本地 BGE-M3、90–120s 硬超时、有限重试，失败留 missing。
2. **P1**：修复 Q013 多产品对比/澄清边界；先做只读根因诊断，再另派 worker 改业务。
3. **P2**：在完整 20 题评分稳定后，按题归因检索/分块/生成质量问题，单变量修改复测。
4. **P3**：完成质量基线后优化 RAG/重写/生成延迟。
5. Backlog：O6 双进程 BGE-M3、Neo4j GraphRAG 后续演进。

可执行计划、所有权、命令与回滚原则见 `docs/evaluation/phase2-plan.md`。

## 17. 评估优化 P0：纯 RAG 20 题、P0 裁判修复与 Q013 诊断（2026-12-22）

### 17.1 合并与产物

- 任务书：`eabb518`（`docs/team/worker-k.md`、`worker-l.md`）；K dispatch `ctx_f021f0436d22`，
  L dispatch `ctx_6f6e52da38f8`，均 `claude` / `deepseek-flash[1m]` / `high`。
- Worker K：实现/产物 `f065237`、报告 `4e9238c`，合并 `72d7703`；所有权仅 `eval/phase2/**`
  与 `docs/reports/worker-k-eval-p0.md`，无越界、无 CR。
- Worker L：报告 `58e44ab`，合并 `c9bfd25`；所有权仅 `docs/reports/worker-l-q13-diagnosis.md`
  与 `docs/change-requests/worker-l-q13-diagnosis.md`，无代码/数据改动。
- Supervisor 集成修复 `344d0ec`：RAG20 manifest 文本哈希按 LF 规范化（PDF 原始字节），
  修复 main 与工作树 checkout 行尾不同导致校验失败；`validate_ragas20` PASS。
- 考卷与产物：
  - `eval/phase2/ragas20/{exam_20.jsonl,exam_20.csv,exam_20_ragas.jsonl,manifest.json,README.md}`；
  - `eval/phase2/ragas20/runs/pure-rag20-v1/{predictions.jsonl,predictions.csv,score_rag20.csv,baseline_rag20_summary.json/.md,http_evidence.json}`；
  - `eval/phase2/reports/ragas/pure-rag20-v1/ragas_report.json/.md`；
  - `eval/phase2/ragas20/runs/pure-rag20-v2/`（被用户终止的尝试证据，无 RAGAS 报告，不覆盖 v1）。

### 17.2 20 题卷与采集

- 20 条全部 answerable/product_qa/refused=false/kb：P2-Q001..Q014 原样取自已冻结 exam25；
  P2-Q041..Q046 六条新增（消费概要费用/范围基准、蓝筹费用、纯债申赎费、增强回报范围基准、
  货币销售服务费），qwen-plus 仅据 `reference_contexts` 生成参考答案 6/6 ok，curated 对照一致；
  方案校验无 holdout ID/题面污染；20 份 allowlist 与只读 Mongo documents=20/chunks=1575 一致，
  沪深300联接概要未入库且未被引用。
- `pure-rag20-v1` 真实采集（8002，user）：20/20 请求成功、0 error、20 非空、
  20 `answer_source=kb`、19 有引用（仅 P2-Q013 0 引用，为多产品比较误入单选澄清）；
  服务端延迟 mean 19709.5ms / P50 16676ms / P95 44600ms / max 72397ms；采集前/后/RAGAS 后
  健康检查 8001/8002 均 200 OK。

### 17.3 RAGAS v1（外部阻塞）与 P0 修复

- 裁判 `qwen3.8-flash` + 本地 BGE-M3；硬超时默认 90s（上限 120s）、每指标最多 3 次尝试
  线性退避、指标级 `metric_errors`（error_type/attempts/attempt_error_types）、全局在飞 judge
  ≤2、SDK 内部重试关闭；缺失保持 missing 不填 0、不删题/指标、不改 ground_truth、门槛未冻结。
- eligible 20、ready/scored 19（Q013 precheck `missing_contexts`）：
  - faithfulness 0.458095（observed 5 / 报告内 missing 14；按 20 eligible 缺 15）
  - answer_relevancy 0.956000（9/10；按 eligible 缺 11）
  - answer_correctness 0.547398（6/13；按 eligible 缺 14）
  - context_precision 0.787037（9/10；按 eligible 缺 11）
  - context_recall 0.647619（10/9；按 eligible 缺 10）
- 外部阻塞：v1 运行日志 263 次 HTTP（110×200、153×400，152 次集中在 19:26 一分钟内）+
  慢响应硬超时（Q044/Q045 等）；19 条中 14 条含 metric_errors。v2 复用 v1 预测、
  120s/并发≤2 重跑，被用户约 20:00 终止（131 次 HTTP：128×200、3×400），无报告落盘；
  不作为评分结果。

### 17.4 Worker L 诊断摘要（只读）

- **Q013 根因**：`service.stream_answer` 在进入 LangGraph 前调用 `dialogue.prepare_turn`；
  `dialogue.resolve_products` 对显式两产品返回 `ambiguous_product`，`prepare_turn`
  （`dialogue.py:864-886`）未判断显式比较语义即早退单选澄清（`shortcut=True`、0 引用、
  latency 0）；下游 `c_retrieve`/`d_rerank` 已有两产品召回与分产品 round-robin。
- **最小修复方案**：在 `dialogue.py` 多产品澄清分支前增加显式多产品客观比较判定
  （显式命中≥2 目录基金 + 明确比较语义），命中时不早退、保留原问题与两产品槽，
  仍保留缺产品/持仓多选/份额歧义/恢复澄清；建议更新 `test_dialogue_v2.py:182-185` 旧断言并补
  测试矩阵；契约口径见 CR-L-Q013-COMPARE-01（PROPOSED，不改 API/SSE 字段）。
- **高延迟**：top 4 中 Q007/Q012 generation 占 69%/75%，Q009 evidence_judge 占 40%，
  rewrite 在 top 题稳定 2s 超时回退；Q001 rewrite span 15.4s 推断为 BGE 冷加载预取阻塞；
  检索合计 <5%。P3 方向：生成/judge 输入、rewrite 超时与 BGE 预热、冷热态分开统计。
- **低上下文**：评估 `retrieved_contexts` 只取 citation snippet（`make_snippet` 200 字符、
  仅被引用 chunk），Q009/Q006/Q010/Q007 等低分很可能主要来自截断/仅引用；次要候选含
  `soft_filter_merged_unfiltered` 其他产品补充命中、Q009 section_path 漂移、Q012 900-token
  截断。待完整 20 题评分/新 contexts 口径复核，不在本轮调阈值。

### 17.5 验证与当前待办

- `validate_data.py` PASS；`validate_ragas20.py` PASS；`pytest eval/phase2/test_phase2_eval.py -q`
  **21 passed**；全量离线 `pytest -m "not integration" -q` **847 passed, 78 deselected**。
- 旧 exam25/首轮 baseline/`source_locks.json`/`phase2_manifest.json`/`data/seed/manifest.json`
  未改动。
- 收口时 `scripts/check_health.py` 对 8001/8002 返回 502/连接被拒；本轮未重启/杀进程，
  需用户确认后在独立 PowerShell 恢复。
- 待裁决/确认：CR-L-Q013-COMPARE-01（显式多产品客观对比 vs 单选澄清边界）与是否进入 P1
  业务修复；P0 完整 20 题 RAGAS 待外部裁判恢复后以新 run-id 重跑（并明确 contexts 口径）。
