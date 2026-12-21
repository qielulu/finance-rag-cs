# 开发进度 · finance-rag-cs（易方达基金智能客服）

> 本文件由 Supervisor 在 `main` 单独维护，每完成一个合并 / 裁决 / 状态变化即更新，只写状态、索引与操作，不复制 PRD 正文、不写任何密钥或真实凭据。

## 1. 顶部快照

| 项 | 值 |
|---|---|
| 最后更新时间 | 2026-12-21（Phase 2：B/C/D v1.4 已合并复验；契约 v1.4 落地；待契约 v1.5 外部工具与通用问答） |
| 当前阶段 | **方向 C「易方达单公司」**（8 只易方达产品 + 产品目录，21 份语料）；Phase 2 集成验收进行中 |
| main HEAD | 合并链：A `6904179` → B `449237f` → C `5204c56` → D `aafad4f` → B(P2) `7a46ab2` → C(P2) `7751bac` → D(P2) `b6f5e7c` → B(v1.4) `21b8b35` → C(v1.4) `c0f4568` → D(v1.4) `8f4d058`；契约 v1.3 `421a094`、v1.4 `6dc1f59`；本轮收尾提交见 `git log -1` |
| origin/main 同步状态 | 已推送 `origin/main`（推送遭遇 502 时重试并在 `docs/reports/supervisor.md` 记录；以 `git rev-parse HEAD origin/main` 一致为准） |
| 一句话现状 | 四分支（含 Phase 2 / v1.4）已合并；Langfuse 已打通（C7 关闭）；19 份易方达语料已入库（1252 chunks）；B 的 SSE `stage` 已实现、C/D 页面已按 v1.4 改版（D 前端可消费 stage，但 query_server SSE 转发 stage 仍待补）；全量离线 534 passed / 10 failed（均 A · RW-002 v2 待返工）；新发现全量语料下检索召回问题（待 B 优化） |

## 2. 环境与配置状态（只写键名与是否就绪，不含值）

| 项 | 状态 | 说明 |
|---|---|---|
| 本机 VM `192.168.10.50` MongoDB :27017 | ✅ 就绪 | `finance_rag`；`users` 2 人保留 |
| 本机 VM MinIO :9000 | ✅ 就绪 | 桶 `finrag-kb`（`originals/` `markdown/`） |
| 本机 VM Milvus :19530 | ✅ 就绪 | collection `fin_chunks_v1`（pymilvus 3.0.5）；不触碰旧 `kb_chunks` |
| 本机 VM Langfuse :3000 | ✅ 就绪 | 用户已填 `LANGFUSE_PUBLIC_KEY` / `LANGFUSE_SECRET_KEY` / `LANGFUSE_TRACE_URL_TEMPLATE`（占位符已清除）；`auth_check=True`；真实 trace 已产出 |
| 本地 BGE-M3（RTX 5060, cuda:0, fp16） | ✅ 就绪 | torch 2.11.0+cu128；dense 1024 + sparse |
| DashScope LLM / Rerank | ✅ 就绪 | `qwen3.8-flash`、`qwen3.7-text-rerank`；`OPENAI_API_KEY` 由 shell `QWEN_API_KEY` 回退展开 |
| MinerU API v4 | ✅ 就绪 | `MINERU_API_TOKEN` 已填；19 份真实导入通过 |
| `.env` 必填键 | ✅ 齐全 | 59 键与 `.env.example` 一致；无占位符（除 `OPENAI_API_KEY` 行保持 `${{QWEN_API_KEY}}`，由 settings 回退） |
| preflight | ✅ `verdict: OK` | `PASS=26 / INFO=4 / BLOCKED=0 / FAIL=0`（`docs/reports/preflight.json`） |
| 端口 | ⚠️ 用户旧进程占用 | 8001/8002 当前为用户早前启动的进程（未结束）；临时验证用 8011（导入）/8022（检索）后已停止 |

## 3. 分支与报告索引

| Worker | 分支 | 分支 HEAD（最新评审） | 已 push | 越界文件 | 验收清单 | 合并状态 | 合并 commit | 报告 |
|---|---|---|---|---|---|---|---|---|
| A · import-processor | `feat/import-processor` | `07fe4d9`（待 RW-002 v2 返工） | ✅ | 无 | 原 23 份语料下 17/17；新语料下元数据偏差 + 离线单测 10 失败 → RW-002 v2 | ✅ 已合并 | `6904179` | `docs/reports/import-processor.md` |
| B · query-processor | `feat/query-processor` | `0fb4972`（v1.4 已合并） | ✅ | 无 | 离线 **199**；v1.4 `stage` 事件已实现并复验（真实 CLI stream 顺序 `meta→retrieving→reranking`）；待 v1.5（通用/天气/联网/注入） | ✅ 已合并 | `449237f` / P2 `7a46ab2` / v1.4 `21b8b35` | `docs/reports/query-processor.md` |
| C · import-server | `feat/import-server` | `24b32f2`（v1.4 已合并） | ✅ | 无 | 离线 **84**；RW-001 VERIFIED；v1.4 导入页改版/品牌/上工作台+下全宽列表/无空粉条/省略+操作列/自定义确认 已复验 | ✅ 已合并 | `5204c56` / P2 `7751bac` / v1.4 `c0f4568` | `docs/reports/import-server.md` |
| D · query-server | `feat/query-server` | `afa7937`（v1.4 已合并） | ✅ | 无 | 离线 **32**（含 Node 6）；v1.4 品牌/示例/user 隐藏徽标/admin 保留/气泡确认/前端 stage 消费 已复验；**query_server SSE 转发 stage 未实现（待 v1.5）** | ✅ 已合并 | `aafad4f` / P2 `b6f5e7c` / v1.4 `8f4d058` | `docs/reports/query-server.md` |

## 4. 契约版本与 CR 裁决台账

当前契约版本：**v1.4**（`contracts/`：`data-model.md` `api.md` `ui-spec.md` `CHANGELOG.md`）

| CR / 变更 | 提出人 | 内容摘要 | 裁决 | 影响文件 | 执行 commit / 返工 | 需谁返工 |
|---|---|---|---|---|---|---|
| CR-1 | A | `delete_document` 是否删 `originals/{doc_id}/` | APPROVED：双保险幂等清理；主责在 import_server | `api.md` §2.1、`data-model.md` §5 | `421a094` | 无 |
| CR-001 | C | `originals/` 清理归属 | APPROVED（同 CR-1） | 同上 | `421a094` | 无 |
| CR-2 | A | `effective_date` 未知值 `null` vs `""` | APPROVED：统一 `""` | `api.md` §2.1、`data-model.md` §2.2 | `421a094` | C：RW-001 ✅ VERIFIED |
| CR-002 | C | 重导入是否加二次确认 | REJECTED：仅删除需确认 | `ui-spec.md` §3.4 | `421a094` | 无 |
| CR-003 | C | 上传 0 文件错误文案 | REJECTED：保持 PRD 04 原文 | 无 | — | 无 |
| CR-QS-01 | D | 会话标题截断规则 | APPROVED：>24 字取前 24 + `…` | `data-model.md` §2.5 | `421a094` | 无 |
| CR-QS-02 | D | 检索页文案与 PRD 05 §9 不一致 | APPROVED：以 PRD 05 §9 为准 | `ui-spec.md` §4 | `421a094` | 无 |
| **v1.4** | 用户 / Supervisor | 方向 C 品牌统一「易方达基金智能客服」；import/retrieval 页面规则；SSE `stage` 事件；示例问题易方达 8 只产品 | 已冻结 | `ui-spec.md`（§0 品牌、§2、§3、§4）、`api.md`（§2.2、§3.3、§3.4）、`data-model.md`（版本号）、`CHANGELOG.md` v1.4 | 本轮收尾提交 | B（stage）、C（导入页改版）、D（检索页改版）、A（RW-002 v2） |

返工单：

| 返工单 | 对象 | 内容 | 文件 | 状态 |
|---|---|---|---|---|
| RW-001 | import-server（C） | 新建文档 `effective_date` 初始值 `None` → `""`；详情序列化恒为字符串 | `docs/rework/import-server.md` | ✅ **VERIFIED / 关闭**（合并 `7751bac`，84 passed） |
| RW-002 v2 | import-processor（A） | 新语料（21 份）元数据偏差：`product_name` 3 份、`risk_level` 4 份、产品目录 md 4 键、`effective_date` 8 份（中文数字日期/文档日期优先）；离线单测适配（旧语料硬编码 + Langfuse 配置隔离）；旧 23 份语料的 RW-002 条目作废 | `docs/rework/import-processor.md` | TODO |

## 5. 任务清单

| # | 任务 | 负责方 | 前置条件 | 执行入口 / 命令 | 完成判据 | 状态 |
|---|---|---|---|---|---|---|
| 1 | B/C/D Phase 2 增量合并 + RW-001 复验 | Supervisor | 分支已 push | `git merge --no-ff origin/feat/<x>` + 离线单测 | 合并 `7a46ab2`/`7751bac`/`b6f5e7c`；RW-001 VERIFIED | DONE |
| 2 | Langfuse 预检与真实 trace | Supervisor | 用户已填 key | `uv run python scripts/preflight.py`；B `test_integration_components.py -k real_langfuse`；admin 提问 | verdict OK；真实 trace_id/trace_url；C7 关闭 | DONE |
| 3 | 写 `scripts/reset_kb.py` 并清库 | Supervisor | 用户确认清空 | `uv run python scripts/reset_kb.py --yes` | documents/tasks/chunks/conversations/messages=0；Milvus 0；users 保留；旧库未动 | DONE |
| 4 | 导入新语料 19 份（留 2 份） | Supervisor | 清理完成；real import_server（临时端口 8011） | 上传 API + 轮询 tasks | 19/19 completed；chunks=1252 = Milvus 1252；元数据对照 | DONE |
| 5 | 契约 v1.4 + 共享层品牌 | Supervisor | — | 编辑 `contracts/`、`web/common/static/*` | `CHANGELOG.md` v1.4；登录页品牌易方达 | DONE |
| 6 | eval 25 题重写 + README 更新 | Supervisor | 新 manifest | `eval/questions.jsonl`、`README.md` | 14/3/2/4/1/1；覆盖 8 只产品 + 目录题 | DONE |
| 7 | Worker A 返工 RW-002 v2 | Worker A | `git merge origin/main` | 修 `c_metadata.py` 规则 + 单测适配 + 重导入受影响文档 | 元数据与 manifest v2 一致；离线单测全绿；`RW-002 RESOLVED` | TODO |
| 8 | Worker B：SSE `stage` 事件（v1.4） | Worker B | `git merge origin/main`（契约 v1.4） | `processor/query_processor` 在 retrieving/reranking/generating 前发出 `{"type":"stage",...}`；测试 | 事件按契约发出/best-effort；不改变 meta/delta/done/error；离线单测全绿 | DONE（`21b8b35`，199 passed） |
| 9 | Worker C：导入页改版（v1.4） | Worker C | `git merge origin/main` | 品牌「易方达基金智能客服」/title/logo；「上导入工作台、下全宽文档列表」；自定义删除确认；更新品牌断言测试 | 页面符合 ui-spec v1.4；离线单测全绿（含品牌断言） | DONE（`c0f4568`，84 passed） |
| 10 | Worker D：检索页改版（v1.4） | Worker D | `git merge origin/main`；B 的 `stage` 事件合并后联调 | 品牌/欢迎语/示例问题；等待中显示 `stage` 进度；user 不渲染拒答徽标（admin 保留）；会话删除锚定小气泡确认（不用原生 confirm）；忽略未知 stage/event；转发 `stage`（若 query_server 需要）；更新品牌断言测试 | 页面符合 ui-spec v1.4；离线单测全绿；SSE `stage` 在页面可见 | DONE（`8f4d058`，32 passed）；**遗留：query_server 转发 stage 待 v1.5** |
| 11 | 重启 8001/8002（当前为旧进程）并集成验收 A1–D5 | Supervisor | 7–10 合并；用户同意重启其旧进程 | `scripts/stop_all.ps1` / `start_all.ps1` 或按 README | 24 项验收逐项有证据 | TODO |
| 12 | Supervisior 复验 RW-002 v2 并重导受影响文档 | Supervisor | Worker A RESOLVED | 重新导入受影响文档并复核 Mongo/Milvus | `VERIFIED`；chunks/Milvus 一致 | TODO |
| 13 | 跑 `eval/run_eval.py`（25 题） | Supervisor | 服务以新代码运行、19 份语料已入库 | `uv run python eval/run_eval.py` | 指标达 PRD 13.2 阈值；`eval/report.md/.json` | TODO |
| 14 | 最终交付（README、supervisor 最终报告） | Supervisor | 11–13 完成 | `docs/reports/supervisor.md` Phase 2/3 | 交付清单与演示步骤可复现 | TODO |

## 6. 未解决阻塞与风险

| # | 现象 | 影响 | 负责方 | 解除条件 / 绕过方式 |
|---|---|---|---|---|
| ~~R-1~~ | Langfuse 占位符 | — | 用户 | ✅ **已关闭**（用户已填 key；preflight auth_check=True；真实 trace 已验证；C7 关闭） |
| R-2 | RW-002 v2：新语料元数据偏差（product_name 3、risk_level 4、目录 md 4 键、effective_date 8） | 页面筛选（权益类/R4、固收类/混合类）与产品名自动聚焦、元数据展示；已入库数据需重导受影响文档 | Worker A | 按 `docs/rework/import-processor.md` 修复 + supervisor 重导复核 |
| R-3 | 契约 v1.4 页面/事件改动未落地 | ~（已基本关闭）D 的 query_server SSE 尚未转发 `stage`，真实链路页面只显示「正在思考…」直到首个 delta | D | v1.5 任务中补齐 stage 转发（含 weather/web_search stage）；B 已发出、D 前端已能消费 |
| R-3b | 新语料全量后检索召回问题：「易方达货币A的基金代码、管理费和托管费」hybrid top30 不含概要费用表 chunk → judge 判不足 → `no_evidence` | eval/验收可答题可能误拒；影响 Q01 等费率题 | B（优化） | 提高召回/融合或查询改写/精排策略；纳入 eval 基线（RAGAS 定向优化 backlog） |
| R-4 | 离线单测当前 12 failed（10 A 旧语料/Langfuse 隔离 + 2 C/D 旧品牌断言） | `pytest -m "not integration"` 非全绿 | A/C/D | A（RW-002 v2）/C/D（v1.4 任务）修复后恢复全绿 |
| R-5 | 8001/8002 仍为用户早前启动的旧进程（旧代码/旧语料内存态） | 页面展示旧品牌/旧行为；最终验收不可用旧进程 | 用户 / Supervisor | 重启两服务（suprevisor 在验收前征得同意或由用户重启） |
| R-6 | 首次检索含 BGE 冷加载（约 7–10s）；admin 首次真实请求总耗时约 30s（含冷加载+生成），热态约 8s | 冷启动首请求延迟高于 P95 ≤ 8s 目标 | Supervisor | eval 在服务常驻预热后测量；报告中如实说明口径 |
| R-7 | 推送 GitHub 曾 502（用户本地 main ahead 1 时） | 同步延迟 | Supervisor | 本轮 push 已重试；失败则记录并稍后重试，以 `HEAD == origin/main` 为准 |
| R-8 | `OPENAI_API_KEY` 行仍为 `${{QWEN_API_KEY}}`（依赖 shell 环境 `QWEN_API_KEY` 回退） | 未导出该环境变量的终端启动服务会 401 | 用户 | 在 `.env` 直接填真实 key 或改为 `${QWEN_API_KEY}`；当前 shell 下正常 |

## 7. 验证与测试状态

| 项 | 结果 | 备注 |
|---|---|---|
| preflight | ✅ `verdict: OK`（`PASS=26 / INFO=4 / BLOCKED=0 / FAIL=0`） | `docs/reports/preflight.json`；含 Langfuse auth_check=True 与最小 trace |
| Langfuse 真实 trace（B 测试） | ✅ 1 passed | `trace_id=58ad777c29a9cd762832bd4f8998c059` |
| Langfuse admin 外链（query_server 真实 SSE） | ✅ admin 有 `trace_url`；user `trace_url=null` | `trace_id=6ccf0b0c6444b4c7142d2c1519fa307c`（admin）；`5e72e120320fb3b3ae66acb507f81b51`（user） |
| 离线单测 · v1.4 合并后（当前 main） | **534 passed / 10 failed**（28 deselected） | 10 项均为 A 的 `test_seed_rules.py`(9)/`test_service.py`(1)（新语料/Langfuse 配置）→ RW-002 v2；C/D 品牌断言已修复 |
| 离线单测 · 分模块（v1.4 合并后） | B 199 / C 84 / D 32 passed | A 待 RW-002 v2 后恢复全绿 |
| 真实 CLI stream（B stage） | ✅ `[meta] → [stage] retrieving → [stage] reranking → [done]` | 该次 judge 判不足未生成；顺序/兼容由 199 项离线测试覆盖 |
| 真实集成 · B 完整链路 | 分支报告已验（Phase 2，旧语料）；新语料下待 B 复跑 | 命令见 supervisor.md / 任务 8 后复跑 |
| 真实集成 · C | 分支报告 2 passed（旧语料 real 联调）；新语料 19 份导入已由 supervisor 实测通过 | RW-001 VERIFIED |
| 真实集成 · D | 分支报告 2 passed（旧语料 + Langfuse 管理员链路） | 新语料下验收时复跑 |
| 清库脚本 | ✅ `ok: true`，删除计数见 §9 | 旧库/旧集合/旧桶只读核验未动 |
| 新语料导入 | ✅ 19/19 completed（约 21 分钟） | 留 2 份不入库；Mongo/Milvus/MinIO 一致 |
| 检索冒烟（真实，新语料） | ✅ 易方达货币A 问题：3 citations、答案 0.15%/0.05% + 免责声明 | admin SSE 31 delta；user 21 delta |
| 24 项集成验收（A1–D5） | 部分：C7 ✅；其余待重启服务 + v1.4 改动后逐项取证 | — |
| eval（25 题） | 待跑（题集已按新 manifest 重写） | `uv run python eval/run_eval.py` |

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
uv run python eval/run_eval.py [--base-url http://localhost:8002] [--mode sse|sync] [--limit N]
```

- 演示账号：`admin`（管理员，`http://localhost:8001/`）、`user`（普通用户，`http://localhost:8002/`）；密码见 README / `.env`（勿写入仓库）。
- 浏览器统一用 `localhost`；临时验证可用其他端口 + `RETRIEVAL_BASE_URL` 环境变量覆盖，不提交。
- 导入页手工测试留出文件：`data/seed/易方达消费行业股票A-基金产品资料概要更新-20261130.pdf`、`data/seed/易方达沪深300ETF联接A-基金产品资料概要更新-20261130.pdf`（未入库）。

## 9. 数据状态（方向 C · 易方达单公司）

| 项 | 值 | 备注 |
|---|---|---|
| `data/seed/` 语料 | 21 份 + `manifest.json`（8 只易方达产品 + 产品目录） | 20 PDF + 1 md；旧 23 份已移除（commit `50fc2c2`） |
| 清库结果（2026-12-21） | Mongo 删除：documents 23、import_tasks 23、chunks 1114、conversations 2、messages 10；Milvus `fin_chunks_v1` drop+重建（清理前 1329 行 → 0）；MinIO 删除 originals 23、markdown 299；**users 2 保留** | 旧 `kb001`/`kb_chunks`/`knowledge-base` 仅只读核验，未触碰 |
| 已导入文档数（Mongo `documents`） | **19**（全部 `completed`，0 failed）；`import_tasks` 19 全部 `completed` | 留 2 份资料概要未入库 |
| Mongo `chunks` 数 | **1252** | 与 Milvus `chunk_id` 集合完全一致（1252/1252） |
| Milvus `fin_chunks_v1` row_count | **1252** | — |
| MinIO `finrag-kb` | `originals/` 19；`markdown/` 352（19 `normalized.md` + 333 images） | 无缺失 normalized.md |
| chunk 数分布 | 目录 md 6；货币概要 11 / 季报 34 / 招募 216；纯债概要 12 / 季报 26 / 招募 244；增强回报概要 12 / 季报 39；安心回报概要 12 / 季报 42；蓝筹概要 11 / 季报 29 / 招募 215；消费行业季报 24；沪深300ETF联接季报 36；中国互联网50ETF概要 9 / 季报 28 / 招募 246 | — |
| 元数据对照 manifest | 8 份完全一致；11 份有偏差（product_name 3、risk_level 4、目录 md 4 键、effective_date 8） | → RW-002 v2（Worker A 待返工；supervisor 之后重导） |

## 10. 已知注意事项与踩坑记录

- **品牌规范（v1.4）**：界面/标题/空态不再出现 `FinRAG CS / FinRAG / FR`；仓库名与 PRD 代号不变；登录页已改「易方达基金智能客服 · 登录」；C/D 页面待改版。
- **工作树 `.env` 需与 main 同步**：用户在 main 与 4 个工作树均已填 Langfuse 真实值；后续若 main 的 `.env` 再变需同步。
- **Langfuse SDK 5.3.0**：根 observation `trace_id = observation.trace_id`（`.id` 是 span id）；`end()+flush()`；缺 key/异常时 `trace_id=None`。真实 `.env` 配置后，离线单测若未隔离会真的发 trace（见 RW-002 v2 第 5 条）。
- **`.env` 中 `OPENAI_API_KEY=${{QWEN_API_KEY}}`** 不展开，`settings` 回退进程环境 `QWEN_API_KEY`；无该环境变量的终端会 401。
- **Milvus 写入后需 flush**：Worker A 在 insert/delete 后 flush；**清库重建 collection 后，运行中的旧进程需重启**（旧进程可能持有旧 collection 状态）。
- **端口**：8001/8002 目前被用户 18:56 启动的旧进程占用（不要随意 kill）；验证可用 8011/8022 + `RETRIEVAL_BASE_URL` 覆盖。最终验收前需重启。
- **pytest 同名测试文件**：已设 `--import-mode=importlib`（`pyproject.toml`），不要覆盖。
- **导入耗时**：MinerU 云端单份 25–75s（招募说明书 105–135s）；单请求多文件后台顺序执行，逐批上传（≤10）并轮询等待完成。
- **两张留出文件**：`易方达消费行业股票A-…资料概要…pdf` 与 `易方达沪深300ETF联接A-…资料概要…pdf` 不入库，供导入页手工测试；因此这两个产品目前仅靠季报回答。
- **`/api/chat/stream` 的 `stage` 事件**：契约 v1.4 新增，客户端必须忽略未知 stage/event；实现属 Worker B/D 待办。
