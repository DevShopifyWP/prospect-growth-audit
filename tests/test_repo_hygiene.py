import datetime
import json
import re
import unittest
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parent.parent

TEXT_EXTS = {".md", ".py", ".yml", ".yaml", ".json", ".jsonld", ".txt"}


class TestPublicRepoHygiene(unittest.TestCase):
    def _repo_files(self):
        files = []
        for p in ROOT.rglob("*"):
            if not p.is_file():
                continue
            rel_parts = p.relative_to(ROOT).parts
            if ".git" in rel_parts or "__pycache__" in rel_parts or "tests" in rel_parts:
                continue
            if p.suffix.lower() in TEXT_EXTS:
                files.append(p)
        return files

    def test_skill_frontmatter_valid(self):
        skill_md = (ROOT / "SKILL.md").read_text(encoding="utf-8")
        self.assertTrue(skill_md.startswith("---\n"))
        end = skill_md.find("\n---", 4)
        self.assertGreater(end, 4)
        fm = skill_md[4:end]
        self.assertRegex(fm, r"(?m)^name:\s*prospect-growth-audit\s*$")
        self.assertIn("description:", fm)

    def test_no_hardcoded_agency_emails_or_local_paths(self):
        banned = [
            (r"create\s*agile", "hardcoded agency name"),
            (r"C:\\Users\\", "personal Windows path"),
            (r"e:\\WebsiteAudit", "private workspace path"),
            (r"altabiomed|conceptebikes|photo60studio|lookoflove", "private client domain"),
            (r"[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}", "email address"),
        ]
        # Allow placeholder email example in docs only if it's obviously a template comment
        for path in self._repo_files():
            text = path.read_text(encoding="utf-8")
            for pat, label in banned:
                m = re.search(pat, text, flags=re.IGNORECASE)
                self.assertIsNone(m, f"{path.relative_to(ROOT)} contains {label}: {m.group(0) if m else ''}")

    def test_all_expected_files_exist(self):
        required = [
            "SKILL.md",
            "README.md",
            "LICENSE",
            "SECURITY.md",
            "CODE_OF_CONDUCT.md",
            "CONTRIBUTING.md",
            "CHANGELOG.md",
            "pyproject.toml",
            "scoring.json",
            ".gitignore",
            ".github/workflows/ci.yml",
            "scripts/_audit_io.py",
            "scripts/_contracts.py",
            "scripts/_net.py",
            "scripts/_rules.py",
            "scripts/_version.py",
            "scripts/audit.py",
            "scripts/crawl_site.py",
            "scripts/evidence.py",
            "scripts/parity_check.py",
            "scripts/preflight_check.py",
            "scripts/drift_monitor.py",
            "scripts/gsc_import.py",
            "scripts/psi_check.py",
            "scripts/render_html_report.py",
            "scripts/schema_audit.py",
            "scripts/score_audit.py",
            "scripts/validate_deliverables.py",
            "references/audit-template.md",
            "references/cold-email-spec.md",
            "references/google-feature-status.json",
            "references/google-schema-requirements.json",
            "references/google-standards.md",
            "references/inspection-checklists.md",
            "references/modes.md",
            "references/schema-playbook.md",
            "references/scoring-handoff.md",
            "references/ux-cro-probe.md",
            "references/vertical-playbooks.md",
        ]
        for rel in required:
            self.assertTrue((ROOT / rel).is_file(), f"Missing required file: {rel}")

    def test_google_feature_status_schema_and_hosts(self):
        allowed_hosts = {"developers.google.com", "status.search.google.com"}
        data = json.loads((ROOT / "references/google-feature-status.json").read_text(encoding="utf-8"))
        self.assertIsInstance(data, list)
        self.assertGreater(len(data), 0)
        types = set()
        for entry in data:
            self.assertIn("type", entry)
            self.assertIn(entry["status"], {"removed", "restricted"})
            self.assertIn("message", entry)
            parsed = urlparse(entry["source_url"])
            self.assertEqual(parsed.scheme, "https", f"Non-HTTPS source_url for {entry['type']}")
            self.assertIn(parsed.hostname, allowed_hosts, f"Disallowed host for {entry['type']}: {parsed.hostname}")
            datetime.date.fromisoformat(entry["verified_on"])
            types.add(entry["type"])
        self.assertNotIn("Dataset", types)

    def test_google_feature_status_not_stale(self):
        data = json.loads((ROOT / "references/google-feature-status.json").read_text(encoding="utf-8"))
        newest = max(datetime.date.fromisoformat(e["verified_on"]) for e in data)
        age_days = (datetime.date.today() - newest).days
        self.assertLessEqual(age_days, 365, f"google-feature-status.json newest verified_on ({newest}) is {age_days} days old (>365)")

    def test_schema_audit_emits_info_only_for_phased_out_types(self):
        import sys

        sys.path.insert(0, str(ROOT / "scripts"))
        import schema_audit as sa  # noqa: E402

        blocks = [
            json.dumps({"@context": "https://schema.org", "@type": t})
            for t in ("HowTo", "FAQPage", "ClaimReview", "SpecialAnnouncement", "PracticeProblem")
        ]
        rep = sa.audit_jsonld_blocks(blocks)
        self.assertEqual(rep["counts"]["ERROR"], 0)
        self.assertEqual(rep["counts"]["WARNING"], 0)
        self.assertEqual(rep["counts"]["INFO"], 5)
        for f in rep["findings"]:
            self.assertEqual(f["severity"], "INFO")
            self.assertIn("valid Schema.org; no longer shown as a Google rich result", f["message"])
            self.assertIn("harmless", f["message"])

    def test_cold_email_spec_constraints_before_compliance_note(self):
        spec = (ROOT / "references/cold-email-spec.md").read_text(encoding="utf-8")
        note_idx = spec.find("## Compliance Note")
        self.assertGreater(note_idx, 0)
        for title in (
            "2027 Inbox Deliverability Hygiene",
            "Word Count",
            "Formatting",
            "Tone",
        ):
            t_idx = spec.find(f"**{title}**")
            self.assertGreater(t_idx, 0, f"Missing bullet: {title}")
            self.assertLess(t_idx, note_idx, f"{title} must appear before Compliance Note")

    def test_readme_cli_scripts_exist(self):
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        refs = sorted(set(re.findall(r"\bscripts/([A-Za-z0-9_]+\.py)\b", readme)))
        self.assertGreater(len(refs), 0)
        for name in refs:
            self.assertTrue((ROOT / "scripts" / name).is_file(), f"README references missing script: scripts/{name}")

    def test_scoring_handoff_ids_match_list_checks(self):
        import sys

        sys.path.insert(0, str(ROOT / "scripts"))
        import score_audit as sa  # noqa: E402

        known = {c["id"] for c in sa.list_known_checks()}
        handoff = (ROOT / "references/scoring-handoff.md").read_text(encoding="utf-8")
        doc_ids = set(re.findall(r"^\|\s*`([a-z0-9_]+)`\s*\|", handoff, flags=re.MULTILINE))
        self.assertGreaterEqual(len(doc_ids), 8)
        missing = doc_ids - known
        self.assertEqual(missing, set(), f"Documented check IDs not in --list-checks: {sorted(missing)}")


if __name__ == "__main__":
    unittest.main()
