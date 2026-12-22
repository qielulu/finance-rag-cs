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
    internal = {k: meta.pop(k) for k in ("_risk_basis", "_date_basis", "_catalog")}
    assert set(meta.keys()) == set(cm.METADATA_KEYS)
    assert meta["product_type"] == "混合类"
    assert meta["risk_level"] == "R4"
    assert meta["source_type"] == "fund_summary"
    assert internal["_risk_basis"] is not None
    assert internal["_date_basis"] is None
    assert internal["_catalog"] is False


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
    # LLM fills title; the rule-derived full fund name is kept over the LLM's answer
    assert meta["title"] == "LLM 标题"
    assert meta["product_name"] == "易方达蓝筹精选混合型证券投资基金"
    # rules win for product_type / risk_level / source_type
    assert meta["product_type"] == "混合类"
    assert meta["risk_level"] == "R4"
    assert meta["source_type"] == "fund_summary"
    # rule hit from filename date (-20261130) wins over the LLM date
    assert meta["effective_date"] == "2026-11-30"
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
    # rule date from filename wins; invalid LLM date is ignored
    assert meta["effective_date"] == "2026-11-30"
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


# --------------------------------------------------------------------- RW-002 v2: regressions
def test_product_name_full_fund_name_not_overridden_by_share_class_short_name(monkeypatch):
    md = (
        "# 易方达纯债债券型证券投资基金（易方达纯债债券A）\n\n"
        "# 基金产品资料概要更新\n\n编制日期：2026年11月27日\n\n送出日期：2026年11月30日\n\n"
        "基金类型：债券型\n\n<table><tr><td>基金简称</td><td>易方达纯债债券</td></tr>"
        "<tr><td>下属基金简称</td><td>易方达纯债债券A</td></tr></table>"
    )
    llm = {
        "title": "易方达纯债债券型证券投资基金（易方达纯债债券A）",
        "product_name": "易方达纯债债券A",
        "product_type": "固收类",
        "risk_level": "R2",
        "effective_date": "2026-11-27",
        "source_type": "fund_summary",
    }
    out, _events, _minio, _calls = run_node(monkeypatch, md, filename="易方达纯债债券A-基金产品资料概要更新-20261130.pdf", llm=llm)
    meta = out["metadata"]
    assert meta["product_name"] == "易方达纯债债券型证券投资基金"
    assert meta["product_type"] == "固收类"
    assert meta["risk_level"] == "R2"
    # rule date (送出日期) wins over LLM date
    assert meta["effective_date"] == "2026-11-30"
    # truncated LLM title is replaced by the more complete rule title
    assert meta["title"] == "易方达纯债债券型证券投资基金（易方达纯债债券A）基金产品资料概要更新"


def test_product_name_llm_used_when_rule_is_not_a_full_fund_name(monkeypatch):
    md = "# 产品说明书\n\n这是一份没有基金全称的说明文档正文内容，用于测试 LLM 补全。"
    llm = {"title": "产品说明书", "product_name": "某稳健产品", "product_type": "其他", "risk_level": "未知", "effective_date": None, "source_type": "other"}
    out, _events, _minio, _calls = run_node(monkeypatch, md, filename="说明.pdf", llm=llm)
    assert out["metadata"]["product_name"] == "某稳健产品"


def test_effective_date_llm_used_when_rule_has_no_document_date(monkeypatch):
    md = "# 某产品\n\n这是一段没有日期的说明文本内容，用于测试 LLM 日期兜底。"
    llm = {"title": "某产品", "product_name": "某产品", "product_type": "其他", "risk_level": "未知", "effective_date": "2026-03-04", "source_type": "other"}
    out, _events, _minio, _calls = run_node(monkeypatch, md, filename="某产品.pdf", llm=llm)
    assert out["metadata"]["effective_date"] == "2026-03-04"


def test_effective_date_chinese_numeral_report_dispatch_date():
    text = "易方达货币市场基金\n\n2026 年第 3 季度报告\n\n报告送出日期：二〇二六年十月二十七日\n\n基金合同生效日 2005年2月2日"
    assert cm.extract_effective_date(text, "易方达货币市场基金-2026年第3季度报告.pdf") == "2026-10-27"
    date, basis = cm.extract_effective_date_with_basis(text, "易方达货币市场基金-2026年第3季度报告.pdf")
    assert date == "2026-10-27" and basis is None


def test_effective_date_chinese_numeral_variants():
    assert cm.parse_cn_date("二〇二六年十月二十七日") == "2026-10-27"
    assert cm.parse_cn_date("二〇二六年十一月三十日") == "2026-11-30"
    assert cm.parse_cn_date("二〇二六年十二月十日") == "2026-12-10"
    assert cm.parse_cn_date("二〇二六年一月一日") == "2026-01-01"
    assert cm.parse_cn_date("二〇二六年十二月三十一日") == "2026-12-31"
    assert cm.parse_cn_date("不是日期") is None


def test_effective_date_filename_fallback_for_prospectus():
    text = "# 易方达纯债债券型证券投资基金更新的招募说明书\n\n本基金基金合同于 2012 年 5 月 3 日正式生效。\n\n招募说明书正文……"
    date, basis = cm.extract_effective_date_with_basis(text, "易方达纯债债券型证券投资基金-更新的招募说明书-20261130.pdf")
    assert date == "2026-11-30" and basis is None


def test_effective_date_falls_back_to_contract_date_with_warning(monkeypatch):
    md = "# 某基金招募说明书\n\n本基金基金合同于 2015 年 6 月 1 日正式生效。\n\n正文内容足以通过清洗校验。"
    out, _events, _minio, _calls = run_node(monkeypatch, md, filename="某基金招募说明书.pdf", llm={})
    assert out["metadata"]["effective_date"] == "2015-06-01"
    assert any("回退基金合同生效日" in w for w in out["warnings"])


def test_effective_date_unknown_outputs_empty_string(monkeypatch):
    md = "# 某基金说明书\n\n没有任何日期的说明文本内容，长度足够通过清洗与元数据检查。"
    out, _events, _minio, _calls = run_node(monkeypatch, md, filename="某基金说明书.pdf", llm={})
    assert out["metadata"]["effective_date"] == ""
    assert not any("回退基金合同生效日" in w for w in out["warnings"])


# ---- risk: real-corpus snippets (RW-002 v2 Item 2) ----
def test_risk_prospectus_boilerplate_high_risk_not_r5():
    text = (
        "# 易方达纯债债券型证券投资基金更新的招募说明书\n\n"
        "本基金不直接在二级市场买入股票、权证等权益类资产，也不参与一级市场新股申购和新股增发，"
        "同时不参与可转换债券投资。\n\n"
        "托管人内控：在全面控制的基础上，关注重要托管业务重要事项和高风险环节。\n"
        "合格境内机构投资者托管（QDII）资格。\n"
    )
    risk, basis = cm.infer_risk_level(text, "易方达纯债债券型证券投资基金-更新的招募说明书-20261130.pdf", "固收类")
    assert risk == "R2"
    assert basis and "纯债" in basis


def test_risk_equity_index_report_scope_keywords_not_r5():
    # investment-scope / market-commentary mentions of 科创板/创业板/杠杆/商品 must not trigger R5
    text = (
        "# 易方达沪深 300 交易型开放式指数发起式证券投资基金联\n\n# 2026 年第 3 季度报告\n\n"
        "创业板指在科技行情退潮下领跌。\n"
        "本基金可投资科创板股票，并利用股指期货的杠杆作用，另有商品消费相关表述。\n"
        "易方达中证海外中国互联网50(QDII-ETF) 为本公司旗下其他基金。\n"
        "<table><tr><td>基金简称</td><td colspan=\"3\">易方达沪深300ETF联接</td></tr></table>"
    )
    risk, basis = cm.infer_risk_level(
        text,
        "易方达沪深300ETF联接基金-2026年第3季度报告.pdf",
        "权益类",
        title="易方达沪深300交易型开放式指数发起式证券投资基金联接基金2026年第3季度报告",
        product_name="易方达沪深300交易型开放式指数发起式证券投资基金联接基金",
    )
    assert risk == "R4"
    assert basis == "产品类型为权益类"


def test_risk_consumer_equity_report_r4():
    text = (
        "# 易方达消费行业股票型证券投资基金\n\n2026 年第 3 季度报告\n\n"
        "代表成长风格的创业板指数跌 27.80%，私人部门继续去杠杆。"
        "报告期末持有可转债 205,763,250 元。\n"
        "<table><tr><td>基金简称</td><td>易方达消费行业股票</td></tr></table>"
    )
    risk, basis = cm.infer_risk_level(
        text,
        "易方达消费行业股票型证券投资基金-2026年第3季度报告.pdf",
        "权益类",
        title="易方达消费行业股票型证券投资基金2026年第3季度报告",
        product_name="易方达消费行业股票型证券投资基金",
    )
    assert risk == "R4"


def test_risk_qdii_overseas_fund_r5():
    text = (
        "# 易方达中证海外中国互联网 50 交易型开放式指数证券投资基金\n\n2026 年第 3 季度报告\n\n"
        "<table><tr><td>基金简称</td><td>易方达中证海外中国互联网50(QDII-ETF)</td></tr></table>"
    )
    risk, basis = cm.infer_risk_level(
        text,
        "易方达中国互联网50ETF-2026年第3季度报告.pdf",
        "权益类",
        title="易方达中证海外中国互联网50交易型开放式指数证券投资基金2026年第3季度报告",
        product_name="易方达中证海外中国互联网50交易型开放式指数证券投资基金",
    )
    assert risk == "R5"
    assert basis and "R5" not in basis


def test_risk_fixed_income_enhanced_and_convertible_bond_funds_are_r3():
    jian = "本基金的投资范围包括可转换债券(含分离型可转换债券)、股票、权证等权益类品种。"
    for text, filename in (
        ("易方达增强回报债券型证券投资基金", "易方达增强回报债券A-基金产品资料概要更新-20261130.pdf"),
        (jian, "易方达安心回报债券A-基金产品资料概要更新-20261130.pdf"),
        ("报告期末持有可转债 5,145,195 元。", "易方达安心回报债券型证券投资基金-2026年第3季度报告.pdf"),
    ):
        risk, _basis = cm.infer_risk_level(text, filename, "固收类")
        assert risk == "R3", filename


def test_risk_pure_bond_fund_consistent_r2():
    pure = "本基金不参与可转换债券投资，也不直接在二级市场买入股票。"
    for text, filename in (
        ("", "易方达纯债债券A-基金产品资料概要更新-20261130.pdf"),
        (pure, "易方达纯债债券型证券投资基金-2026年第3季度报告.pdf"),
        (pure + "关注高风险环节", "易方达纯债债券型证券投资基金-更新的招募说明书-20261130.pdf"),
    ):
        risk, _basis = cm.infer_risk_level(text, filename, "固收类")
        assert risk == "R2", filename


def test_risk_explicit_high_risk_statement_still_r5():
    risk, basis = cm.infer_risk_level("本产品属于高风险品种。", "某产品.pdf", "其他")
    assert risk == "R5" and basis
    risk, _ = cm.infer_risk_level("本基金为高风险等级产品。", "某基金.pdf", "混合类")
    assert risk == "R5"


# ---- catalogue / capability self-built markdown (RW-002 v2 Item 3) ----
CATALOG_MD = (
    "# 易方达基金智能客服 · 产品目录与能力说明\n\n"
    "> 本目录由本知识库依据公开披露的基金产品资料概要整理。风险等级为本知识库标注口径（R1 低风险 ～ R5 高风险）。\n\n"
    "| 序号 | 产品名称（基金全称） | 份额简称 | 产品类型 | 风险等级 | 已收录资料 |\n"
    "| --- | --- | --- | --- | --- | --- |\n"
    "| 1 | 易方达货币市场基金 | 易方达货币A | 现金管理类 | R1 | 招募说明书、产品资料概要 |\n"
    "| 8 | 易方达中证海外中国互联网50交易型开放式指数证券投资基金 | 易方达中国互联网50ETF | 权益类（QDII 指数） | R5 | 招募说明书 |\n"
)


def test_catalog_document_rule_outputs_manifest_values():
    meta = cm.extract_rule_metadata(CATALOG_MD, "易方达基金智能客服-产品目录与能力说明.md")
    assert meta["product_name"] == "易方达基金产品目录"
    assert meta["product_type"] == "其他"
    assert meta["risk_level"] == "未知"
    assert meta["source_type"] == "other"
    assert meta["effective_date"] == ""
    assert meta["title"] == "易方达基金智能客服产品目录与能力说明"
    assert meta["_catalog"] is True
    assert meta["_risk_basis"] is None


def test_catalog_document_detected_by_filename_or_h1():
    assert cm.is_catalog_document("# 随便的标题\n\n正文", "某公司-产品目录.md")
    assert cm.is_catalog_document("# 智能客服能力说明\n\n正文", "notes.md")
    assert not cm.is_catalog_document("# 易方达货币市场基金\n\n正文", "易方达货币市场基金-2026年第3季度报告.pdf")


def test_catalog_metadata_node_skips_llm_and_uses_rule_values(monkeypatch):
    out, events, minio, llm_calls = run_node(
        monkeypatch,
        CATALOG_MD,
        filename="易方达基金智能客服-产品目录与能力说明.md",
        llm={"product_name": "易方达基金智能客服", "product_type": "现金管理类", "risk_level": "R1", "source_type": "fund_prospectus"},
    )
    meta = out["metadata"]
    assert llm_calls == []  # LLM not consulted for self-built catalogue docs
    assert meta == {
        "title": "易方达基金智能客服产品目录与能力说明",
        "product_name": "易方达基金产品目录",
        "product_type": "其他",
        "risk_level": "未知",
        "effective_date": "",
        "source_type": "other",
    }
    assert out["warnings"] == []
    assert events == [("metadata", 40, "正在抽取文档元数据")]
    assert minio.puts[0]["key"] == "markdown/doc-42/normalized.md"


# ---- title / name repair from real MinerU heading artifacts ----
def test_title_joined_from_split_h1_fragments():
    md = "# 易方达货币市场基金（易方达货币A）基金产品资料\n\n# 概要更新\n\n编制日期：2026年11月16日"
    assert cm.extract_title(md, "x.pdf") == "易方达货币市场基金（易方达货币A）基金产品资料概要更新"


def test_title_and_product_name_repair_truncated_heading_from_body():
    md = (
        "# 易方达沪深 300 交易型开放式指数发起式证券投资基金联\n\n# 2026 年第 3 季度报告\n\n"
        "## §1 重要提示\n\n"
        "易方达沪深 300交易型开放式指数发起式证券投资基金联接基金累计净值增长率与业绩比较基准收益率的历史走势对比图\n"
    )
    rules = cm.extract_rule_metadata(md, "易方达沪深300ETF联接基金-2026年第3季度报告.pdf")
    assert rules["product_name"] == "易方达沪深300交易型开放式指数发起式证券投资基金联接基金"
    assert rules["title"] == "易方达沪深300交易型开放式指数发起式证券投资基金联接基金2026年第3季度报告"


def test_title_completed_from_filename_for_quarterly_report_with_h1_fund_name_only():
    md = "# 易方达纯债债券型证券投资基金\n\n2026 年第 3 季度报告\n\n报告送出日期：二〇二六年十月二十七日"
    rules = cm.extract_rule_metadata(md, "易方达纯债债券型证券投资基金-2026年第3季度报告.pdf")
    assert rules["title"] == "易方达纯债债券型证券投资基金2026年第3季度报告"
    assert rules["product_name"] == "易方达纯债债券型证券投资基金"
    assert rules["effective_date"] == "2026-10-27"


def test_product_name_normalizes_mineru_spaces():
    assert cm.normalize_name_spaces("易方达中证海外中国互联网 50 交易型开放式指数证券投资基金") == "易方达中证海外中国互联网50交易型开放式指数证券投资基金"
    assert cm.normalize_name_spaces("易方达增强回 报债券A") == "易方达增强回报债券A"


def test_title_rule_full_name_preferred_over_llm_short_name_title(monkeypatch):
    md = (
        "# 易方达沪深 300 交易型开放式指数发起式证券投资基金联\n\n# 2026 年第 3 季度报告\n\n"
        "## §1 重要提示\n\n"
        "易方达沪深 300交易型开放式指数发起式证券投资基金联接基金累计净值增长率与业绩比较基准收益率的历史走势对比图\n"
    )
    llm = {
        "title": "易方达沪深300ETF联接基金-2026年第3季度报告",
        "product_name": "易方达沪深300ETF联接基金",
        "product_type": "权益类",
        "risk_level": "R4",
        "effective_date": "2026-10-27",
        "source_type": "periodic_report",
    }
    out, _events, _minio, _calls = run_node(monkeypatch, md, filename="易方达沪深300ETF联接基金-2026年第3季度报告.pdf", llm=llm)
    meta = out["metadata"]
    assert meta["product_name"] == "易方达沪深300交易型开放式指数发起式证券投资基金联接基金"
    assert meta["title"] == "易方达沪深300交易型开放式指数发起式证券投资基金联接基金2026年第3季度报告"
    assert meta["risk_level"] == "R4"
    assert meta["effective_date"] == "2026-10-27"


def test_title_unrelated_llm_title_still_wins(monkeypatch):
    assert not cm._prefer_rule_title("LLM 标题", "易方达蓝筹精选混合型证券投资基金基金产品资料概要（更新）")
    assert cm._prefer_rule_title("易方达沪深300ETF联接基金-2026年第3季度报告", "易方达沪深300交易型开放式指数发起式证券投资基金联接基金2026年第3季度报告")


# --------------------------------------------------------------------- title punctuation normalization
ANXIN_RULE_TITLE = "易方达安心回报债券型证券投资基金2026年第3季度报告"


def test_prefer_rule_title_hyphenated_llm_title_uses_rule_title():
    assert cm._prefer_rule_title(
        "易方达安心回报债券型证券投资基金-2026年第3季度报告", ANXIN_RULE_TITLE
    ) is True


@pytest.mark.parametrize(
    "llm_title",
    [
        "易方达安心回报债券型证券投资基金-2026年第3季度报告",  # ASCII hyphen
        "易方达安心回报债券型证券投资基金—2026年第3季度报告",  # em dash
        "易方达安心回报债券型证券投资基金–2026年第3季度报告",  # en dash
        "易方达安心回报债券型证券投资基金－2026年第3季度报告",  # full-width hyphen
        "易方达安心回报债券型证券投资基金_2026年第3季度报告",  # underscore
        "易方达安心回报债券型证券投资基金 2026年第3季度报告",  # space
        "易方达安心回报债券型证券投资基金：2026年第3季度报告",  # full-width colon
        "易方达安心回报债券型证券投资基金: 2026年第3季度报告",  # ASCII colon
        "易方达安心回报债券型证券投资基金|2026年第3季度报告",  # ASCII pipe
        "易方达安心回报债券型证券投资基金｜2026年第3季度报告",  # full-width pipe
        "易方达安心回报债券型证券投资基金·2026年第3季度报告",  # middle dot
        "易方达安心回报债券型证券投资基金•2026年第3季度报告",  # bullet
        "易方达安心回报债券型证券投资基金，2026年第3季度报告",  # full-width comma
        "易方达安心回报债券型证券投资基金,2026年第3季度报告",  # ASCII comma
        "易方达安心回报债券型证券投资基金、2026年第3季度报告",  # enumeration comma
        "易方达安心回报债券型证券投资基金/2026年第3季度报告",  # slash
        "易方达安心回报债券型证券投资基金 - 2026年第3季度报告",  # spaced hyphen
        ANXIN_RULE_TITLE,  # identical
    ],
)
def test_prefer_rule_title_punctuation_only_variants(llm_title):
    assert cm._canonical_title(llm_title) == cm._canonical_title(ANXIN_RULE_TITLE)
    assert cm._prefer_rule_title(llm_title, ANXIN_RULE_TITLE) is True


def test_prefer_rule_title_canonical_prefix_truncation():
    # LLM only gives the fund full name (no report suffix) -> prefix of the rule title
    assert cm._prefer_rule_title("易方达安心回报债券型证券投资基金", ANXIN_RULE_TITLE) is True
    # LLM gives a truncated title ending with a separator
    assert cm._prefer_rule_title("易方达安心回报债券型证券投资基金-", ANXIN_RULE_TITLE) is True
    # LLM gives an abbreviated share short name + hyphen + document suffix (original rule kept)
    assert cm._prefer_rule_title(
        "易方达沪深300ETF联接基金-2026年第3季度报告",
        "易方达沪深300交易型开放式指数发起式证券投资基金联接基金2026年第3季度报告",
    ) is True


def test_canonical_title_keeps_brackets_and_content():
    assert cm._canonical_title("某基金-（更新）") == "某基金（更新）"
    assert cm._canonical_title("易方达纯债债券型证券投资基金（易方达纯债债券A）—基金产品资料概要更新") == (
        "易方达纯债债券型证券投资基金（易方达纯债债券A）基金产品资料概要更新"
    )
    # brackets are meaningful: "（更新）" must not be swallowed
    assert cm._canonical_title("某基金（更新）") != cm._canonical_title("某基金")
    assert cm._prefer_rule_title("某基金（更新）", "某基金") is False
    # unrelated titles still lose
    assert cm._prefer_rule_title("LLM 标题", ANXIN_RULE_TITLE) is False
    assert cm._prefer_rule_title("产品说明书", ANXIN_RULE_TITLE) is False
    # empty rule title never wins
    assert cm._prefer_rule_title(ANXIN_RULE_TITLE, "") is False
    assert cm._prefer_rule_title("", ANXIN_RULE_TITLE) is False


def test_merge_metadata_hyphenated_llm_title_keeps_rule_title():
    rule_meta = {
        "title": ANXIN_RULE_TITLE,
        "product_name": "易方达安心回报债券型证券投资基金",
        "product_type": "固收类",
        "risk_level": "R3",
        "effective_date": "2026-10-27",
        "source_type": "periodic_report",
    }
    llm_meta = {
        "title": "易方达安心回报债券型证券投资基金-2026年第3季度报告",
        "product_name": "易方达安心回报债券A",
        "product_type": "固收类",
        "risk_level": "R3",
        "effective_date": "2026-10-27",
        "source_type": "periodic_report",
    }
    merged = cm.merge_metadata(rule_meta, llm_meta, [])
    assert merged["title"] == ANXIN_RULE_TITLE
    assert "-" not in merged["title"]
    # other fields unchanged by this hardening
    assert merged["product_name"] == "易方达安心回报债券型证券投资基金"
    assert merged["risk_level"] == "R3"
    assert merged["effective_date"] == "2026-10-27"


def test_metadata_node_end_to_end_hyphenated_llm_title_uses_rule_title(monkeypatch):
    md = (
        "# 易方达安心回报债券型证券投资基金\n\n"
        "2026 年第 3 季度报告\n\n"
        "报告送出日期：二〇二六年十月二十七日\n\n"
        "基金简称 易方达安心回报债券，基金主代码 110027，本报告期末持有可转债 5,145,195 元。"
    )
    llm = {
        "title": "易方达安心回报债券型证券投资基金-2026年第3季度报告",
        "product_name": "易方达安心回报债券A",
        "product_type": "固收类",
        "risk_level": "R3",
        "effective_date": "2026-10-27",
        "source_type": "periodic_report",
    }
    out, _events, _minio, _calls = run_node(
        monkeypatch,
        md,
        filename="易方达安心回报债券型证券投资基金-2026年第3季度报告.pdf",
        llm=llm,
    )
    meta = out["metadata"]
    assert meta["title"] == ANXIN_RULE_TITLE  # rule title without hyphen (manifest wording)
    assert "-" not in meta["title"]
    assert meta["product_type"] == "固收类"
    assert meta["risk_level"] == "R3"
    assert meta["effective_date"] == "2026-10-27"
    assert meta["source_type"] == "periodic_report"
