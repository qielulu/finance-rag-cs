# Rework 返工单 · import-server（Worker C）

> 来源：Supervisor（`main`）　｜　提出日期：2026-12-21　｜　契约基线：v1.3（`contracts/CHANGELOG.md` v1.3 / CR-2）

## RW-001 `documents.effective_date` 未导入时的初始值应为 `""`（不是 `null`）

- **关联裁决**：Worker A CR-2 → APPROVED：`effective_date` 未知统一为 `""`（空字符串），`documents` / `chunks` / `ImportResult.metadata` 三处一致，不使用 `null`。
- **现状（证据）**
  - `web/import_server/services/documents.py` 新建文档时写 `"effective_date": None`（`ingest_*` 的 `document = {...}` 字典）。
  - `web/import_server/schemas.py::serialize_document_detail` 使用 `doc.get("effective_date")`，对新建 queued 文档返回 `null`。
  - `tests/web/import_server/test_upload.py` 断言新建文档 `effective_date is None`。
  - 导入完成后 `metadata.effective_date` 来自 `ImportResult.metadata`（Worker A 已输出 `""` 或 `YYYY-MM-DD`），因此同一字段在「queued 阶段」为 `null`、完成后为 `""`，出现两种空值形态。
- **期望**
  1. 新建文档（`documents` insert）时 `effective_date` 初始值改为 `""`。
  2. `serialize_document_detail` 返回 `doc.get("effective_date") or ""`（兼容历史 `None` 记录，输出恒为字符串）。
  3. 覆盖更新/导入成功/失败路径维持现有逻辑（保留旧值 / 成功后用 `ImportResult.metadata` 6 键覆盖）。
  4. 同步更新相关测试断言（`effective_date == ""`），并补一条「完成导入后为 `""` 或 `YYYY-MM-DD`」的断言（若已有覆盖则更新即可）。
  5. 不改契约/共享层（契约已更新为 v1.3）。
- **验证**
  - `uv run pytest tests/web/import_server -m "not integration"` 全绿。
  - 真实/ mock 流程中 `GET /api/documents/{doc_id}` 在 queued/completed 两阶段 `effective_date` 均为字符串。
- **流程**：Worker C 在 `feat/import-server` 执行 `git merge origin/main`（同步契约 v1.3 与返工单）→ 修复并小步提交 → 在 `docs/reports/import-server.md` 追加 `RW-001 RESOLVED: 改动文件 + 验证方式` → push；supervisor 在 `docs/reports/supervisor.md` 复验后写 `VERIFIED`。
- **优先级**：中（不影响功能可用性，影响数据口径一致性与后续验收断言）。

---

## Supervisor 复验（2026-12-21）

- **RW-001 VERIFIED**：代码核查 `web/import_server/services/documents.py` 新建文档 `"effective_date": ""`；`schemas.py::serialize_document_detail` 为 `doc.get("effective_date") or ""`；`tasks.py::_mark_completed` 将 `None` 归一为 `""`；新增单测 `test_document_detail_effective_date_is_always_string`（queued/completed/legacy null 三态）。`pytest tests/web/import_server -m "not integration"` → **84 passed**（合并 `7751bac`）。详见 `docs/reports/supervisor.md`。
