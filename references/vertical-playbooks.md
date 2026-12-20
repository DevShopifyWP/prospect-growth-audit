# Vertical SEO & Pre-Review Playbooks (SaaS, Publishing, E-Commerce, Local, Multilingual)

Load **only** the vertical section(s) matching the audited website during `review`, `prospect`, or `weekly` deep checks. Designed as a focused "second pair of eyes" for in-house teams and agency strategists.

---

## 1. SaaS & B2B Software
- **Money Page Coverage:** Dedicated pages for core product, each major feature/use-case, key **integrations**, and high-intent **`/vs/` & `/alternatives/`** comparisons (query fan-out gold for AI Overviews/AI Mode).
- **Pricing Page CRO & Clarity:** Clear tier comparison, who each tier fits, transparent billing toggle (monthly vs. annual), FAQ handling switching/security/implementation objections, and direct path to trial or demo.
- **Blog-to-Product Bridge:** Commercial articles link contextually into relevant feature/pricing pages with inline CTAs (not buried solely in the footer).
- **Trust & Security Proof:** SOC 2 / ISO / GDPR badges (only if accurate), named customer logos, quantified case studies (never invented), real product screenshots over generic stock.
- **Technical & Schema:** `Organization` + `SoftwareApplication` (when prices/features are visible); SPA/Next.js SSR-vs-CSR parity for critical copy and JSON-LD; ensure gated app routes (`/app/`, `/dashboard/`) are excluded from sitemaps.

---

## 2. Publishing, Media & Content-Led Sites
- **E-E-A-T & Authorship:** Named author bios with real credentials, editorial/review policy pages, clear original sourcing, and contact/masthead transparency.
- **Freshness Hygiene:** Flag **date-only freshness bumps** (updated publish date with no substantive change). Check real publishing cadence and stale cornerstone articles.
- **Topical Clustering & Cannibalization:** Multiple posts targeting the same core query? Overlapping intent without hub-and-spoke internal links? Clear `BreadcrumbList` navigation?
- **AI Search & Reader Distribution:** Original reporting/data/methodology beats commodity summaries in AI Overviews/AI Mode. Check `robots.txt` training (`GPTBot`, `ClaudeBot`, `Google-Extended`) vs. live search (`OAI-SearchBot`, `Claude-SearchBot`, `PerplexityBot`) intentionally as a publisher business decision. For eligible news/blog domains, note Google's December 2026 **"Add to favorites"** button as an optional reader-distribution opportunity (not a ranking boost or defect).
- **Technical & Schema:** `Article` / `NewsArticle` with accurate `datePublished`, `dateModified`, `author`, `image`, and `publisher`; avoid multiple `<h1>`s on archive/index pages; remove demo/template posts.

---

## 3. E-Commerce & Direct-to-Consumer (DTC)
- **Funnel & Price Integrity:** Verify brochure/category/product/cart prices match exactly, buy buttons are visible across desktop/tablet/mobile, `/checkout/` uses a clean slug & title, zero `/product/test/` listings, and no duplicate payment gateway labels.
- **Category & Product Depth:** Replace `Uncategorized` with buyer-intent categories; flag duplicate manufacturer descriptions, missing spec tables (dimensions, warranty, compatibility, delivery), and empty `Reviews (0)` states.
- **Faceted Nav & Out-of-Stock Handling:** Filter/sort parameter URLs kept out of sitemaps and canonicalized or blocked from crawl bloat; out-of-stock products keep clear status/alternatives (never accidental `404` on high-demand SKUs).
- **Merchant Policy Precedence (2026-2027):** Visible `Shipping & Returns` pages linked from footer, product pages, cart, and checkout MUST match structured data: `Organization` (`hasMerchantReturnPolicy`, `hasShippingService`) baseline, `Offer`-level overrides (`OfferShippingDetails`, `MerchantReturnPolicy`), superseded by GMC and Search Console *Shipping and returns* settings.
- **Technical & Schema:** Verify rendered-DOM `Product` + `Offer` (price, currency, availability, valid SKU/brand); check product images (`WebP`, `alt` text, dimensions, no giant multi-MB PNGs).

### Shopify-Specific Checklist *(When Shopify Storefront Detected)*
- **Duplicate `/collections/*/products/*` URLs:** Confirm internal links point to canonical `/products/<handle>` URLs (or theme strips `within: collection`), and verify `<link rel="canonical">` resolves cleanly to `/products/<handle>`.
- **Faceted-Nav & Filter Parameters:** Audit `?filter.*`, `?sort_by=`, `?page=`, and `/collections/*/tag` URLs for crawl bloat and canonical handling.
- **Variant Schema (`ProductGroup`):** Multi-color/size products should emit `ProductGroup` + `hasVariant` (with accurate `Offer` price/availability per variant) rather than flat duplicate single-variant markup.
- **Theme & App Script Bloat:** Check leftover app embeds, duplicate tracking pixels, oversized hero video/Liquid sections, and third-party scripts degrading `INP` and `LCP`.
- **Liquid-Rendered vs. App-Injected JSON-LD:** Inspect rendered DOM for duplicate conflicting `Product` schema (e.g., native theme Liquid JSON-LD **plus** a review/SEO app injecting a second block with mismatched prices or `aggregateRating`).

---

## 4. Local Business Add-On *(Only When Geography-Dependent)*
- Verify visible NAP (Name, Address, Phone — clickable `tel:`), hours, service area, and `LocalBusiness` schema match Google Business Profile and key directories.
- **Citation Tiers (Check Public Visibility):** Tier 1 (Google Business Profile, Apple Business Connect, Bing Places) -> Tier 2 (core aggregators / major vertical platforms such as Yelp, BBB, Trustpilot, industry registries) -> Tier 3 (local chamber, niche directories). Flag conflicting NAP across any visible listing.
- **Multi-Location / Franchise Check:** Each physical location needs a unique, non-boilerplate URL with its own address, phone, hours, embedded map/directions, local reviews/proof, and matching `LocalBusiness` schema (`hasMap`, unique `telephone`, `address`).
- Flag conflicting past/current addresses, closed retail links, or missing city/service landing pages. Never assume a physical storefront for service-area or online-only brands.

---

## 5. Multilingual / Multi-Regional Add-On *(Only When `hreflang_count > 0` or Multi-Locale)*
- Verify reciprocal `hreflang` return tags, valid ISO codes, self-references, `x-default` fallback, and zero cross-locale canonical conflicts (which suppress indexing).
- Check untranslated main content, missing sitemap alternates, and IP-based auto-redirects hiding content from Googlebot.
