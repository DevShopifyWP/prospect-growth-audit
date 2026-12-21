import http.server
import json
import os
import socketserver
import sys
import threading
import unittest
from pathlib import Path
from unittest import mock

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"
sys.path.insert(0, str(SCRIPTS))

import crawl_site as cs  # noqa: E402
import drift_monitor as dm  # noqa: E402
import preflight_check as pc  # noqa: E402
import render_html_report as rh  # noqa: E402
import schema_audit as sa  # noqa: E402
import score_audit as sc_mod  # noqa: E402


class TestRFC9309AndSitemapCollector(unittest.TestCase):
    def test_longest_match_and_tie_break_and_duplicate_groups(self):
        txt = (
            "User-agent: Googlebot\n"
            "Disallow: /\n"
            "Allow: /public/\n"
            "User-agent: Googlebot\n"
            "Disallow: /public/private/\n"
            "Allow: /public/private/ok$\n"
            "User-agent: *\n"
            "Disallow: /admin/\n"
            "Allow: /admin/\n"
        )
        parsed = pc.parse_robots(txt)
        g = parsed["groups"]
        self.assertFalse(pc.robots_match_allows(g, "Googlebot", "/"))
        self.assertTrue(pc.robots_match_allows(g, "Googlebot", "/public/page"))
        self.assertFalse(pc.robots_match_allows(g, "Googlebot", "/public/private/secret"))
        self.assertTrue(pc.robots_match_allows(g, "Googlebot", "/public/private/ok"))
        self.assertFalse(pc.robots_match_allows(g, "Googlebot", "/public/private/ok-extra"))
        # Equal-length Allow vs Disallow tie -> Allow wins
        self.assertTrue(pc.robots_match_allows(g, "OtherBot", "/admin/dashboard"))
        self.assertEqual(parsed["ai_crawler_policy"]["google_search"]["Googlebot"], "disallowed_root")


class _V32MockHandler(http.server.BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        return

    def do_GET(self):
        port = self.server.server_address[1]
        base = f"http://127.0.0.1:{port}"
        if self.path == "/robots.txt":
            body = f"User-agent: *\nDisallow: /secret/\nSitemap: {base}/custom-map.xml\n".encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/plain")
            self.end_headers()
            self.wfile.write(body)
            return
        if self.path == "/custom-map.xml":
            locs = [f"<url><loc>{base}/p{i}</loc></url>" for i in range(1, 21)]
            locs.append(f"<url><loc>{base}/secret/hidden</loc></url>")
            locs.append(f"<url><loc>{base}/missing-in-map</loc></url>")
            xml = ("<urlset>" + "".join(locs) + "</urlset>").encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/xml")
            self.end_headers()
            self.wfile.write(xml)
            return
        if self.path == "/":
            html = (
                f'<!doctype html><html lang="en"><head><title>Home</title>'
                f'<link rel="canonical" href="/">'
                f'<meta name="description" content="Home desc."></head>'
                f'<body><nav>{"navword " * 250}</nav><h1>Shared H1</h1><p>Only ten real words inside main body copy here.</p>'
                f'<footer>{"footword " * 100}</footer></body></html>'
            )
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.end_headers()
            self.wfile.write(html.encode())
            return
        if self.path.startswith("/p"):
            num = self.path[2:]
            # Relative canonical should match itself (NOT flagged as non_self_canonical!)
            html = (
                f'<!doctype html><html><head><title>Page {num}</title>'
                f'<link rel="canonical" href="/p{num}">'
                f'<meta name="description" content="Desc {num}."></head>'
                f'<body><h1>Shared H1</h1><p>Short body.</p></body></html>'
            )
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.end_headers()
            self.wfile.write(html.encode())
            return
        self.send_response(404)
        self.end_headers()


class TestCrawlSiteV32Fixes(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.httpd = socketserver.TCPServer(("127.0.0.1", 0), _V32MockHandler)
        cls.port = cls.httpd.server_address[1]
        cls.thread = threading.Thread(target=cls.httpd.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()
        cls.httpd.server_close()

    def test_uncapped_robots_sitemap_relative_canonical_boilerplate_and_robots_skip(self):
        env_clean = {k: v for k, v in os.environ.items() if k.lower() not in ("http_proxy", "https_proxy", "all_proxy")}
        env_clean["NO_PROXY"] = "127.0.0.1,localhost"
        with mock.patch.dict(os.environ, env_clean, clear=True), mock.patch.object(pc, "resolve_and_validate_host", return_value=(True, "127.0.0.1", None, self.port)):
            # Verify compact sample_urls stays <=15 while collect_sitemap_urls gets all 22
            full_sm = pc.collect_sitemap_urls(f"http://127.0.0.1:{self.port}/custom-map.xml")
            self.assertEqual(len(full_sm["all_urls"]), 22)
            compact_sm = pc.inspect_sitemaps(f"http://127.0.0.1:{self.port}/custom-map.xml")
            self.assertEqual(len(compact_sm["sample_urls"]), 15)
            self.assertEqual(compact_sm["total_urls_sampled"], 22)

            report = cs.crawl_site(f"http://127.0.0.1:{self.port}/", max_pages=50, workers=2, delay=0.0)

        ic = report["summary"]["issue_counts"]
        self.assertGreaterEqual(report["summary"]["sitemap_urls_discovered"], 22)
        self.assertEqual(report["summary"]["skipped_by_robots"], 1)
        self.assertEqual(ic["robots_blocked_sitemap_urls"], 1)
        self.assertEqual(ic["non_self_canonicals"], 0, report["issues"]["non_self_canonicals"])
        self.assertGreaterEqual(ic["sitemap_urls_non_200"], 1)
        self.assertGreaterEqual(ic["duplicate_h1"], 1)
        self.assertGreaterEqual(ic["missing_html_lang"], 1)
        # Homepage has 350 nav/footer words but only ~10 main words -> MUST be flagged as thin!
        thin_urls = {t["url"] for t in report["issues"]["thin_pages_under_200_words"]}
        self.assertIn(f"http://127.0.0.1:{self.port}/", thin_urls)


class TestScoreDriftSchemaAndHTMLV32(unittest.TestCase):
    def test_score_audit_wires_crawl_and_schema_report(self):
        pf = {"homepage_trace": {"final_status": 200}, "robots_txt": {"status": 200}}
        crawl = {
            "summary": {
                "pages_crawled": 20,
                "issue_counts": {
                    "error_pages_4xx_5xx": 3,
                    "broken_internal_links": 4,
                    "sitemap_urls_non_200": 2,
                    "orphan_sitemap_urls": 1,
                    "missing_titles": 5,
                    "duplicate_titles": 2,
                    "missing_meta_descriptions": 10,
                    "missing_h1": 1,
                    "thin_pages_under_200_words": 6,
                    "invalid_json_ld_pages": 1,
                },
            }
        }
        srep = {"blocks_analyzed": 2, "invalid_syntax_blocks": 0, "counts": {"ERROR": 1, "WARNING": 0, "INFO": 0}}
        checks = sc_mod.seed_checks_from_preflight(pf)
        checks = sc_mod.apply_crawl_checks(checks, crawl)
        checks = sc_mod.apply_schema_report_checks(checks, srep)
        sc = sc_mod.compute_scorecard(checks, domain="ex.test", inputs_used=["preflight", "crawl", "schema_report"])
        by_id = {c["id"]: c["status"] for c in sc["checks"]}
        self.assertEqual(by_id["crawl_broken_links"], "fail")
        self.assertEqual(by_id["crawl_short_pages_review"], "not_applicable")
        self.assertEqual(by_id["rendered_schema"], "fail")
        self.assertEqual(sc["inputs_used"], ["preflight", "crawl", "schema_report"])

    def test_drift_tracks_bingbot_applebot_and_crawl_counts_safely(self):
        pf = {
            "homepage_trace": {"final_status": 200},
            "robots_txt": {"status": 200, "ai_crawler_policy": {"bing_copilot_search": {"Bingbot": "inherits_wildcard"}, "apple_search": {"Applebot": "inherits_wildcard"}}},
            "sitemap_check": {"root_status": 200, "total_urls_sampled": 10},
        }
        # Legacy snapshot without crawl_counts -> no false crawl alarm
        prev_legacy = dm.extract_snapshot(pf)
        crawl_bad = {"summary": {"issue_counts": {"broken_internal_links": 5, "duplicate_titles": 3}}}
        pf_bad = {
            "homepage_trace": {"final_status": 200},
            "robots_txt": {"status": 200, "ai_crawler_policy": {"bing_copilot_search": {"Bingbot": "disallowed_root"}, "apple_search": {"Applebot": "disallowed_root"}}},
            "sitemap_check": {"root_status": 200, "total_urls_sampled": 10},
        }
        curr = dm.extract_snapshot(pf_bad, crawl=crawl_bad)
        events1 = dm.diff_snapshots(prev_legacy, curr)
        rules1 = {e["rule"] for e in events1}
        self.assertIn("ai_search_bot_blocked:Bingbot", rules1)
        self.assertIn("ai_search_bot_blocked:Applebot", rules1)
        self.assertFalse(any(r.startswith("crawl_") for r in rules1))

        # Comparing two snapshots WITH crawl_counts catches regressions & improvements
        prev_crawl = dm.extract_snapshot(pf, crawl={"summary": {"issue_counts": {"broken_internal_links": 0, "duplicate_titles": 5}}})
        events2 = dm.diff_snapshots(prev_crawl, curr)
        by_rule2 = {e["rule"]: e["severity"] for e in events2}
        self.assertEqual(by_rule2.get("crawl_regression:broken_internal_links"), "CRITICAL")
        self.assertEqual(by_rule2.get("crawl_improved:duplicate_titles"), "INFO")

    def test_schema_aggregate_offer_product_group_url_and_breadcrumbs(self):
        blocks = [
            json.dumps({
                "@context": "https://schema.org",
                "@type": "ProductGroup",
                "name": "Trail Bike",
                "hasVariant": [{"@type": "Product", "name": "Trail Bike M", "offers": {"@type": "AggregateOffer", "priceCurrency": "USD"}}],
            }),
            json.dumps({
                "@context": "https://schema.org",
                "@type": "Organization",
                "name": "Acme",
                "url": "acme.test",
                "sameAs": ["not-a-url"],
            }),
            json.dumps({
                "@context": "https://schema.org",
                "@type": "BreadcrumbList",
                "itemListElement": [{"@type": "ListItem", "position": 2, "name": "Shop"}],
            }),
        ]
        res = sa.audit_jsonld_blocks(blocks)
        msgs = " ".join(f["message"] for f in res["findings"])
        self.assertIn("lowPrice", msgs)
        self.assertIn("variesBy", msgs)
        self.assertIn("absolute HTTPS URL", msgs)
        self.assertIn("Invalid `sameAs` URL", msgs)
        self.assertIn("sequential `position`", msgs)

    def test_html_report_safe_links_and_schema_kit(self):
        out = rh.render_html_report(
            "Report",
            None,
            [("Audit", "See [Docs](https://developers.google.com/search) and [Bad](javascript:alert(1)).")],
            None,
            '{"@context":"https://schema.org","@type":"Organization","name":"Acme"}',
        )
        self.assertIn('href="https://developers.google.com/search"', out)
        self.assertIn('rel="noopener noreferrer"', out)
        self.assertNotIn("javascript:alert(1)", out)
        self.assertIn("Copy JSON-LD", out)
        self.assertIn("Schema.org JSON-LD fix kit", out)
        self.assertNotIn("schema-fixes.jsonld", out)


if __name__ == "__main__":
    unittest.main()
