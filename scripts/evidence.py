#!/usr/bin/env python3
"""Evidence ledger (evidence.jsonl) enforcing grounded [VERIFIED] claims with untrusted-excerpt safety."""

import argparse
import datetime
import json
import re
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _audit_io  # noqa: E402

VALID_TAGS = frozenset({"VERIFIED", "INFERRED", "REQUIRES ACCESS"})
MAX_EXCERPT_CHARS = 300
_CTRL_RE = re.compile(r"[\x00-\x1f\x7f]")


def sanitize_excerpt(raw: str | None) -> str:
    """Strip control characters and cap excerpt length so untrusted page text stays pure data."""
    if not raw:
        return ""
    cleaned = _CTRL_RE.sub(" ", str(raw))
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned[:MAX_EXCERPT_CHARS]


def resolve_json_pointer(doc: Any, pointer: str) -> tuple[bool, Any]:
    """Minimal RFC 6901 JSON pointer resolver (e.g., '/homepage_trace/final_status')."""
    if pointer in ("", "/"):
        return True, doc
    if not pointer.startswith("/"):
        return False, None
    curr = doc
    for raw_tok in pointer.lstrip("/").split("/"):
        tok = raw_tok.replace("~1", "/").replace("~0", "~")
        if isinstance(curr, dict) and tok in curr:
            curr = curr[tok]
        elif isinstance(curr, list):
            try:
                idx = int(tok)
                curr = curr[idx]
            except (ValueError, IndexError):
                return False, None
        else:
            return False, None
    return True, curr


def add_entry(
    ledger_path: Path,
    entry_id: str,
    claim: str,
    tag: str,
    artifact: str | None = None,
    pointer: str | None = None,
    url: str | None = None,
    excerpt: str | None = None,
    no_excerpts: bool = False,
    allow_outside: bool = False,
) -> dict[str, Any]:
    norm_tag = tag.strip().upper()
    if norm_tag not in VALID_TAGS:
        raise ValueError(f"Invalid tag `{tag}`; allowed: {sorted(VALID_TAGS)}")
    source: dict[str, str] = {}
    if artifact:
        source["artifact"] = artifact
    if pointer:
        source["pointer"] = pointer
    if url:
        source["url"] = url
    rec: dict[str, Any] = {
        "id": entry_id,
        "claim": claim.strip(),
        "tag": norm_tag,
        "source": source,
        "observed_at": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "excerpt": "" if no_excerpts else sanitize_excerpt(excerpt),
    }
    existing = ledger_path.read_text(encoding="utf-8") if ledger_path.is_file() else ""
    content = existing + json.dumps(rec, ensure_ascii=False) + "\n"
    _audit_io.write_confined(ledger_path, content, allow_outside=allow_outside)
    return rec


def validate_ledger(audit_dir: Path, ledger_path: Path | None = None) -> dict[str, Any]:
    lp = ledger_path if ledger_path is not None else audit_dir / "evidence.jsonl"
    errors: list[str] = []
    counts = {"VERIFIED": 0, "INFERRED": 0, "REQUIRES ACCESS": 0}
    if not lp.is_file():
        return {"passed": False, "errors": [f"Missing evidence ledger: {lp}"], "counts": counts}

    entries: list[dict[str, Any]] = []
    for ln_no, raw in enumerate(lp.read_text(encoding="utf-8").splitlines(), 1):
        if not raw.strip():
            continue
        try:
            obj = json.loads(raw)
        except json.JSONDecodeError as e:
            errors.append(f"Line {ln_no}: invalid JSON ({e})")
            continue
        if not isinstance(obj, dict):
            errors.append(f"Line {ln_no}: entry must be a JSON object")
            continue
        entries.append(obj)

    for obj in entries:
        eid = str(obj.get("id") or "?")
        tag = str(obj.get("tag") or "").upper()
        if tag not in VALID_TAGS:
            errors.append(f"{eid}: invalid tag `{tag}`")
            continue
        counts[tag] += 1
        if tag == "VERIFIED":
            src = obj.get("source") or {}
            art = src.get("artifact")
            ptr = src.get("pointer")
            if not art:
                errors.append(f"{eid}: VERIFIED entry missing `source.artifact`")
                continue
            art_path = audit_dir / art
            if not art_path.is_file():
                errors.append(f"{eid}: VERIFIED artifact not found: `{art}`")
                continue
            if ptr is not None:
                try:
                    art_doc = json.loads(art_path.read_text(encoding="utf-8"))
                except Exception as e:
                    errors.append(f"{eid}: failed parsing `{art}` ({e})")
                    continue
                ok, _val = resolve_json_pointer(art_doc, str(ptr))
                if not ok:
                    errors.append(f"{eid}: JSON pointer `{ptr}` not found in `{art}`")

    return {
        "passed": len(errors) == 0,
        "errors": errors,
        "counts": counts,
        "summary_line": f"{counts['VERIFIED']} verified, {counts['INFERRED']} inferred, {counts['REQUIRES ACCESS']} requires access",
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Append and validate grounded evidence.jsonl entries.")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_add = sub.add_parser("add", help="Append an evidence entry")
    p_add.add_argument("--dir", required=True)
    p_add.add_argument("--id", required=True)
    p_add.add_argument("--claim", required=True)
    p_add.add_argument("--tag", required=True, choices=sorted(VALID_TAGS))
    p_add.add_argument("--artifact", default=None)
    p_add.add_argument("--pointer", default=None)
    p_add.add_argument("--url", default=None)
    p_add.add_argument("--excerpt", default=None)
    p_add.add_argument("--no-excerpts", action="store_true")
    p_add.add_argument("--allow-outside", action="store_true")

    p_val = sub.add_parser("validate", help="Validate evidence.jsonl against audit artifacts")
    p_val.add_argument("--dir", required=True)

    args = ap.parse_args(argv)
    if args.cmd == "add":
        rec = add_entry(
            Path(args.dir) / "evidence.jsonl",
            args.id,
            args.claim,
            args.tag,
            artifact=args.artifact,
            pointer=args.pointer,
            url=args.url,
            excerpt=args.excerpt,
            no_excerpts=args.no_excerpts,
            allow_outside=args.allow_outside,
        )
        print(json.dumps(rec, indent=2))
        return _audit_io.EXIT_OK
    res = validate_ledger(Path(args.dir))
    print(json.dumps(res, indent=2))
    return _audit_io.EXIT_OK if res["passed"] else _audit_io.EXIT_GATE_FAILED


if __name__ == "__main__":
    sys.exit(main())
