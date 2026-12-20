# Deliverable B & C: Cold Email & Reply-Ready Short Notes Spec

Write both ONLY AFTER completing Deliverable A (`client-audit.md`). Anchor everything on the strongest verified commercial observation from the audit.

---

## Deliverable B: First-Contact Cold Email (`cold-email.md`)

### Absolute Constraints (Validated Automatically)
- **Zero Agency Pitch**: NEVER pitch your company background, list of services, portfolio links, credentials, or SEO retainers in Email 1, and never include calendar booking links. Passing `--agency-name` / `AUDIT_AGENCY_NAME` to `validate_deliverables.py` is **opt-in** so you can avoid accidental sales pitches without breaking legal sender-identification requirements (see Compliance Note below).
- **2027 Inbox Deliverability Hygiene**: Plain text only. **Zero URLs or hyperlinks** (`http://`, `https://`, markdown links — bare domain mentions like `example.com` in prose are fine). Zero attachments. Zero tracking pixels. No fake `Re:`/`Fwd:` subject prefixes. No `!` or `$` spam triggers in the subject line.
- **Word Count**: Strictly **70 to 105 words** (email body only, excluding Subject line).
- **Formatting**: Zero em dashes. Zero emojis. Zero bullet lists. Zero unexpected brackets (only `[Name]` / `[First Name]` if sender/recipient name is unknown).
- **Tone**: Natural, peer-level consultant. Plain, conversational English. Short sentences (one idea per sentence; keep under 28 words). Professional without stiffness.

### Fit-Verdict Angle Matrix
Match the hook to the prospect's real situation (never send a generic SEO email to a `PIVOT` prospect):
- **`PIVOT (CRO / Web Dev Primary)`**: Lead with the single broken buyer path, hidden price/CTA, empty link, checkout friction, or stale test/demo page that directly costs enquiries or orders.
- **`PIVOT (Post-Acquisition / Brand Drift)`**: Lead with one verifiable contradiction (e.g., broken product links, outdated entity/contact details, or closed-storefront link) that confuses serious buyers.
- **`GO (SEO Primary)`**: Lead with one concrete high-intent buyer gap (e.g., missing dedicated page for a core service, non-indexed money page, or competitor capturing a clear local/commercial query).

### Commercial Translation
- Bad: "Your service pages have poor keyword optimization and weak internal linking."
- Good: "Potential customers searching for your specific services have a hard time finding dedicated pages on your site."

### Banned Phrases & Patterns
Never use:
- "I hope you're doing well" / "Hope this finds you well"
- "I came across your website" / "Your website looks great"
- "I wanted to introduce my company" / "We are a leading"
- "I can guarantee" / "guarantee more traffic" / "guarantee rankings"
- "Unlock your website's full potential" / "elevate your online presence" / "take your business to the next level"
- "I noticed several SEO issues" / "competitors are stealing your customers"
- "Book a quick call" / "Schedule a call" / "15-minute call" / Calendly or meeting links
- AI-cliché filler: "delve into", "game-changer", "skyrocket"
- Any fear-based urgency, generic compliments, or spam-trigger language.

### Exact Output Format (`cold-email.md`)
```text
Subject: [3 to 6 words, specific to their business or page, natural phrasing]

Hi [Name],

[Opening: 1 direct, concrete observation about their business or a specific page.]

[Finding + Relevance: 1 to 2 short sentences naming one verified issue and why it matters to a potential customer.]

[Opportunity: 1 short sentence highlighting a practical improvement in plain business terms.]

[Closing: 1 simple, low-pressure question inviting a reply, e.g., asking if they want the short notes.]

[First Name]
```

*(Note: If following up once 4 to 5 business days later with no reply, keep the bump under 40 words in the same thread referencing the single concrete issue with zero guilt-tripping. Do not append follow-ups inside `cold-email.md` — keep `cold-email.md` pure ready-to-send Email 1.)*

---

## Deliverable C: Reply-Ready Short Notes (`reply-notes.md`)

Because Email 1 ends by offering *"short notes"*, generate `reply-notes.md` immediately so the sender can reply fast with real value instead of scrambling or dumping a 2,500-word audit.

### Constraints (Validated Automatically)
- **Word Count**: Strictly **150 to 320 words** (target ~200–270 words).
- **Zero Agency Pitch / Privacy Wall**: Same rules as Email 1 — no agency name, no retainer pricing, no tool names, no internal tags, no em dashes, no emojis.
- **Content**:
  1. 1-line warm context thanking them for replying.
  2. **Top 3 concrete verified issues** (short bullet points are fine here!) — each naming the exact page/path, what is broken in plain language, and why it matters to buyers.
  3. 1 practical quick-win note ("Fix order: #1 and #2 are usually quick updates before tackling speed/search visibility.").
  4. 1 low-pressure closing question offering to send the full written roadmap or compare notes on how their team would like to handle it.

---

## Compliance Note (Not Legal Advice — Review With Qualified Counsel)
Cold commercial email laws vary by jurisdiction (**CAN-SPAM** in the US, **GDPR / ePrivacy** in the EU/UK, **CASL** in Canada). Depending on where you and the recipient operate, you may be legally required to include:
- Accurate sender identity (legal/business name and valid `From` header)
- A valid physical postal address (required under CAN-SPAM)
- A clear, working opt-out / unsubscribe mechanism (honored promptly)
- Lawful basis / consent where applicable (especially GDPR and CASL)

If you use `--agency-name` to block agency pitches inside the email *body*, verify your signature/footer still satisfies applicable law before sending. Have a qualified legal reviewer approve your outreach template.
