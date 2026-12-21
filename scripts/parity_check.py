#!/usr/bin/env python3
"""Deterministic raw-HTML vs rendered-DOM parity checker (zero dependencies)."""

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _audit_io  # noqa: E402
import _contracts  # noqa: E402
import crawl_site as cs  # noqa: E402


def _extract_snapshot(html_text: str) -> dict[str, Any]:
    p = cs._PageParser()
    try:
        p.feed(html_text)
    except Exception:
        pass
    title = " ".join("".join(p.title_parts).split()) or None
    h1 = " ".join("".join(p.h1_parts).split()) or None
    schema_types, invalid_blocks, _ = cs._extract_schema_info(p.ld_json_chunks)
    main_words = len(re.findall(r"\b[\w'-]+\b", " ".join(p.word_chunks)))
    all_words = len(re.findall(r"\b[\w'-]+\b", " ".join(p.all_word_chunks)))
    words = main_words if main_words > 0 else all_words
    return {
        "title": title,
        "h1_first": h1,
        "meta_description": p.meta_desc,
        "canonical": p.canonical,
        "schema_types": schema_types,
        "schema_invalid_blocks": invalid_blocks,
        "ld_json_chunks": p.ld_json_chunks,
        "link_count": len(p.links),
        "word_count": words,
    }


def compare_raw_vs_rendered(raw_html: str, rendered_html: str) -> dict[str, Any]:
    raw = _extract_snapshot(raw_html)
    ren = _extract_snapshot(rendered_html)
    diffs: list[dict[str, Any]] = []

    for field in ("title", "h1_first", "meta_description", "canonical"):
        if raw[field] != ren[field]:
            missing_in_raw = raw[field] is None and ren[field] is not None
            diffs.append({
                "field": field,
                "raw": raw[field],
                "rendered": ren[field],
                "google_severity": "INFO",
                "non_js_severity": "WARN" if missing_in_raw else "INFO",
                "note": (
                    f"{field} injected client-side; Google renders JS, but non-JS crawlers/previews miss it."
                    if missing_in_raw
                    else f"{field} differs between raw HTML and rendered DOM."
                ),
            })

    raw_types = set(raw["schema_types"])
    ren_types = set(ren["schema_types"])
    if raw_types != ren_types:
        diffs.append({
            "field": "schema_types",
            "raw": sorted(raw_types),
            "rendered": sorted(ren_types),
            "js_only_types": sorted(ren_types - raw_types),
            "google_severity": "INFO",
            "non_js_severity": "INFO",
            "note": "Google states it reads dynamically injected JSON-LD; difference is informational for Google.",
        })

    if raw["word_count"] < 50 and ren["word_count"] >= 200:
        diffs.append({
            "field": "word_count",
            "raw": raw["word_count"],
            "rendered": ren["word_count"],
            "google_severity": "INFO",
            "non_js_severity": "WARN",
            "note": "Main content largely absent from raw HTML (client-side rendered shell).",
        })

    if raw["link_count"] == 0 and ren["link_count"] > 0:
        diffs.append({
            "field": "link_count",
            "raw": raw["link_count"],
            "rendered": ren["link_count"],
            "google_severity": "INFO",
            "non_js_severity": "WARN",
            "note": "Navigation/internal links appear only after JS execution.",
        })

    return _contracts.wrap_artifact(
        "parity_report",
        {
            "raw": {k: v for k, v in raw.items() if k != "ld_json_chunks"},
            "rendered": {k: v for k, v in ren.items() if k != "ld_json_chunks"},
            "rendered_ld_json_chunks": ren["ld_json_chunks"],
            "diff_count": len(diffs),
            "diffs": diffs,
            "summary": {
                "js_only_schema_types": sorted(ren_types - raw_types),
                "has_non_js_warnings": any(d["non_js_severity"] == "WARN" for d in diffs),
            },
        },
    )


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Compare raw HTML vs rendered DOM HTML deterministically.")
    ap.add_argument("--raw", required=True, help="Path to raw HTTP response HTML")
    ap.add_argument("--rendered", required=True, help="Path to rendered DOM HTML (from browser tool)")
    ap.add_argument("--out", help="Optional JSON output path")
    ap.add_argument("--allow-outside", action="store_true")
    args = ap.parse_args(argv)

    raw_p = Path(args.raw)
    ren_p = Path(args.rendered)
    if not raw_p.is_file() or not ren_p.is_file():
        _audit_io.emit_error(_audit_io.EXIT_BAD_INPUT, "Both --raw and --rendered HTML files must exist.")
        return _audit_io.EXIT_BAD_INPUT

    report = compare_raw_vs_rendered(
        raw_p.read_text(encoding="utf-8", errors="replace"),
        ren_p.read_text(encoding="utf-8", errors="replace"),
    )
    payload = json.dumps(report, indent=2) + "\n"
    if args.out:
        _audit_io.write_confined(args.out, payload, allow_outside=args.allow_outside)
    else:
        print(payload, end="")
    return _audit_io.EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
