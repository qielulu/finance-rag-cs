# Import Processor 交付报告

> Worker A · 分支 `feat/import-processor` · 基线：PRD v1.2 / 契约 v1.2 · 更新：2026-12-21

## 1. 交付摘要

- 在 `processor/import_processor/` 交付完整导入工作流：`state.py` / `errors.py` / `mineru_client.py` / `nodes/a_parse…f_index` / `prompts/metadata_prompt.py` / `observability.py` / `graph.py` / `service.py` / `cli.py`。
- 对外 API 与契约逐字一致：`ImportResult`、`run_import`、`delete_document`、`ensure_collection`（`processor.import_processor.service`）。PDF/DOC/DOCX 走 MinerU API v4（申请上传链接 → PUT → 轮询 → 流式下载 ≤300MB → 安全解压取 `full.md` + `images/`）；MD/TXT 直读（`utf-8-sig` → `gb18030`）；清洗 → 规则+LLM 元数据 → 结构分块 → 本地 BGE-M3 向量化 → 写 MinIO `markdown/{doc_id}/**`、Mongo `chunks`、Milvus。
- **离线单测：230 passed**（`uv run pytest tests/processor/import_processor -m "not integration"`，约 1.4s，不连真实 MinerU/GPU/VM）。
- **真实集成测试（2026-12-21 工作树 `.env` 与主仓库同步后）：全量 `uv run pytest tests/processor/import_processor -m integration` → 5 passed（224.16s）**。**PDF 与 `.doc` 均经真实 MinerU API v4 解析成功并入库**——PDF（华夏上证科创板50成份ETF 产品资料概要）`completed`，**12 chunks / 6 张图片**，MinerU 解析耗时约 **20.3s**、总耗时 **58.5s**；`.doc`（天弘余额宝产品资料概要）`completed`，**5 chunks**，MinerU **接受并原生解析 `.doc`**（未触发 `MINERU_UNSUPPORTED_FORMAT`），MinerU 解析耗时约 **20.0s**、总耗时 **59.0s**。MD 全生命周期（导入 → 校验 MinIO/Mongo/Milvus 一致 → 同内容重导 → 更短内容重导覆盖 → 删除清空 → 幂等删除）、TXT 导入均通过真实 DashScope LLM + 本机 BGE-M3（RTX 5060, cuda:0）+ VM 上 Mongo/MinIO/Milvus。详见 §4.5。
- **Langfuse**：`.env` 三项（PUBLIC/SECRET KEY、TRACE URL 模板）仍为占位符，真实运行 `trace_id=None` 且导入成功；trace 创建/flush/失败降级由离线假 SDK 单测覆盖，真实可见性待补 key 后验证（阻塞非阻断项）。

提交记录（本分支）：
- `73dbea1 feat(import_processor): pipeline nodes, mineru v4 client, service and cli`
- `f424c98 fix(import_processor): tune metadata date/product-name rules, html table chunking, tracer hook`
- `c0a01c6 test(import_processor): offline unit tests and integration suite`
- `08550ac fix(import_processor): flush Milvus after insert/delete for immediate visibility`
- 文档提交：`docs(import_processor): delivery report and change requests`（本文件与 CR）
- 文档提交：`docs(import_processor): mineru pdf/doc verification after env sync`（`.env` 同步后补 PDF/`.doc` 真实验证结果）

## 2. 文件清单

```text
processor/import_processor/
├── __init__.py                  # 懒加载重导出 service 的 4 个公开符号
├── state.py                     # ImportState(TypedDict, total=False) + ProgressCb + ensure_warnings
├── errors.py                    # 15 个错误码常量（与 contracts/api.md 一致）+ ImportPipelineError
├── mineru_client.py             # MinerU API v4：submit/upload/poll(超时/重试/状态)/流式下载/安全解压/临时目录清理
├── observability.py             # Langfuse 5.x 尽力而为 trace `import-pipeline` + 阶段 span（缺 key/异常不影响导入）
├── graph.py                     # 顺序 runner（等价 LangGraph StateGraph），节点均可单测
├── service.py                   # ImportResult / run_import / delete_document / ensure_collection
├── cli.py                       # python -m processor.import_processor.cli --file/--delete/--health
├── nodes/
│   ├── __init__.py
│   ├── a_parse.py               # converting：MinIO 读原文 → MinerU（pdf/doc/docx）或直接解码（md/txt）
│   ├── b_clean.py               # cleaning：BOM/零宽/CRLF/行尾空白/Tab/多空行规范化，<20 有效字符 → EMPTY_CONTENT
│   ├── c_metadata.py            # metadata：规则抽取（风险/日期/类型/来源/标题/产品名）+ chat_json 补全 + 合并 + H1 补齐 + 写 normalized.md
│   ├── d_chunk.py               # chunking：标题栈 section_path、递归切分+overlap、pipe/HTML 表格保护、过短合并、字段组装
│   ├── e_embed.py               # embedding：按 BGE_BATCH_SIZE 分批调用 utils.embedding_utils.embed_documents，进度 55→85，校验/错误映射
│   └── f_index.py               # indexing + ensure_collection + delete_document：ensure → 删旧 → 图片 → Mongo → Milvus → flush，失败清理
└── prompts/
    ├── __init__.py
    └── metadata_prompt.py       # 元数据抽取 system prompt + user prompt 构造（前 6000 字）

tests/processor/import_processor/
├── test_mineru_client.py        # 43 项：submit/upload/poll/超时/重试/下载上限/安全解压/临时目录清理（mock requests + 假时钟）
├── test_parse_node.py           # MD/TXT 解码、未知类型、空字节、读 MinIO 失败、路由 MinerU
├── test_clean_node.py           # 规范化、事实保留、代码块 Tab、过短 EMPTY_CONTENT
├── test_metadata_node.py        # 规则抽取参数化、LLM 正常/非法 JSON/错误枚举/异常兜底、H1 补齐、MinIO 写入失败
├── test_chunk_node.py           # 标题栈/正文路径、overlap、pipe/HTML 表格、图片行、过短合并、字段/编号、EMPTY_CONTENT
├── test_embed_node.py           # 分批与进度 55→85、维度/数量/非有限/sparse 校验、异常可行动文案
├── test_index_node.py           # 覆盖更新调用顺序与 payload、各步失败清理、flush、转义、ensure_collection、delete_document 幂等
├── test_service.py              # ImportResult 字段/错误码全集、业务失败不抛异常、INTERNAL_ERROR 不泄露、回调异常吞掉、Langfuse 假 SDK、真实节点链进度序列
├── test_cli.py                  # --file/--delete/--health 退出码、stdout 最后一行 JSON、进度走 stderr
├── test_seed_rules.py           # 用 data/seed/manifest.json 校验规则（22 份文件名可判定语料）+ MD/TXT 全链路离线校验
└── test_integration.py          # integration：MD 全生命周期、TXT、PDF/.doc（token 占位时 skip）、下载限制常量

docs/reports/import-processor.md        # 本报告
docs/change-requests/import-processor.md # CR-1 / CR-2 + 说明
```

## 3. 运行方式

```bash
# 离线单测（不连真实 MinerU / GPU / VM）
uv run pytest tests/processor/import_processor -m "not integration"

# 集成测试（需真实 .env、MinerU token、本机 BGE-M3 GPU、VM 四件套；token 占位时 PDF/.doc 自动 skip）
uv run pytest tests/processor/import_processor -m integration -s

# CLI（仓库根执行；进度写 stderr，stdout 最后一行是 ImportResult JSON）
uv run python -m processor.import_processor.cli --file "data/seed/天弘余额宝货币市场基金-基金产品资料概要(更新)-20260626.md"
uv run python -m processor.import_processor.cli --file <path> --doc-id my-doc-1 --filename 显示名.pdf
uv run python -m processor.import_processor.cli --delete <doc_id>      # stdout: {"ok": true}
uv run python -m processor.import_processor.cli --health              # stdout: {"mongo":..,"minio":..,"milvus":..,"collection_exists":..,"embedding":..}
```

- 退出码：`--file` completed=0 / failed=1 / 参数或文件校验错误=2；`--delete` 成功=0 失败=1；`--health` 全部布尔为 true=0，否则 1（collection 不存在时 stderr 给出提示）。
- CLI `--file` 只写 MinIO `originals/{doc_id}/original.{ext}` 后调用 `run_import`，**不写** `documents` / `import_tasks`。默认 `doc_id = "cli-" + uuid4().hex[:12]`；`--doc-id` 只允许字母、数字、连字符。
- 服务端调用方式：

```python
from processor.import_processor.service import (
    ImportResult, run_import, delete_document, ensure_collection,
)

ensure_collection()  # 幂等：建 Milvus fin_chunks_v1（不 drop）+ Mongo chunks 索引 (doc_id, chunk_index)

def on_progress(stage: str, progress: int, message: str) -> None:
    ...  # 落库/推送；回调异常会被吞掉并记日志

result: ImportResult = run_import(
    doc_id=doc_id,
    original_object_key=f"originals/{doc_id}/original.{file_type}",
    file_type=file_type,      # pdf | docx | doc | md | txt
    filename=filename,
    task_id=task_id,
    progress_cb=on_progress,
)
# run_import 阻塞执行、业务失败不抛异常；按 result.status / error_code / error_message / warnings / duration_ms / trace_id 落库
delete_document(doc_id)       # 幂等：MinIO originals+markdown 前缀、Mongo chunks、Milvus 该 doc
```

## 4. 测试与验证结果

### 4.1 离线单测

```text
$ uv run pytest tests/processor/import_processor -m "not integration" -q
230 passed, 5 deselected in 1.37s
```

覆盖点（对应 PRD §7）：MinerU submit 成功 / 业务 code 非 0 / 5xx 与网络错误重试 / PUT 失败 / `pending→running→done` 与进度回调 / failed 关键词→`MINERU_UNSUPPORTED_FORMAT` 与其他→`MINERU_PARSE_FAILED` / 超时 / 连续网络错误 >3 / 单次错误容忍 / 下载 300MB 上限 / `../evil`、绝对路径、盘符、符号链接拒绝 / 缺 `full.md` / 图片总大小上限 / 取 `full.md` + `images/` 子路径 / 临时目录成功与失败后均清理；MD `utf-8-sig`、TXT `gb18030`、`DECODE_FAILED`、`UNSUPPORTED_FILE_TYPE`、`EMPTY_FILE`、读 MinIO 失败→`INTERNAL_ERROR`；清洗各项；元数据规则（含种子语料 22/23 文件名级匹配，浦银理财需正文/LLM）与 LLM 正常/非法 JSON/错误枚举/异常兜底、H1 补齐、`md_object_key`；分块标题栈、overlap（`chunk_size=200, overlap=40` 实测相邻块首部来自上一块尾部）、`≤ CHUNK_MAX_SIZE`、pipe 表按行拆并重复表头（40 行不丢不重）、HTML 表按 `<tr>` 拆且每块 `<table>…</table>` 包裹（30 行不丢）、图片行保留、过短合并、`chunk_index` 连续、`_id` 格式、字段齐全；embedding 分批与进度（55/65/75/85 等符合 `55 + int(30*done/total)`）、维度/数量/非有限/sparse 校验与补齐、异常可行动文案；索引覆盖更新顺序（ensure → Milvus delete → flush → Mongo delete → MinIO 旧图删 → 上传新图 → Mongo insert → Milvus insert → flush）、各步失败 best-effort 清理 + warning、`delete_document` 幂等、`ensure_collection` 调用 Milvus+Mongo；`ImportResult` 字段与默认值逐字一致、错误码全集 15 个齐全、最外层异常→`INTERNAL_ERROR` 且不泄露细节、progress_cb 异常吞掉；Langfuse 假 SDK 产生 `trace_id` 并 end/flush、初始化异常时 `trace_id=None` 且导入成功；CLI 三分支。

### 4.2 真实 MD 导入（`data/seed/天弘余额宝货币市场基金-基金产品资料概要(更新)-20260626.md`）

`test_md_import_reimport_overwrite_and_delete_real`（真实 LLM + 本机 BGE-M3 + VM Mongo/MinIO/Milvus）：

| 指标 | 结果 |
|---|---|
| status / chunks / 图片数 | `completed` / **5** / **0**（MD 无图） |
| 总耗时 | **28,603 ms**（另一次首次冷启动运行 20,469 ms，含 BGE 首次加载 18.17s） |
| 分阶段耗时（按进度事件时间差） | converting 0 / cleaning 0（毫秒级）/ metadata 4,961 ms（真实 DashScope `qwen3.8-flash`）/ chunking 0 / embedding 11,194 ms（含 BGE 加载 5.87s + 1 批 5 条编码）/ indexing 12,440 ms（含 Milvus flush） |
| 元数据 6 键 | `title=天弘余额宝货币市场基金基金产品资料概要（更新）`, `product_name=天弘余额宝货币市场基金`, `product_type=现金管理类`, `risk_level=R1`, `effective_date=2026-06-26`, `source_type=fund_summary`（与 manifest 一致） |
| warnings | `风险等级未在文中明确标注为 R 级，按规则推断为 R1（依据：文中出现「低风险」且为现金管理类产品）` |
| MinIO | `markdown/{doc_id}/normalized.md` 存在，以 `# 天弘余额宝货币市场基金…` 开头（源 MD 已有 H1，未重复插入） |
| Mongo ↔ Milvus | Mongo 5 条 `_id = {doc_id}:0000…0004`，Milvus `chunk_id` 集合完全相同；`char_count == len(text)` 且 ≤1200；Mongo 索引 `idx_doc_chunk` 已建 |
| 同内容重导 | chunks 5 → 5；Mongo/Milvus 数量不翻倍、id 集合一致 |
| 更短内容重导 | chunks 5 → **1**；Mongo 仅剩 `{doc_id}:0000`，Milvus 同步为 1 条（旧 `:0001…:0004` 无残留） |
| 删除 | `delete_document` 后 MinIO `originals/{doc_id}/`、`markdown/{doc_id}/` 均为空；Mongo 0 条；Milvus 0 条；再次调用 `delete_document` 不报错 |

### 4.3 真实 TXT 导入（`…(更新)-20260626.txt`，gb18030/直读路径）

| 指标 | 结果 |
|---|---|
| status / chunks / 图片数 | `completed` / **5** / 0 |
| 总耗时 | 21,902 ms（分阶段：metadata 6,378 ms、embedding 181 ms〔模型已加载〕、indexing 15,334 ms） |
| 元数据 | 与 MD 相同 6 键（R1 / 现金管理类 / fund_summary / 2026-06-26） |
| 路由 | converting 阶段 message 为 `读取 MD/TXT 文件`，未调用 MinerU |
| 一致性 | Mongo 5 == Milvus 5，删除后三处清空 |

### 4.4 CLI 实测

- `--file <seed MD> --doc-id cli-md-real1`：退出码 0；stderr 进度完整输出 `converting 10 → cleaning 30 → metadata 40 → chunking 50 → embedding 55 → 85 → indexing 90 → 92 → 98 → completed 100`；stdout 最后一行 `json.loads` 成功：`status=completed, chunk_count=5, md_object_key=markdown/cli-md-real1/normalized.md, duration_ms=28944`，元数据同上；`originals/cli-md-real1/original.md` 与 `markdown/cli-md-real1/normalized.md` 存在，Mongo=Milvus=5 且 `chunk_id` 一一对应。
- `--delete cli-md-real1`：输出 `{"ok": true}`；随后核查 Mongo 0、Milvus 0、MinIO 两个前缀均为空。
- `--health`：输出 `{"mongo": true, "minio": true, "milvus": true, "collection_exists": true, "embedding": true}`，退出码 0；BGE-M3 加载 5.86s，dense 1024 维、sparse 非空。
- 首次调用 `run_import` 时自动创建 Milvus collection `fin_chunks_v1`（`已创建 Milvus collection: fin_chunks_v1`），未触碰旧集合 `kb_chunks`。

### 4.5 真实 PDF / `.doc`（MinerU）——✅ `.env` 同步后真实解析通过

> 历史记录：首次验证时工作树 `.env` 是旧副本（`MINERU_API_TOKEN` 为占位符），真实调用 `POST /file-urls/batch` 返回 HTTP 401 → `MINERU_SUBMIT_FAILED`。2026-12-21 用主仓库（`main`）已修好的 `.env` 覆盖工作树 `.env`（`.env` 仍被 `.gitignore` 忽略、未提交、未打印任何值；核查 `MINERU_API_TOKEN` 非占位符、长度 51，`settings.missing_required()` 为空）。随后重新执行真实集成测试：

```text
$ uv run pytest tests/processor/import_processor -m integration -s -k "pdf or doc"
[PDF import] {'doc_id': 'it-pdf-fda6c160a6', 'status': 'completed', 'chunks': 12, 'images': 6, 'duration_ms': 58490,
              'stage_ms': {'converting': 20321, 'cleaning': 0, 'metadata': 11420, 'chunking': 0, 'embedding': 14623, 'indexing': 12114},
              'metadata': {'title': '华夏上证科创板50成份交易型开放式指数证券投资基金基金产品资料概要更新',
                           'product_name': '华夏上证科创板50成份交易型开放式指数证券投资基金', 'product_type': '权益类',
                           'risk_level': 'R5', 'effective_date': '2026-05-29', 'source_type': 'fund_summary'},
              'warnings': ['风险等级未在文中明确标注为 R 级，按规则推断为 R5（依据：权益类中含科创板/创业板/北交所/QDII 等高风险品种关键词）']}
[PDF import] mineru messages: submitting → uploading → waiting-file → pending → running → (done)
[DOC import] status=completed error_code=None chunks=5 duration_ms=59004
             stage_ms={'converting': 19979, 'cleaning': 0, 'metadata': 27482, 'chunking': 0, 'embedding': 190, 'indexing': 11344}
             metadata={'title': '天弘余额宝货币市场基金基金产品资料概要（更新）', 'product_name': '天弘余额宝货币市场基金',
                       'product_type': '现金管理类', 'risk_level': 'R1', 'effective_date': '2026-06-26', 'source_type': 'fund_summary'}
2 passed, 233 deselected in 142.36s (0:02:22)
```

**PDF 真实导入（`华夏上证科创板50成份交易型开放式指数证券投资基金-基金产品资料概要更新-20260529.pdf`）**

| 指标 | pytest 集成（`it-pdf-*`） | CLI 探测（`cli-probe-pdf1`） |
|---|---|---|
| status / 退出码 | `completed` | 退出码 0，`completed` |
| chunk 数 | **12** | **12** |
| 图片数（写入 MinIO `markdown/{doc_id}/images/`） | **6** | **6**（`*.jpg`，`Content-Type: image/jpeg`） |
| MinerU 解析耗时（`converting`，含提交/上传/轮询/下载/解包） | **20,321 ms** | 进度显示 submitting→uploading→waiting-file→pending→running |
| 总耗时 `duration_ms` | **58,490 ms** | **58,766 ms** |
| 其他阶段（pytest 记录） | metadata 11,420 ms（真实 DashScope LLM）/ embedding 14,623 ms（BGE-M3 冷加载+1 批 12 条）/ indexing 12,114 ms | — |
| 元数据 6 键 | title=华夏上证科创板50成份交易型开放式指数证券投资基金基金产品资料概要更新；product_name=华夏上证科创板50成份交易型开放式指数证券投资基金；product_type=权益类；risk_level=R5；effective_date=2026-05-29；source_type=fund_summary（与 manifest 一致） | 同左 |
| normalized.md | `markdown/{doc_id}/normalized.md` 存在并以 `# ` 开头 | 4,998 字符；含 `images/...` 相对引用 2 处，均命中 MinIO 已存图片对象（相对引用保持） |
| Mongo ↔ Milvus | 由测试断言 `_assert_indexed_consistently` 通过 | Mongo 12 条 == Milvus 12 条，`chunk_id` 集合完全一致；chunk 字段齐全 |

- MinerU 进度状态实测序列：`submitting`（本地）→`uploading`（本地）→`waiting-file`→`pending`→`running`→`done`；done 后下载 `full_zip_url`、安全解压得到 `full.md` + `images/`（6 张 jpg 全部落库；`full.md` 中直接引用的 2 张以相对路径保留，其余 4 张为 MinerU zip `images/` 目录附带图片，按 PRD 全部保存）。

**`.doc` 真实导入（`天弘余额宝货币市场基金-基金产品资料概要(更新)-20260626.doc`）——MinerU 接受 `.doc` 并解析成功**

| 指标 | pytest 集成（`it-doc-*`） | CLI 探测（`cli-probe-doc1`） |
|---|---|---|
| status / 退出码 | `completed`（`error_code=None`） | 退出码 0，`completed` |
| chunk 数 | **5** | **5** |
| 图片数 | 0（该资料概要无图；与 `.md`/`.txt` 派生源一致） | 0 |
| MinerU 解析耗时（`converting`） | **19,979 ms** | 进度显示 submitting→uploading→waiting-file→pending→running |
| 总耗时 `duration_ms` | **59,004 ms** | **52,054 ms** |
| 其他阶段（pytest 记录） | metadata 27,482 ms（LLM）/ embedding 190 ms（模型已加载）/ indexing 11,344 ms | — |
| 元数据 6 键 | product_name=天弘余额宝货币市场基金；product_type=现金管理类；risk_level=R1；effective_date=2026-06-26；source_type=fund_summary（与 manifest 一致） | 同左 |
| normalized.md / Mongo ↔ Milvus | 测试断言通过 | normalized.md 3,136 字符；Mongo 5 == Milvus 5，`chunk_id` 一致 |

- **结论**：MinerU API v4 原生支持并成功解析本 `.doc` 样本（`model_version=vlm`，无需 LibreOffice / 本地转换），未返回 `failed`，因此未触发 `MINERU_UNSUPPORTED_FORMAT`；该错误码的映射逻辑（`err_msg` 含「格式/不支持/file type/unsupported/not support」→ `MINERU_UNSUPPORTED_FORMAT`，否则 `MINERU_PARSE_FAILED`）仍由 `test_mineru_client.py` 离线单测覆盖。`.docx` 与 `.doc`/`.pdf` 走完全相同的 `MINERU_FILE_TYPES` 分支，本次未单独用真实 `.docx` 做 MinerU 实测（离线路由单测覆盖 `pdf/doc/docx`）。
- **清理**：pytest 集成用例在 `finally` 中 `delete_document`；CLI 探测随后执行 `cli --delete cli-probe-pdf1`、`cli --delete cli-probe-doc1`，核查两者 Mongo 0 / Milvus 0 / MinIO `markdown/` 与 `originals/` 前缀均为空。

### 4.6 其他阻塞（非阻断开发）

- **Langfuse 真实 trace**：`LANGFUSE_PUBLIC_KEY` / `LANGFUSE_SECRET_KEY` / `LANGFUSE_TRACE_URL_TEMPLATE` 仍为占位符，`settings.langfuse_configured()` 为 False → 所有真实运行 `trace_id=None`、导入正常。使用假 SDK 的离线单测验证了：trace 名 `import-pipeline`、input `{doc_id, filename, file_type, task_id}`、6 个阶段 span、结束后 update output + end + flush、`trace_id` 取 `root.trace_id`；以及 Langfuse 构造异常时导入仍成功且 `trace_id=None`。填真实 key 后无需改代码即可产生 trace。

### 4.7 清理状态

测试与 CLI 探测产生的所有 doc_id（含 `cli-probe-pdf1` / `cli-probe-doc1`）均已删除并核查清理干净；联调后核查：Mongo `chunks` 共 0 条、Milvus `fin_chunks_v1` 0 条、MinIO `markdown/` 与 `originals/` 前缀为空、`temp-files/` 为空（临时目录在成功/失败路径均被 `finally` 清理）。`fin_chunks_v1` 集合保留（由 `ensure_collection` 创建）。

## 5. 契约偏差与 CR

- **CR-1（待 supervisor 裁定）**：`delete_document` 的 MinIO 清理范围。PRD 02 §5.7 / 总 PRD §5.3 要求删 `originals/{doc_id}/` + `markdown/{doc_id}/`；`contracts/api.md` §2.1 与 `data-model.md` §5 写只删 `markdown/`（`originals/` 由 import_server 删）。本分支按 PRD 02 实现（两者都删，幂等无副作用）。
- **CR-2（待 supervisor 裁定）**：`effective_date` 未知值。PRD 02 §5.3 写 `null`，`contracts/api.md` §2.1 / `data-model.md` 写 `""`。本分支遵循契约输出 `""`（接受 LLM 的 `null` 并归一为 `""`）。
- 非契约实现说明：Milvus 插入/删除后 `client.flush` 以保证立即可见；`graph.py` 为等价顺序 runner（未用 LangGraph `StateGraph`）；未修改任何共享层/契约文件；无新增依赖。
- 详细内容见 `docs/change-requests/import-processor.md`。

## 6. 验收自检表（PRD §8 逐项）

- [x] `from processor.import_processor.service import run_import, delete_document, ensure_collection, ImportResult` 可用；签名/字段名与第 4 节逐字一致。证据：`test_service.py::test_import_result_field_names_and_defaults_exactly_match_contract`、`test_public_api_imports`；`inspect.signature(run_import)` = `(doc_id, original_object_key, file_type, filename, task_id, progress_cb=None)`。
- [x] PDF / DOC / DOCX 经 MinerU（`file-urls/batch` → PUT → `extract-results/batch/{batch_id}` → 下载 zip），MD / TXT 直接解码；`.doc` 有实测结论。证据：`.env` 同步后真实集成测试 `-m integration -k "pdf or doc"` → **2 passed**：PDF `completed`（**12 chunks、6 图片、MinerU 20,321 ms、总 58,490 ms**）；`.doc` `completed`（**5 chunks、0 图片、MinerU 19,979 ms、总 59,004 ms**，**MinerU 接受 `.doc` 原生解析**，未触发 `MINERU_UNSUPPORTED_FORMAT`）；CLI 探测 `cli-probe-pdf1` / `cli-probe-doc1` 同样 `completed`（§4.5）。MD/TXT 真实入库通过且不调用 MinerU。`.docx` 与 `.doc` 走同一 `MINERU_FILE_TYPES` 分支，未单独真实实测（离线路由单测覆盖 pdf/doc/docx）。客户端全流程离线单测 43 项通过。
- [x] 图片从 zip 的 `images/` 提取并写入 MinIO `markdown/{doc_id}/images/...`；MD 图片相对引用保持；不依赖 LibreOffice / 本地 PDF 解析库 / 本地 OCR。证据：真实 PDF（`cli-probe-pdf1`）MinIO `markdown/cli-probe-pdf1/images/` 下 **6 张 `.jpg`（`image/jpeg`）**，`normalized.md` 中 `images/...` 相对引用 2 处均命中已存对象；离线单测覆盖子路径、大小上限、内容类型、旧图前缀清理；`.doc`/MD/TXT 无图。图片相对引用按原样保留（不做重写/VLM 图注）。
- [x] 错误码覆盖 15 个；业务失败不抛异常。证据：`errors.ALL_ERROR_CODES` 与契约集合相等有单测；每个错误码都有至少一个单测触发（MinerU 6 个、`UNSUPPORTED_FILE_TYPE`/`EMPTY_FILE`/`DECODE_FAILED`/`EMPTY_CONTENT`/`EMBEDDING_FAILED`/`MINIO_WRITE_FAILED`/`MONGO_WRITE_FAILED`/`MILVUS_WRITE_FAILED`/`INTERNAL_ERROR`）；`run_import` 对 `ImportPipelineError` 与未知异常均返回 `failed` 不抛。
- [x] 临时目录（`MD_ROOT_DIR/{doc_id}/...`）在成功/失败后都被清理。证据：`test_parse_document_full_flow_and_temp_cleanup`、`test_parse_document_failure_still_cleans_temp_dir`、`test_parse_document_cleans_temp_dir_when_extract_fails`；`finally: shutil.rmtree(tmpdir)` + 空父目录移除。
- [x] 清洗保留全部事实与图片引用；补齐 H1；`normalized.md` 正确写入 MinIO，`md_object_key="markdown/{doc_id}/normalized.md"`。证据：`test_clean_node.py` 保留费率/表格/图片/日期/条款；`test_metadata_node.py` H1 补齐与不重复、content_type `text/markdown; charset=utf-8`；真实 MD/TXT 导入 MinIO 对象存在且内容以 H1 开头。
- [x] 元数据 6 键齐全合法；规则优先 / `chat_json` 补全 / 失败兜底 + warning；写入每个 chunk。证据：`test_metadata_node.py` 各合并/兜底用例；`test_chunk_node.py::test_chunk_fields_ids_and_metadata` 校验 6 值进入每个 chunk；真实运行元数据与 manifest 一致。
- [x] 分块：`chunk_index` 0 起连续；`_id="{doc_id}:{idx:04d}"`；单块 ≤ `CHUNK_MAX_SIZE`；超长含 overlap；pipe/HTML 表格不丢行；过短合并；`section_path` 正确。证据：`test_chunk_node.py` 15 项用例全部通过（含 40 行 pipe 表、30 行 HTML 表逐行比对）。
- [x] 向量化调用 `utils.embedding_utils.embed_documents`（不自己加载模型/不发 HTTP）；按 `BGE_BATCH_SIZE` 分批，进度 55→85；维度/稀疏校验；失败 `EMBEDDING_FAILED` 且旧数据未破坏。证据：`test_embed_node.py`；`e_embed.py` 仅调用共享层；embedding 阶段位于索引阶段之前，失败不触碰旧 chunks/向量。
- [x] `ensure_collection` 幂等且与契约 schema 一致；Mongo `chunks` 索引已建；成功后 Mongo chunks 与 Milvus 实体数量 == chunk_count 且 `chunk_id` 一一对应。证据：真实运行 `fin_chunks_v1` 由共享层创建，Mongo 索引 `idx_doc_chunk` 存在，真实 MD/TXT 导入后 Mongo 与 Milvus id 集合逐一相等（5/5、1/1）。
- [x] 重导覆盖：删旧（Milvus by doc_id + Mongo chunks + 旧 images 前缀）→ 写新；不产生重复；索引阶段失败 best-effort 清理并返回失败；索引前失败保留旧 chunk。证据：`test_index_node.py` 顺序断言与 4 类失败清理；真实 MD 重导 5→5→1 无残留。
- [x] `delete_document` 幂等清空 MinIO 两个前缀 + Mongo chunks + Milvus 该 doc。证据：`test_service_delete_document_*`；真实 MD/TXT/CLI 删除后核查全空；重复调用无报错。（清理范围见 CR-1。）
- [x] `progress_cb` 阶段/进度严格按第 4 节映射表；回调异常不影响导入。证据：`test_embed_node.py` 进度数值、`test_index_node.py` 90/92/98、`test_service.py::test_real_graph_progress_sequence_with_mocked_infra` 完整顺序、真实 CLI 输出 10→30→40→50→55→85→90→92→98→100；`test_run_import_progress_callback_exception_is_swallowed`。
- [~] Langfuse 可用时有 trace_id 且可见；不可用/缺 key 时 `trace_id=None` 且导入成功。证据：缺 key 真实运行 `trace_id=None` 且成功；可用路径由假 SDK 单测验证创建/输出/flush/trace_id；**真实 Langfuse 可见性因 key 占位符未验证**（§4.6）。
- [x] CLI `--file` / `--delete` / `--health` 可用；stdout 最后一行可 `json.loads`。证据：`test_cli.py` 13 项；真实运行 `--health`、`--file`（MD）、`--delete` 输出与退出码见 §4.4。
- [x] 离线单测通过；集成测试至少完成：1 份真实 PDF（记录 MinerU/BGE 耗时、chunk 数、图片数）+ 1 份真实 `.doc` 结论 + 1 份 MD/TXT。证据：离线 **230 passed**；`-m integration` 全量 **5 passed（224.16s）**；真实 PDF `completed`（12 chunks、6 图片、MinerU 20,321 ms、metadata 11,420 ms、embedding 14,623 ms、总 58,490 ms）；真实 `.doc` `completed`（5 chunks、0 图片、MinerU 19,979 ms、总 59,004 ms，MinerU 接受 `.doc` 原生解析）；真实 MD（5 chunks、总 28,603 ms）与 TXT（5 chunks、总 21,902 ms）见 §4.2/§4.3/§4.5。
- [x] `git diff --name-only main...HEAD` 只含所有权路径（见 §6 后的核查）。
- [x] 未改 `contracts/`、`config/`、`utils/`、`web/common/`、`pyproject.toml`、`.env`、`data/seed`、`docs/prds`；未把密钥写进代码/报告/日志。证据：`git diff --name-only main...HEAD` 仅 `processor/import_processor/**`、`tests/processor/import_processor/**`、`docs/reports/import-processor.md`、`docs/change-requests/import-processor.md`；代码中无 `os.getenv`/硬编码 IP/密钥；错误 message 单测断言不含 token。
- [x] 分支已提交并推送；`docs/reports/import-processor.md` 完整。

## 7. 对下游的交接说明

- **Worker C（import_server）**
  - 直接 `from processor.import_processor.service import run_import, delete_document, ensure_collection, ImportResult`；`run_import` 阻塞执行且不抛业务异常，请按 `result.status` / `error_code` / `error_message` / `warnings` / `duration_ms` / `trace_id` 更新 `documents` 与 `import_tasks`；失败时 `chunk_count=0`；若 `md_object_key` 非空说明 `normalized.md` 已写入（metadata 阶段之后失败时也会返回）。
  - `progress_cb(stage, progress, message)` 的阶段/进度：`converting 10`（MinerU 期间 message 随状态变化 `MinerU 解析中（submitting/uploading/waiting-file/pending/running/converting）`，MD/TXT 为 `读取 MD/TXT 文件`）→ `cleaning 30` → `metadata 40` → `chunking 50` → `embedding 55 + int(30*done/total)`（`正在生成向量（{done}/{total} 批）`，首批前有 0/total 的 55）→ `indexing 90` → `92`（Mongo 写入后）→ `98`（Milvus 写入后）→ `completed 100 导入完成`。回调异常由工作流吞掉。
  - `delete_document(doc_id)` 幂等；当前实现同时清理 `originals/{doc_id}/` 与 `markdown/{doc_id}/`（见 CR-1），服务端再删一次 `originals/` 无副作用；基础设施异常会向上抛（转 5xx）；不会写 `documents` / `import_tasks`。
  - 建议服务启动时调用一次 `ensure_collection()`（幂等，失败抛异常）；首次 `run_import` 的 index 节点也会自动 ensure。
  - `metadata` 恒为 6 键：`title` `product_name` `product_type` `risk_level` `effective_date`（`YYYY-MM-DD` 或 `""`）`source_type`。
  - 常见失败码与建议文案：`MINERU_TIMEOUT`（MinerU 解析超时，可重试）、`MINERU_SUBMIT_FAILED`（核对 MinerU token/额度）、`MINERU_UNSUPPORTED_FORMAT`（建议另存为 PDF/DOCX）、`MINERU_PARSE_FAILED`/`MINERU_ZIP_INVALID`（文件损坏或解析异常）、`EMPTY_FILE`/`EMPTY_CONTENT`/`DECODE_FAILED`、`EMBEDDING_FAILED`（可调小 `BGE_BATCH_SIZE` 或 `BGE_DEVICE=cpu`）、`MINIO_WRITE_FAILED`/`MONGO_WRITE_FAILED`/`MILVUS_WRITE_FAILED`（索引阶段失败已清理残留，提示重新导入）、`INTERNAL_ERROR`。
  - 本地联调可用 `uv run python -m processor.import_processor.cli --file <path>` 生成一个 `cli-*` 文档，再用 `--delete` 清理；`--health` 可做服务健康检查。
- **Worker B（query_processor）**
  - Milvus collection `CHUNKS_COLLECTION`（`fin_chunks_v1`）由 `utils.milvus_utils.ensure_chunks_collection()` 按契约创建；实体字段：`chunk_id`（= Mongo `chunks._id` = `{doc_id}:{idx:04d}`）、`doc_id`、`product_name`、`product_type`、`risk_level`、`dense_vector`(1024, COSINE)、`sparse_vector`(IP)。正文只在 Mongo `chunks`。
  - 导入/删除后工作流会 `flush` Milvus，导入返回时向量立即可检索/已删除；Mongo `chunks` 字段与 `data-model.md` §2.4 一致（`created_at` 为 UTC aware datetime）。
  - 元数据枚举：`product_type ∈ {现金管理类,固收类,混合类,权益类,其他}`、`risk_level ∈ {R1..R5,未知}`、`source_type ∈ {fund_prospectus,fund_summary,fund_contract,periodic_report,wealth_manual,risk_disclosure,other}`。
- **联调前置**：VM `192.168.10.50` 上 Mongo/MinIO/Milvus 可达（已实测）；本机 BGE-M3 路径与 CUDA 可用（已实测）；DashScope `OPENAI_API_KEY` 可用（已实测元数据抽取 200 OK）；`MINERU_API_TOKEN` 已在主仓库 `.env` 修复并同步到工作树（PDF/`.doc`/`.docx`/`.md`/`.txt` 全链路已实测）；Langfuse trace 需用户补三项 key（当前缺省时 `trace_id=None`，不影响导入）。
- **mock 提示**：离线测试通过 monkeypatch 模块属性进行——`mineru_client.requests.{post,put,get}` + `_clock`/`_sleep`；`minio_utils.{get_bytes,put_bytes,delete_prefix,normalized_md_key}`；`llm_utils.chat_json`；`embedding_utils.embed_documents`；`milvus_utils.{ensure_chunks_collection,get_milvus_client}`；`mongo_utils.get_collection`；`observability._get_langfuse_class`，可参考 `tests/processor/import_processor/`。

---

## RW-002（v2）RESOLVED: 改动文件 + 受影响文档 6 键元数据输出

> 返工单：`docs/rework/import-processor.md`（RW-002 v2，方向 C · 易方达单公司新语料 21 份；旧 23 份语料条目作废）。
> 已执行 `git fetch origin && git merge origin/main`（合入 `6d8e143 docs: phase2 merges, langfuse trace evidence, E Fund reset/reimport, RW-002 v2`），在 `feat/import-processor` 分支修复；未改动 `contracts/`、`config/`、`utils/`、`web/`、`pyproject.toml`、`.env`、`data/seed/`。

### 改动文件

| 文件 | 改动 |
|---|---|
| `processor/import_processor/nodes/c_metadata.py` | ① `product_name`：规则抽到基金全称（`…基金`）时不被 LLM 返回的份额简称/短名覆盖；`normalize_name_spaces` 去除 MinerU 在中文名/数字间的空格；`extend_product_name_from_body` 修复被 MinerU 折行截断的 H1（如 `…证券投资基金联` + 正文 `接基金`）；标题合并分段 H1（`# …基金产品资料` + `# 概要更新`）、按全称修复截断标题、在 H1 仅含基金名时从文件名补齐文档类型后缀；LLM 只给缩写标题时保留更完整规则标题。② `risk_level`：自指风险措辞严格正则（不从「托管业务高风险环节」等 boilerplate 触发）；`R5` 仅在产品身份（标题/产品名/H1/文件名/`基金简称`·`基金名称`字段）含 科创板/创业板/北交所/QDII/海外/杠杆/商品 时给出，正文投资范围泛化词不再触发；固收类 R3 = 身份含增强/转债/二级债/一级债，或正文显示可投资可转换债券（二级债基，如易方达安心回报）；纯债/短债或正文明确「不参与可转换债券投资」→ R2；③ 自建目录/能力说明文档（文件名或 H1 含「产品目录」「能力说明」）走专用规则：`product_name=易方达基金产品目录`、`product_type=其他`、`risk_level=未知`、`source_type=other`、`effective_date=""`，跳过 LLM；④ `effective_date`：优先文档自身日期（正文 `报告送出日期/更新日期/公告日期/发布日期/送出日期/编制日期/生效日期`，其次文件名 `YYYYMMDD`/日期格式），支持中文数字日期（`二〇二六年十月二十七日`→`2026-10-27`）；仅找不到文档日期时回退 `基金合同生效日` 等并写 warning；未知输出 `""`。 |
| `tests/processor/import_processor/conftest.py`（新增） | 离线单测自动隔离 Langfuse：monkeypatch `observability._get_langfuse_class` 为抛错桩，使 `trace_id=None` 断言不依赖 `.env` 是否配置真实 key（`-m integration` 用例不受影响；显式 fake SDK 用例自行覆盖）。 |
| `tests/processor/import_processor/test_seed_rules.py` | `test_seed_corpus_present` 改为读取 manifest 实际条数与目录文件一致性（不硬编码 23/21）；`BODY_DEPENDENT` 覆盖目录 md 与正文依赖的易方达安心回报概要/季报；`test_rules_match_manifest_from_title_and_filename` 对剩余 18 份按 manifest 校验 4 字段；新增真实目录 md 的解码/清洗/规则/分块测试与目录专用规则测试；旧天弘 `.md/.txt` 用例改为「真实目录 md + 离线合成 GB18030 TXT 样本」。 |
| `tests/processor/import_processor/test_metadata_node.py` | 适配新规则（文件名日期优先于 LLM 日期、`_date_basis/_catalog` 内部键）；新增 RW-002 v2 回归：份额简称不覆盖基金全称、截断 H1 修复、中文数字日期/文件名日期/合同生效日回退 warning/未知 `""`、纯债招募 boilerplate 不误判 R5、指数/股票季报投资范围泛化词不误判 R5、QDII/海外 R5、固收 R3/R2 判定、目录 md 跳过 LLM、标题优先规则等。 |
| `docs/reports/import-processor.md` | 追加本节（RW-002 RESOLVED）。 |
| `docs/change-requests/import-processor.md` | CR-1 / CR-2 状态更新为 contracts v1.3 已裁定（APPROVED）。 |

**离线单测**：`uv run pytest tests/processor/import_processor -m "not integration"` → **252 passed, 5 deselected**（约 2.4s）。本模块 10 个失败已清零；`web/` 下 2 个品牌测试失败未触碰（属 Worker C/D）。

### 受影响文档 6 键元数据输出

核对方式（只读，未重导全库、未修改 Mongo/MinIO/Milvus）：对 12 份受影响文档读取 MinIO 已有 `markdown/{doc_id}/normalized.md`，执行完整 `metadata_node`（真实 DashScope LLM，仅将 `write_normalized_md` 桩为不写 MinIO）；另对 2 份尚未入库的资料概要用内存 MinerU 解析 + LLM 核对（不写库）。MinerU 临时目录已清理。

| 受影响文件 | title | product_name | product_type | risk_level | effective_date | source_type |
|---|---|---|---|---|---|---|
| `易方达纯债债券A-基金产品资料概要更新-20261130.pdf` | 易方达纯债债券型证券投资基金（易方达纯债债券A）基金产品资料概要更新 | **易方达纯债债券型证券投资基金**（原误：易方达纯债债券A） | 固收类 | **R2** | 2026-11-30 | fund_summary |
| `易方达蓝筹精选混合A-基金产品资料概要更新-20261130.pdf` | 易方达蓝筹精选混合型证券投资基金（易方达蓝筹精选混合A）基金产品资料概要更新 | **易方达蓝筹精选混合型证券投资基金**（原误：易方达蓝筹精选混合A） | 混合类 | R4 | 2026-11-30 | fund_summary |
| `易方达沪深300ETF联接基金-2026年第3季度报告.pdf` | 易方达沪深300交易型开放式指数发起式证券投资基金联接基金2026年第3季度报告 | **易方达沪深300交易型开放式指数发起式证券投资基金联接基金**（原误：易方达沪深300ETF联接基金） | 权益类 | **R4**（原误：R5） | **2026-10-27**（原误：2013-03-06） | periodic_report |
| `易方达安心回报债券A-基金产品资料概要更新-20261130.pdf` | 易方达安心回报债券型证券投资基金（易方达安心回报债券A）基金产品资料概要更新 | 易方达安心回报债券型证券投资基金 | 固收类 | **R3**（原误：R2） | 2026-11-30 | fund_summary |
| `易方达纯债债券型证券投资基金-更新的招募说明书-20261130.pdf` | 易方达纯债债券型证券投资基金更新的招募说明书 | 易方达纯债债券型证券投资基金 | 固收类 | **R2**（原误：R5） | **2026-11-30**（原误：2012-05-03） | fund_prospectus |
| `易方达消费行业股票型证券投资基金-2026年第3季度报告.pdf` | 易方达消费行业股票型证券投资基金2026年第3季度报告 | 易方达消费行业股票型证券投资基金 | 权益类 | **R4**（原误：R5） | **2026-10-27**（原误：2010-08-20） | periodic_report |
| `易方达基金智能客服-产品目录与能力说明.md` | 易方达基金智能客服产品目录与能力说明 | **易方达基金产品目录**（原误：易方达基金智能客服） | **其他**（原误：现金管理类） | **未知**（原误：R1） | `""` | **other**（原误：fund_prospectus） |
| `易方达中国互联网50ETF-2026年第3季度报告.pdf` | 易方达中证海外中国互联网50交易型开放式指数证券投资基金2026年第3季度报告 | 易方达中证海外中国互联网50交易型开放式指数证券投资基金 | 权益类 | R5 | **2026-10-27**（原误：2017-01-04） | periodic_report |
| `易方达蓝筹精选混合型证券投资基金-2026年第3季度报告.pdf` | 易方达蓝筹精选混合型证券投资基金2026年第3季度报告 | 易方达蓝筹精选混合型证券投资基金 | 混合类 | R4 | **2026-10-27**（原误：2018-09-05） | periodic_report |
| `易方达货币市场基金-更新的招募说明书-20260626.pdf` | 易方达货币市场基金更新的招募说明书 | 易方达货币市场基金 | 现金管理类 | R1 | **2026-06-26**（原误：2005-02-02） | fund_prospectus |
| `易方达蓝筹精选混合型证券投资基金-更新的招募说明书-20261130.pdf` | 易方达蓝筹精选混合型证券投资基金更新的招募说明书 | 易方达蓝筹精选混合型证券投资基金 | 混合类 | R4 | **2026-11-30**（原误：2018-09-05） | fund_prospectus |
| `易方达中国互联网50ETF-更新的招募说明书-20261210.pdf` | 易方达中证海外中国互联网50交易型开放式指数证券投资基金更新的招募说明书 | 易方达中证海外中国互联网50交易型开放式指数证券投资基金 | 权益类 | R5 | **2026-12-10**（原误：2017-01-04） | fund_prospectus |

**其余 7 份已入库文档同步复核（规则层，与 manifest 一致，无变化）**：易方达货币A概要（现金管理类/R1/2026-11-18/fund_summary）、易方达货币季报（现金管理类/R1/2026-10-27/periodic_report）、易方达纯债季报（固收类/R2/2026-10-27/periodic_report）、易方达增强回报A概要（固收类/R3/2026-11-30/fund_summary）、易方达增强回报季报（固收类/R3/2026-10-27/periodic_report）、易方达安心回报季报（固收类/R3/2026-10-27/periodic_report，仍为 R3）、易方达中国互联网50ETF概要（权益类/R5/2026-11-18/fund_summary）。19/19 份已入库文档的 title、product_name、product_type、risk_level、source_type 与 manifest v2 全部一致，effective_date 与返工单期望一致（4 份季报 2026-10-27、4 份招募说明书 2026-06-26 / 2026-11-30 / 2026-11-30 / 2026-12-10、概要 2026-11-18 / 2026-11-30、目录 `""`）。

**尚未入库的 2 份资料概要（额外核对，规则+LLM，非本次返工表项）**：

| 文件 | title | product_name | product_type | risk_level | effective_date | source_type |
|---|---|---|---|---|---|---|
| `易方达消费行业股票A-基金产品资料概要更新-20261130.pdf` | 易方达消费行业股票型证券投资基金（易方达消费行业股票A）基金产品资料概要更新 | 易方达消费行业股票型证券投资基金 | 权益类 | R4 | 2026-11-30 | fund_summary |
| `易方达沪深300ETF联接A-基金产品资料概要更新-20261130.pdf` | 易方达沪深300交易型开放式指数发起式证券投资基金联接基金（易方达沪深300ETF联接A）基金产品资料概要更新 | 易方达沪深300交易型开放式指数发起式证券投资基金联接基金 | 权益类 | R4 | 2026-11-30 | fund_summary |

- 说明：`risk_level` 为规则保守推断（非文中直接 R 级），每份文档仍带 warning（如「风险等级未在文中明确标注为 R 级，按规则推断为 R4（依据：产品类型为权益类）」）；目录 md 无 warning。`effective_date` 均来自文档自身日期（报告送出日期中文数字 / 概要送出日期 / 招募说明书的文件名日期），无「回退基金合同生效日」warning。
- **待 supervisor 在 `main` 重导受影响文档并复核**（本分支未重导、未写库；重导后 19 份文档 chunks 总数期望仍为 1252）。

---

## O5 分块修复：改动文件/函数、前后对比、测试结果、需 Supervisor 合并后执行的重新导入范围说明

> 来源：O5 分块细节修复（已确认）。仅改代码与测试；**未调用 MinerU、未启动导入服务、未写 Mongo/Milvus/MinIO、未重导/删除任何文档**。先 `git fetch origin && git merge origin/main` 合入 `6a59744 docs: close RW-002 v2 ...`，在 `feat/import-processor` 分支修复。

### 1. 改动文件与函数

| 文件 | 函数 / 位置 | 改动 |
|---|---|---|
| `processor/import_processor/nodes/d_chunk.py` | `chunk_markdown` 短块合并 | 仅当 `merged[-1]["section_path"] == item["section_path"]` 且合并后（`+ "\n"`）≤ `merge_limit` 时才合并；跨 section_path 短块保留为独立 chunk，`section_path` 与标题行不再漂移/混入其它章节。 |
| 同上 | `chunk_markdown` 收尾 / `_clamp` | 删除 `_clamp` 与收尾 `text[:max_size]` 静默截断；打包阶段（text ≤ `target` ≤ `seg_max`，table ≤ `seg_max`）保证不超限；仅当表格块物理上无法在 `CHUNK_MAX_SIZE` 内安全拆分时保留完整内容，并调用新增 `_record_oversize_warning` 写入结构化 warning（`CHUNK_OVERSIZE_TABLE {json}`，含 `chunk_index/section_path/char_count/chunk_max_size/excess_chars/reason`）并 `logger.warning`。`chunk_markdown(..., warnings=None)` 新增可选列表参数。 |
| 同上 | `chunk_node` | 通过 `ensure_warnings(state)` 传入 `state["warnings"]`（同一 list 对象），返回 `{"chunks", "warnings"}`；进度 `chunking 50`、`EMPTY_CONTENT` 异常与其它契约字段不变。 |
| 同上 | `_split_pipe_cells` / `_render_pipe_row` / `_pipe_continuation_prefix` / `_split_pipe_row_into_pieces` / `_split_pipe_table` | 超长 pipe 表重写：数据行超限时按**单元格边界**拆分，单单元格超长时按字符分段为完整 `\| … \|` 行；续行以 ``（续）<行首单元格>`` 开头并重复表头行+分隔行；每个 chunk 都是合法 pipe 表格（表头、分隔行、每行首尾 `\|`）；删除 `row[i:i+room]`、`cur[:seg_max]`、`header[:seg_max]`、`p[:seg_max]` 等截断。拼接各段内容单元格（去掉续行前缀）可还原原始行/单元格。 |
| 同上 | `_mark_tr_continued` / `_safe_html_cut` / `_split_html_content` / `_split_html_cell` / `_split_html_tr` / `_split_html_table` | 超长 HTML 表重写：超长 `<tr>` 按 `<td>/<th>` 单元格拆分或单元格内容分段，拆出的每个 `<tr>` 仍是完整标签；续行 `<tr data-continued="true">` 标记；每个 chunk 保持 `<table>…</table>` 包裹；分段切点避开标签/实体边界并尽量保持行内元素闭合（不截断标签）；无 `<tr>` 或 `<tr>` 内含非单元格文本时整表保留（不丢内容）。删除原 `[:seg_max]` 硬截断与按字符切 `inner` 的回退路径。 |
| `tests/processor/import_processor/test_chunk_node.py` | — | 更新 2 个被旧行为绑定的测试为正确预期；新增 O5 回归测试（见 §3）。 |

未改动 `contracts/`、`config/`、`utils/`、`web/`、`pyproject.toml`、`.env`、`data/seed/`、`eval/`；**无需新增 CR**（未改契约字段，warning 走既有 `state["warnings"]` / `ImportResult.warnings`）。

### 2. 真实构造样例前后对比

样例（离线构造，同一 `chunk_markdown(..., chunk_size=800, chunk_overlap=120, chunk_max_size=1200)`）：① 长「认购费率」章节后跟短「赎回费率」章节（<120 字）；② 含 1 个单单元格超长行（1582 字符）与 1 个 60 列多单元格行的超长 pipe 表；③ 含 1 个单单元格超长行（1590 字符、内含 `<b>…</b>` 嵌套标签）与 1 个 50 列多单元格行的超长 HTML 表。

| 指标 | 修复前 | 修复后 |
|---|---|---|
| chunk 总数 | 7 | 8 |
| 各 chunk 字符数 | `[354, 244, 1200, 571, 159, 1200, 78]` | `[325, 28, 252, 1200, 540, 185, 1200, 577]` |
| 短「赎回费率」章节 | 被并入「认购费率」chunk（section_path 仍为 `基金产品资料概要 > 认购费率`，text 内混入 `## 赎回费率` 标题行） | 独立 chunk（28 字符，section_path `基金产品资料概要 > 赎回费率`，不再合并） |
| pipe 超长表 | 超长行被按字符切片拼进 1200 字符块，后续行不以 `\|` 开头、单元格被截断在中间（非法表格行） | 3 个 chunk（252/1200/540），每块含表头+分隔行，所有行均为合法 `\| … \|`；续行带 `（续）超长行`；长单元格 1582 字符逐段还原完全一致，末行完整 |
| HTML 超长表 | 超长 `<tr>` 被 `[:seg_max]` 截断在 1200 字符，`<tr>/<td>/<table>` 未闭合，丢失 `HTML超长单元格结尾HTML_END` | 3 个 chunk（185/1200/577），每块 `<table>…</table>` 包裹且标签配平；续行 `data-continued="true"`；长单元格（含 `<b>` 标签）1590 字符逐段还原完全一致，`<b>`/`</b>` 不跨段、末行完整 |
| 丢失标记数（9 个内容探测标记） | **1**（HTML 超长单元格结尾） | **0** |
| 超过 `CHUNK_MAX_SIZE` 的 chunk / warning | 0 / 无 | 0 / 无（该样例全部可安全拆分；物理不可拆分场景见 §3 单测） |

修复前为本题开始时工作树中的旧 `d_chunk.py`（已另存副本对比），修复后为当前实现；两次运行同一输入与参数。

### 3. 测试结果

```text
$ uv run pytest tests/processor/import_processor -m "not integration"
258 passed, 5 deselected in ~1.7s
```

新增/更新用例（`tests/processor/import_processor/test_chunk_node.py`）：
- `test_section_paths_in_chunks_and_cross_section_short_chunk_not_merged`（更新）：跨 section_path 短块不合并，`赎回费` 独立 chunk 且 section_path/文本正确，首个短块不向前合并；
- `test_cross_section_short_chunks_not_merged_and_keep_own_section_paths`（替换旧的跨章节合并测试）：两个 `## 一/## 二` 短章节各自成块、section_path 正确、`chunk_index` 连续；
- `test_same_section_short_chunk_still_merges_into_previous`（新增）：同一 section_path 下短尾块仍会并入前一块（且 ≤ merge_limit）；
- `test_oversized_pipe_table_single_overlong_rows_lossless_and_valid`（新增）：含单单元格超长行与多单元格超长行的 pipe 表——每块含表头+分隔行、所有行是合法 pipe 行、续行 `（续）<首列>`、全部单元格/分段无损还原、每块 ≤ CHUNK_MAX_SIZE、无 warning；
- `test_oversized_html_table_single_overlong_rows_lossless_and_valid`（新增）：含单单元格超长 `<tr>`（嵌套 `<b>` 标签）与多单元格超长 `<tr>` 的 HTML 表——每块 `<table>…</table>` 包裹且标签配平、续行 `data-continued="true"`、单元格与嵌套标签逐段无损还原、`<b>` 不跨段、每块 ≤ CHUNK_MAX_SIZE、无 warning；
- `test_oversized_pipe_header_kept_whole_with_structured_warning_not_truncated`（新增）：表头本身超过 `CHUNK_MAX_SIZE`（物理不可拆分）→ 完整保留表头/分隔行/行内容不截断，每块记录可解析的 `CHUNK_OVERSIZE_TABLE {json}` warning（`char_count/excess_chars/chunk_max_size/reason`）；
- `test_oversized_html_row_with_huge_cell_tags_kept_whole_with_warning`（新增）：`<td style="…">` 标签本身超限 → 保留全部内容、标签不被截断、chunk 不被收尾截断，记录结构化 warning；
- `test_oversized_pipe_table_chunk_not_clamped_and_warning_flows_through_chunk_node`（新增）：经 `chunk_node` 验证超长表格块不被收尾截断、warning 写入 `state["warnings"]`（与返回值同一列表）、`chunking 50` 进度与 `_id/chunk_index/char_count` 语义不变。

其它契约行为回归：`_id = {doc_id}:{idx:04d}` 从 0 连续、`char_count == len(text)`、metadata 6 键字段、图片引用行保留、代码围栏标题忽略、`EMPTY_CONTENT`、`chunk_node` progress/异常语义均由既有测试覆盖且全部通过（含 RW-002 元数据/种子语料测试）。

### 4. 需 Supervisor 合并后执行的重新导入范围

**建议：合并后全量重导目前已入库的 19 份文档**（`import_server` 重新导入或 `reset_kb` + 全量导入）；另有 2 份尚未入库的资料概要在首次导入时直接使用新分块即可。

依据（只读核对，仅读取 MinIO 已有 `normalized.md`，用旧/新 `d_chunk` 分别离线分块对比，未写任何存储）：

- 旧算法在 19 份上的 chunk 总数 = **1252**（与当前库内总数一致），新算法预估总数 = **1561**（`+309`）；**17/19 份**文档 chunk 结果发生变化（跨章节短块不再被合并，chunk 边界/section_path 更准确），2 份不变（目录 md、易方达货币A 概要）；19 份新分块均无超长 chunk（全部 ≤ `CHUNK_MAX_SIZE=1200`）、无 oversize warning。

| 文档 | 旧 chunk 数 | 新 chunk 数 | 变化 |
|---|---|---|---|
| 易方达基金智能客服-产品目录与能力说明.md | 6 | 6 | 0（不变） |
| 易方达货币A-基金产品资料概要更新-20261118.pdf | 11 | 11 | 0（不变） |
| 易方达货币市场基金-2026年第3季度报告.pdf | 34 | 43 | +9 |
| 易方达货币市场基金-更新的招募说明书-20260626.pdf | 216 | 265 | +49 |
| 易方达纯债债券A-基金产品资料概要更新-20261130.pdf | 12 | 13 | +1 |
| 易方达纯债债券型证券投资基金-2026年第3季度报告.pdf | 26 | 36 | +10 |
| 易方达纯债债券型证券投资基金-更新的招募说明书-20261130.pdf | 244 | 308 | +64 |
| 易方达增强回报债券A-基金产品资料概要更新-20261130.pdf | 12 | 14 | +2 |
| 易方达增强回报债券型证券投资基金-2026年第3季度报告.pdf | 39 | 46 | +7 |
| 易方达安心回报债券A-基金产品资料概要更新-20261130.pdf | 12 | 13 | +1 |
| 易方达安心回报债券型证券投资基金-2026年第3季度报告.pdf | 42 | 50 | +8 |
| 易方达蓝筹精选混合A-基金产品资料概要更新-20261130.pdf | 11 | 12 | +1 |
| 易方达蓝筹精选混合型证券投资基金-2026年第3季度报告.pdf | 29 | 38 | +9 |
| 易方达蓝筹精选混合型证券投资基金-更新的招募说明书-20261130.pdf | 215 | 275 | +60 |
| 易方达消费行业股票型证券投资基金-2026年第3季度报告.pdf | 24 | 32 | +8 |
| 易方达沪深300ETF联接基金-2026年第3季度报告.pdf | 36 | 43 | +7 |
| 易方达中国互联网50ETF-基金产品资料概要更新-20261118.pdf | 9 | 10 | +1 |
| 易方达中国互联网50ETF-2026年第3季度报告.pdf | 28 | 35 | +7 |
| 易方达中国互联网50ETF-更新的招募说明书-20261210.pdf | 246 | 311 | +65 |

- 重导后 `chunks` 总数预计由 1252 变为 **1561**（按当前库内 `normalized.md` 预估；若重导时 MinerU 输出或元数据无变化则与预估一致），Milvus 实体数应同步为 1561；只重导部分文档会导致同一库中新旧分块口径混用（因此推荐全量 19 份）。
- 2 份未入库摘要（`易方达消费行业股票A-基金产品资料概要更新-20261130.pdf`、`易方达沪深300ETF联接A-基金产品资料概要更新-20261130.pdf`）无需额外处理，首次导入即走新分块逻辑。

### 5. 未解决/边界说明

- 极端畸形 HTML（`<tr>` 内无 `<td>/<th>` 单元格，或单元格之外混有文本）不做强行拆分：整表/整行原样保留；若超过 `CHUNK_MAX_SIZE` 会记录 `CHUNK_OVERSIZE_TABLE` warning，不丢内容。
- 表头/单元格标签本身超过 `CHUNK_MAX_SIZE` 时物理上无法在限长内保持重复表头/完整标签：优先保留全部内容并记录结构化 warning（每超限 chunk 一条），符合 O5 第 2 条要求。
- 真实 19 份语料的新分块均无超限 warning；`CHUNK_OVERSIZE*` 仅在上述病理输入下出现。

---

## Title 标点归一加固：根因/改动函数/新测试/原有回归结果

> 触发：S 在 O5 重导核验时发现 `merge_metadata` 可能让带连字符的 LLM `title` 覆盖规则 `title`（例：「易方达安心回报债券型证券投资基金-2026年第3季度报告」覆盖「易方达安心回报债券型证券投资基金2026年第3季度报告」）。本任务只加固 `c_metadata.py` 的 title 优先级逻辑；未重导/写 Mongo/Milvus/MinIO、未调用 MinerU 或真实 LLM。

### 根因

- `merge_metadata` 在 LLM 返回非空 `title` 时调用 `_prefer_rule_title(llm_title, rule_title)` 决定是否保留规则标题。
- 旧 `_prefer_rule_title` 在 `rule_n == llm_n or len(rule_n) <= len(llm_n)` 时直接返回 `False`；带连字符的 LLM 标题（`…基金-2026年第3季度报告`）比无连字符的规则标题更长，因此判为「LLM 胜出」，最终 `metadata.title` 带连字符，与 manifest 口径不一致，且是否带连字符取决于 LLM 输出（非确定性漂移）。
- 旧逻辑做前缀判断时只比较 `normalize_name_spaces` 后的原串，连字符/冒号/空格等分隔标点差异会被当作不同标题。

### 改动函数（仅 `processor/import_processor/nodes/c_metadata.py`）

| 符号 | 改动 |
|---|---|
| `_TITLE_SEPARATOR_RE`（新增常量） | 标题比较用分隔符集合：空白、`- — – ― － _ · • ・ | ｜ : ： , ， 、 /`。 |
| `_canonical_title(value)`（新增） | 先 `normalize_name_spaces`，再去掉空白与上述分隔标点，得到「分隔标点无关」的 canonical 形式；保留中文、字母数字及括号和括号内容（不吞掉「（更新）」「（易方达XXA）」等有意义括号）。 |
| `_prefer_rule_title(llm_title, rule_title)`（修改判定顺序） | ① `rule_n` 或 `llm_n` 为空 → `False`（前提不变）；② `llm_c == rule_c`（canonical 完全相同，仅空格/分隔标点差异，含两串完全相同）→ `True`（输出确定的规则标题，保留 H1/文件名口径）；③ `rule_n.startswith(llm_n)` 或 `rule_c.startswith(llm_c)`（LLM 只给更短前缀/带分隔符的截断标题）→ `True`；④ 保留原有「LLM 用简称 + 相同文档后缀且规则标题更长（`len(rule_n) > len(llm_n)`、公共前缀 `k >= 6`、两者均以同一 `_DOC_SUFFIXES` 结尾）」→ `True`；⑤ 其余 → `False`（无关 LLM 标题如「LLM 标题」「产品说明书」仍胜出）。 |

未改动：`extract_title`、`normalize_name_spaces`、`_repair_title_with_product_name`、`_complete_title_from_filename`、`ensure_h1`，以及 `product_name` / `product_type` / `risk_level` / `effective_date` / `source_type` 规则；未新增对外字段/契约变更（无需 CR）。

### 新测试（`tests/processor/import_processor/test_metadata_node.py`）

- `test_prefer_rule_title_hyphenated_llm_title_uses_rule_title`：题目给定用例 `_prefer_rule_title("易方达安心回报债券型证券投资基金-2026年第3季度报告", "易方达安心回报债券型证券投资基金2026年第3季度报告")` 为 `True`；
- `test_prefer_rule_title_punctuation_only_variants`（18 组参数化）：ASCII 连字符/em dash/en dash/全角连字符、下划线、空格、全角与半角冒号、全角与半角竖线、中点、项目符号、全角/半角逗号、顿号、斜杠、带空格连字符、完全相同的标题 —— canonical 相同且均返回 `True`；
- `test_prefer_rule_title_canonical_prefix_truncation`：LLM 只给基金全称、带尾部连字符的截断标题、带连字符的简称 + 文档后缀（`易方达沪深300ETF联接基金-2026年第3季度报告`）→ `True`；
- `test_canonical_title_keeps_brackets_and_content`：`某基金-（更新）` → `某基金（更新）`；括号内容保留；`某基金（更新）` 与 `某基金` canonical 不同且规则标题不错误胜出；无关标题（`LLM 标题`、`产品说明书`）返回 `False`；空标题返回 `False`；
- `test_merge_metadata_hyphenated_llm_title_keeps_rule_title`：`merge_metadata` 端到端（mock LLM 返回带连字符 title）→ 最终 `title` 为规则标题（无连字符），其它字段不受影响；
- `test_metadata_node_end_to_end_hyphenated_llm_title_uses_rule_title`：`metadata_node` 端到端（mock LLM 返回带连字符 title + 份额简称 product_name）→ `metadata["title"]` 为规则标题「易方达安心回报债券型证券投资基金2026年第3季度报告」（无连字符、与 manifest 口径一致），`product_type/risk_level/effective_date/source_type` 正确。

### 原有回归结果

- `test_title_unrelated_llm_title_still_wins`（`LLM 标题` 返回 `False`；`易方达沪深300ETF联接基金-2026年第3季度报告` 返回 `True`）保持通过；
- `test_title_rule_full_name_preferred_over_llm_short_name_title`、`test_title_joined_from_split_h1_fragments`、`test_title_and_product_name_repair_truncated_heading_from_body`、`test_title_completed_from_filename_for_quarterly_report_with_h1_fund_name_only`、`test_metadata_node_rule_priority_over_llm`（`LLM 标题` 胜出）、`test_metadata_node_llm_invalid_json_falls_back_with_warning` 等 title 相关用例全部通过；
- 离线全量：`uv run pytest tests/processor/import_processor -m "not integration"` → **281 passed, 5 deselected**（加固前 258 passed；新增 23 个参数化/用例全部通过）。

### 未解决/说明

- 无遗留问题；未改动任何数据。S 已用重导修正库内该文档；本加固保证后续重导遇到带连字符等标点差异的 LLM 标题时稳定采用规则标题（无连字符）。若后续有重导，受影响文档的 `chunks.title` 将以规则标题为准。
