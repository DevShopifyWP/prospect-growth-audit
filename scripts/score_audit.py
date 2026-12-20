#!/usr/bin/env python3
"""Deterministic, transparent Evidence-Based Audit Health Rubric scorer."""

import argparse
import json
import sys
from pathlib import Path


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
        "rubric_version": "1.1.0",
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
RUBRIC_VERSION: str = str(_SCORING_CFG.get("rubric_version", "1.1.0"))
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
    items.append(check("http_200_home", "technical_crawl", "Homepage returns HTTP 200", "pass" if st == 200 else ("fail" if st is not None else "unverified"), 2.0, f"status={st}"))

    all_https = all(v.get("enforces_https") for v in variants) if variants else None
    max_hops = max((v.get("redirect_count") or 0 for v in variants), default=0)
    if all_https is False:
        items.append(check("https_variants", "technical_crawl", "All host variants enforce HTTPS cleanly", "fail", 1.5, "At least one variant failed to reach HTTPS."))
    elif variants and max_hops > 1:
        items.append(check("https_variants", "technical_crawl", "All host variants enforce HTTPS cleanly", "warn", 1.5, f"Multi-hop redirect chain detected ({max_hops} hops)."))
    elif variants:
        items.append(check("https_variants", "technical_crawl", "All host variants enforce HTTPS cleanly", "pass", 1.5))
    else:
        items.append(check("https_variants", "technical_crawl", "All host variants enforce HTTPS cleanly", "unverified", 1.5))

    rb_st = robots.get("status")
    items.append(check("robots_accessible", "technical_crawl", "robots.txt accessible (HTTP 200)", "pass" if rb_st == 200 else ("warn" if rb_st == 404 else "fail"), 1.0, f"status={rb_st}"))

    sm_st = sm.get("root_status")
    sm_cnt = sm.get("total_urls_sampled", 0)
    if sm_st == 200 and sm_cnt > 0:
        items.append(check("sitemap_health", "technical_crawl", "XML sitemap healthy and populated", "pass", 1.5, f"{sm_cnt} URLs sampled"))
    elif sm_st == 200:
        items.append(check("sitemap_health", "technical_crawl", "XML sitemap healthy and populated", "warn", 1.5, "Sitemap returned 200 with 0 URLs sampled."))
    else:
        items.append(check("sitemap_health", "technical_crawl", "XML sitemap healthy and populated", "fail", 1.5, f"status={sm_st}"))

    susp = sm.get("suspicious_url_flags") or {}
    if susp:
        sev = "fail" if any(k in susp for k in ("test_page_or_product", "raw_elementor_slug", "demo_blog_slug")) else "warn"
        items.append(check("sitemap_clean", "technical_crawl", "Sitemap free of test/demo/utility clutter", sev, 1.5, f"Flags: {', '.join(sorted(susp.keys()))}"))
    elif sm_st == 200:
        items.append(check("sitemap_clean", "technical_crawl", "Sitemap free of test/demo/utility clutter", "pass", 1.5))

    if tls:
        if tls.get("partial_chain_suspected") or (isinstance(tls.get("days_until_expiry"), int) and tls["days_until_expiry"] <= 0):
            items.append(check("tls_health", "technical_crawl", "TLS certificate valid with full chain", "fail", 1.5, f"partial_chain={tls.get('partial_chain_suspected')}, days_left={tls.get('days_until_expiry')}"))
        elif tls.get("expires_soon"):
            items.append(check("tls_health", "technical_crawl", "TLS certificate valid with full chain", "warn", 1.5, f"Expires in {tls.get('days_until_expiry')} days."))
        elif tls.get("openssl_verified"):
            items.append(check("tls_health", "technical_crawl", "TLS certificate valid with full chain", "pass", 1.5, f"{tls.get('days_until_expiry')} days left"))
        else:
            items.append(check("tls_health", "technical_crawl", "TLS certificate valid with full chain", "unverified", 1.5))

    sec_missing = hp.get("security_headers_missing")
    if isinstance(sec_missing, list):
        core_missing = [h for h in ("strict-transport-security", "x-content-type-options", "x-frame-options", "referrer-policy") if h in sec_missing]
        if len(core_missing) == 0:
            items.append(check("security_headers", "technical_crawl", "Baseline security headers present", "pass", 0.75))
        elif len(core_missing) <= 2:
            items.append(check("security_headers", "technical_crawl", "Baseline security headers present", "warn", 0.75, f"Missing: {', '.join(core_missing)}"))
        else:
            items.append(check("security_headers", "technical_crawl", "Baseline security headers present", "fail", 0.75, f"Missing: {', '.join(core_missing)}"))
    else:
        items.append(check("security_headers", "technical_crawl", "Baseline security headers present", "unverified", 0.75, "Header scan missing from preflight.json."))

    if html:
        has_ga = bool(an.get("ga4") or an.get("gtm"))
        items.append(check("analytics_tag", "technical_crawl", "GA4 or GTM tag detected on homepage", "pass" if has_ga else "warn", 1.0, "Account conversion firing still requires access." if has_ga else "No GA4/GTM tag detected in raw HTML; verify in rendered DOM."))
    else:
        items.append(check("analytics_tag", "technical_crawl", "GA4 or GTM tag detected on homepage", "unverified", 1.0, "Homepage HTML quick scan missing from preflight.json."))

    # --- Pillar 2: Performance & CWV (Lab) ---
    cc = str(cache.get("cache-control") or "").lower()
    if any(t in cc for t in ("no-store", "no-cache")):
        items.append(check("page_caching", "performance_cwv", "Public page cacheable (no `no-store`)", "fail", 2.0, f"Cache-Control: {cache.get('cache-control')}"))
    elif cc:
        items.append(check("page_caching", "performance_cwv", "Public page cacheable (no `no-store`)", "pass", 2.0, f"Cache-Control: {cache.get('cache-control')}"))
    else:
        items.append(check("page_caching", "performance_cwv", "Public page cacheable (no `no-store`)", "unverified", 2.0))

    items.append(check("lab_lcp_ttfb", "performance_cwv", "Lab LCP/TTFB within acceptable range", "unverified", 2.5, "Run browser/Lighthouse check to measure.", source="browser"))
    items.append(check("lab_inp_cls", "performance_cwv", "Lab responsiveness & layout stability", "unverified", 2.0, "Run browser UX probe / DevTools check.", source="browser"))

    # --- Pillar 3: On-Page & Content ---
    if html:
        t_len = html.get("title_length") or 0
        if 15 <= t_len <= 65:
            items.append(check("title_tag", "onpage_content", "Unique, descriptive homepage title tag", "pass", 1.5, f"{t_len} chars"))
        elif t_len > 0:
            items.append(check("title_tag", "onpage_content", "Unique, descriptive homepage title tag", "warn", 1.5, f"{t_len} chars (review rewrite triggers)"))
        else:
            items.append(check("title_tag", "onpage_content", "Unique, descriptive homepage title tag", "fail", 1.5, "Missing <title>"))

        md_len = html.get("meta_description_length") or 0
        items.append(check("meta_description", "onpage_content", "Homepage meta description present", "pass" if 70 <= md_len <= 170 else ("warn" if md_len > 0 else "fail"), 1.0, f"{md_len} chars"))

        h1_c = html.get("h1_count") or 0
        items.append(check("h1_structure", "onpage_content", "Single clear H1 on homepage", "pass" if h1_c == 1 else ("warn" if h1_c > 1 else "fail"), 1.5, f"h1_count={h1_c}"))

        img_c = ql.get("img_count") or 0
        img_miss = ql.get("img_missing_alt") or 0
        if img_c > 0:
            ratio = img_miss / img_c
            items.append(check("img_alt_text", "onpage_content", "Meaningful homepage images have alt text", "pass" if ratio == 0 else ("warn" if ratio < 0.5 else "fail"), 1.0, f"{img_miss}/{img_c} missing alt"))
    else:
        items.append(check("title_tag", "onpage_content", "Unique, descriptive homepage title tag", "unverified", 1.5, "Homepage HTML quick scan missing."))
        items.append(check("meta_description", "onpage_content", "Homepage meta description present", "unverified", 1.0, "Homepage HTML quick scan missing."))
        items.append(check("h1_structure", "onpage_content", "Single clear H1 on homepage", "unverified", 1.5, "Homepage HTML quick scan missing."))

    items.append(check("eeat_and_depth", "onpage_content", "Original expertise, depth & intent alignment", "unverified", 2.0, "Verify during live inspection.", source="browser"))

    # --- Pillar 4: Structured Data & Schema ---
    if html:
        og_issues = html.get("og_image_issues") or []
        items.append(check("og_image_clean", "structured_data", "og:image uses clean HTTPS production domain", "fail" if og_issues else ("pass" if html.get("og_image") else "warn"), 1.0, ", ".join(og_issues) if og_issues else ("present" if html.get("og_image") else "missing og:image")))
    else:
        items.append(check("og_image_clean", "structured_data", "og:image uses clean HTTPS production domain", "unverified", 1.0, "Homepage HTML quick scan missing."))
    items.append(check("rendered_schema", "structured_data", "Rendered-DOM JSON-LD matches visible content", "unverified", 2.5, "Static HTML cannot verify JS-injected schema; confirm in browser.", source="browser"))

    # --- Pillar 5: AI Search Access & Readiness ---
    # Training bot blocks (GPTBot, ClaudeBot, Google-Extended, Applebot-Extended) are NEUTRAL policy choices, NOT penalized.
    gb = ai_flat.get("Googlebot")
    items.append(check("googlebot_allowed", "ai_search_readiness", "Googlebot allowed (Search, AI Overviews, AI Mode)", "fail" if gb == "disallowed_root" else ("pass" if gb else "unverified"), 2.5, f"Googlebot={gb}"))

    search_bots = ("OAI-SearchBot", "Claude-SearchBot", "PerplexityBot", "Applebot")
    blocked_search = [b for b in search_bots if ai_flat.get(b) == "disallowed_root"]
    if ai_flat:
        items.append(check("ai_search_bots", "ai_search_readiness", "Live AI search/citation crawlers allowed", "pass" if not blocked_search else ("warn" if len(blocked_search) < len(search_bots) else "fail"), 2.0, f"Blocked: {', '.join(blocked_search)}" if blocked_search else "None blocked in robots.txt (CDN/WAF requires access)."))
    else:
        items.append(check("ai_search_bots", "ai_search_readiness", "Live AI search/citation crawlers allowed", "unverified", 2.0))

    items.append(check("entity_and_fanout", "ai_search_readiness", "Clear entity, pricing/specs & decision-stage answers", "unverified", 2.0, "Assess during content & SERP review.", source="browser"))

    # --- Pillar 6: UI/UX, Accessibility & CRO ---
    if ql:
        empty_h = ql.get("empty_href_links") or 0
        hash_h = ql.get("hash_only_links") or 0
        if empty_h > 0 or hash_h >= 3:
            items.append(check("dead_links_home", "ux_accessibility_cro", "Homepage free of empty/dead `#` links", "fail", 1.5, f"empty={empty_h}, hash={hash_h}"))
        elif hash_h > 0:
            items.append(check("dead_links_home", "ux_accessibility_cro", "Homepage free of empty/dead `#` links", "warn", 1.5, f"hash={hash_h}"))
        else:
            items.append(check("dead_links_home", "ux_accessibility_cro", "Homepage free of empty/dead `#` links", "pass", 1.5))
    else:
        items.append(check("dead_links_home", "ux_accessibility_cro", "Homepage free of empty/dead `#` links", "unverified", 1.5, "Link scan missing from preflight.json."))

    items.append(check("mobile_overflow_tap", "ux_accessibility_cro", "Mobile overflow, tap targets & focus checks", "unverified", 2.0, "Run Playwright UX/DOM probe at 390x844.", source="browser"))
    items.append(check("three_answers_cta", "ux_accessibility_cro", "Three Answers Test & clear visible primary CTA", "unverified", 2.0, "Verify hero at desktop & phone width.", source="browser"))
    items.append(check("conversion_flow", "ux_accessibility_cro", "Primary enquiry/checkout flow friction-free", "unverified", 2.0, "Walk funnel up to (never clicking) final submit.", source="browser"))

    return items


def apply_crawl_checks(checks: list[dict], crawl: dict) -> list[dict]:
    """Fold full-site crawl counts into scorecard checks automatically."""
    s = crawl.get("summary") or {}
    ic = s.get("issue_counts") or {}
    pages = max(1, int(s.get("pages_crawled") or 0))

    err_pg = int(ic.get("error_pages_4xx_5xx") or 0)
    checks.append(check("crawl_error_pages", "technical_crawl", "Site crawl free of 4xx/5xx error pages", "pass" if err_pg == 0 else ("warn" if err_pg <= 2 else "fail"), 2.0, f"{err_pg} error page(s) across {pages} crawled", source="crawl"))

    brk = int(ic.get("broken_internal_links") or 0)
    checks.append(check("crawl_broken_links", "technical_crawl", "No broken internal links found in crawl", "pass" if brk == 0 else "fail", 2.0, f"{brk} broken internal link(s)", source="crawl"))

    sm_bad = int(ic.get("sitemap_urls_non_200") or 0) + int(ic.get("robots_blocked_sitemap_urls") or 0)
    orph = int(ic.get("orphan_sitemap_urls") or 0)
    sm_status = "pass" if (sm_bad == 0 and orph == 0) else ("fail" if sm_bad > 0 else "warn")
    checks.append(check("crawl_sitemap_clean", "technical_crawl", "Sitemap URLs return 200, unblocked, and linked", sm_status, 1.5, f"non200/blocked={sm_bad}, orphan={orph}", source="crawl"))

    meta_issues = (
        int(ic.get("missing_titles") or 0)
        + int(ic.get("duplicate_titles") or 0)
        + int(ic.get("missing_meta_descriptions") or 0)
        + int(ic.get("missing_h1") or 0)
    )
    meta_st = "pass" if meta_issues == 0 else ("warn" if meta_issues <= max(2, pages // 10) else "fail")
    checks.append(check("crawl_meta_dupes", "onpage_content", "Unique titles, meta descriptions & H1s across crawl", meta_st, 2.0, f"{meta_issues} title/meta/H1 issue(s)", source="crawl"))

    thin = int(ic.get("thin_pages_under_200_words") or 0)
    thin_ratio = thin / pages
    thin_st = "pass" if thin == 0 else ("warn" if thin_ratio <= 0.1 else "fail")
    checks.append(check("crawl_thin_pages", "onpage_content", "Main-content depth (`>=200` words) across crawl", thin_st, 1.5, f"{thin}/{pages} thin page(s)", source="crawl"))

    inv_ld = int(ic.get("invalid_json_ld_pages") or 0) + int(ic.get("staging_schema_pages") or 0)
    checks.append(check("crawl_jsonld_errors", "structured_data", "Crawl free of invalid/staging JSON-LD blocks", "pass" if inv_ld == 0 else "fail", 1.5, f"{inv_ld} page(s) with invalid or staging JSON-LD", source="crawl"))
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


def merge_overrides(checks: list[dict], overrides_data: dict | list) -> list[dict]:
    by_id = {c["id"]: c for c in checks}
    incoming = overrides_data.get("checks", overrides_data) if isinstance(overrides_data, dict) else overrides_data
    for ov in incoming:
        if not isinstance(ov, dict) or "id" not in ov:
            continue
        cid = ov["id"]
        if cid in by_id:
            by_id[cid].update({k: v for k, v in ov.items() if k in ("status", "note", "weight", "label", "pillar")})
            by_id[cid]["source"] = ov.get("source", "browser")
        elif ov.get("pillar") in PILLAR_WEIGHTS:
            c = check(cid, ov["pillar"], str(ov.get("label", cid)), str(ov.get("status", "unverified")), float(ov.get("weight", 1.0)), str(ov.get("note", "")), str(ov.get("source", "browser")))
            checks.append(c)
            by_id[cid] = c
    return checks


def compute_scorecard(checks: list[dict], domain: str = "", previous: dict | None = None, inputs_used: list[str] | None = None) -> dict:
    pillars: dict[str, dict] = {}
    weighted_sum = 0.0
    active_weight_total = 0.0
    measured_total = 0
    total_items = 0

    for pid, pweight in PILLAR_WEIGHTS.items():
        p_checks = [c for c in checks if c["pillar"] == pid and c["status"] != "not_applicable"]
        measured = [c for c in p_checks if c["status"] in STATUS_SCORE]
        total_items += len(p_checks)
        measured_total += len(measured)

        earned = sum(STATUS_SCORE[c["status"]] * float(c.get("weight", 1.0)) for c in measured)
        possible = sum(float(c.get("weight", 1.0)) for c in measured)
        p_score = round((earned / possible) * 100, 1) if possible > 0 else None

        p_entry = {
            "label": PILLAR_LABELS[pid],
            "weight_pct": round(pweight * 100),
            "score": p_score,
            "grade": grade_band(p_score),
            "measured_checks": len(measured),
            "total_checks": len(p_checks),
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

    overall = round(weighted_sum / active_weight_total, 1) if active_weight_total > 0 else None
    delta = None
    warnings: list[str] = []
    if previous and isinstance(previous.get("overall_score"), (int, float)) and overall is not None:
        prev_rv = previous.get("rubric_version")
        if prev_rv and prev_rv != RUBRIC_VERSION:
            warnings.append(
                f"Rubric version mismatch (previous={prev_rv}, current={RUBRIC_VERSION}); score delta may not be directly comparable."
            )
        delta = round(overall - previous["overall_score"], 1)

    top_fixes = []
    for c in checks:
        if c["status"] in ("fail", "warn"):
            loss = (1.0 - STATUS_SCORE[c["status"]]) * float(c.get("weight", 1.0)) * PILLAR_WEIGHTS.get(c["pillar"], 0.1) * 100
            top_fixes.append({
                "id": c["id"],
                "pillar": PILLAR_LABELS.get(c["pillar"], c["pillar"]),
                "label": c["label"],
                "status": c["status"],
                "impact_points_est": round(loss, 1),
                "note": c.get("note", ""),
            })
    top_fixes.sort(key=lambda x: (-x["impact_points_est"], x["status"] != "fail"))

    return {
        "domain": domain,
        "rubric_version": RUBRIC_VERSION,
        "overall_score": overall,
        "grade": grade_band(overall),
        "delta_vs_previous": delta,
        "warnings": warnings,
        "measured_checks": measured_total,
        "total_checks": total_items,
        "coverage": f"{measured_total}/{total_items} checks measured",
        "inputs_used": inputs_used or ["preflight"],
        "rubric_disclaimer": RUBRIC_DISCLAIMER,
        "pillars": pillars,
        "top_fixes": top_fixes[:8],
        "checks": checks,
    }


def render_markdown(sc: dict) -> str:
    delta_str = ""
    if sc.get("delta_vs_previous") is not None:
        d = sc["delta_vs_previous"]
        delta_str = f" (`{'+' if d >= 0 else ''}{d}` vs. previous)"
    lines = [
        f"# Audit Health Scorecard: {sc['domain'] or 'Website'}",
        "",
        f"**Overall Rubric Score:** **{sc['overall_score']} / 100** (Grade `{sc['grade']}`){delta_str}  ",
        f"**Measurement Coverage:** `{sc['coverage']}` *(unverified checks excluded from denominator)*",
        "",
        "| Pillar | Weight | Score | Grade | Coverage |",
        "| :--- | :--- | :--- | :--- | :--- |",
    ]
    for p in sc["pillars"].values():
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


def main() -> int:
    ap = argparse.ArgumentParser(description="Compute deterministic Audit Health Scorecard.")
    ap.add_argument("preflight_json", help="Path to preflight.json")
    ap.add_argument("--crawl", help="Optional site-crawl.json to score full-site findings automatically")
    ap.add_argument("--schema-report", help="Optional schema-report.json from schema_audit.py")
    ap.add_argument("--psi", help="Optional psi.json from psi_check.py (adds CrUX field CWV checks)")
    ap.add_argument("--checks", help="Optional JSON file overriding/adding browser-verified check statuses")
    ap.add_argument("--previous", help="Optional prior scorecard.json for delta calculation")
    ap.add_argument("--out", help="Optional path to write scorecard.json instead of stdout")
    ap.add_argument("--markdown", help="Optional path to write Markdown scorecard summary")
    args = ap.parse_args()

    pf = json.loads(Path(args.preflight_json).read_text(encoding="utf-8"))
    domain = pf.get("canonical_domain_key") or pf.get("input_url", "")
    checks = seed_checks_from_preflight(pf)
    inputs_used = ["preflight"]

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
        checks = merge_overrides(checks, overrides)
        inputs_used.append("browser_overrides")

    prev = json.loads(Path(args.previous).read_text(encoding="utf-8")) if args.previous else None
    sc = compute_scorecard(checks, domain=domain, previous=prev, inputs_used=inputs_used)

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
