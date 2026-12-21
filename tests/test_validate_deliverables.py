import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"
sys.path.insert(0, str(SCRIPTS))

import validate_deliverables as vd  # noqa: E402

GOOD_EMAIL = (
    "Subject: Links on your pricing page\n\n"
    "Hi Jordan,\n\n"
    "I looked at the pricing page on acmebikes.test today and spotted one quick issue.\n\n"
    "Three of the model buttons on that page have blank links. When a buyer clicks them, the page reloads instead of opening the product details and checkout options you already built.\n\n"
    "Pointing those buttons directly to your live product pages would make it easier for shoppers to compare bikes and complete an order.\n\n"
    "Want me to send the short notes on the affected links?\n\n"
    "Alex\n"
)


class TestValidateDeliverables(unittest.TestCase):
    def test_valid_email_passes(self):
        errs, warns, stats = vd.validate_email(GOOD_EMAIL, agency_terms=["my cool agency"])
        self.assertEqual(errs, [])
        self.assertGreaterEqual(stats["body_word_count"], 70)
        self.assertLessEqual(stats["body_word_count"], 105)

    def test_email_blocks_configurable_agency_name(self):
        errs, _, _ = vd.validate_email(GOOD_EMAIL.replace("Alex", "My Cool Agency"), agency_terms=vd.parse_agency_terms("My Cool Agency, MCA"))
        self.assertTrue(any("my cool agency" in e for e in errs))

    def test_email_blocks_links_fake_re_spam_and_bullets(self):
        bad = "Subject: Re: Quick win!\n\nHi [Name], see https://example.com\n- item one\n"
        errs, _, _ = vd.validate_email(bad)
        joined = "\n".join(errs).lower()
        self.assertIn("fake thread", joined)
        self.assertIn("spam-trigger", joined)
        self.assertIn("full url", joined)
        self.assertIn("bullet", joined)

    def test_anti_myth_is_negation_aware(self):
        ok_errs, _, _ = vd.validate_audit("No special markup or llms.txt files are required for Google Search visibility.", require_sections=False)
        self.assertEqual(ok_errs, [])
        bad_errs, _, _ = vd.validate_audit("Adding llms.txt is required for Google Search rankings.", require_sections=False)
        self.assertTrue(any("anti-myth" in e.lower() for e in bad_errs))

    def test_leaked_internal_tags_caught(self):
        errs, _, _ = vd.validate_audit("Homepage returns 200 [VERIFIED]. Inspected with Playwright.")
        self.assertGreaterEqual(len(errs), 2)

    def test_schema_jsonld_validation(self):
        good = json.dumps({"@context": "https://schema.org", "@type": "Organization", "name": "Acme Bikes", "url": "https://acmebikes.test/"})
        errs, warns, stats = vd.validate_schema_jsonld(good)
        self.assertEqual(errs, [])
        self.assertEqual(stats["types"], ["Organization"])

        ph = json.dumps({"@context": "https://schema.org", "@type": "Product", "name": "TODO"})
        errs2, _, _ = vd.validate_schema_jsonld(ph)
        self.assertTrue(any("placeholder" in e for e in errs2))

        rated = json.dumps({"@context": "https://schema.org", "@type": "Product", "aggregateRating": {"ratingValue": "4.9"}})
        errs3, warns3, _ = vd.validate_schema_jsonld(rated)
        self.assertEqual(errs3, [])
        self.assertTrue(any("rating" in w.lower() for w in warns3))

    def test_cli_modes_and_agency_flag(self):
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
            "Test",
        ])
        reply_notes = " ".join(["Thanks for replying."] + ["Here is a verified finding on the pricing page."] * 25)
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            (d / "scorecard.json").write_text(json.dumps({"overall_score": 78, "coverage": "15/20 checks measured", "rubric_disclaimer": "Rubric only."}), encoding="utf-8")
            (d / "call-summary.md").write_text("# Call Brief\n\nAudit Health Rubric: 78/100 (15/20 measured).\n", encoding="utf-8")
            (d / "drift-report.md").write_text("# Weekly Drift Report\n\n0 CRITICAL\n", encoding="utf-8")
            (d / "cold-email.md").write_text(GOOD_EMAIL, encoding="utf-8")
            (d / "reply-notes.md").write_text(reply_notes, encoding="utf-8")
            (d / "client-audit.md").write_text(full_audit, encoding="utf-8")

            for mode in ("call", "weekly", "review", "prospect"):
                r = subprocess.run([sys.executable, str(SCRIPTS / "validate_deliverables.py"), "--dir", str(d), "--mode", mode, "--agency-name", "SecretAgency"], capture_output=True, text=True)
                self.assertEqual(r.returncode, 0, f"mode={mode}: {r.stdout} {r.stderr}")

            (d / "cold-email.md").write_text(GOOD_EMAIL.replace("Alex", "SecretAgency"), encoding="utf-8")
            r_fail = subprocess.run([sys.executable, str(SCRIPTS / "validate_deliverables.py"), "--dir", str(d), "--mode", "prospect", "--agency-name", "SecretAgency"], capture_output=True, text=True)
            self.assertEqual(r_fail.returncode, 1)
            self.assertIn("secretagency", r_fail.stdout.lower())

    def test_require_footer_and_word_count_excludes_footer(self):
        with_footer = (
            GOOD_EMAIL
            + "\n--\n"
            + "123 Main Street, Denver, CO 80202\n"
            + "If you don't want these emails, reply \"stop\" and I will remove you.\n"
        )
        errs, _, stats = vd.validate_email(with_footer, require_footer=True)
        self.assertEqual(errs, [])
        _, _, base_stats = vd.validate_email(GOOD_EMAIL)
        self.assertEqual(stats["body_word_count"], base_stats["body_word_count"])

        # Missing opt-out
        no_opt = GOOD_EMAIL + "\n--\n[Postal Address]\n"
        errs_opt, _, _ = vd.validate_email(no_opt, require_footer=True)
        self.assertTrue(any("opt-out" in e.lower() for e in errs_opt))

        # Missing postal address
        no_addr = GOOD_EMAIL + "\n--\nReply to unsubscribe anytime.\n"
        errs_addr, _, _ = vd.validate_email(no_addr, require_footer=True)
        self.assertTrue(any("postal address" in e.lower() for e in errs_addr))

        # Without flag, footer absence is ignored
        errs_off, _, _ = vd.validate_email(GOOD_EMAIL, require_footer=False)
        self.assertEqual(errs_off, [])


if __name__ == "__main__":
    unittest.main()
