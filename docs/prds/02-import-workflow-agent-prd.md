# 02 · Worker A 任务书：导入工作流（`processor/import_processor`）

> 项目：`finance-rag-cs`（金融产品智能客服 RAG 系统）　｜　角色：**Worker A · 导入工作流开发智能体**
> 文档版本：**v1.2**（2026-12-21）　｜　工作目录：`D:/liboratory/AiSoft/WorkBuddy/space/GitHub/finance-rag-cs`（你的工作树目录由 Orca 创建）
> 你只拥有 `processor/import_processor/**`、`tests/processor/import_processor/**`、`docs/reports/import-processor.md`、`docs/change-requests/import-processor.md`。**不改其他任何路径**，不直接改 `contracts/`、`config/`、`utils/`、`pyproject.toml`、`.env`、`data/seed`、`docs/prds`。

---

## 0. 开工前必读

1. 本文件。
2. 仓库 `main` 上的 `contracts/data-model.md`、`contracts/api.md`、`contracts/ui-spec.md`（supervisor 已冻结 v1.2；字段/错误码/枚举以契约为准，冲突时在 `docs/change-requests/import-processor.md` 提单，不自行改契约）。
3. 共享层源码：`config/settings.py`、`utils/minio_utils.py`、`utils/mongo_utils.py`、`utils/milvus_utils.py`、`utils/embedding_utils.py`、`utils/llm_utils.py`、`utils/logger.py`、`.env.example`。
4. `docs/prds/00-master-prd.md` 第 4–6 章。
5. `docs/reports/supervisor.md` 的 Phase 0 记录（确认 BGE-M3 本机 smoke 通过、MinerU token 可用、依赖已 `uv sync`）。
6. 旧工程 `D:/2_study/ai全能开发/step4/ragproject` 可只读参考（`processor/import_processor/nodes/b_node_pdf_to_md.py` 的 MinerU 调用、`utils/embedding_utils.py`），**不要修改旧工程**。

---

## 1. 你的使命

在 `processor/import_processor/` 交付导入工作流模块（LangGraph 风格 `state.py` + `nodes/` + `prompts/` + `graph.py` + `service.py` + `cli.py`），实现：给定已存入 MinIO 的原始文件，**PDF / DOC / DOCX 走 MinerU 云端 API v4 解析为 Markdown（含图片抽取）**，MD / TXT 直接解码；随后清洗、元数据抽取、结构分块、**本机 BGE-M3** 向量化，写入 MinIO（规范化 MD + 图片）、Mongo `chunks`、Milvus；并对外提供 `run_import` / `delete_document` / `ensure_collection`。

**成功标准**：`web.import_server` 调用 `processor.import_processor.service.run_import` 后页面看到阶段进度、文档变 `completed`，`query_processor` 能检索到你写入的 chunk 与向量；同名重导不产生重复；删除文档能把 MinIO/Mongo/Milvus 清干净；`.doc` 经 MinerU 解析成功；图片落到 MinIO。

---

## 2. 范围与非范围

| 做 | 不做 |
|---|---|
| MinerU API v4 调用（申请上传链接→上传→轮询→下载 zip→安全解压→取 `full.md` + `images/`） | FastAPI / 页面 / 任何 HTTP 服务 |
| MD/TXT 直接解码（utf-8-sig → gb18030） | 登录、鉴权、会话、检索、生成 |
| 清洗、元数据抽取（规则 + `utils.llm_utils.chat_json`） | 写 `documents` / `import_tasks` / `users` / `conversations` / `messages` |
| 结构分块（Markdown 标题栈；保护 pipe 表格与 HTML 表格） | 爬虫/下载公告、本地 OCR、LibreOffice 转换 |
| 调用 `utils.embedding_utils.embed_documents`（本地 BGE-M3） | 修改共享层 `utils/`/`config/`/`pyproject.toml`（缺能力走 CR） |
| 写 MinIO `markdown/{doc_id}/**`、Mongo `chunks`、Milvus | 修改 `originals/{doc_id}/**`（原文由服务端上传，你只读） |
| `delete_document` / `ensure_collection` / CLI / 单测 | 评测脚本（supervisor 负责） |

---

## 3. 所有权、Git 与分支

- 分支：`feat/import-processor`（从 `main` 的 Phase 0 提交切出，由 Orca 工作树创建）。
- 你拥有的路径（只提交这些）：
  ```text
  processor/import_processor/**
  tests/processor/import_processor/**
  docs/reports/import-processor.md
  docs/change-requests/import-processor.md
  ```
- 提交规范：小步提交，信息如 `feat(import_processor): mineru parse node`、`test(import_processor): chunker cases`；提交前 `git status` 自查无越界文件、无 `.env`、无临时文件。
- 依赖与运行：仓库根 `uv sync` 已由 supervisor 完成；你在仓库根用 `uv run python -m processor.import_processor.cli ...` 或 `uv run pytest tests/processor/import_processor -m "not integration"` 运行。**不要改 `pyproject.toml`**；需要新依赖（尽量不需要：`requests`/`httpx`/`pydantic`/`openai` 等已在）在 CR 文件里说明。
- 需要改契约/共享层：在 `docs/change-requests/import-processor.md` 追加 `CR-<n>：现状 / 期望 / 原因 / 影响模块`，提交到你的分支并告知；等 supervisor 在 `main` 处理后再 `git merge main`。
- 返工单：supervisor 写 `docs/rework/import-processor.md`（在 `main`）；你 `git merge main` 后在分支修复，更新自己的 `docs/reports/import-processor.md` 写明 `RW-xxx RESOLVED`，提交并推送。
- 完成后：更新 `docs/reports/import-processor.md`（模板见第 10 节），提交并 push 分支；在 Orca 里开 PR 或等 supervisor 评审合并。

### 建议包结构

```text
processor/import_processor/
├── __init__.py
├── state.py            # ImportState(TypedDict, total=False)：doc_id, task_id, original_object_key, file_type, filename,
│                       #   raw_md, images(dict[str, bytes]), image_count, cleaned_md, metadata, md_object_key,
│                       #   chunks(list[dict]), dense_vectors, sparse_vectors, error_code, error_message, warnings, trace_id
├── errors.py           # 错误码常量 + ImportPipelineError
├── mineru_client.py    # MinerU API v4 封装（submit/upload/poll/download）+ 安全解包取 full.md/images
├── nodes/
│   ├── __init__.py
│   ├── a_parse.py      # converting：MinerU 或 MD/TXT 解码
│   ├── b_clean.py      # cleaning
│   ├── c_metadata.py   # metadata（规则 + chat_json；写 normalized.md）
│   ├── d_chunk.py      # chunking
│   ├── e_embed.py      # embedding（本地 BGE-M3）
│   └── f_index.py      # indexing（MinIO 图片、Mongo chunks、Milvus）
├── prompts/metadata_prompt.py
├── graph.py            # LangGraph StateGraph 顺序链路（或等价 runner，保持节点可单测）
├── service.py          # 对外导出：ImportResult, run_import, delete_document, ensure_collection
└── cli.py              # python -m processor.import_processor.cli
```

---

## 4. 对外硬契约（`contracts/api.md`）

```python
# processor/import_processor/service.py
from dataclasses import dataclass, field
from typing import Callable, Literal

@dataclass
class ImportResult:
    doc_id: str
    status: Literal["completed", "failed"]
    chunk_count: int = 0
    md_object_key: str | None = None
    metadata: dict = field(default_factory=dict)   # title, product_name, product_type, risk_level, effective_date, source_type
    warnings: list[str] = field(default_factory=list)
    error_code: str | None = None
    error_message: str | None = None
    duration_ms: int = 0
    trace_id: str | None = None

def run_import(
    doc_id: str,
    original_object_key: str,
    file_type: str,          # "pdf" | "docx" | "doc" | "md" | "txt"
    filename: str,
    task_id: str,
    progress_cb: Callable[[str, int, str], None] | None = None,
) -> ImportResult: ...

def delete_document(doc_id: str) -> None: ...
def ensure_collection() -> None: ...
```

- `run_import` **阻塞执行**；业务失败不抛异常，返回 `status="failed"` + `error_code/error_message`；最外层兜底 `except Exception` → `INTERNAL_ERROR`（日志保留堆栈，message 不泄露敏感细节），并保证 `duration_ms` 填充。
- `progress_cb(stage, progress, message)`：回调异常必须吞掉记日志；stage 使用阶段枚举；**进度映射必须如下**：

| 阶段 | progress | message 示例 |
|---|---|---|
| `converting` | 10 | `MinerU 解析中（{state}）`（提交/轮询状态变化时更新 message，progress 保持 10）或 `读取 MD/TXT 文件` |
| `cleaning` | 30 | `正在清洗与规范化 Markdown` |
| `metadata` | 40 | `正在抽取文档元数据` |
| `chunking` | 50 | `正在按章节结构分块` |
| `embedding` | 55 → 85 | `正在生成向量（{done}/{total} 批）`（`55 + int(30*done/total)`） |
| `indexing` | 90 → 98 | `正在写入分块存储与向量库`（Mongo 写入后 92，Milvus 写入后 98） |
| 返回前 | 100（`completed`） | `导入完成` |

- 失败时保留最后阶段与进度，返回 `failed`（服务端负责落库 failed）。
- 错误码全集（与 `contracts/api.md` 一致）：
  `UNSUPPORTED_FILE_TYPE` `EMPTY_FILE` `MINERU_SUBMIT_FAILED` `MINERU_UPLOAD_FAILED` `MINERU_PARSE_FAILED` `MINERU_TIMEOUT` `MINERU_UNSUPPORTED_FORMAT` `MINERU_ZIP_INVALID` `DECODE_FAILED` `EMPTY_CONTENT` `EMBEDDING_FAILED` `MILVUS_WRITE_FAILED` `MINIO_WRITE_FAILED` `MONGO_WRITE_FAILED` `INTERNAL_ERROR`
  - 元数据 LLM 抽取失败/解析失败**不是**致命错误：规则兜底 + `warnings`。
  - 读 MinIO 原文失败 → `INTERNAL_ERROR`（message：读取 MinIO 原文失败）；原文空字节 → `EMPTY_FILE`。

---

## 5. 功能需求（逐项验收口径）

### 5.1 解析节点 `a_parse.py`（阶段 `converting`）

读取原文：`utils.minio_utils.get_bytes(MINIO_BUCKET_NAME, original_object_key)`（读失败按上）。

#### A. PDF / DOC / DOCX → MinerU 云端 API v4

> 说明：MinerU 官方 API v4 支持 PDF、Doc、Docx、PPT、图片等（MinerU 4.x 原生支持 DOC/DOCX）；`mineru.net` 文档的批量上传流程为：申请上传链接 → PUT 上传 → 自动提交解析 → 轮询批次结果 → 下载 zip。`.doc` 不再依赖 LibreOffice。**你需要在联调阶段用 1 份真实 `.doc` 实测确认**，若 MinerU 返回不支持则返回 `MINERU_UNSUPPORTED_FORMAT` 并在报告中记录。

流程（封装在 `mineru_client.py`，用 `requests` 或 `httpx`，同步实现；超时/重试可控）：

1. **申请上传链接**
   - `POST {MINERU_BASE_URL.rstrip('/')}/file-urls/batch`
   - Headers：`Authorization: Bearer {MINERU_API_TOKEN}`、`Content-Type: application/json`
   - Body：`{"files": [{"name": filename, "data_id": doc_id}], "model_version": settings.MINERU_MODEL_VERSION}`（默认 `vlm`，与旧工程可用写法一致；`name` 必须带扩展名；`data_id` 用 doc_id）。
   - 超时 30s；网络错误/5xx 重试 1 次（间隔 1s）；检查 HTTP 200 且 `resp.json()["code"] == 0`，取 `data.batch_id` 与 `data.file_urls[0]`；失败 → `MINERU_SUBMIT_FAILED`（message 包含 HTTP 状态或 `code/msg`，**不得包含 token**）。
2. **上传文件**
   - `PUT file_url`，body 为原始字节（文档说明上传时**无须设置 Content-Type 头**，用 `requests.put(url, data=raw_bytes, timeout=120)` 即可）；HTTP 200 视为成功，否则 `MINERU_UPLOAD_FAILED`（重试 1 次仅限网络错误/5xx）。
3. **轮询结果**
   - `GET {MINERU_BASE_URL.rstrip('/')}/extract-results/batch/{batch_id}`，Headers 同上（含 Accept）。
   - 每 `MINERU_POLL_INTERVAL_SECONDS`（默认 3s）轮询一次；总超时 `MINERU_TIMEOUT_SECONDS`（默认 600s）；超时 → `MINERU_TIMEOUT`。
   - 从 `data.extract_result` 列表中找到 `data_id == doc_id` 的项（若只有 1 项且 data_id 缺失则取第 0 项）。读取 `state`：
     - `done` → 取 `full_zip_url`（为空 → `MINERU_ZIP_INVALID`）；
     - `failed` → 取 `err_msg`；若包含「格式」「不支持」「file type」「unsupported」「not support」等关键词 → `MINERU_UNSUPPORTED_FORMAT`，否则 `MINERU_PARSE_FAILED`（message 附 `err_msg`）；
     - `waiting-file` / `pending` / `running` / `converting` → 调 `progress_cb("converting", 10, f"MinerU 解析中（{state}）")` 后继续等待；
     - 其他未知状态 → 继续轮询直到超时。
   - 轮询请求连续网络错误超过 3 次 → `MINERU_PARSE_FAILED`（message：轮询 MinerU 结果失败）；单次失败可容忍并继续。
4. **下载并安全解压 zip**
   - 流式下载 `full_zip_url`（超时 120s；限制压缩包大小 ≤300MB，超出 → `MINERU_ZIP_INVALID`）；失败 → `MINERU_ZIP_INVALID`。
   - 在 `settings.MD_ROOT_DIR / doc_id` 下创建临时目录（`MD_ROOT_DIR` 由 settings 解析为绝对路径并已自动创建；用 `tempfile.mkdtemp(dir=...)`）；**必须在 `finally` 中清理临时目录**。
   - 安全解压：遍历 `zipfile.ZipFile.infolist()`，拒绝绝对路径、包含 `..` 的路径、非常规文件（目录跳过）；逐文件读取到内存或临时目录（总解压大小上限 500MB 防 zip bomb）。
   - 定位 `full.md`：优先根目录的 `full.md`；否则取路径最短的 `*/full.md`；找不到 → `MINERU_ZIP_INVALID`。
   - 取图片：与 `full.md` 同级的 `images/` 目录下所有扩展名 ∈ `{jpg, jpeg, png, webp, gif, bmp}` 的文件（保持相对子路径，统一用 `/` 分隔）；图片总大小 ≤200MB（超出 → `MINERU_ZIP_INVALID` 或截断？规定：超出上限 → `MINERU_ZIP_INVALID`，message 说明图片过大）。
   - 读取 `full.md` 为 UTF-8 文本（`errors="replace"` 兜底）；返回 `raw_md` 与 `images: dict[str, bytes]`（key 为相对 `images/` 的文件名/子路径）。
   - **图片引用重写**：把 `full.md` 中指向 `images/...` 的路径保持为相对路径 `images/{rel}` 不变（后续 MD 与图片分别存到 `markdown/{doc_id}/normalized.md` 与 `markdown/{doc_id}/images/{rel}`，相对关系保持成立）；不做 VLM 图注（不在 v1 范围）。
5. 失败语义：MinerU 任一阶段失败时，尚未触碰 `chunks`/Milvus/图片对象，返回失败即可。

#### B. MD / TXT → 直接解码

- 不调用 MinerU。字节依次尝试 `utf-8-sig`、`gb18030` 解码；都失败 → `DECODE_FAILED`。`raw_md` = 解码文本；`images={}`。

#### C. 其他

- `file_type` 不在 `{pdf, docx, doc, md, txt}` → `UNSUPPORTED_FILE_TYPE`；空字节 → `EMPTY_FILE`。

### 5.2 清洗节点 `b_clean.py`（阶段 `cleaning`）

对 `raw_md` 做**轻量规范化**（MinerU 已完成版面/页眉页脚处理，不要重做 OCR/抽取）：
1. 去 BOM、零宽字符（`\ufeff\u200b` 等可选）；`\r\n`/`\r` → `\n`；去每行行尾空白；Tab → 4 空格（代码块内尽量保持）。
2. 3 个及以上连续空行压成 2 个换行（最多一个空行分隔段落）。
3. 删除纯空白行首尾；**不得删除图片引用行（`![...](images/...)`）、表格行、数字、费率、日期、条款编号、产品名**；不得用 LLM 改写/总结正文。
4. 清洗后非空白字符 < 20 → `EMPTY_CONTENT`。

### 5.3 元数据节点 `c_metadata.py`（阶段 `metadata`）

1. **规则抽取**（可独立单测）：
   - `risk_level`：优先正则匹配 `风险等级` / `风险评级` / `产品风险等级` 附近的 `R[1-5]`（大小写归一为大写；注意银行理财说明书常见 `□R1 低风险 ■R2 较低风险` 勾选式，取被 `■`/`☑`/`√` 标记或明确写出的那一个；若只是列出 R1–R5 选项表则不算命中）。**公告正文没有明确 R 级时（公募基金常见），按保守口径从文本推断**：
     - 明确出现「低风险」→ R1/R2（货币/现金管理→R1，纯债→R2）；
     - 出现「中低风险」→ R2；「中等风险」/「中风险」→ R3；「中高风险」→ R4；「高风险」→ R5；
     - 按产品类型兜底：`货币市场基金`/现金管理 → **R1**；纯债/短债/中长期纯债债券基金 → **R2**；混合一级债/二级债/可转债增强债券基金 → **R3**；偏股混合/灵活配置混合/股票指数基金 → **R4**；科创板/创业板/北交所/杠杆/商品/QDII 等高风险品种或文本明确「高风险」→ **R5**；
     - 仍无法判断 → `未知`。推断依据写进 `warnings`（可选）并在报告里说明；不要凭空给 R5 以外的极端值。
     - 参考种子语料：天弘余额宝 R1、易方达纯债 R2、易方达增强回报 R3、易方达蓝筹/兴全合润/招商白酒 R4、华夏科创50ETF R5、建信/浦银理财 R2。
   - `effective_date`：在「生效」「生效日期」「更新日期」「公告日期」等附近匹配 `YYYY年M月D日` / `YYYY-MM-DD` / `YYYY/MM/DD`，归一 `YYYY-MM-DD`；无法确定 → `null`。
   - `product_type`：优先看标题/文件名/前 6000 字中的「基金类型/产品类型/投资类型」字段，按关键词映射：`货币`/`现金管理` → `现金管理类`；`债券`/`固收`/`纯债`/`短债`/`利率债`/`信用债` → `固收类`；`混合` → `混合类`；`股票`/`权益`/`指数`/`ETF`/`联接` → `权益类`；其余 → `其他`。规则拿不准时用 LLM 结果并校验枚举。
   - `source_type`：标题/文件名/正文关键词：招募说明书 → `fund_prospectus`；产品资料概要/产品概要 → `fund_summary`；基金合同 → `fund_contract`；季度报告/中期报告/年度报告/定期报告 → `periodic_report`；理财产品说明书/产品说明书 → `wealth_manual`；风险揭示书/风险揭示 → `risk_disclosure`；其余 → `other`。
   - `title`：第一个 H1 文本；没有则文件名去扩展名。
   - `product_name`：第一个 H1 或文件名去掉常见后缀（`招募说明书`、`产品资料概要`、`基金合同`、`风险揭示书`、`季度报告`、`年度报告`、`中期报告`、`理财产品说明书`、`产品说明书`、`更新`、`（第X号）` 等）与首尾标点空白；过短（<2 字）回退为文件名去扩展名。
2. **LLM 补全/校正**：调用 `utils.llm_utils.chat_json(system, user, model=settings.LLM_MODEL_LIGHT)`（`utils` 内部走 `OPENAI_API_BASE` + `OPENAI_API_KEY` 的 OpenAI 兼容接口，默认 `qwen3.8-flash`）。Prompt 放入 `prompts/metadata_prompt.py`：输入文件名 + 清洗后 Markdown 前 6000 字；要求只输出 JSON：
   ```json
   {"title":"...","product_name":"...","product_type":"现金管理类|固收类|混合类|权益类|其他","risk_level":"R1|R2|R3|R4|R5|未知","effective_date":"YYYY-MM-DD 或 null","source_type":"fund_prospectus|fund_summary|fund_contract|periodic_report|wealth_manual|risk_disclosure|other"}
   ```
   明确「只从文本/文件名提取，不确定用未知/其他/null，禁止编造」；`risk_level` 例外：文中未直接出现 R 级时，可按 5.3 的保守口径依据产品类型/风险收益特征推断（不得给出与文本矛盾的高风险等级）。
   - 合并策略：规则高置信优先：`risk_level`、`effective_date`、`source_type` 规则命中则用规则；`product_type` 规则非「其他」用规则否则用 LLM；`title`/`product_name` LLM 有效非空则用 LLM 否则规则。枚举外/类型不符视为无效；`effective_date` 校验为合法日期否则 `null`。
   - LLM 调用/解析失败 → 全量规则兜底 + `warnings.append("元数据 LLM 抽取失败，已使用规则兜底: ...")`，**不失败**。
3. **补标题并写 MD**：若清洗后 MD 不以一级标题开头（`^#\s+`，允许前导空行），开头插入 `# {title}\n\n`；写入 MinIO `MINIO_BUCKET_NAME` 的 `markdown/{doc_id}/normalized.md`（用 `utils.minio_utils.put_bytes(..., content_type="text/markdown; charset=utf-8")`）；写失败 → `MINIO_WRITE_FAILED`。`md_object_key = f"markdown/{doc_id}/normalized.md"`。
4. 返回 `metadata` 必须且仅包含 6 键：`title` `product_name` `product_type` `risk_level` `effective_date` `source_type`；后续每个 chunk 都带这 6 个值。

### 5.4 分块节点 `d_chunk.py`（阶段 `chunking`）

参数来自 `settings`：`CHUNK_SIZE=800`、`CHUNK_OVERLAP=120`、`CHUNK_MAX_SIZE=1200`（字符数）。

1. **解析标题**：逐行扫描 Markdown；识别 ATX 标题 `^(#{1,6})\s+(.+?)\s*#*\s*$`（忽略围栏代码块 ``` / ~~~ 内）。维护标题栈，生成章节 `section_path = " > ".join(栈内标题文本)`；没有任何标题的正文 `section_path = "正文"`。
2. **章节切分**：每个章节 = `heading_line` + 其后正文直到下一个标题；无正文的标题章节丢弃（其标题已进入后续章节的 `section_path`）。
3. **生成 chunk**：
   - 每章节 `full = heading_line + "\n" + body`；长度 ≤ `CHUNK_SIZE` → 1 个 chunk。
   - 超长：对 body 按「空行段落 → 单换行 → 句末标点（。！？；!?;）→ 硬切」递归切成段，使每段尽量接近 `CHUNK_SIZE - len(heading_line) - 1`；相邻段保留 `CHUNK_OVERLAP` 字符重叠（尽量从标点/换行后取）；每个 chunk = `heading_line + "\n" + 段`；硬上限 `CHUNK_MAX_SIZE`（超出硬截断）。
   - **表格保护**：
     - Markdown pipe 表格：连续以 `|` 开头的行（中间无空行）视为整体；整表（含标题行）≤ `CHUNK_MAX_SIZE` 且当前段落装不下 → 独立成块（可超 `CHUNK_SIZE` 但 ≤ `CHUNK_MAX_SIZE`）；整表 > `CHUNK_MAX_SIZE` → 按行拆且每块重复表头行（首行 + 分隔行）。
     - HTML 表格（MinerU 常见输出 `<table>...</table>`，可能跨多行）：从 `<table` 开始到 `</table>` 结束视为整体，规则同上；超长时按 `<tr>` 行边界拆并保证每个子块都带 `<table>` 与 `</table>` 包裹（不丢行、不截断标签）。
     - 图片行 `![...](images/...)` 正常保留为普通文本，不得丢弃。
   - **过短合并**：最终序列中，若某 chunk 文本长度 < 120 且与前一个 chunk 合并后（加 `\n`）≤ `CHUNK_SIZE` → 合并进前一个（`section_path` 保留前一个的，`char_count` 重算）；第一个不向前合并。
4. **编号与字段**：最终顺序赋 `chunk_index`（0 起连续），`chunk_id = f"{doc_id}:{chunk_index:04d}"`，`char_count = len(text)`；`text` 去首尾空白。
5. 边界：无 chunk → `EMPTY_CONTENT`；每个 chunk 长度 ≤ `CHUNK_MAX_SIZE`。
6. 每个 chunk 文档字段（写 Mongo 时）：
   ```json
   {"_id": "{doc_id}:0000", "doc_id": "...", "chunk_index": 0, "text": "...", "char_count": 812,
    "section_path": "...", "product_name": "...", "product_type": "...", "risk_level": "...",
    "source_type": "...", "effective_date": "YYYY-MM-DD 或 null", "filename": "原始文件名含扩展名",
    "title": "文档标题", "created_at": "UTC datetime"}
   ```

### 5.5 向量化节点 `e_embed.py`（阶段 `embedding`）

- 调用共享层 `utils.embedding_utils.embed_documents(batch_texts)`（本地 BGE-M3，`cuda:0`、fp16；**不要自己加载模型、不要发 HTTP**）。
- embedding 输入文本 = chunk 的 `text`（不加前缀）；按 `settings.BGE_BATCH_SIZE`（默认 16）分批；每批完成 `progress_cb("embedding", 55 + int(30 * done / total), f"正在生成向量（{done}/{total} 批）")`。
- 校验返回：`len(dense) == len(batch)`、每条长度 == `EMBEDDING_DIM`、数值有限；`sparse` 每条为 `dict[int, float]` 且非空（共享层已补 `{0: 1e-6}`，若仍为空由你补齐并 warning）；dense 异常 → `EMBEDDING_FAILED`。
- 任何模型/编码异常（CUDA OOM、模型文件缺失等）→ `EMBEDDING_FAILED`，message 可行动（如「本地 BGE-M3 编码失败：...；可尝试调小 BGE_BATCH_SIZE 或把 BGE_DEVICE 设为 cpu」）。此时尚未触碰旧 chunk/向量。
- 记录耗时；Langfuse 中作为 span 记录批次数。

### 5.6 索引节点 `f_index.py`（阶段 `indexing`）

1. 调 `ensure_collection()`（内部用 `utils.milvus_utils.ensure_chunks_collection()`，幂等，不 drop 已有 collection）；并为 Mongo `chunks` 幂等建索引 `(doc_id asc, chunk_index asc)`。
2. `progress_cb("indexing", 90, "正在写入分块存储与向量库")`。
3. **覆盖更新语义（关键）**：
   - 删除旧：Milvus `client.delete(collection_name=settings.CHUNKS_COLLECTION, filter=f'doc_id == "{escape_milvus_string(doc_id)}"')`；Mongo `chunks.delete_many({"doc_id": doc_id})`；MinIO 删除旧 `markdown/{doc_id}/images/` 前缀下所有对象（避免新版本图片变少时残留旧图；`normalized.md` 在 metadata 阶段已覆盖）。
   - 上传新图片：`images` 非空时逐个 `put_bytes(MINIO_BUCKET_NAME, f"markdown/{doc_id}/images/{rel}", data, content_type=按扩展名)`；失败 → `MINIO_WRITE_FAILED`（尽力清理已插入的 chunks/向量）。
   - 写 Mongo：`insert_many(chunk_docs, ordered=True)` → `progress_cb("indexing", 92, ...)`。
   - 写 Milvus：`client.insert(collection_name=settings.CHUNKS_COLLECTION, data=rows)`，每行：
     ```python
     {"chunk_id": cid, "doc_id": doc_id, "product_name": product_name,
      "product_type": product_type, "risk_level": risk_level,
      "dense_vector": dense_vec, "sparse_vector": sparse_vec}
     ```
     → `progress_cb("indexing", 98, ...)`。
   - 任一步失败：best-effort 清理 `chunks` 该 doc、Milvus 该 doc（以及已上传的新图片可选），返回 `failed`，错误码按失败位置：MinIO → `MINIO_WRITE_FAILED`；Mongo → `MONGO_WRITE_FAILED`；Milvus → `MILVUS_WRITE_FAILED`；warning 记录「新版本索引写入失败，已清理残留，请重新导入」。
4. **失败语义**：索引阶段之前失败（解析/清洗/元数据/分块/embedding）**不触碰**旧 chunks/Milvus（`normalized.md` 可能已被覆盖写入，可接受）；因此索引前失败旧版本仍可检索；索引阶段失败该文档无可用 chunk。返回前调 `progress_cb("completed", 100, "导入完成")`（服务端仍自行落 completed）。

### 5.7 `delete_document(doc_id)`（幂等）

1. MinIO：删除 `originals/{doc_id}/` 与 `markdown/{doc_id}/` 前缀下全部对象（`list_objects(prefix=..., recursive=True)` + 批量删除；bucket 不存在则跳过）。
2. Mongo：`chunks.delete_many({"doc_id": doc_id})`。
3. Milvus：collection 存在时 `delete(filter=f'doc_id == "{escaped}"')`；不存在则跳过。
4. 不抛「不存在」错误；基础设施异常可抛由服务端转 5xx。

### 5.8 `ensure_collection()`

- 调 `utils.milvus_utils.ensure_chunks_collection()`（契约：collection `fin_chunks_v1`，字段 `chunk_id` VARCHAR(64) 主键、`doc_id`、`product_name`、`product_type`、`risk_level`、`dense_vector` FLOAT_VECTOR(1024) COSINE、`sparse_vector` SPARSE_FLOAT_VECTOR IP；索引 AUTOINDEX / SPARSE_INVERTED_INDEX）。失败抛异常（`run_import` 内转 `MILVUS_WRITE_FAILED`）。不要在 collection 已存在但 schema 不符时自动 drop，报错让人处理。

### 5.9 Langfuse（尽力而为）

- 用 Langfuse Python SDK（`LANGFUSE_HOST/PUBLIC_KEY/SECRET_KEY`）创建 trace：name `import-pipeline`，input `{doc_id, filename, file_type, task_id}`；各阶段 span（mineru/parse、clean、metadata、chunk、embed、index）记录耗时与关键计数（页数/字符数/chunk 数/图片数/批次数）；结束更新 output（status、chunk_count、error_code）；`flush()`；`trace_id = trace.id` 写入 `ImportResult.trace_id`。
- **任何 Langfuse 异常只记日志并返回 `trace_id=None`，绝不影响导入**；缺 key 直接跳过。

### 5.10 CLI（`python -m processor.import_processor.cli`）

在仓库根执行（`uv run python -m processor.import_processor.cli ...`）：
- `--file <path>`：校验存在与扩展名；生成 `doc_id = "cli-" + uuid4().hex[:12]`（或 `--doc-id` 指定，仅允许字母数字连字符）；上传原始字节到 MinIO `originals/{doc_id}/original.{ext}`（`--filename` 可覆盖显示名）；调 `run_import` 并在 stdout 最后一行输出 `ImportResult` 的 JSON；退出码 0（completed）/1（failed）。**不写 `documents` / `import_tasks`**。
- `--delete <doc_id>`：调 `delete_document`，输出 `{"ok": true}`。
- `--health`：检查 Mongo ping、MinIO 桶可访问、Milvus 连接且 collection 存在（不存在提示）、BGE 编码一条短文本（dense 1024 + sparse 非空）；输出 JSON 布尔值，全部通过退出码 0。

---

## 6. 配置、依赖与运行

- 只从 `config.settings.settings` 读取：`MINERU_*` `MD_ROOT_DIR` `MINIO_*` `MONGO_*` `MILVUS_*` `CHUNKS_COLLECTION` `MILVUS_METRIC_TYPE` `BGE_*` `EMBEDDING_DIM` `LLM_MODEL_LIGHT` `CHUNK_*` `LANGFUSE_*`。不直接 `os.getenv` 散读，不硬编码地址/密钥/模型名。
- 共享层已有能力直接用：`utils.logger`、`utils.minio_utils`、`utils.mongo_utils`、`utils.milvus_utils`、`utils.embedding_utils`、`utils.llm_utils`。缺能力走 CR，不复制一份到自己目录。
- 依赖统一在根 `pyproject.toml`（supervisor 维护）；你不需要 `requirements.txt`。若缺包（例如需要 `langfuse` 未装）→ CR + 等 supervisor 在 main 加依赖并 `uv sync`。
- Python 3.11；不使用 3.12+ 独有语法。

---

## 7. 测试要求

- 离线单测（`uv run pytest tests/processor/import_processor -m "not integration"`，不连真实 MinerU/GPU/Milvus）：
  - `mineru_client`：mock `requests`/`httpx` 响应，覆盖：申请上传成功/业务 code 非 0 → `MINERU_SUBMIT_FAILED`；PUT 失败 → `MINERU_UPLOAD_FAILED`；轮询 `pending→running→done` 返回 zip_url；`failed` 且 err_msg 含格式关键词 → `MINERU_UNSUPPORTED_FORMAT`、其他 → `MINERU_PARSE_FAILED`；超时 → `MINERU_TIMEOUT`；安全解压拒绝 `../evil`；zip 缺 `full.md` → `MINERU_ZIP_INVALID`；正确取出 `full.md` + `images/a.png`。
  - `a_parse`：md/txt 解码 utf-8-sig 与 gb18030；未知类型 `UNSUPPORTED_FILE_TYPE`；空字节 `EMPTY_FILE`。
  - `b_clean`：CRLF/BOM/多空行/行尾空白；数字、表格、图片引用不被破坏；清洗后过短 → `EMPTY_CONTENT`。
  - `c_metadata`：规则抽取（风险等级/日期/产品类型/来源/产品名去后缀）；mock `chat_json` 正常、非法 JSON、错误枚举 → 规则兜底 + warning；标题补齐与 `md_object_key`。
  - `d_chunk`：标题栈 `section_path`；超长切分含 overlap 且每块 ≤ `CHUNK_MAX_SIZE`；pipe 表格与 HTML 表格保护/按行拆且不丢行；过短合并；chunk_index 连续；无标题 `section_path="正文"`。
  - `e_embed`：mock `embed_documents` 测分批与进度 55→85；返回维度不符/异常 → `EMBEDDING_FAILED`。
  - `f_index` / `service`：mock Milvus/Mongo/MinIO 客户端，验证覆盖更新调用顺序（删旧→写 Mongo→写 Milvus）、失败清理、`delete_document` 幂等、`ImportResult` 字段完整、最外层异常转 `INTERNAL_ERROR`。
- 集成测试（`-m integration`，需真实 `.env` + MinerU token + 本机 GPU + 本机 VM Milvus `192.168.10.50`；按需运行并把结果写进报告）：
  - 用 `data/seed/` 中 1 份小 PDF 走完整 `run_import`（真实 MinerU + 真实 BGE-M3）：验证 normalized.md、chunks、Milvus 可按 doc_id 查出、图片对象存在（若有）；记录 MinerU 耗时、BGE 耗时、chunk 数；结束 `delete_document` 清理。
  - 1 份真实 `.doc`（可由 seed 或你从 docx 经已有工具生成/下载公开 .doc）验证 MinerU 能解析（若失败，记录 MinerU 返回并确认 `MINERU_UNSUPPORTED_FORMAT` 映射正确）。
  - 1 份 `.md`/`.txt` 不调用 MinerU 直接入库。
  - 重导同一 doc_id 两次：chunk 数不翻倍、旧 chunk_id 不残留。
  - 未导入/无 collection 情况可跳过并说明。

---

## 8. 验收清单（逐项自检，写入 `docs/reports/import-processor.md`）

- [ ] `from processor.import_processor.service import run_import, delete_document, ensure_collection, ImportResult` 可用；签名/字段名与第 4 节逐字一致。
- [ ] PDF / DOC / DOCX 经 MinerU（`file-urls/batch` → PUT → `extract-results/batch/{batch_id}` → 下载 zip），MD / TXT 直接解码；`.doc` 有实测结论。
- [ ] 图片从 zip 的 `images/` 提取并写入 MinIO `markdown/{doc_id}/images/...`；MD 图片相对引用保持；不依赖 LibreOffice / 本地 PDF 解析库 / 本地 OCR。
- [ ] 错误码覆盖：`UNSUPPORTED_FILE_TYPE` `EMPTY_FILE` `MINERU_SUBMIT_FAILED` `MINERU_UPLOAD_FAILED` `MINERU_PARSE_FAILED` `MINERU_TIMEOUT` `MINERU_UNSUPPORTED_FORMAT` `MINERU_ZIP_INVALID` `DECODE_FAILED` `EMPTY_CONTENT` `EMBEDDING_FAILED` `MINIO_WRITE_FAILED` `MONGO_WRITE_FAILED` `MILVUS_WRITE_FAILED` `INTERNAL_ERROR`；业务失败不抛异常。
- [ ] 临时目录（`MD_ROOT_DIR/{doc_id}/...`）在成功/失败后都被清理。
- [ ] 清洗保留全部事实与图片引用；补齐 H1；`normalized.md` 正确写入 MinIO，`md_object_key="markdown/{doc_id}/normalized.md"`。
- [ ] 元数据 6 键齐全合法；规则优先 / `chat_json` 补全 / 失败兜底 + warning；写入每个 chunk。
- [ ] 分块：`chunk_index` 0 起连续；`_id="{doc_id}:{idx:04d}"`；单块 ≤ `CHUNK_MAX_SIZE`；超长含 overlap；pipe/HTML 表格不丢行；过短合并；`section_path` 正确。
- [ ] 向量化调用 `utils.embedding_utils.embed_documents`（不自己加载模型/不发 HTTP）；按 `BGE_BATCH_SIZE` 分批，进度 55→85；维度/稀疏校验；失败 `EMBEDDING_FAILED` 且旧数据未破坏。
- [ ] `ensure_collection` 幂等且与契约 schema 一致；Mongo `chunks` 索引已建；成功后 Mongo chunks 与 Milvus 实体数量 == chunk_count 且 `chunk_id` 一一对应。
- [ ] 重导覆盖：删旧（Milvus by doc_id + Mongo chunks + 旧 images 前缀）→ 写新；不产生重复；索引阶段失败 best-effort 清理并返回失败；索引前失败保留旧 chunk。
- [ ] `delete_document` 幂等清空 MinIO 两个前缀 + Mongo chunks + Milvus 该 doc。
- [ ] `progress_cb` 阶段/进度严格按第 4 节映射表；回调异常不影响导入。
- [ ] Langfuse 可用时有 trace_id 且可见；不可用/缺 key 时 `trace_id=None` 且导入成功。
- [ ] CLI `--file` / `--delete` / `--health` 可用；stdout 最后一行可 `json.loads`。
- [ ] 离线单测通过；集成测试至少完成：1 份真实 PDF（记录 MinerU/BGE 耗时、chunk 数、图片数）+ 1 份真实 `.doc` 结论 + 1 份 MD/TXT；`git diff --name-only` 只含所有权路径。
- [ ] 未改 `contracts/`、`config/`、`utils/`、`web/common/`、`pyproject.toml`、`.env`、`data/seed`、`docs/prds`；未把密钥写进代码/报告/日志。
- [ ] 分支已提交并推送；`docs/reports/import-processor.md` 完整。

---

## 9. 协作与交付

- 开始：读契约与共享层 → 确认在 `feat/import-processor` 分支 → 先跑离线单测骨架。
- 阻塞（MinerU token 无效、BGE 显存不足、Milvus 不可达）：在 `docs/reports/import-processor.md` 写「阻塞」+ 现象；在分支提交 WIP 并告知 supervisor；能做的离线部分继续。
- 契约/共享层缺口：写 `docs/change-requests/import-processor.md`，不自己改共享层。
- 返工：合并 `main` 获取 `docs/rework/import-processor.md`，修复后在报告写 `RW-xxx RESOLVED` 并提交。
- 完成报告模板：

```markdown
# Import Processor 交付报告
## 1. 交付摘要（3–5 行）
## 2. 文件清单（目录树 + 每个文件一句话）
## 3. 运行方式（uv run 命令、CLI 示例、被服务端调用方式）
## 4. 测试与验证结果（离线单测输出；真实 PDF/DOC/MD 的 MinerU 耗时、BGE 耗时、chunk 数、图片数；重导/删除验证）
## 5. 契约偏差与 CR（没有写“无”）
## 6. 验收自检表（复制第 8 章逐项打勾并写证据）
## 7. 对下游的交接说明（常见失败码、mock 提示、运行前置）
```

---

## 10. 禁止事项与常见坑

- 不写 `documents` / `import_tasks`（服务端负责）；不写 `originals/`（服务端负责）。
- 不在 chunk 正文里存 base64 图片；图片只存 MinIO 文件。
- 不要自己加载 BGE-M3 或自己拼 HTTP 调 MinerU/BGE 之外的模型服务；BGE 用 `utils.embedding_utils`，LLM 用 `utils.llm_utils`。
- 不要把 MinerU token 写进日志/异常 message/报告；MinerU 请求失败只记录 HTTP 状态与 `code/msg`。
- MinerU 轮询要受 `MINERU_TIMEOUT_SECONDS` 控制，别无限等；下载 zip 注意大小上限与 zip slip 防护；临时目录 `finally` 清理。
- `.doc` 失败时不要偷偷改用 LibreOffice（没装且不在范围）；按 MinerU 返回映射错误码并在报告写实测结论。
- 不要在失败时“顺手清空旧版本”：只有索引阶段才允许删旧；索引前失败保留旧 chunk。
- 不要自动 drop/重建 schema 不符的 Milvus collection；报错让人处理。
- 不要用 LLM 改写正文；元数据抽取只是抽字段，失败规则兜底。
- HTML 表格（MinerU 输出）和 pipe 表格都要保护；数字、费率、日期绝不能丢。
- `chunk_id` 必须与 Mongo `_id` 一致（`{doc_id}:{idx:04d}`）；Milvus 插入用 `dense_vector` / `sparse_vector` 字段名；sparse 用 `dict[int, float]`（空则 `{0: 1e-6}`）。
- 不要提交 `.env`、`temp-files/`、`__pycache__`、测试下载的 zip；提交前 `git status`。
- 不要用 Python 3.12+ 语法；不要在仓库里复制一份 `utils` 到自己目录。
