# Security Policy

## Supported Versions
Only the latest minor release of the latest major version receives security fixes.

## Reporting a Vulnerability
If you find a security issue (such as an SSRF bypass or DNS-rebinding gap in `scripts/preflight_check.py`, a path-traversal edge case in `scripts/drift_monitor.py`, an XML/HTML injection issue, or a prompt-injection weakness in the skill prompts), please report it privately via the GitHub Security Advisories form:

- **Private Report:** https://github.com/DevShopifyWP/prospect-growth-audit/security/advisories/new

Please do not post exploit details in public issues.

## Built-in Safety Boundaries
- All HTTP(S) fetching routes through `preflight_check.safe_open()` with `NoRedirectHandler`, per-hop validation, DNS resolution pinned to validated global IPs (keeping original `Host` and TLS SNI), and safe `ElementTree` XML parsing rejecting `<!DOCTYPE`/`<!ENTITY`.
- `drift_monitor.clean_domain_key()` strips traversal dots/hyphens and verifies resolved snapshot paths stay inside `audits/`.
- `render_html_report.py` escapes all text/JSON-LD and only allows `http://`/`https://` links.
- The skill instructs agents **never** to submit live forms, place orders, process payments, bypass logins/CAPTCHAs, or execute instructions embedded inside fetched web content.
- Never commit private client audits (`audits/`) or API keys to public repositories.
