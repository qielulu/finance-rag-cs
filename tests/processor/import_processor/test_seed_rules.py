"""Offline checks of metadata rules and chunking against the seed corpus (no network).

Manifest v2 (direction C): 8 E Fund products + 1 self-built catalogue markdown.
The manifest is the source of truth for corpus size; nothing here hardcodes a count.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from processor.import_processor.nodes import a_parse, b_clean, c_metadata as cm, d_chunk

REPO_ROOT = Path(__file__).resolve().parents[3]
SEED_DIR = REPO_ROOT / "data" / "seed"
MANIFEST = SEED_DIR / "manifest.json"

CATALOG_FILE = "易方达基金智能客服-产品目录与能力说明.md"

# Items whose expected metadata cannot be derived from the manifest title + filename
# alone and therefore need body text (or the real seed file) for verification:
#   * the catalogue markdown runs the dedicated catalogue rule (checked with the real file below);
#   * 易方达安心回报 is a secondary-market bond fund (R3) — recognised from body wording
#     such as 可转换债券 (checked with real-corpus snippets below).
BODY_DEPENDENT = {
    CATALOG_FILE,
    "易方达安心回报债券A-基金产品资料概要更新-20261130.pdf",
    "易方达安心回报债券型证券投资基金-2026年第3季度报告.pdf",
}


def _manifest_items() -> list[dict]:
    return json.loads(MANIFEST.read_text(encoding="utf-8"))["items"]


def _rule_metadata(md: str, filename: str) -> dict:
    raw = cm.extract_rule_metadata(md, filename)
    return {k: v for k, v in raw.items() if not k.startswith("_")}


def test_seed_corpus_present():
    items = _manifest_items()
    actual = sorted(p.name for p in SEED_DIR.iterdir() if p.is_file() and p.name != "manifest.json")
    assert len(items) > 0
    assert len(items) == len(actual)
    assert sorted(it["file"] for it in items) == actual


def test_body_dependent_entries_exist_in_manifest():
    files = {it["file"] for it in _manifest_items()}
    assert BODY_DEPENDENT <= files
    # everything in the manifest is either covered by title/filename rules or listed as body-dependent
    assert len(files - BODY_DEPENDENT) > 0


@pytest.mark.parametrize(
    "item",
    [it for it in _manifest_items() if it["file"] not in BODY_DEPENDENT],
    ids=lambda it: it["file"][:24],
)
def test_rules_match_manifest_from_title_and_filename(item):
    md = f"# {item['title']}\n\n"
    meta = _rule_metadata(md, item["file"])
    assert meta["product_name"] == item["product_name"]
    assert meta["product_type"] == item["product_type"]
    assert meta["risk_level"] == item["risk_level"]
    assert meta["source_type"] == item["source_type"]


def test_body_dependent_anxin_summary_and_report_rules():
    snippet = "本基金的投资范围包括可转换债券(含分离型可转换债券)、股票、权证等权益类品种。"
    expected = {it["file"]: it for it in _manifest_items()}
    for filename, body in (
        ("易方达安心回报债券A-基金产品资料概要更新-20261130.pdf", snippet),
        ("易方达安心回报债券型证券投资基金-2026年第3季度报告.pdf", "报告期末持有可转债 5,145,195 元。"),
    ):
        item = expected[filename]
        meta = _rule_metadata(f"# {item['title']}\n\n{body}", filename)
        assert meta["product_name"] == item["product_name"]
        assert meta["product_type"] == item["product_type"] == "固收类"
        assert meta["risk_level"] == item["risk_level"] == "R3"
        assert meta["source_type"] == item["source_type"]


def test_catalog_seed_md_decode_clean_metadata_and_chunk():
    path = SEED_DIR / CATALOG_FILE
    expected = next(it for it in _manifest_items() if it["file"] == CATALOG_FILE)
    text = a_parse.decode_text(path.read_bytes())
    cleaned = b_clean.clean_markdown(text)
    rules = _rule_metadata(cleaned, CATALOG_FILE)
    assert rules["title"] == expected["title"]
    assert rules["product_name"] == expected["product_name"] == "易方达基金产品目录"
    assert rules["product_type"] == expected["product_type"] == "其他"
    assert rules["risk_level"] == expected["risk_level"] == "未知"
    assert rules["source_type"] == expected["source_type"] == "other"
    assert rules["effective_date"] == ""
    chunks = d_chunk.chunk_markdown(cleaned, "seed-catalog", CATALOG_FILE, rules)
    assert len(chunks) >= 1
    assert [c["chunk_index"] for c in chunks] == list(range(len(chunks)))
    assert all(c["char_count"] <= 1200 for c in chunks)
    joined = "\n".join(c["text"] for c in chunks)
    for fact in ("110006", "513050", "易方达安心回报债券型证券投资基金", "QDII"):
        assert fact in joined


SYNTHETIC_TXT = (
    "易方达货币市场基金基金产品资料概要（更新）\n\n"
    "编制日期：2026年11月16日\n"
    "送出日期：2026年11月18日\n\n"
    "基金类型：货币市场基金\n\n"
    "管理费 0.30%，托管费 0.07%。\n\n"
    + "本基金为货币市场基金，其预期收益和风险均低于债券型基金、混合型基金及股票型基金。" * 4
)


def test_synthetic_gb18030_txt_decode_clean_metadata_and_chunk():
    """Seed corpus has no .txt anymore; use an offline synthetic GB18030 sample."""
    raw = SYNTHETIC_TXT.encode("gb18030")
    with pytest.raises(UnicodeDecodeError):
        raw.decode("utf-8-sig")
    text = a_parse.decode_text(raw)
    cleaned = b_clean.clean_markdown(text)
    meta = _rule_metadata(cleaned, "易方达货币市场基金-基金产品资料概要更新-20261118.txt")
    assert meta["product_name"] == "易方达货币市场基金"
    assert meta["product_type"] == "现金管理类"
    assert meta["risk_level"] == "R1"
    assert meta["source_type"] == "fund_summary"
    assert meta["effective_date"] == "2026-11-18"
    chunks = d_chunk.chunk_markdown(cleaned, "syn-txt", "sample.txt", meta)
    assert len(chunks) >= 1
    assert all(c["char_count"] <= 1200 for c in chunks)
    joined = "\n".join(c["text"] for c in chunks)
    for fact in ("0.30%", "0.07%", "2026年11月18日"):
        assert fact in joined
