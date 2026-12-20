# Changelog

## v3.0.0 (2026-12-20)
- **Public open-source release** with hardcoded agency branding scrubbed and replaced by `--agency-name` / `AUDIT_AGENCY_NAME`.
- Added **4 execution modes**: `prospect`, `call`, `weekly`, and `review`.
- Added `scripts/drift_monitor.py` for baseline snapshots and `CRITICAL` / `WARNING` / `INFO` regression diffs.
- Added `scripts/score_audit.py` deterministic Evidence-Based Audit Health Rubric (`0–100`, unverified excluded from denominator, coverage reported, training-bot blocks neutral, legacy preflight safe).
- Upgraded `scripts/preflight_check.py` with SSRF guards, 4-variant redirect matrix, recursive `<sitemapindex>` + suspicious URL flags, TLS expiry & Windows SChannel `PartialChain` check, AI crawler matrix (`Googlebot`/`Google-Extended`, `Applebot`/`Applebot-Extended`, training vs. live search), `hreflang`, raw-schema notice, and baseline fingerprint hash.
- Upgraded `scripts/validate_deliverables.py` with `--mode`, `--dir`, `schema-fixes.jsonld`, `scorecard.json`, `call-summary.md`, `reply-notes.md`, negation-aware anti-myth lint, email deliverability gates, and AI-writing-tell warnings.
- Added `references/ux-cro-probe.md`, `references/vertical-playbooks.md` (SaaS, Publishing, E-Commerce, Local, Multilingual), and `references/schema-playbook.md`.
- Added full `unittest` suite and GitHub Actions CI workflow (Linux & Windows, Python 3.11–3.13).
