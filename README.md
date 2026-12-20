# prospect-growth-audit

An open-source, zero-dependency agent skill for **technical SEO, AI search readiness, Schema.org JSON-LD, UI/UX, WCAG 2.2 AA basics, and CRO audits** — with **weekly regression monitoring**, a **deterministic Audit Health Scorecard**, and **deliverability-safe cold outreach**.

Works with **Google Antigravity**, **Claude Code**, **Codex**, and any agent harness that supports `SKILL.md` skills. All helper scripts use **Python 3 standard library only** (`3.11+`, zero `pip` or `npm` dependencies).

---

## Who It Is Built For

| Mode | Audience | What It Produces |
| :--- | :--- | :--- |
| **`full`** | Complete site-wide audit + prioritized master plan + HTML/PDF report | `preflight.json`, `site-crawl.json`, `site-crawl-summary.md`, `scorecard.json`, `evidence-log.md`, `schema-report.json`, `schema-fixes.jsonld`, `client-audit.md`, `audit-report.html` |
| **`page`** | Deep single-URL audit (on-page, SXO, AI citability, UX/CRO, exact schema) | `preflight.json`, `scorecard.json`, `schema-report.json`, `schema-fixes.jsonld`, `page-audit.md`, `audit-report.html` |
| **`prospect`** *(default)* | Freelancers & agencies running pre-engagement outreach | `preflight.json`, `scorecard.json`, `evidence-log.md`, `schema-fixes.jsonld` *(if needed)*, `private-brief.md`, `client-audit.md`, `cold-email.md`, `reply-notes.md`, `call-summary.md` |
| **`call`** | Freelance SEO consultants on a first discovery call | `preflight.json`, `scorecard.json`, `call-summary.md` (1-page live score, coverage count & top 5 fixes) |
| **`weekly`** | SEO agencies running weekly client audits instead of quarterly ones | `preflight.json`, `drift-report.md` (baseline diff in `snapshots/`), `scorecard.json` (delta vs. previous), `weekly-delta.md` |
| **`review`** | In-house SEO teams (SaaS, publishing, e-commerce) | `preflight.json`, `scorecard.json`, `evidence-log.md`, `schema-fixes.jsonld` *(if needed)*, `client-audit.md` (vertical + AI search + UX/CRO; skips cold outreach) |

---

## What It Checks

- **Technical SEO & Security:** `http`/`https` × apex/`www` redirect chains, `robots.txt`, recursive `<sitemapindex>` health + suspicious URL flags (`/elementor-<ID>/`, `/product/test/`, `/hello-world/`, `/author/`, duplicates), canonicals, `noindex`, `Cache-Control` / CDN headers, TLS expiry & Windows SChannel `PartialChain` warnings, baseline security headers, SSR-vs-CSR parity, back-button hijacking, and lab CWV (`LCP`, `INP`, `CLS`).
- **AI Search Access & Readiness (2026–2027 Standards):** Separates **Googlebot** (Search, AI Overviews, AI Mode), **`Google-Extended`** (Gemini/Vertex training only), **Search Console Generative AI control**, **`Applebot` vs. `Applebot-Extended`**, and non-Google **training** (`GPTBot`, `ClaudeBot`, `CCBot`) vs. **live search/citation** crawlers (`OAI-SearchBot`, `ChatGPT-User`, `Claude-SearchBot`, `PerplexityBot`). Zero fake `llms.txt` or GEO/AEO hype.
- **Content Quality & Vertical Playbooks:** Qualitative E-E-A-T, thin/demo pages, title-tag rewrite triggers, page-type mismatch (SXO), query-fan-out coverage, and dedicated playbooks for **SaaS**, **Publishing**, **E-Commerce** (including 2026–2027 `MerchantReturnPolicy` / `ShippingService` hierarchy), **Local**, and **Multilingual** (`hreflang`).
- **Structured Data (`Schema.org`):** Verifies raw HTML **and** rendered-DOM JSON-LD (never assumes "missing schema" from static HTML alone), and writes ready-to-paste `schema-fixes.jsonld` strictly from verified live facts.
- **UI/UX, Accessibility & CRO:** Zero-dependency Playwright `browser_evaluate` DOM probe (horizontal overflow, unsized `<img>`, mobile `<44x44`/`<24x24` targets, focus-visible sampling, heading skips, hidden price/buy blocks), WCAG 2.2 AA basics (`2.5.8`, `2.4.7`, `2.4.11`), **Three Answers Test**, phone-first first screen (`390x844`), Form CRO, and Quick Wins / High-Impact / Test Ideas / Copy Alternatives.
- **Honest Cold Outreach & Reply Bridge:** Strictly constrained Email 1 (`70–105` words, plain text, zero links, zero fake `Re:`/`Fwd:`, zero agency pitch) plus `reply-notes.md` (`150–320` words) for *"Want me to send the short notes?"*.

---

## Quick Install

Clone directly into your agent's global skills folder:

**Google Antigravity (Windows):**
```powershell
git clone https://github.com/DevShopifyWP/prospect-growth-audit.git "$env:USERPROFILE\.gemini\antigravity\skills\prospect-growth-audit"
```

**Google Antigravity / macOS & Linux:**
```bash
git clone https://github.com/DevShopifyWP/prospect-growth-audit.git ~/.gemini/antigravity/skills/prospect-growth-audit
```

**Optional agency-name protection** (blocks accidental mentions of your agency in cold emails and reply notes):
```powershell
$env:AUDIT_AGENCY_NAME = "My Agency,MyAgency"
# or pass --agency-name "My Agency,MyAgency" to scripts/validate_deliverables.py
```

---

## Usage Prompts

Copy and paste any prompt below into Google Antigravity, Claude Code, or Codex:

### Core Modes
- **Complete full-site audit + prioritized `P0–P3` plan + HTML/PDF report (`full`):**  
  `Use prospect-growth-audit in full mode on https://example.com`
- **One page, in depth + verified JSON-LD (`page`):**  
  `Use prospect-growth-audit in page mode on https://example.com/pricing`
- **Freelancer first call + live score (`call`):**  
  `Use prospect-growth-audit in call mode on https://example.com`
- **Agency weekly audit + change monitoring (`weekly`):**  
  `Use prospect-growth-audit in weekly mode on https://example.com`
- **In-house pre-review (`review` — SaaS, publishing, e-commerce):**  
  `Use prospect-growth-audit in review mode on https://example.com (vertical: saas)`
- **Full prospect audit + cold email + reply notes (`prospect`):**  
  `Use prospect-growth-audit on https://example.com targeting Denver, CO. Contact is Sarah.`

### Focused & Combined Prompts
- **E-commerce store + Merchant policy & checkout check:**  
  `Use prospect-growth-audit in full mode on https://store.com (vertical: ecommerce, max 250 pages) and generate verified Product and Organization JSON-LD.`
- **Publishing / blog site + AI search & E-E-A-T check:**  
  `Use prospect-growth-audit in review mode on https://blog.com (vertical: publishing) with Bingbot/AI crawler checks and Article schema fixes.`
- **Multi-location local business:**  
  `Use prospect-growth-audit in full mode on https://localbiz.com (vertical: local) checking NAP consistency, citation tiers, and LocalBusiness schema.`
- **Structured data audit & JSON-LD fix kit only:**  
  `Use prospect-growth-audit to audit rendered JSON-LD on https://example.com/product-page and generate verified schema-fixes.jsonld.`
- **Re-export print-to-PDF HTML report from an existing audit:**  
  `Run render_html_report.py on audits/example.com-YYYY-MM-DD to generate a print-ready audit-report.html.`

### Direct CLI Usage (Zero Dependencies)

```bash
# 1. SSRF-safe preflight check (add --test-ai-bots to compare live AI search-bot HTTP status codes)
python scripts/preflight_check.py "https://example.com" --out audits/example.com/preflight.json

# 2. Full-site polite SEO crawl (honors Crawl-delay, Retry-After, robots.txt self-UA, hreflang reciprocity)
python scripts/crawl_site.py "https://example.com" --max-pages 150 --out audits/example.com/site-crawl.json --markdown audits/example.com/site-crawl-summary.md

# 3. Validate Schema.org JSON-LD & generate verified starter markup
python scripts/schema_audit.py --input blocks.json --out-report audits/example.com/schema-report.json
python scripts/schema_audit.py --generate-from verified-facts.json --out-jsonld audits/example.com/schema-fixes.jsonld

# 4. Optional CrUX / PageSpeed Insights field metrics (prefer PSI_API_KEY env var over --api-key)
export PSI_API_KEY="your-key"
python scripts/psi_check.py "https://example.com" --out audits/example.com/psi.json

# 5. Optional Search Console CSV export analysis (striking-distance pos 8-20 & low-CTR titles)
python scripts/gsc_import.py Queries.csv --brand "Example" --out audits/example.com/gsc-insights.json --markdown audits/example.com/gsc-insights.md

# 6. Weekly drift baseline & regression diff (supports optional --crawl)
python scripts/drift_monitor.py audits/example.com/preflight.json --crawl audits/example.com/site-crawl.json --save --markdown audits/example.com/drift-report.md

# 7. Deterministic versioned Audit Health Scorecard (configured in scoring.json; pass --psi to include CrUX field CWV)
python scripts/score_audit.py audits/example.com/preflight.json --crawl audits/example.com/site-crawl.json --schema-report audits/example.com/schema-report.json --psi audits/example.com/psi.json --out audits/example.com/scorecard.json --markdown audits/example.com/scorecard.md

# 8. Export print-to-PDF single-file HTML report (renders gsc-insights.json when present)
python scripts/render_html_report.py --dir audits/example.com --title "Example.com Complete Audit"

# 9. Mode-aware deliverable & JSON-LD quality gate
python scripts/validate_deliverables.py --dir audits/example.com --mode full --agency-name "My Agency"
```

---

## Honest Scoring & Anti-Myth Principles

1. **Evidence-Based Rubric (`score_audit.py`):** Every score reports exact measurement coverage (e.g., `18/25 checks measured`). Unverified checks are **excluded from the denominator** — never scored as `0`. It is **not** a Google ranking score or AI citation prediction.
2. **Training-Bot Neutrality:** Blocking AI training bots (`GPTBot`, `ClaudeBot`, `Google-Extended`, `Applebot-Extended`) is a valid business policy and is **never penalized**.
3. **No Hype:** Never treats `llms.txt`, `WebMCP`, or `ai-catalog.json` as Google Search requirements or defects.
4. **Prompt-Injection Defense:** All fetched HTML, headers, `robots.txt`, and discovery files are treated strictly as untrusted data.

---

## Synthetic Sample Output

See [`examples/sample-audit/`](examples/sample-audit/) for a completely fictional example (`acme-example.invalid`) showing `scorecard.json`, `site-crawl-summary.md`, `schema-fixes.jsonld`, and `audit-report.html`. (Real client runs stay inside git-ignored `audits/`.)

## Outreach Compliance Note (Not Legal Advice)

If you use `prospect` mode cold outreach, confirm your template complies with **CAN-SPAM**, **GDPR / ePrivacy**, and **CASL** (accurate sender identity, postal address where required, working opt-out path, lawful basis). `--agency-name` is strictly opt-in — review templates with qualified legal counsel before sending at scale.

## Network vs. Offline Scripts

| Mode | Scripts |
| :--- | :--- |
| **Network calls** | `scripts/preflight_check.py`, `scripts/crawl_site.py`, `scripts/psi_check.py` |
| **Offline (local files only)** | `scripts/score_audit.py`, `scripts/drift_monitor.py`, `scripts/gsc_import.py`, `scripts/schema_audit.py`, `scripts/render_html_report.py`, `scripts/validate_deliverables.py` |

## Upgrading from 3.x / 4.0

- **Honest User-Agent by default:** `preflight_check.py` and `crawl_site.py` send `ProspectGrowthAudit/<version>` by default instead of spoofing a browser. Pass `--browser-ua` to opt in for explicit rendering-parity checks (or `--user-agent` in `crawl_site.py`).
- **`fetch_text()` and `safe_open()` return shapes:** Both now return `blocked_unsafe` and `user_agent_used` (and `safe_open()` also returns `error_body` on HTTP `>=400` responses).
- **Rubric version `1.1.0`:** `scoring.json` bumped `rubric_version` from `1.0.0` to `1.1.0`, renamed `Performance & CWV (Lab)` to `Performance & Core Web Vitals`, and added `data_sources` so lab and CrUX field checks are clearly separated. `drift_monitor.py` warns on `rubric_version_mismatch`.
- **Fail-closed `robots.txt` & sitemap truncation:** `crawl_site.py` stops with `stop_reason: "robots_unreachable"` on `5xx`/unreachable `robots.txt` (RFC 9309), and reports `sitemap_truncated`, `sitemap_child_sitemaps_declared`, and `sitemap_child_sitemaps_read` in `summary`.

---

## Running Tests

```bash
python -m compileall -q scripts tests
python -m unittest discover -s tests -v
```

---

## Acknowledgements

Design patterns adapted (and trimmed to zero-dependency essentials) from:
- [Google Search Central Documentation](https://developers.google.com/search/docs)
- [AgricIDaniel/claude-seo](https://github.com/AgricIDaniel/claude-seo) (drift baseline mindset, SXO page-type mismatch, SSR/CSR & untrusted-data guardrails)
- [coreyhaines31/marketingskills](https://github.com/coreyhaines31/marketingskills) (`seo-audit` JS-schema guardrails, AI-writing-tell hygiene, `cro` Three Answers Test & phone-first screen)
- [nextlevelbuilder/ui-ux-pro-max-skill](https://github.com/nextlevelbuilder/ui-ux-pro-max-skill) (`design-audit.mjs` DOM probe concepts & UX checklist)

## License

[MIT](LICENSE)
