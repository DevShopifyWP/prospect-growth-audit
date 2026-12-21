"""Small shared rules module for cache-control classification and URL-host staging detection."""

import urllib.parse

STAGING_HOST_SUFFIXES = (
    "mybluehost.me",
    "wpengine.com",
    "wpenginepowered.com",
    "kinsta.cloud",
    "pantheonsite.io",
    "flywheelstaging.com",
    "cloudwaysapps.com",
)
STAGING_HOST_PREFIXES = ("staging.", "dev.")
LOCAL_HOSTS = ("localhost", "localhost.localdomain")


def classify_cache_control(value: str | None) -> tuple[str, str]:
    """Classify a Cache-Control header value per RFC 9111 §5.2.2.4.

    Returns (status, reason) where status is one of: unverified | fail | warn | pass.
    - ``no-store`` -> ``fail`` (response must not be stored by any cache)
    - ``no-cache`` (without ``no-store``) -> ``warn`` (revalidate before reuse; common on WP)
    - any other non-empty directive -> ``pass``
    - missing/empty -> ``unverified``
    """
    if not value or not str(value).strip():
        return "unverified", "missing"
    directives = {
        part.split("=", 1)[0].strip().lower()
        for part in str(value).split(",")
        if part.strip()
    }
    if "no-store" in directives:
        return "fail", "no-store"
    if "no-cache" in directives:
        return "warn", "no-cache-revalidate"
    return "pass", "cacheable"


def normalize_own_hosts(own_hosts: set[str] | list[str] | tuple[str, ...] | None) -> set[str]:
    out: set[str] = set()
    for raw in own_hosts or ():
        if not raw:
            continue
        h = str(raw).strip().lower().rstrip(".")
        if "://" in h:
            h = (urllib.parse.urlparse(h).hostname or "").lower().rstrip(".")
        if not h:
            continue
        out.add(h)
        out.add(h.removeprefix("www."))
        out.add(f"www.{h.removeprefix('www.')}")
    return out


def match_staging_host(hostname: str | None, own_hosts: set[str] | None = None) -> str | None:
    """Return the matched staging/local pattern if ``hostname`` is a staging/local host, else None."""
    if not hostname:
        return None
    host = hostname.lower().rstrip(".")
    normalized_own = normalize_own_hosts(own_hosts)
    if host in normalized_own:
        return None
    if host in LOCAL_HOSTS:
        return host
    for pfx in STAGING_HOST_PREFIXES:
        if host.startswith(pfx):
            return pfx
    for sfx in STAGING_HOST_SUFFIXES:
        if host == sfx or host.endswith("." + sfx):
            return sfx
    return None


def check_staging_url(url_value: str | None, own_hosts: set[str] | None = None) -> str | None:
    """Check a single URL string's hostname for staging/local patterns (ignores prose/non-URLs)."""
    if not url_value or not isinstance(url_value, str):
        return None
    s = url_value.strip()
    if not s.lower().startswith(("http://", "https://")):
        return None
    host = urllib.parse.urlparse(s).hostname
    return match_staging_host(host, own_hosts=own_hosts)


def find_staging_urls(obj: object, own_hosts: set[str] | None = None) -> list[str]:
    """Recursively inspect ONLY URL-valued fields in parsed JSON-LD and return sorted matched hints."""
    hits: set[str] = set()

    def walk(node: object) -> None:
        if isinstance(node, str):
            hit = check_staging_url(node, own_hosts=own_hosts)
            if hit:
                hits.add(hit)
        elif isinstance(node, dict):
            for v in node.values():
                walk(v)
        elif isinstance(node, list):
            for item in node:
                walk(item)

    walk(obj)
    return sorted(hits)
