#!/usr/bin/env python3
"""Zero-dependency Google Search Console CSV importer (Queries.csv / Pages.csv)."""

import argparse
import csv
import json
import re
import statistics
import sys
from pathlib import Path

# Search Console exports are localized. Known header names are matched case-insensitively; anything else
# falls back to the fixed export column order (key, Clicks, Impressions, CTR, Position) with a warning.
HEADER_ALIASES = {
    "key_query": {"top queries", "query", "queries", "häufigste suchanfragen", "requêtes les plus fréquentes",
                  "consultas principales", "query principali", "principais consultas", "top zoekopdrachten"},
    "key_page": {"top pages", "page", "pages", "seiten", "pages les plus fréquentées", "páginas principales",
                 "pagine principali", "páginas principais", "toppagina's"},
    "clicks": {"clicks", "klicks", "clics", "clic", "clique", "cliques", "kliks"},
    "impressions": {"impressions", "impressionen", "impresiones", "impressioni", "impressões", "vertoningen"},
    "ctr": {"ctr", "ctr (%)", "taux de clics", "porcentaje de clics", "percentuale di clic", "taxa de cliques"},
    "position": {"position", "posición", "posizione", "posição", "positie"},
}

# Position buckets used so a #1 result is never judged against the CTR of a #9 result.
CTR_BUCKETS = ((1, 1), (2, 2), (3, 3), (4, 5), (6, 10))
MIN_ROWS_PER_BUCKET = 5
LOW_CTR_RATIO = 0.7  # flag when CTR < 70% of the bucket median


def _num_decimal(val: object) -> float:
    """Parse CTR/position, accepting '1.5%', '1,5%' (decimal comma) and '0.015'."""
    text = str(val or "").strip().rstrip("%").strip().replace("\u00a0", "").replace(" ", "")
    if "," in text and "." not in text:
        text = text.replace(",", ".")
    else:
        text = text.replace(",", "")
    try:
        return float(text)
    except ValueError:
        return 0.0


def _num_count(val: object) -> int:
    """Parse clicks/impressions: digits only, so '1,500', '1.500' and '1 500' all mean 1500."""
    digits = re.sub(r"[^\d]", "", str(val or ""))
    return int(digits) if digits else 0


def _md_cell(text: str, limit: int = 120) -> str:
    """Make arbitrary query/URL text safe inside a Markdown table cell."""
    clean = re.sub(r"\s+", " ", str(text)).replace("|", "\\|").replace("`", "'")
    clean = clean.replace("<", "&lt;").replace(">", "&gt;")
    return clean[:limit] + ("…" if len(clean) > limit else "")


def _map_columns(fieldnames: list[str]) -> tuple[dict[str, str], list[str]]:
    """Return ({role: header}, warnings)."""
    warnings: list[str] = []
    lowered = {(h or "").strip().lower(): h for h in fieldnames if h}
    mapping: dict[str, str] = {}
    for role, names in HEADER_ALIASES.items():
        for name in names:
            if name in lowered:
                mapping.setdefault(role.replace("key_query", "key").replace("key_page", "key"), lowered[name])
                if role == "key_page":
                    mapping["is_page"] = "1"
                break
    required = {"key", "clicks", "impressions", "ctr", "position"}
    if required <= set(mapping):
        return mapping, warnings
    cols = [h for h in fieldnames if h]
    if len(cols) == 5:
        mapping = {"key": cols[0], "clicks": cols[1], "impressions": cols[2], "ctr": cols[3], "position": cols[4]}
        warnings.append(
            "columns_assumed_by_position: headers not recognized, assumed order "
            f"[key, clicks, impressions, CTR, position] from {cols!r}"
        )
        return mapping, warnings
    raise ValueError(
        f"Unrecognized Search Console columns {cols!r}. Expected 5 columns "
        "(query/page, clicks, impressions, CTR, position) or known localized headers."
    )


def _bucket_medians(parsed: list[dict]) -> dict[tuple[int, int], float]:
    medians: dict[tuple[int, int], float] = {}
    for lo, hi in CTR_BUCKETS:
        vals = [x["ctr_pct"] for x in parsed if lo <= x["position"] < hi + 1 and x["impressions"] >= 20]
        if len(vals) >= MIN_ROWS_PER_BUCKET:
            medians[(lo, hi)] = statistics.median(vals)
    return medians


def analyze_gsc_csv(csv_path: Path, brand_term: str | None = None) -> dict:
    with csv_path.open("r", encoding="utf-8-sig", newline="") as fh:
        reader = csv.DictReader(fh)
        rows = list(reader)
        fieldnames = list(reader.fieldnames or [])

    empty = {
        "source_file": csv_path.name,
        "row_count": 0,
        "warnings": [],
        "striking_distance_pos_8_20": [],
        "low_ctr_opportunities": [],
        "top_non_branded": [],
    }
    if not rows:
        return empty

    cols, warnings = _map_columns(fieldnames)
    parsed: list[dict] = []
    for r in rows:
        item = str(r.get(cols["key"], "")).strip()
        if not item:
            continue
        parsed.append(
            {
                "item": item,
                "clicks": _num_count(r.get(cols["clicks"])),
                "impressions": _num_count(r.get(cols["impressions"])),
                "ctr_pct": round(_ctr_to_pct(r.get(cols["ctr"])), 2),
                "position": round(_num_decimal(r.get(cols["position"])), 1),
            }
        )

    medians = _bucket_medians(parsed)
    brand_low = (brand_term or "").strip().lower()

    striking = sorted(
        (x for x in parsed if 8.0 <= x["position"] <= 20.0 and x["impressions"] >= 20),
        key=lambda x: -x["impressions"],
    )[:20]

    low_ctr: list[dict] = []
    for x in parsed:
        if not (0 < x["position"] < 11) or x["impressions"] < 50:
            continue
        pos = int(x["position"])
        bucket = next(((lo, hi) for lo, hi in CTR_BUCKETS if lo <= pos <= hi), None)
        med = medians.get(bucket) if bucket else None
        if med and x["ctr_pct"] < med * LOW_CTR_RATIO:
            low_ctr.append({**x, "bucket_median_ctr_pct": round(med, 2)})
    low_ctr = sorted(low_ctr, key=lambda x: -x["impressions"])[:20]
    if not medians:
        warnings.append(f"low_ctr_skipped: no position bucket had >= {MIN_ROWS_PER_BUCKET} rows with 20+ impressions")

    non_branded = sorted(
        (x for x in parsed if not brand_low or brand_low not in x["item"].lower()),
        key=lambda x: -x["impressions"],
    )[:20]

    return {
        "source_file": csv_path.name,
        "export_type": "pages" if cols.get("is_page") or "page" in cols["key"].lower() else "queries",
        "row_count": len(parsed),
        "warnings": warnings,
        "ctr_benchmark_median_pct_by_position": {
            (f"{lo}" if lo == hi else f"{lo}-{hi}"): round(v, 2) for (lo, hi), v in medians.items()
        },
        "brand_filter": brand_term,
        "striking_distance_pos_8_20": striking,
        "low_ctr_opportunities": low_ctr,
        "top_non_branded": non_branded,
    }


def _ctr_to_pct(raw: object) -> float:
    """GSC exports CTR as '3.2%'; tolerate bare fractions like 0.032."""
    text = str(raw or "")
    value = _num_decimal(text)
    if "%" in text:
        return value
    return value * 100 if 0 < value <= 1.0 else value


def render_markdown(data: dict) -> str:
    lines = [
        f"# Search Console Insights ({_md_cell(data.get('source_file', ''))})",
        "",
        f"- **Export Type:** `{data.get('export_type')}` | **Rows:** `{data.get('row_count')}`",
    ]
    for w in data.get("warnings", []):
        lines.append(f"- **Warning:** {_md_cell(w, 300)}")
    header = ["", "| Item | Impressions | Clicks | CTR | Position |", "| :--- | ---: | ---: | ---: | ---: |"]
    lines += ["", "## Striking-Distance Opportunities (Positions 8–20)"] + header
    for x in data.get("striking_distance_pos_8_20", []):
        lines.append(f"| {_md_cell(x['item'])} | {x['impressions']} | {x['clicks']} | {x['ctr_pct']}% | {x['position']} |")
    lines += ["", "## High-Impression, Low-CTR Title Opportunities (Pos 1–10, vs. same-position median)"] + header
    for x in data.get("low_ctr_opportunities", []):
        lines.append(
            f"| {_md_cell(x['item'])} | {x['impressions']} | {x['clicks']} | {x['ctr_pct']}% "
            f"(median {x.get('bucket_median_ctr_pct')}%) | {x['position']} |"
        )
    lines.append("")
    return "\n".join(lines)


def main() -> int:
    ap = argparse.ArgumentParser(description="Analyze Google Search Console CSV export (Queries.csv / Pages.csv).")
    ap.add_argument("csv_file", help="Path to GSC CSV export")
    ap.add_argument("--brand", help="Optional brand term to separate branded vs non-branded queries")
    ap.add_argument("--out", help="Optional JSON output path")
    ap.add_argument("--markdown", help="Optional Markdown summary path")
    args = ap.parse_args()

    try:
        result = analyze_gsc_csv(Path(args.csv_file), brand_term=args.brand)
    except ValueError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    if args.markdown:
        Path(args.markdown).write_text(render_markdown(result), encoding="utf-8")
    payload = json.dumps(result, indent=2, ensure_ascii=False)
    if args.out:
        Path(args.out).write_text(payload + "\n", encoding="utf-8")
    else:
        print(payload)
    return 0


if __name__ == "__main__":
    sys.exit(main())
