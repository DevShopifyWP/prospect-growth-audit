import csv
import http.server
import os
import shutil
import socket
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import gsc_import as gi  # noqa: E402
import preflight_check as pc  # noqa: E402
import psi_check as psi  # noqa: E402
import score_audit as sa  # noqa: E402


class IpPolicyTests(unittest.TestCase):
    def test_blocks_ranges_that_is_global_misses(self):
        for ip in ("224.0.0.1", "239.255.255.250", "64:ff9b::7f00:1", "64:ff9b::808:808", "2002:7f00:1::",
                   "2001:0:4136:e378:8000:63bf:3fff:fdd2", "fec0::1", "ff02::1", "::ffff:8.8.8.8",
                   "100.100.100.200", "198.18.0.1", "0.0.0.0", "255.255.255.255", "127.0.0.1", "169.254.169.254"):
            with self.subTest(ip=ip):
                self.assertFalse(pc.is_public_ip(ip))

    def test_allows_ordinary_public_addresses(self):
        for ip in ("8.8.8.8", "93.184.216.34", "2606:4700:4700::1111"):
            with self.subTest(ip=ip):
                self.assertTrue(pc.is_public_ip(ip))

    def test_literal_url_uses_policy(self):
        for url in ("http://224.0.0.1/", "http://[64:ff9b::7f00:1]/", "http://[fec0::1]/"):
            with self.subTest(url=url):
                self.assertFalse(pc.is_safe_public_url(url)[0])

    def test_one_private_answer_blocks_a_mixed_dns_reply(self):
        infos = [(socket.AF_INET, 0, 0, "", ("93.184.216.34", 80)), (socket.AF_INET, 0, 0, "", ("10.0.0.5", 80))]
        with mock.patch.object(pc.socket, "getaddrinfo", return_value=infos):
            ok, ips, reason, _ = pc.resolve_and_validate_host("http://example.test/")
        self.assertFalse(ok)
        self.assertIsNone(ips)
        self.assertIn("10.0.0.5", reason)


class MultiIpFallbackTests(unittest.TestCase):
    def test_resolver_returns_all_validated_ips_in_order_without_duplicates(self):
        infos = [(socket.AF_INET6, 0, 0, "", ("2606:4700::1", 443, 0, 0)), (socket.AF_INET, 0, 0, "", ("93.184.216.34", 443)),
                 (socket.AF_INET, 0, 0, "", ("93.184.216.34", 443))]
        with mock.patch.object(pc.socket, "getaddrinfo", return_value=infos):
            ok, ips, _, port = pc.resolve_and_validate_host("https://example.test/")
        self.assertTrue(ok)
        self.assertEqual(ips, ["2606:4700::1", "93.184.216.34"])
        self.assertEqual(port, 443)

    def test_connect_falls_back_to_next_ip(self):
        calls = []

        def fake_connect(addr, timeout=None, source_address=None):
            calls.append(addr[0])
            if addr[0] == "2606:4700::1":
                raise OSError("network unreachable")
            return "SOCK"

        with mock.patch.object(pc.socket, "create_connection", side_effect=fake_connect):
            sock = pc._connect_pinned(["2606:4700::1", "93.184.216.34"], "example.test", 443, 5, None)
        self.assertEqual(sock, "SOCK")
        self.assertEqual(calls, ["2606:4700::1", "93.184.216.34"])

    def test_connect_raises_last_error_when_all_fail(self):
        with mock.patch.object(pc.socket, "create_connection", side_effect=OSError("boom")):
            with self.assertRaises(OSError):
                pc._connect_pinned(["1.1.1.1", "8.8.8.8"], "x", 80, 5, None)

    def test_string_pin_from_mocks_still_works(self):
        self.assertEqual(pc._as_ip_list("127.0.0.1"), ["127.0.0.1"])
        self.assertEqual(pc._as_ip_list(None), [])


class _ErrHandler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(400)
        self.end_headers()
        self.wfile.write(b'{"error":{"message":"API key not valid. key=SECRETKEY"}}')

    def log_message(self, *a):
        pass


class SafeOpenErrorBodyTests(unittest.TestCase):
    def test_error_body_is_captured_and_psi_redacts_key(self):
        srv = http.server.HTTPServer(("127.0.0.1", 0), _ErrHandler)
        port = srv.server_port
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        env_clean = {k: v for k, v in os.environ.items() if k.lower() not in ("http_proxy", "https_proxy", "all_proxy")}
        env_clean["NO_PROXY"] = "127.0.0.1,localhost"
        with mock.patch.dict(os.environ, env_clean, clear=True), mock.patch.object(pc, "resolve_and_validate_host", return_value=(True, ["127.0.0.1"], None, port)):
            res = pc.safe_open(f"http://127.0.0.1:{port}/x")
            self.assertEqual(res["status"], 400)
            self.assertIn("API key not valid", res["error_body"])
            with mock.patch.object(psi.pc, "safe_open", return_value=res), mock.patch.object(psi.time, "sleep"):
                out = psi.fetch_psi("https://example.com/", api_key="SECRETKEY")
        self.assertEqual(out["status"], "error")
        self.assertEqual(out["http_status"], 400)
        self.assertNotIn("SECRETKEY", out["detail"])

    def test_psi_retries_429_then_succeeds(self):
        seq = [{"ok": False, "status": 429, "error": "HTTP 429", "error_body": ""},
               {"ok": True, "status": 200, "body": "{}"}]
        with mock.patch.object(psi.pc, "safe_open", side_effect=seq) as m, mock.patch.object(psi.time, "sleep"):
            out = psi.fetch_psi("https://example.com/", api_key="k")
        self.assertEqual(m.call_count, 2)
        self.assertEqual(out["status"], "ok")


def _write_csv(rows, header, test_case=None):
    d = tempfile.mkdtemp()
    if test_case is not None:
        test_case.addCleanup(shutil.rmtree, d, True)
    path = Path(d) / "export.csv"
    with path.open("w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(header)
        w.writerows(rows)
    return path


EN = ["Top queries", "Clicks", "Impressions", "CTR", "Position"]


class GscImportTests(unittest.TestCase):
    def test_markdown_cells_are_escaped(self):
        path = _write_csv([["a | b `x` <script>", 1, 500, "0.2%", 12]], EN)
        md = gi.render_markdown(gi.analyze_gsc_csv(path))
        row = [ln for ln in md.splitlines() if "script" in ln][0]
        self.assertNotIn("<script>", row)
        self.assertNotIn("`", row)
        self.assertEqual(row.replace("\\|", "").count("|"), 6)

    def test_german_headers_and_decimal_comma(self):
        path = _write_csv([["schuhe", "5", "1.500", "1,5%", "12,3"]],
                          ["Häufigste Suchanfragen", "Klicks", "Impressionen", "CTR", "Position"])
        r = gi.analyze_gsc_csv(path)
        item = r["striking_distance_pos_8_20"][0]
        self.assertEqual((item["impressions"], item["ctr_pct"], item["position"]), (1500, 1.5, 12.3))
        self.assertFalse(any("columns_assumed_by_position" in w for w in r["warnings"]))

    def test_unknown_headers_fall_back_to_position_with_warning(self):
        path = _write_csv([["kenkät", "5", "900", "1,5%", "12"]], ["Kysely", "Napsautukset", "Näyttökerrat", "CTR", "Sijainti"])
        r = gi.analyze_gsc_csv(path)
        self.assertEqual(len(r["striking_distance_pos_8_20"]), 1)
        self.assertTrue(any("columns_assumed_by_position" in w for w in r["warnings"]))

    def test_unrecognizable_shape_fails_loudly(self):
        path = _write_csv([["a", "b", "c"]], ["x", "y", "z"])
        with self.assertRaises(ValueError):
            gi.analyze_gsc_csv(path)

    def test_low_ctr_is_judged_within_the_same_position_bucket(self):
        rows = [[f"top{i}", 90, 1000, "9%", 2] for i in range(6)]  # position-2 median 9%
        rows += [[f"p3_{i}", 15, 1000, "1.5%", 3] for i in range(6)]  # position-3 median 1.5%
        rows += [["weak2", 5, 1000, "0.5%", 2]]  # genuinely weak for position 2
        r = gi.analyze_gsc_csv(_write_csv(rows, EN))
        flagged = {x["item"] for x in r["low_ctr_opportunities"]}
        self.assertIn("weak2", flagged)
        self.assertFalse({f"p3_{i}" for i in range(6)} & flagged)  # not flagged against position-2 CTRs

    def test_no_bucket_data_warns_instead_of_guessing(self):
        r = gi.analyze_gsc_csv(_write_csv([["q", 1, 100, "1%", 3]], EN))
        self.assertEqual(r["low_ctr_opportunities"], [])
        self.assertTrue(any("low_ctr_skipped" in w for w in r["warnings"]))


class PsiScoringTests(unittest.TestCase):
    PSI = {"status": "ok", "field_data_available": True, "origin_fallback": True, "strategy": "mobile",
           "crux_field_metrics": {"LCP_ms": {"percentile": 4200, "category": "SLOW"},
                                  "INP_ms": {"percentile": 150, "category": "FAST"},
                                  "CLS": {"percentile": 12, "category": "AVERAGE"}}}

    def test_field_checks_added_with_status_and_scope(self):
        checks = sa.apply_psi_checks([], dict(self.PSI))
        got = {c["id"]: c for c in checks}
        self.assertEqual(got["field_lcp"]["status"], "fail")
        self.assertEqual(got["field_inp"]["status"], "pass")
        self.assertEqual(got["field_cls"]["status"], "warn")
        self.assertIn("origin-level", got["field_lcp"]["note"])
        self.assertTrue(all(c["pillar"] == "performance_cwv" and c["source"] == "crux" for c in checks))

    def test_no_field_data_changes_nothing(self):
        self.assertEqual(sa.apply_psi_checks([], {"status": "ok", "field_data_available": False}), [])
        self.assertEqual(sa.apply_psi_checks([], {"status": "unconfigured"}), [])


if __name__ == "__main__":
    unittest.main()
