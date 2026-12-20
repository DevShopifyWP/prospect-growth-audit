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


if __name__ == "__main__":
    unittest.main()
