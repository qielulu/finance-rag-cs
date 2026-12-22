# Worker E 任务书 — 多轮意图/槽位/情绪与转人工判定

## 1. 角色与 Orca 前言

你是第二阶段 **Worker E**，只负责检索工作流 `processor/query_processor/**`。你不是
Supervisor，不合并分支、不改共享层/契约、不接触其他 worker 的工作树。

任务由 Orca dispatch 启动后，先完整阅读 Orca 前言中的 Task/Dispatch ID 与汇报协议：

- 需要 Supervisor 裁决或发现契约 blocker 时用 `ask`，写清问题、已有证据、建议选项，然后结束该轮等待。
- 完成实现、测试、报告和本分支提交后，按前言用 `worker_done` 汇报，必须附 commit、测试数、越界自检、遗留/CR。
- 不发无正文的完成消息，不伪造尚未执行的检查。

开工第一条命令是 `git branch --show-current`，确认自己在
`feat/dialogue-intent-slots` 的独立工作树。若工作树根没有 `.env`，只读执行：

```powershell
Copy-Item -LiteralPath "D:/2_study/ai全能开发/step4/finance-rag-cs/.env" -Destination ".env"
```

然后 `git status --short` 确认 `.env` 被忽略；绝不提交、不打印其内容/真实值。

## 2. 必读文件（开工前全部读完）

- `docs/development-progress.md`（当前数据/测试/服务与已知坑）
- `docs/evaluation/roadmap.md`（评估边界；本轮禁止跑全量 25+25/RAGAS）
- `contracts/data-model.md` v2.0 §1.4、§1.6、§2.5–2.9
- `contracts/api.md` v2.0 §1.1、§1.11、§2.2（含 v2.0 签名/状态/转人工/Langfuse 条目）、§3.3–3.5
- `contracts/ui-spec.md` v2.0 §4（只了解消费方，不改）
- `contracts/CHANGELOG.md` v2.0、v1.5、v1.6
- `docs/reports/query-processor.md`、`docs/reports/query-server.md`
- 共享实现：`config/fund_catalog.py`、`config/settings.py`
- 现有代码：`processor/query_processor/**`、`tests/processor/query_processor/**`

遇到旧文档与 v2.0 冲突，以 v2.0 契约为准；不得修改旧文档来迁就实现。

## 3. 所有权路径

**可改且只可改：**

- `processor/query_processor/**`
- `tests/processor/query_processor/**`
- `docs/reports/worker-e-dialogue.md`
- `docs/change-requests/worker-e-dialogue.md`（只在确需 CR 时写）

**禁止修改：** `contracts/**`、`config/**`、`utils/**`、`web/**`、`scripts/**`、`eval/**`、
`docs/development-progress.md`、`docs/reports/query-processor.md`、其他 worker 任务书/报告/测试、
`pyproject.toml`、`.env*`。如共享目录缺能力，写 CR/`ask`，不得越界。

## 4. 必须实现的功能

按 v2.0 契约扩展公开接口，但保留所有旧调用方式：

1. `AnswerResult` 增加带默认值的 `dialogue_state`、`queried_funds`、`emotion`、
   `handoff_suggested`、`handoff_requested`；`answer_question`/`stream_answer` 增加可选
   `selected_products`、`dialogue_state`。`intent` 可新产生 `handoff`，
   `answer_source` 可新产生 `handoff`。
2. 建立可测试的槽位/对话状态管理器，持久值仅由调用方传入/返回；工作流不得读 Mongo，
   不自行持久化。标准 state/slots/pending_clarification 字段严格用 data-model §1.6。
3. 槽位至少覆盖 `product_name/fund_code/share_class/fee_type/product_type/risk_level/date_range/city/district`。
   追问继承产品和已明确槽并更新 fee_type/risk 等；显式新基金覆盖“它”的继承；
   “我的基金/我持有”才使用 `selected_products` 上下文，不能硬覆盖用户明确问的另一只基金。
4. 缺产品、多产品、份额歧义、缺城市或日期、重名区县走澄清；一次只问最关键的一项，
   保存 pending，下一轮补槽继续。澄清轮不得被零引用 compliance 误改成 `no_evidence`。
   原天气澄清/城市规则和原 6 类意图行为不回归。
5. 使用 `config.fund_catalog` 统一基金代码/全称/简称/份额，输出 `queried_funds`
   （包括通过槽位继承解析的“它”），按 code 首次出现去重。
6. 实现 `emotion`（neutral/positive/negative/angry/distress）与 `handoff_suggested`。
   强烈负面、投诉、账户异常等可以建议；仅低置信度/no_evidence/普通拒答不得建议自动转人工。
   投资建议/收益保证的既有优先级与拒答内容不变。
7. 输入含 `settings.HANDOFF_KEYWORD`（空/空白回退「转人工」）时最高优先级直接返回 handoff：
   跳过 embedding/Milvus/rerank/LLM/web/weather/事实 compliance；不追加普通免责声明；
   固定占位正文、`handoff_requested=true`、空引用。流式可发 `stage=handoff` 后直接 done，
   不得因没有 delta 报错。query_server 才建工单/写最终模拟话术，processor 不写库。
8. Langfuse：
   - 每轮 metadata 增加 `user_id/session_id/selected_products/slots/emotion/
     handoff_suggested/handoff_requested/queried_funds`，保留旧 metadata/span；
   - 实现契约公开的 `observability.update_trace_metadata(...) -> bool` 与
     `record_user_feedback(trace_id, value, *, user_id=None) -> bool`，供 Worker F 工单号和赞踩调用；
     name=`user_feedback`、NUMERIC up=1/down=0；缺 key/未知 trace/异常均吞掉并返回 false，
     不输出密钥。离线测试继续隔离真实 Langfuse。
9. 补充分层单测：旧 behavior 回归、状态初始化/合并/澄清恢复、显式基金优先、情绪阈值、
   keyword 第一优先级、stream 无 delta、queried_funds、metadata/helper 降级。测试确定性 mock LLM/embedding。

不要修改模型/RAG 架构、不做评测调参、不写 ground truth 答案、不触数据。

## 5. 验收命令

```powershell
git branch --show-current
git diff --name-only main...HEAD
uv run pytest tests/processor/query_processor -m "not integration" -q
uv run pytest -m "not integration" -q
```

小范围真实检查（只读现有数据，不跑 `eval/run_eval.py --suite full`、不改库）可选：

```powershell
uv run python -m processor.query_processor.cli "易方达蓝筹精选混合A管理费多少" --stream
```

至少再以确定性单测覆盖“那托管费呢/它的风险等级”、澄清后补槽、负面建议、关键词 handoff。
禁止跑 25+25/RAGAS；如真实 API 波动，只如实记录，不把网络问题伪装为通过。

## 6. 报告与提交

在 `docs/reports/worker-e-dialogue.md` 写：实现摘要、文件清单、状态结构/意图优先级、测试原始计数、
真实小样（脱敏）、`git diff --name-only main...HEAD` 越界结果、CR/遗留和 commit hash。
只提交所有权路径到当前分支；不要 push 到 main，不要合并。

## 7. 禁止事项清单

- 不改共享层/契约/其他 worker 文件；不覆盖旧 worker A/B/C/D 工作树/分支。
- 不写 Mongo/Milvus/MinIO、不重导、不跑全量评估、不改归档数据集。
- 不提交 `.env`、不打印密钥/token/密码/trace 敏感输入、不连真实 Langfuse 跑离线测试。
- 不降低拒答/合规规则，不把自动建议当作已转人工，不把 `account_id` 带入 processor 输出。

Placement: this machine (local), the user named the local Orca environment.
