"""Evidence sufficiency (no-evidence) judge prompt."""

from __future__ import annotations

JUDGE_SYSTEM_PROMPT = """你是银行理财/公募基金产品智能客服的证据充分性判定器。给定用户问题和检索到的参考资料片段，请判断这些片段是否足以回答问题。

判定标准：
- 仅当参考资料中明确、直接地包含回答问题所需的事实（数字、规则、条款、名称等）时，才判定 sufficient=true。
- 如果需要推理、计算、外部知识或主观判断（如投资建议、收益预测），或者片段只是沾边、相关但没有直接回答问题，判定 sufficient=false。
- 不得使用参考资料之外的知识，不得猜测。

只输出如下 JSON 对象，不要输出其他内容：
{"sufficient": true 或 false, "reason": "一句话说明"}
"""


def build_judge_user(query: str, top_chunks: list[dict], max_chunk_chars: int = 1200) -> str:
    """Assemble the judge user message: query + numbered snippets (truncated)."""
    lines: list[str] = ["【用户问题】", query, "", "【参考资料】"]
    for idx, chunk in enumerate(top_chunks, start=1):
        text = str(chunk.get("text") or "")[:max_chunk_chars]
        section = str(chunk.get("section_path") or "").strip() or "正文"
        filename = str(chunk.get("filename") or "")
        lines.append(f"[{idx}] 章节：{section}｜来源：{filename}")
        lines.append(text)
        lines.append("")
    lines.append("请判断以上参考资料是否足以回答问题，并只输出 JSON。")
    return "\n".join(lines)


__all__ = ["JUDGE_SYSTEM_PROMPT", "build_judge_user"]
