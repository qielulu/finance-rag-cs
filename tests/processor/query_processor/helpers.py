"""Shared constants and fake external boundaries for the retrieval-workflow tests."""

from __future__ import annotations

# ---- contract wording (copied verbatim from contracts/api.md §4) ----------
DISCLAIMER = "以上信息仅供参考，不构成投资建议。产品有风险，投资需谨慎。"
NO_EVIDENCE = (
    "抱歉，当前知识库中未找到能够回答该问题的可靠依据，我不能凭推测作答。"
    "建议您换一种问法，或上传相关产品公告后再试。"
)
ADVICE = (
    "抱歉，我不能提供投资建议、推荐具体产品或判断买卖时机。"
    "我可以为您查询产品说明书中的费率、风险等级、投资范围、申赎规则等客观信息；"
    "如需投资建议，请咨询持牌投资顾问。"
)
GUARANTEE = (
    "抱歉，我不能预测收益、承诺保本或保证收益，也不能提供此类说法。"
    "产品的风险等级、历史业绩与费率等客观信息，我可以基于知识库为您查询。"
)
OUT_OF_SCOPE = (
    "抱歉，我目前只支持银行理财与公募基金产品相关问题，"
    "例如产品费率、风险等级、投资范围、申购赎回规则等。"
)
SMALL_TALK = (
    "您好，我是金融产品智能客服，可以为您查询银行理财与公募基金产品的"
    "费率、风险等级、投资范围、申赎规则等信息。请问想了解哪只产品？"
)
GENERAL_REMINDER = "温馨提示：我是金融产品智能客服，以上为通用信息，仅供参考；如需查询易方达基金产品信息请直接提问。"
WEATHER_DISCLAIMER = "天气信息仅供参考，请以当地气象部门最新发布为准。"

DENSE = [0.1, 0.2, 0.3]
SPARSE = {1: 0.5, 7: 0.25}


# ---- fake Milvus / Mongo ------------------------------------------------
class FakeMilvus:
    def __init__(self, hits=None, has=True, has_exc=None, search_exc=None, hit_sequence=None):
        self.hits = hits if hits is not None else []
        self.hit_sequence = list(hit_sequence) if hit_sequence is not None else None
        self.has = has
        self.has_exc = has_exc
        self.search_exc = search_exc
        self.search_calls: list[dict] = []
        self.has_calls: list[str] = []

    def has_collection(self, name):
        self.has_calls.append(name)
        if self.has_exc is not None:
            raise self.has_exc
        return self.has

    def hybrid_search(self, **kwargs):
        self.search_calls.append(kwargs)
        if self.search_exc is not None:
            raise self.search_exc
        if self.hit_sequence:
            return self.hit_sequence.pop(0)
        return self.hits


class FakeDocuments:
    """Fake ``documents`` collection supporting ``distinct`` + ``find`` (product directory)."""

    def __init__(self, names=None, exc=None, docs=None, find_exc=None):
        self.exc = exc
        self.find_exc = find_exc
        if docs is not None:
            self.docs = [dict(d) for d in docs]
            self.names = sorted({str(d.get("product_name") or "") for d in self.docs if d.get("product_name")})
        else:
            self.docs = [
                {"_id": f"doc{i}", "product_name": n, "filename": f"{n}-基金产品资料概要.pdf"}
                for i, n in enumerate(names or [])
            ]
            self.names = list(names or [])
        self.distinct_calls: list[tuple] = []
        self.find_calls: list[tuple] = []

    def distinct(self, field, query):
        self.distinct_calls.append((field, query))
        if self.exc is not None:
            raise self.exc
        return list(self.names)

    def find(self, query=None, projection=None):
        self.find_calls.append((query, projection))
        if self.find_exc is not None:
            raise self.find_exc
        return [dict(d) for d in self.docs]


class FakeChunks:
    def __init__(self, docs=None, exc=None):
        self.docs = docs if docs is not None else []
        self.exc = exc
        self.find_calls: list[dict] = []

    def find(self, query):
        self.find_calls.append(query)
        if self.exc is not None:
            raise self.exc
        ids = query["_id"]["$in"]
        return [d for d in self.docs if d["_id"] in ids]


def hit(chunk_id, distance=0.03, **entity):
    """Build one pymilvus hybrid_search hit dict."""
    base = {
        "chunk_id": chunk_id,
        "doc_id": chunk_id.split(":")[0],
        "product_name": "天弘余额宝货币市场基金",
        "product_type": "现金管理类",
        "risk_level": "R1",
    }
    base.update(entity)
    return {"id": chunk_id, "distance": distance, "entity": base}


def doc_from_chunk(chunk: dict) -> dict:
    """Convert a test chunk dict into a Mongo ``chunks`` document."""
    return {
        "_id": chunk["chunk_id"],
        "doc_id": chunk["doc_id"],
        "text": chunk["text"],
        "filename": chunk["filename"],
        "title": chunk["title"],
        "product_name": chunk["product_name"],
        "product_type": chunk["product_type"],
        "risk_level": chunk["risk_level"],
        "section_path": chunk["section_path"],
    }


__all__ = [
    "DISCLAIMER",
    "NO_EVIDENCE",
    "ADVICE",
    "GUARANTEE",
    "OUT_OF_SCOPE",
    "SMALL_TALK",
    "GENERAL_REMINDER",
    "WEATHER_DISCLAIMER",
    "DENSE",
    "SPARSE",
    "FakeMilvus",
    "FakeDocuments",
    "FakeChunks",
    "hit",
    "doc_from_chunk",
]
