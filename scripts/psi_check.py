#!/usr/bin/env python3
"""Optional zero-dependency Google PageSpeed Insights / CrUX field-data fetcher."""

import argparse
import json
import os
import sys
import time
import urllib.parse
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import preflight_check as pc  # noqa: E402

PSI_ENDPOINT = "https://www.googleapis.com/pagespeedonline/v5/runPagespeed"


def parse_psi_response(raw: dict, strategy: str) -> dict:
    loading = raw.get("loadingExperience") or {}
    origin_loading = raw.get("originLoadingExperience") or {}
    metrics_src = loading if loading.get("metrics") else origin_loading
    origin_fallback = not bool(loading.get("metrics")) and bool(origin_loading.get("metrics"))
    metrics = metrics_src.get("metrics") or {}

    def pick(key: str) -> dict | None:
        m = metrics.get(key)
        if not isinstance(m, dict):
            return None
        return {"percentile": m.get("percentile"), "category": m.get("category")}

    lh = raw.get("lighthouseResult") or {}
    audits = lh.get("audits") or {}
    cats = lh.get("categories") or {}
    return {
        "strategy": strategy,
        "status": "ok",
        "field_data_available": bool(metrics),
        "origin_fallback": origin_fallback,
        "crux_field_metrics": {
            "LCP_ms": pick("LARGEST_CONTENTFUL_PAINT_MS"),
            "INP_ms": pick("INTERACTION_TO_NEXT_PAINT"),
            "CLS": pick("CUMULATIVE_LAYOUT_SHIFT_SCORE"),
            "FCP_ms": pick("FIRST_CONTENTFUL_PAINT_MS"),
            "TTFB_ms": pick("EXPERIMENTAL_TIME_TO_FIRST_BYTE"),
        },
        "lab_scores": {
            "performance": round((cats.get("performance") or {}).get("score", 0) * 100)
            if (cats.get("performance") or {}).get("score") is not None
            else None,
            "seo": round((cats.get("seo") or {}).get("score", 0) * 100)
            if (cats.get("seo") or {}).get("score") is not None
            else None,
            "accessibility": round((cats.get("accessibility") or {}).get("score", 0) * 100)
            if (cats.get("accessibility") or {}).get("score") is not None
            else None,
        },
        "lab_cwv_display": {
            "LCP": (audits.get("largest-contentful-paint") or {}).get("displayValue"),
            "TBT": (audits.get("total-blocking-time") or {}).get("displayValue"),
            "CLS": (audits.get("cumulative-layout-shift") or {}).get("displayValue"),
        },
    }


def _redact(text: str, secret: str) -> str:
    return text.replace(secret, "***") if secret else text


def fetch_psi(url: str, api_key: str | None = None, strategy: str = "mobile") -> dict:
    key = api_key or os.environ.get("PSI_API_KEY", "").strip()
    if not key:
        return {
            "url": url,
            "strategy": strategy,
            "status": "unconfigured",
            "field_data_available": False,
            "note": "No PSI_API_KEY / --api-key supplied; CrUX field metrics remain [REQUIRES ACCESS].",
        }
    query = urllib.parse.urlencode({"url": url, "strategy": strategy, "key": key, "category": "performance"})
    res: dict = {}
    for attempt in range(3):
        res = pc.safe_open(f"{PSI_ENDPOINT}?{query}", max_bytes=2_000_000, timeout=45, max_hops=3)
        if res.get("ok") or res.get("status") not in (429, 500, 502, 503, 504):
            break
        time.sleep(min(20.0, 2.0 * (2**attempt)))
    if not res.get("ok"):
        return {
            "url": url,
            "strategy": strategy,
            "status": "error",
            "field_data_available": False,
            "error": res.get("error"),
            "http_status": res.get("status"),
            "detail": _redact(res.get("error_body", ""), key)[:500],
        }
    try:
        data = json.loads(res["body"])
    except Exception as e:
        return {"url": url, "strategy": strategy, "status": "error", "error": f"invalid_json:{e}"}
    out = parse_psi_response(data, strategy)
    out["url"] = url
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description="Optional Google PageSpeed Insights / CrUX field-data check.")
    ap.add_argument("url", help="Target public URL")
    ap.add_argument("--api-key", help="Google PSI API key (prefer the PSI_API_KEY env var: flags leak via shell history and `ps`)")
    ap.add_argument("--strategy", choices=("mobile", "desktop"), default="mobile")
    ap.add_argument("--out", help="Optional JSON output path")
    args = ap.parse_args()
    if args.api_key:
        print("warning: --api-key is visible in shell history and process lists; prefer PSI_API_KEY.", file=sys.stderr)

    result = fetch_psi(pc.normalize_url(args.url), api_key=args.api_key, strategy=args.strategy)
    payload = json.dumps(result, indent=2)
    if args.out:
        Path(args.out).write_text(payload + "\n", encoding="utf-8")
    else:
        print(payload)
    return 0


if __name__ == "__main__":
    sys.exit(main())
