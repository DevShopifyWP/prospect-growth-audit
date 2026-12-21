import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import audit as audit_mod  # noqa: E402
import evidence  # noqa: E402


class TestAuditOrchestratorAndEvidenceP3P4(unittest.TestCase):
    def test_audit_init_next_status_and_hash_tamper_detection(self):
        with tempfile.TemporaryDirectory() as td:
            d = Path(td) / "example-audit"
            manifest = audit_mod.init_audit("full", "https://example.com/", vertical="shopify", out_dir=str(d), allow_outside=True)
            self.assertEqual(manifest["artifact"], "manifest")
            self.assertEqual(manifest["mode"], "full")
            self.assertIn("site-crawl.json", manifest["expected_deliverables"])

            nxt = audit_mod.next_step(d)
            self.assertEqual(nxt["step_id"], "preflight")
            self.assertIsInstance(nxt["argv"], list)

            (d / "preflight.json").write_text(json.dumps({"input_url": "https://example.com/"}), encoding="utf-8")
            (d / "site-crawl.json").write_text(json.dumps({"summary": {"pages_crawled": 1}}), encoding="utf-8")
            audit_mod.refresh_hashes(d, allow_outside=True)

            st = audit_mod.compute_status(d)
            self.assertIn("site-crawl.json", st["present"])
            self.assertEqual(st["tampered"], [])

            # Tamper with recorded artifact
            (d / "site-crawl.json").write_text(json.dumps({"summary": {"pages_crawled": 999}}), encoding="utf-8")
            st2 = audit_mod.compute_status(d)
            self.assertIn("site-crawl.json", st2["tampered"])

    def test_evidence_ledger_sanitizes_and_validates_pointers(self):
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            (d / "preflight.json").write_text(
                json.dumps({"homepage_trace": {"final_status": 200}}),
                encoding="utf-8",
            )
            evidence.add_entry(
                d / "evidence.jsonl",
                "ev-1",
                "Homepage returns HTTP 200",
                "VERIFIED",
                artifact="preflight.json",
                pointer="/homepage_trace/final_status",
                excerpt="OK\x00\x07 " + ("x" * 400),
                allow_outside=True,
            )
            evidence.add_entry(
                d / "evidence.jsonl",
                "ev-2",
                "GSC impressions pending",
                "REQUIRES ACCESS",
                no_excerpts=True,
                allow_outside=True,
            )
            res = evidence.validate_ledger(d)
            self.assertTrue(res["passed"], res["errors"])
            self.assertEqual(res["counts"]["VERIFIED"], 1)
            self.assertEqual(res["counts"]["REQUIRES ACCESS"], 1)

            # Control chars stripped and excerpt capped at 300 chars
            first = json.loads((d / "evidence.jsonl").read_text(encoding="utf-8").splitlines()[0])
            self.assertNotIn("\x00", first["excerpt"])
            self.assertLessEqual(len(first["excerpt"]), evidence.MAX_EXCERPT_CHARS)

            # Bad pointer fails validation
            evidence.add_entry(
                d / "evidence.jsonl",
                "ev-3",
                "Bogus claim",
                "VERIFIED",
                artifact="preflight.json",
                pointer="/does/not/exist",
                allow_outside=True,
            )
            res_bad = evidence.validate_ledger(d)
            self.assertFalse(res_bad["passed"])
            self.assertTrue(any("ev-3" in e for e in res_bad["errors"]))


if __name__ == "__main__":
    unittest.main()
