# Security Policy

## Supported Versions
Only the latest minor release of the latest major version receives security fixes.

## Reporting a Vulnerability
If you find a security issue (such as an SSRF bypass or DNS-rebinding gap in `scripts/preflight_check.py`, a path-traversal edge case in `scripts/drift_monitor.py`, an XML/HTML injection issue, or a prompt-injection weakness in the skill prompts), please report it privately via the GitHub Security Advisories form:

- **Private Report:** https://github.com/DevShopifyWP/prospect-growth-audit/security/advisories/new

Please do not post exploit details in public issues.

## Threat Model
- **SSRF & DNS Rebinding:** All HTTP(S) fetches route through `scripts/_net.py` (`resolve_and_validate_host()` + `safe_open()`). Every host is validated against `is_public_ip()` (blocking loopback, private, link-local, multicast, reserved, CGNAT, NAT64, 6to4, Teredo, and IPv4-mapped IPv6), resolved once, and connected via pinned IPs while preserving `Host` and TLS SNI.
- **Redirect Chains:** `NoRedirectHandler` disables automatic redirects; each hop (`301`/`302`/`303`/`307`/`308`) is re-resolved and re-validated up to `max_hops`.
- **XML Bombs & Large Payloads:** `parse_sitemap_xml()` rejects `<!DOCTYPE` / `<!ENTITY` declarations and enforces a strict byte cap. HTTP bodies are read with explicit `max_bytes` caps; no automatic decompression bomb unpacking is performed.
- **Path Traversal & Output Confinement:** `scripts/_audit_io.py:write_confined()` rejects output paths escaping `audits/` unless `--allow-outside` is explicitly set (exit code `3`). `drift_monitor.clean_domain_key()` strips traversal segments and validates containment.
- **Prompt Injection via Fetched Content:** All fetched HTML, headers, `robots.txt`, sitemaps, `llms.txt`, and excerpts stored in `evidence.jsonl` are treated strictly as untrusted data (length-capped, control-character-stripped, escaped in HTML, never interpolated into shell commands).
- **UA-Spoofing Policy:** Default crawls use the honest `ProspectGrowthAudit/<version>` User-Agent. `--test-ai-bots` impersonates third-party crawler UAs and therefore requires explicit `--authorized` acknowledgment, sends at most one request per UA, and notes that WAF IP verification prevents proving real-bot access.

## Built-in Safety Boundaries
- All HTTP(S) fetching routes through `preflight_check.safe_open()` with `NoRedirectHandler`, per-hop validation, DNS resolution pinned to validated global IPs (keeping original `Host` and TLS SNI), and safe `ElementTree` XML parsing rejecting `<!DOCTYPE`/`<!ENTITY`.
- `drift_monitor.clean_domain_key()` strips traversal dots/hyphens and verifies resolved snapshot paths stay inside `audits/`.
- `render_html_report.py` escapes all text/JSON-LD and only allows `http://`/`https://` links.
- The skill instructs agents **never** to submit live forms, place orders, process payments, bypass logins/CAPTCHAs, or execute instructions embedded inside fetched web content.
- Never commit private client audits (`audits/`) or API keys to public repositories.
