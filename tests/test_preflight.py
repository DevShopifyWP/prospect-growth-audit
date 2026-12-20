import http.server
import os
import socketserver
import sys
import threading
import unittest
from pathlib import Path
from unittest import mock

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"
sys.path.insert(0, str(SCRIPTS))

import preflight_check as pc  # noqa: E402


class TestSSRFAndURLSafety(unittest.TestCase):
    def test_blocks_unsafe_schemes_and_private_ips(self):
        bad_urls = [
            "file:///etc/passwd",
            "ftp://example.com/",
            "http://127.0.0.1/",
            "http://127.0.0.1:8080/admin",
            "http://169.254.169.254/latest/meta-data/",
            "http://10.0.0.1/",
            "http://192.168.1.5/",
            "http://172.16.0.1/",
            "http://localhost/",
            "http://localhost.localdomain/",
            "http://printer.local/",
            "http://[::1]/",
        ]
        for url in bad_urls:
            safe, reason = pc.is_safe_public_url(url)
            self.assertFalse(safe, f"Expected blocked URL: {url}")
            self.assertIsNotNone(reason)

    def test_blocks_trace_redirects_on_loopback(self):
        res = pc.trace_redirects("http://127.0.0.1/")
        self.assertIsNone(res["final_status"])
        self.assertIn("Blocked unsafe URL", res.get("error", ""))

    def test_normalize_and_variants(self):
        self.assertEqual(pc.normalize_url("example.com"), "https://example.com")
        variants = pc.build_host_variants("www.example.com")
        self.assertEqual(
            variants,
            [
                "https://example.com/",
                "https://www.example.com/",
                "http://example.com/",
                "http://www.example.com/",
            ],
        )


class TestRobotsAndSitemapParsers(unittest.TestCase):
    def test_parse_robots_separates_training_and_search(self):
        txt = (
            "User-agent: GPTBot\nDisallow: /\n\n"
            "User-agent: OAI-SearchBot\nAllow: /\n\n"
            "User-agent: ClaudeBot\nDisallow: /\n\n"
            "User-agent: Claude-SearchBot\nAllow: /\n\n"
            "User-agent: Google-Extended\nDisallow: /\n\n"
            "User-agent: Applebot\nAllow: /\n\n"
            "User-agent: Applebot-Extended\nDisallow: /\n\n"
            "User-agent: *\nDisallow: /wp-admin/\nDisallow:\n"
            "Sitemap: https://ex.com/sitemap_index.xml\n"
        )
        res = pc.parse_robots(txt)
        ai = res["ai_crawler_policy"]
        self.assertEqual(ai["google_search"]["Googlebot"], "inherits_wildcard")
        self.assertEqual(ai["google_training_token"]["Google-Extended"], "disallowed_root")
        self.assertEqual(ai["apple_search"]["Applebot"], "allowed_root")
        self.assertEqual(ai["apple_training_token"]["Applebot-Extended"], "disallowed_root")
        self.assertEqual(ai["ai_training"]["GPTBot"], "disallowed_root")
        self.assertEqual(ai["ai_training"]["ClaudeBot"], "disallowed_root")
        self.assertEqual(ai["ai_search_and_user"]["OAI-SearchBot"], "allowed_root")
        self.assertEqual(ai["ai_search_and_user"]["Claude-SearchBot"], "allowed_root")
        self.assertEqual(res["sitemaps_declared"], ["https://ex.com/sitemap_index.xml"])
        self.assertEqual(res["empty_disallow_count"], 1)

    def test_flag_suspicious_urls(self):
        urls = [
            "https://ex.com/elementor-183/",
            "https://ex.com/hello-world/",
            "https://ex.com/product/test/",
            "https://ex.com/author/admin/",
            "https://ex.com/category/uncategorized/",
            "https://ex.com/home-video-mobile",
            "https://ex.com/blog/blog-post-title-two-abc",
            "https://ex.com/clean-service-page/",
        ]
        flagged = pc.flag_suspicious_urls(urls)
        self.assertIn("raw_elementor_slug", flagged)
        self.assertIn("default_wp_post", flagged)
        self.assertIn("test_page_or_product", flagged)
        self.assertIn("author_archive", flagged)
        self.assertIn("uncategorized_taxonomy", flagged)
        self.assertIn("duplicate_home_variant", flagged)
        self.assertIn("demo_blog_slug", flagged)
        for bucket in flagged.values():
            self.assertNotIn("https://ex.com/clean-service-page/", bucket)


class TestHomepageQuickScan(unittest.TestCase):
    def test_extracts_metadata_schema_hreflang_and_leaks(self):
        html = (
            '<html lang="en"><head>'
            '<title>Example Bikes</title>'
            '<meta name="description" content="Durable bikes built for commuters.">'
            '<meta name="viewport" content="width=device-width, initial-scale=1">'
            '<link rel="canonical" href="https://ex.com/">'
            '<link rel="alternate" hreflang="en-us" href="https://ex.com/">'
            '<link rel="alternate" hreflang="x-default" href="https://ex.com/">'
            '<meta property="og:image" content="http://tok.mybluehost.me/img.png">'
            '<script type="application/ld+json">{"@context":"https://schema.org","@type":"MerchantReturnPolicy","url":"https://staging.ex.com/"}</script>'
            '</head><body>'
            '<h1>Ride Better</h1>'
            '<a href="">Blank</a><a href="#">Dead</a><a href="tel:5551234">Call</a><a href="mailto:hi@ex.test">Email</a>'
            '<img src="/a.png" alt="Logo"><img src="/b.png">'
            '<script>gtag("consent","default",{});</script>'
            '<script>const id="G-ABC12345";</script>'
            '</body></html>'
        )
        res = pc.inspect_homepage_html(html)
        self.assertEqual(res["title"], "Example Bikes")
        self.assertEqual(res["h1_count"], 1)
        self.assertEqual(res["hreflang_count"], 2)
        self.assertIn("insecure_http_og_image", res["og_image_issues"])
        self.assertTrue(any("staging_domain_in_og_image" in x for x in res["og_image_issues"]))
        self.assertEqual(res["raw_html_schema_types"], ["MerchantReturnPolicy"])
        self.assertTrue(res["has_merchant_policy_schema_in_raw_html"])
        self.assertIn("js_injected_schema_warning", res)
        self.assertIn("staging.", res["schema_staging_hints"])
        self.assertEqual(res["quick_link_and_media_signals"]["empty_href_links"], 1)
        self.assertEqual(res["quick_link_and_media_signals"]["hash_only_links"], 1)
        self.assertEqual(res["quick_link_and_media_signals"]["tel_links"], 1)
        self.assertEqual(res["quick_link_and_media_signals"]["mailto_links"], 1)
        self.assertEqual(res["quick_link_and_media_signals"]["img_missing_alt"], 1)
        self.assertIn("consent_mode", res["analytics_and_consent_signals"])
        self.assertIn("ga4", res["analytics_and_consent_signals"])
        self.assertEqual(len(res["baseline_fingerprint_sha256"]), 16)


class _MockHandler(http.server.BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        return

    def do_GET(self):
        if self.path == "/old":
            self.send_response(301)
            self.send_header("Location", "/final")
            self.end_headers()
        elif self.path == "/final":
            body = b"<html><head><title>Final Page</title></head><body><h1>Done</h1></body></html>"
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Cache-Control", "public, max-age=600")
            self.send_header("Strict-Transport-Security", "max-age=31536000")
            self.end_headers()
            self.wfile.write(body)
        elif self.path == "/sitemap_index.xml":
            port = self.server.server_address[1]
            xml = (
                f'<?xml version="1.0"?><sitemapindex>'
                f'<sitemap><loc>http://127.0.0.1:{port}/child-sitemap.xml</loc></sitemap>'
                f'</sitemapindex>'
            ).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/xml")
            self.end_headers()
            self.wfile.write(xml)
        elif self.path == "/child-sitemap.xml":
            port = self.server.server_address[1]
            xml = (
                f'<?xml version="1.0"?><urlset>'
                f'<url><loc>http://127.0.0.1:{port}/final</loc><lastmod>2026-12-19</lastmod></url>'
                f'<url><loc>http://127.0.0.1:{port}/product/test/</loc><lastmod>2026-12-20</lastmod></url>'
                f'</urlset>'
            ).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/xml")
            self.end_headers()
            self.wfile.write(xml)
        else:
            self.send_response(404)
            self.end_headers()


class TestLocalMockHTTPIntegration(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.httpd = socketserver.TCPServer(("127.0.0.1", 0), _MockHandler)
        cls.port = cls.httpd.server_address[1]
        cls.thread = threading.Thread(target=cls.httpd.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()
        cls.httpd.server_close()

    def test_redirect_trace_and_sitemap_index_recursion(self):
        env_clean = {k: v for k, v in os.environ.items() if k.lower() not in ("http_proxy", "https_proxy", "all_proxy")}
        env_clean["NO_PROXY"] = "127.0.0.1,localhost"
        with mock.patch.dict(os.environ, env_clean, clear=True), mock.patch.object(pc, "resolve_and_validate_host", return_value=(True, "127.0.0.1", None, self.port)):
            tr = pc.trace_redirects(f"http://127.0.0.1:{self.port}/old", capture_body_bytes=4096)
            self.assertEqual(tr["final_status"], 200)
            self.assertEqual(tr["redirect_count"], 1)
            self.assertTrue(tr["final_url"].endswith("/final"))
            self.assertIn("Final Page", tr["body"])

            sm = pc.inspect_sitemaps(f"http://127.0.0.1:{self.port}/sitemap_index.xml")
            self.assertTrue(sm["is_index"])
            self.assertEqual(sm["total_urls_sampled"], 2)
            self.assertEqual(sm["latest_lastmod"], "2026-12-20")
            self.assertIn("test_page_or_product", sm["suspicious_url_flags"])


if __name__ == "__main__":
    unittest.main()
