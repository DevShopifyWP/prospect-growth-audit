#!/usr/bin/env python3
"""Deterministic, transparent Evidence-Based Audit Health Rubric scorer."""

import argparse
import json
import math
import sys
from dataclasses import dataclass
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _contracts  # noqa: E402
import _rules  # noqa: E402

VALID_STATUSES = frozenset({"pass", "warn", "fail", "unverified", "not_applicable"})
MAX_CHECK_WEIGHT = 5.0


@dataclass(frozen=True)
class CheckSpec:
    id: str
    pillar: str
    label: str
    weight: float
    source: str = "preflight"
    applies_to: tuple[str, ...] = ("all",)


CHECK_SPECS: tuple[CheckSpec, ...] = (
    # Technical & Crawl
    CheckSpec("http_200_home", "technical_crawl", "Homepage returns HTTP 200", 2.0, "preflight"),
    CheckSpec("https_variants", "technical_crawl", "All host variants enforce HTTPS cleanly", 1.5, "preflight"),
    CheckSpec("robots_accessible", "technical_crawl", "robots.txt accessible or absent (200/404)", 1.0, "preflight"),
    CheckSpec("sitemap_health", "technical_crawl", "XML sitemap healthy and populated", 1.5, "preflight"),
    CheckSpec("sitemap_clean", "technical_crawl", "Sitemap free of test/demo/utility clutter", 1.5, "preflight"),
    CheckSpec("tls_health", "technical_crawl", "TLS certificate valid with full chain", 1.5, "preflight"),
    CheckSpec("security_headers", "technical_crawl", "Baseline security headers present", 0.75, "preflight"),
    CheckSpec("analytics_tag", "technical_crawl", "GA4 or GTM tag detected on homepage", 1.0, "preflight"),
    # Performance & Core Web Vitals
    CheckSpec("page_caching", "performance_cwv", "Public page cacheable (no `no-store`)", 1.0, "preflight"),
    CheckSpec("lab_lcp_ttfb", "performance_cwv", "Lab LCP/TTFB within acceptable range", 2.5, "browser"),
    CheckSpec("lab_inp_cls", "performance_cwv", "Lab responsiveness & layout stability", 2.0, "browser"),
    CheckSpec("field_lcp", "performance_cwv", "Field LCP (real users, CrUX)", 2.5, "crux"),
    CheckSpec("field_inp", "performance_cwv", "Field INP (real users, CrUX)", 2.5, "crux"),
    CheckSpec("field_cls", "performance_cwv", "Field CLS (real users, CrUX)", 2.0, "crux"),
    # On-Page & Content
    CheckSpec("title_tag", "onpage_content", "Unique, descriptive homepage title tag", 1.5, "preflight"),
    CheckSpec("meta_description", "onpage_content", "Homepage meta description present", 1.0, "preflight"),
    CheckSpec("h1_structure", "onpage_content", "Single clear H1 on homepage", 1.5, "preflight"),
    CheckSpec("img_alt_text", "onpage_content", "Meaningful homepage images have alt text", 1.0, "preflight"),
    CheckSpec("eeat_and_depth", "onpage_content", "Original expertise, depth & intent alignment", 2.0, "browser"),
    # Structured Data & Schema
    CheckSpec("og_image_clean", "structured_data", "og:image uses clean HTTPS production domain", 1.0, "preflight"),
    CheckSpec("rendered_schema", "structured_data", "Rendered-DOM JSON-LD matches visible content", 2.5, "browser"),
    # AI Search Access & Readiness
    CheckSpec("googlebot_allowed", "ai_search_readiness", "Googlebot allowed (Search, AI Overviews, AI Mode)", 2.5, "preflight"),
    CheckSpec("ai_search_bots", "ai_search_readiness", "Live AI search/citation crawlers allowed", 2.0, "preflight"),
    CheckSpec("entity_and_fanout", "ai_search_readiness", "Clear entity, pricing/specs & decision-stage answers", 2.0, "browser"),
    # UI/UX, Accessibility & CRO
    CheckSpec("dead_links_home", "ux_accessibility_cro", "Homepage free of empty/dead `#` links", 1.5, "preflight"),
    CheckSpec("mobile_overflow_tap", "ux_accessibility_cro", "Mobile overflow, tap targets & focus checks", 2.0, "browser"),
    CheckSpec("three_answers_cta", "ux_accessibility_cro", "Three Answers Test & clear visible primary CTA", 2.0, "browser"),
    CheckSpec("conversion_flow", "ux_accessibility_cro", "Primary enquiry/checkout flow friction-free", 2.0, "browser"),
    # Crawl checks
    CheckSpec("crawl_error_pages", "technical_crawl", "Site crawl free of 4xx/5xx error pages", 2.0, "crawl"),
    CheckSpec("crawl_broken_links", "technical_crawl", "No broken internal links found in crawl", 2.0, "crawl"),
    CheckSpec("crawl_sitemap_clean", "technical_crawl", "Sitemap URLs return 200, unblocked, and linked", 1.5, "crawl"),
    CheckSpec("crawl_meta_dupes", "onpage_content", "Unique titles, meta descriptions & H1s across crawl", 2.0, "crawl"),
    CheckSpec("crawl_short_pages_review", "onpage_content", "Short pages flagged for manual review (unscored)", 0.0, "crawl"),
    CheckSpec("crawl_jsonld_errors", "structured_data", "Crawl free of invalid/staging JSON-LD blocks", 1.5, "crawl"),
    CheckSpec("crawl_indexability_conflicts", "technical_crawl", "No indexability conflicts in sitemap/robots", 1.5, "crawl"),
    # Optional vertical-specific checks (Shopify)
    CheckSpec("shopify_collection_product_canonicals", "technical_crawl", "Collection-nested product URLs canonical cleanly", 1.0, "crawl", ("shopify",)),
    CheckSpec("shopify_indexable_params", "technical_crawl", "No indexable ?variant= or ?sort_by= crawl bloat", 1.0, "crawl", ("shopify",)),
    CheckSpec("shopify_duplicate_product_schema", "structured_data", "No duplicate Product JSON-LD blocks per page", 1.5, "crawl", ("shopify",)),
    CheckSpec("shopify_third_party_scripts", "performance_cwv", "Third-party script host count reasonable (<=15)", 1.0, "crawl", ("shopify",)),
)

CHECK_REGISTRY: dict[str, CheckSpec] = {spec.id: spec for spec in CHECK_SPECS}


def make_check(cid: str, status: str, note: str = "", source: str | None = None) -> dict:
    """Instantiate a check dict from the authoritative CHECK_REGISTRY."""
    spec = CHECK_REGISTRY[cid]
    return {
        "id": spec.id,
        "pillar": spec.pillar,
        "label": spec.label,
        "status": status,
        "weight": spec.weight,
        "note": note,
        "source": source if source is not None else spec.source,
    }


def _load_scoring_config() -> dict:
    cfg_path = Path(__file__).resolve().parent.parent / "scoring.json"
    if cfg_path.is_file():
        try:
            data = json.loads(cfg_path.read_text(encoding="utf-8"))
            if isinstance(data, dict) and "pillar_weights" in data:
                return data
        except Exception:
            pass
    return {
        "rubric_version": "1.2.0",
        "min_pillar_evidence_share": 0.30,
        "pillar_weights": {
            "technical_crawl": 0.20,
            "performance_cwv": 0.15,
            "onpage_content": 0.15,
            "structured_data": 0.15,
            "ai_search_readiness": 0.15,
            "ux_accessibility_cro": 0.20,
        },
        "pillar_labels": {
            "technical_crawl": "Technical & Crawl",
            "performance_cwv": "Performance & Core Web Vitals",
            "onpage_content": "On-Page & Content",
            "structured_data": "Structured Data & Schema",
            "ai_search_readiness": "AI Search Access & Readiness",
            "ux_accessibility_cro": "UI/UX, Accessibility & CRO",
        },
        "status_scores": {"pass": 1.0, "warn": 0.5, "fail": 0.0},
        "rubric_disclaimer": (
            "Evidence-based Audit Health Rubric computed strictly from measured checklist items "
            "(unverified checks excluded from the denominator). Not a Google ranking score or AI citation prediction."
        ),
    }


_SCORING_CFG = _load_scoring_config()
RUBRIC_VERSION: str = str(_SCORING_CFG.get("rubric_version", "1.2.0"))
MIN_PILLAR_EVIDENCE_SHARE: float = float(_SCORING_CFG.get("min_pillar_evidence_share", 0.30))
PILLAR_WEIGHTS: dict[str, float] = _SCORING_CFG["pillar_weights"]
PILLAR_LABELS: dict[str, str] = _SCORING_CFG["pillar_labels"]
STATUS_SCORE: dict[str, float] = _SCORING_CFG["status_scores"]
RUBRIC_DISCLAIMER: str = _SCORING_CFG["rubric_disclaimer"]


def grade_band(score: float | None) -> str:
    if score is None:
        return "N/A"
    if score >= 90:
        return "A"
    if score >= 80:
        return "B"
    if score >= 70:
        return "C"
    if score >= 55:
        return "D"
    return "F"


def check(cid: str, pillar: str, label: str, status: str, weight: float = 1.0, note: str = "", source: str = "preflight") -> dict:
    return {
        "id": cid,
        "pillar": pillar,
        "label": label,
        "status": status,  # pass | warn | fail | unverified | not_applicable
        "weight": weight,
        "note": note,
        "source": source,
    }


def seed_checks_from_preflight(pf: dict) -> list[dict]:
    hp = pf.get("homepage_trace") or {}
    cache = hp.get("cache_and_server_headers") or {}
    sec_missing = hp.get("security_headers_missing") or []
    variants = pf.get("host_variant_matrix") or []
    tls = pf.get("tls_check") or {}
    robots = pf.get("robots_txt") or {}
    ai_pol = robots.get("ai_crawler_policy") or {}
    sm = pf.get("sitemap_check") or {}
    html = pf.get("homepage_html_quick_scan") or {}
    ql = html.get("quick_link_and_media_signals") or {}
    an = html.get("analytics_and_consent_signals") or {}

    ai_flat: dict[str, str] = {}
    for _, bots in ai_pol.items():
        if isinstance(bots, dict):
            ai_flat.update(bots)

    items: list[dict] = []

    # --- Pillar 1: Technical & Crawl ---
    st = hp.get("final_status")
    items.append(make_check("http_200_home", "pass" if st == 200 else ("fail" if st is not None else "unverified"), f"status={st}"))

    all_https = all(v.get("enforces_https") for v in variants) if variants else None
    max_hops = max((v.get("redirect_count") or 0 for v in variants), default=0)
    if all_https is False:
        items.append(make_check("https_variants", "fail", "At least one variant failed to reach HTTPS."))
    elif variants and max_hops > 1:
        items.append(make_check("https_variants", "warn", f"Multi-hop redirect chain detected ({max_hops} hops)."))
    elif variants:
        items.append(make_check("https_variants", "pass"))
    else:
        items.append(make_check("https_variants", "unverified"))

    rb_st = robots.get("status")
    if rb_st is None:
        rb_status, rb_note = "unverified", "status=None (robots.txt check missing or unreachable)"
    elif rb_st == 200:
        rb_status, rb_note = "pass", "status=200"
    elif rb_st == 404:
        rb_status, rb_note = "pass", "status=404 (treated as no crawl restrictions by Google)"
    else:
        rb_status, rb_note = "fail", f"status={rb_st}"
    items.append(make_check("robots_accessible", rb_status, rb_note))

    sm_st = sm.get("root_status")
    sm_cnt = sm.get("total_urls_sampled", 0)
    if sm_st is None:
        items.append(make_check("sitemap_health", "unverified", "status=None (sitemap check missing or unreachable)"))
    elif sm_st == 200 and sm_cnt > 0:
        items.append(make_check("sitemap_health", "pass", f"{sm_cnt} URLs sampled"))
    elif sm_st == 200:
        items.append(make_check("sitemap_health", "warn", "Sitemap returned 200 with 0 URLs sampled."))
    else:
        items.append(make_check("sitemap_health", "fail", f"status={sm_st}"))

    susp = sm.get("suspicious_url_flags") or {}
    if susp:
        sev = "fail" if any(k in susp for k in ("test_page_or_product", "raw_elementor_slug", "demo_blog_slug")) else "warn"
        items.append(make_check("sitemap_clean", sev, f"Flags: {', '.join(sorted(susp.keys()))}"))
    elif sm_st == 200:
        items.append(make_check("sitemap_clean", "pass"))

    if tls:
        if tls.get("partial_chain_suspected") or (isinstance(tls.get("days_until_expiry"), int) and tls["days_until_expiry"] <= 0):
            items.append(make_check("tls_health", "fail", f"partial_chain={tls.get('partial_chain_suspected')}, days_left={tls.get('days_until_expiry')}"))
        elif tls.get("expires_soon"):
            items.append(make_check("tls_health", "warn", f"Expires in {tls.get('days_until_expiry')} days."))
        elif tls.get("openssl_verified"):
            items.append(make_check("tls_health", "pass", f"{tls.get('days_until_expiry')} days left"))
        else:
            items.append(make_check("tls_health", "unverified"))

    sec_missing = hp.get("security_headers_missing")
    if isinstance(sec_missing, list):
        core_missing = [h for h in ("strict-transport-security", "x-content-type-options", "x-frame-options", "referrer-policy") if h in sec_missing]
        if len(core_missing) == 0:
            items.append(make_check("security_headers", "pass"))
        elif len(core_missing) <= 2:
            items.append(make_check("security_headers", "warn", f"Missing: {', '.join(core_missing)}"))
        else:
            items.append(make_check("security_headers", "fail", f"Missing: {', '.join(core_missing)}"))
    else:
        items.append(make_check("security_headers", "unverified", "Header scan missing from preflight.json."))

    if html:
        has_ga = bool(an.get("ga4") or an.get("gtm"))
        items.append(make_check("analytics_tag", "pass" if has_ga else "warn", "Account conversion firing still requires access." if has_ga else "No GA4/GTM tag detected in raw HTML; verify in rendered DOM."))
    else:
        items.append(make_check("analytics_tag", "unverified", "Homepage HTML quick scan missing from preflight.json."))

    # --- Pillar 2: Performance & Core Web Vitals ---
    cc_raw = cache.get("cache-control")
    cc_status, _ = _rules.classify_cache_control(str(cc_raw) if cc_raw is not None else None)
    if cc_status == "fail":
        cc_note = f"Cache-Control: {cc_raw} (no-store prevents caching)"
    elif cc_status == "warn":
        cc_note = f"Cache-Control: {cc_raw} (no-cache means revalidate before reuse per RFC 9111; verify CDN/page cache)"
    elif cc_status == "pass":
        cc_note = f"Cache-Control: {cc_raw}"
    else:
        cc_note = "Cache-Control header absent"
    items.append(make_check("page_caching", cc_status, cc_note))

    items.append(make_check("lab_lcp_ttfb", "unverified", "Run browser/Lighthouse check to measure."))
    items.append(make_check("lab_inp_cls", "unverified", "Run browser UX probe / DevTools check."))

    # --- Pillar 3: On-Page & Content ---
    if html:
        t_len = html.get("title_length") or 0
        if 15 <= t_len <= 65:
            items.append(make_check("title_tag", "pass", f"{t_len} chars"))
        elif t_len > 0:
            items.append(make_check("title_tag", "warn", f"{t_len} chars (review rewrite triggers)"))
        else:
            items.append(make_check("title_tag", "fail", "Missing <title>"))

        md_len = html.get("meta_description_length") or 0
        items.append(make_check("meta_description", "pass" if 70 <= md_len <= 170 else ("warn" if md_len > 0 else "fail"), f"{md_len} chars"))

        h1_c = html.get("h1_count") or 0
        items.append(make_check("h1_structure", "pass" if h1_c == 1 else ("warn" if h1_c > 1 else "fail"), f"h1_count={h1_c}"))

        img_c = ql.get("img_count") or 0
        img_miss = ql.get("img_missing_alt") or 0
        if img_c > 0:
            ratio = img_miss / img_c
            items.append(make_check("img_alt_text", "pass" if ratio == 0 else ("warn" if ratio < 0.5 else "fail"), f"{img_miss}/{img_c} missing alt"))
    else:
        items.append(make_check("title_tag", "unverified", "Homepage HTML quick scan missing."))
        items.append(make_check("meta_description", "unverified", "Homepage HTML quick scan missing."))
        items.append(make_check("h1_structure", "unverified", "Homepage HTML quick scan missing."))

    items.append(make_check("eeat_and_depth", "unverified", "Verify during live inspection."))

    # --- Pillar 4: Structured Data & Schema ---
    if html:
        og_issues = html.get("og_image_issues") or []
        items.append(make_check("og_image_clean", "fail" if og_issues else ("pass" if html.get("og_image") else "warn"), ", ".join(og_issues) if og_issues else ("present" if html.get("og_image") else "missing og:image")))
    else:
        items.append(make_check("og_image_clean", "unverified", "Homepage HTML quick scan missing."))
    items.append(make_check("rendered_schema", "unverified", "Static HTML cannot verify JS-injected schema; confirm in browser."))

    # --- Pillar 5: AI Search Access & Readiness ---
    # Training bot blocks (GPTBot, ClaudeBot, Google-Extended, Applebot-Extended) are NEUTRAL policy choices, NOT penalized.
    gb = ai_flat.get("Googlebot")
    gb_blocked_sample = robots.get("googlebot_blocked_sample") or []
    gb_sample_checked = int(robots.get("googlebot_sample_checked") or 0)
    if gb == "disallowed_root":
        items.append(make_check("googlebot_allowed", "fail", f"Googlebot={gb}"))
    elif gb_blocked_sample:
        ratio = len(gb_blocked_sample) / max(1, gb_sample_checked)
        sev = "fail" if (len(gb_blocked_sample) >= 3 or ratio >= 0.25) else "warn"
        sample_lbl = f"{len(gb_blocked_sample)}/{gb_sample_checked}" if gb_sample_checked else str(len(gb_blocked_sample))
        items.append(make_check("googlebot_allowed", sev, f"Sample-based: {sample_lbl} URL(s) blocked for Googlebot in robots.txt"))
    elif gb:
        note = f"Googlebot={gb}" + (f" ({gb_sample_checked} sampled URLs allowed)" if gb_sample_checked else "")
        items.append(make_check("googlebot_allowed", "pass", note))
    else:
        items.append(make_check("googlebot_allowed", "unverified", f"Googlebot={gb}"))

    search_bots = ("OAI-SearchBot", "Claude-SearchBot", "PerplexityBot", "Applebot")
    blocked_search = [b for b in search_bots if ai_flat.get(b) == "disallowed_root"]
    if ai_flat:
        items.append(make_check("ai_search_bots", "pass" if not blocked_search else ("warn" if len(blocked_search) < len(search_bots) else "fail"), f"Blocked: {', '.join(blocked_search)}" if blocked_search else "None blocked in robots.txt (CDN/WAF requires access)."))
    else:
        items.append(make_check("ai_search_bots", "unverified"))

    items.append(make_check("entity_and_fanout", "unverified", "Assess during content & SERP review."))

    # --- Pillar 6: UI/UX, Accessibility & CRO ---
    if ql:
        empty_h = ql.get("empty_href_links") or 0
        hash_h = ql.get("hash_only_links") or 0
        if empty_h > 0 or hash_h >= 3:
            items.append(make_check("dead_links_home", "fail", f"empty={empty_h}, hash={hash_h}"))
        elif hash_h > 0:
            items.append(make_check("dead_links_home", "warn", f"hash={hash_h}"))
        else:
            items.append(make_check("dead_links_home", "pass"))
    else:
        items.append(make_check("dead_links_home", "unverified", "Link scan missing from preflight.json."))

    items.append(make_check("mobile_overflow_tap", "unverified", "Run Playwright UX/DOM probe at 390x844."))
    items.append(make_check("three_answers_cta", "unverified", "Verify hero at desktop & phone width."))
    items.append(make_check("conversion_flow", "unverified", "Walk funnel up to (never clicking) final submit."))

    return items


def apply_crawl_checks(checks: list[dict], crawl: dict) -> list[dict]:
    """Fold full-site crawl counts into scorecard checks automatically."""
    s = crawl.get("summary") or {}
    ic = s.get("issue_counts") or {}
    pages = max(1, int(s.get("pages_crawled") or 0))

    err_pg = int(ic.get("error_pages_4xx_5xx") or 0)
    checks.append(make_check("crawl_error_pages", "pass" if err_pg == 0 else ("warn" if err_pg <= 2 else "fail"), f"{err_pg} error page(s) across {pages} crawled"))

    brk = int(ic.get("broken_internal_links") or 0)
    checks.append(make_check("crawl_broken_links", "pass" if brk == 0 else "fail", f"{brk} broken internal link(s)"))

    sm_bad = int(ic.get("sitemap_urls_non_200") or 0) + int(ic.get("robots_blocked_sitemap_urls") or 0)
    orphan_eval = s.get("orphan_check_evaluated")
    if orphan_eval is False:
        sm_status = "pass" if sm_bad == 0 else "fail"
        sm_note = f"non200/blocked={sm_bad}, orphans=not evaluated (crawl capped or sitemap truncated)"
    else:
        orph = int(ic.get("orphan_sitemap_urls") or 0)
        sm_status = "pass" if (sm_bad == 0 and orph == 0) else ("fail" if sm_bad > 0 else "warn")
        sm_note = f"non200/blocked={sm_bad}, orphan={orph}"
    checks.append(make_check("crawl_sitemap_clean", sm_status, sm_note))

    meta_issues = (
        int(ic.get("missing_titles") or 0)
        + int(ic.get("duplicate_titles") or 0)
        + int(ic.get("missing_meta_descriptions") or 0)
        + int(ic.get("missing_h1") or 0)
    )
    meta_st = "pass" if meta_issues == 0 else ("warn" if meta_issues <= max(2, pages // 10) else "fail")
    checks.append(make_check("crawl_meta_dupes", meta_st, f"{meta_issues} title/meta/H1 issue(s)"))

    short_cnt = ic.get("short_pages_under_50_words_review")
    if short_cnt is None:
        short_cnt = ic.get("thin_pages_under_200_words") or 0
    checks.append(make_check("crawl_short_pages_review", "not_applicable", f"{short_cnt}/{pages} page(s) flagged for manual review"))

    inv_ld = int(ic.get("invalid_json_ld_pages") or 0) + int(ic.get("staging_schema_pages") or 0)
    checks.append(make_check("crawl_jsonld_errors", "pass" if inv_ld == 0 else "fail", f"{inv_ld} page(s) with invalid or staging JSON-LD"))

    idx_conf = int(ic.get("indexability_conflicts") or 0)
    if orphan_eval is False:
        checks.append(make_check("crawl_indexability_conflicts", "not_applicable", f"{idx_conf} conflict(s) observed (not scored on capped/truncated crawl)"))
    else:
        checks.append(make_check("crawl_indexability_conflicts", "pass" if idx_conf == 0 else "fail", f"{idx_conf} indexability conflict(s)"))
    return checks


def apply_schema_report_checks(checks: list[dict], schema_report: dict) -> list[dict]:
    """Update rendered_schema check directly from schema_audit.py output."""
    counts = schema_report.get("counts") or {}
    errs = int(counts.get("ERROR") or 0) + int(schema_report.get("invalid_syntax_blocks") or 0)
    warns = int(counts.get("WARNING") or 0)
    analyzed = int(schema_report.get("blocks_analyzed") or 0)
    if errs > 0:
        status, note = "fail", f"{errs} error(s), {warns} warning(s) across {analyzed} block(s)"
    elif warns > 0:
        status, note = "warn", f"0 errors, {warns} warning(s) across {analyzed} block(s)"
    elif analyzed > 0:
        status, note = "pass", f"{analyzed} block(s) validated with 0 errors/warnings"
    else:
        status, note = "unverified", "0 JSON-LD blocks supplied."
    by_id = {c["id"]: c for c in checks}
    if "rendered_schema" in by_id:
        by_id["rendered_schema"].update({"status": status, "note": note, "source": "schema_report"})
    else:
        checks.append(check("rendered_schema", "structured_data", "Rendered-DOM JSON-LD matches visible content", status, 2.5, note, source="schema_report"))
    return checks


def apply_psi_checks(checks: list[dict], psi: dict) -> list[dict]:
    """Add real-user (CrUX) field Core Web Vitals from psi_check.py output. Lab checks stay as they are."""
    if psi.get("status") != "ok" or not psi.get("field_data_available"):
        return checks
    category_to_status = {"FAST": "pass", "AVERAGE": "warn", "SLOW": "fail"}
    scope = "origin-level" if psi.get("origin_fallback") else "page-level"
    metrics = psi.get("crux_field_metrics") or {}
    specs = (("LCP_ms", "field_lcp", "Field LCP (real users, CrUX)", 2.5), ("INP_ms", "field_inp", "Field INP (real users, CrUX)", 2.5), ("CLS", "field_cls", "Field CLS (real users, CrUX)", 2.0))
    by_id = {c["id"]: c for c in checks}
    for key, cid, label, weight in specs:
        m = metrics.get(key)
        if not isinstance(m, dict) or m.get("category") not in category_to_status:
            continue
        note = f"p75={m.get('percentile')} ({m.get('category')}), {scope}, {psi.get('strategy', 'mobile')}"
        status = category_to_status[m["category"]]
        if cid in by_id:
            by_id[cid].update({"status": status, "note": note, "source": "crux"})
        else:
            checks.append(check(cid, "performance_cwv", label, status, weight, note, source="crux"))
    return checks


def _validate_override_weight(raw: object, cid: str, warnings: list[str] | None) -> float | None:
    try:
        w = float(raw)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        if warnings is not None:
            warnings.append(f"Ignored invalid weight {raw!r} on override `{cid}` (must be a finite number 0-{MAX_CHECK_WEIGHT:g}).")
        return None
    if not math.isfinite(w) or w < 0.0 or w > MAX_CHECK_WEIGHT:
        if warnings is not None:
            warnings.append(f"Ignored out-of-range weight {raw!r} on override `{cid}` (must be 0-{MAX_CHECK_WEIGHT:g}).")
        return None
    return w


def merge_overrides(checks: list[dict], overrides_data: dict | list, warnings: list[str] | None = None) -> list[dict]:
    by_id = {c["id"]: c for c in checks}
    incoming = overrides_data.get("checks", overrides_data) if isinstance(overrides_data, dict) else overrides_data
    for ov in incoming:
        if not isinstance(ov, dict) or "id" not in ov:
            continue
        cid = str(ov["id"])
        raw_status = ov.get("status")
        if raw_status is not None and raw_status not in VALID_STATUSES:
            if warnings is not None:
                warnings.append(f"Ignored invalid status {raw_status!r} on override `{cid}` (allowed: {', '.join(sorted(VALID_STATUSES))}).")
            continue
        parsed_weight: float | None = None
        if "weight" in ov:
            parsed_weight = _validate_override_weight(ov["weight"], cid, warnings)
            if parsed_weight is None:
                continue
        if cid in by_id:
            for k in ("status", "note", "label", "pillar"):
                if k in ov:
                    if k == "pillar" and ov[k] not in PILLAR_WEIGHTS:
                        if warnings is not None:
                            warnings.append(f"Ignored unknown pillar {ov[k]!r} on override `{cid}`.")
                        continue
                    by_id[cid][k] = ov[k]
            if parsed_weight is not None:
                by_id[cid]["weight"] = parsed_weight
            by_id[cid]["source"] = ov.get("source", "browser")
        elif ov.get("pillar") in PILLAR_WEIGHTS:
            c = check(
                cid,
                ov["pillar"],
                str(ov.get("label", cid)),
                str(raw_status or "unverified"),
                parsed_weight if parsed_weight is not None else 1.0,
                str(ov.get("note", "")),
                str(ov.get("source", "browser")),
            )
            checks.append(c)
            by_id[cid] = c
        elif warnings is not None:
            warnings.append(f"Ignored unknown check override `{cid}` (missing valid `pillar`).")
    return checks


def _compute_weighted_score(checks: list[dict], allowed_ids: set[str] | None = None) -> tuple[float | None, int]:
    weighted_sum = 0.0
    active_weight_total = 0.0
    counted = 0
    for pid, pweight in PILLAR_WEIGHTS.items():
        measured = [
            c for c in checks
            if c.get("pillar") == pid
            and c.get("status") in STATUS_SCORE
            and (allowed_ids is None or c.get("id") in allowed_ids)
        ]
        if not measured:
            continue
        earned = sum(STATUS_SCORE[c["status"]] * float(c.get("weight", 1.0)) for c in measured)
        possible = sum(float(c.get("weight", 1.0)) for c in measured)
        if possible > 0:
            weighted_sum += (earned / possible) * 100.0 * pweight
            active_weight_total += pweight
            counted += len(measured)
    if active_weight_total <= 0:
        return None, 0
    return round(weighted_sum / active_weight_total, 1), counted


def compute_scorecard(
    checks: list[dict],
    domain: str = "",
    previous: dict | None = None,
    inputs_used: list[str] | None = None,
    override_warnings: list[str] | None = None,
) -> dict:
    pillars: dict[str, dict] = {}
    weighted_sum = 0.0
    active_weight_total = 0.0
    measured_total = 0
    total_items = 0
    insufficient_pillars: list[str] = []
    pillar_measured_weights: dict[str, float] = {}

    for pid, pweight in PILLAR_WEIGHTS.items():
        p_checks = [c for c in checks if c["pillar"] == pid and c["status"] != "not_applicable"]
        measured = [c for c in p_checks if c["status"] in STATUS_SCORE]
        total_items += len(p_checks)
        measured_total += len(measured)

        total_possible = sum(float(c.get("weight", 1.0)) for c in p_checks)
        earned = sum(STATUS_SCORE[c["status"]] * float(c.get("weight", 1.0)) for c in measured)
        possible = sum(float(c.get("weight", 1.0)) for c in measured)
        evidence_share = round(possible / total_possible, 4) if total_possible > 0 else 0.0
        has_enough = possible > 0 and evidence_share >= MIN_PILLAR_EVIDENCE_SHARE

        p_score = round((earned / possible) * 100, 1) if has_enough else None
        p_entry: dict = {
            "label": PILLAR_LABELS[pid],
            "weight_pct": round(pweight * 100),
            "score": p_score,
            "grade": grade_band(p_score),
            "measured_checks": len(measured),
            "total_checks": len(p_checks),
            "evidence_share": evidence_share,
            "status": "scored" if has_enough else "insufficient_evidence",
        }
        if pid == "performance_cwv":
            data_sources: dict[str, int] = {}
            for c in p_checks:
                src = str(c.get("source") or "unknown")
                data_sources.setdefault(src, 0)
                if c["status"] in STATUS_SCORE:
                    data_sources[src] += 1
            p_entry["data_sources"] = dict(sorted(data_sources.items()))
        pillars[pid] = p_entry
        if p_score is not None:
            weighted_sum += p_score * pweight
            active_weight_total += pweight
            pillar_measured_weights[pid] = possible
        else:
            insufficient_pillars.append(pid)

    overall = round(weighted_sum / active_weight_total, 1) if active_weight_total > 0 else None
    provisional = bool(insufficient_pillars) or active_weight_total < sum(PILLAR_WEIGHTS.values()) - 1e-9

    delta = None
    delta_lfl = None
    lfl_count = 0
    warnings: list[str] = list(override_warnings or [])
    if previous and isinstance(previous.get("overall_score"), (int, float)) and overall is not None:
        prev_rv = previous.get("rubric_version")
        if prev_rv and prev_rv != RUBRIC_VERSION:
            warnings.append(
                f"Rubric version mismatch (previous={prev_rv}, current={RUBRIC_VERSION}); score delta may not be directly comparable."
            )
        delta = round(overall - previous["overall_score"], 1)
        prev_checks = previous.get("checks")
        if isinstance(prev_checks, list):
            curr_ids = {c["id"] for c in checks if c.get("status") in STATUS_SCORE}
            prev_ids = {c["id"] for c in prev_checks if isinstance(c, dict) and c.get("status") in STATUS_SCORE}
            shared = curr_ids & prev_ids
            if curr_ids != prev_ids:
                warnings.append(
                    f"Measured check sets differ ({len(shared)} overlapping); compare `delta_like_for_like` rather than raw `delta_vs_previous`."
                )
            curr_lfl, lfl_count = _compute_weighted_score(checks, shared)
            prev_lfl, _ = _compute_weighted_score(prev_checks, shared)
            if curr_lfl is not None and prev_lfl is not None:
                delta_lfl = round(curr_lfl - prev_lfl, 1)

    top_fixes = []
    for c in checks:
        if c["status"] in ("fail", "warn"):
            pid = c["pillar"]
            p_meas_w = pillar_measured_weights.get(pid, 0.0)
            if p_meas_w > 0 and active_weight_total > 0:
                loss = (
                    ((1.0 - STATUS_SCORE[c["status"]]) * float(c.get("weight", 1.0)) / p_meas_w)
                    * (PILLAR_WEIGHTS.get(pid, 0.1) / active_weight_total)
                    * 100.0
                )
            else:
                loss = 0.0
            top_fixes.append({
                "id": c["id"],
                "pillar": PILLAR_LABELS.get(pid, pid),
                "label": c["label"],
                "status": c["status"],
                "impact_points_est": round(loss, 1),
                "note": c.get("note", ""),
            })
    top_fixes.sort(key=lambda x: (-x["impact_points_est"], x["status"] != "fail"))

    return _contracts.wrap_artifact("scorecard", {
        "domain": domain,
        "rubric_version": RUBRIC_VERSION,
        "min_pillar_evidence_share": MIN_PILLAR_EVIDENCE_SHARE,
        "overall_score": overall,
        "provisional": provisional,
        "grade": grade_band(overall),
        "delta_vs_previous": delta,
        "delta_like_for_like": delta_lfl,
        "like_for_like_check_count": lfl_count,
        "warnings": warnings,
        "measured_checks": measured_total,
        "total_checks": total_items,
        "coverage": f"{measured_total}/{total_items} checks measured",
        "inputs_used": inputs_used or ["preflight"],
        "rubric_disclaimer": RUBRIC_DISCLAIMER,
        "pillars": pillars,
        "top_fixes": top_fixes[:8],
        "checks": checks,
    })


def render_markdown(sc: dict) -> str:
    delta_str = ""
    if sc.get("delta_vs_previous") is not None:
        d = sc["delta_vs_previous"]
        delta_str = f" (`{'+' if d >= 0 else ''}{d}` vs. previous)"
    prov_lbl = " *(Provisional — one or more pillars below minimum evidence share)*" if sc.get("provisional") else ""
    lines = [
        f"# Audit Health Scorecard: {sc['domain'] or 'Website'}",
        "",
        f"**Overall Rubric Score:** **{sc['overall_score']} / 100** (Grade `{sc['grade']}`){delta_str}{prov_lbl}  ",
        f"**Measurement Coverage:** `{sc['coverage']}` *(unverified checks excluded from denominator)*",
        "",
        "| Pillar | Weight | Score | Grade | Coverage |",
        "| :--- | :--- | :--- | :--- | :--- |",
    ]
    for p in sc["pillars"].values():
        if p.get("status") == "insufficient_evidence":
            sc_txt = "Insufficient evidence"
        else:
            sc_txt = f"{p['score']}/100" if p["score"] is not None else "Unverified"
        lines.append(f"| {p['label']} | {p['weight_pct']}% | {sc_txt} | `{p['grade']}` | `{p['measured_checks']}/{p['total_checks']}` |")
    perf = sc["pillars"].get("performance_cwv") or {}
    perf_sources = perf.get("data_sources")
    if isinstance(perf_sources, dict):
        active = [f"{src} {cnt}" for src, cnt in sorted(perf_sources.items()) if cnt > 0]
        if active:
            lines.append("")
            lines.append(f"Sources: {', '.join(active)}")

    if sc["top_fixes"]:
        lines += ["", "## Top Priority Fixes (By Weighted Rubric Recovery)", ""]
        for i, fx in enumerate(sc["top_fixes"][:5], 1):
            note = f" ({fx['note']})" if fx["note"] else ""
            lines.append(f"{i}. **[{fx['status'].upper()}] {fx['label']}** ({fx['pillar']}){note}")

    lines += ["", f"*{sc['rubric_disclaimer']}*", ""]
    return "\n".join(lines)


def list_known_checks() -> list[dict]:
    """Return authoritative catalog directly from CHECK_REGISTRY."""
    return [
        {
            "id": spec.id,
            "pillar": spec.pillar,
            "label": spec.label,
            "default_weight": spec.weight,
            "default_source": spec.source,
            "applies_to": list(spec.applies_to),
        }
        for spec in CHECK_SPECS
    ]


def apply_vertical_profile(checks: list[dict], vertical: str | None, crawl: dict | None = None) -> list[dict]:
    """Load references/verticals/<vertical>.json and apply weight overrides, not_applicable, and Shopify checks."""
    if not vertical:
        return checks
    vp = Path(__file__).resolve().parent.parent / "references" / "verticals" / f"{vertical.lower()}.json"
    if not vp.is_file():
        return checks
    profile = json.loads(vp.read_text(encoding="utf-8"))
    by_id = {c["id"]: c for c in checks}
    for cid, new_w in (profile.get("weight_overrides") or {}).items():
        if cid in by_id:
            try:
                by_id[cid]["weight"] = float(new_w)
            except (TypeError, ValueError):
                pass
    for cid in profile.get("not_applicable") or ():
        if cid in by_id:
            by_id[cid]["status"] = "not_applicable"
    if vertical.lower() == "shopify" and isinstance(crawl, dict):
        sh = (crawl.get("summary") or {}).get("shopify_signals") or {}
        if sh:
            col_n = int(sh.get("collection_product_non_self_canonicals") or 0)
            par_n = int(sh.get("indexable_variant_or_sort_urls") or 0)
            dup_n = int(sh.get("duplicate_product_jsonld_pages") or 0)
            scr_n = int(sh.get("max_third_party_script_hosts") or 0)
            checks.append(make_check("shopify_collection_product_canonicals", "pass" if col_n == 0 else "warn", f"{col_n} collection-nested URL(s) with non-self canonical"))
            checks.append(make_check("shopify_indexable_params", "pass" if par_n == 0 else "warn", f"{par_n} indexable variant/sort URL(s)"))
            checks.append(make_check("shopify_duplicate_product_schema", "pass" if dup_n == 0 else "warn", f"{dup_n} page(s) with duplicate Product JSON-LD"))
            checks.append(make_check("shopify_third_party_scripts", "pass" if scr_n <= 15 else "warn", f"max {scr_n} third-party script host(s) on a page"))
    return checks


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Compute deterministic Audit Health Scorecard.")
    ap.add_argument("preflight_json", nargs="?", help="Path to preflight.json")
    ap.add_argument("--list-checks", action="store_true", help="Print all known check IDs, pillars, and default weights as JSON")
    ap.add_argument("--vertical", help="Optional vertical profile name (shopify, ecommerce, saas, publishing, local)")
    ap.add_argument("--crawl", help="Optional site-crawl.json to score full-site findings automatically")
    ap.add_argument("--schema-report", help="Optional schema-report.json from schema_audit.py")
    ap.add_argument("--psi", help="Optional psi.json from psi_check.py (adds CrUX field CWV checks)")
    ap.add_argument("--checks", help="Optional JSON file overriding/adding browser-verified check statuses")
    ap.add_argument("--previous", help="Optional prior scorecard.json for delta calculation")
    ap.add_argument("--out", help="Optional path to write scorecard.json instead of stdout")
    ap.add_argument("--markdown", help="Optional path to write Markdown scorecard summary")
    args = ap.parse_args(argv)

    if args.list_checks:
        print(json.dumps({"rubric_version": RUBRIC_VERSION, "allowed_statuses": sorted(VALID_STATUSES), "checks": list_known_checks()}, indent=2))
        return 0
    if not args.preflight_json:
        ap.error("preflight_json is required unless --list-checks is passed.")

    pf = json.loads(Path(args.preflight_json).read_text(encoding="utf-8"))
    domain = pf.get("canonical_domain_key") or pf.get("input_url", "")
    checks = seed_checks_from_preflight(pf)
    inputs_used = ["preflight"]
    override_warnings: list[str] = []

    if args.crawl:
        crawl = json.loads(Path(args.crawl).read_text(encoding="utf-8"))
        checks = apply_crawl_checks(checks, crawl)
        inputs_used.append("crawl")

    if args.schema_report:
        srep = json.loads(Path(args.schema_report).read_text(encoding="utf-8"))
        checks = apply_schema_report_checks(checks, srep)
        inputs_used.append("schema_report")

    if args.psi:
        psi = json.loads(Path(args.psi).read_text(encoding="utf-8"))
        before = len(checks)
        checks = apply_psi_checks(checks, psi)
        inputs_used.append("psi_crux" if len(checks) > before or psi.get("field_data_available") else "psi_no_field_data")

    if args.checks:
        overrides = json.loads(Path(args.checks).read_text(encoding="utf-8"))
        checks = merge_overrides(checks, overrides, warnings=override_warnings)
        inputs_used.append("browser_overrides")

    crawl_obj = json.loads(Path(args.crawl).read_text(encoding="utf-8")) if args.crawl else None
    if args.vertical:
        checks = apply_vertical_profile(checks, args.vertical, crawl=crawl_obj)
        inputs_used.append(f"vertical:{args.vertical.lower()}")

    prev = json.loads(Path(args.previous).read_text(encoding="utf-8")) if args.previous else None
    sc = compute_scorecard(checks, domain=domain, previous=prev, inputs_used=inputs_used, override_warnings=override_warnings)

    if args.markdown:
        Path(args.markdown).write_text(render_markdown(sc), encoding="utf-8")

    payload = json.dumps(sc, indent=2)
    if args.out:
        Path(args.out).write_text(payload + "\n", encoding="utf-8")
    else:
        print(payload)
    return 0


if __name__ == "__main__":
    sys.exit(main())
