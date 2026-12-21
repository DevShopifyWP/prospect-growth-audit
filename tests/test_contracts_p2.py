import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stderr
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import _audit_io  # noqa: E402
import _contracts  # noqa: E402
import _net  # noqa: E402
import drift_monitor as dm  # noqa: E402
import preflight_check as pc  # noqa: E402


class TestContractsIoAndNetP2(unittest.TestCase):
    def test_wrap_and_require_artifact_legacy_warning(self):
        wrapped = _contracts.wrap_artifact("preflight", {"input_url": "https://example.com/"})
        self.assertEqual(wrapped["artifact"], "preflight")
        self.assertEqual(wrapped["schema_version"], _contracts.CURRENT_SCHEMA_VERSION)
        self.assertEqual(wrapped["generator"]["name"], "prospect-growth-audit")
        ok, warns = _contracts.require_artifact(wrapped, "preflight", min_version=2)
        self.assertTrue(ok)
        self.assertEqual(warns, [])

        ok_leg, warns_leg = _contracts.require_artifact({"input_url": "https://example.com/"}, "preflight", min_version=1)
        self.assertTrue(ok_leg)
        self.assertTrue(any("legacy" in w.lower() for w in warns_leg))

        ok_bad, warns_bad = _contracts.require_artifact(wrapped, "scorecard", min_version=1)
        self.assertFalse(ok_bad)
        self.assertTrue(any("mismatch" in w.lower() for w in warns_bad))

    def test_drift_flags_snapshot_schema_mismatch_without_diffing(self):
        prev = {"schema_version": 1, "final_status": 200, "canonical": "https://a.example/"}
        curr = {"schema_version": 2, "final_status": 200, "canonical": None}
        events = dm.diff_snapshots(prev, curr)
        self.assertEqual([e["rule"] for e in events], ["snapshot_schema_mismatch"])

    def test_io_load_json_and_write_confined(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td) / "audits"
            root.mkdir()

            # Missing file -> EXIT_BAD_INPUT (2) + JSON stderr
            buf = io.StringIO()
            with redirect_stderr(buf), self.assertRaises(SystemExit) as cm:
                _audit_io.load_json(root / "missing.json")
            self.assertEqual(cm.exception.code, _audit_io.EXIT_BAD_INPUT)
            self.assertEqual(json.loads(buf.getvalue())["exit_code"], 2)

            # Corrupt JSON -> EXIT_BAD_INPUT (2)
            bad = root / "bad.json"
            bad.write_text("{bad", encoding="utf-8")
            buf2 = io.StringIO()
            with redirect_stderr(buf2), self.assertRaises(SystemExit) as cm2:
                _audit_io.load_json(bad)
            self.assertEqual(cm2.exception.code, _audit_io.EXIT_BAD_INPUT)

            # Confined write succeeds inside root
            ok_p = _audit_io.write_confined(root / "site/out.json", "{}", root=root)
            self.assertTrue(ok_p.is_file())

            # Traversal write blocked with EXIT_BLOCKED (3)
            buf3 = io.StringIO()
            with redirect_stderr(buf3), self.assertRaises(SystemExit) as cm3:
                _audit_io.write_confined(root / "../escape.json", "{}", root=root)
            self.assertEqual(cm3.exception.code, _audit_io.EXIT_BLOCKED)

            # allow_outside bypasses confinement explicitly
            ext = _audit_io.write_confined(Path(td) / "outside.json", "ok", root=root, allow_outside=True)
            self.assertTrue(ext.is_file())

    def test_net_module_isolated_and_reexported(self):
        self.assertIs(pc.is_public_ip, _net.is_public_ip)
        self.assertIs(pc.resolve_and_validate_host, _net.resolve_and_validate_host)
        self.assertFalse(_net.is_public_ip("127.0.0.1"))
        self.assertTrue(_net.is_public_ip("93.184.216.34"))


if __name__ == "__main__":
    unittest.main()
