#!/usr/bin/env python3
"""Manifest-driven audit orchestrator wrapping existing zero-dependency CLI scripts (argv-only)."""

import argparse
import datetime
import hashlib
import json
import subprocess
import sys
import urllib.parse
from pathlib import Path
from typing import Any

SCRIPTS_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPTS_DIR))
import _audit_io  # noqa: E402
import _contracts  # noqa: E402
import _net  # noqa: E402
import drift_monitor as dm  # noqa: E402
import validate_deliverables as vd  # noqa: E402


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    h.update(path.read_bytes())
    return h.hexdigest()


def _expected_steps(mode: str, target_url: str, audit_dir: Path, vertical: str | None = None) -> list[dict[str, Any]]:
    d = str(audit_dir)
    steps: list[dict[str, Any]] = [
        {
            "id": "preflight",
            "requires_file": "preflight.json",
            "argv": [sys.executable, str(SCRIPTS_DIR / "preflight_check.py"), target_url, "--out", str(audit_dir / "preflight.json")],
            "reference": "references/inspection-checklists.md",
        }
    ]
    if mode in ("full",):
        steps.append({
            "id": "crawl",
            "requires_file": "site-crawl.json",
            "argv": [
                sys.executable,
                str(SCRIPTS_DIR / "crawl_site.py"),
                target_url,
                "--max-pages",
                "150",
                "--out",
                str(audit_dir / "site-crawl.json"),
                "--markdown",
                str(audit_dir / "site-crawl-summary.md"),
            ],
            "reference": "references/modes.md",
        })
    if mode == "weekly":
        steps.append({
            "id": "drift",
            "requires_file": "drift-report.md",
            "argv": [
                sys.executable,
                str(SCRIPTS_DIR / "drift_monitor.py"),
                str(audit_dir / "preflight.json"),
                "--store-dir",
                str(audit_dir / "snapshots"),
                "--save",
                "--markdown",
                str(audit_dir / "drift-report.md"),
            ],
            "reference": "references/modes.md",
        })
    score_argv = [
        sys.executable,
        str(SCRIPTS_DIR / "score_audit.py"),
        str(audit_dir / "preflight.json"),
        "--out",
        str(audit_dir / "scorecard.json"),
        "--markdown",
        str(audit_dir / "scorecard.md"),
    ]
    if mode == "full":
        score_argv += ["--crawl", str(audit_dir / "site-crawl.json")]
    steps.append({
        "id": "score",
        "requires_file": "scorecard.json",
        "argv": score_argv,
        "reference": "references/scoring-handoff.md",
    })
    if mode in ("full", "page"):
        steps.append({
            "id": "render",
            "requires_file": "audit-report.html",
            "argv": [sys.executable, str(SCRIPTS_DIR / "render_html_report.py"), "--dir", d],
            "reference": "references/audit-template.md",
        })
    steps.append({
        "id": "validate",
        "requires_file": None,
        "argv": [sys.executable, str(SCRIPTS_DIR / "validate_deliverables.py"), "--dir", d, "--mode", mode],
        "reference": "references/vertical-playbooks.md" if vertical else "references/modes.md",
    })
    return steps


def init_audit(
    mode: str,
    raw_url: str,
    vertical: str | None = None,
    out_dir: str | None = None,
    allow_outside: bool = False,
) -> dict[str, Any]:
    url = _net.normalize_url(raw_url)
    host = (urllib.parse.urlparse(url).hostname or "site").lower()
    domain_key = dm.clean_domain_key({"canonical_domain_key": host, "input_url": url})
    today = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d")
    audit_dir = Path(out_dir) if out_dir else Path("audits") / f"{domain_key}-{today}"

    deliverables = list(vd.REQUIRED_FILES_BY_MODE.get(mode, ()))
    if mode == "weekly" and "drift-report.md" not in deliverables:
        deliverables.append("drift-report.md")

    manifest = _contracts.wrap_artifact(
        "manifest",
        {
            "mode": mode,
            "url": url,
            "domain": domain_key,
            "vertical": vertical,
            "created_at_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "audit_dir": str(audit_dir),
            "expected_deliverables": deliverables,
            "steps": _expected_steps(mode, url, audit_dir, vertical=vertical),
            "artifact_hashes": {},
            "authorizations": {},
        },
    )
    _audit_io.write_confined(
        audit_dir / "audit-manifest.json",
        json.dumps(manifest, indent=2) + "\n",
        allow_outside=allow_outside,
    )
    return manifest


def compute_status(audit_dir: Path) -> dict[str, Any]:
    manifest_path = audit_dir / "audit-manifest.json"
    manifest = _audit_io.load_json(manifest_path)
    expected = manifest.get("expected_deliverables") or []
    present: list[str] = []
    missing: list[str] = []
    tampered: list[str] = []
    recorded_hashes: dict[str, str] = manifest.get("artifact_hashes") or {}

    for rel in expected:
        fp = audit_dir / rel
        if fp.is_file():
            present.append(rel)
            if rel in recorded_hashes and _sha256_file(fp) != recorded_hashes[rel]:
                tampered.append(rel)
        else:
            missing.append(rel)

    return {
        "mode": manifest.get("mode"),
        "domain": manifest.get("domain"),
        "present": present,
        "missing": missing,
        "tampered": tampered,
        "ready_to_finalize": len(missing) == 0,
    }


def next_step(audit_dir: Path) -> dict[str, Any]:
    manifest = _audit_io.load_json(audit_dir / "audit-manifest.json")
    for step in manifest.get("steps") or []:
        req = step.get("requires_file")
        if req is None or not (audit_dir / req).is_file():
            return {
                "step_id": step["id"],
                "argv": step["argv"],
                "reference": step.get("reference"),
            }
    return {"step_id": "done", "argv": [], "reference": None}


def refresh_hashes(audit_dir: Path, allow_outside: bool = False) -> dict[str, str]:
    manifest_path = audit_dir / "audit-manifest.json"
    manifest = _audit_io.load_json(manifest_path)
    hashes: dict[str, str] = {}
    for rel in manifest.get("expected_deliverables") or []:
        fp = audit_dir / rel
        if fp.is_file():
            hashes[rel] = _sha256_file(fp)
    manifest["artifact_hashes"] = hashes
    _audit_io.write_confined(manifest_path, json.dumps(manifest, indent=2) + "\n", allow_outside=allow_outside)
    return hashes


def finalize_audit(audit_dir: Path, allow_outside: bool = False) -> int:
    manifest = _audit_io.load_json(audit_dir / "audit-manifest.json")
    mode = str(manifest.get("mode") or "review")

    if (audit_dir / "preflight.json").is_file():
        s_argv = [
            sys.executable,
            str(SCRIPTS_DIR / "score_audit.py"),
            str(audit_dir / "preflight.json"),
            "--out",
            str(audit_dir / "scorecard.json"),
            "--markdown",
            str(audit_dir / "scorecard.md"),
        ]
        if (audit_dir / "site-crawl.json").is_file():
            s_argv += ["--crawl", str(audit_dir / "site-crawl.json")]
        if (audit_dir / "schema-report.json").is_file():
            s_argv += ["--schema-report", str(audit_dir / "schema-report.json")]
        if (audit_dir / "psi.json").is_file():
            s_argv += ["--psi", str(audit_dir / "psi.json")]
        subprocess.run(s_argv, check=False)

    if mode in ("full", "page") or (audit_dir / "client-audit.md").is_file():
        subprocess.run(
            [sys.executable, str(SCRIPTS_DIR / "render_html_report.py"), "--dir", str(audit_dir)],
            check=False,
        )

    refresh_hashes(audit_dir, allow_outside=allow_outside)
    val = subprocess.run(
        [sys.executable, str(SCRIPTS_DIR / "validate_deliverables.py"), "--dir", str(audit_dir), "--mode", mode],
        check=False,
    )
    return int(val.returncode)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Manifest-driven audit orchestrator (argv-only, zero dependencies).")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_init = sub.add_parser("init", help="Create audit directory and audit-manifest.json")
    p_init.add_argument("--mode", choices=("prospect", "call", "weekly", "review", "full", "page"), required=True)
    p_init.add_argument("--url", required=True)
    p_init.add_argument("--vertical", default=None)
    p_init.add_argument("--dir", default=None)
    p_init.add_argument("--allow-outside", action="store_true")

    p_next = sub.add_parser("next", help="Print the exact next command with resolved paths")
    p_next.add_argument("--dir", required=True)

    p_status = sub.add_parser("status", help="List present, missing, and hash-tampered deliverables")
    p_status.add_argument("--dir", required=True)

    p_fin = sub.add_parser("finalize", help="Run score, render, hash refresh, and validate")
    p_fin.add_argument("--dir", required=True)
    p_fin.add_argument("--allow-outside", action="store_true")

    args = ap.parse_args(argv)
    if args.cmd == "init":
        print(json.dumps(init_audit(args.mode, args.url, vertical=args.vertical, out_dir=args.dir, allow_outside=args.allow_outside), indent=2))
        return _audit_io.EXIT_OK
    if args.cmd == "next":
        print(json.dumps(next_step(Path(args.dir)), indent=2))
        return _audit_io.EXIT_OK
    if args.cmd == "status":
        print(json.dumps(compute_status(Path(args.dir)), indent=2))
        return _audit_io.EXIT_OK
    if args.cmd == "finalize":
        return finalize_audit(Path(args.dir), allow_outside=args.allow_outside)
    return _audit_io.EXIT_BAD_INPUT


if __name__ == "__main__":
    sys.exit(main())
