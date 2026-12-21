# Query Server 契约变更请求

> 角色：Worker D（`feat/query-server`）｜创建日期：2026-12-21
>
> 本文件只记录需要 Supervisor 在 `main` 统一处理的契约/共享层事项；Worker D 未直接修改 `contracts/` 或共享层。

## CR-QS-01 · 会话标题截断规则不一致

- **状态**：已解决（`origin/main` `db8bcbc`，APPROVED）
- **涉及文件**：`contracts/data-model.md` §2.5
- **原契约**：`conversations.title` 写为“首条用户消息后自动命名（≤ 30 字符，取首条问题压缩空白）”。
- **任务书/总 PRD 要求**：`docs/prds/05-retrieval-server-agent-prd.md` §7.3 与 `docs/prds/00-master-prd.md` 均明确：连续空白折叠；长度大于 24 时取前 24 字符并追加 `…`，否则原样。
- **本次实现**：遵循 Worker D 任务书与总 PRD，采用 24 字符阈值和省略号；已用离线测试覆盖“25 字截为 24 字 + `…`”和“恰好 24 字不追加省略号”。
- **裁定结果**：Supervisor 已批准并将 `contracts/data-model.md` §2.5 统一为 24 字符 + `…` 规则，无代码返工。

## CR-QS-02 · 检索页文案与任务书定稿不一致

- **状态**：已解决（`origin/main` `db8bcbc`，APPROVED）
- **涉及文件**：`contracts/ui-spec.md` §4.1–§4.4
- **差异**：
  - 任务书定稿的空会话列表文案为「还没有会话」，UI 契约写「暂无历史对话」。
  - 任务书定稿的空状态标题为「您好，我是金融产品智能客服」，UI 契约使用另一句较长的欢迎语。
  - 任务书定稿的品牌为「FinRAG CS · 智能客服」，UI 契约摘要写「智能客服」。
  - 任务书定稿的拒答徽标为「已拒答 · 投资建议」等完整标签，UI 契约表格使用「投资建议」「收益承诺」等短标签。
- **本次实现**：以 Worker D 任务书 §9 的精确文案为准，同时保持结构与安全要求不变。
- **裁定结果**：Supervisor 已批准并将 `contracts/ui-spec.md` §4 统一为 Worker D 任务书 §9 定稿，无代码返工。
