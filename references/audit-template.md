# Deliverable A: Client-Facing Website & Growth Audit Spec

## Editorial Rules
- Write directly for the business owner as a finished consulting deliverable.
- Strip all internal notes, Fit Gate verdicts, tool names (Playwright, DevTools, MCP, Python scripts), raw evidence tags (`[VERIFIED]`, `[INFERRED]`, `[REQUIRES ACCESS]`), internal filenames, AI meta-commentary, filler introductions, and repetitive summaries.
- Every significant finding MUST include:
  - **Affected URL**
  - **Observed Evidence**
  - **Business Impact**
  - **Recommended Fix**
  - **Priority** (`Critical`, `High`, `Medium`, or `Low`)
- Do not overwhelm the prospect with minor technical nitpicks. Lead with commercial blockers (broken buy/enquiry paths, hidden prices, brand/trust drift, speed bloat) before secondary SEO polish.
- Avoid em dashes and emojis. Use clean Markdown tables where helpful.

## Mandatory 10-Section Structure
(Omit conditional subsections in Section 8 only if irrelevant to the business.)

### 1. Executive Summary
- **Audit Health Scorecard** (from `scorecard.json`): compact table showing Overall Rubric Score (`X / 100`, Grade, `rubric_version`, optional delta vs. previous audit), exact **Measurement Coverage** (`X/Y checks measured — unverified checks excluded from denominator`), **Sitemap Coverage Disclosure** (*"Sampled N of M discovered sitemap URLs"* when crawled), and the 6 pillar scores. Include the 1-line rubric disclaimer (*not a Google ranking score or predicted AI citation rate*).
- 1 concise paragraph naming the single biggest commercial obstacle and the highest-leverage opportunity.
- Compact **Top 5 Priority Table** (`#`, `Finding`, `Business Impact`, `Effort`, `Priority`).

### 2. Business & Buyer Context
- Core commercial priorities, buyer decision factors, any notable business/location/acquisition transition affecting buyer trust, and how the website currently supports customer acquisition.

### 3. Search Visibility & Commercial Keyword Opportunities
- Observed live search snapshot (explicitly labeled as a directional check / WebSearch proxy, noting visible AI Overview, Local Pack, or forum/review presence, plus any **Page-Type Mismatch** where the prospect's page format clashes with what Google rewards for a buyer query).
- Prioritized table of high-intent keyword gaps grouped by buyer stage (`Transactional`, `Commercial Investigation`, `Local`, `Customer Questions`). Label any question-mining fallback honestly and note where Search Console or analytics access is needed for exact volume/performance.

### 4. Competitor Comparison
- Side-by-side table of 3 to 5 real competitors (with exact URLs) showing specifically where competitors capture or convert buyers more effectively (pricing, policies, specs, local visibility, trust, checkout/contact ease).

### 5. Technical SEO & Performance Findings
- Confirmed issues affecting crawlability, indexability, host variants/redirect chains, sitemap cleanliness, staging/demo residue, TLS chain/expiry, caching and baseline security headers, JavaScript rendering, Core Web Vitals (always clearly labeling lab checks vs. real-user CrUX field data), analytics/consent tracking readiness, or structured data accuracy (including `MerchantReturnPolicy` / `ShippingService` for ecommerce).
- If `schema-fixes.jsonld` was generated from verified live page facts, briefly list the included schema types and advise final validation in Google's Rich Results Test.

### 6. On-Page SEO & Content Gaps
- Missing commercial landing pages, search intent/page-type misalignment, title-tag rewrite triggers (length, boilerplate stuffing, H1 mismatch, generic titles), heading/meta description/alt-text weaknesses, thin/duplicate/demo copy, site-type-specific gaps (e.g., SaaS comparison pages, uncategorized products, out-of-stock handling, `hreflang` conflicts on multilingual sites), and missing decision-stage answers or first-hand expertise.

### 7. UI/UX, Accessibility & Conversion Optimization (CRO) Findings
- Verified usability breakdowns, hidden/empty/dead CTAs, mobile layout & tap-target/focus basics (WCAG 2.2 AA advisory checks such as target size, sticky overlays obscuring focus, form labels, clickable `tel:`/`mailto:` links), **Three Answers Test** (*What is it? / What do I get? / Where do I act?*), **phone-first first screen** check (`390x844`), form friction, trust proof, copy/price mismatches, and enquiry, booking, or checkout barriers.
- Group recommendations clearly into **Quick Wins**, **High-Impact Changes**, **Test Ideas** (A/B hypotheses, never guaranteed lifts), and **Copy Alternatives** (2–3 concrete headline/CTA rewrites grounded in real site facts).
- For each finding, state what is wrong, where it occurs, why it affects buyer behaviour, and what to fix.

### 8. Local SEO, Ecommerce & Off-Page Authority *(Conditional)*
- Include only subsections relevant to the business model and backed by observable evidence (Google Business Profile visibility, reviews, NAP/address consistency, local landing pages, policy transparency, product/category UX, brand/community sentiment).
- Explicitly state where backlink audits, GBP insights, Merchant Center warnings, or Search Console metrics require access. Never assume a physical storefront for service-area or online-only businesses.

### 9. Search Evolution & AI Readiness
- Practical, business-specific steps to stay visible across Google Search, AI Overviews, AI Mode, and AI-assisted answer engines: crawlable unambiguous pricing/specs/policies (verified in rendered DOM, not raw HTML alone), original non-commodity expertise, decision-stage query fan-out answers, entity/off-site consistency (`sameAs`, YouTube, Reddit/directories where relevant), and separate policy lines for AI **training** (`GPTBot`, `ClaudeBot`, `Google-Extended`, `Applebot-Extended`), **live search/citations** (`Googlebot`, `Applebot`, `OAI-SearchBot`, `Claude-SearchBot`, `PerplexityBot`), and Search Console's generative AI control.
- Zero hype and zero fabricated 0-100 AI/GEO scores. Never present `llms.txt`, `WebMCP`, `ai-catalog.json`, or special GEO/AEO markup as mandatory Google requirements or defects. For eligible news/blog publishers, mention Google's December 2026 "Add to favorites" button only as an optional reader-distribution opportunity. Note plainly that AI search impressions/clicks require Search Console access.

### 10. Prioritized 90-Day Roadmap, KPIs & Verified Sources
- **Days 1-30 (Foundation & Conversion Fixes)**: Broken funnel/CTA fixes, critical technical/caching/TLS blockers, staging/demo cleanup, analytics/consent verification, trust & policy clarity.
- **Days 31-60 (Qualified Search Visibility)**: Clean URLs/slugs, priority commercial/category page buildout, policy/spec schema, internal linking, local optimization, decision-stage content.
- **Days 61-90 (Authority & Optimization)**: Competitor gap capture, owner reviews/proof collection, topical depth, mobile/checkout/WCAG polish, Search Console query refinement.
- **Recommended KPIs**: Qualified organic enquiries, phone calls, bookings, completed purchases, priority landing page conversions, real-user Core Web Vitals (`LCP`, `INP`, `CLS`), crawl/indexing cleanliness, and verified Search Console metrics once connected. Never guarantee rankings, traffic, or revenue.
- **Verified Source References**: Compact list of audited URLs, competitor URLs, and official references cited (Google Search Central, W3C WCAG 2.2 AA where cited).

---

## Companion Mode Templates

### First-Call Live Summary (`call-summary.md`, `<= 450` words)
Used in **`call`** mode (and optional handout in `prospect` mode) so a consultant can screen-share a crisp score and top fixes on call #1:
- Header: Prospect domain, date, Audit Health Rubric Score (`X/100`, Grade, Coverage `X/Y checks measured`).
- Compact 6-pillar score table.
- **Top 5 Proposal-Ready Fixes** (1 line each: what's broken, where, business impact, quick effort tag `Low` / `Med` / `High`).
- 1-line rubric disclaimer + suggested first 30-day focus + what requires access (`GSC`, `GA4`, `CrUX`).

### Complete Prioritized Master Plan Table (Required in `full` Mode)
Add right above the 90-day roadmap:
`| Priority | Issue | Affected URL(s) | Business / SEO Impact | Effort | Owner | Verification Check |`
- **`P0 (Critical / Blockers)`**: Outages, `noindex`/canonical errors, broken checkout/CTAs, hidden prices, TLS failures, `Googlebot` blocks, staging leaks.
- **`P1 (High-Impact Revenue & Indexation)`**: Duplicate/missing metas, orphan/deep pages, broken internal links, speed/caching bloat, missing/broken `Product`/`Organization`/`LocalBusiness` schema.
- **`P2 (Growth, Content & AI Readiness)`**: Page-type mismatch, thin content upgrades, query-fan-out guides, vertical/comparison hubs, `hreflang`, internal linking, `Bingbot`/AI search alignment.
- **`P3 (Polish & Ongoing Monitoring)`**: Minor alt/accessibility polish, `IndexNow` setup, optional reader-distribution opportunities, weekly drift monitoring.

### In-Depth Single-Page Audit (`page-audit.md`, `page` Mode)
1. **Page Snapshot & Scorecard** (`URL`, page type, target intent/query, rubric score & coverage).
2. **Technical & Rendering Parity** (HTTP status, canonical, indexability, headers, caching, SSR vs. CSR, lab CWV).
3. **On-Page, Content, E-E-A-T & Page-Type Mismatch** (title rewrite triggers, meta, `H1–H6` tree, word depth, internal links/anchors, image alt/sizing, freshness, SERP format comparison).
4. **AI Search & Citability Readiness** (direct answers near section tops, specific verifiable facts, query-fan-out sub-questions covered vs. missing, crawler access — zero fake `%` scores).
5. **Structured Data Audit & Ready-to-Paste `schema-fixes.jsonld`** (from `schema_audit.py` + Rich Results Test note).
6. **UI/UX, WCAG 2.2 AA & CRO Deep Dive** (DOM probe results, Three Answers Test, phone-first first screen, Form CRO, Quick Wins / High-Impact / Test Ideas / Copy Alternatives).
7. **Prioritized Page Fix Plan** (`P0` -> `P3` with effort & verification method).

### Agency Weekly Delta (`weekly-delta.md`)
Used in **`weekly`** mode alongside `drift-report.md`:
- Snapshot dates, **Score Delta** (`previous -> current`), counts (`CRITICAL` / `WARNING` / `INFO`).
- Only items that changed or remain open `CRITICAL` regressions, owner/action, and verified fix confirmations.
- Zero filler boilerplate when a week is green ("No material regressions detected this week.").
