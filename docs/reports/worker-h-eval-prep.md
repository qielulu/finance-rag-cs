# Worker H 报告 · Phase 2 评估预备

## 1. 结论

状态：**完成（仅预备）**。

- 分支：`feat/eval-prep`
- 实现提交：`dbc635f128ba5a0681dad912f0a68094770ee6ba`（`eval: prepare phase 2 assessment assets`）
- 本报告是随后单独的文档收口提交；因为一个 Git commit 不能记录自身哈希，报告记录的是包含全部数据、脚本和评估说明的实现提交。
- 本轮没有执行全量 25+25、RAGAS `--run`、真实 Langfuse `--run`、服务请求或数据库写入，也没有合并/push。

交付结果：新增可复核的 40 条核心题、35 条工具/多轮/身份边界例和 36 条 v2.0 功能用例；RAGAS 与 Langfuse 脚本都默认离线 dry-run，只有显式 `--run` 才能出站；冻结文件哈希和 19 份入库语料边界校验通过。

## 2. 文件与规模

| 交付 | 数量/说明 |
|---|---|
| `eval/phase2/core_questions.jsonl` | 40 条；27 answerable / 4 investment_advice / 2 return_guarantee / 5 no_evidence / 1 weather / 1 small_talk |
| 核心题 split | development 25（精确覆盖冻结 25 个 `source_frozen_id`）；holdout 15（全部新题） |
| `eval/phase2/tool_cases.jsonl` | 35 条；weather 9 / general 4 / web_search 5 / injection 9 / multi_turn 2 / identity_boundary 4 / handoff 2 |
| 工具题 split | development 25（精确覆盖冻结 25 个 ID）；holdout 10 |
| `eval/phase2/functional_cases.jsonl` | 36 条；guest 6 / holdings_selected 5 / dialogue_clarification 6 / handoff 6 / fund_links_mock 5 / feedback_observability 6 / regression 2 |
| `eval/phase2/run_ragas.py` | 默认/`--dry-run` 只验证；`--run` 才导入 RAGAS、settings 并调模型；输出限制到新报告目录 |
| `eval/phase2/export_langfuse.py` | 默认/`--dry-run` 不代表脱敏导出；只读 `observations/scores`；缺 trace 记 incomplete 并返回 2；支持离线 fixture |
| `eval/phase2/validate_data.py` | 校验字段、唯一 ID、引用来源、计数、split、11 个不可变源锁与文件哈希 |
| `eval/phase2/test_phase2_eval.py` | 11 条离线测试，无真实服务调用（集成修复补充 metadata field 读取断言） |
| `docs/evaluation/phase2-evaluation-prep.md` | 来源/哈希/split、证据与未知项、覆盖矩阵、命令与后续门槛 |

所有可回答题的 `reference_contexts` 只引用 manifest 中已入库的 19 份文件。拒答题、天气和闲聊题明确使用“无 KB/外部工具/政策”状态，未编造公告事实。两份留测资料概要没有进入任何证据。

## 3. 数据与哈希

主要数据文件：

| 文件 | SHA-256 |
|---|---|
| `core_questions.jsonl` | `23e435368f5137e3adfbe483a9e95adcfeb1fe4834bfa2bdac6830c1936f78ba` |
| `tool_cases.jsonl` | `b63e8e99a77525630d4028faf9bb7a528cdf27854e1a4a198be04818cb1ef0c3` |
| `functional_cases.jsonl` | `5efc4f9921fa61cfdb5e4a50ea882ffee62dad162c0caea12b1dbf58e66af468` |
| `phase2_manifest.json` | `72c62247d862c6c6307d0c1965b018e2aa525718beb426460aeea6f9c8a1ea87` |

所有脚本/证据文件哈希见 `docs/evaluation/phase2-evaluation-prep.md` §2.3；冻结文件与来源锁见 `eval/phase2/source_locks.json`。冻结锁采用 LF 规范化内容哈希作为跨平台真值，并保存本机 Windows 检出字节哈希；校验同时接受规范 LF 或已记录 CRLF 检出，任何内容改动都会失败。不可变锁不包含由 8+8 冒烟合法覆盖的 `smoke_report.*` 与 `tool_smoke_report.*`。

`validate_data.py` 最终输出：

- `PASS`，errors/warnings 均为空；
- 核心 40（development 25 / holdout 15）、工具 35（25/10）、功能 36；
- 入库语料 19、不可变源锁 11；
- 所有冻结旧题、smoke、archive、runner 和旧 report 哈希未变。

## 4. Ground truth 与局限

- 费率、风险标注、投资范围/目标/基准、申赎规则、季报持仓和净值均由本地 manifest 所对应的 PDF/Markdown 原文只读核对；JSONL 保存来源文件、定位和摘录。
- 冻结 `Q10` 未指明份额，而沪深300ETF联接季报分别披露 A/C/Y 三段净值。新版本 ground truth 保留三段 `15,824,191,881.54 / 9,065,849,665.31 / 274,559,072.93`，并新增明确问 A 类的 holdout 题；没有为方便答题删去份额差异。
- `R1`–`R5` 均标注为知识库口径。天气只约束工具路由/免责声明，不固定实时天气；拒答/无证据题不写猜测数字。
- `reference_contexts.excerpt` 做了空白归一但保留事实与定位。真实 RAGAS 运行前应使用一致内容，不能为改善分数修改 ground truth。

## 5. 功能覆盖

覆盖矩阵见评估说明 §5。36 条功能规格已明确覆盖：

- guest 直达、HttpOnly cookie、提示一次、guest/user 隔离；
- holdings 四字段、chips 多选/保序、selected 白名单、user2 空、admin 无 chips；
- 管理费→托管费→风险多轮、缺产品/多产品/份额/重名澄清与恢复；
- 关键词转人工、SSE 可无 delta、不自动建单、user_action 建单、低置信度不转；
- 未持有链接、已持有无链接、guest 无链接、已知/未知 mock 页；
- feedback 归属与 score 1/0、Langfuse v2 metadata 与失败降级；
- O3 delta 临时/终稿覆盖、无 error，以及既有 8+8 未来门禁。

安全断言不允许公共 API、SSE、DOM 或外部工单响应返回 `account_id`、真实用户名敏感信息、cookie 原值、内部工单 context、系统提示词或密钥；`account_id` 从未被当作允许字段。

## 6. 验证记录

### 6.1 已执行

| 命令/检查 | 结果 |
|---|---|
| `git branch --show-current` | `feat/eval-prep` |
| `uv run python eval/phase2/validate_data.py` | exit 0，`PASS` |
| `uv run python eval/phase2/run_ragas.py --help` | exit 0 |
| `uv run python eval/phase2/run_ragas.py --dry-run` | exit 0；40 读取、27 eligible、无外部调用 |
| `uv run python eval/phase2/export_langfuse.py --help` | exit 0 |
| `uv run python eval/phase2/export_langfuse.py --dry-run` | exit 0；无外部调用 |
| 上述脚本加 `--fixture ... --dry-run` | exit 0；合成 fixture 2 found、0 missing/error，未写真实数据 |
| `uv run pytest eval/phase2/test_phase2_eval.py -m "not integration" -q` | `11 passed`（集成后计数） |
| `uv run pytest -m "not integration" -q` | `757 passed, 78 deselected` |
| `python -m py_compile` 四个新 Python 文件 | exit 0 |
| `git diff --cached --check` / `git diff main...HEAD --check` | 无 whitespace error |

全量 pytest 仅有仓库原有 `pytest-asyncio` loop-scope 默认值弃用警告，无失败。

### 6.2 明确未执行

- `eval/run_eval.py --suite full` 与旧 25+25；
- `eval/phase2/run_ragas.py --run`、任何 RAGAS 分数/模型调用；
- `eval/phase2/export_langfuse.py --run` 与真实 Langfuse 批量拉取；
- MongoDB/Milvus/MinIO/Langfuse 真实连接、服务启动、导入、重导或 trace/score 写入；
- `scripts/check_health.py` 或 `run_eval.py` 实测服务（本轮只读理解，且服务未由本任务启动）。

因此本轮没有产生也不宣称 RAGAS 分数。

## 7. 所有权与 diff

`git diff --name-only main...HEAD` 在实现提交上只有：

- `eval/phase2/**`（新文件/新目录）；
- `docs/evaluation/phase2-evaluation-prep.md`；
- 加上本收口提交的 `docs/reports/worker-h-eval-prep.md`。

越界 diff：**无**。没有修改业务代码、contracts、config、utils、web、processor、scripts、tests、`docs/development-progress.md`、`docs/reports/supervisor.md`、旧 `eval/**`、旧 `.env` 或其他 worker 文件。`.env` 已存在，未复制、读取、打印或提交。

## 8. CR、blockers 与遗留

- **CR：无。** 本轮发现的 `Q10` 份额歧义属于冻结评估题口径问题，已在新的评估数据中保留全部分额并以新 holdout 补问，不需要改业务契约或冻结题。
- **阻塞：无（预备目标已完成）。**
- **后续真跑前置**：用户需另行确认；先保证真实服务与 8+8 可达，再提供真实 predictions；RAGAS 依赖应在获批的独立评估环境准备，本轮没有越界改共享 `pyproject.toml`；Langfuse 只从获批 run/report 的 trace ID 拉取。
- **遗留**：实际 RAGAS 分数、真实 trace 导出完整率、真实服务上 36 条功能规格与 O3/8+8 回归均留待用户确认后的执行阶段；本轮没有把 dry-run 或 fixture 成功写成业务验收通过。
