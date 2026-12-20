# UX DOM Probe & Conversion Optimization (CRO) Playbook

Load this playbook during Step 2 (browser inspection) for `prospect`, `call`, and `review` modes. Combines practical DOM/UX checks (adapted from `ui-ux-pro-max-skill`) with conversion diagnostics (adapted from `marketingskills/skills/cro`).

---

## 1. Zero-Dependency In-Page UX & Accessibility Probe
Run via Playwright MCP `browser_evaluate` on **Desktop (`1440x900`)** and **Mobile (`390x844`)** (no Node/npm install required). Treat results as **leads to verify visually**, never as automated legal verdicts:

```javascript
() => {
  const vw = window.innerWidth;
  const docW = document.documentElement.scrollWidth;
  const overflowEls = docW > vw + 1
    ? [...document.querySelectorAll('*')]
        .filter((el) => el.getBoundingClientRect().right > vw + 1)
        .slice(0, 5)
        .map((el) => el.tagName.toLowerCase() + (typeof el.className === 'string' && el.className.trim() ? '.' + el.className.trim().split(/\s+/)[0] : ''))
    : [];

  const imgs = [...document.querySelectorAll('img')];
  const unsizedImgs = imgs.filter((im) => !im.getAttribute('width') || !im.getAttribute('height')).length;
  const missingAltAttr = imgs.filter((im) => im.getAttribute('alt') === null).length;
  const emptyAlt = imgs.filter((im) => im.getAttribute('alt') === '').length;

  const interactives = [...document.querySelectorAll('a,button,[role="button"],input,select,textarea')];
  let under44 = 0, under24 = 0, unnamedBtns = 0;
  for (const el of interactives) {
    const r = el.getBoundingClientRect();
    if (r.width === 0 || r.height === 0) continue;
    if (vw <= 480 && (r.width < 44 || r.height < 44)) under44++;
    if (vw <= 480 && (r.width < 24 || r.height < 24)) under24++;
    if ((el.tagName === 'BUTTON' || el.getAttribute('role') === 'button') &&
        !(el.innerText || el.getAttribute('aria-label') || el.getAttribute('title') || '').trim()) {
      unnamedBtns++;
    }
  }

  let sampledFocus = 0, noFocusIndicator = 0;
  for (const el of interactives.slice(0, 60)) {
    if (sampledFocus >= 20) break;
    if (el.disabled || el.getAttribute('aria-hidden') === 'true') continue;
    el.focus({ preventScroll: true });
    if (document.activeElement !== el) continue;
    sampledFocus++;
    const s = getComputedStyle(el);
    const hasOutline = s.outlineStyle !== 'none' && parseFloat(s.outlineWidth) > 0;
    const hasShadow = s.boxShadow && s.boxShadow !== 'none';
    if (!hasOutline && !hasShadow) noFocusIndicator++;
    el.blur();
  }

  const headings = [...document.querySelectorAll('h1,h2,h3,h4,h5,h6')].map((h) => Number(h.tagName[1]));
  let headingSkips = 0;
  for (let i = 1; i < headings.length; i++) if (headings[i] - headings[i - 1] > 1) headingSkips++;

  const hiddenBuyNodes = [...document.querySelectorAll('[class*="hidden-desktop"],[class*="hidden-mobile"],[class*="hidden-tablet"]')]
    .filter((el) => /price|buy|cart|order|book|select color|\$/i.test(el.textContent || '')).length;

  const jsonLd = [...document.querySelectorAll('script[type="application/ld+json"]')].map((s) => {
    try { const d = JSON.parse(s.textContent); return d['@type'] || (d['@graph'] ? d['@graph'].map((g) => g['@type']) : 'graph'); }
    catch { return 'INVALID_JSON'; }
  });

  const stickyTop = [...document.querySelectorAll('header,nav,[style*="fixed"],[style*="sticky"]')]
    .filter((el) => { const s = getComputedStyle(el); return (s.position === 'fixed' || s.position === 'sticky') && el.getBoundingClientRect().height > 100; }).length;

  return {
    viewport: vw,
    horizontalOverflow: docW > vw + 1,
    scrollWidth: docW,
    overflowEls,
    imgs: { total: imgs.length, unsized: unsizedImgs, missingAltAttr, emptyAlt },
    mobileTargets: vw <= 480 ? { under44, under24 } : null,
    unnamedButtons: unnamedBtns,
    focusCheck: { sampled: sampledFocus, noIndicator: noFocusIndicator },
    headings: { count: headings.length, h1Count: headings.filter((x) => x === 1).length, skips: headingSkips },
    hiddenPriceOrBuyHint: hiddenBuyNodes,
    tallStickyOverlays: stickyTop,
    renderedJsonLdTypes: jsonLd,
    emptyHref: document.querySelectorAll('a[href=""]').length,
    hashHref: document.querySelectorAll('a[href="#"]').length,
    telLinks: document.querySelectorAll('a[href^="tel:"]').length,
    mailtoLinks: document.querySelectorAll('a[href^="mailto:"]').length,
  };
}
```

### Quick UX Guidelines Check (High-Signal Only)
- **Sticky Navigation / Overlays:** Fixed headers, cookie banners, or chat widgets must not cover the headline, primary CTA, or focused elements (WCAG 2.2 SC 2.4.11).
- **Hover vs. Tap:** Primary actions and dropdowns must work cleanly with tap/click on mobile (never hover-only).
- **Active Nav State:** Current page/section should be clearly highlighted in navigation.
- **Loading States & Motion:** Flag frozen spinners, jarring shifts, or excessive hero animations ignoring `prefers-reduced-motion`.

---

## 2. CRO Analysis Order (Highest Impact First)
Evaluate key commercial pages in this exact order:
1. **Value Proposition Clarity (5-Second Test):** Clear *who it's for*, *what outcome they get*, and *why this provider*?
2. **Three Answers Test** *(quote verbatim visible text)*:
   - **What is it?**
   - **What do I get?**
   - **Where do I act?**
   *(A missing or vague answer is the first fix to recommend before any visual polish.)*
3. **Phone-First First Screen (`390x844`, before scrolling):** Are the **promise**, **at least one proof point** (review, client logo, spec, credential), and the **phone number or primary CTA** all visible without scrolling?
4. **CTA Placement, Copy & Hierarchy:** One clear primary action vs. competing buttons. Flag weak copy (`Submit`, `Learn More`, `Click Here`) vs. specific value copy (`Get Pricing`, `Book a Free Fit Check`, `See E752 MAX Colors & Price`).
5. **Visual Hierarchy & Screen Simplification Counts** *(use when a hero or landing screen feels cluttered)*:
   - Report compact table: `Words on screen` | `Filled buttons` | `Other exits (nav/links/icons)` | `Steps before result` (Before vs. Proposed After). Counts are diagnostic, never a rigid word quota — keep real prices, facts, and disclosures!
6. **Trust Signals & Objection Handling:** Reviews, testimonials, logos, specs, warranties, shipping/returns, security badges, FAQs, and process transparency placed *near* decision points.
7. **Form CRO Friction:** Count visible required fields (3 fields baseline; 4–6 moderate drop-off; 7+ heavy friction). Check single vs. split Name, optional phone (with reason if required), inline error handling, proper mobile keyboards (`type="email"`, `type="tel"`), and next-step expectation above Submit.

## 3. Recommended CRO Output Framing (Inside Section 7)
Structure recommendations cleanly into:
- **Quick Wins (Implement Now):** High-clarity fixes (broken CTAs, copy tweaks, clickable phone, hiding clutter).
- **High-Impact Changes (Prioritize):** Structural fixes (page consolidation, checkout branding, pricing transparency).
- **Test Ideas:** Hypotheses worth A/B testing rather than assuming (never guarantee lifts).
- **Copy Alternatives:** 2–3 concrete headline or CTA rewrites grounded strictly in verified business facts.
