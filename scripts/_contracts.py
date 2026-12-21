"""Artifact schema envelopes, TypedDict contracts, and version compatibility checks."""

from typing import Any, TypedDict

from _version import VERSION

CURRENT_SCHEMA_VERSION = 2


class GeneratorInfo(TypedDict):
    name: str
    version: str


class ArtifactEnvelope(TypedDict, total=False):
    artifact: str
    schema_version: int
    generator: GeneratorInfo


class PreflightContract(ArtifactEnvelope, total=False):
    input_url: str
    canonical_domain_key: str
    user_agent_used: str
    platform_detected: str | None
    homepage_trace: dict[str, Any]
    host_variant_matrix: list[dict[str, Any]]
    tls_check: dict[str, Any]
    robots_txt: dict[str, Any]
    sitemap_check: dict[str, Any]
    homepage_html_quick_scan: dict[str, Any]


class CrawlContract(ArtifactEnvelope, total=False):
    summary: dict[str, Any]
    issues: dict[str, list[Any]]
    pages: list[dict[str, Any]]


class ScorecardContract(ArtifactEnvelope, total=False):
    domain: str
    rubric_version: str
    overall_score: float | None
    provisional: bool
    grade: str
    pillars: dict[str, dict[str, Any]]
    checks: list[dict[str, Any]]


class DriftSnapshotContract(ArtifactEnvelope, total=False):
    snapshot_date: str
    final_status: int | None
    degraded: bool
    overall_score: float | None
    rubric_version: str | None


def wrap_artifact(kind: str, payload: dict[str, Any], schema_version: int = CURRENT_SCHEMA_VERSION) -> dict[str, Any]:
    """Attach standard artifact envelope fields without mutating caller's dict."""
    out: dict[str, Any] = {
        "artifact": kind,
        "schema_version": int(schema_version),
        "generator": {"name": "prospect-growth-audit", "version": VERSION},
    }
    out.update(payload)
    return out


def require_artifact(
    obj: Any,
    kind: str,
    min_version: int = 1,
) -> tuple[bool, list[str]]:
    """Validate artifact envelope shape and minimum schema version.

    Unversioned legacy v1 artifacts return ``(True, [warning])`` so callers remain
    backward-compatible while explicitly warning about missing envelope metadata.
    """
    warnings: list[str] = []
    if not isinstance(obj, dict):
        return False, [f"Expected JSON object for artifact `{kind}`, got {type(obj).__name__}."]
    raw_kind = obj.get("artifact")
    raw_ver = obj.get("schema_version")
    if raw_ver is None:
        warnings.append(f"Legacy unversioned `{kind}` artifact (missing `schema_version`; treated as v1).")
        return min_version <= 1, warnings
    if raw_kind is not None and raw_kind != kind:
        return False, [f"Artifact kind mismatch: expected `{kind}`, got `{raw_kind}`."]
    if not isinstance(raw_ver, int) or isinstance(raw_ver, bool):
        return False, [f"Invalid `schema_version` on `{kind}`: {raw_ver!r}."]
    if raw_ver < min_version:
        return False, [f"Artifact `{kind}` schema_version {raw_ver} is older than required minimum {min_version}."]
    return True, warnings
