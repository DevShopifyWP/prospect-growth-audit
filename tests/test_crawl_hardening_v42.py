import http.server
import os
import socketserver
import sys
import threading
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import crawl_site as cs  # noqa: E402
import preflight_check as pc  # noqa: E402


class _RobotsStateHandler(http.server.BaseHTTPRequestHandler):
    mode = "503"
    paths_hit: list[str] = []

    def log_message(self, format, *args):
        return

    def do_GET(self):
        self.__class__.paths_hit.append(self.path)
        if self.path == "/robots.txt":
            if self.mode == "503":
                self.send_response(503)
                self.end_headers()
                return
            if self.mode == "404":
                self.send_response(404)
                self.end_headers()
                return
            if self.mode == "drop":
                self.connection.close()
                return
        if self.path == "/":
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.end_headers()
            self.wfile.write(b"<html><head><title>Home</title></head><body><h1>Home</h1></body></html>")
            return
        self.send_response(404)
        self.end_headers()


class TestRobotsFailClosedT1(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.httpd = socketserver.TCPServer(("127.0.0.1", 0), _RobotsStateHandler)
        cls.port = cls.httpd.server_address[1]
        cls.thread = threading.Thread(target=cls.httpd.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()
        cls.httpd.server_close()

    def _run_crawl(self, mode: str, respect_robots: bool = True):
        _RobotsStateHandler.mode = mode
        _RobotsStateHandler.paths_hit = []
        env_clean = {k: v for k, v in os.environ.items() if k.lower() not in ("http_proxy", "https_proxy", "all_proxy")}
        env_clean["NO_PROXY"] = "127.0.0.1,localhost"
        with (
            mock.patch.dict(os.environ, env_clean, clear=True),
            mock.patch.object(pc, "resolve_and_validate_host", return_value=(True, ["127.0.0.1"], None, self.port)),
            mock.patch("time.sleep"),
        ):
            return cs.crawl_site(
                f"http://127.0.0.1:{self.port}/",
                max_pages=10,
                workers=1,
                delay=0.0,
                respect_sitemap=False,
                respect_robots=respect_robots,
            )

    def test_503_robots_stops_crawl(self):
        rep = self._run_crawl("503")
        self.assertEqual(rep["summary"]["pages_crawled"], 0)
        self.assertEqual(rep["summary"]["stop_reason"], "robots_unreachable")
        self.assertEqual(rep["summary"]["robots_status"], 503)
        self.assertEqual(_RobotsStateHandler.paths_hit, ["/robots.txt"])
        self.assertIn("robots_unreachable", cs.render_markdown(rep))

    def test_404_robots_allows_crawl(self):
        rep = self._run_crawl("404")
        self.assertEqual(rep["summary"]["pages_crawled"], 1)
        self.assertEqual(rep["summary"]["stop_reason"], "completed")
        self.assertEqual(rep["summary"]["robots_status"], 404)

    def test_unreachable_network_error_stops_crawl(self):
        rep = self._run_crawl("drop")
        self.assertEqual(rep["summary"]["pages_crawled"], 0)
        self.assertEqual(rep["summary"]["stop_reason"], "robots_unreachable")
        self.assertIsNone(rep["summary"]["robots_status"])
        self.assertEqual(_RobotsStateHandler.paths_hit, ["/robots.txt"])

    def test_respect_robots_false_overrides_503(self):
        rep = self._run_crawl("503", respect_robots=False)
        self.assertEqual(rep["summary"]["pages_crawled"], 1)
        self.assertEqual(rep["summary"]["stop_reason"], "completed")


class _QueryTrapHandler(http.server.BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        return

    def do_GET(self):
        if self.path == "/robots.txt":
            self.send_response(404)
            self.end_headers()
            return
        if self.path == "/":
            links = "".join(f'<a href="/list?page={i}">{i}</a>' for i in range(1, 51))
            html = f"<html><head><title>Trap</title></head><body>{links}</body></html>".encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.end_headers()
            self.wfile.write(html)
            return
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.end_headers()
        self.wfile.write(b"<html><head><title>List</title></head><body><h1>List</h1></body></html>")


class TestCanonicalizationAndQueryCapT2(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.httpd = socketserver.TCPServer(("127.0.0.1", 0), _QueryTrapHandler)
        cls.port = cls.httpd.server_address[1]
        cls.thread = threading.Thread(target=cls.httpd.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()
        cls.httpd.server_close()

    def test_canonicalize_variants_merge_and_preserve_real_dupes(self):
        base = cs.canonicalize_crawl_url("https://a.com/p")
        for v in (
            "https://a.com:443/p",
            "https://A.com/p?utm_source=x",
            "https://a.com/p?gclid=1",
            "https://a.com/p#frag",
            "https://user:pass@a.com./p?fbclid=z&srsltid=9",
        ):
            with self.subTest(url=v):
                self.assertEqual(cs.canonicalize_crawl_url(v), base)

        self.assertEqual(
            cs.canonicalize_crawl_url("https://a.com/p?b=2&a=1"),
            cs.canonicalize_crawl_url("https://a.com/p?a=1&b=2"),
        )
        self.assertEqual(
            cs.canonicalize_crawl_url("https://a.com/%7Euser"),
            cs.canonicalize_crawl_url("https://a.com/~user"),
        )
        self.assertNotEqual(
            cs.canonicalize_crawl_url("https://a.com/p"),
            cs.canonicalize_crawl_url("https://a.com/p/"),
        )
        self.assertNotEqual(
            cs.canonicalize_crawl_url("http://a.com/p"),
            cs.canonicalize_crawl_url("https://a.com/p"),
        )

    def test_unsafe_query_hints_extended(self):
        for q in ("sort_by=price", "filter.v.price=10", "variant=123", "sessionid=x", "phpsessid=y", "sid=z"):
            with self.subTest(query=q):
                self.assertFalse(cs.should_crawl(f"https://example.com/col?{q}", "example.com"))

    def test_query_variant_cap_limits_to_3(self):
        env_clean = {k: v for k, v in os.environ.items() if k.lower() not in ("http_proxy", "https_proxy", "all_proxy")}
        env_clean["NO_PROXY"] = "127.0.0.1,localhost"
        with (
            mock.patch.dict(os.environ, env_clean, clear=True),
            mock.patch.object(pc, "resolve_and_validate_host", return_value=(True, ["127.0.0.1"], None, self.port)),
            mock.patch("time.sleep"),
        ):
            rep = cs.crawl_site(
                f"http://127.0.0.1:{self.port}/",
                max_pages=100,
                workers=2,
                delay=0.0,
                respect_sitemap=False,
            )
        # homepage + 3 allowed ?page= variants = 4 crawled, 47 skipped
        self.assertEqual(rep["summary"]["pages_crawled"], 4)
        self.assertEqual(rep["summary"]["skipped_query_variants"], 47)
        self.assertIn("skipped query variants: `47`", cs.render_markdown(rep))


class TestSitemapTruncationT3(unittest.TestCase):
    def test_1200_urls_truncated_at_1000_and_badge_rendered(self):
        import render_html_report as rhr

        urls = [f"https://example.com/p-{i}" for i in range(1200)]
        xml_body = (
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
            + "".join(f"<url><loc>{u}</loc></url>" for u in urls)
            + "</urlset>"
        )

        def fake_fetch_text(url, max_bytes=250_000, user_agent=None):
            if url.endswith("/robots.txt"):
                return {"status": 404, "content": ""}
            if url.endswith("/sitemap_index.xml"):
                return {"status": 200, "content": xml_body}
            return {"status": 404, "content": ""}

        with (
            mock.patch.object(pc, "fetch_text", side_effect=fake_fetch_text),
            mock.patch.object(
                cs,
                "fetch_page_single",
                return_value={"status": 200, "final_url": "https://example.com/", "html": "<title>OK</title><h1>OK</h1>"},
            ),
            mock.patch("time.sleep"),
        ):
            rep = cs.crawl_site("https://example.com/", max_pages=1, workers=1, delay=0.0, max_sitemap_urls=1000)

        s = rep["summary"]
        self.assertTrue(s["sitemap_truncated"])
        self.assertEqual(s["sitemap_urls_discovered"], 1000)
        self.assertIn("1000+", s["coverage_disclosure"])
        self.assertIn("truncated at the limit", s["coverage_disclosure"])
        html_out = rhr.render_html_report("Audit", None, [], crawl_summary=rep)
        self.assertIn("truncated", html_out)
        self.assertIn("warn-badge", html_out)

    def test_30_declared_children_with_max_25_reports_25_of_30(self):
        index_xml = (
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
            + "".join(f"<sitemap><loc>https://example.com/sm-{i}.xml</loc></sitemap>" for i in range(30))
            + "</sitemapindex>"
        )
        child_xml = (
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
            '<url><loc>https://example.com/item</loc></url>'
            "</urlset>"
        )

        def fake_fetch_text(url, max_bytes=250_000, user_agent=None):
            if url.endswith("/robots.txt"):
                return {"status": 404, "content": ""}
            if url.endswith("/sitemap_index.xml"):
                return {"status": 200, "content": index_xml}
            if "/sm-" in url:
                return {"status": 200, "content": child_xml}
            return {"status": 404, "content": ""}

        with (
            mock.patch.object(pc, "fetch_text", side_effect=fake_fetch_text),
            mock.patch.object(
                cs,
                "fetch_page_single",
                return_value={"status": 200, "final_url": "https://example.com/", "html": "<title>OK</title><h1>OK</h1>"},
            ),
            mock.patch("time.sleep"),
        ):
            rep = cs.crawl_site("https://example.com/", max_pages=1, workers=1, delay=0.0)

        s = rep["summary"]
        self.assertEqual(s["sitemap_child_sitemaps_declared"], 30)
        self.assertEqual(s["sitemap_child_sitemaps_read"], 25)
        self.assertIn("25 of 30 child sitemaps read", s["coverage_disclosure"])


class TestRetryAfterAndCrawlDelayT4(unittest.TestCase):
    def test_parse_retry_after_http_date_and_edge_cases(self):
        import datetime
        import email.utils

        now = datetime.datetime(2026, 12, 20, 12, 0, 0, tzinfo=datetime.timezone.utc)
        future_hdr = email.utils.format_datetime(now + datetime.timedelta(seconds=5), usegmt=True)
        past_hdr = email.utils.format_datetime(now - datetime.timedelta(seconds=10), usegmt=True)
        far_future_hdr = email.utils.format_datetime(now + datetime.timedelta(seconds=120), usegmt=True)

        self.assertAlmostEqual(cs._parse_retry_after(future_hdr, now=now), 5.0, places=3)
        self.assertEqual(cs._parse_retry_after(past_hdr, now=now), 0.0)
        self.assertEqual(cs._parse_retry_after(far_future_hdr, now=now), 30.0)
        self.assertIsNone(cs._parse_retry_after("nan", now=now))
        self.assertIsNone(cs._parse_retry_after("inf", now=now))
        self.assertIsNone(cs._parse_retry_after("-inf", now=now))
        self.assertIsNone(cs._parse_retry_after("garbage", now=now))
        self.assertEqual(cs._parse_retry_after("7", now=now), 7.0)
        self.assertEqual(cs._parse_retry_after("999", now=now), 30.0)
        self.assertEqual(cs._parse_retry_after("-3", now=now), 0.0)

    def test_crawl_delay_99999_capped_and_visible_in_summary(self):
        def fake_fetch_text(url, max_bytes=250_000, user_agent=None):
            if url.endswith("/robots.txt"):
                return {"status": 200, "content": "User-agent: *\nCrawl-delay: 99999\nAllow: /\n"}
            return {"status": 404, "content": ""}

        with (
            mock.patch.object(pc, "fetch_text", side_effect=fake_fetch_text),
            mock.patch.object(
                cs,
                "fetch_page_single",
                return_value={"status": 200, "final_url": "https://example.com/", "html": "<title>OK</title><h1>OK</h1>"},
            ),
            mock.patch("time.sleep"),
        ):
            rep = cs.crawl_site("https://example.com/", max_pages=1, workers=1, delay=0.15, respect_sitemap=False)

        s = rep["summary"]
        self.assertTrue(s["crawl_delay_capped"])
        self.assertEqual(s["robots_crawl_delay_requested"], 99999.0)
        self.assertEqual(s["effective_delay_sec"], 10.0)
        md = cs.render_markdown(rep)
        self.assertIn("capped from", md)
        self.assertIn("99999.0", md)

    def test_negative_crawl_delay_parsed_as_absent(self):
        parsed = pc.parse_robots("User-agent: *\nCrawl-delay: -5\nAllow: /\n")
        self.assertIsNone(parsed["crawl_delay"])


class TestRollingExecutorPolitenessT9(unittest.TestCase):
    def test_6_requests_across_3_workers_spaced_at_least_half_second(self):
        start_times: list[float] = []
        rec_lock = threading.Lock()
        tl = threading.local()
        base_now = 100.0

        def fake_monotonic() -> float:
            return base_now

        def fake_sleep(secs: float) -> None:
            tl.slept = getattr(tl, "slept", 0.0) + secs

        def fake_fetch_text(url, max_bytes=250_000, user_agent=None):
            return {"status": 404, "content": ""}

        def fake_fetch_page(url, timeout=10, max_bytes=250_000, user_agent=None, max_retries=2):
            scheduled = base_now + getattr(tl, "slept", 0.0)
            tl.slept = 0.0
            with rec_lock:
                start_times.append(scheduled)
            return {"status": 200, "final_url": url, "html": "<title>OK</title><h1>OK</h1>"}

        seeds = [f"https://example.com/p{i}" for i in range(1, 6)]
        with (
            mock.patch("time.monotonic", side_effect=fake_monotonic),
            mock.patch("time.sleep", side_effect=fake_sleep),
            mock.patch.object(pc, "fetch_text", side_effect=fake_fetch_text),
            mock.patch.object(cs, "fetch_page_single", side_effect=fake_fetch_page),
        ):
            rep = cs.crawl_site(
                "https://example.com/",
                max_pages=6,
                workers=3,
                delay=0.5,
                seed_urls=seeds,
                respect_sitemap=False,
            )

        self.assertEqual(rep["summary"]["pages_crawled"], 6)
        self.assertEqual(len(start_times), 6)
        ordered = sorted(start_times)
        for prev, curr in zip(ordered, ordered[1:]):
            self.assertGreaterEqual(round(curr - prev, 6), 0.5)


class TestCrawlCliUserAgentT10(unittest.TestCase):
    def test_user_agent_and_browser_ua_mutually_exclusive(self):
        import subprocess

        proc = subprocess.run(
            [sys.executable, str(ROOT / "scripts" / "crawl_site.py"), "https://example.com/", "--user-agent", "CustomBot/1.0", "--browser-ua"],
            capture_output=True,
            text=True,
        )
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("not allowed with argument", proc.stderr)


if __name__ == "__main__":
    unittest.main()
