import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import preflight_check as pc  # noqa: E402
import schema_audit as sa  # noqa: E402
import score_audit as sc  # noqa: E402


class TestPhase4FeaturesP8P9P10(unittest.TestCase):
    def test_schema_graph_lint_duplicates_dangling_and_page_text_parity(self):
        blocks = [
            json.dumps({
                "@context": "https://schema.org",
                "@type": "Product",
                "name": "Trail Bike",
                "offers": {"@type": "Offer", "price": "1299.00", "priceCurrency": "EUR", "availability": "https://schema.org/OutOfStock"},
                "aggregateRating": {"@type": "AggregateRating", "ratingValue": 4.7, "reviewCount": 42},
                "manufacturer": {"@id": "https://shop.example/#missing-org"},
            }),
            json.dumps({
                "@context": "https://schema.org",
                "@type": "Product",
                "name": "Trail Bike Duplicate",
                "offers": {"@type": "Offer", "price": "1299.00", "priceCurrency": "EUR", "availability": "https://schema.org/InStock"},
            }),
        ]
        # Visible text uses European decimal comma 1.299,00 -> must match price! Missing reviewCount & OutOfStock wording -> WARN.
        rep = sa.audit_jsonld_blocks(blocks, page_text="Trail Bike — Preis 1.299,00 EUR. Auf Lager.")
        self.assertEqual(rep["top_level_product_count"], 2)
        self.assertIn("https://shop.example/#missing-org", rep["dangling_ids"])
        msgs = " ".join(f["message"] for f in rep["findings"])
        self.assertIn("Duplicate top-level `Product`", msgs)
        self.assertIn("Dangling `@id` reference", msgs)
        self.assertNotIn("Offer.price", msgs)
        self.assertIn("reviewCount", msgs)
        self.assertIn("OutOfStock", msgs)

    def test_platform_detection_and_shopify_vertical_profile(self):
        self.assertEqual(pc.detect_platform('<script src="https://cdn.shopify.com/s/files/x.js"></script>'), "shopify")
        self.assertEqual(pc.detect_platform('<link href="/wp-content/themes/x/style.css">'), "wordpress")
        self.assertEqual(pc.detect_platform('<img src="https://static.wixstatic.com/media/a.png">'), "wix")
        self.assertIsNone(pc.detect_platform("<html><body>Plain static page</body></html>"))

        crawl = {
            "summary": {
                "pages_crawled": 10,
                "shopify_signals": {
                    "collection_product_non_self_canonicals": 2,
                    "indexable_variant_or_sort_urls": 0,
                    "duplicate_product_jsonld_pages": 1,
                    "max_third_party_script_hosts": 18,
                },
            }
        }
        base = [sc.make_check("rendered_schema", "unverified")]
        out = sc.apply_vertical_profile(base, "shopify", crawl=crawl)
        by_id = {c["id"]: c for c in out}
        self.assertEqual(by_id["rendered_schema"]["weight"], 3.0)
        self.assertEqual(by_id["shopify_collection_product_canonicals"]["status"], "warn")
        self.assertEqual(by_id["shopify_indexable_params"]["status"], "pass")
        self.assertEqual(by_id["shopify_duplicate_product_schema"]["status"], "warn")
        self.assertEqual(by_id["shopify_third_party_scripts"]["status"], "warn")

    def test_skill_md_size_negative_triggers_and_routing_evals(self):
        skill = (ROOT / "SKILL.md").read_text(encoding="utf-8")
        lines = skill.splitlines()
        self.assertLessEqual(len(lines), 60, f"SKILL.md has {len(lines)} lines (expected <= 60)")
        self.assertIn("do NOT use for", skill)
        self.assertIn("Decision Card", skill)

        evals_path = ROOT / "evals" / "routing.jsonl"
        rows = [json.loads(ln) for ln in evals_path.read_text(encoding="utf-8").splitlines() if ln.strip()]
        self.assertGreaterEqual(len(rows), 20)
        allowed = {"full", "page", "call", "weekly", "review", "prospect", "clarify", "out_of_scope"}
        for r in rows:
            self.assertIn("prompt", r)
            self.assertIn(r["expected"], allowed)


if __name__ == "__main__":
    unittest.main()
