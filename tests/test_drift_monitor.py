import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"
sys.path.insert(0, str(SCRIPTS))

import drift_monitor as dm  # noqa: E402


def base_snap(**overrides):
    snap = {
        "snapshot_date": "2026-12-13",
        "final_status": 200,
        "redirect_count": 0,
        "x_robots_tag": None,
        "meta_robots": "index, follow",
        "canonical": "https://acme.test/",
        "title": "Acme Bikes",
        "h1_first": "Ride Better",
        "meta_description": "Quality bikes.",
        "cache_control": "public, max-age=3600",
        "security_headers_present": ["strict-transport-security", "x-content-type-options"],
        "tls_days_until_expiry": 90,
        "tls_expires_soon": False,
        "tls_partial_chain": False,
        "ai_crawler_flat": {"Googlebot": "inherits_wildcard", "OAI-SearchBot": "allowed_root", "PerplexityBot": "allowed_root"},
        "sitemap_status": 200,
        "sitemap_url_count": 20,
        "suspicious_counts": {},
        "raw_html_schema_types": ["Organization", "Product"],
        "og_image_issues": [],
        "overall_score": 88.0,
        "baseline_fingerprint_sha256": "1111aaaa2222bbbb",
        "llms_txt_status": 404,
        "ai_catalog_json_status": 404,
    }
    snap.update(overrides)
    return snap


class TestDriftMonitor(unittest.TestCase):
    def test_no_changes_yields_empty_events(self):
        events = dm.diff_snapshots(base_snap(), base_snap(snapshot_date="2026-12-20"))
        self.assertEqual(events, [])

    def test_all_critical_warning_and_info_rules(self):
        prev = base_snap()
        curr = base_snap(
            snapshot_date="2026-12-20",
            final_status=404,
            redirect_count=2,
            x_robots_tag="noindex",
            meta_robots="noindex, nofollow",
            canonical="https://other.test/",
            title="New Title",
            h1_first="New H1",
            meta_description="New desc.",
            cache_control="no-cache, no-store",
            security_headers_present=[],
            tls_days_until_expiry=10,
            tls_expires_soon=True,
            tls_partial_chain=True,
            ai_crawler_flat={"Googlebot": "disallowed_root", "OAI-SearchBot": "disallowed_root", "PerplexityBot": "disallowed_root"},
            sitemap_status=500,
            sitemap_url_count=10,
            suspicious_counts={"test_page_or_product": 1, "raw_elementor_slug": 2},
            raw_html_schema_types=["Organization"],
            og_image_issues=["insecure_http_og_image"],
            overall_score=72.0,
            baseline_fingerprint_sha256="9999cccc8888dddd",
            llms_txt_status=200,
        )
        events = dm.diff_snapshots(prev, curr)
        by_rule = {e["rule"]: e["severity"] for e in events}
        for crit in (
            "homepage_http_error",
            "x_robots_noindex_added",
            "meta_robots_noindex_added",
            "tls_partial_chain_detected",
            "googlebot_blocked",
            "sitemap_broken",
            "sitemap_url_drop_over_10pct",
            "new_suspicious_urls:test_page_or_product",
            "new_suspicious_urls:raw_elementor_slug",
            "raw_schema_types_removed",
            "audit_score_dropped",
        ):
            self.assertEqual(by_rule.get(crit), "CRITICAL", f"Expected CRITICAL for {crit}")
        self.assertEqual(by_rule.get("canonical_changed"), "WARNING")
        for warn in (
            "redirect_hops_increased",
            "title_changed",
            "h1_changed",
            "meta_description_changed",
            "cache_control_regressed",
            "security_headers_removed",
            "tls_expires_soon",
            "ai_search_bot_blocked:OAI-SearchBot",
            "ai_search_bot_blocked:PerplexityBot",
            "og_image_issue_introduced",
        ):
            self.assertEqual(by_rule.get(warn), "WARNING", f"Expected WARNING for {warn}")
        self.assertEqual(by_rule.get("homepage_fingerprint_changed"), "INFO")
        self.assertEqual(by_rule.get("llms_txt_status_changed"), "INFO")

    def test_cli_baseline_creation_and_diff_markdown(self):
        pf = {
            "input_url": "https://acme.test/",
            "canonical_domain_key": "acme.test",
            "homepage_trace": {"final_url": "https://acme.test/", "final_status": 200, "redirect_count": 0, "cache_and_server_headers": {}, "security_headers_present": {}},
            "robots_txt": {"status": 200, "ai_crawler_policy": {}},
            "sitemap_check": {"root_status": 200, "total_urls_sampled": 5, "suspicious_url_flags": {}},
            "homepage_html_quick_scan": {"title": "Acme", "baseline_fingerprint_sha256": "aaa"},
        }
        with tempfile.TemporaryDirectory() as td:
            p = Path(td)
            pf_file = p / "pf.json"
            store = p / "snaps"
            md = p / "drift.md"
            out = p / "out.json"
            pf_file.write_text(json.dumps(pf), encoding="utf-8")

            subprocess.run([sys.executable, str(SCRIPTS / "drift_monitor.py"), str(pf_file), "--store-dir", str(store), "--save", "--date", "2026-12-13", "--markdown", str(md), "--out", str(out)], check=True)
            d1 = json.loads(out.read_text(encoding="utf-8"))
            self.assertTrue(d1["baseline_created"])
            self.assertIn("Baseline snapshot saved", md.read_text(encoding="utf-8"))

            pf["sitemap_check"]["total_urls_sampled"] = 12
            pf_file.write_text(json.dumps(pf), encoding="utf-8")
            subprocess.run([sys.executable, str(SCRIPTS / "drift_monitor.py"), str(pf_file), "--store-dir", str(store), "--save", "--date", "2026-12-20", "--markdown", str(md), "--out", str(out)], check=True)
            d2 = json.loads(out.read_text(encoding="utf-8"))
            self.assertFalse(d2["baseline_created"])
            self.assertEqual(d2["counts"]["INFO"], 1)
            self.assertIn("sitemap_urls_added", md.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
