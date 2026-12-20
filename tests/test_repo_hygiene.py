import re
import unittest
from pathlib import Path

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
            "scripts/_version.py",
            "scripts/crawl_site.py",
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
            "references/google-standards.md",
            "references/inspection-checklists.md",
            "references/modes.md",
            "references/schema-playbook.md",
            "references/ux-cro-probe.md",
            "references/vertical-playbooks.md",
        ]
        for rel in required:
            self.assertTrue((ROOT / rel).is_file(), f"Missing required file: {rel}")


if __name__ == "__main__":
    unittest.main()
