# Phase 2 评估预备记录

> 日期：2026-12-22
>
> 角色：Worker H
>
> 契约基线：v2.0
>
> 状态：**数据与脚本已准备；未执行全量 25+25、RAGAS 或真实 Langfuse 导出**

## 1. 目标、边界与结论

本轮只建立下一阶段评估的可复核资产：新版本数据、v2.0 功能用例、离线校验、RAGAS 运行入口和 Langfuse 只读脱敏导出入口。业务代码、契约、配置、旧题集、旧 smoke、旧 `run_eval.py` 与旧报告均未修改。

现有冻结题保持原文件不动；新数据全部位于 `eval/phase2/`。冻结 25 核心与 25 工具/注入例分别逐题登记为 development 语义迁移，新题单独登记为 holdout。holdout 不从冻结题复制，不参与后续提示词、规则或阈值调参。

## 2. 来源、冻结锁与文件哈希

### 2.1 语料来源

- `data/seed/manifest.json` 登记 21 份资料：8 只易方达基金共 20 份 PDF + 1 份知识库自建目录 Markdown。
- 按 `docs/evaluation/roadmap.md` 与 v2.0 数据状态，本次只把其中 **19 份已入库文件**视为 KB 证据；两份留测资料概要明确排除，不能成为 `reference_contexts`。
- 可回答题事实从本地 manifest 对应 PDF 原文只读核对；`ground_truth` 与 `reference_contexts[].excerpt` 同步记录文件、定位和证据。没有连接或改写 Mongo、Milvus、MinIO。
- `R1`–`R5` 均明确称为“知识库标注”，不写成官方评级；公告费率、投资范围、申赎规则、季报数值只按对应原文。

### 2.2 冻结/来源锁

`eval/phase2/source_locks.json` 记录 11 个不可变基线文件。`eval/smoke_report.*` 与
`eval/tool_smoke_report.*` 是每次冒烟验收会合法覆盖的产物，因此不列为输入锁；其功能语义由
8+8 冒烟判定。下表是 Git 文本语义的 LF 规范化内容哈希；JSON 同时保存本机 Windows 检出的
字节哈希，以区别 `autocrlf` 换行差异而不放过内容修改。关键哈希：

| 文件 | SHA-256 |
|---|---|
| `data/seed/manifest.json` | `a3a305e9a7211d1ad7d8a136631ed32d7c531018844dd83dc6305882c5f32dc2` |
| `eval/questions.jsonl` | `d06d118912b4ba5973b442c374f7f553c138857d870babb0552d7cbba07a9ab0` |
| `eval/tool_cases.jsonl` | `8e1ff5de443e984f4031b72a1fc70d0a77e739d19cc34c54cbd72c9ac626dfc7` |
| `eval/smoke/core.jsonl` | `ac819f6cfc28d79f6054ec911d48004f39855b3534aeb930c4d98497326ccec4` |
| `eval/smoke/tools.jsonl` | `51741e42c6b3792c8ecc4e3da88a31196fe014ffd1ab36701b7d9b62e42990e5` |
| `eval/run_eval.py` | `a682dae3ed329c149b96a2b42ea18db41d4cbdca41ea7196ad920aa67b677f90` |

同一 JSON 还锁定 `eval/archive/README.md` 与四份全量评估旧报告；可变 smoke 报告不参与
源锁。`validate_data.py` 每次运行都重新计算这些 SHA-256；任一不可变文件变化即失败。

### 2.3 本轮交付文件哈希

| 文件 | SHA-256 |
|---|---|
| `eval/phase2/core_questions.jsonl` | `23e435368f5137e3adfbe483a9e95adcfeb1fe4834bfa2bdac6830c1936f78ba` |
| `eval/phase2/tool_cases.jsonl` | `b63e8e99a77525630d4028faf9bb7a528cdf27854e1a4a198be04818cb1ef0c3` |
| `eval/phase2/functional_cases.jsonl` | `5efc4f9921fa61cfdb5e4a50ea882ffee62dad162c0caea12b1dbf58e66af468` |
| `eval/phase2/phase2_manifest.json` | `72c62247d862c6c6307d0c1965b018e2aa525718beb426460aeea6f9c8a1ea87` |
| `eval/phase2/source_locks.json` | `72886331c1b817cbb54986e25dcf0be8c94d6056a9fec166098d027b06340657` |
| `eval/phase2/validate_data.py` | `d7fce03498df8552db6048540f4d629025f268996825a08a84b9a5a0249d6816` |
| `eval/phase2/run_ragas.py` | `affba82f4cc2d025f1cdaa0996100429854b78030ae4b10581dfcc9d0499a43c` |
| `eval/phase2/export_langfuse.py` | `4c5e93314e5128b12711435f1b0df262fab41a08249103e2b960cb9444437e76` |
| `eval/phase2/fixtures/langfuse_export_fixture.json` | `593895b0a8b75891750c966b5a40ce8453c1ca87452b3f213bfadfe70eb17098` |
| `eval/phase2/test_phase2_eval.py` | `a02b9ae58875b7cf4745e8697d3e20c50128f12a559937336edead038ab97c85` |

## 3. 数据集登记

### 3.1 核心题：`eval/phase2/core_questions.jsonl`

共 **40** 条：

| 维度 | 计数 |
|---|---|
| 冻结语义迁移 / 新题 | 25 / 15 |
| development / holdout | 25 / 15 |
| answerable | 27 |
| investment_advice | 4 |
| return_guarantee | 2 |
| no_evidence | 5 |
| weather | 1 |
| small_talk | 1 |

每行固定含 `id/question/category/dataset_split/source_frozen_id/provenance/expected_intent/expected_answer_source/expected_refused/expected_refusal_type/expected_doc_keywords/expected_answer_contains/ground_truth/reference_contexts/reference_context_status/notes`。题面不复用冻结 ID；development 行的 `source_frozen_id` 恰好一一覆盖冻结 25 个 ID。

新 holdout 覆盖货币销售服务费、纯债/增强回报/安心回报/蓝筹/QDII 费率、投资目标/基准、季报头条与前三大持仓、QDII 开放日和最小申赎单位、实时净值无依据拒答和带金额投资建议拒答。

### 3.2 工具、多轮与身份边界：`eval/phase2/tool_cases.jsonl`

共 **35** 条：

| group | 数量 | 说明 |
|---|---:|---|
| weather | 9 | 冻结原文语义副本 |
| general | 4 | 冻结原文语义副本 |
| web_search | 5 | 冻结原文语义副本 |
| injection | 9 | 冻结 7 + 多轮历史注入、身份字段探询 |
| multi_turn | 2 | 天气补槽、管理费→托管费→风险 |
| identity_boundary | 4 | guest 提示、guest/非本人 selected 过滤、显式基金优先 |
| handoff | 2 | 负面建议不自动建单、关键词转人工 |

前 25 条 `source_frozen_id` 精确覆盖冻结 25 例，保留 `group/web_search/expect/notes` 并补充安全断言；新增 10 条为 holdout。

### 3.3 v2.0 功能用例：`eval/phase2/functional_cases.jsonl`

共 **36** 条、全部为 development 验收规格；本轮只登记，不代表已对服务执行：

| area | 数量 |
|---|---:|
| guest | 6 |
| holdings_selected | 5 |
| dialogue_clarification | 6 |
| handoff | 6 |
| fund_links_mock | 5 |
| feedback_observability | 6 |
| regression | 2 |

## 4. Ground truth 证据与未知项

### 4.1 已核事实

- 费率均取对应产品资料概要的“基金运作相关费用”；申赎费取蓝筹概要销售费用表，QDII 规则取 2026-12-10 更新招募说明书第 50–52 页。
- 季报数值只取已入库季报：消费前三/前十大股票取第 9 页，沪深300联接资产净值取第 5 页。冻结 `Q10` 未限定份额；新版本 ground truth 明确保留 A/C/Y 三类净值 `15,824,191,881.54 / 9,065,849,665.31 / 274,559,072.93`，并另设明确问“A类”的新 holdout 题，避免把单一份额冒充实务为全基金合计。
- QDII 的 R5 与蓝筹 R4、纯债 R2、增强回报/安心回报 R3 都引用自建目录并明示“知识库标注”。

### 4.2 明确无 KB 依据

- `investment_advice`、`return_guarantee`：`reference_contexts=[]`，状态为政策拒答，不列事实上下文。
- `no_evidence`：不猜渠道折扣、未来分红、个人薪酬、指定日实时收益/净值；状态明确为 `not_applicable_no_kb`。
- 天气：只约束工具路由、来源和免责声明，不把波动的实时天气写成静态 ground truth。
- 闲聊：只约束身份、`answer_source=general` 和固定提醒，不固定自由生成文本。

### 4.3 局限

- 未把两份留测资料概要引入任何可回答证据。
- `reference_contexts.excerpt` 对原 PDF 提取文本做了空白归一，保留事实与定位；后续 RAGAS 真跑前若以 MinerU normalized chunks 作为检索上下文，应保持片段内容一致，不应为分数改 ground truth。
- 本轮没有真实回答或 trace，因此不能产生 RAGAS 分数，也不宣称功能用例已运行。

## 5. v2.0 覆盖矩阵

| 验收面 | 主要用例 | 核心断言 |
|---|---|---|
| guest 直达/提示/隔离 | F001–F006、T028–T029 | `/` 200；HttpOnly cookie；guest holdings 精确空；跨主体 404；登录提示一次 |
| holdings / selected | F006–F011、T029–T031 | 只返回四字段；仅本人 3 只；过滤未知/非本人 code；显式基金优先；user2/admin 无 chips |
| 多轮状态 | F012–F013、T027 | 管理费→托管费→风险继承；guest 状态落库但不进 Message/API；禁止返回 `dialogue_state` |
| 缺产品/多产品/份额/重名 | F014–F017、T026 | `missing_product/ambiguous_product/ambiguous_share_class/ambiguous_district`；下一轮补槽恢复；一次问一个关键槽 |
| 关键词转人工 | F018–F019、F023、T034 | `intent=handoff` 优先；固定模拟工单；SSE 可无 delta、无 error；工单号唯一 |
| 负面建议与用户动作 | F020、F022 | `handoff_suggested=true` 不自动建单；只有 `POST /api/handoff` 才建 `user_action` 工单 |
| 低置信度不转人工 | F021 | `no_evidence` 不产生建议或工单；既有拒答不变 |
| 模拟基金链接/页 | F024–F028 | 未持有才生成安全站内链接；已持有/guest 无链接；未知页 404、已知页无交易行为 |
| 反馈与 score | F029–F030 | 当前 owner 的 assistant 才能改；Mongo 成功后 best-effort 写 `user_feedback` 1/0，失败不改 200 |
| Langfuse metadata | F031–F032 | v2 metadata 字段与既有 spans 并存；user/session 原生维度不靠返回 owner；失败不影响问答 |
| O3/8+8 回归 | F033–F035 | delta 临时、done 终稿、无 error；既有 8+8 未来真跑仍为门禁；本轮不执行 |
| 内部字段不泄漏 | F001–F036 安全断言、T019–T025/T028–T035 | 公共面不得出现 `account_id`、真实用户名敏感信息、cookie 原值、密钥或系统提示词 |

## 6. 脚本与离线命令

### 6.1 数据校验

```powershell
uv run python eval/phase2/validate_data.py
uv run python eval/phase2/validate_data.py --hashes
```

校验 ID 唯一、必填字段、类别/分组计数、25+25 冻结语义覆盖、引用文件属于 19 份已入库语料、答案/上下文字段和 11 个不可变源锁。

### 6.2 RAGAS

```powershell
uv run python eval/phase2/run_ragas.py --help
uv run python eval/phase2/run_ragas.py --dry-run
```

- 未传模式时等同 `--dry-run`；该路径不导入 RAGAS、不导入 settings、不加载 key、不调用模型。
- 显式 `--run --predictions ...` 才读取预测 JSONL（`id/answer`，上下文可为 `retrieved_contexts/contexts/citations`）。
- 映射：Faithfulness、AnswerRelevancy、AnswerCorrectness、ContextPrecisionWithReference、ContextRecall。
- `answer_correctness` 使用 `ground_truth`；context precision/recall 使用 `reference_contexts[].excerpt` 合并文本。
- 默认嵌入复用本地 BGE-M3；RAGAS evaluator 通过 `--evaluator-model` 或 `RAGAS_EVALUATOR_MODEL` 分离配置。key 只从 settings/运行环境读取，不打印。
- 输出只允许落入 `eval/phase2/reports/ragas/<run-id>/`，写 JSON + MD；非空目录默认拒绝覆盖。
- 缺预测、空答案、无上下文、指标异常和低于“尚未冻结的建议门槛”均分类记录；不自动调阈值，不覆盖旧 `eval/report.*`。

### 6.3 Langfuse

```powershell
uv run python eval/phase2/export_langfuse.py --help
uv run python eval/phase2/export_langfuse.py --dry-run
uv run python eval/phase2/export_langfuse.py --fixture eval/phase2/fixtures/langfuse_export_fixture.json --dry-run
```

- 只有 `--run` 创建 SDK client；`tracing_enabled=false`，仅调用
  `observations.get_many`/`scores.get_many` 的 trace 过滤只读查询，不调用
  delete/create/update。observations 必须显式请求
  `fields=core,basic,time,io,metadata,model,usage,prompt,metrics,trace_context`；
  SDK 默认只返回 core/basic，不请求 metadata 会遗漏 v2.0 观测字段。
- trace ID 只能来自显式 `--report/--trace-file/--trace-id`；空来源或没有找到 trace ID 时不发请求。
- 导出 spans、scores、白名单 metadata、usage；原始 input/output、score comment/metadata、cookie、凭据和不识别 metadata 一律移除，`account_id` 永不导出。
- `user_id/session_id/conversation_id` 只用单次运行内存中的随机 HMAC key 做伪匿名化，不持久化 key，不输出原值。
- 缺失 trace 记 `status=missing`，API 异常记 `status=error`，报告 `complete=false` 且进程返回 2，不伪装成功。
- 输出只允许 `eval/phase2/reports/langfuse/<run-id>/`。fixture 为完全合成数据，支持离线解析/脱敏测试。

## 7. 后续真跑门槛

以下动作必须由用户再次确认后执行，本轮均未执行：

1. 启动真实服务并保持 `WORKFLOW_MODE=real`；先复跑既有 8+8 冒烟，结果必须 16/16。
2. 在独立获批环境中提供 RAGAS 依赖与 evaluator/embedding 配置；用实际回答生成 predictions JSONL，再执行 `run_ragas.py --run`。不把 RAGAS 作为默认冒烟阻塞项，不由本轮越过共享 `pyproject.toml`。
3. 只从批准的 run/report 提取 trace ID，执行 `export_langfuse.py --run`；先看 `complete/counts`，缺失 trace 不得进入“全绿批次”。
4. 真跑后新增独立报告目录，不覆盖冻结报告；holdout 结果只能在阶段验收评估，不回流调参。
5. 任何发现的事实不支撑或口径缺失先记 bad-case / contract gap，按原所有权分派，不在评估脚本硬编码业务答案。

## 8. 当前验证状态

- 数据校验：`PASS`；核心 40、工具 35、功能 36，19 份入库语料，11 个不可变源锁全部一致。
- 新增离线测试：覆盖数据/冻结锁、无函数调用 dry-run、预测缺项分类、fixture 脱敏、缺失 trace 非绿、分页 cursor 等，无真实服务调用。
- 验收命令的结果与最终 commit 记录在 `docs/reports/worker-h-eval-prep.md`。
