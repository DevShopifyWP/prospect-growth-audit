#!/usr/bin/env python3
"""Zero-dependency, polite, SSRF-safe full-site SEO crawler for prospect-growth-audit."""

import argparse
import collections
import datetime
import email.utils
import json
import math
import random
import re
import sys
import threading
import time
import urllib.parse
from concurrent.futures import FIRST_COMPLETED, Future, ThreadPoolExecutor, wait
from html.parser import HTMLParser
from pathlib import Path

# Reuse SSRF-safe safe_open & RFC 9309 robots helpers from sibling preflight_check.py
sys.path.insert(0, str(Path(__file__).resolve().parent))
import _contracts  # noqa: E402
import _rules  # noqa: E402
import preflight_check as pc  # noqa: E402

SKIP_EXTENSIONS = (
    ".jpg", ".jpeg", ".png", ".gif", ".webp", ".svg", ".ico", ".avif",
    ".pdf", ".zip", ".gz", ".tar", ".mp4", ".mp3", ".webm", ".woff", ".woff2", ".ttf",
    ".css", ".js", ".mjs", ".xml", ".json",
)
BOILERPLATE_TAGS = {"nav", "header", "footer", "aside", "noscript", "svg"}
UNSAFE_QUERY_HINTS = (
    "add-to-cart=",
    "remove_item=",
    "logout",
    "wp-login",
    "wc-ajax=",
    "sort_by=",
    "filter.",
    "variant=",
    "sessionid",
    "phpsessid",
    "sid=",
)
TRACKING_QUERY_PARAMS = frozenset({
    "gclid",
    "fbclid",
    "msclkid",
    "dclid",
    "gbraid",
    "wbraid",
    "mc_cid",
    "mc_eid",
    "srsltid",
    "_ga",
    "_gl",
})
MAX_QUERY_VARIANTS_PER_PATH = 3
MAX_ROBOTS_CRAWL_DELAY_SEC = 10.0
_UNRESERVED_CHARS = frozenset("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-._~")
UTILITY_PATH_RE = re.compile(r"/(cart|checkout|my-account|privacy|terms|cookie|wp-admin|wp-login)/?", re.I)


class _PageParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.in_title = False
        self.in_h1 = False
        self.in_script = False
        self.in_style = False
        self.in_ld_json = False
        self.title_parts: list[str] = []
        self.h1_parts: list[str] = []
        self.h1_count = 0
        self.html_lang: str | None = None
        self.meta_desc: str | None = None
        self.meta_robots: str | None = None
        self.canonical: str | None = None
        self.hreflang_count = 0
        self.hreflang_pairs: list[tuple[str, str]] = []
        self.links: list[str] = []
        self.img_count = 0
        self.img_missing_alt = 0
        self.word_chunks: list[str] = []
        self.all_word_chunks: list[str] = []
        self.boilerplate_depth = 0
        self.ld_json_chunks: list[str] = []
        self._ld_buf: list[str] = []
        self.script_srcs: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        a = {k.lower(): (v if v is not None else "") for k, v in attrs}
        t = tag.lower()
        if t == "html":
            self.html_lang = a.get("lang", "").strip() or None
        elif t in BOILERPLATE_TAGS:
            self.boilerplate_depth += 1
        elif t == "title":
            self.in_title = True
        elif t == "h1":
            self.in_h1 = True
            self.h1_count += 1
        elif t == "style":
            self.in_style = True
        elif t == "script":
            self.in_script = True
            src = a.get("src", "").strip()
            if src:
                self.script_srcs.append(src)
            if "ld+json" in a.get("type", "").lower():
                self.in_ld_json = True
                self._ld_buf = []
        elif t == "meta":
            name = a.get("name", "").lower()
            if name == "description" and self.meta_desc is None:
                self.meta_desc = a.get("content", "").strip()
            elif name == "robots" and self.meta_robots is None:
                self.meta_robots = a.get("content", "").strip()
        elif t == "link":
            rel = a.get("rel", "").lower().split()
            if "canonical" in rel and self.canonical is None:
                self.canonical = a.get("href", "").strip() or None
            attr_hl = a.get("hreflang", "").strip()
            if "alternate" in rel and attr_hl:
                self.hreflang_count += 1
                self.hreflang_pairs.append((attr_hl.lower(), a.get("href", "").strip()))
        elif t == "a":
            href = a.get("href", "").strip()
            if href and not href.startswith(("#", "mailto:", "tel:", "javascript:")):
                self.links.append(href)
        elif t == "img":
            self.img_count += 1
            if not a.get("alt", "").strip():
                self.img_missing_alt += 1

    def handle_endtag(self, tag: str) -> None:
        t = tag.lower()
        if t in BOILERPLATE_TAGS and self.boilerplate_depth > 0:
            self.boilerplate_depth -= 1
        elif t == "title":
            self.in_title = False
        elif t == "h1":
            self.in_h1 = False
        elif t == "style":
            self.in_style = False
        elif t == "script":
            self.in_script = False
            if self.in_ld_json:
                self.in_ld_json = False
                chunk = "".join(self._ld_buf).strip()
                if chunk:
                    self.ld_json_chunks.append(chunk)

    def handle_data(self, data: str) -> None:
        if self.in_title:
            self.title_parts.append(data)
        elif self.in_h1 and self.h1_count == 1:
            self.h1_parts.append(data)
        elif self.in_ld_json:
            self._ld_buf.append(data)
        elif not self.in_script and not self.in_style:
            stripped = data.strip()
            if stripped:
                self.all_word_chunks.append(stripped)
                if self.boilerplate_depth == 0:
                    self.word_chunks.append(stripped)


def _normalize_percent_encoding(segment: str) -> str:
    """Uppercase hex escapes and decode escapes of RFC 3986 unreserved characters."""
    def _repl(m: re.Match[str]) -> str:
        hex_part = m.group(1)
        ch = chr(int(hex_part, 16))
        if ch in _UNRESERVED_CHARS:
            return ch
        return f"%{hex_part.upper()}"

    return re.sub(r"%([0-9A-Fa-f]{2})", _repl, segment)


def _is_tracking_param(key: str) -> bool:
    low = key.lower()
    return low.startswith("utm_") or low in TRACKING_QUERY_PARAMS


def canonicalize_crawl_url(url: str) -> str:
    parsed = urllib.parse.urlparse(url)
    scheme = parsed.scheme.lower()
    host = (parsed.hostname or "").lower().rstrip(".")
    if ":" in host:
        netloc_host = f"[{host}]"
    else:
        netloc_host = host
    try:
        port = parsed.port
    except ValueError:
        port = None
    default_port = 80 if scheme == "http" else (443 if scheme == "https" else None)
    netloc = f"{netloc_host}:{port}" if (port is not None and port != default_port) else netloc_host

    path = _normalize_percent_encoding(parsed.path or "/")
    query_pairs = [
        (_normalize_percent_encoding(k), _normalize_percent_encoding(v))
        for k, v in urllib.parse.parse_qsl(parsed.query, keep_blank_values=True)
        if not _is_tracking_param(k)
    ]
    query_pairs.sort()
    query = urllib.parse.urlencode(query_pairs, doseq=True)
    return urllib.parse.urlunparse((scheme, netloc, path, "", query, ""))


def should_crawl(url: str, base_host: str) -> bool:
    p = urllib.parse.urlparse(url)
    if p.scheme not in ("http", "https"):
        return False
    host = (p.hostname or "").lower().removeprefix("www.")
    if host != base_host:
        return False
    low_path = p.path.lower()
    if low_path.endswith(SKIP_EXTENSIONS):
        return False
    low_q = p.query.lower()
    if any(h in low_q for h in UNSAFE_QUERY_HINTS):
        return False
    return True


def _extract_schema_info(chunks: list[str], own_hosts: set[str] | None = None) -> tuple[list[str], int, list[str]]:
    types: set[str] = set()
    invalid_count = 0
    staging_hits: set[str] = set()

    def walk(node: object) -> None:
        if isinstance(node, dict):
            t = node.get("@type")
            if isinstance(t, str):
                types.add(t)
            elif isinstance(t, list):
                types.update(str(x) for x in t)
            for v in node.values():
                walk(v)
        elif isinstance(node, list):
            for item in node:
                walk(item)

    for chunk in chunks:
        try:
            parsed = json.loads(chunk)
        except Exception:
            invalid_count += 1
            continue
        staging_hits.update(_rules.find_staging_urls(parsed, own_hosts=own_hosts))
        walk(parsed)
    return sorted(types), invalid_count, sorted(staging_hits)


def _parse_retry_after(val: str | None, now: datetime.datetime | None = None) -> float | None:
    if not val:
        return None
    raw = val.strip()
    if not raw:
        return None
    try:
        secs = float(raw)
    except ValueError:
        try:
            dt = email.utils.parsedate_to_datetime(raw)
        except Exception:
            return None
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=datetime.timezone.utc)
        now_utc = (
            (now.astimezone(datetime.timezone.utc) if now.tzinfo is not None else now.replace(tzinfo=datetime.timezone.utc))
            if now is not None
            else datetime.datetime.now(datetime.timezone.utc)
        )
        secs = (dt - now_utc).total_seconds()
    if not math.isfinite(secs):
        return None
    return max(0.0, min(secs, 30.0))


def fetch_page_single(
    url: str,
    timeout: int = 10,
    max_bytes: int = 250_000,
    user_agent: str | None = None,
    max_retries: int = 2,
) -> dict:
    """Delegate exclusively to preflight_check.safe_open with polite 429/503 Retry-After backoff."""
    ua = user_agent or pc.DEFAULT_USER_AGENT
    last_res: dict = {}
    for attempt in range(max_retries + 1):
        res = pc.safe_open(url, max_bytes=max_bytes, timeout=timeout, max_hops=5, user_agent=ua)
        last_res = res
        status = res.get("status")
        if status in (429, 503) and attempt < max_retries:
            hdrs_low = {k.lower(): v for k, v in (res.get("headers") or {}).items()}
            ra = _parse_retry_after(hdrs_low.get("retry-after"))
            sleep_s = ra if ra is not None else min(10.0, (0.5 * (2 ** attempt)) + random.uniform(0.0, 0.25))
            time.sleep(sleep_s)
            continue
        break
    hdrs_low = {k.lower(): v for k, v in (last_res.get("headers") or {}).items()}
    ctype = last_res.get("content_type", "")
    is_html = "html" in ctype.lower() or not ctype
    return {
        "url": url,
        "final_url": last_res.get("final_url", url),
        "status": last_res.get("status"),
        "redirect_hops": last_res.get("redirect_count", 0),
        "content_type": ctype,
        "x_robots_tag": hdrs_low.get("x-robots-tag"),
        "error": last_res.get("error"),
        "html": last_res.get("body", "") if (last_res.get("ok") and is_html) else "",
        "user_agent_used": last_res.get("user_agent_used", ua),
    }


def analyze_page(url: str, fetched: dict, base_host: str) -> dict:
    html = fetched.get("html", "")
    record = {
        "url": url,
        "final_url": fetched.get("final_url", url),
        "status": fetched.get("status"),
        "redirect_hops": fetched.get("redirect_hops", 0),
        "x_robots_tag": fetched.get("x_robots_tag"),
        "error": fetched.get("error"),
        "title": None,
        "title_length": 0,
        "meta_description": None,
        "meta_description_length": 0,
        "meta_robots": None,
        "canonical": None,
        "canonical_resolved": None,
        "html_lang": None,
        "hreflang_count": 0,
        "hreflang_entries": [],
        "h1_count": 0,
        "h1_first": None,
        "word_count": 0,
        "total_word_count": 0,
        "img_count": 0,
        "img_missing_alt": 0,
        "schema_types": [],
        "schema_invalid_blocks": 0,
        "schema_staging_hints": [],
        "outlinks": [],
    }
    if not html:
        return record
    p = _PageParser()
    try:
        p.feed(html)
    except Exception:
        pass

    title = " ".join("".join(p.title_parts).split()) or None
    h1_first = " ".join("".join(p.h1_parts).split()) or None
    own_hosts = _rules.normalize_own_hosts({base_host, urllib.parse.urlparse(fetched.get("final_url", url)).hostname or ""})
    schema_types, invalid_blocks, staging_hits = _extract_schema_info(p.ld_json_chunks, own_hosts=own_hosts)
    main_words = len(re.findall(r"\b[\w'-]+\b", " ".join(p.word_chunks)))
    all_words = len(re.findall(r"\b[\w'-]+\b", " ".join(p.all_word_chunks)))
    # Fall back to all visible words only if page has zero content outside nav/header/footer tags
    words = main_words if main_words > 0 else all_words
    final_u = fetched.get("final_url", url)
    resolved_canonical = canonicalize_crawl_url(urllib.parse.urljoin(final_u, p.canonical)) if p.canonical else None

    outlinks: list[str] = []
    seen_out: set[str] = set()
    for raw_link in p.links:
        abs_url = canonicalize_crawl_url(urllib.parse.urljoin(final_u, raw_link))
        if should_crawl(abs_url, base_host) and abs_url not in seen_out:
            seen_out.add(abs_url)
            outlinks.append(abs_url)

    resolved_hreflang = [
        {"lang": lang, "url": canonicalize_crawl_url(urllib.parse.urljoin(final_u, href))}
        for lang, href in p.hreflang_pairs
        if href
    ]

    third_party_hosts: set[str] = set()
    for s_src in p.script_srcs:
        sh = (urllib.parse.urlparse(urllib.parse.urljoin(final_u, s_src)).hostname or "").lower().removeprefix("www.")
        if sh and sh != base_host:
            third_party_hosts.add(sh)
    product_ld_count = sum(
        1
        for chunk in p.ld_json_chunks
        if '"Product"' in chunk or "'Product'" in chunk
    )
    record.update({
        "title": title,
        "title_length": len(title) if title else 0,
        "meta_description": p.meta_desc,
        "meta_description_length": len(p.meta_desc) if p.meta_desc else 0,
        "meta_robots": p.meta_robots,
        "canonical": p.canonical,
        "canonical_resolved": resolved_canonical,
        "html_lang": p.html_lang,
        "hreflang_count": p.hreflang_count,
        "hreflang_entries": resolved_hreflang,
        "h1_count": p.h1_count,
        "h1_first": h1_first,
        "word_count": words,
        "total_word_count": all_words,
        "img_count": p.img_count,
        "img_missing_alt": p.img_missing_alt,
        "schema_types": schema_types,
        "schema_invalid_blocks": invalid_blocks,
        "schema_staging_hints": staging_hits,
        "product_jsonld_count": product_ld_count,
        "third_party_script_count": len(third_party_hosts),
        "outlinks": outlinks,
    })
    return record


def build_site_report(
    pages: list[dict],
    sitemap_urls: set[str],
    start_url: str,
    max_pages: int,
    hit_cap: bool,
    robots_blocked_sitemap: list[str] | None = None,
    skipped_by_robots: int = 0,
    stop_reason: str = "completed",
    effective_delay: float = 0.0,
    user_agent_used: str = "",
    robots_status: int | None = None,
    skipped_query_variants: int = 0,
    sitemap_truncated: bool = False,
    sitemap_child_sitemaps_declared: int = 0,
    sitemap_child_sitemaps_read: int = 0,
    robots_crawl_delay_requested: float | None = None,
    crawl_delay_capped: bool = False,
) -> dict:
    by_url = {pg["url"]: pg for pg in pages}
    inlink_counts: dict[str, int] = collections.Counter()
    broken_links: list[dict] = []
    redirecting_links: list[dict] = []

    for pg in pages:
        for tgt in pg.get("outlinks", []):
            inlink_counts[tgt] += 1
            tpg = by_url.get(tgt)
            if tpg:
                st = tpg.get("status")
                if isinstance(st, int) and st >= 400:
                    broken_links.append({"from": pg["url"], "to": tgt, "status": st})
                elif tpg.get("redirect_hops", 0) > 0:
                    redirecting_links.append({"from": pg["url"], "to": tgt, "final_url": tpg["final_url"], "hops": tpg["redirect_hops"]})

    titles: dict[str, list[str]] = collections.defaultdict(list)
    descs: dict[str, list[str]] = collections.defaultdict(list)
    h1s: dict[str, list[str]] = collections.defaultdict(list)
    missing_title, missing_desc, missing_h1, multi_h1 = [], [], [], []
    short_pages_review, noindex_pages, non_self_canonical, missing_canonical = [], [], [], []
    deep_pages, invalid_schema_pages, staging_schema_pages, missing_alt_pages = [], [], [], []
    missing_lang_pages, error_pages, sitemap_non_200 = [], [], []
    indexability_conflicts: list[dict] = []

    for pg in pages:
        u = pg["url"]
        st = pg.get("status")
        if u in sitemap_urls and (st is None or st != 200 or pg.get("redirect_hops", 0) > 0):
            sitemap_non_200.append({"url": u, "status": st, "redirect_hops": pg.get("redirect_hops", 0)})
        if st is None or (isinstance(st, int) and st >= 400):
            error_pages.append({"url": u, "status": st, "error": pg.get("error")})
            continue
        if pg.get("title"):
            titles[pg["title"].strip().lower()].append(u)
        else:
            missing_title.append(u)
        if pg.get("meta_description"):
            descs[pg["meta_description"].strip().lower()].append(u)
        else:
            missing_desc.append(u)
        if pg["h1_count"] == 0:
            missing_h1.append(u)
        elif pg["h1_count"] > 1:
            multi_h1.append({"url": u, "h1_count": pg["h1_count"]})
        if pg.get("h1_first"):
            h1s[pg["h1_first"].strip().lower()].append(u)
        if pg["word_count"] < 50 and not UTILITY_PATH_RE.search(urllib.parse.urlparse(u).path):
            short_pages_review.append({"url": u, "word_count": pg["word_count"]})
        is_noindex = "noindex" in str(pg.get("meta_robots") or "").lower() or "noindex" in str(pg.get("x_robots_tag") or "").lower()
        if is_noindex:
            noindex_pages.append(u)
            if u in sitemap_urls:
                indexability_conflicts.append({"url": u, "reason": "noindex_in_sitemap"})
            if pg.get("robots_blocked"):
                indexability_conflicts.append({"url": u, "reason": "robots_blocked_with_noindex"})
        if u in sitemap_urls and pg.get("redirect_hops", 0) > 0:
            indexability_conflicts.append({"url": u, "reason": "redirecting_sitemap_url"})
        can_res = pg.get("canonical_resolved")
        final_norm = canonicalize_crawl_url(pg.get("final_url", u))
        if not can_res:
            if not is_noindex:
                missing_canonical.append(u)
        elif can_res.rstrip("/") != final_norm.rstrip("/"):
            non_self_canonical.append({"url": u, "canonical": pg.get("canonical"), "canonical_resolved": can_res})
            if u in sitemap_urls:
                indexability_conflicts.append({"url": u, "reason": "non_self_canonical_in_sitemap", "canonical": can_res})
        if not pg.get("html_lang"):
            missing_lang_pages.append(u)
        if (pg.get("depth") or 0) > 3:
            deep_pages.append({"url": u, "depth": pg["depth"]})
        if pg.get("schema_invalid_blocks", 0) > 0:
            invalid_schema_pages.append(u)
        if pg.get("schema_staging_hints"):
            staging_schema_pages.append({"url": u, "hints": pg["schema_staging_hints"]})
        if pg.get("img_missing_alt", 0) > 0:
            missing_alt_pages.append({"url": u, "missing": pg["img_missing_alt"], "total": pg["img_count"]})

    dup_titles = [{"title": k, "urls": v} for k, v in titles.items() if len(v) > 1]
    dup_descs = [{"description": k[:100], "urls": v} for k, v in descs.items() if len(v) > 1]
    dup_h1 = [{"h1": k, "urls": v} for k, v in h1s.items() if len(v) > 1]
    orphan_check_evaluated = not (hit_cap or sitemap_truncated)
    orphan_sitemap = (
        sorted(u for u in sitemap_urls if inlink_counts.get(u, 0) == 0 and u.rstrip("/") != start_url.rstrip("/"))
        if orphan_check_evaluated
        else []
    )

    # hreflang reciprocity checks across crawled pages
    hreflang_map: dict[str, set[str]] = {
        canonicalize_crawl_url(pg.get("final_url", pg["url"])).rstrip("/"): {e["url"].rstrip("/") for e in pg.get("hreflang_entries", [])}
        for pg in pages
        if pg.get("hreflang_entries")
    }
    hreflang_missing_return: list[dict] = []
    hreflang_missing_self: list[str] = []
    hreflang_missing_x_default: list[str] = []
    for pg in pages:
        entries = pg.get("hreflang_entries") or []
        if not entries:
            continue
        self_norm = canonicalize_crawl_url(pg.get("final_url", pg["url"])).rstrip("/")
        targets = {e["url"].rstrip("/") for e in entries}
        langs = {e["lang"] for e in entries}
        if self_norm not in targets:
            hreflang_missing_self.append(pg["url"])
        if "x-default" not in langs:
            hreflang_missing_x_default.append(pg["url"])
        for tgt in sorted(targets):
            if tgt == self_norm or tgt not in hreflang_map:
                continue
            if self_norm not in hreflang_map[tgt]:
                hreflang_missing_return.append({"from": pg["url"], "to": tgt})

    blocked_sm_sorted = sorted(robots_blocked_sitemap or [])
    raw_issues: dict[str, list] = {
        "error_pages_4xx_5xx": error_pages,
        "broken_internal_links": broken_links,
        "redirecting_internal_links": redirecting_links,
        "sitemap_urls_non_200": sitemap_non_200,
        "robots_blocked_sitemap_urls": blocked_sm_sorted,
        "missing_titles": missing_title,
        "duplicate_titles": dup_titles,
        "missing_meta_descriptions": missing_desc,
        "duplicate_meta_descriptions": dup_descs,
        "missing_h1": missing_h1,
        "duplicate_h1": dup_h1,
        "multiple_h1": multi_h1,
        "short_pages_under_50_words_review": short_pages_review,
        "thin_pages_under_200_words": short_pages_review,
        "noindex_pages": noindex_pages,
        "missing_canonical": missing_canonical,
        "non_self_canonicals": non_self_canonical,
        "missing_html_lang": missing_lang_pages,
        "hreflang_missing_return_tags": hreflang_missing_return,
        "hreflang_missing_self_reference": hreflang_missing_self,
        "hreflang_missing_x_default": hreflang_missing_x_default,
        "orphan_sitemap_urls": orphan_sitemap,
        "indexability_conflicts": indexability_conflicts,
        "deep_pages_over_3_clicks": deep_pages,
        "invalid_json_ld_pages": invalid_schema_pages,
        "staging_schema_pages": staging_schema_pages,
        "pages_with_missing_img_alt": missing_alt_pages,
    }
    capped_keys = {
        "broken_internal_links",
        "redirecting_internal_links",
        "sitemap_urls_non_200",
        "robots_blocked_sitemap_urls",
        "hreflang_missing_return_tags",
        "hreflang_missing_self_reference",
        "hreflang_missing_x_default",
        "orphan_sitemap_urls",
        "indexability_conflicts",
    }
    issue_counts: dict[str, int | None] = {k: len(v) for k, v in raw_issues.items()}
    if not orphan_check_evaluated:
        issue_counts["orphan_sitemap_urls"] = None
    issues = {k: (v[:100] if k in capped_keys else v) for k, v in raw_issues.items()}

    sm_crawled = sum(1 for u in sitemap_urls if u in by_url)
    sm_total = len(sitemap_urls)
    if sm_total > 0:
        if sitemap_truncated:
            coverage_disclosure = (
                f"Sampled {sm_crawled} of {sm_total}+ sitemap URLs "
                f"(sitemap list truncated at the limit; the real total is higher)"
            )
        else:
            coverage_disclosure = f"Sampled {sm_crawled} of {sm_total} discovered sitemap URLs (pages crawled: {len(pages)}, cap reached: {hit_cap})."
    else:
        coverage_disclosure = f"Crawled {len(pages)} discovered page(s); no sitemap URLs seeded (cap reached: {hit_cap})."
    if sitemap_child_sitemaps_declared > sitemap_child_sitemaps_read:
        coverage_disclosure = f"{coverage_disclosure.rstrip('.')} ({sitemap_child_sitemaps_read} of {sitemap_child_sitemaps_declared} child sitemaps read)."

    shopify_col_prod_non_self = sum(
        1
        for pg in pages
        if re.search(r"/collections/[^/]+/products/", urllib.parse.urlparse(pg["url"]).path, re.I)
        and pg.get("canonical_resolved")
        and pg["canonical_resolved"].rstrip("/") != canonicalize_crawl_url(pg.get("final_url", pg["url"])).rstrip("/")
    )
    shopify_param_urls = sum(
        1
        for pg in pages
        if any(tok in urllib.parse.urlparse(pg["url"]).query.lower() for tok in ("variant=", "sort_by="))
        and "noindex" not in str(pg.get("meta_robots") or "").lower()
    )
    shopify_dup_product_pages = sum(1 for pg in pages if int(pg.get("product_jsonld_count") or 0) > 1)
    max_third_party_scripts = max((int(pg.get("third_party_script_count") or 0) for pg in pages), default=0)

    summary = {
        "start_url": start_url,
        "pages_crawled": len(pages),
        "sitemap_urls_crawled": sm_crawled,
        "sitemap_urls_discovered": sm_total,
        "sitemap_truncated": bool(sitemap_truncated),
        "sitemap_child_sitemaps_declared": int(sitemap_child_sitemaps_declared),
        "sitemap_child_sitemaps_read": int(sitemap_child_sitemaps_read),
        "coverage_disclosure": coverage_disclosure,
        "skipped_by_robots": skipped_by_robots,
        "skipped_query_variants": skipped_query_variants,
        "max_pages_cap": max_pages,
        "crawl_hit_cap": hit_cap,
        "stop_reason": stop_reason,
        "robots_status": robots_status,
        "robots_crawl_delay_requested": robots_crawl_delay_requested,
        "crawl_delay_capped": bool(crawl_delay_capped),
        "effective_delay_sec": effective_delay,
        "user_agent_used": user_agent_used or pc.DEFAULT_USER_AGENT,
        "orphan_check_evaluated": orphan_check_evaluated,
        "shopify_signals": {
            "collection_product_non_self_canonicals": shopify_col_prod_non_self,
            "indexable_variant_or_sort_urls": shopify_param_urls,
            "duplicate_product_jsonld_pages": shopify_dup_product_pages,
            "max_third_party_script_hosts": max_third_party_scripts,
        },
        "issue_counts": issue_counts,
    }
    return _contracts.wrap_artifact("site_crawl", {"summary": summary, "issues": issues, "pages": pages})


def render_markdown(report: dict) -> str:
    s = report["summary"]
    ic = s["issue_counts"]
    delay_note = f"effective delay: `{s.get('effective_delay_sec', 0)}s`"
    if s.get("crawl_delay_capped"):
        delay_note += (
            f" — capped from `robots.txt` `Crawl-delay: {s.get('robots_crawl_delay_requested')}s`"
        )
    lines = [
        f"# Full-Site Crawl Summary: {s['start_url']}",
        "",
        f"> **Coverage:** {s.get('coverage_disclosure', '')}",
        "",
        f"- **Pages Crawled:** `{s['pages_crawled']}` (cap `{s['max_pages_cap']}`, stop reason: `{s.get('stop_reason', 'completed')}`, `robots.txt` status: `{s.get('robots_status')}`, skipped by `robots.txt`: `{s.get('skipped_by_robots', 0)}`, skipped query variants: `{s.get('skipped_query_variants', 0)}`)",
        f"- **User-Agent Used:** `{s.get('user_agent_used', pc.DEFAULT_USER_AGENT)}` ({delay_note})",
        "",
        "| Check | Count |",
        "| :--- | :--- |",
    ]
    labels = [
        ("error_pages_4xx_5xx", "4xx / 5xx / Error pages"),
        ("broken_internal_links", "Broken internal links"),
        ("redirecting_internal_links", "Redirecting internal links"),
        ("sitemap_urls_non_200", "Sitemap URLs returning non-200 / redirect"),
        ("robots_blocked_sitemap_urls", "Sitemap URLs blocked by `robots.txt`"),
        ("missing_titles", "Missing `<title>`"),
        ("duplicate_titles", "Duplicate `<title>` groups"),
        ("missing_meta_descriptions", "Missing meta descriptions"),
        ("duplicate_meta_descriptions", "Duplicate meta description groups"),
        ("missing_h1", "Missing `<h1>`"),
        ("duplicate_h1", "Duplicate `<h1>` groups"),
        ("multiple_h1", "Multiple `<h1>` tags"),
        ("short_pages_under_50_words_review", "Short pages for manual review (`<50` words, unscored)"),
        ("noindex_pages", "`noindex` pages"),
        ("missing_canonical", "Indexable pages missing canonical"),
        ("non_self_canonicals", "Non-self canonicals (resolved)"),
        ("missing_html_lang", "Missing `<html lang>`"),
        ("hreflang_missing_return_tags", "`hreflang` missing return tags"),
        ("hreflang_missing_self_reference", "`hreflang` missing self-reference"),
        ("hreflang_missing_x_default", "`hreflang` missing `x-default`"),
        ("orphan_sitemap_urls", "Orphan sitemap URLs (0 inlinks found)"),
        ("indexability_conflicts", "Indexability conflicts (`noindex`/canonical/redirect in sitemap)"),
        ("deep_pages_over_3_clicks", "Pages `>3` clicks from home"),
        ("invalid_json_ld_pages", "Invalid JSON-LD blocks"),
        ("staging_schema_pages", "Staging domain in JSON-LD"),
        ("pages_with_missing_img_alt", "Pages with missing image `alt`"),
    ]
    for key, label in labels:
        val = ic.get(key, 0)
        disp = "not evaluated (crawl capped or sitemap truncated)" if val is None else f"`{val}`"
        lines.append(f"| {label} | {disp} |")
    lines.append("")
    lines.append("*Note: Static HTML crawl cannot detect client-side JS-injected JSON-LD; verify flagged schema pages in a rendered browser or Google Rich Results Test.*")
    lines.append("")
    return "\n".join(lines)


def crawl_site(
    start_url: str,
    max_pages: int = 150,
    workers: int = 4,
    delay: float = 0.15,
    seed_urls: list[str] | None = None,
    respect_sitemap: bool = True,
    respect_robots: bool = True,
    user_agent: str | None = None,
    max_consecutive_429: int = 5,
    max_retries: int = 2,
    max_sitemap_urls: int = 1000,
) -> dict:
    ua = user_agent or pc.DEFAULT_USER_AGENT
    start_url = canonicalize_crawl_url(pc.normalize_url(start_url))
    parsed_start = urllib.parse.urlparse(start_url)
    origin = f"{parsed_start.scheme}://{parsed_start.netloc}"
    base_host = (parsed_start.hostname or "").lower().removeprefix("www.")
    workers = max(1, min(workers, 8))

    robots_groups: list[dict] = []
    declared_sitemaps: list[str] = []
    robots_delay: float | None = None
    rb_res = pc.fetch_text(f"{origin}/robots.txt", user_agent=ua)
    robots_status = rb_res.get("status")
    # RFC 9309 §2.3.1: 5xx or unreachable robots.txt => disallow all; 3xx/4xx => allow all.
    if respect_robots and (robots_status is None or robots_status >= 500):
        return build_site_report(
            [],
            set(),
            start_url,
            max_pages,
            False,
            robots_blocked_sitemap=[],
            skipped_by_robots=0,
            stop_reason="robots_unreachable",
            effective_delay=delay,
            user_agent_used=ua,
            robots_status=robots_status,
        )
    if robots_status == 200 and rb_res.get("content"):
        rb_parsed = pc.parse_robots(rb_res["content"])
        robots_groups = rb_parsed.get("groups") or []
        declared_sitemaps = rb_parsed.get("sitemaps_declared") or []
        robots_delay = pc.get_robots_crawl_delay(robots_groups, pc.BOT_PRODUCT_TOKEN)

    robots_crawl_delay_requested = (
        float(robots_delay) if (respect_robots and robots_delay is not None) else None
    )
    crawl_delay_capped = bool(
        robots_crawl_delay_requested is not None and robots_crawl_delay_requested > MAX_ROBOTS_CRAWL_DELAY_SEC
    )
    effective_delay = (
        max(delay, min(robots_delay, MAX_ROBOTS_CRAWL_DELAY_SEC))
        if (respect_robots and robots_delay is not None)
        else delay
    )

    max_sitemap_urls = max(100, min(int(max_sitemap_urls), 5000))
    sitemap_urls: set[str] = set()
    sitemap_truncated = False
    sitemap_child_declared = 0
    sitemap_child_read = 0
    if respect_sitemap:
        candidates = declared_sitemaps if declared_sitemaps else [f"{origin}/sitemap_index.xml", f"{origin}/sitemap.xml"]
        for sm_url in candidates:
            sm_full = pc.collect_sitemap_urls(sm_url, max_children=25, max_urls=max_sitemap_urls)
            if sm_full.get("root_status") == 200:
                if sm_full.get("truncated"):
                    sitemap_truncated = True
                sitemap_child_declared += int(sm_full.get("child_count_declared") or 0)
                sitemap_child_read += len(sm_full.get("child_sitemaps") or [])
                for u in sm_full.get("all_urls", []):
                    cu = canonicalize_crawl_url(u)
                    if should_crawl(cu, base_host):
                        sitemap_urls.add(cu)
                if not declared_sitemaps:
                    break

    queue: collections.deque[tuple[str, int]] = collections.deque()
    queued: set[str] = set()
    skipped_by_robots = 0
    skipped_query_variants = 0
    seen_queries_per_path: dict[tuple[str, str], set[str]] = collections.defaultdict(set)
    robots_blocked_sitemap: list[str] = []

    def is_allowed_by_robots(u: str) -> bool:
        if not respect_robots or not robots_groups:
            return True
        p = urllib.parse.urlparse(u)
        target_path = (p.path or "/") + (f"?{p.query}" if p.query else "")
        return pc.robots_match_allows(robots_groups, pc.BOT_PRODUCT_TOKEN, target_path)

    def enqueue(u: str, depth: int, from_sitemap: bool = False) -> None:
        nonlocal skipped_by_robots, skipped_query_variants
        cu = canonicalize_crawl_url(u)
        if cu in queued or not should_crawl(cu, base_host):
            return
        cp = urllib.parse.urlparse(cu)
        if cp.query:
            pkey = ((cp.hostname or "").lower(), cp.path or "/")
            bucket = seen_queries_per_path[pkey]
            if cp.query not in bucket and len(bucket) >= MAX_QUERY_VARIANTS_PER_PATH:
                skipped_query_variants += 1
                queued.add(cu)
                return
            bucket.add(cp.query)
        if not is_allowed_by_robots(cu):
            skipped_by_robots += 1
            if from_sitemap:
                robots_blocked_sitemap.append(cu)
            queued.add(cu)
            return
        queued.add(cu)
        queue.append((cu, depth))

    enqueue(start_url, 0)
    for u in (seed_urls or []):
        enqueue(u, 1)
    for u in sorted(sitemap_urls):
        enqueue(u, 1, from_sitemap=True)

    pages: list[dict] = []
    lock = threading.Lock()
    next_slot = [0.0]

    def reserve_slot() -> float:
        with lock:
            now = time.monotonic()
            start = max(now, next_slot[0])
            next_slot[0] = start + effective_delay
            return start - now

    def worker_fetch(url: str, depth: int) -> dict:
        if effective_delay > 0:
            wait_s = reserve_slot()
            if wait_s > 0:
                time.sleep(wait_s)
        fetched = fetch_page_single(url, user_agent=ua, max_retries=max_retries)
        rec = analyze_page(url, fetched, base_host)
        rec["depth"] = depth
        return rec

    hit_cap = False
    stop_reason = "completed"
    consecutive_429 = 0
    submitted = 0
    with ThreadPoolExecutor(max_workers=workers) as ex:
        in_flight: dict[Future[dict], tuple[str, int]] = {}
        while True:
            while queue and len(in_flight) < workers and submitted < max_pages and stop_reason == "completed":
                u, d = queue.popleft()
                in_flight[ex.submit(worker_fetch, u, d)] = (u, d)
                submitted += 1
            if not in_flight:
                break
            done, _pending = wait(in_flight.keys(), return_when=FIRST_COMPLETED)
            for fut in done:
                in_flight.pop(fut, None)
                rec = fut.result()
                pages.append(rec)
                if rec.get("status") == 429:
                    consecutive_429 += 1
                else:
                    consecutive_429 = 0
                if consecutive_429 >= max_consecutive_429:
                    stop_reason = "stopped_after_consecutive_429"
                    for rem in list(in_flight.keys()):
                        rem.cancel()
                    continue
                if stop_reason == "completed":
                    for out_u in rec.get("outlinks", []):
                        enqueue(out_u, rec["depth"] + 1)
            if stop_reason != "completed":
                break

    if stop_reason == "completed" and queue and len(pages) >= max_pages:
        hit_cap = True
        stop_reason = "max_pages_reached"

    return build_site_report(
        pages,
        sitemap_urls,
        start_url,
        max_pages,
        hit_cap,
        robots_blocked_sitemap=robots_blocked_sitemap,
        skipped_by_robots=skipped_by_robots,
        stop_reason=stop_reason,
        effective_delay=effective_delay,
        user_agent_used=ua,
        robots_status=robots_status,
        skipped_query_variants=skipped_query_variants,
        sitemap_truncated=sitemap_truncated,
        sitemap_child_sitemaps_declared=sitemap_child_declared,
        sitemap_child_sitemaps_read=sitemap_child_read,
        robots_crawl_delay_requested=robots_crawl_delay_requested,
        crawl_delay_capped=crawl_delay_capped,
    )


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Bounded, polite, SSRF-safe full-site SEO crawler.")
    ap.add_argument("url", help="Start URL (homepage)")
    ap.add_argument("--max-pages", type=int, default=150, help="Maximum pages to crawl (default: 150)")
    ap.add_argument("--max-sitemap-urls", type=int, default=1000, help="Maximum sitemap URLs to load (100-5000, default: 1000)")
    ap.add_argument("--workers", type=int, default=4, help="Concurrent workers 1-8 (default: 4)")
    ap.add_argument("--delay", type=float, default=0.15, help="Minimum delay between requests in seconds")
    ap.add_argument("--no-sitemap", action="store_true", help="Skip automatic sitemap seeding")
    ua_group = ap.add_mutually_exclusive_group()
    ua_group.add_argument("--user-agent", help="Custom User-Agent header for crawl requests")
    ua_group.add_argument("--browser-ua", action="store_true", help="Use browser UA for explicit rendering-parity checks")
    ap.add_argument("--out", help="Write JSON report to path instead of stdout")
    ap.add_argument("--markdown", help="Optional path to write Markdown crawl summary")
    args = ap.parse_args(argv)

    ua = pc.BROWSER_PARITY_USER_AGENT if args.browser_ua else (args.user_agent or None)
    report = crawl_site(
        args.url,
        max_pages=max(1, min(args.max_pages, 500)),
        workers=args.workers,
        delay=max(0.0, args.delay),
        respect_sitemap=not args.no_sitemap,
        max_sitemap_urls=max(100, min(args.max_sitemap_urls, 5000)),
        user_agent=ua,
    )
    if args.markdown:
        Path(args.markdown).write_text(render_markdown(report), encoding="utf-8")
    payload = json.dumps(report, indent=2)
    if args.out:
        Path(args.out).write_text(payload + "\n", encoding="utf-8")
    else:
        print(payload)
    return 0


if __name__ == "__main__":
    sys.exit(main())
