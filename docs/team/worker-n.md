# Worker N 任务书 — P1 Q013 多产品客观对比修复

## 1. 角色、Orca 前言与运行边界

你是评估优化阶段的 **Worker N · P1 Q013 多产品对比修复**。契约 v2.4
（CR-L-Q013-COMPARE-01 **APPROVED**）已定义：显式点名 ≥2 只目录基金且包含客观比较语义的
`product_qa` 走正常多产品检索与回答，不进入单选澄清；缺产品、持仓多选无比较、份额歧义、
重名区县、天气澄清保持原行为；不新增 API/SSE 字段。你在独立 worktree 只修改
`processor/query_processor/**`、`tests/processor/query_processor/**`、报告与必要 CR，
**只做离线验证与离线测试，不调用真实服务/真实 LLM、不启动/重启 8001/8002、不写数据库。**

按 Orca dispatch 前言使用 `ask` / `worker_done`：

- 契约口径不清、现有测试冲突边界需裁决、共享层不足时用 `ask` 附证据与选项并结束本轮等待；
- 完成后 `worker_done` 汇报：分支、commit、实现摘要、测试原始计数、Q013 离线/集成复现证据、
  所有权 diff、遗留/CR。不要伪报真实服务复验（Supervisor 合并后再做）。

开工先 `git branch --show-current` / `git status --short --branch`，确认在 worktree
`<orca-workspace>/worker-n-q13-compare` 的分支
`feat/q13-multi-product-compare`（base 含契约 v2.4 与任务书）。若根无 `.env`，从
`<repo>/.env` 只读复制；不提交、不打印、不把密钥写入脚本/
报告/输出。离线测试必须隔离 Langfuse/LLM；不要读真实 Mongo/Milvus/Langfuse 作为业务改动依赖。

**禁止**：改 `eval/**`、`contracts/**`、`config/**`、`utils/**`、`web/**`、`scripts/**`、
`data/**`、`pyproject.toml`、`uv.lock`、`.env*`、Supervisor/其他 worker 文档；重启/杀服务；
启动真实服务端口；写库/导入/重导；运行旧 25+25/benchmark/真实 RAGAS；调用大量真实 LLM；
触碰 Worker M 的 worktree/分支。不得在业务代码硬编码 Q013 题面/答案/产品对/费率数字来“通过”。

## 2. 必读文件

- `docs/development-progress.md`（§14/§16/§17、Q013 现状）
- `contracts/api.md` §2.2（尤其 v2.4 槽位与澄清/多产品客观对比）、§2.2.1 product_qa；
  `contracts/data-model.md` §1.6（v2.4 `pending_clarification` 口径）、§1.7；
  `contracts/CHANGELOG.md` v2.4 / v2.3 / v2.1
- `docs/change-requests/worker-l-q13-diagnosis.md`（APPROVED，行为边界与影响）
- `docs/reports/worker-l-q13-diagnosis.md`（§1 根因与 file:line、§2 最小修复/测试矩阵/风险）
- 代码：`processor/query_processor/dialogue.py`、`service.py`、`nodes/a_intent.py`、
  `nodes/b_rewrite.py`、`query_normalization.py`、`nodes/c_retrieve.py`、`nodes/d_rerank.py`、
  `nodes/e_judge.py`、`nodes/f_generate.py`、`nodes/g_compliance.py`、`graph.py`、`state.py`、
  `models.py`、`prompts/*`
- 测试：`tests/processor/query_processor/test_dialogue_v2.py`、`test_rw005_recall.py`、
  `test_retrieve.py`、`test_rerank.py`、`test_guest_policy.py`、`test_filters.py`、
  `test_integration_pipeline.py`（默认 integration，不直接运行真实依赖；只作期望参考）
- `docs/evaluation/phase2-plan.md` §5（P1 行为要求/验收/所有权）

## 3. 所有权与允许修改

**可改且只可改：**

- `processor/query_processor/**`
- `tests/processor/query_processor/**`
- `docs/reports/worker-n-q13-compare.md`
- `docs/change-requests/**`（只有确需契约/口径裁决时；本 CR 已批准，优先不新增）

**禁止：** 见 §1；尤其不得改 `dialogue.resolve_products` 既有 `ambiguous_product` 返回值语义
（既有 `test_rw005_recall.py` / `test_dialogue_v2.py` 锁定的单元行为），除非报告明确证明且不
破坏契约；不得删/放宽评审要求。

## 4. 功能要求（对应 v2.4 契约）

1. **显式多产品客观对比走正常链路**：
   - 当用户问题显式命中 ≥2 只目录基金（`resolve_products(...).explicit == True` 且产品数 ≥2）
     且问题文本包含明确客观比较语义（如 区别/不同/差异/对比/比较/相比/分别/各自/哪个/哪一个/
     哪种/更/高低/一样吗/是否相同/优劣/vs/versus 等，可维护确定性词表；仅「和/与」不足），
     且比较对象为 `product_qa` 允许的客观属性（费率、风险等级、投资范围、代码、规则等）时：
     - `dialogue.prepare_turn` 不得生成 `ambiguous_product` 单选澄清 shortcut；
     - 保留完整问题（两个产品名/代码与比较条件）进入意图规范化/强制重写/检索/精排/判定/
       生成正常链路；
     - `pending_clarification=null`，不写入单产品 `slots.fund_code`/`product_name`；
       `resolved_funds`/`queried_funds` 按首次出现包含 ≥2 款目录基金；
     - 不把多产品对比错误折算为某一个单产品；后续 `finalize_turn`/槽位合并不得被意图 LLM 的
       单产品槽覆盖/裁剪问题中另一个显式产品；
     - `intent=product_qa`、`answer_source=kb`（有引用时）、`refused=false`，正常返回并列客观
       信息与可追溯引用；不改变 answer_source/SSE/Message 字段。
2. **保留澄清边界（不得回归）**：
   - 缺产品（「管理费是多少？」/「这个基金的管理费是多少？」）→ `missing_product`；
   - 持仓上下文多选但**无比较语义**（如 `selected_products=['005827','110006']` +「我的基金
     风险等级是什么？」）→ `ambiguous_product` 单选澄清；
   - 点名 ≥2 产品但**无比较语义**（如「易方达纯债债券A和易方达增强回报债券A」）→ 默认仍
     `ambiguous_product` 澄清（按 CR 边界）；
   - 份额歧义（如「C类」）→ `ambiguous_share_class` 及回复恢复；缺日期/天气城市/重名区县
     澄清及恢复；澄清轮不转 `no_evidence`；guest v2.3 能力门（guest weather/general/small_talk
     固定登录引导、guest product_qa 正常 RAG）与拒答/收益承诺/handoff 全部保持原行为。
3. **改写/检索/生成保真**：
   - `validate_rewritten_query` 必须保证改写前后目录产品集合不丢失（丢失任一产品或比较条件时
     回退 `normalized_question`）；对显式对比轮的确定性补全不得只补单一产品；
   - 复用既有 `c_retrieve` 多产品过滤/逐产品召回与 `d_rerank` 分产品 round-robin，不强改检索
     核心逻辑（除非测试证明必要且保持单变量）；
   - 生成/合规/引用按既有逻辑输出两款并列事实与引用，不得通过放宽 no_evidence/引用校验/
     删除比较条件/硬编码 Q013 答案来过测。
4. **不要做**：不改 `resolve_products` 对多产品返回 `ambiguous_product` 的既有语义；不改契约/
   config/utils/web；不新增 API/SSE/Message 字段；不调整检索阈值；不改无关澄清/天气/guest 逻辑。

## 5. 测试要求

必须新增/更新离线测试（mock/Fake LLM/检索，不真实网络/服务）：

1. **Q013 原题**「易方达纯债债券A和易方达增强回报债券A的管理费与风险等级有什么区别？」：
   - `prepare_turn`：`shortcut=False`、`pending_clarification=None`、问题文本保留两产品；
     `queried_funds`/`resolved_funds` 含两款目录基金代码；
   - 正常链路（mock 可区分两产品文档的检索/重排/判定/生成/合规）返回 `refused=false`、
     `answer_source=kb`、`citations>0`（覆盖两产品文档为佳）、`intent=product_qa`、
     `pending_clarification=None`；断言不再出现“您提到了多只基金，请问本次想查询哪一只”与
     0 引用；
   - 断言业务代码没有硬编码 Q013 答案（测试只检查通用行为/来源引用，不依赖固定生成的文字）。
2. **更新旧断言**：`tests/processor/query_processor/test_dialogue_v2.py:182-185`
   「易方达货币A和易方达蓝筹精选混合A哪个管理费低？」由 `ambiguous_product` 澄清改为显式
   对比正常链路（按 v2.4）；并新增/保留测试确保 `resolve_products` 本身返回值语义未被破坏。
3. **不回归矩阵**：缺产品、无比较词双产品、持仓多选无比较、份额歧义及恢复、天气城市/重名
   区县澄清、澄清轮 no_evidence、guest 能力门、投资建议/收益承诺拒答、转人工、
   Rewrite 保真（丢失产品/比较条件回退）、多轮上一轮单产品槽不影响下一轮显式多产品对比。
4. **运行**：

```powershell
uv run --no-sync pytest tests/processor/query_processor -m "not integration" -q
uv run --no-sync pytest tests/processor/query_processor/test_dialogue_v2.py tests/processor/query_processor/test_rw005_recall.py tests/processor/query_processor/test_guest_policy.py -q
uv run --no-sync pytest -m "not integration" -q
```

- 基线当前全量离线 **847 passed, 78 deselected**；新增测试后应为 847+新增全部通过、0 failed、
  78 deselected 不变；不得跳过/删除既有非相关测试。
- 不要运行真实 8001/8002 或 `pytest -m integration` 的真实依赖用例；可在报告中列出合并后
  Supervisor 将做的真实复验项（Q013 真服务、缺产品/持仓多选澄清、天气/通用/转人工/8+8 冒烟）。

## 6. 报告与提交

- `docs/reports/worker-n-q13-compare.md`：契约 v2.4 对应、根因回指 Worker L、实现文件/函数/
  分支说明、为何不硬编码、测试矩阵与原始结果（模块/全量计数）、Q013 离线前后证据、保留澄清
  清单、所有权 diff、残余风险/待 Supervisor 真实复验项、遗留/CR。
- `git diff --name-only main...HEAD` 只含 `processor/query_processor/**`、
  `tests/processor/query_processor/**`、`docs/reports/worker-n-q13-compare.md`（及必要
  `docs/change-requests/**`）。
- 提交到 `feat/q13-multi-product-compare` 并 push origin 分支；不合并 main、不 push main；
  GitHub 502 重试并在 `worker_done` 给 commit hash。

Placement: this machine (local), the user named the local Orca environment.
