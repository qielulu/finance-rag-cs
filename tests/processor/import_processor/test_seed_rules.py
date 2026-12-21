"""Offline checks of metadata rules and chunking against the real seed corpus (no network)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from processor.import_processor.nodes import a_parse, b_clean, c_metadata as cm, d_chunk

REPO_ROOT = Path(__file__).resolve().parents[3]
SEED_DIR = REPO_ROOT / "data" / "seed"
MANIFEST = SEED_DIR / "manifest.json"

# 浦银理财说明书 has no type/risk keywords in its file name; its type is determined from
# the body text (covered by the LLM/integration path), so it is excluded from the
# filename-only rule assertion.
BODY_DEPENDENT = {"浦银理财多季鑫封闭式117号理财产品说明书.pdf"}


def _manifest_items():
    return json.loads(MANIFEST.read_text(encoding="utf-8"))["items"]


def test_seed_corpus_present():
    items = _manifest_items()
    assert len(items) == 23
    for it in items:
        assert (SEED_DIR / it["file"]).exists(), it["file"]


@pytest.mark.parametrize("item", [it for it in _manifest_items() if it["file"] not in BODY_DEPENDENT], ids=lambda it: it["file"][:24])
def test_rules_match_manifest_from_title_and_filename(item):
    title = item["title"]
    filename = item["file"]
    rules = cm.extract_rule_metadata(f"# {title}\n\n", filename)
    assert rules["product_name"] == item["product_name"]
    assert rules["product_type"] == item["product_type"]
    assert rules["risk_level"] == item["risk_level"]
    assert rules["source_type"] == item["source_type"]


@pytest.mark.parametrize("ext", ["md", "txt"])
def test_seed_md_txt_decode_clean_metadata_and_chunk(ext):
    path = SEED_DIR / f"天弘余额宝货币市场基金-基金产品资料概要(更新)-20260626.{ext}"
    raw = path.read_bytes()
    text = a_parse.decode_text(raw)
    assert "天弘余额宝货币市场基金" in text
    cleaned = b_clean.clean_markdown(text)
    rules = cm.extract_rule_metadata(cleaned, f"天弘余额宝货币市场基金-基金产品资料概要(更新)-20260626.{ext}")
    assert rules["product_name"] == "天弘余额宝货币市场基金"
    assert rules["product_type"] == "现金管理类"
    assert rules["risk_level"] == "R1"
    assert rules["source_type"] == "fund_summary"
    assert rules["effective_date"] == "2026-06-26"
    chunks = d_chunk.chunk_markdown(cleaned, "seed-doc", f"x.{ext}", {k: v for k, v in rules.items() if not k.startswith("_")})
    assert len(chunks) >= 2
    assert [c["chunk_index"] for c in chunks] == list(range(len(chunks)))
    assert all(c["char_count"] <= 1200 for c in chunks)
    joined = "\n".join(c["text"] for c in chunks)
    for fact in ("0.30%", "0.07%", "000198", "2026年06月26日"):
        assert fact in joined
