"""Single runtime version helper (reads pyproject.toml when present, fallback constant)."""

from pathlib import Path

FALLBACK_VERSION = "4.2.0"


def get_version() -> str:
    pyproject = Path(__file__).resolve().parent.parent / "pyproject.toml"
    if pyproject.is_file():
        try:
            import tomllib

            data = tomllib.loads(pyproject.read_text(encoding="utf-8"))
            ver = (data.get("project") or {}).get("version")
            if isinstance(ver, str) and ver.strip():
                return ver.strip()
        except Exception:
            pass
    return FALLBACK_VERSION


VERSION = get_version()
