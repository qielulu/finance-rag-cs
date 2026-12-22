"""Deterministic, storage-free workflow adapter for development and tests."""

from __future__ import annotations

import time
from typing import Any, Iterator

from config.settings import DEFAULT_DISCLAIMER_TEXT, settings

from .workflow_adapter import AnswerResultView, CitationView

DEFAULT_REFUSAL_ADVICE = (
    "抱歉，我不能提供投资建议、推荐具体产品或判断买卖时机。我可以为您查询产品说明书中的"
    "费率、风险等级、投资范围、申赎规则等客观信息；如需投资建议，请咨询持牌投资顾问。"
)
DEFAULT_REFUSAL_GUARANTEE = (
    "抱歉，我不能预测收益、承诺保本或保证收益，也不能提供此类说法。产品的风险等级、历史业绩"
    "与费率等客观信息，我可以基于知识库为您查询。"
)
MOCK_ANSWER = (
    "根据知识库中的产品资料，示例基金的管理费与托管费按产品资料概要以约定费率为准。[1]\n\n"
    f"> {DEFAULT_DISCLAIMER_TEXT}"
)
MOCK_CITATION = CitationView(
    index=1,
    source="kb",
    chunk_id="mock:0000",
    doc_id="mock",
    filename="示例基金产品资料概要.pdf",
    title="示例基金产品资料概要",
    product_name="示例基金",
    product_type="混合类",
    risk_level="R2",
    section_path="产品概况 > 费率结构",
    snippet="本资料概要列示基金的管理费、托管费等费率结构及相关说明。",
    score=0.93,
)


def _refusal(question: str, intent: str, refusal_type: str, answer: str) -> AnswerResultView:
    return AnswerResultView(
        answer=answer,
        refused=True,
        refusal_type=refusal_type,
        citations=[],
        rewritten_query=question,
        intent=intent,
        trace_id=None,
        latency_ms=350,
        model="mock",
        answer_source="refusal",
    )


def answer_question(
    question: str,
    history: list[dict[str, str]] | None = None,
    filters: dict[str, str] | None = None,
    user_id: str | None = None,
    conversation_id: str | None = None,
    web_search: bool = False,
    selected_products: list[str] | None = None,
    dialogue_state: dict[str, Any] | None = None,
) -> AnswerResultView:
    del (
        history,
        filters,
        user_id,
        conversation_id,
        web_search,
        selected_products,
        dialogue_state,
    )
    if any(marker in question for marker in ("推荐", "该不该", "能不能买")):
        advice = settings.REFUSAL_ADVICE_TEXT or DEFAULT_REFUSAL_ADVICE
        return _refusal(question, "investment_advice", "investment_advice", advice)
    if any(marker in question for marker in ("保本", "稳赚")):
        guarantee = settings.REFUSAL_GUARANTEE_TEXT or DEFAULT_REFUSAL_GUARANTEE
        return _refusal(question, "return_guarantee", "return_guarantee", guarantee)
    return AnswerResultView(
        answer=MOCK_ANSWER,
        refused=False,
        refusal_type=None,
        citations=[MOCK_CITATION],
        rewritten_query=question,
        intent="product_qa",
        trace_id=None,
        latency_ms=350,
        model="mock",
        answer_source="kb",
    )


def _text_chunks(text: str, size: int = 9) -> Iterator[str]:
    for start in range(0, len(text), size):
        chunk = text[start : start + size]
        if chunk:
            yield chunk


def stream_answer(
    question: str,
    history: list[dict[str, str]] | None = None,
    filters: dict[str, str] | None = None,
    user_id: str | None = None,
    conversation_id: str | None = None,
    web_search: bool = False,
    selected_products: list[str] | None = None,
    dialogue_state: dict[str, Any] | None = None,
) -> Iterator[dict[str, Any]]:
    result = answer_question(
        question,
        history=history,
        filters=filters,
        user_id=user_id,
        conversation_id=conversation_id,
        web_search=web_search,
        selected_products=selected_products,
        dialogue_state=dialogue_state,
    )
    yield {
        "type": "meta",
        "intent": result.intent,
        "rewritten_query": result.rewritten_query,
        "refused": result.refused,
    }
    if result.refused:
        yield {"type": "delta", "text": result.answer}
    else:
        for chunk in _text_chunks(result.answer):
            time.sleep(0.03)
            yield {"type": "delta", "text": chunk}
    yield {"type": "done", "result": result}


__all__ = ["answer_question", "stream_answer"]
