"""Isolated, SSRF-hardened network core for prospect-growth-audit (zero dependencies)."""

import http.client
import ipaddress
import socket
import ssl
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Callable

from _version import VERSION

BOT_PRODUCT_TOKEN = "ProspectGrowthAudit"
DEFAULT_USER_AGENT = f"{BOT_PRODUCT_TOKEN}/{VERSION} (+https://github.com/DevShopifyWP/prospect-growth-audit)"
BROWSER_PARITY_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/134.0.0.0 Safari/537.36"
)
# Backward-compatible alias pointing to the honest crawler UA
USER_AGENT = DEFAULT_USER_AGENT

ResolverFn = Callable[[str], tuple[bool, list[str] | None, str | None, int | None]]


class NoRedirectHandler(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req: Any, fp: Any, code: int, msg: str, headers: Any, newurl: str) -> None:
        return None


# Ranges that ``ipaddress.is_global`` still reports as global (or that tunnel to other addresses).
# Blocked outright: safer to reject a NAT64/6to4 target than trust the embedded IPv4.
_EXTRA_BLOCKED_NETWORKS = tuple(
    ipaddress.ip_network(n)
    for n in (
        "0.0.0.0/8",  # "this network"
        "100.64.0.0/10",  # carrier-grade NAT
        "192.0.0.0/24",  # IETF protocol assignments
        "198.18.0.0/15",  # benchmarking
        "224.0.0.0/4",  # IPv4 multicast
        "240.0.0.0/4",  # reserved / broadcast
        "64:ff9b::/96",  # NAT64 (embeds an IPv4 address)
        "64:ff9b:1::/48",  # local-use NAT64
        "100::/64",  # discard-only
        "2001::/32",  # Teredo (embeds an IPv4 address)
        "2002::/16",  # 6to4 (embeds an IPv4 address)
        "fec0::/10",  # deprecated site-local
        "ff00::/8",  # IPv6 multicast
        "::ffff:0:0/96",  # IPv4-mapped
    )
)


def is_public_ip(value: str | ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    """True only for unicast, globally routable addresses that are not tunnels to other addresses."""
    try:
        ip_obj = ipaddress.ip_address(value) if isinstance(value, str) else value
    except ValueError:
        return False
    if not ip_obj.is_global or ip_obj.is_multicast or ip_obj.is_reserved or ip_obj.is_loopback or ip_obj.is_link_local:
        return False
    return not any(ip_obj in net for net in _EXTRA_BLOCKED_NETWORKS)


def _as_ip_list(pinned: str | list[str] | tuple[str, ...] | None) -> list[str]:
    if not pinned:
        return []
    return [pinned] if isinstance(pinned, str) else list(pinned)


def _connect_pinned(
    ips: list[str],
    fallback_host: str,
    port: int,
    timeout: float | None,
    source_address: tuple[str, int] | None,
) -> socket.socket:
    """Try each validated IP in order; raise the last error if none connect."""
    last_err: OSError | None = None
    for addr in (ips or [fallback_host])[:4]:
        try:
            return socket.create_connection((addr, port), timeout, source_address)
        except OSError as e:
            last_err = e
    raise last_err or OSError("no addresses to connect to")


def _make_pinned_http_connection(pinned_ips: str | list[str] | tuple[str, ...] | None) -> type[http.client.HTTPConnection]:
    ips = _as_ip_list(pinned_ips)

    class _PinnedHTTPConnection(http.client.HTTPConnection):
        def connect(self) -> None:
            self.sock = _connect_pinned(ips, self.host, self.port, self.timeout, self.source_address)  # type: ignore[attr-defined]
            if self._tunnel_host:  # type: ignore[attr-defined]
                self._tunnel()  # type: ignore[attr-defined]

    return _PinnedHTTPConnection


def _make_pinned_https_connection(pinned_ips: str | list[str] | tuple[str, ...] | None) -> type[http.client.HTTPSConnection]:
    ips = _as_ip_list(pinned_ips)

    class _PinnedHTTPSConnection(http.client.HTTPSConnection):
        def connect(self) -> None:
            sock = _connect_pinned(ips, self.host, self.port, self.timeout, self.source_address)  # type: ignore[attr-defined]
            if self._tunnel_host:  # type: ignore[attr-defined]
                self.sock = sock
                self._tunnel()  # type: ignore[attr-defined]
            server_name = self._tunnel_host if self._tunnel_host else self.host  # type: ignore[attr-defined]
            self.sock = self._context.wrap_socket(sock, server_hostname=server_name)  # type: ignore[attr-defined]

    return _PinnedHTTPSConnection


class _PinnedHTTPHandler(urllib.request.HTTPHandler):
    def __init__(self, pinned_ips: str | list[str] | tuple[str, ...] | None) -> None:
        super().__init__()
        self._conn_cls = _make_pinned_http_connection(pinned_ips)

    def http_open(self, req: urllib.request.Request) -> http.client.HTTPResponse:
        return self.do_open(self._conn_cls, req)


class _PinnedHTTPSHandler(urllib.request.HTTPSHandler):
    def __init__(self, context: ssl.SSLContext, pinned_ips: str | list[str] | tuple[str, ...] | None) -> None:
        super().__init__(context=context)
        self._conn_cls = _make_pinned_https_connection(pinned_ips)

    def https_open(self, req: urllib.request.Request) -> http.client.HTTPResponse:
        return self.do_open(self._conn_cls, req, context=self._context)  # type: ignore[attr-defined]


def resolve_and_validate_host(url: str) -> tuple[bool, list[str] | None, str | None, int | None]:
    """Validate scheme/host, resolve DNS ONCE, require EVERY returned IP to be public.

    Returns (safe, validated_ips, error_reason, port). ``validated_ips`` keeps resolver order
    (de-duplicated) so callers can fall back to the next address if one is unreachable.
    """
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme not in ("http", "https"):
        return False, None, f"disallowed_scheme:{parsed.scheme}", None
    host = parsed.hostname
    if not host:
        return False, None, "missing_hostname", None
    port = parsed.port or (443 if parsed.scheme == "https" else 80)
    low = host.lower().rstrip(".")
    if low in ("localhost", "localhost.localdomain") or low.endswith(".local"):
        return False, None, "loopback_or_local_hostname", port
    try:
        ip_obj: ipaddress.IPv4Address | ipaddress.IPv6Address | None = ipaddress.ip_address(low)
    except ValueError:
        ip_obj = None
    if ip_obj is not None:
        if not is_public_ip(ip_obj):
            return False, None, f"non_global_ip:{ip_obj}", port
        return True, [str(ip_obj)], None, port
    try:
        infos = socket.getaddrinfo(host, port, proto=socket.IPPROTO_TCP)
    except socket.gaierror as e:
        return False, None, f"dns_error:{e}", port
    if not infos:
        return False, None, "dns_empty", port
    ips: list[str] = []
    for info in infos:
        addr = str(info[4][0])
        try:
            resolved = ipaddress.ip_address(addr.split("%", 1)[0])
        except ValueError:
            return False, None, f"invalid_resolved_ip:{addr}", port
        if not is_public_ip(resolved):
            return False, None, f"resolves_to_non_global_ip:{resolved}", port
        if str(resolved) not in ips:
            ips.append(str(resolved))
    return True, ips, None, port


def is_safe_public_url(url: str) -> tuple[bool, str | None]:
    """Backward-compatible wrapper returning (is_safe, error_reason)."""
    safe, _ip, reason, _port = resolve_and_validate_host(url)
    return safe, reason


def safe_open(
    url: str,
    max_bytes: int = 250_000,
    timeout: int = 12,
    headers: dict[str, str] | None = None,
    max_hops: int = 10,
    user_agent: str | None = None,
    resolver: ResolverFn | None = None,
) -> dict[str, Any]:
    """Single SSRF-safe, redirect-validated, DNS-pinning HTTP(S) opener used across all scripts."""
    resolve_fn = resolver or resolve_and_validate_host
    ua = user_agent or DEFAULT_USER_AGENT
    curr = url
    hops: list[dict[str, Any]] = []
    ctx = ssl.create_default_context()

    for _ in range(max_hops):
        safe, pinned_ips, reason, _port = resolve_fn(curr)
        if not safe:
            msg = f"Blocked unsafe URL ({reason})"
            hops.append({"url": curr, "error": msg})
            return {
                "ok": False,
                "final_url": curr,
                "status": None,
                "redirect_count": max(0, len(hops) - 1),
                "hops": hops,
                "headers": {},
                "content_type": "",
                "body": "",
                "error": msg,
                "blocked_unsafe": True,
                "user_agent_used": ua,
            }

        req_headers = {"User-Agent": ua}
        if headers:
            req_headers.update(headers)
        req = urllib.request.Request(curr, headers=req_headers, method="GET")
        opener = urllib.request.build_opener(
            NoRedirectHandler(),
            _PinnedHTTPHandler(pinned_ips),
            _PinnedHTTPSHandler(ctx, pinned_ips),
        )
        try:
            with opener.open(req, timeout=timeout) as resp:
                status = resp.getcode()
                hdrs = dict(resp.headers.items())
                ctype = resp.headers.get("Content-Type", "")
                hops.append({"url": curr, "status": status})
                body = ""
                if max_bytes > 0:
                    body = resp.read(max_bytes).decode("utf-8", errors="replace")
                return {
                    "ok": True,
                    "final_url": curr,
                    "status": status,
                    "redirect_count": max(0, len(hops) - 1),
                    "hops": hops,
                    "headers": hdrs,
                    "content_type": ctype,
                    "body": body,
                    "error": None,
                    "blocked_unsafe": False,
                    "user_agent_used": ua,
                }
        except urllib.error.HTTPError as e:
            status = e.code
            hdrs = dict(e.headers.items()) if e.headers else {}
            location = e.headers.get("Location") if e.headers else None
            try:
                err_body = e.read(4096).decode("utf-8", errors="replace") if status >= 400 else ""
            except Exception:
                err_body = ""
            hops.append({"url": curr, "status": status, "location": location})
            if status in (301, 302, 303, 307, 308) and location:
                curr = urllib.parse.urljoin(curr, location)
                continue
            return {
                "ok": False,
                "final_url": curr,
                "status": status,
                "redirect_count": max(0, len(hops) - 1),
                "hops": hops,
                "headers": hdrs,
                "content_type": hdrs.get("Content-Type", ""),
                "body": "",
                "error_body": err_body,
                "error": f"HTTP {status}",
                "blocked_unsafe": False,
                "user_agent_used": ua,
            }
        except Exception as e:
            hops.append({"url": curr, "error": str(e)})
            return {
                "ok": False,
                "final_url": curr,
                "status": None,
                "redirect_count": max(0, len(hops) - 1),
                "hops": hops,
                "headers": {},
                "content_type": "",
                "body": "",
                "error": str(e),
                "blocked_unsafe": False,
                "user_agent_used": ua,
            }

    return {
        "ok": False,
        "final_url": curr,
        "status": None,
        "redirect_count": len(hops),
        "hops": hops,
        "headers": {},
        "content_type": "",
        "body": "",
        "error": "Max redirects exceeded",
        "blocked_unsafe": False,
        "user_agent_used": ua,
    }


def normalize_url(raw_url: str) -> str:
    raw_url = raw_url.strip()
    if not raw_url.startswith(("http://", "https://")):
        return "https://" + raw_url
    return raw_url


def build_host_variants(netloc: str) -> list[str]:
    host = netloc.split(":")[0]
    port = f":{netloc.split(':', 1)[1]}" if ":" in netloc else ""
    if host.startswith("www."):
        apex = host[4:] + port
        www = host + port
    else:
        apex = host + port
        www = "www." + host + port
    return [
        f"https://{apex}/",
        f"https://{www}/",
        f"http://{apex}/",
        f"http://{www}/",
    ]


def trace_redirects(
    start_url: str,
    max_hops: int = 10,
    capture_body_bytes: int = 0,
    user_agent: str | None = None,
    resolver: ResolverFn | None = None,
) -> dict[str, Any]:
    res = safe_open(
        start_url,
        max_bytes=capture_body_bytes,
        timeout=12,
        max_hops=max_hops,
        user_agent=user_agent,
        resolver=resolver,
    )
    return {
        "hops": res["hops"],
        "final_url": res["final_url"],
        "final_status": res["status"],
        "redirect_count": res["redirect_count"],
        "headers": res["headers"],
        "body": res["body"],
        "error": res["error"],
        "user_agent_used": res["user_agent_used"],
    }


def fetch_text(
    url: str,
    max_bytes: int = 250_000,
    user_agent: str | None = None,
    resolver: ResolverFn | None = None,
) -> dict[str, Any]:
    res = safe_open(url, max_bytes=max_bytes, timeout=12, max_hops=10, user_agent=user_agent, resolver=resolver)
    return {
        "url": url,
        "final_url": res["final_url"],
        "status": res["status"],
        "content": res["body"],
        "error": res["error"],
        "blocked_unsafe": res["blocked_unsafe"],
        "user_agent_used": res["user_agent_used"],
    }
