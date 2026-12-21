# Changelog

## v5.0.0 (2026-12-21)
- **Foundations & Security (P2, P1):**
  - Extracted the SSRF-hardened network core into `scripts/_net.py` (strict `mypy` override in `pyproject.toml`) with full re-exports and mock hook preservation in `preflight_check.py`.
  - Added `scripts/_contracts.py` (`schema_version: 2` envelopes + `TypedDict` contracts; legacy unversioned artifacts warn, `drift_monitor.py` skips diffs on `snapshot_schema_mismatch`) and `scripts/_audit_io.py` (named to avoid shadowing CPython's built-in `_io`; standardized exit codes `0`/`1`/`2`/`3` and `write_confined()`).
  - Centralized all check definitions into the frozen `CheckSpec` dataclass and `CHECK_REGISTRY` in `scripts/score_audit.py` (byte-identical golden scorecard).
  - Added a concise Threat Model section to `SECURITY.md`.
- **Workflow & Evidence (P3, P4):**
  - Added `scripts/audit.py` (`init`, `next`, `status`, `finalize`) creating `audit-manifest.json` with SHA-256 artifact hashes (argv-only, never `shell=True`); `validate_deliverables.py` now reads expected deliverables from the manifest when present.
  - Added `scripts/evidence.py` (`add`, `validate`) enforcing grounded `VERIFIED` pointers in `evidence.jsonl` with control-char stripping, excerpt length caps, and `--no-excerpts`.
- **Technical Depth (P5, P6, P7):**
  - Added `issues.indexability_conflicts` (`noindex_in_sitemap`, `non_self_canonical_in_sitemap`, `robots_blocked_with_noindex`, `redirecting_sitemap_url`) in `crawl_site.py`, gated on uncapped/non-truncated crawls and tracked as `CRITICAL` in `drift_monitor.py` (P6).
  - Added `scripts/parity_check.py` (deterministic raw-HTML vs. rendered-DOM diff reporting consumer-specific `INFO`/`WARN` severity and emitting rendered JSON-LD blocks for `schema_audit.py`) (P5).
  - Upgraded `probe_ai_bot_access()` to Bot Probe v2: reads up to 64 KB per UA, detects challenge pages via `references/challenge-fingerprints.json`, classifies `ok`/`status_differs`/`content_differs`/`challenge_suspected`, requires explicit `--authorized`, and documents IP-verification limits (P7).
- **Schema, Verticals & Routing Evals (P8, P9, P10):**
  - Added duplicate top-level `Product` entity checks, dangling `@id` reference detection, and `--page-text` visible-content parity checks (`Offer.price`, `availability`, `ratingCount`/`reviewCount`) in `schema_audit.py` (P8).
  - Added data-driven vertical profiles (`references/verticals/*.json`), deterministic `platform_detected` in `preflight_check.py`, `--vertical` support in `score_audit.py`, and 4 crawl-derived Shopify checks (P9).
  - Tightened `SKILL.md` (<40 lines) with a top decision card and negative description triggers, and added `evals/routing.jsonl` (20 prompts) (P10).

## v4.3.0 (2026-12-21)
- **Scoring (`rubric_version` `1.2.0`):**
  - Added shared `scripts/_rules.py` with RFC 9111 `classify_cache_control()` (`no-store` → `fail`, `no-cache` → `warn` at lower weight `1.0`) and URL-host-only `find_staging_urls()` / `check_staging_url()` ignoring the audited site's own host (#1, #4).
  - Added `min_pillar_evidence_share` (`0.30`) in `scoring.json`; pillars below threshold report `insufficient_evidence` and mark overall score `provisional: true` (#1).
  - Fixed `top_fixes` impact math to divide by measured pillar weight and active total weight (true renormalized recovery points) (#1).
  - Mapped missing `robots.txt` / sitemap statuses to `unverified` (never `fail`) and treated `404 robots.txt` as `pass` (#1).
  - Added `delta_like_for_like`, `--list-checks`, and strict override validation (allowed statuses, finite weights `0–5`, warnings on unknown IDs) (#2, #7).
- **Weekly Monitoring & Googlebot Sampling:**
  - `drift_monitor.py` now marks 5xx/unreachable/missing-HTML runs `"degraded": true`, emits only `homepage_http_error`, preserves `latest.json`, skips degraded baselines, fixes canonical change severity (`CRITICAL` only on removal, `WARNING` otherwise), and computes like-for-like deltas while suppressing score events across mismatched rubric versions or check sets (#2).
  - `preflight_check.py` tests homepage + up to 25 sampled sitemap URLs against `Googlebot` in `robots.txt` (`robots_txt.googlebot_blocked_sample`); `score_audit.py` scores it (`warn`/`fail`) and `drift_monitor.py` alarms `CRITICAL` on increases (#3).
- **Schema & Crawler Accuracy:**
  - Added sourced `references/google-schema-requirements.json` (verified from `developers.google.com`): corrected `Organization` (no required fields), `Article`/`NewsArticle` (no required fields), `SoftwareApplication` (`name`, `offers.price`, one of `aggregateRating`/`review`), `Product` snippets (`name`, one of `review`/`aggregateRating`/`offers`), and `LocalBusiness` (`name`, `address`); fixed `generate_verified_starter()` to never fabricate `brand` or reuse homepage as `offers.url` (#4).
  - `crawl_site.py` now computes `issue_counts` before slicing lists to `100`, gates orphan detection when `crawl_hit_cap` or `sitemap_truncated` is true (`orphan_check_evaluated: false`), and turns thin pages into unscored `short_pages_under_50_words_review` (`<50` words) (#5).
- **Deliverable Gate, Privacy Wall & Routing (Breaking):**
  - `validate_deliverables.py` enforces per-mode required files matching `README.md`, makes missing mandatory headings errors for `full`/`prospect`/`review` (Section 8 remains conditional), and runs internal-term leak checks on `weekly-delta.md`, `drift-report.md`, and visible text of `audit-report.html` (#6).
  - `render_html_report.py` removes `(schema-fixes.jsonld)` from the client heading (`Schema.org JSON-LD fix kit`) and renders ordered Markdown lists as `<ol>` (#6).
  - Updated `SKILL.md` with a 6-line mode routing table (ambiguous audits without outreach signals default to `review` instead of `prospect`), added `references/scoring-handoff.md`, and regenerated `tests/fixtures/scorecard_golden.json` and `examples/sample-audit/` (#7).

## v4.2.0 (2026-12-20)
- **Security/Correctness:**
  - `crawl_site.py` now fails closed on `5xx`/unreachable `robots.txt` (`stop_reason: "robots_unreachable"`, RFC 9309 §2.3.1), while `3xx`/`4xx` still allow crawling; exposes `robots_status` in `summary` and Markdown (T1).
  - Fixed `references/cold-email-spec.md` structure so all `Absolute Constraints` bullets appear before `## Compliance Note`, and added opt-in `--require-footer` validation (opt-out + postal address after `--`, excluded from 70–105 body word count) in `validate_deliverables.py` (T7).
  - Added `Supported Versions` policy to `SECURITY.md` and a README CLI-script existence test in `tests/test_repo_hygiene.py` (T10).
- **Crawler:**
  - Canonicalized crawl URLs (scheme/host case, trailing dot, default ports, userinfo, fragment, RFC 3986 percent-encoding, sorted query pairs minus tracking params while preserving trailing slash and `http` vs `https`), extended `UNSAFE_QUERY_HINTS`, and capped query variants per path at `MAX_QUERY_VARIANTS_PER_PATH = 3` (`skipped_query_variants`) (T2).
  - Reported sitemap truncation and skipped child sitemaps honestly (`sitemap_truncated`, `sitemap_child_sitemaps_declared`, `sitemap_child_sitemaps_read`, `--max-sitemap-urls` `100..5000`, and visible `truncated` HTML badge) (T3).
  - Extended `_parse_retry_after()` to parse HTTP-dates, reject `nan`/`inf`, and clamp `0..30s`; added `MAX_ROBOTS_CRAWL_DELAY_SEC = 10.0` with visible `robots_crawl_delay_requested` and `crawl_delay_capped` reporting (T4).
  - Replaced the batch barrier with a rolling `ThreadPoolExecutor` and lock-free `reserve_slot()` delay scheduling (T9), and added mutually exclusive `--user-agent` / `--browser-ua` CLI flags (T10).
- **Data:**
  - Added sourced `references/google-feature-status.json` (verified `developers.google.com` URLs for `HowTo`, `FAQPage`, `ClaimReview`, `SpecialAnnouncement`, and `PracticeProblem`; `Dataset` excluded) loaded by `schema_audit.py` as `INFO`-only, cited every dated claim in `references/google-standards.md` (removed unverified September 2025 QRG date), added neutral/unscored `google_user_triggered` (`Google-NotebookLM`) to `AI_BOTS`, and added schema/host/staleness hygiene tests (T5).
  - Renamed `pillar_labels.performance_cwv` to `Performance & Core Web Vitals`, bumped `rubric_version` to `1.1.0`, added `data_sources` counts to the pillar and Markdown summary, and regenerated `tests/fixtures/scorecard_golden.json` (T6).
- **Docs:**
  - Rendered `gsc-insights.json` in `render_html_report.py` with full `html.escape` protection (tested against XSS payloads), documented `PSI_API_KEY` -> `score_audit.py --psi` and GSC steps in `README.md` / `references/modes.md` / `SKILL.md`, and added `Network vs. Offline Scripts` and `Upgrading from 3.x / 4.0` sections to `README.md` (T8).

## v4.1.0 (2026-12-20)
- **Security:** added `is_public_ip()` which also rejects multicast, reserved, site-local, CGNAT, NAT64, 6to4, Teredo and IPv4-mapped ranges that `ipaddress.is_global` lets through. `resolve_and_validate_host()` now returns every validated IP, and the pinned connection tries them in order (fixes false "unreachable" on hosts whose first address is a dead IPv6 route).
- **Fixed:** `gsc_import.py` escapes Markdown cells, accepts localized headers and decimal-comma CTR/position, falls back to the fixed export column order with a warning, fails loudly on unrecognizable files, and judges low CTR against the median for the same position bucket instead of one global median.
- **Added:** `score_audit.py --psi psi.json` adds CrUX field LCP/INP/CLS checks (page- or origin-level noted) to the Performance pillar.
- **Improved:** `safe_open()` returns a capped `error_body`; `psi_check.py` retries 429/5xx, redacts the key from error detail and warns when `--api-key` is used.
- **Hygiene:** ruff and mypy are clean; the CI lint job is now blocking.

## v4.0.0 (2026-12-20)
- **Phase 1 — Security:**
  - Unified all HTTP(S) requests through `preflight_check.safe_open()` with `NoRedirectHandler` and per-hop SSRF validation (fixes redirect-to-private-IP bypass in `fetch_text()` and eliminates duplicate fetch logic in `crawl_site.py`).
  - Added DNS-rebinding protection via pinned-IP `HTTPConnection`/`HTTPSConnection` subclasses (resolve once, validate all returned IPs are global, connect directly to pinned IP while preserving `Host` header and TLS SNI).
  - Hardened `check_tls_certificate()` with internal SSRF check, pinned-IP connect, and strict hostname regex before PowerShell SChannel check.
  - Replaced regex XML sitemap parsing with `xml.etree.ElementTree` (`parse_sitemap_xml()`), rejecting `<!DOCTYPE`/`<!ENTITY` payloads, enforcing byte cap, stripping comments, decoding `&amp;`/entities, extracting CDATA, and matching namespaced `{*}loc` tags.
- **Phase 2 — Correctness & Honesty:**
  - Switched default crawler `User-Agent` to honest `ProspectGrowthAudit/4.0.0 (+https://github.com/DevShopifyWP/prospect-growth-audit)`; browser UA is now opt-in (`--browser-ua`) and recorded in `user_agent_used`.
  - Added `Crawl-delay` handling, `429`/`503` exponential backoff with jitter, numeric `Retry-After` support, consecutive-`429` circuit breaker, and `stop_reason` reporting in `crawl_site.py`.
  - Updated `crawl_site.py` `robots.txt` check to match `ProspectGrowthAudit` first before falling back to `*` (RFC 9309) and handled UTF-8 BOM + CRLF.
  - Switched CI, `CONTRIBUTING.md`, and `README.md` compile checks to `python -m compileall -q scripts tests`.
  - Hardened `drift_monitor.clean_domain_key()` against `..` / leading-dot path traversal with `is_relative_to()` containment check.
- **Phase 3 — Testing:**
  - Added `tests/test_security_v4.py`, BOM/CRLF/tie-break robots tests, `429` backoff/stop tests, `hreflang` reciprocity tests, HTML XSS tests (title, JSON-LD, `javascript:`/`data:`), golden scorecard regression test (`tests/fixtures/scorecard_golden.json`), and single-source version consistency test (`pyproject.toml` == `_version.py` == `CHANGELOG.md`).
- **Phase 4 — Product Improvements:**
  - Externalized rubric weights and `rubric_version` into `scoring.json`; `score_audit.py` and `drift_monitor.py` warn on `rubric_version_mismatch`.
  - Added optional `scripts/psi_check.py` (CrUX/PSI field CWV via user-supplied `PSI_API_KEY`).
  - Added `scripts/gsc_import.py` (Search Console `Queries.csv`/`Pages.csv` importer for striking-distance pos 8–20 and low-CTR title opportunities).
  - Added opt-in `--test-ai-bots` live UA access probe to detect CDN/WAF blocks contradicting `robots.txt`.
  - Added prominent sitemap coverage disclosure (`"Sampled N of M discovered sitemap URLs"`), `hreflang` reciprocity checks, and Shopify vertical playbook (`references/vertical-playbooks.md`).
- **Phase 5 — Docs & Hygiene:**
  - Slimmed `SKILL.md` with shortened 2-sentence frontmatter and moved per-mode checklists to `references/modes.md`.
  - Added `pyproject.toml` (dev-only `ruff`/`mypy`, non-blocking CI lint job), `CODE_OF_CONDUCT.md`, direct Security Advisories link in `SECURITY.md`, synthetic `examples/sample-audit/`, and CAN-SPAM/GDPR/CASL compliance note in `references/cold-email-spec.md`.

## v3.2.0 (2026-12-20 16:33 IST — `f85c740`)
- Fixed silent 15-URL sitemap cap via `collect_sitemap_urls()` and `robots.txt` `Sitemap:` discovery.
- Upgraded `robots.txt` matcher to RFC 9309 longest-match-wins; `crawl_site.py` enforces `Disallow` and strips boilerplate before thin-page word counts.
- Connected `site-crawl.json` and `schema-report.json` to `score_audit.py` and `drift_monitor.py` (plus `Bingbot`/`Applebot`).
- Added `AggregateOffer`, `ProductGroup`/`hasVariant`, URL/`BreadcrumbList` checks to `schema_audit.py`, plus safe links & JSON-LD Copy kit in `render_html_report.py`.

## v3.1.0 (2026-12-20 16:00 IST — `ef4c66c`)
- Added `full` mode (`scripts/crawl_site.py`), `page` mode (`page-audit.md`), `scripts/schema_audit.py`, and `scripts/render_html_report.py`.
- Added `Bingbot`, IndexNow note, Sept 2025 QRG baseline, and multi-location/citation-tier Local SEO checklists.

## v3.0.0 (2026-12-20 14:46 IST — `64f1350`)
- Initial public open-source release with `prospect`, `call`, `weekly`, and `review` modes, `drift_monitor.py`, `score_audit.py`, and configurable `--agency-name`.
