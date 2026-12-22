# Rework 返工单 · import-processor（Worker A）

> 来源：Supervisor（`main`）　｜　首次提出：2026-12-21（旧 23 份语料）　｜　**v2 更新：2026-12-21（方向 C · 易方达单公司新语料 21 份，commit `50fc2c2`）**
> 触发：`main` 用真实 import_server（`WORKFLOW_MODE=real`）导入新语料（19/19 completed），逐份对照 `data/seed/manifest.json`（v2）与离线单测结果。

## 0. 与旧 RW-002 的关系（旧条目作废）

- **旧 RW-002（针对旧 23 份语料：天弘余额宝 / 建投理财 / 华夏科创50 / 招商白酒 / 兴全合润 / 浦银理财 等）随语料替换 `50fc2c2` 已作废**，旧文档已从知识库清除，不再要求修复；旧观察仅存档于此：
  - 旧语料曾出现：招商白酒概要/季报 R5（参考 R4）、兴全合润概要 R3（参考 R4）、浦银理财 product_type 现金管理类（manifest 固收类）、effective_date 取基金合同生效日 / 中文数字日期未解析等。
- 以下为 **v2 新语料**（8 只易方达产品 + 1 份产品目录 md，共 21 份；其中 19 份已入库，2 份资料概要留给用户导入页测试不入库）上的偏差与要求。

## RW-002（v2）新语料元数据偏差、目录文档规则与离线单测适配

### 1) `product_name` 不符（3 份，取到 A 类份额简称而非基金全称）

| 真实导入文件名 | 当前输出 | manifest 期望 |
|---|---|---|
| `易方达纯债债券A-基金产品资料概要更新-20261130.pdf` | `易方达纯债债券A` | `易方达纯债债券型证券投资基金` |
| `易方达蓝筹精选混合A-基金产品资料概要更新-20261130.pdf` | `易方达蓝筹精选混合A` | `易方达蓝筹精选混合型证券投资基金` |
| `易方达沪深300ETF联接基金-2026年第3季度报告.pdf` | `易方达沪深300ETF联接基金` | `易方达沪深300交易型开放式指数发起式证券投资基金联接基金` |

- 说明：其余 15 份产品文档 `product_name` 与 manifest 一致；产品资料概要的 H1/标题含「（易方达纯债债券A）」份额简称，规则取了简称。期望优先基金全称（可从 H1 主体 + 文件名/正文「基金名称/基金全称」提取；份额简称不覆盖全称）。

### 2) `risk_level` 不符（4 份）

| 真实导入文件名 | 当前输出 | manifest 期望 | 备注 |
|---|---|---|---|
| `易方达安心回报债券A-基金产品资料概要更新-20261130.pdf` | `R2` | `R3` | 同产品季报输出 R3 正确 |
| `易方达纯债债券型证券投资基金-更新的招募说明书-20261130.pdf` | `R5` | `R2` | 同一产品概要/季报均 R2；招募说明书正文疑似「科创板/创业板/高风险」等泛化词误触发 R5 |
| `易方达沪深300ETF联接基金-2026年第3季度报告.pdf` | `R5` | `R4` | 股票指数基金应 R4；非科创板/创业板等高风险品种 |
| `易方达消费行业股票型证券投资基金-2026年第3季度报告.pdf` | `R5` | `R4` | 同上 |

- 期望：按 02 PRD §5.3 保守口径并对照 manifest（v2）参考值；R5 仅在产品本身属于科创板/创业板/北交所/杠杆/商品/QDII 等高风险品种或明确「高风险」时给出，不因投资范围泛化提及或招募说明书通用风险条款触发；同一产品多份文档口径一致（参考：易方达货币 R1、纯债 R2、增强回报 R3、安心回报 R3、蓝筹精选 R4、消费行业 R4、沪深300ETF联接 R4、中国互联网50ETF R5）。

### 3) 自建产品目录文档规则缺失（1 份）

| 真实导入文件名 | 当前输出 | manifest 期望 |
|---|---|---|
| `易方达基金智能客服-产品目录与能力说明.md` | product_name=`易方达基金智能客服`、product_type=`现金管理类`、risk_level=`R1`、source_type=`fund_prospectus` | product_name=`易方达基金产品目录`、product_type=`其他`、risk_level=`未知`、source_type=`other` |

- 原因：目录正文列出 8 只产品的类型/风险等级/「招募说明书」等字样，规则按首个关键词命中。期望：识别自建目录/能力说明类文档（文件名或 H1 含「产品目录」「能力说明」，或非公告来源的 .md），直接输出上述 manifest 值，不走基金公告关键词规则（可加 LLM 结果校验）。

### 4) `effective_date`（4 份季报、4 份招募说明书取到基金合同生效日）

- 产品资料概要 5 份均正确（`2026-11-18` / `2026-11-30`）；季报 4 份正确（`2026-10-27`：货币/纯债/增强回报/安心回报）；目录 md 为 `""`。
- 异常（当前值均为基金合同生效日/成立日，期望为文档自身日期）：

| 真实导入文件名 | 当前输出 | 期望 |
|---|---|---|
| `易方达中国互联网50ETF-2026年第3季度报告.pdf` | `2017-01-04` | `2026-10-27`（报告送出/披露日期，与同类季报一致） |
| `易方达沪深300ETF联接基金-2026年第3季度报告.pdf` | `2013-03-06` | `2026-10-27` |
| `易方达消费行业股票型证券投资基金-2026年第3季度报告.pdf` | `2010-08-20` | `2026-10-27` |
| `易方达蓝筹精选混合型证券投资基金-2026年第3季度报告.pdf` | `2018-09-05` | `2026-10-27` |
| `易方达货币市场基金-更新的招募说明书-20260626.pdf` | `2005-02-02` | `2026-06-26`（文件名/更新日期） |
| `易方达纯债债券型证券投资基金-更新的招募说明书-20261130.pdf` | `2012-05-03` | `2026-11-30` |
| `易方达蓝筹精选混合型证券投资基金-更新的招募说明书-20261130.pdf` | `2018-09-05` | `2026-11-30` |
| `易方达中国互联网50ETF-更新的招募说明书-20261210.pdf` | `2017-01-04` | `2026-12-10` |

- 期望：优先文档自身日期（正文「报告送出日期 / 更新日期 / 公告日期 / 编制日期」或文件名日期）；解析中文数字日期（如「二〇二六年十月二十七日」→ `2026-10-27`）；仅当确实找不到文档日期时才回退 `基金合同生效日` 并写 `warning`。未知仍按契约 v1.4 输出 `""`（不使用 `null`）。

### 5) 离线单测需同步适配（当前 main 全量离线：507 passed / 12 failed，其中 10 个属本模块）

- `tests/processor/import_processor/test_seed_rules.py`
  - `test_seed_corpus_present` 断言 `len(items) == 23` → 新 manifest 为 21 条（应改为读取 manifest 实际条数，不硬编码）。
  - `test_rules_match_manifest_from_title_and_filename`（6 个参数化用例失败）→ 对应上述 2)/3)/1) 的规则偏差，修规则后应通过；`BODY_DEPENDENT` 需要覆盖目录 md 与正文依赖项。
  - `test_seed_md_txt_decode_clean_metadata_and_chunk[md|txt]` 引用已删除的旧天弘 `.md`/`.txt` → 改为新语料（如目录 md；TXT 已无种子样本，可保留离线合成样本）。
- `tests/processor/import_processor/test_service.py::test_run_import_completed_result`：断言 `result.trace_id is None  # Langfuse not configured in offline env`，但 `.env` 现已配置真实 Langfuse，离线单测产生真实 `trace_id` 而失败 → **离线单测须隔离外部配置**（如 monkeypatch 关闭 observability/Langfuse 或 fake SDK，勿依赖 `.env` 是否配置）。
- （另 2 个失败在 `tests/web/import_server/test_auth_pages.py`、`tests/web/query_server/test_pages_auth.py`，是契约 v1.4 品牌文案更新所致，由 Worker C/D 处理，不属于本单。）

### 完成要求

1. 仅在自己所有权路径内修复（`processor/import_processor/**`、`tests/processor/import_processor/**`、报告/CR），不改契约/共享层/`data/seed/`。
2. 修复后重新导入受影响文档（`uv run python -m processor.import_processor.cli --file <path>` 或由 supervisor 在 import_server「重新导入」），确认与 `data/seed/manifest.json` 一致（6 键）；supervisor 负责在 `main` 重导并复核 Mongo/Milvus 数量（19 份文档 chunks 总数应保持 1252 或按新结果同步）。
3. `uv run pytest tests/processor/import_processor -m "not integration"` 全绿（含新语料用例）。
4. 在 `docs/reports/import-processor.md` 追加 `RW-002 RESOLVED: 改动文件 + 受影响文档 6 键元数据输出`，push 分支；supervisor 复验后在 `docs/reports/supervisor.md` 写 `VERIFIED`。

- **优先级**：中高（影响页面筛选：按 `权益类/R4`、`固收类`、`混合类` 过滤与产品名自动聚焦（product_name 为份额简称时与"已入库产品名"匹配不一致）；不影响已完成导入的问答主链路）。

## RW-002（v2）重导记录（Supervisor，2026-12-22）

- 08:33–08:47 Supervisor 用 `temp-files/reimport_rw002.py` 对 12 份受影响文档执行重导：**12/12 completed**（日志 `temp-files/reimport_rw002.log`，结果 `temp-files/reimport_rw002_result.json`；最后一份 08:47:02 完成）。
- **状态：重导完成，待收口** —— 待 VM `192.168.10.50` 可达后核对 Mongo `documents` / `chunks`、Milvus `fin_chunks_v1` 总数一致性与 6 键元数据对照 `data/seed/manifest.json`；通过后在 `docs/reports/supervisor.md` 写 `VERIFIED`，本单关闭。重导不改变"2 份资料概要留作导入页手工测试、不入库"的口径。
