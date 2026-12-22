# Worker H 任务书 — Phase 2 评估预备（数据、RAGAS 与 Langfuse 导出）

## 1. 角色与 Orca 前言

你是第二阶段 **Worker H**，负责独立评估准备，不改业务实现。按 Orca 前言使用 `ask`，完成后用
`worker_done`；汇报含 commit、数据规模/校验结果、所有权 diff、CR/遗留。本轮只准备，**禁止实际跑
全量 25+25/RAGAS 或真实 Langfuse 批量导出**。

先执行 `git branch --show-current`，确认在 `feat/eval-prep`。若根无 `.env`，只读复制：

```powershell
Copy-Item -LiteralPath "D:/2_study/ai全能开发/step4/finance-rag-cs/.env" -Destination ".env"
```

该文件不提交、不打印、不进入生成的数据/日志；脚本不得内嵌密钥。

## 2. 必读文件

- `docs/development-progress.md`
- `docs/evaluation/roadmap.md`（数据集、指标、holdout、Langfuse 缺口）
- `contracts/data-model.md` v2.0 §1.6、§2.7–2.9
- `contracts/api.md` v2.0 §1.11、§2.2、§3.3–3.5（guest/holdings/selected/state/handoff/fund_links/score metadata）
- `contracts/ui-spec.md` v2.0 §4（新功能验收文案/结构）
- `contracts/CHANGELOG.md` v2.0
- `docs/reports/supervisor.md` 最近评估记录
- 现有 `eval/**`、`scripts/check_health.py`（只读理解，不改）

冻结文件 `eval/questions.jsonl`、`eval/tool_cases.jsonl`、`eval/smoke/**`、`eval/archive/**`、
`eval/run_eval.py` 及其生成的 report 是旧语义，只能引用/校验 hash，不能修改或覆盖。

## 3. 所有权路径

**可改且只可改：**

- `eval/` 下新文件/新目录（不得改任何既有归档、题集、tool_cases、smoke、archive、run_eval.py/report）
- `docs/evaluation/**`
- `docs/reports/worker-h-eval-prep.md`

**禁止：** 业务代码、contracts、config、utils、web、processor、scripts、tests、`docs/development-progress.md`、
`docs/reports/supervisor.md`、其他 worker 文件、旧 `.env`。发现接口/数据需要改，写任务报告中的
contract gap/CR，不越界修。

## 4. 必须交付

1. **新版本评估数据**（建议 `eval/phase2/`，全部新文件，JSON/JSONL 可验证）：
   - 核心全量评估题（覆盖现有冻结 25 核心语义的可追溯新版本，并加入足够的新问题以免只复制 smoke）；
   - 工具/注入集（可引用旧题但在新副本保留 group/expect，新增多轮/身份边界）；
   - 每题稳定 `id/question/category/expected_* /ground_truth/reference_contexts/
     expected_doc_keywords/notes`；RAGAS 所需 reference answer/context 可同表或独立关联文件；
   - `reference_contexts` 必须来自 19 份已入库语料对应内容或明确标注通用/拒答/拒绝类无 KB 依据，
     不可编造公告事实；需要精确条文时从仓库现有 manifest/文档只读核对。无法确认的题降为待核/移出
     可回答集并留下 evidence，不猜数字。
2. **Phase 2 功能用例**：独立 JSONL 覆盖 guest 提示/隔离、holdings/selected、user2 空、admin 无 chips、
   多轮管理费→托管费→风险、缺产品/多产品/份额/重名澄清、关键词转人工、负面建议但不自动建单、
   user_action 建单、低置信不转、user 未持有链接/已持有无链接/guest 无链接、mock 404/page、反馈 score、
   Langfuse metadata、O3/8+8 回归。字段写清 API/SSE 期望和安全断言，不把 account_id 当允许字段。
3. **RAGAS 运行脚本**：新脚本（如 `eval/phase2/run_ragas.py`）默认 `--dry-run`，只有显式 `--run`
   才调用外部模型/服务；读取数据集并验证，统计 faithfulness / answer_relevancy /
    answer_correctness / context_precision / context_recall，支持失败分类、JSON/MD 输出到新报告路径；
   不覆盖旧 `eval/report.*`。密钥只走 settings/环境，日志脱敏；不能把答案硬编码到业务实现。
4. **Langfuse 导出脚本**：新 `eval/phase2/export_langfuse.py`；默认验证/空跑，显式参数才只读拉取
   指定 run/report 的 trace_id 列表，导出 spans/scores/metadata/usage 到新的脱敏 JSONL/MD；不得写回
   Langfuse、不得打印 key；缺失 trace 作为记录而非伪绿；支持离线 fixture 测试。
5. **可复现校验**：数据 ID 唯一、题/答案引用字段完整、类别计数、文件 SHA-256、冻结旧文件未改；
   脚本 `--help`/dry-run 返回 0。可在新目录加 pytest 可收集校验，但不得改全局配置。
6. `docs/evaluation/phase2-evaluation-prep.md`：数据来源/哈希/分类/训练-开发-holdout 登记、ground
   truth 证据与未知项、新功能覆盖矩阵、命令与后续真跑门槛（用户确认后再执行）。

不得把全量运行伪装成完成：本次成功标准是“数据+脚本可复核地准备好”，不是产生 RAGAS 分数。

## 5. 验收命令

```powershell
git branch --show-current
git diff --name-only main...HEAD
uv run python eval/phase2/run_ragas.py --help
uv run python eval/phase2/run_ragas.py --dry-run
uv run python eval/phase2/export_langfuse.py --help
uv run pytest -m "not integration" -q
```

若最终脚本路径不同，在报告写实际等价命令。`pytest` 只能跑离线 fixture；不得运行
`run_eval.py --suite full`、旧 25+25、RAGAS `--run` 或真实 Langfuse 导出。可运行 `git diff --check` 的小型
schema validator 验证数据，不请求服务。

## 6. 报告与提交

`docs/reports/worker-h-eval-prep.md` 记录交付文件、题数/来源/hash、引用证据局限、试跑/未跑项、
越界 diff、CR/blockers、commit。只提交自己文件到当前分支，不合并/push main。

## 7. 禁止事项

- 不改/覆盖任何旧 eval 归档、smoke、report、run_eval 语义；不改业务代码/契约/共享层/其他 worker。
- 不引入未经证据支持的数字 ground truth，不为了通过评分调低阈值或改答案。
- 不跑全量/RAGAS/批量 Langfuse，不写服务数据，不提交/打印 `.env`/密钥/token/敏感 trace 输入。
- 不把 `account_id`、真实用户名敏感信息或 cookie 原值写进导出 fixture/报告。

Placement: this machine (local), the user named the local Orca environment.
