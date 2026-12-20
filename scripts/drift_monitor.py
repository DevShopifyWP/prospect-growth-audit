#!/usr/bin/env python3
"""Zero-dependency baseline snapshot & regression drift monitor for weekly agency audits."""

import argparse
import datetime
import json
import re
import sys
import urllib.parse
from pathlib import Path


SEVERITY_ORDER = {"CRITICAL": 0, "WARNING": 1, "INFO": 2}
SECURITY_HEADERS = [
    "strict-transport-security",
    "x-content-type-options",
    "x-frame-options",
    "referrer-policy",
]
AI_SEARCH_BOTS = ["Bingbot", "Applebot", "OAI-SearchBot", "ChatGPT-User", "Claude-SearchBot", "PerplexityBot"]
HIGH_SIGNAL_SCHEMA = {"Product", "Offer", "Organization", "LocalBusiness", "MerchantReturnPolicy", "ShippingService"}
TRACKED_CRAWL_CRITICAL = ("broken_internal_links", "error_pages_4xx_5xx", "invalid_json_ld_pages", "staging_schema_pages")
TRACKED_CRAWL_WARNING = ("duplicate_titles", "missing_meta_descriptions", "thin_pages_under_200_words", "robots_blocked_sitemap_urls")


def clean_domain_key(preflight: dict, audits_root: Path | None = None) -> str:
    """Return a path-traversal-safe directory key (never empty, never '.' or '..')."""
    raw = preflight.get("canonical_domain_key")
    if not raw:
        url = (preflight.get("homepage_trace") or {}).get("final_url") or preflight.get("input_url", "site")
        raw = (urllib.parse.urlparse(url).hostname or "site").lower().removeprefix("www.")
    key = re.sub(r"[^a-z0-9.-]", "-", str(raw).lower().removeprefix("www."))
    key = re.sub(r"\.{2,}", ".", key).strip(".-")
    if not key or set(key) <= {"."}:
        key = "site"
    if audits_root is not None:
        resolved = (audits_root / key).resolve()
        if not resolved.is_relative_to(audits_root.resolve()):
            raise ValueError(f"Unsafe domain key escapes audits root: {key!r}")
    return key


def extract_snapshot(preflight: dict, scorecard: dict | None = None, crawl: dict | None = None) -> dict:
    hp = preflight.get("homepage_trace") or {}
    cache = hp.get("cache_and_server_headers") or {}
    sec_present = hp.get("security_headers_present") or {}
    tls = preflight.get("tls_check") or {}
    robots = preflight.get("robots_txt") or {}
    ai_policy = robots.get("ai_crawler_policy") or {}
    sm = preflight.get("sitemap_check") or {}
    html = preflight.get("homepage_html_quick_scan") or {}
    emg = preflight.get("emerging_agent_discovery_informational_only") or {}

    ai_flat: dict[str, str] = {}
    for _, bots in ai_policy.items():
        if isinstance(bots, dict):
            ai_flat.update(bots)

    suspicious = sm.get("suspicious_url_flags") or {}
    suspicious_counts = {k: len(v) for k, v in suspicious.items() if isinstance(v, list)}

    return {
        "captured_at_utc": preflight.get("checked_at_utc")
        or datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "final_url": hp.get("final_url"),
        "final_status": hp.get("final_status"),
        "redirect_count": hp.get("redirect_count", 0),
        "x_robots_tag": hp.get("x_robots_tag"),
        "cache_control": cache.get("cache-control"),
        "security_headers_present": sorted(k.lower() for k in sec_present.keys()),
        "tls_days_until_expiry": tls.get("days_until_expiry"),
        "tls_expires_soon": bool(tls.get("expires_soon")),
        "tls_partial_chain": bool(tls.get("partial_chain_suspected")),
        "robots_status": robots.get("status"),
        "ai_crawler_flat": ai_flat,
        "sitemap_status": sm.get("root_status"),
        "sitemap_url_count": sm.get("total_urls_sampled", 0),
        "suspicious_counts": suspicious_counts,
        "title": html.get("title"),
        "meta_description": html.get("meta_description"),
        "meta_robots": html.get("meta_robots"),
        "canonical": html.get("canonical"),
        "h1_first": html.get("h1_first"),
        "og_image": html.get("og_image"),
        "og_image_issues": html.get("og_image_issues") or [],
        "raw_html_schema_types": sorted(html.get("raw_html_schema_types") or html.get("schema_types") or []),
        "baseline_fingerprint_sha256": html.get("baseline_fingerprint_sha256"),
        "llms_txt_status": emg.get("llms_txt_status"),
        "ai_catalog_json_status": emg.get("ai_catalog_json_status"),
        "overall_score": scorecard.get("overall_score") if isinstance(scorecard, dict) else None,
        "rubric_version": scorecard.get("rubric_version") if isinstance(scorecard, dict) else None,
        "coverage_measured": scorecard.get("measured_checks") if isinstance(scorecard, dict) else None,
        "crawl_counts": (
            {k: int(((crawl.get("summary") or {}).get("issue_counts") or {}).get(k, 0)) for k in TRACKED_CRAWL_CRITICAL + TRACKED_CRAWL_WARNING}
            if isinstance(crawl, dict)
            else None
        ),
    }


def add_event(events: list[dict], severity: str, rule: str, previous: object, current: object, action: str) -> None:
    events.append({
        "severity": severity,
        "rule": rule,
        "previous": previous,
        "current": current,
        "action": action,
    })


def diff_snapshots(prev: dict, curr: dict) -> list[dict]:
    events: list[dict] = []

    # 1. HTTP availability
    p_st, c_st = prev.get("final_status"), curr.get("final_status")
    if p_st != c_st:
        if c_st is None or (isinstance(c_st, int) and c_st >= 400):
            add_event(events, "CRITICAL", "homepage_http_error", p_st, c_st, "Investigate server outage, firewall block, or redirect failure immediately.")
        else:
            add_event(events, "WARNING", "homepage_http_status_changed", p_st, c_st, "Confirm status code change is intentional.")

    # 2. Redirect hops
    p_red, c_red = prev.get("redirect_count") or 0, curr.get("redirect_count") or 0
    if c_red > p_red:
        add_event(events, "WARNING", "redirect_hops_increased", p_red, c_red, "Flatten redirect chains to preserve crawl efficiency and load speed.")

    # 3. Indexability directives
    p_xr, c_xr = str(prev.get("x_robots_tag") or "").lower(), str(curr.get("x_robots_tag") or "").lower()
    if "noindex" in c_xr and "noindex" not in p_xr:
        add_event(events, "CRITICAL", "x_robots_noindex_added", prev.get("x_robots_tag"), curr.get("x_robots_tag"), "Remove accidental X-Robots-Tag noindex header from public pages.")
    p_mr, c_mr = str(prev.get("meta_robots") or "").lower(), str(curr.get("meta_robots") or "").lower()
    if "noindex" in c_mr and "noindex" not in p_mr:
        add_event(events, "CRITICAL", "meta_robots_noindex_added", prev.get("meta_robots"), curr.get("meta_robots"), "Remove accidental meta noindex tag immediately.")

    # 4. Canonical & core metadata
    if prev.get("canonical") != curr.get("canonical"):
        sev = "CRITICAL" if prev.get("canonical") and not curr.get("canonical") else "CRITICAL"
        add_event(events, sev, "canonical_changed", prev.get("canonical"), curr.get("canonical"), "Verify canonical target matches the intended live URL.")
    for field, rule in (
        ("title", "title_changed"),
        ("h1_first", "h1_changed"),
        ("meta_description", "meta_description_changed"),
    ):
        if prev.get(field) != curr.get(field):
            add_event(events, "WARNING", rule, prev.get(field), curr.get(field), f"Confirm {field} update was intentional and keeps target intent aligned.")

    # 5. Cache & security headers
    p_cc, c_cc = str(prev.get("cache_control") or "").lower(), str(curr.get("cache_control") or "").lower()
    had_no_store = any(tok in p_cc for tok in ("no-store", "no-cache"))
    has_no_store = any(tok in c_cc for tok in ("no-store", "no-cache"))
    if has_no_store and not had_no_store:
        add_event(events, "WARNING", "cache_control_regressed", prev.get("cache_control"), curr.get("cache_control"), "Restore full-page caching on public templates to protect TTFB/LCP.")
    p_sec = set(prev.get("security_headers_present") or [])
    c_sec = set(curr.get("security_headers_present") or [])
    removed_sec = sorted(h for h in (p_sec - c_sec) if h in SECURITY_HEADERS)
    if removed_sec:
        add_event(events, "WARNING", "security_headers_removed", sorted(p_sec), sorted(c_sec), f"Restore removed baseline headers: {', '.join(removed_sec)}.")

    # 6. TLS health
    if curr.get("tls_partial_chain") and not prev.get("tls_partial_chain"):
        add_event(events, "CRITICAL", "tls_partial_chain_detected", False, True, "Install full intermediate certificate chain on web server.")
    c_days = curr.get("tls_days_until_expiry")
    if isinstance(c_days, int) and c_days <= 0:
        add_event(events, "CRITICAL", "tls_cert_expired", prev.get("tls_days_until_expiry"), c_days, "Renew TLS certificate immediately.")
    elif isinstance(c_days, int) and c_days < 30 and not prev.get("tls_expires_soon"):
        add_event(events, "WARNING", "tls_expires_soon", prev.get("tls_days_until_expiry"), c_days, "Confirm automated TLS certificate renewal before expiry.")

    # 7. Robots & AI crawlers
    p_ai = prev.get("ai_crawler_flat") or {}
    c_ai = curr.get("ai_crawler_flat") or {}
    if c_ai.get("Googlebot") == "disallowed_root" and p_ai.get("Googlebot") != "disallowed_root":
        add_event(events, "CRITICAL", "googlebot_blocked", p_ai.get("Googlebot"), c_ai.get("Googlebot"), "Remove root Disallow for Googlebot immediately.")
    for bot in AI_SEARCH_BOTS:
        if c_ai.get(bot) == "disallowed_root" and p_ai.get(bot) != "disallowed_root":
            add_event(events, "WARNING", f"ai_search_bot_blocked:{bot}", p_ai.get(bot), c_ai.get(bot), f"Confirm whether blocking {bot} from live citations was intentional.")

    # 8. Sitemap volume & suspicious URLs
    p_sm_st, c_sm_st = prev.get("sitemap_status"), curr.get("sitemap_status")
    if p_sm_st == 200 and c_sm_st != 200:
        add_event(events, "CRITICAL", "sitemap_broken", p_sm_st, c_sm_st, "Restore XML sitemap endpoint returning HTTP 200.")
    p_cnt, c_cnt = prev.get("sitemap_url_count") or 0, curr.get("sitemap_url_count") or 0
    if p_cnt > 0 and c_cnt < p_cnt * 0.9:
        add_event(events, "CRITICAL", "sitemap_url_drop_over_10pct", p_cnt, c_cnt, "Check why >10% of sitemap URLs disappeared (accidental deindex or permalink change).")
    elif c_cnt > p_cnt:
        add_event(events, "INFO", "sitemap_urls_added", p_cnt, c_cnt, "Review newly published URLs for canonical/meta hygiene.")

    p_susp = prev.get("suspicious_counts") or {}
    c_susp = curr.get("suspicious_counts") or {}
    for flag in ("test_page_or_product", "raw_elementor_slug", "demo_blog_slug"):
        if c_susp.get(flag, 0) > p_susp.get(flag, 0):
            add_event(events, "CRITICAL", f"new_suspicious_urls:{flag}", p_susp.get(flag, 0), c_susp.get(flag, 0), f"Draft, delete, or noindex newly exposed `{flag}` URLs.")

    # 9. Schema & staging OG leaks
    p_schema = set(prev.get("raw_html_schema_types") or [])
    c_schema = set(curr.get("raw_html_schema_types") or [])
    lost_schema = sorted((p_schema - c_schema) & HIGH_SIGNAL_SCHEMA)
    if lost_schema:
        add_event(events, "CRITICAL", "raw_schema_types_removed", sorted(p_schema), sorted(c_schema), f"Verify rendered DOM for removed schema: {', '.join(lost_schema)}.")
    new_og_issues = sorted(set(curr.get("og_image_issues") or []) - set(prev.get("og_image_issues") or []))
    if new_og_issues:
        add_event(events, "WARNING", "og_image_issue_introduced", prev.get("og_image_issues"), curr.get("og_image_issues"), f"Fix og:image issues: {', '.join(new_og_issues)}.")

    # 10. Overall score delta & rubric version guard (when scorecards provided)
    p_rv, c_rv = prev.get("rubric_version"), curr.get("rubric_version")
    if p_rv and c_rv and p_rv != c_rv:
        add_event(events, "WARNING", "rubric_version_mismatch", p_rv, c_rv, "Scoring rubric weights changed between snapshots; interpret score delta cautiously.")
    p_sc, c_sc = prev.get("overall_score"), curr.get("overall_score")
    if isinstance(p_sc, (int, float)) and isinstance(c_sc, (int, float)) and p_sc != c_sc:
        delta = round(c_sc - p_sc, 1)
        if delta <= -10:
            add_event(events, "CRITICAL", "audit_score_dropped", p_sc, c_sc, f"Audit health rubric dropped {abs(delta)} points; investigate top regressions.")
        elif delta <= -4:
            add_event(events, "WARNING", "audit_score_slipped", p_sc, c_sc, f"Audit health rubric slipped {abs(delta)} points; review changed checks.")
        elif delta > 0:
            add_event(events, "INFO", "audit_score_improved", p_sc, c_sc, f"Audit health rubric improved +{delta} points.")

    # 11. Crawl-level regressions (only when BOTH snapshots recorded crawl_counts)
    p_ccnt = prev.get("crawl_counts")
    c_ccnt = curr.get("crawl_counts")
    if isinstance(p_ccnt, dict) and isinstance(c_ccnt, dict):
        for key in TRACKED_CRAWL_CRITICAL:
            if key in p_ccnt and key in c_ccnt:
                if c_ccnt[key] > p_ccnt[key]:
                    add_event(events, "CRITICAL", f"crawl_regression:{key}", p_ccnt[key], c_ccnt[key], f"Investigate newly introduced `{key}` found during crawl.")
                elif c_ccnt[key] < p_ccnt[key]:
                    add_event(events, "INFO", f"crawl_improved:{key}", p_ccnt[key], c_ccnt[key], f"Verified reduction in `{key}`.")
        for key in TRACKED_CRAWL_WARNING:
            if key in p_ccnt and key in c_ccnt:
                if c_ccnt[key] > p_ccnt[key]:
                    add_event(events, "WARNING", f"crawl_regression:{key}", p_ccnt[key], c_ccnt[key], f"Review increased `{key}` count from site crawl.")
                elif c_ccnt[key] < p_ccnt[key]:
                    add_event(events, "INFO", f"crawl_improved:{key}", p_ccnt[key], c_ccnt[key], f"Verified reduction in `{key}`.")

    # 12. Fingerprint & optional discovery files
    if prev.get("baseline_fingerprint_sha256") != curr.get("baseline_fingerprint_sha256"):
        add_event(events, "INFO", "homepage_fingerprint_changed", prev.get("baseline_fingerprint_sha256"), curr.get("baseline_fingerprint_sha256"), "Baseline changed; spot-check rendered page copy and key CTAs.")
    for fld in ("llms_txt_status", "ai_catalog_json_status"):
        if prev.get(fld) != curr.get(fld):
            add_event(events, "INFO", f"{fld}_changed", prev.get(fld), curr.get(fld), "Informational only (not a Google Search ranking requirement).")

    events.sort(key=lambda e: SEVERITY_ORDER.get(e["severity"], 9))
    return events


def render_markdown(report: dict) -> str:
    counts = report["counts"]
    lines = [
        f"# Weekly Drift Report: {report['domain']}",
        "",
        f"- **Previous Snapshot:** `{report.get('previous_snapshot_date') or 'None (baseline created)'}`",
        f"- **Current Snapshot:** `{report['current_snapshot_date']}`",
        f"- **Summary:** **{counts['CRITICAL']} CRITICAL**, **{counts['WARNING']} WARNING**, **{counts['INFO']} INFO**",
        "",
    ]
    if report.get("baseline_created"):
        lines.append("Baseline snapshot saved. Future runs will compare against this baseline.")
        return "\n".join(lines) + "\n"
    if not report["events"]:
        lines.append("No regressions or material changes detected compared with the previous baseline.")
        return "\n".join(lines) + "\n"

    lines += [
        "| Severity | Rule | Previous | Current | Recommended Action |",
        "| :--- | :--- | :--- | :--- | :--- |",
    ]
    for ev in report["events"]:
        prev_s = str(ev["previous"]).replace("|", "/")[:60]
        curr_s = str(ev["current"]).replace("|", "/")[:60]
        lines.append(f"| **{ev['severity']}** | `{ev['rule']}` | `{prev_s}` | `{curr_s}` | {ev['action']} |")
    lines.append("")
    return "\n".join(lines)


def main() -> int:
    ap = argparse.ArgumentParser(description="Save snapshots and detect SEO/technical drift between audits.")
    ap.add_argument("preflight_json", help="Path to current preflight.json")
    ap.add_argument("--store-dir", help="Snapshot directory (default: audits/<domain>/snapshots)")
    ap.add_argument("--previous", help="Explicit prior snapshot JSON path (overrides latest.json)")
    ap.add_argument("--scorecard", help="Optional current scorecard.json to track score deltas")
    ap.add_argument("--crawl", help="Optional current site-crawl.json to track crawl-level deltas")
    ap.add_argument("--save", action="store_true", help="Persist current snapshot and update latest.json")
    ap.add_argument("--date", help="Override snapshot date YYYY-MM-DD (default: UTC today)")
    ap.add_argument("--markdown", help="Optional path to write drift-report.md")
    ap.add_argument("--out", help="Optional path to write JSON report instead of stdout")
    args = ap.parse_args()

    pf_path = Path(args.preflight_json)
    preflight = json.loads(pf_path.read_text(encoding="utf-8"))
    scorecard = json.loads(Path(args.scorecard).read_text(encoding="utf-8")) if args.scorecard else None
    crawl = json.loads(Path(args.crawl).read_text(encoding="utf-8")) if args.crawl else None
    audits_root = Path("audits").resolve()
    domain = clean_domain_key(preflight, audits_root=None if args.store_dir else audits_root)
    snap_date = args.date or datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d")

    store_dir = Path(args.store_dir).resolve() if args.store_dir else (audits_root / domain / "snapshots").resolve()
    if not args.store_dir and not store_dir.is_relative_to(audits_root):
        raise ValueError(f"Resolved snapshot directory escapes audits root: {store_dir}")
    prev_path = Path(args.previous) if args.previous else store_dir / "latest.json"

    curr_snap = extract_snapshot(preflight, scorecard, crawl)
    curr_snap["snapshot_date"] = snap_date

    baseline_created = False
    prev_snap = None
    events: list[dict] = []

    if prev_path.exists():
        prev_snap = json.loads(prev_path.read_text(encoding="utf-8"))
        events = diff_snapshots(prev_snap, curr_snap)
    else:
        baseline_created = True

    if args.save:
        store_dir.mkdir(parents=True, exist_ok=True)
        dated = store_dir / f"{snap_date}.json"
        payload = json.dumps(curr_snap, indent=2) + "\n"
        dated.write_text(payload, encoding="utf-8")
        (store_dir / "latest.json").write_text(payload, encoding="utf-8")

    counts = {
        "CRITICAL": sum(1 for e in events if e["severity"] == "CRITICAL"),
        "WARNING": sum(1 for e in events if e["severity"] == "WARNING"),
        "INFO": sum(1 for e in events if e["severity"] == "INFO"),
    }
    report = {
        "domain": domain,
        "baseline_created": baseline_created,
        "previous_snapshot_date": prev_snap.get("snapshot_date") if prev_snap else None,
        "current_snapshot_date": snap_date,
        "counts": counts,
        "events": events,
    }

    if args.markdown:
        Path(args.markdown).write_text(render_markdown(report), encoding="utf-8")

    out_json = json.dumps(report, indent=2)
    if args.out:
        Path(args.out).write_text(out_json + "\n", encoding="utf-8")
    else:
        print(out_json)
    return 0


if __name__ == "__main__":
    sys.exit(main())
