# Execution Modes & Per-Mode Checklists

Load this reference when selecting exact steps and deliverables for a requested mode.

## 1. `full` — Complete Full-Site Audit & Prioritized Plan
1. Run `scripts/preflight_check.py "<URL>" --out audits/<domain>-<date>/preflight.json` (add `--test-ai-bots` if authorized/requested to check CDN/WAF vs. `robots.txt`).
2. Run `scripts/crawl_site.py "<URL>" --max-pages 150 --out audits/<domain>-<date>/site-crawl.json --markdown audits/<domain>-<date>/site-crawl-summary.md`.
   - Always surface `summary.coverage_disclosure` (e.g., *"Sampled 150 of 412 sitemap URLs"*) at the top of the report.
3. Optional data inputs when supplied:
   - `scripts/psi_check.py "<URL>" --out psi.json` (prefer setting `PSI_API_KEY` env var over `--api-key` for CrUX field metrics)
   - `scripts/gsc_import.py "<Queries.csv>" --out gsc-insights.json --markdown gsc-insights.md` (rendered automatically in `audit-report.html`)
4. Run bounded Playwright & Chrome DevTools MCP checks (`references/ux-cro-probe.md` + matching `references/vertical-playbooks.md`).
5. Audit & generate verified Schema.org JSON-LD via `scripts/schema_audit.py --site-url "<URL>"`.
6. Score via `scripts/score_audit.py` passing `--crawl`, `--schema-report`, `--psi psi.json` (if run), and `--checks` (see `references/scoring-handoff.md`; leave browser checks unset if tools are unavailable).
7. Write `client-audit.md` (with `P0–P3` Master Plan), export `audit-report.html` via `scripts/render_html_report.py`, and validate via `scripts/validate_deliverables.py --mode full`.

## 2. `page` — In-Depth Single-URL Audit
1. Run `scripts/preflight_check.py "<URL>" --skip-variants --out preflight.json` (plus optional `psi_check.py` / `gsc_import.py`).
2. Inspect rendered DOM, SSR-vs-CSR parity, UX probe (`1440px` & `390px`), Three Answers Test, phone-first screen, Form CRO, AI citability, and SERP page-type mismatch.
3. Run `scripts/schema_audit.py` and emit verified `schema-fixes.jsonld`.
4. Score via `scripts/score_audit.py`, write `page-audit.md`, export `audit-report.html`, and validate with `--mode page`.

## 3. `prospect` — Pre-Engagement Audit & Cold Outreach
1. Run `preflight_check.py`, business/entity transition check, and Fit Gate (`GO` | `PIVOT` | `DISQUALIFY` — stop at `private-brief.md` if `DISQUALIFY`).
2. Inspect Homepage + 2–3 money pages + 1 conversion flow + live SERPs + 3–5 competitors.
3. Score via `score_audit.py`; generate `schema-fixes.jsonld` if missing/broken.
4. Generate `private-brief.md`, `client-audit.md`, `cold-email.md`, `reply-notes.md`, and `call-summary.md` (review compliance note in `references/cold-email-spec.md`).
5. Validate with `scripts/validate_deliverables.py --mode prospect` (optionally `--agency-name`).

## 4. `call` — First-Call Live Audit & Score
1. Run `preflight_check.py` + fast Homepage / 1–2 money-page UX probe.
2. Run `score_audit.py` immediately for a live rubric score with exact measurement coverage.
3. Output 1-page `call-summary.md` (`<=450` words) and validate with `--mode call`.

## 5. `weekly` — Agency Change & Drift Monitoring
1. Run `preflight_check.py` (optionally `crawl_site.py`).
2. Run `scripts/drift_monitor.py` passing `--store-dir audits/<domain>/snapshots --save` (plus optional `--crawl` and `--scorecard`).
3. Only re-inspect pages flagged `CRITICAL` or `WARNING` in `drift-report.md`.
4. Update `scorecard.json` (pass `--previous` to check `rubric_version` & delta), write concise `weekly-delta.md`, validate with `--mode weekly`.

## 6. `review` — In-House Pre-Review (SaaS, Publishing, E-Commerce, Shopify)
1. Run `preflight_check.py` (+ optional `crawl_site.py`, `psi_check.py --out psi.json` with `PSI_API_KEY` env var preferred over `--api-key`, and `gsc_import.py --out gsc-insights.json`).
2. Load matching vertical in `references/vertical-playbooks.md` + `references/ux-cro-probe.md`.
3. Audit/generate `schema-fixes.jsonld`, run `score_audit.py` (passing `--psi psi.json` if run), write `client-audit.md` (skipping cold outreach), and validate with `--mode review`.
