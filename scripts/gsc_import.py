#!/usr/bin/env python3
"""Zero-dependency Google Search Console CSV importer (Queries.csv / Pages.csv)."""

import argparse
import csv
import json
import statistics
import sys
from pathlib import Path


def _parse_float(val: str) -> float:
    cleaned = str(val or "").strip().replace(",", "").rstrip("%")
    try:
        return float(cleaned)
    except ValueError:
        return 0.0


def analyze_gsc_csv(csv_path: Path, brand_term: str | None = None) -> dict:
    with csv_path.open("r", encoding="utf-8-sig", newline="") as fh:
        reader = csv.DictReader(fh)
        rows = list(reader)

    if not rows:
        return {"source_file": str(csv_path), "row_count": 0, "striking_distance": [], "low_ctr_opportunities": [], "top_non_branded": []}

    cols = {k.lower().strip(): k for k in rows[0].keys() if k}
    key_col = cols.get("top queries") or cols.get("query") or cols.get("top pages") or cols.get("page") or next(iter(rows[0].keys()))
    clicks_col = cols.get("clicks", "")
    impr_col = cols.get("impressions", "")
    ctr_col = cols.get("ctr", "")
    pos_col = cols.get("position", "")
    is_page_export = "page" in key_col.lower()

    parsed = []
    for r in rows:
        item = str(r.get(key_col, "")).strip()
        if not item:
            continue
        impr = _parse_float(r.get(impr_col, "0"))
        clicks = _parse_float(r.get(clicks_col, "0"))
        raw_ctr = r.get(ctr_col, "")
        ctr_pct = _parse_float(raw_ctr) if "%" in str(raw_ctr) else (_parse_float(raw_ctr) * 100 if _parse_float(raw_ctr) <= 1.0 and ctr_col else _parse_float(raw_ctr))
        pos = _parse_float(r.get(pos_col, "0"))
        parsed.append({"item": item, "clicks": int(clicks), "impressions": int(impr), "ctr_pct": round(ctr_pct, 2), "position": round(pos, 1)})

    top10_ctrs = [x["ctr_pct"] for x in parsed if 0 < x["position"] <= 10 and x["impressions"] >= 20]
    median_ctr = statistics.median(top10_ctrs) if top10_ctrs else 0.0
    brand_low = (brand_term or "").strip().lower()

    striking = sorted(
        [x for x in parsed if 8.0 <= x["position"] <= 20.0 and x["impressions"] >= 20],
        key=lambda x: -x["impressions"],
    )[:20]

    low_ctr = sorted(
        [x for x in parsed if 0 < x["position"] <= 10 and x["impressions"] >= 50 and x["ctr_pct"] < median_ctr],
        key=lambda x: -x["impressions"],
    )[:20]

    non_branded = sorted(
        [x for x in parsed if not brand_low or brand_low not in x["item"].lower()],
        key=lambda x: -x["impressions"],
    )[:20]

    return {
        "source_file": csv_path.name,
        "export_type": "pages" if is_page_export else "queries",
        "row_count": len(parsed),
        "top10_median_ctr_pct": round(median_ctr, 2),
        "brand_filter": brand_term,
        "striking_distance_pos_8_20": striking,
        "low_ctr_opportunities": low_ctr,
        "top_non_branded": non_branded,
    }


def render_markdown(data: dict) -> str:
    lines = [
        f"# Search Console Insights ({data.get('source_file', '')})",
        "",
        f"- **Export Type:** `{data.get('export_type')}` | **Rows:** `{data.get('row_count')}` | **Top-10 Median CTR:** `{data.get('top10_median_ctr_pct')}%`",
        "",
        "## Striking-Distance Opportunities (Positions 8–20)",
        "",
        "| Item | Impressions | Clicks | CTR | Position |",
        "| :--- | :--- | :--- | :--- | :--- |",
    ]
    for x in data.get("striking_distance_pos_8_20", []):
        lines.append(f"| `{x['item']}` | {x['impressions']} | {x['clicks']} | {x['ctr_pct']}% | {x['position']} |")
    lines += [
        "",
        "## High-Impression, Low-CTR Title Opportunities (Pos 1–10)",
        "",
        "| Item | Impressions | Clicks | CTR | Position |",
        "| :--- | :--- | :--- | :--- | :--- |",
    ]
    for x in data.get("low_ctr_opportunities", []):
        lines.append(f"| `{x['item']}` | {x['impressions']} | {x['clicks']} | {x['ctr_pct']}% | {x['position']} |")
    lines.append("")
    return "\n".join(lines)


def main() -> int:
    ap = argparse.ArgumentParser(description="Analyze Google Search Console CSV export (Queries.csv / Pages.csv).")
    ap.add_argument("csv_file", help="Path to GSC CSV export")
    ap.add_argument("--brand", help="Optional brand term to separate branded vs non-branded queries")
    ap.add_argument("--out", help="Optional JSON output path")
    ap.add_argument("--markdown", help="Optional Markdown summary path")
    args = ap.parse_args()

    result = analyze_gsc_csv(Path(args.csv_file), brand_term=args.brand)
    if args.markdown:
        Path(args.markdown).write_text(render_markdown(result), encoding="utf-8")
    payload = json.dumps(result, indent=2)
    if args.out:
        Path(args.out).write_text(payload + "\n", encoding="utf-8")
    else:
        print(payload)
    return 0


if __name__ == "__main__":
    sys.exit(main())
