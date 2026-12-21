import http.server
import json
import os
import socketserver
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"
sys.path.insert(0, str(SCRIPTS))

import crawl_site as cs  # noqa: E402
import preflight_check as pc  # noqa: E402
import render_html_report as rh  # noqa: E402
import schema_audit as sa  # noqa: E402


class _MockSiteHandler(http.server.BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        return

    def do_GET(self):
        port = self.server.server_address[1]
        base = f"http://127.0.0.1:{port}"
        pages = {
            "/": (
                200,
                f"<html><head><title>Home Page</title><meta name='description' content='Welcome home.'></head>"
                f"<body><h1>Home</h1><p>{'word ' * 210}</p>"
                f"<a href='/dup1'>Dup1</a><a href='/dup2'>Dup2</a>"
                f"<a href='/broken'>Broken</a><a href='/old'>Old</a><a href='/bad-schema'>Bad</a><a href='/d1'>D1</a></body></html>",
            ),
            "/dup1": (200, "<html><head><title>Same Title</title></head><body><h1>One</h1><p>Short.</p></body></html>"),
            "/dup2": (200, "<html><head><title>Same Title</title></head><body><h1>Two</h1><p>Short.</p></body></html>"),
            "/bad-schema": (
                200,
                '<html><head><title>Bad Schema</title>'
                '<script type="application/ld+json">{broken</script>'
                '<script type="application/ld+json">{"@context":"https://schema.org","@type":"Organization","url":"https://staging.ex.com/"}</script>'
                '</head><body><h1>Bad</h1></body></html>',
            ),
            "/orphan": (200, "<html><head><title>Orphan</title></head><body><h1>Orphan</h1></body></html>"),
            "/d1": (200, "<html><head><title>D1</title></head><body><a href='/d2'>D2</a></body></html>"),
            "/d2": (200, "<html><head><title>D2</title></head><body><a href='/d3'>D3</a></body></html>"),
            "/d3": (200, "<html><head><title>D3</title></head><body><a href='/d4'>D4</a></body></html>"),
            "/d4": (200, "<html><head><title>D4</title></head><body><h1>Deep</h1></body></html>"),
        }
        if self.path == "/old":
            self.send_response(301)
            self.send_header("Location", "/dup1")
            self.end_headers()
            return
        if self.path == "/sitemap.xml":
            xml = f"<urlset><url><loc>{base}/orphan</loc></url></urlset>".encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/xml")
            self.end_headers()
            self.wfile.write(xml)
            return
        if self.path in pages:
            code, html = pages[self.path]
            self.send_response(code)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write(html.encode())
            return
        self.send_response(404)
        self.end_headers()


class TestCrawlSite(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.httpd = socketserver.TCPServer(("127.0.0.1", 0), _MockSiteHandler)
        cls.port = cls.httpd.server_address[1]
        cls.thread = threading.Thread(target=cls.httpd.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()
        cls.httpd.server_close()

    def test_full_site_crawl_detects_all_core_issues(self):
        env_clean = {k: v for k, v in os.environ.items() if k.lower() not in ("http_proxy", "https_proxy", "all_proxy")}
        env_clean["NO_PROXY"] = "127.0.0.1,localhost"
        with mock.patch.dict(os.environ, env_clean, clear=True), mock.patch.object(pc, "resolve_and_validate_host", return_value=(True, "127.0.0.1", None, self.port)):
            report = cs.crawl_site(f"http://127.0.0.1:{self.port}/", max_pages=30, workers=2, delay=0.0)
        ic = report["summary"]["issue_counts"]
        self.assertGreaterEqual(ic["error_pages_4xx_5xx"], 1)
        self.assertGreaterEqual(ic["broken_internal_links"], 1)
        self.assertGreaterEqual(ic["redirecting_internal_links"], 1)
        self.assertGreaterEqual(ic["duplicate_titles"], 1)
        self.assertGreaterEqual(ic["missing_meta_descriptions"], 1)
        self.assertGreaterEqual(ic["thin_pages_under_200_words"], 1)
        self.assertGreaterEqual(ic["orphan_sitemap_urls"], 1)
        self.assertGreaterEqual(ic["invalid_json_ld_pages"], 1)
        self.assertGreaterEqual(ic["staging_schema_pages"], 1)
        self.assertGreaterEqual(ic["deep_pages_over_3_clicks"], 1)
        md = cs.render_markdown(report)
        self.assertIn("Full-Site Crawl Summary", md)


class TestSchemaAudit(unittest.TestCase):
    def test_flags_howto_faq_missing_fields_and_leaks(self):
        blocks = [
            json.dumps({"@context": "https://schema.org", "@type": "HowTo", "name": "Step"}),
            json.dumps({"@context": "https://schema.org", "@type": "FAQPage", "mainEntity": []}),
            json.dumps({"@context": "https://schema.org", "@type": "Product", "name": "Bike", "aggregateRating": {"ratingValue": "5"}, "url": "http://staging.ex.com/p"}),
            json.dumps({"@context": "https://schema.org", "@type": "Product", "name": "Bare Bike"}),
            "{invalid json",
        ]
        res = sa.audit_jsonld_blocks(blocks)
        self.assertEqual(res["invalid_syntax_blocks"], 1)
        msgs = " ".join(f["message"] for f in res["findings"])
        self.assertIn("September 2023", msgs)
        self.assertIn("August 2023", msgs)
        self.assertIn("requires at least one of", msgs)
        self.assertIn("Staging/local domain leak", msgs)
        self.assertIn("aggregateRating", msgs)

    def test_generate_verified_starter_omits_unverified(self):
        gen = sa.generate_verified_starter({
            "name": "Acme Bikes",
            "url": "https://acmebikes.test/",
            "product_name": "City Bike",
            "price": "999.00",
            "currency": "USD",
            "return_days": 30,
            "country": "US",
            "breadcrumbs": [{"name": "Home", "url": "https://acmebikes.test/"}],
        })
        types = {n["@type"] for n in gen["@graph"]}
        self.assertEqual(types, {"Organization", "Product", "BreadcrumbList"})
        serialized = json.dumps(gen)
        self.assertNotIn("aggregateRating", serialized)
        self.assertNotIn("sku", serialized)


class TestHTMLReportAndV31Modes(unittest.TestCase):
    def test_html_report_escapes_xss_and_renders_sections(self):
        html_out = rh.render_html_report(
            "Audit <script>alert(1)</script>",
            {"overall_score": 82, "grade": "B", "coverage": "20/24 measured", "rubric_disclaimer": "Rubric only.", "pillars": {"a": {"label": "Tech", "score": 82, "grade": "B", "measured_checks": 5, "total_checks": 6, "weight_pct": 20}}},
            [("Full Audit", "## Heading\n\nText with <img src=x onerror=alert(1)> and **bold**.")],
            {"summary": {"pages_crawled": 12, "sitemap_urls_discovered": 15, "issue_counts": {"broken_internal_links": 2}}},
        )
        self.assertNotIn("<script>alert(1)</script>", html_out)
        self.assertNotIn("<img src=x onerror=alert(1)>", html_out)
        self.assertIn("Print / Save PDF", html_out)
        self.assertIn("Full-Site Crawl Snapshot", html_out)
        self.assertNotIn("Search Console opportunities", html_out)

    def test_html_report_escapes_gsc_xss_payloads(self):
        payload = '<script>alert("x")</script> \'quoted\' | pipe'
        gsc = {
            "warnings": ['warn <img src=x onerror="bad()">'],
            "striking_distance_pos_8_20": [
                {"item": payload, "impressions": 400, "clicks": 12, "ctr_pct": 3.0, "position": 11.2}
            ],
            "low_ctr_opportunities": [
                {"item": payload, "impressions": 900, "clicks": 9, "ctr_pct": 1.0, "position": 4.0, "bucket_median_ctr_pct": 5.0}
            ],
        }
        html_out = rh.render_html_report("GSC", None, [], gsc_insights=gsc)
        self.assertIn("Search Console opportunities", html_out)
        self.assertNotIn('<script>alert("x")</script>', html_out)
        self.assertNotIn('<img src=x onerror="bad()">', html_out)
        self.assertIn("&lt;script&gt;alert(&quot;x&quot;)&lt;/script&gt;", html_out)
        self.assertIn("&#x27;quoted&#x27; | pipe", html_out)

    def test_bingbot_parsed_in_robots(self):
        res = pc.parse_robots("User-agent: Bingbot\nDisallow: /\nUser-agent: *\nAllow: /\n")
        self.assertEqual(res["ai_crawler_policy"]["bing_copilot_search"]["Bingbot"], "disallowed_root")

    def test_full_and_page_validator_modes(self):
        full_audit = "\n".join([
            "## 1. Executive Summary",
            "## 2. Business & Buyer Context",
            "## 3. Search Visibility",
            "## 4. Competitor Comparison",
            "## 5. Technical SEO",
            "## 6. On-Page SEO",
            "## 7. UI/UX, Accessibility & CRO",
            "## 9. Search Evolution Readiness",
            "## 10. Prioritized 90-Day Roadmap",
            "All clear.",
        ])
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            (d / "client-audit.md").write_text(full_audit, encoding="utf-8")
            (d / "site-crawl.json").write_text(json.dumps({"summary": {"pages_crawled": 5}}), encoding="utf-8")
            (d / "scorecard.json").write_text(json.dumps({"overall_score": 80, "coverage": "10/12", "rubric_disclaimer": "Note"}), encoding="utf-8")
            (d / "schema-report.json").write_text(json.dumps({"blocks_analyzed": 1, "counts": {"ERROR": 0, "WARNING": 0, "INFO": 0}}), encoding="utf-8")
            (d / "audit-report.html").write_text("<html><body><h1>Clean Report</h1></body></html>", encoding="utf-8")
            (d / "page-audit.md").write_text("# Single Page Audit\nClean findings.\n", encoding="utf-8")
            for mode in ("full", "page"):
                r = subprocess.run([sys.executable, str(SCRIPTS / "validate_deliverables.py"), "--dir", str(d), "--mode", mode], capture_output=True, text=True)
                self.assertEqual(r.returncode, 0, r.stdout + r.stderr)


if __name__ == "__main__":
    unittest.main()
