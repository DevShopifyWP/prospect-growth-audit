import sys
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"
sys.path.insert(0, str(SCRIPTS))

import score_audit as sa  # noqa: E402


class TestScoreAudit(unittest.TestCase):
    def test_grade_bands(self):
        self.assertEqual(sa.grade_band(None), "N/A")
        self.assertEqual(sa.grade_band(95), "A")
        self.assertEqual(sa.grade_band(80), "B")
        self.assertEqual(sa.grade_band(70), "C")
        self.assertEqual(sa.grade_band(55), "D")
        self.assertEqual(sa.grade_band(42), "F")

    def test_legacy_minimal_preflight_never_fabricates_pass_or_fail(self):
        legacy = {
            "input_url": "https://legacy.test/",
            "homepage_trace": {"final_url": "https://legacy.test/", "final_status": 200},
            "robots_txt": {"status": 200},
            "sitemap_check": {},
        }
        checks = sa.seed_checks_from_preflight(legacy)
        by_id = {c["id"]: c["status"] for c in checks}
        self.assertEqual(by_id["http_200_home"], "pass")
        self.assertEqual(by_id["security_headers"], "unverified")
        self.assertEqual(by_id["analytics_tag"], "unverified")
        self.assertEqual(by_id["title_tag"], "unverified")
        self.assertEqual(by_id["meta_description"], "unverified")
        self.assertEqual(by_id["h1_structure"], "unverified")
        self.assertEqual(by_id["og_image_clean"], "unverified")
        self.assertEqual(by_id["dead_links_home"], "unverified")
        sc = sa.compute_scorecard(checks, domain="legacy.test")
        self.assertIsNone(sc["pillars"]["onpage_content"]["score"])
        self.assertIsNone(sc["pillars"]["ux_accessibility_cro"]["score"])

    def test_training_bot_blocks_are_neutral(self):
        pf = {
            "homepage_trace": {"final_status": 200},
            "robots_txt": {
                "status": 200,
                "ai_crawler_policy": {
                    "google_search": {"Googlebot": "inherits_wildcard"},
                    "google_training_token": {"Google-Extended": "disallowed_root"},
                    "apple_training_token": {"Applebot-Extended": "disallowed_root"},
                    "ai_training": {"GPTBot": "disallowed_root", "ClaudeBot": "disallowed_root"},
                    "ai_search_and_user": {"OAI-SearchBot": "allowed_root", "Claude-SearchBot": "allowed_root", "PerplexityBot": "allowed_root"},
                },
            },
        }
        sc = sa.compute_scorecard(sa.seed_checks_from_preflight(pf), domain="policy.test")
        self.assertEqual(sc["pillars"]["ai_search_readiness"]["score"], 100.0)

    def test_merge_overrides_custom_check_and_delta(self):
        checks = [
            sa.check("a", "technical_crawl", "A", "pass", 2.0),
            sa.check("b", "ux_accessibility_cro", "B", "unverified", 2.0),
        ]
        prev = sa.compute_scorecard(checks, domain="ex.test")
        self.assertEqual(prev["overall_score"], 100.0)
        self.assertEqual(prev["coverage"], "1/2 checks measured")

        merged = sa.merge_overrides(checks, [
            {"id": "b", "status": "fail", "note": "Overflow at 390px"},
            {"id": "c", "pillar": "structured_data", "label": "Schema valid", "status": "warn", "weight": 1.0},
        ])
        curr = sa.compute_scorecard(merged, domain="ex.test", previous=prev)
        self.assertEqual(curr["coverage"], "3/3 checks measured")
        self.assertLess(curr["delta_vs_previous"], 0)
        self.assertEqual(curr["top_fixes"][0]["id"], "b")
        md = sa.render_markdown(curr)
        self.assertIn("Evidence-based Audit Health Rubric", md)
        self.assertIn("Overflow at 390px", md)

    def test_performance_pillar_data_sources_and_drift_rubric_mismatch(self):
        import drift_monitor as dm

        pf = {
            "homepage_trace": {
                "final_status": 200,
                "cache_and_server_headers": {"cache-control": "public, max-age=300"},
            }
        }
        psi = {
            "status": "ok",
            "field_data_available": True,
            "origin_fallback": False,
            "strategy": "mobile",
            "crux_field_metrics": {
                "LCP_ms": {"percentile": 1800, "category": "FAST"},
                "INP_ms": {"percentile": 120, "category": "FAST"},
                "CLS": {"percentile": 0.05, "category": "FAST"},
            },
        }
        checks = sa.apply_psi_checks(sa.seed_checks_from_preflight(pf), psi)
        sc = sa.compute_scorecard(checks, domain="perf.test")
        perf = sc["pillars"]["performance_cwv"]
        self.assertEqual(sc["rubric_version"], "1.1.0")
        self.assertEqual(perf["label"], "Performance & Core Web Vitals")
        self.assertEqual(perf["data_sources"], {"browser": 0, "crux": 3, "preflight": 1})
        self.assertIn("Sources: crux 3, preflight 1", sa.render_markdown(sc))

        events = dm.diff_snapshots(
            {"rubric_version": "1.0.0", "overall_score": 80.0},
            {"rubric_version": "1.1.0", "overall_score": 82.0},
        )
        self.assertTrue(any(e["rule"] == "rubric_version_mismatch" for e in events))


if __name__ == "__main__":
    unittest.main()
