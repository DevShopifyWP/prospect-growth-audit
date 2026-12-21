import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "scripts"
sys.path.insert(0, str(SCRIPTS))

import _rules  # noqa: E402
import crawl_site as cs  # noqa: E402
import drift_monitor as dm  # noqa: E402
import preflight_check as pc  # noqa: E402
import render_html_report as rh  # noqa: E402
import schema_audit as sa  # noqa: E402
import score_audit as sc  # noqa: E402
import validate_deliverables as vd  # noqa: E402


class TestScorerCalibrationV43(unittest.TestCase):
    def test_no_cache_warns_and_no_store_fails(self):
        pf_wp = {
            "homepage_trace": {"final_status": 200, "cache_and_server_headers": {"cache-control": "no-cache, must-revalidate, max-age=0"}},
            "robots_txt": {"status": 200},
            "sitemap_check": {"root_status": 200, "total_urls_sampled": 10},
        }
        checks = {c["id"]: c for c in sc.seed_checks_from_preflight(pf_wp)}
        self.assertEqual(checks["page_caching"]["status"], "warn")
        self.assertEqual(checks["page_caching"]["weight"], 1.0)

        pf_ns = {
            "homepage_trace": {"final_status": 200, "cache_and_server_headers": {"cache-control": "private, no-store"}},
        }
        checks_ns = {c["id"]: c for c in sc.seed_checks_from_preflight(pf_ns)}
        self.assertEqual(checks_ns["page_caching"]["status"], "fail")

    def test_pillar_evidence_share_marks_insufficient_and_provisional(self):
        pf = {
            "homepage_trace": {"final_status": 200, "cache_and_server_headers": {"cache-control": "no-store"}},
            "host_variant_matrix": [{"enforces_https": True, "redirect_count": 0}],
            "robots_txt": {"status": 200},
            "sitemap_check": {"root_status": 200, "total_urls_sampled": 5},
        }
        card = sc.compute_scorecard(sc.seed_checks_from_preflight(pf), domain="t.example")
        self.assertTrue(card["provisional"])
        self.assertEqual(card["pillars"]["performance_cwv"]["status"], "insufficient_evidence")
        self.assertIsNone(card["pillars"]["performance_cwv"]["score"])
        self.assertEqual(card["pillars"]["performance_cwv"]["grade"], "N/A")

    def test_top_fixes_impact_uses_renormalized_pillar_weight(self):
        # Single measured check per pillar so fixing a failed check in performance_cwv (15%) recovers exactly 15.0 pts
        checks = [
            sc.check("t1", "technical_crawl", "T1", "pass", 1.0),
            sc.check("p1", "performance_cwv", "P1", "fail", 2.0),
            sc.check("o1", "onpage_content", "O1", "pass", 1.0),
            sc.check("s1", "structured_data", "S1", "pass", 1.0),
            sc.check("a1", "ai_search_readiness", "A1", "pass", 1.0),
            sc.check("u1", "ux_accessibility_cro", "U1", "pass", 1.0),
        ]
        card = sc.compute_scorecard(checks, domain="impact.example")
        self.assertEqual(card["overall_score"], 85.0)
        self.assertEqual(card["top_fixes"][0]["id"], "p1")
        self.assertEqual(card["top_fixes"][0]["impact_points_est"], 15.0)

    def test_missing_robots_sitemap_are_unverified_and_404_robots_passes(self):
        checks_missing = {c["id"]: c for c in sc.seed_checks_from_preflight({"homepage_trace": {"final_status": 200}})}
        self.assertEqual(checks_missing["robots_accessible"]["status"], "unverified")
        self.assertEqual(checks_missing["sitemap_health"]["status"], "unverified")

        checks_404 = {c["id"]: c for c in sc.seed_checks_from_preflight({"homepage_trace": {"final_status": 200}, "robots_txt": {"status": 404}})}
        self.assertEqual(checks_404["robots_accessible"]["status"], "pass")


class TestDriftMonitorHardeningV43(unittest.TestCase):
    def _healthy_pf(self):
        return {
            "canonical_domain_key": "shop.example",
            "homepage_trace": {"final_status": 200, "final_url": "https://shop.example/", "cache_and_server_headers": {"cache-control": "public, max-age=300"}},
            "robots_txt": {"status": 200, "ai_crawler_policy": {"google_search": {"Googlebot": "allowed_root"}}},
            "sitemap_check": {"root_status": 200, "total_urls_sampled": 50},
            "homepage_html_quick_scan": {
                "title": "Shop",
                "canonical": "https://shop.example/",
                "h1_first": "Shop",
                "raw_html_schema_types": ["Organization", "Product"],
                "baseline_fingerprint_sha256": "abc123",
            },
        }

    def test_three_week_cli_replay_preserves_baseline_on_503(self):
        pf_ok = self._healthy_pf()
        pf_503 = {
            "canonical_domain_key": "shop.example",
            "homepage_trace": {"final_status": 503, "final_url": "https://shop.example/"},
            "robots_txt": {"status": 503},
            "sitemap_check": {"root_status": 503, "total_urls_sampled": 0},
            "homepage_html_quick_scan": {},
        }
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            store = d / "snapshots"
            p_ok = d / "ok.json"
            p_503 = d / "503.json"
            p_ok.write_text(json.dumps(pf_ok), encoding="utf-8")
            p_503.write_text(json.dumps(pf_503), encoding="utf-8")

            # Week 1: healthy baseline
            subprocess.run([sys.executable, str(SCRIPTS / "drift_monitor.py"), str(p_ok), "--store-dir", str(store), "--date", "2026-12-01", "--save"], check=True, capture_output=True)
            # Week 2: 503 degraded run
            r2 = subprocess.run([sys.executable, str(SCRIPTS / "drift_monitor.py"), str(p_503), "--store-dir", str(store), "--date", "2026-12-08", "--save"], check=True, capture_output=True, text=True)
            rep2 = json.loads(r2.stdout)
            self.assertEqual([e["rule"] for e in rep2["events"]], ["homepage_http_error"])
            latest = json.loads((store / "latest.json").read_text(encoding="utf-8"))
            self.assertEqual(latest["snapshot_date"], "2026-12-01")
            w2_saved = json.loads((store / "2026-12-08.json").read_text(encoding="utf-8"))
            self.assertTrue(w2_saved["degraded"])
            # Week 3: identical healthy site -> zero events
            r3 = subprocess.run([sys.executable, str(SCRIPTS / "drift_monitor.py"), str(p_ok), "--store-dir", str(store), "--date", "2026-12-15", "--save"], check=True, capture_output=True, text=True)
            rep3 = json.loads(r3.stdout)
            self.assertEqual(rep3["events"], [])
            self.assertEqual(rep3["previous_snapshot_date"], "2026-12-01")

    def test_canonical_change_warning_vs_removal_critical(self):
        ev_change = dm.diff_snapshots({"canonical": "https://a.example/"}, {"canonical": "https://a.example/new"})
        can_ev = [e for e in ev_change if e["rule"] == "canonical_changed"][0]
        self.assertEqual(can_ev["severity"], "WARNING")

        ev_remove = dm.diff_snapshots({"canonical": "https://a.example/"}, {"canonical": None})
        rem_ev = [e for e in ev_remove if e["rule"] == "canonical_changed"][0]
        self.assertEqual(rem_ev["severity"], "CRITICAL")

    def test_skipping_browser_checks_suppresses_phantom_score_delta(self):
        prev_sc = {
            "overall_score": 60.0,
            "rubric_version": "1.2.0",
            "measured_checks": 2,
            "checks": [
                {"id": "a", "pillar": "technical_crawl", "status": "pass", "weight": 1.0},
                {"id": "b", "pillar": "ux_accessibility_cro", "status": "fail", "weight": 2.0},
            ],
        }
        curr_sc = {
            "overall_score": 100.0,
            "rubric_version": "1.2.0",
            "measured_checks": 1,
            "checks": [
                {"id": "a", "pillar": "technical_crawl", "status": "pass", "weight": 1.0},
            ],
        }
        prev_snap = dm.extract_snapshot({"homepage_trace": {"final_status": 200}, "homepage_html_quick_scan": {"title": "X"}}, prev_sc)
        curr_snap = dm.extract_snapshot({"homepage_trace": {"final_status": 200}, "homepage_html_quick_scan": {"title": "X"}}, curr_sc)
        events = dm.diff_snapshots(prev_snap, curr_snap)
        rules = {e["rule"] for e in events}
        self.assertIn("coverage_changed", rules)
        self.assertNotIn("audit_score_improved", rules)


class TestGooglebotSampleAndSchemaV43(unittest.TestCase):
    def test_googlebot_section_block_detected_and_scored(self):
        robots = "User-agent: *\nDisallow: /products/\nDisallow: /collections/\n"
        parsed = pc.parse_robots(robots)
        self.assertFalse(pc.robots_match_allows(parsed["groups"], "Googlebot", "/products/widget"))

        pf = {
            "homepage_trace": {"final_status": 200},
            "robots_txt": {
                "status": 200,
                "ai_crawler_policy": {"google_search": {"Googlebot": "inherits_wildcard"}},
                "googlebot_sample_checked": 4,
                "googlebot_blocked_sample": ["https://shop.example/products/widget"],
            },
        }
        by_id = {c["id"]: c for c in sc.seed_checks_from_preflight(pf)}
        self.assertIn(by_id["googlebot_allowed"]["status"], ("warn", "fail"))

        ev = dm.diff_snapshots({"googlebot_blocked_sample_count": 0}, {"googlebot_blocked_sample_count": 2})
        self.assertTrue(any(e["rule"] == "googlebot_blocked_paths_increased" and e["severity"] == "CRITICAL" for e in ev))

    def test_sourced_schema_requirements_and_url_only_staging(self):
        # Article with only headline -> 0 ERRORs
        art = json.dumps({"@context": "https://schema.org", "@type": "Article", "headline": "Hello"})
        r_art = sa.audit_jsonld_blocks([art])
        self.assertEqual(r_art["counts"]["ERROR"], 0)

        # Organization with no extra fields -> 0 ERRORs
        org = json.dumps({"@context": "https://schema.org", "@type": "Organization"})
        r_org = sa.audit_jsonld_blocks([org])
        self.assertEqual(r_org["counts"]["ERROR"], 0)

        # SoftwareApplication with name + offers.price + aggregateRating -> 0 ERRORs
        app = json.dumps({
            "@context": "https://schema.org",
            "@type": "SoftwareApplication",
            "name": "Acme App",
            "offers": {"@type": "Offer", "price": 0},
            "aggregateRating": {"@type": "AggregateRating", "ratingValue": 4.8, "ratingCount": 12},
        })
        r_app = sa.audit_jsonld_blocks([app])
        self.assertEqual(r_app["counts"]["ERROR"], 0)

        # Staging detection ignores prose, prodev.io, and audited own host
        tricky = {
            "@context": "https://schema.org",
            "@type": "Organization",
            "name": "Dev. team at ProDev",
            "url": "https://prodev.io/",
            "sameAs": ["https://wpengine.com/about"],
        }
        self.assertEqual(_rules.find_staging_urls(tricky, own_hosts={"wpengine.com"}), [])
        real_leak = {"@context": "https://schema.org", "@type": "Organization", "url": "https://staging.client.com/"}
        self.assertEqual(_rules.find_staging_urls(real_leak, own_hosts={"client.com"}), ["staging."])

        # generate_verified_starter does not invent brand or reuse homepage as offer URL
        gen = sa.generate_verified_starter({
            "name": "Acme Co",
            "url": "https://acme.example/",
            "product_name": "Widget",
            "price": "49.00",
            "currency": "USD",
        })
        prod = [n for n in gen["@graph"] if n["@type"] == "Product"][0]
        self.assertNotIn("brand", prod)
        self.assertNotIn("url", prod["offers"])


class TestCrawlCountsAndGateV43(unittest.TestCase):
    def test_uncapped_counts_orphan_gating_and_unscored_short_pages(self):
        pages = [
            {
                "url": "https://ex.test/",
                "final_url": "https://ex.test/",
                "status": 200,
                "redirect_hops": 0,
                "title": "Home",
                "meta_description": "Desc",
                "h1_count": 1,
                "h1_first": "Home",
                "word_count": 30,
                "canonical_resolved": "https://ex.test/",
                "html_lang": "en",
                "depth": 0,
                "outlinks": [f"https://ex.test/dead-{i}" for i in range(250)],
            }
        ] + [
            {"url": f"https://ex.test/dead-{i}", "final_url": f"https://ex.test/dead-{i}", "status": 404, "outlinks": []}
            for i in range(250)
        ]
        sitemap = {f"https://ex.test/sm-{i}" for i in range(100)}
        rep = cs.build_site_report(pages, sitemap, "https://ex.test/", max_pages=150, hit_cap=True)
        self.assertEqual(rep["summary"]["issue_counts"]["broken_internal_links"], 250)
        self.assertEqual(len(rep["issues"]["broken_internal_links"]), 100)
        self.assertFalse(rep["summary"]["orphan_check_evaluated"])
        self.assertIsNone(rep["summary"]["issue_counts"]["orphan_sitemap_urls"])

        checks = {c["id"]: c for c in sc.apply_crawl_checks([], rep)}
        self.assertEqual(checks["crawl_sitemap_clean"]["status"], "pass")
        self.assertEqual(checks["crawl_short_pages_review"]["status"], "not_applicable")

    def test_strict_gate_html_leak_check_and_ordered_list(self):
        html_out = rh.render_html_report(
            "Report",
            None,
            [("Plan", "1. First\n2. Second\n\n- Bullet")],
            schema_jsonld='{"@context":"https://schema.org","@type":"Organization"}',
        )
        self.assertIn("<ol>", html_out)
        self.assertIn("<ul>", html_out)
        self.assertNotIn("schema-fixes.jsonld", html_out)
        self.assertIn("Schema.org JSON-LD fix kit", html_out)

        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            (d / "client-audit.md").write_text("## 1. Executive Summary\nOne line.\n", encoding="utf-8")
            (d / "site-crawl.json").write_text(json.dumps({"summary": {}}), encoding="utf-8")
            r = subprocess.run([sys.executable, str(SCRIPTS / "validate_deliverables.py"), "--dir", str(d), "--mode", "full"], capture_output=True, text=True)
            self.assertEqual(r.returncode, 1)
            self.assertIn("audit-report.html", r.stdout)

            # Leak check catches weekly-delta.md and audit-report.html
            (d / "weekly-delta.md").write_text("Used Playwright and preflight.json [VERIFIED].\n", encoding="utf-8")
            (d / "audit-report.html").write_text("<html><body><p>Checked with Playwright</p></body></html>", encoding="utf-8")
            (d / "scorecard.json").write_text(json.dumps({"overall_score": 80, "coverage": "5/6", "rubric_disclaimer": "Note"}), encoding="utf-8")
            r_w = subprocess.run([sys.executable, str(SCRIPTS / "validate_deliverables.py"), "--dir", str(d), "--mode", "weekly"], capture_output=True, text=True)
            self.assertEqual(r_w.returncode, 1)
            self.assertIn("weekly-delta.md", r_w.stdout)
            self.assertIn("audit-report.html", r_w.stdout)

    def test_override_validation_rejects_bad_status_and_weights(self):
        base = [sc.check("lab_lcp_ttfb", "performance_cwv", "LCP", "unverified", 2.5)]
        warns: list[str] = []
        sc.merge_overrides(
            base,
            [
                {"id": "lab_lcp_ttfb", "status": "Passed"},
                {"id": "lab_lcp_ttfb", "status": "pass", "weight": "high"},
                {"id": "lab_lcp_ttfb", "status": "pass", "weight": 1e9},
                {"id": "unknown_without_pillar", "status": "pass"},
            ],
            warnings=warns,
        )
        self.assertEqual(base[0]["status"], "unverified")
        self.assertEqual(len(warns), 4)


if __name__ == "__main__":
    unittest.main()
