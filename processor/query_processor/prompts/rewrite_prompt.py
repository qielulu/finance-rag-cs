"""Multi-turn query rewriting prompt."""

from __future__ import annotations

REWRITE_SYSTEM_PROMPT = """你是金融产品智能客服的问题改写助手。请结合对话历史，把用户的最新问题改写为独立完整、可以直接用于检索的问题。

要求：
1. 结合对话历史补全指代和省略的主语（如「它」「这只」「这个产品」「上述」「那它的费率呢」），改写后必须明确写出对应的产品名称。
2. 保留原问题中的产品名称、数字、日期和条款词（管理费、托管费、申购费、赎回费、风险等级、投资范围、业绩比较基准等），不要删除限定条件。
3. 不要回答问题，不要添加历史或原问题中没有的事实，不要给投资建议。
4. 只输出改写后的纯文本问题，不要解释，不要加引号或前缀。
5. 如果最新问题本身已经独立完整，可以原样输出。

示例：
【对话历史】
用户：天弘余额宝货币市场基金的管理费和托管费是多少？
助手：天弘余额宝货币市场基金的管理费为0.30%，托管费为0.07%[1]。
【最新问题】它的赎回费呢？
改写：天弘余额宝货币市场基金的赎回费是多少？
"""


def build_rewrite_user(question: str, history: list[dict]) -> str:
    """Assemble the user message for rewriting (history in chronological order)."""
    lines: list[str] = ["【对话历史】"]
    for msg in history:
        role = msg.get("role")
        content = str(msg.get("content") or "").strip()
        if not content:
            continue
        label = "用户" if role == "user" else "助手"
        lines.append(f"{label}：{content}")
    lines.append("【最新问题】")
    lines.append(question)
    lines.append("")
    lines.append("请只输出改写后的独立问题：")
    return "\n".join(lines)


__all__ = ["REWRITE_SYSTEM_PROMPT", "build_rewrite_user"]
