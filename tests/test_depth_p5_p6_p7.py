import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import crawl_site as cs  # noqa: E402
import drift_monitor as dm  # noqa: E402
import parity_check as pc_mod  # noqa: E402
import preflight_check as pc  # noqa: E402
import score_audit as sc  # noqa: E402


class TestDepthFeaturesP5P6P7(unittest.TestCase):
    def test_indexability_conflict_matrix_and_scoring_gate(self):
        pages = [
            {
                "url": "https://ex.test/ni",
                "final_url": "https://ex.test/ni",
                "status": 200,
                "redirect_hops": 0,
                "meta_robots": "noindex",
                "canonical_resolved": "https://ex.test/ni",
                "h1_count": 1,
                "word_count": 200,
                "outlinks": [],
            },
            {
                "url": "https://ex.test/canon",
                "final_url": "https://ex.test/canon",
                "status": 200,
                "redirect_hops": 1,
                "canonical_resolved": "https://ex.test/other",
                "h1_count": 1,
                "word_count": 200,
                "outlinks": [],
            },
            {
                "url": "https://ex.test/blk",
                "final_url": "https://ex.test/blk",
                "status": 200,
                "redirect_hops": 0,
                "meta_robots": "noindex",
                "robots_blocked": True,
                "canonical_resolved": "https://ex.test/blk",
                "h1_count": 1,
                "word_count": 200,
                "outlinks": [],
            },
        ]
        sitemap = {"https://ex.test/ni", "https://ex.test/canon"}
        rep = cs.build_site_report(pages, sitemap, "https://ex.test/", max_pages=10, hit_cap=False)
        reasons = {c["reason"] for c in rep["issues"]["indexability_conflicts"]}
        self.assertEqual(
            reasons,
            {"noindex_in_sitemap", "non_self_canonical_in_sitemap", "robots_blocked_with_noindex", "redirecting_sitemap_url"},
        )
        self.assertEqual(rep["summary"]["issue_counts"]["indexability_conflicts"], 4)
        checks = {c["id"]: c for c in sc.apply_crawl_checks([], rep)}
        self.assertEqual(checks["crawl_indexability_conflicts"]["status"], "fail")

        # Capped crawl must NOT score indexability conflicts
        rep_cap = cs.build_site_report(pages, sitemap, "https://ex.test/", max_pages=10, hit_cap=True)
        checks_cap = {c["id"]: c for c in sc.apply_crawl_checks([], rep_cap)}
        self.assertEqual(checks_cap["crawl_indexability_conflicts"]["status"], "not_applicable")
        self.assertIn("indexability_conflicts", dm.TRACKED_CRAWL_CRITICAL)

    def test_parity_check_raw_vs_rendered(self):
        raw = "<html><head><title>App</title></head><body><div id='root'></div></body></html>"
        rendered = (
            "<html><head><title>App</title>"
            '<script type="application/ld+json">{"@context":"https://schema.org","@type":"Product","name":"Widget"}</script>'
            "</head><body><h1>Widget</h1><p>" + ("great product " * 120) + "</p><a href='/buy'>Buy</a></body></html>"
        )
        rep = pc_mod.compare_raw_vs_rendered(raw, rendered)
        by_field = {d["field"]: d for d in rep["diffs"]}
        self.assertEqual(by_field["schema_types"]["google_severity"], "INFO")
        self.assertEqual(by_field["h1_first"]["non_js_severity"], "WARN")
        self.assertEqual(by_field["word_count"]["non_js_severity"], "WARN")
        self.assertEqual(rep["summary"]["js_only_schema_types"], ["Product"])
        self.assertEqual(len(rep["rendered_ld_json_chunks"]), 1)

    def test_bot_probe_v2_requires_authorized_and_detects_challenge(self):
        self.assertEqual(pc.main(["https://example.com", "--test-ai-bots"]), 2)

        def fake_open(url, max_bytes=250_000, timeout=12, headers=None, max_hops=10, user_agent=None):
            if user_agent == pc.DEFAULT_USER_AGENT:
                return {"status": 200, "error": None, "headers": {}, "body": "<html><title>Real</title><body>Hello</body></html>"}
            if "PerplexityBot" in (user_agent or ""):
                return {"status": 200, "error": None, "headers": {"cf-mitigated": "challenge"}, "body": "<html><title>Just a moment...</title></html>"}
            return {"status": 200, "error": None, "headers": {}, "body": "<html><title>Real</title><body>Hello</body></html>"}

        with mock.patch.object(pc, "safe_open", side_effect=fake_open):
            out = pc.probe_ai_bot_access("https://example.com/")
        self.assertEqual(out["results"]["PerplexityBot"]["classification"], "challenge_suspected")
        self.assertEqual(out["results"]["OAI-SearchBot"]["classification"], "ok")
        self.assertIn("cannot prove real-bot access", out["limitation_note"].lower())


if __name__ == "__main__":
    unittest.main()
