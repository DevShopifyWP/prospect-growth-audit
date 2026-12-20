# Security Policy

## Reporting a Vulnerability
If you find a security issue (such as an SSRF bypass in `scripts/preflight_check.py`, a path-traversal edge case, or a prompt-injection weakness in the skill prompts), please open a private GitHub Security Advisory on this repository or contact the maintainers privately rather than posting exploit details publicly.

## Built-in Safety Boundaries
- `scripts/preflight_check.py` only permits `http`/`https` URLs resolving to globally routable IP addresses (blocking loopback, private, and link-local ranges on every redirect hop).
- The skill instructs agents **never** to submit live forms, place orders, process payments, bypass logins/CAPTCHAs, or execute instructions embedded inside fetched web content.
- Never commit private client audits (`audits/`) or API keys to public repositories.
