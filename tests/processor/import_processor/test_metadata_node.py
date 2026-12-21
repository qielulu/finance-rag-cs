"""Offline tests for nodes.c_metadata (rules + mocked LLM + mocked MinIO)."""

from __future__ import annotations

import pytest

from processor.import_processor.errors import MINIO_WRITE_FAILED, ImportPipelineError
from processor.import_processor.nodes import c_metadata as cm

SAMPLE_MD = (
    "# 易方达蓝筹精选混合型证券投资基金基金产品资料概要（更新）\n\n"
    "基金类型：混合型\n\n"
    "管理费 1.20%，托管费 0.20%。本概要提供本基金的重要信息。"
)


# --------------------------------------------------------------------- rule helpers
@pytest.mark.parametrize(
    "text,expected",
    [
        ("产品风险等级：□R1 低风险 ■R2 较低风险 □R3 中风险 □R4 中高风险 □R5 高风险", "R2"),
        ("风险等级：□R1 低风险 □R2 较低风险 □R3 中风险", None),
        ("风险等级分为R1、R2、R3、R4、R5五个等级", None),
        ("风险等级：R1-R5", None),
        ("本产品风险等级为R2（中低风险）", "R2"),
        ("风险评级：R3", "R3"),
        ("产品风险等级 R4（中高风险）", "R4"),
        ("☑R5", "R5"),
        ("风险等级：□R1 □R2 □R3 □R4 □R5", None),
        ("本产品风险等级为R2，适合稳健型投资者", "R2"),
    ],
)
def test_extract_explicit_risk_level(text, expected):
    assert cm.extract_explicit_risk_level(text) == expected


@pytest.mark.parametrize(
    "filename,md,product_type,expected",
    [
        ("天弘余额宝货币市场基金-产品资料概要.pdf", "", "现金管理类", "R1"),
        ("易方达纯债债券型证券投资基金-概要.pdf", "", "固收类", "R2"),
        ("易方达增强回报债券型证券投资基金-概要.pdf", "", "固收类", "R3"),
        ("易方达蓝筹精选混合型证券投资基金-概要.pdf", "", "混合类", "R4"),
        ("兴全合润混合型证券投资基金-概要.pdf", "", "混合类", "R4"),
        ("招商中证白酒指数证券投资基金-概要.pdf", "", "权益类", "R4"),
        ("华夏上证科创板50成份交易型开放式指数证券投资基金-概要.pdf", "", "权益类", "R5"),
        ("浦银理财多季鑫封闭式117号理财产品说明书.pdf", "", "固收类", "R2"),
        ("某产品.pdf", "本产品属于中低风险品种", "其他", "R2"),
        ("某产品.pdf", "本产品风险收益特征为中等风险", "其他", "R3"),
        ("某产品.pdf", "本产品属于中高风险品种", "其他", "R4"),
        ("某产品.pdf", "本产品为较高风险品种，适合进取型投资者", "权益类", "R4"),
        ("某产品.pdf", "本产品为高风险品种", "其他", "R5"),
        ("某产品.pdf", "本产品为低风险品种", "现金管理类", "R1"),
        ("某产品.pdf", "本产品为低风险品种", "固收类", "R2"),
        ("某产品.pdf", "投资范围包括现金、债券等，无其他线索", "其他", "未知"),
        ("某产品.pdf", "本基金为货币市场基金", "其他", "R1"),
        ("某产品.pdf", "本基金为中长期纯债债券基金", "其他", "R2"),
        ("某产品.pdf", "本基金为可转债增强债券基金", "其他", "R3"),
        ("某产品.pdf", "本基金为科创板指数基金", "其他", "R5"),
        ("某产品.pdf", "本基金为偏股混合型基金", "其他", "R4"),
    ],
)
def test_infer_risk_level(filename, md, product_type, expected):
    risk, _basis = cm.infer_risk_level(md, filename, product_type)
    assert risk == expected


def test_infer_risk_level_explicit_has_no_basis():
    risk, basis = cm.infer_risk_level("产品风险等级：R3", "a.pdf", "固收类")
    assert risk == "R3" and basis is None


def test_infer_risk_level_inferred_has_basis():
    risk, basis = cm.infer_risk_level("", "某混合型基金.pdf", "混合类")
    assert risk == "R4" and basis


@pytest.mark.parametrize(
    "text,expected",
    [
        ("本概要更新日期：2026年6月26日", "2026-06-26"),
        ("生效日期：2026-06-01", "2026-06-01"),
        ("公告日期 2026/06/05", "2026-06-05"),
        ("基金合同生效日 2013年05月29日", "2013-05-29"),
        ("编制日期：2026年06月25日\n送出日期：2026年06月26日", "2026-06-26"),
        ("没有日期的文本", None),
        ("生效日期：2026-02-30", None),
    ],
)
def test_extract_effective_date(text, expected):
    assert cm.extract_effective_date(text) == expected


def test_extract_effective_date_prefers_document_date_over_contract_date():
    text = "基金合同生效日 2013年05月29日\n编制日期：2026年06月25日"
    assert cm.extract_effective_date(text) == "2026-06-25"


@pytest.mark.parametrize(
    "filename,text,expected",
    [
        ("天弘余额宝货币市场基金-产品资料概要.pdf", "", "现金管理类"),
        ("易方达纯债债券型证券投资基金-概要.pdf", "", "固收类"),
        ("易方达蓝筹精选混合型证券投资基金-概要.pdf", "", "混合类"),
        ("招商中证白酒指数证券投资基金-概要.pdf", "", "权益类"),
        ("华夏上证科创板50成份交易型开放式指数证券投资基金-概要.pdf", "", "权益类"),
        ("某理财产品说明书.pdf", "产品类型：固定收益类", "固收类"),
        ("某产品.pdf", "基金类型 ： 债券型", "固收类"),
        ("某产品.pdf", "一些无关文本", "其他"),
    ],
)
def test_extract_product_type(filename, text, expected):
    assert cm.extract_product_type(filename, text) == expected


@pytest.mark.parametrize(
    "filename,title,text,expected",
    [
        ("天弘余额宝货币市场基金-招募说明书(更新).pdf", "", "", "fund_prospectus"),
        ("x-基金产品资料概要(更新).pdf", "", "", "fund_summary"),
        ("x-基金合同.pdf", "", "", "fund_contract"),
        ("x-2026年第3季度报告.pdf", "", "", "periodic_report"),
        ("建信理财嘉鑫(稳利)固收类封闭式产品2026年第722期-风险揭示书和说明书.pdf", "", "", "wealth_manual"),
        ("浦银理财多季鑫封闭式117号理财产品说明书.pdf", "", "", "wealth_manual"),
        ("某产品-风险揭示书.pdf", "", "", "risk_disclosure"),
        ("unknown.bin", "", "正文里提到风险揭示与招募说明书", "fund_prospectus"),
        ("unknown.bin", "", "完全无关", "other"),
    ],
)
def test_extract_source_type(filename, title, text, expected):
    assert cm.extract_source_type(filename, title, text) == expected


def test_extract_title_prefers_first_h1_outside_code_fence():
    md = "```\n# not a heading\n```\n\n## 二级\n\n# 真正的标题 #\n"
    assert cm.extract_title(md, "file.pdf") == "真正的标题"
    assert cm.extract_title("没有标题", "我的文件.pdf") == "我的文件"


@pytest.mark.parametrize(
    "raw,filename,expected",
    [
        ("天弘余额宝货币市场基金基金产品资料概要（更新）", "x.pdf", "天弘余额宝货币市场基金"),
        ("易方达纯债债券型证券投资基金（易方达纯债债券A）基金产品资料概要更新", "x.pdf", "易方达纯债债券型证券投资基金"),
        ("易方达蓝筹精选混合型证券投资基金更新的招募说明书", "x.pdf", "易方达蓝筹精选混合型证券投资基金"),
        ("招商中证白酒指数证券投资基金更新的招募说明书（二零二六年第二号）", "x.pdf", "招商中证白酒指数证券投资基金"),
        ("建信理财嘉鑫（稳利）固收类封闭式产品2026年第722期风险揭示书和说明书", "x.pdf", "建信理财嘉鑫（稳利）固收类封闭式产品2026年第722期"),
        ("浦银理财多季鑫封闭式117号理财产品说明书", "x.pdf", "浦银理财多季鑫封闭式117号理财产品"),
        ("天弘余额宝货币市场基金2026年第3季度报告", "x.pdf", "天弘余额宝货币市场基金"),
        ("", "天弘余额宝货币市场基金-基金产品资料概要(更新)-20260626.pdf", "天弘余额宝货币市场基金"),
        ("产品说明书", "某稳健理财产品说明书.pdf", "某稳健理财产品"),
        ("", "a.pdf", "a"),
    ],
)
def test_derive_product_name(raw, filename, expected):
    assert cm.derive_product_name(raw, filename) == expected


def test_extract_rule_metadata_returns_six_keys():
    meta = cm.extract_rule_metadata(SAMPLE_MD, "易方达蓝筹精选混合型证券投资基金-产品资料概要更新-20261130.pdf")
    internal = meta.pop("_risk_basis")
    assert set(meta.keys()) == set(cm.METADATA_KEYS)
    assert meta["product_type"] == "混合类"
    assert meta["risk_level"] == "R4"
    assert meta["source_type"] == "fund_summary"
    assert internal is not None


# --------------------------------------------------------------------- node: merge / LLM
class FakeMinio:
    def __init__(self, fail=False):
        self.puts = []
        self.fail = fail

    def put_bytes(self, bucket, key, data, content_type="application/octet-stream"):
        if self.fail:
            raise ConnectionError("minio down")
        self.puts.append({"bucket": bucket, "key": key, "data": data, "content_type": content_type})
        return key

    def normalized_md_key(self, doc_id):
        return f"markdown/{doc_id}/normalized.md"


def run_node(monkeypatch, md, filename="易方达蓝筹精选混合型证券投资基金-产品资料概要更新-20261130.pdf", llm=None, minio=None):
    minio = minio or FakeMinio()
    monkeypatch.setattr(cm.minio_utils, "put_bytes", minio.put_bytes)
    monkeypatch.setattr(cm.minio_utils, "normalized_md_key", minio.normalized_md_key)
    llm_calls = []

    def fake_chat_json(system, user, model=None, **kwargs):
        llm_calls.append({"system": system, "user": user, "model": model})
        if isinstance(llm, Exception):
            raise llm
        return llm if llm is not None else {}

    monkeypatch.setattr(cm.llm_utils, "chat_json", fake_chat_json)
    state = {"doc_id": "doc-42", "filename": filename, "cleaned_md": md, "warnings": []}
    events = []
    out = cm.metadata_node(state, lambda s, p, m: events.append((s, p, m)))
    return out, events, minio, llm_calls


def test_metadata_node_rule_priority_over_llm(monkeypatch):
    llm = {
        "title": "LLM 标题",
        "product_name": "LLM 产品名",
        "product_type": "权益类",
        "risk_level": "R1",
        "effective_date": "2026-01-02",
        "source_type": "other",
    }
    out, events, minio, llm_calls = run_node(monkeypatch, SAMPLE_MD, llm=llm)
    meta = out["metadata"]
    assert events == [("metadata", 40, "正在抽取文档元数据")]
    assert list(meta.keys()) == list(cm.METADATA_KEYS)
    # LLM fills title / product_name
    assert meta["title"] == "LLM 标题"
    assert meta["product_name"] == "LLM 产品名"
    # rules win for product_type / risk_level / source_type
    assert meta["product_type"] == "混合类"
    assert meta["risk_level"] == "R4"
    assert meta["source_type"] == "fund_summary"
    # rule had no date -> LLM date accepted
    assert meta["effective_date"] == "2026-01-02"
    # inference warning present
    assert any("风险等级未在文中明确标注" in w for w in out["warnings"])
    # LLM called with light model + prompt contains filename and excerpt
    assert llm_calls[0]["model"] == cm.settings.LLM_MODEL_LIGHT
    assert "易方达蓝筹" in llm_calls[0]["user"]
    assert "基金类型：混合型" in llm_calls[0]["user"]


def test_metadata_node_rule_date_and_source_win_over_llm(monkeypatch):
    md = "# 某理财产品说明书\n\n产品类型：固定收益类\n\n更新日期：2026年5月6日\n\n风险等级：R2\n\n内容" + "说明" * 20
    llm = {
        "title": "",
        "product_name": "",
        "product_type": "权益类",
        "risk_level": "R5",
        "effective_date": "2030-01-01",
        "source_type": "periodic_report",
    }
    out, _events, _minio, _calls = run_node(monkeypatch, md, filename="某理财产品说明书.pdf", llm=llm)
    meta = out["metadata"]
    assert meta["product_type"] == "固收类"
    assert meta["risk_level"] == "R2"
    assert meta["effective_date"] == "2026-05-06"
    assert meta["source_type"] == "wealth_manual"
    assert meta["title"] == "某理财产品说明书"  # LLM title empty -> rule
    assert meta["product_name"] == "某理财产品"
    assert out["warnings"] == []  # explicit R2, no inference warning


def test_metadata_node_uses_llm_when_rules_are_unknown(monkeypatch):
    md = "# 说明书\n\n这是一段没有产品类型关键词的文本内容，用于测试兜底逻辑是否生效。"
    llm = {
        "title": "说明书",
        "product_name": "某固收产品",
        "product_type": "固收类",
        "risk_level": "R2",
        "effective_date": "2026-03-04",
        "source_type": "wealth_manual",
    }
    out, _events, _minio, _calls = run_node(monkeypatch, md, filename="某固收产品说明书.pdf", llm=llm)
    meta = out["metadata"]
    assert meta["product_type"] == "固收类"
    assert meta["risk_level"] == "R2"
    assert meta["effective_date"] == "2026-03-04"
    assert meta["source_type"] == "wealth_manual"
    assert meta["product_name"] == "某固收产品"


def test_metadata_node_llm_invalid_json_falls_back_with_warning(monkeypatch):
    out, _events, _minio, _calls = run_node(monkeypatch, SAMPLE_MD, llm=ValueError("LLM JSON 解析失败: bad"))
    meta = out["metadata"]
    assert meta["product_type"] == "混合类"
    assert meta["risk_level"] == "R4"
    assert meta["source_type"] == "fund_summary"
    assert any("元数据 LLM 抽取失败，已使用规则兜底" in w for w in out["warnings"])
    assert meta["title"] == "易方达蓝筹精选混合型证券投资基金基金产品资料概要（更新）"


def test_metadata_node_llm_api_error_falls_back_with_warning(monkeypatch):
    out, _events, _minio, _calls = run_node(monkeypatch, SAMPLE_MD, llm=RuntimeError("401 unauthorized"))
    assert out["metadata"]["product_type"] == "混合类"
    assert any("元数据 LLM 抽取失败" in w for w in out["warnings"])


def test_metadata_node_llm_invalid_enums_fall_back_with_warning(monkeypatch):
    llm = {
        "title": 123,
        "product_name": "",
        "product_type": "债券型",
        "risk_level": "R9",
        "effective_date": "2026-02-30",
        "source_type": "xx",
    }
    out, _events, _minio, _calls = run_node(monkeypatch, SAMPLE_MD, llm=llm)
    meta = out["metadata"]
    assert meta["product_type"] == "混合类"
    assert meta["risk_level"] == "R4"
    assert meta["source_type"] == "fund_summary"
    assert meta["effective_date"] == ""
    assert meta["title"] == "易方达蓝筹精选混合型证券投资基金基金产品资料概要（更新）"
    assert any("非法" in w for w in out["warnings"])


def test_metadata_node_prepends_h1_and_writes_normalized_md(monkeypatch):
    md = "这是一段没有一级标题的正文内容，长度足够用于测试标题补齐逻辑。"
    llm = {"title": "补齐的标题", "product_name": "某产品", "product_type": "其他", "risk_level": "未知", "effective_date": None, "source_type": "other"}
    out, _events, minio, _calls = run_node(monkeypatch, md, filename="x.bin", llm=llm)
    assert out["md_object_key"] == "markdown/doc-42/normalized.md"
    assert out["cleaned_md"].startswith("# 补齐的标题\n\n")
    assert len(minio.puts) == 1
    put = minio.puts[0]
    assert put["bucket"] == cm.settings.MINIO_BUCKET_NAME
    assert put["key"] == "markdown/doc-42/normalized.md"
    assert put["content_type"] == "text/markdown; charset=utf-8"
    assert put["data"].decode("utf-8") == out["cleaned_md"]


def test_metadata_node_does_not_duplicate_existing_h1(monkeypatch):
    out, _events, _minio, _calls = run_node(monkeypatch, "\n\n" + SAMPLE_MD, llm={"title": "别的标题"})
    assert out["cleaned_md"].count("# 易方达蓝筹") == 1
    assert not out["cleaned_md"].lstrip().startswith("# 别的标题")


def test_metadata_node_minio_write_failure(monkeypatch):
    with pytest.raises(ImportPipelineError) as ei:
        run_node(monkeypatch, SAMPLE_MD, llm={}, minio=FakeMinio(fail=True))
    assert ei.value.code == MINIO_WRITE_FAILED


def test_ensure_h1_helper():
    assert cm.ensure_h1("正文", "标题") == "# 标题\n\n正文"
    assert cm.ensure_h1("# 已有\n\n正文", "标题") == "# 已有\n\n正文"
    assert cm.ensure_h1("  正文", "标题") == "# 标题\n\n正文"
