"""Build the static administrative-division lookup used by weather tooling.

Source: modood/Administrative-divisions-of-China ``dist/pca-code.json`` (open data, MIT).
Output: ``utils/data/admin_divisions.json`` with:
  - cities: {city_name: province_name}
  - districts: {district_name: [city_name, ...]}   (duplicates keep every owning city)
  - municipalities: [北京市, 天津市, 上海市, 重庆市]
  - provinces: [province_name, ...]

Usage:
  uv run python scripts/build_admin_divisions.py [--source <local pca-code.json>]
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

SOURCE_URL = "https://cdn.jsdelivr.net/gh/modood/Administrative-divisions-of-China@master/dist/pca-code.json"
OUT_PATH = REPO_ROOT / "utils" / "data" / "admin_divisions.json"
MUNICIPALITIES = {"北京市", "天津市", "上海市", "重庆市"}


def build(data: list[dict]) -> dict:
    cities: dict[str, str] = {}
    districts: dict[str, list[str]] = {}
    provinces: list[str] = []

    def add_district(area_name: str, city_name: str) -> None:
        if not area_name:
            return
        owners = districts.setdefault(area_name, [])
        if city_name not in owners:
            owners.append(city_name)

    for prov in data:
        pname = prov.get("name", "")
        if not pname:
            continue
        provinces.append(pname)
        is_municipality = pname in MUNICIPALITIES
        for city in prov.get("children", []) or []:
            cname = city.get("name", "")
            cchildren = city.get("children", []) or []
            if is_municipality:
                # Province-level municipality: city canonical name = municipality name (北京市/上海市/…)
                cities.setdefault(pname, pname)
                for area in cchildren:
                    add_district(area.get("name", ""), pname)
                continue
            if "直辖县级" in cname:
                # Directly-administered county-level cities under a province (e.g. 仙桃市)
                for sub in cchildren:
                    sname = sub.get("name", "")
                    if not sname:
                        continue
                    cities.setdefault(sname, pname)
                    for area in sub.get("children", []) or []:
                        add_district(area.get("name", ""), sname)
                continue
            if not cname or cname in ("市辖区", "县"):
                # Some provinces list county-level divisions directly under 省直辖… handled above
                for area in cchildren:
                    add_district(area.get("name", ""), pname)
                continue
            cities.setdefault(cname, pname)
            for area in cchildren:
                add_district(area.get("name", ""), cname)

    return {
        "source": "modood/Administrative-divisions-of-China dist/pca-code.json (open data, MIT)",
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%d"),
        "municipalities": sorted(MUNICIPALITIES),
        "provinces": provinces,
        "cities": dict(sorted(cities.items())),
        "districts": {k: sorted(v) for k, v in sorted(districts.items())},
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Build utils/data/admin_divisions.json")
    parser.add_argument("--source", default="", help="local pca-code.json (downloads from jsDelivr if omitted)")
    args = parser.parse_args()

    if args.source:
        raw = json.loads(Path(args.source).read_text(encoding="utf-8"))
    else:
        import requests

        resp = requests.get(SOURCE_URL, timeout=30)
        resp.raise_for_status()
        raw = resp.json()

    out = build(raw)
    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUT_PATH.write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    dup = sum(1 for v in out["districts"].values() if len(v) > 1)
    print(f"wrote {OUT_PATH} | cities={len(out['cities'])} districts={len(out['districts'])} ambiguous_districts={dup} bytes={OUT_PATH.stat().st_size}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
