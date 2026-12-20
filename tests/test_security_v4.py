import http.server
import json
import os
import re
import socket
import socketserver
import sys
import tempfile
import threading
import tomllib
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "scripts"
sys.path.insert(0, str(SCRIPTS))

import _version  # noqa: E402
import crawl_site as cs  # noqa: E402
import drift_monitor as dm  # noqa: E402
import gsc_import as gi  # noqa: E402
import preflight_check as pc  # noqa: E402
import psi_check as psi  # noqa: E402
import render_html_report as rh  # noqa: E402
import score_audit as sa  # noqa: E402


class _RedirectAndRateLimitHandler(http.server.BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        return

    def do_GET(self):
        port = self.server.server_address[1]
        if self.path == "/redirect-to-loopback":
            self.send_response(302)
            self.send_header("Location", f"http://127.0.0.1:{port}/secret")
            self.end_headers()
            return
        if self.path == "/secret":
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"TOP_SECRET")
            return
        if self.path.startswith("/always-429"):
            self.send_response(429)
            self.send_header("Retry-After", "0")
            self.end_headers()
            return
        if self.path == "/robots.txt":
            self.send_response(200)
            self.send_header("Content-Type", "text/plain")
            self.end_headers()
            self.wfile.write(b"User-agent: ProspectGrowthAudit\nDisallow: /private/\nCrawl-delay: 0\n")
            return
        if self.path == "/en":
            html = (
                f'<html><head><title>EN</title>'
                f'<link rel="alternate" hreflang="en" href="http://127.0.0.1:{port}/en">'
                f'<link rel="alternate" hreflang="fr" href="http://127.0.0.1:{port}/fr">'
                f'</head><body><h1>EN</h1><a href="/fr">FR</a></body></html>'
            )
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.end_headers()
            self.wfile.write(html.encode())
            return
        if self.path == "/fr":
            # Deliberately omits return link back to /en AND omits self-reference
            html = (
                f'<html><head><title>FR</title>'
                f'<link rel="alternate" hreflang="de" href="http://127.0.0.1:{port}/de">'
                f'</head><body><h1>FR</h1></body></html>'
            )
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.end_headers()
            self.wfile.write(html.encode())
            return
        if self.path == "/":
            html = (
                '<html><head><title>429 Site</title></head><body>'
                '<a href="/always-429?a=1">1</a><a href="/always-429?a=2">2</a>'
                '<a href="/always-429?a=3">3</a><a href="/always-429?a=4">4</a>'
                '</body></html>'
            )
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.end_headers()
            self.wfile.write(html.encode())
            return
        self.send_response(404)
        self.end_headers()


class TestSecurityAndHardeningV4(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.httpd = socketserver.TCPServer(("127.0.0.1", 0), _RedirectAndRateLimitHandler)
        cls.port = cls.httpd.server_address[1]
        cls.thread = threading.Thread(target=cls.httpd.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()
        cls.httpd.server_close()

    def test_fetch_text_blocks_redirect_to_loopback(self):
        env_clean = {k: v for k, v in os.environ.items() if k.lower() not in ("http_proxy", "https_proxy", "all_proxy")}
        env_clean["NO_PROXY"] = "127.0.0.1,localhost"
        real_resolve = pc.resolve_and_validate_host

        def allow_first_only(url):
            if "/redirect-to-loopback" in url:
                return True, "127.0.0.1", None, self.port
            return real_resolve(url)

        with mock.patch.dict(os.environ, env_clean, clear=True), mock.patch.object(pc, "resolve_and_validate_host", side_effect=allow_first_only):
            res = pc.fetch_text(f"http://127.0.0.1:{self.port}/redirect-to-loopback")
        self.assertTrue(res["blocked_unsafe"])
        self.assertIn("Blocked unsafe URL", res["error"])
        self.assertEqual(res["content"], "")

    def test_dns_rebinding_mixed_public_and_private_ip_rejected_without_connect(self):
        fake_infos = [
            (socket.AF_INET, socket.SOCK_STREAM, socket.IPPROTO_TCP, "", ("93.184.216.34", 443)),
            (socket.AF_INET, socket.SOCK_STREAM, socket.IPPROTO_TCP, "", ("169.254.169.254", 443)),
        ]
        with mock.patch("socket.getaddrinfo", return_value=fake_infos), mock.patch("socket.create_connection") as mock_conn:
            res = pc.safe_open("https://rebind.example/")
            self.assertTrue(res["blocked_unsafe"])
            self.assertIn("resolves_to_non_global_ip", res["error"])
            mock_conn.assert_not_called()

    def test_tls_check_blocks_private_and_shell_injection_hostnames(self):
        r_bad = pc.check_tls_certificate("ex.com; calc.exe", check_schannel=False)
        self.assertFalse(r_bad["openssl_verified"])
        self.assertIn("invalid hostname", r_bad["openssl_error"].lower())

        r_priv = pc.check_tls_certificate("127.0.0.1", check_schannel=False)
        self.assertFalse(r_priv["openssl_verified"])
        self.assertIn("Blocked unsafe URL", r_priv["openssl_error"])

    def test_sitemap_xml_cdata_entities_namespaces_comments_and_xxe(self):
        xml_ok = (
            '\ufeff<?xml version="1.0" encoding="UTF-8"?>\n'
            '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
            '  <!-- <url><loc>https://evil.example/commented</loc></url> -->\n'
            '  <url><loc><![CDATA[https://a.com/x]]></loc><lastmod>2026-12-01</lastmod></url>\n'
            '  <url><loc>https://a.com/search?a=1&amp;b=2</loc></url>\n'
            '</urlset>'
        )
        parsed = pc.parse_sitemap_xml(xml_ok)
        self.assertIsNone(parsed["error"])
        locs = [e["loc"] for e in parsed["entries"]]
        self.assertEqual(locs, ["https://a.com/x", "https://a.com/search?a=1&b=2"])
        self.assertNotIn("https://evil.example/commented", locs)

        billion_laughs = (
            '<?xml version="1.0"?>'
            '<!DOCTYPE lolz [<!ENTITY lol "lol"><!ENTITY lol2 "&lol;&lol;">]>'
            '<urlset><url><loc>&lol2;</loc></url></urlset>'
        )
        bad = pc.parse_sitemap_xml(billion_laughs)
        self.assertEqual(bad["error"], "unsafe_xml_declaration")
        self.assertEqual(bad["entries"], [])

    def test_honest_user_agent_and_robots_bom_crlf(self):
        self.assertTrue(pc.DEFAULT_USER_AGENT.startswith(f"ProspectGrowthAudit/{_version.VERSION}"))
        robots_raw = "\ufeffUser-agent: ProspectGrowthAudit\r\nDisallow: /private/\r\nAllow: /private/open$\r\nCrawl-delay: 1.5\r\nUser-agent: *\r\nDisallow: /\r\n"
        res = pc.parse_robots(robots_raw)
        self.assertEqual(res["crawl_delay"], 1.5)
        self.assertTrue(pc.robots_match_allows(res["groups"], "ProspectGrowthAudit", "/"))
        self.assertFalse(pc.robots_match_allows(res["groups"], "ProspectGrowthAudit", "/private/x"))
        self.assertTrue(pc.robots_match_allows(res["groups"], "ProspectGrowthAudit", "/private/open"))
        self.assertFalse(pc.robots_match_allows(res["groups"], "OtherBot", "/"))

    def test_crawl_429_stop_reason_and_hreflang_reciprocity(self):
        env_clean = {k: v for k, v in os.environ.items() if k.lower() not in ("http_proxy", "https_proxy", "all_proxy")}
        env_clean["NO_PROXY"] = "127.0.0.1,localhost"
        with mock.patch.dict(os.environ, env_clean, clear=True), mock.patch.object(pc, "resolve_and_validate_host", return_value=(True, "127.0.0.1", None, self.port)):
            r429 = cs.crawl_site(
                f"http://127.0.0.1:{self.port}/",
                max_pages=10,
                workers=1,
                delay=0.0,
                respect_sitemap=False,
                max_consecutive_429=2,
                max_retries=1,
            )
            self.assertEqual(r429["summary"]["stop_reason"], "stopped_after_consecutive_429")

            r_hl = cs.crawl_site(
                f"http://127.0.0.1:{self.port}/en",
                max_pages=10,
                workers=1,
                delay=0.0,
                respect_sitemap=False,
            )
        ic = r_hl["summary"]["issue_counts"]
        self.assertGreaterEqual(ic["hreflang_missing_return_tags"], 1)
        self.assertGreaterEqual(ic["hreflang_missing_self_reference"], 1)
        self.assertGreaterEqual(ic["hreflang_missing_x_default"], 1)

    def test_clean_domain_key_blocks_traversal(self):
        self.assertEqual(dm.clean_domain_key({"canonical_domain_key": ".."}), "site")
        self.assertEqual(dm.clean_domain_key({"canonical_domain_key": "../etc/passwd"}), "etc-passwd")
        self.assertEqual(dm.clean_domain_key({"canonical_domain_key": "..."}), "site")
        self.assertEqual(dm.clean_domain_key({"canonical_domain_key": ".hidden.example."}), "hidden.example")

    def test_html_report_xss_title_jsonld_and_links(self):
        out = rh.render_html_report(
            "<script>alert('title')</script>",
            None,
            [("XSS", "Bad [JS](javascript:alert(1)) and [Data](data:text/html,<script>x</script>).")],
            None,
            '{"name":"</script><img src=x onerror=alert(1)>"}',
        )
        self.assertNotIn("<script>alert('title')</script>", out)
        self.assertNotIn("javascript:alert(1)", out)
        self.assertNotIn("data:text/html", out)
        self.assertNotIn("</script><img src=x onerror=alert(1)>", out)
        self.assertIn("&lt;/script&gt;&lt;img", out)

    def test_version_consistency_single_source(self):
        pyproject = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
        py_ver = pyproject["project"]["version"]
        self.assertEqual(py_ver, _version.VERSION)
        changelog = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
        m = re.search(r"(?m)^##\s+v(\d+\.\d+\.\d+)\b", changelog)
        self.assertIsNotNone(m)
        self.assertEqual(m.group(1), py_ver)

    def test_scorecard_golden_file_and_rubric_mismatch_warning(self):
        pf = {
            "canonical_domain_key": "golden.example",
            "homepage_trace": {"final_status": 200, "cache_and_server_headers": {"cache-control": "public, max-age=300"}, "security_headers_missing": []},
            "host_variant_matrix": [{"tested_url": "https://golden.example/", "enforces_https": True, "redirect_count": 0}],
            "robots_txt": {"status": 200, "ai_crawler_policy": {"google_search": {"Googlebot": "inherits_wildcard"}, "ai_search_and_user": {"OAI-SearchBot": "allowed_root"}}},
            "sitemap_check": {"root_status": 200, "total_urls_sampled": 10, "suspicious_url_flags": {}},
            "homepage_html_quick_scan": {
                "title": "Golden Example Site",
                "title_length": 19,
                "meta_description_length": 120,
                "h1_count": 1,
                "og_image": "https://golden.example/og.png",
                "og_image_issues": [],
                "quick_link_and_media_signals": {"img_count": 2, "img_missing_alt": 0, "empty_href_links": 0, "hash_only_links": 0},
                "analytics_and_consent_signals": {"ga4": ["G-123456"]},
            },
        }
        sc = sa.compute_scorecard(sa.seed_checks_from_preflight(pf), domain="golden.example")
        golden_path = ROOT / "tests" / "fixtures" / "scorecard_golden.json"
        golden = json.loads(golden_path.read_text(encoding="utf-8"))
        self.assertEqual(sc["rubric_version"], golden["rubric_version"])
        self.assertEqual(sc["overall_score"], golden["overall_score"])
        self.assertEqual(sc["coverage"], golden["coverage"])
        self.assertEqual(sc["pillars"], golden["pillars"])

        sc_warn = sa.compute_scorecard(sa.seed_checks_from_preflight(pf), domain="golden.example", previous={"overall_score": 80, "rubric_version": "0.9.0"})
        self.assertTrue(any("mismatch" in w.lower() for w in sc_warn["warnings"]))

    def test_psi_unconfigured_and_gsc_import(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            r = psi.fetch_psi("https://example.com")
        self.assertEqual(r["status"], "unconfigured")

        csv_txt = "Top queries,Clicks,Impressions,CTR,Position\nbrand widget,50,100,50%,1.1\nbuy blue widget,1,400,0.25%,9.5\nwidget comparison,2,500,0.4%,3.2\n"
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "Queries.csv"
            p.write_text(csv_txt, encoding="utf-8")
            out = gi.analyze_gsc_csv(p, brand_term="brand")
        self.assertEqual(out["export_type"], "queries")
        self.assertEqual(out["striking_distance_pos_8_20"][0]["item"], "buy blue widget")
        self.assertTrue(all("brand" not in x["item"] for x in out["top_non_branded"]))


if __name__ == "__main__":
    unittest.main()
