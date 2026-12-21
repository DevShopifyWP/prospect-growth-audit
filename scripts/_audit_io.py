"""Shared JSON I/O, path-confined writes, and standardized CLI exit codes."""

import json
import sys
from pathlib import Path
from typing import Any

EXIT_OK = 0
EXIT_GATE_FAILED = 1
EXIT_BAD_INPUT = 2
EXIT_BLOCKED = 3


def emit_error(code: int, message: str, path: str | Path | None = None) -> None:
    payload: dict[str, Any] = {"error": message, "exit_code": code}
    if path is not None:
        payload["path"] = str(path)
    print(json.dumps(payload), file=sys.stderr)


def load_json(path: str | Path) -> Any:
    """Load UTF-8 JSON file, exiting with EXIT_BAD_INPUT (2) and structured stderr error on failure."""
    p = Path(path)
    if not p.is_file():
        emit_error(EXIT_BAD_INPUT, f"File not found: {p}", p)
        raise SystemExit(EXIT_BAD_INPUT)
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError, UnicodeDecodeError) as e:
        emit_error(EXIT_BAD_INPUT, f"Failed to parse JSON: {e}", p)
        raise SystemExit(EXIT_BAD_INPUT)


def write_confined(
    path: str | Path,
    content: str,
    root: Path | None = None,
    allow_outside: bool = False,
) -> Path:
    """Write text safely; refuses paths escaping ``root`` (default: ``audits/``) unless ``allow_outside=True``."""
    target = Path(path).resolve()
    base = (root if root is not None else Path("audits")).resolve()
    if not allow_outside and not target.is_relative_to(base):
        emit_error(EXIT_BLOCKED, f"Refused write outside confined root `{base}`: {target}", target)
        raise SystemExit(EXIT_BLOCKED)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")
    return target
