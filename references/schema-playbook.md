# Schema.org JSON-LD Verification & Generation Playbook

Use this playbook whenever core structured data is missing, broken, or drifted from visible content (especially in `review` and `prospect` modes). Save ready-to-paste snippets to `audits/<folder>/schema-fixes.jsonld`.

## Non-Negotiable Safety & Accuracy Rules
1. **Verify Rendered DOM First:** Static HTML (`preflight.json`) cannot see JS-injected schema. Always inspect `document.querySelectorAll('script[type="application/ld+json"]')` in a rendered browser before deciding schema is missing.
2. **Visible-Content Parity Only:** Every field written into `schema-fixes.jsonld` MUST match facts directly verified on the live site (exact name, HTTPS production URL, visible price/currency, visible phone/email/address, visible return days, verified logo URL).
3. **Zero Fabrication:** NEVER invent `aggregateRating`, `reviewCount`, `sku`, `gtin`, `openingHours`, prices, return windows, or street addresses. Omit unverified optional properties and list them in `client-audit.md` as *"Add after confirming..."*.
4. **No Staging URLs & No `http://`:** Always use canonical HTTPS production asset URLs (never `mybluehost`, `wpengine`, or `http://` images).
5. **No Placeholders in Final JSON-LD:** `validate_deliverables.py` rejects `TODO`, `TBD`, `REPLACE_ME`, and `example.com`. If a required field is unknown, ask or omit that schema block and note it in the report instead.
6. **Google Rich Result Eligibility Updates:**
   - **`HowTo`:** Removed by Google in **September 2023** (no rich results; do not pitch as a quick win).
   - **`FAQPage`:** Restricted by Google in **August 2023** to authoritative government and healthcare websites.
7. **Validation:** Run `scripts/schema_audit.py` (`--input` to audit rendered blocks, `--generate-from` to emit verified starter JSON-LD) and `validate_deliverables.py`, and always advise confirming final deployment in Google's **Rich Results Test** (`https://search.google.com/test/rich-results`).

---

## Clean Starter Patterns (Fill Only Verified Live Values)

### 1. `Organization` (with optional storewide 2026-2027 Merchant Policies)
```json
{
  "@context": "https://schema.org",
  "@type": "Organization",
  "name": "Verified Brand Name",
  "url": "https://domain.tld/",
  "logo": "https://domain.tld/verified-logo.png",
  "sameAs": [
    "https://www.linkedin.com/company/verified-handle/"
  ],
  "contactPoint": {
    "@type": "ContactPoint",
    "telephone": "+1-000-000-0000",
    "contactType": "customer service"
  }
}
```
*(For e-commerce with published policies, add `hasMerchantReturnPolicy` -> `MerchantReturnPolicy` with `applicableCountry`, `returnPolicyCategory`, `merchantReturnDays`, `returnFees`, and `hasShippingService` -> `ShippingService` — matching visible policy text word-for-word.)*

### 2. `LocalBusiness` *(Only when public street address / walk-in or local office is verified)*
Include `name`, `url`, `telephone`, `address` (`PostalAddress`), and `openingHoursSpecification` only when explicitly published on the site.

### 3. `Product` + `Offer` *(E-commerce canonical product page)*
Include `name`, `image`, `description`, `brand` (`Brand`), and `offers` (`Offer` with `url`, `priceCurrency`, `price`, `availability` e.g. `https://schema.org/InStock` matching the live cart). Add `OfferShippingDetails` only when SKU-specific shipping differs from sitewide policy.

### 4. `Article` / `BreadcrumbList` / `SoftwareApplication`
- **Article (Publishing/Blog):** `headline`, `image`, `datePublished`, `dateModified` (only substantive updates), `author` (`Person` with real visible bio URL), `publisher` (`Organization`).
- **BreadcrumbList:** Match visible breadcrumb trail verbatim with canonical `item` URLs.
- **SoftwareApplication (SaaS):** `name`, `applicationCategory`, `operatingSystem` (`Web`), `offers` (only if public pricing exists).

### Combining Multiple Blocks Safely
Wrap multiple verified types for one page in a single `@graph` object (`"@context": "https://schema.org", "@graph": [ ... ]`) or a JSON array of objects, keeping `schema-fixes.jsonld` pure valid JSON (no HTML comments or trailing commas).
