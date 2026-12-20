# Changelog

## v3.2.0 (2026-12-20)
- **Fixed silent 15-URL sitemap cap** in `scripts/crawl_site.py` by adding `collect_sitemap_urls()` in `preflight_check.py` (up to `1,000` URLs across `25` child sitemaps) and reading all `Sitemap:` directives declared in `robots.txt`.
- **Upgraded `robots.txt` matcher to RFC 9309 longest-match-wins** (wildcards `*`, end anchor `$`, duplicate group merging, `Allow` wins equal-length ties). `crawl_site.py` now respects `Disallow` rules and reports `robots_blocked_sitemap_urls`.
- **Improved crawl accuracy** in `crawl_site.py`: resolves relative canonicals via `urljoin` (no false `non_self_canonical`), strips `<nav>`/`<header>`/`<footer>`/`<aside>`/`<noscript>`/`<svg>` boilerplate before thin-page word counting, and adds `duplicate_h1`, `missing_canonical`, `sitemap_urls_non_200`, and `missing_html_lang`.
- **Connected `site-crawl.json` and `schema-report.json` to `score_audit.py`** (`--crawl`, `--schema-report`, `inputs_used` transparency) and **`drift_monitor.py`** (`--crawl` delta rules + `Bingbot` & `Applebot` block tracking; backward compatible with older snapshots).
- **Expanded `schema_audit.py`**: validates `AggregateOffer`, `ProductGroup` (descending into `hasVariant`), `Organization`/`LocalBusiness` absolute URLs (`url`, `logo`, `sameAs`), and `BreadcrumbList` sequential `position` + `name`.
- **Upgraded `render_html_report.py`**: safe clickable `[label](https://...)` Markdown links (rejects `javascript:`/`data:`) plus embedded copy-ready `schema-fixes.jsonld` fix kit with one-click Copy button.

## v3.1.0 (2026-12-20)
- Added **`full` mode** with `scripts/crawl_site.py`: zero-dependency, polite, SSRF-safe site crawler (up to 500 pages) detecting 4xx/5xx, broken/redirecting internal links, missing/duplicate titles & metas, missing/multiple `H1`s, thin pages, orphan sitemap URLs, crawl depth `>3`, invalid JSON-LD, and staging domain leaks.
- Added **`page` mode** (`page-audit.md`) for in-depth single-URL audits covering technical parity, on-page/E-E-A-T/SXO, AI citability, verified Schema.org, UX/CRO, and prioritized `P0–P3` fixes.
- Added **`scripts/schema_audit.py`** to validate rendered/raw JSON-LD blocks (including Google's Sept 2023 `HowTo` removal, Aug 2023 `FAQPage` restriction, required/recommended fields, staging/insecure URLs) and generate verified starter `schema-fixes.jsonld` strictly from confirmed live facts.
- Added **`scripts/render_html_report.py`** zero-dependency single-file HTML report exporter (print-to-PDF ready, XSS-safe).
- Added **`Bingbot`** (Bing / Copilot) to `robots.txt` AI crawler parsing, **IndexNow** guidance note, **Sept 2025 QRG** E-E-A-T alignment, and **multi-location + citation-tier** Local SEO checklists.
- Added `P0–P3` Complete Prioritized Master Plan table to `references/audit-template.md` and `--mode full` / `--mode page` support in `scripts/validate_deliverables.py`.

## v3.0.0 (2026-12-20)
- **Public open-source release** with hardcoded agency branding scrubbed and replaced by `--agency-name` / `AUDIT_AGENCY_NAME`.
- Added **4 execution modes**: `prospect`, `call`, `weekly`, and `review`.
- Added `scripts/drift_monitor.py` for baseline snapshots and `CRITICAL` / `WARNING` / `INFO` regression diffs.
- Added `scripts/score_audit.py` deterministic Evidence-Based Audit Health Rubric (`0–100`, unverified excluded from denominator, coverage reported, training-bot blocks neutral, legacy preflight safe).
- Upgraded `scripts/preflight_check.py` with SSRF guards, 4-variant redirect matrix, recursive `<sitemapindex>` + suspicious URL flags, TLS expiry & Windows SChannel `PartialChain` check, AI crawler matrix (`Googlebot`/`Google-Extended`, `Applebot`/`Applebot-Extended`, training vs. live search), `hreflang`, raw-schema notice, and baseline fingerprint hash.
- Upgraded `scripts/validate_deliverables.py` with `--mode`, `--dir`, `schema-fixes.jsonld`, `scorecard.json`, `call-summary.md`, `reply-notes.md`, negation-aware anti-myth lint, email deliverability gates, and AI-writing-tell warnings.
- Added `references/ux-cro-probe.md`, `references/vertical-playbooks.md` (SaaS, Publishing, E-Commerce, Local, Multilingual), and `references/schema-playbook.md`.
- Added full `unittest` suite and GitHub Actions CI workflow (Linux & Windows, Python 3.11–3.13).
