#!/usr/bin/env python3
"""Deterministic quality gate for client-audit.md, cold-email.md, private-brief.md, and reply-notes.md."""

import argparse
import json
import os
import re
import sys
from pathlib import Path

EMOJI_PATTERN = re.compile(
    "[\U0001F300-\U0001FAFF\U00002700-\U000027BF\U00002600-\U000026FF]",
    flags=re.UNICODE,
)

EM_DASH = "\u2014"

LEAKED_INTERNAL_TERMS = [
    r"\bplaywright\b",
    r"\bchrome devtools\b",
    r"\bdevtools mcp\b",
    r"\bmcp\b",
    r"\bpreflight_check\.py\b",
    r"\bvalidate_deliverables\.py\b",
    r"\bfit gate\b",
    r"\bprivate internal brief\b",
    r"\blead score\b",
    r"\bretainer pricing\b",
    r"\bevidence-log\.md\b",
    r"\bpreflight\.json\b",
    r"\bcold-email\.md\b",
    r"\bprivate-brief\.md\b",
    r"\breply-notes\.md\b",
    r"\[verified\]",
    r"\[inferred\]",
    r"\[requires access\]",
]

AUDIT_PLACEHOLDER_PATTERNS = [
    r"\bTBD\b",
    r"\bTODO\b",
    r"\[insert\b",
    r"\[placeholder\b",
    r"\[client name\b",
]

AUDIT_ANTI_MYTH_PATTERNS = [
    (r"llms\.txt.{0,35}\b(required|mandatory|essential for google|boosts? google)\b", "Do not claim llms.txt is required for Google Search."),
    (r"\be-e-a-t\s+score\b", "Do not describe E-E-A-T as a numeric score."),
    (r"\b(geo|aeo)\s+(schema|markup)\b.{0,35}\b(required|mandatory)\b", "Do not claim GEO/AEO markup is mandatory for Google."),
    (r"\bguarantee(d|s)?\s+(#1|first[- ]page|top)\s+ranking", "Do not guarantee search rankings."),
]

NEGATION_PREFIX_RE = re.compile(
    r"\b(no|not|never|neither|nor|without|don't|do not|does not|doesn't|isn't|aren't|is not|are not)\b",
    flags=re.IGNORECASE,
)

MANDATORY_AUDIT_SECTIONS = [
    (1, r"executive summary"),
    (2, r"business\s*&\s*buyer context"),
    (3, r"search visibility"),
    (4, r"competitor comparison"),
    (5, r"technical seo"),
    (6, r"on-page seo"),
    (7, r"ui/ux|cro|conversion"),
    (9, r"search evolution readiness"),
    (10, r"90-day roadmap|roadmap"),
]

EMAIL_BANNED_PHRASES = [
    "i hope you're doing well",
    "i hope you are doing well",
    "hope this finds you well",
    "i came across your website",
    "your website looks great",
    "i wanted to introduce my company",
    "we are a leading",
    "i can guarantee",
    "guarantee more traffic",
    "guarantee rankings",
    "unlock your website",
    "unlock your full potential",
    "i noticed several seo issues",
    "competitors are stealing your customers",
    "book a quick call",
    "schedule a call",
    "15-minute call",
    "30-minute call",
    "seo retainer",
    "monthly retainer",
    "our agency",
    "my agency",
    "skyrocket",
    "game-changer",
    "game changer",
    "elevate your online presence",
    "take your business to the next level",
    "delve into",
    "calendly",
    "cal.com",
    "hubspot.com/meetings",
]

EMAIL_URL_PATTERN = re.compile(r"(https?://\S+|\[[^\]]+\]\(https?://[^)]+\))", flags=re.IGNORECASE)
ALLOWED_PLACEHOLDERS = {"[name]", "[first name]", "[your name]"}
BRACKET_PATTERN = re.compile(r"\[[^\]\n]{1,40}\]")

AI_WRITING_TELLS = [
    "delve",
    "leverage",
    "utilise",
    "utilize",
    "facilitate",
    "foster",
    "bolster",
    "underscore",
    "pivotal",
    "crucial",
    "vital",
    "transformative",
    "cutting-edge",
    "groundbreaking",
    "seamless",
    "holistic",
    "furthermore",
    "moreover",
    "notwithstanding",
    "that being said",
    "at its core",
    "it is worth noting that",
    "tapestry",
]


def find_ai_tells(text: str) -> list[str]:
    low = text.lower()
    hits = []
    for term in AI_WRITING_TELLS:
        if re.search(rf"\b{re.escape(term)}\b", low):
            hits.append(term)
    return hits


def check_common(text: str, label: str) -> list[str]:
    errors = []
    if EM_DASH in text:
        errors.append(f"{label}: Contains forbidden em dash character.")
    if EMOJI_PATTERN.search(text):
        errors.append(f"{label}: Contains forbidden emoji character.")
    for pattern in LEAKED_INTERNAL_TERMS:
        if re.search(pattern, text, flags=re.IGNORECASE):
            errors.append(f"{label}: Leaked internal/tool term matching `{pattern}`.")
    return errors


REQUIRED_FILES_BY_MODE = {
    "full": ("client-audit.md", "site-crawl.json", "scorecard.json", "schema-report.json", "audit-report.html"),
    "page": ("page-audit.md", "scorecard.json", "schema-report.json", "audit-report.html"),
    "prospect": ("client-audit.md", "cold-email.md", "reply-notes.md", "scorecard.json"),
    "call": ("call-summary.md", "scorecard.json"),
    "weekly": ("scorecard.json",),
    "review": ("client-audit.md", "scorecard.json"),
}


def strip_html_visible_text(raw_html: str) -> str:
    """Extract visible text from HTML (drop script/style blocks and tags) for privacy-wall checks."""
    cleaned = re.sub(r"<(script|style)\b[^>]*>.*?</\1>", " ", raw_html, flags=re.IGNORECASE | re.DOTALL)
    cleaned = re.sub(r"<[^>]+>", " ", cleaned)
    return re.sub(r"\s+", " ", cleaned)


def validate_audit(text: str, require_sections: bool = True) -> tuple[list[str], list[str], dict]:
    errors = check_common(text, "client-audit.md")
    warnings: list[str] = []

    for pat in AUDIT_PLACEHOLDER_PATTERNS:
        if re.search(pat, text, flags=re.IGNORECASE):
            errors.append(f"client-audit.md: Contains unresolved placeholder matching `{pat}`.")

    for pat, msg in AUDIT_ANTI_MYTH_PATTERNS:
        for m in re.finditer(pat, text, flags=re.IGNORECASE):
            # Ignore explicit negations within the same clause (e.g., "No ... llms.txt files are required").
            line_start = text.rfind("\n", 0, m.start()) + 1
            clause_start = max(line_start, text.rfind(".", line_start, m.start()) + 1, m.start() - 90)
            prefix = text[clause_start : m.end()]
            if not NEGATION_PREFIX_RE.search(prefix):
                errors.append(f"client-audit.md: Anti-myth violation: {msg}")
                break

    headings = [ln.strip().lower() for ln in text.splitlines() if ln.strip().startswith("## ")]
    missing_sections = []
    for num, pat in MANDATORY_AUDIT_SECTIONS:
        if not any(re.search(pat, h) for h in headings):
            missing_sections.append(num)
    if missing_sections:
        msg = f"client-audit.md: Missing required section heading(s): {missing_sections} (verify 10-section spec; Section 8 is conditional)."
        if require_sections:
            errors.append(msg)
        else:
            warnings.append(msg)

    for required_field in ("Affected URL", "Business Impact", "Recommended Fix", "Priority"):
        if required_field.lower() not in text.lower():
            warnings.append(f"client-audit.md: Expected finding label `{required_field}` not found.")

    ai_tells = find_ai_tells(text)
    if len(ai_tells) >= 4:
        warnings.append(
            f"client-audit.md: Heavy AI-style phrasing ({len(ai_tells)} tells: {', '.join(ai_tells[:8])}); consider plainer wording."
        )

    words = len(re.findall(r"\b[\w'-]+\b", text))
    return errors, warnings, {"word_count": words, "h2_count": len(headings), "ai_tell_count": len(ai_tells)}


def parse_agency_terms(agency_name: str | None = None) -> list[str]:
    """Build normalized agency terms to block from client-facing outreach."""
    raw = agency_name if agency_name is not None else os.environ.get("AUDIT_AGENCY_NAME", "")
    terms = []
    for part in re.split(r"[,;]", raw):
        clean = part.strip().lower()
        if clean:
            terms.append(clean)
    return terms


FOOTER_OPT_OUT_RE = re.compile(
    r'(unsubscribe|opt\s+out|reply\s+["\']stop["\']|(?:don\'t|do\s+not)\s+want[^.\n]*emails)',
    flags=re.IGNORECASE,
)


def validate_email(
    text: str,
    agency_terms: list[str] | None = None,
    require_footer: bool = False,
) -> tuple[list[str], list[str], dict]:
    errors = check_common(text, "cold-email.md")
    warnings: list[str] = []
    lines = [ln.rstrip() for ln in text.strip().splitlines()]

    subject_line = None
    body_lines: list[str] = []
    footer_lines: list[str] = []
    in_footer = False
    for ln in lines:
        if subject_line is None and not in_footer and ln.lower().startswith("subject:"):
            subject_line = ln.split(":", 1)[1].strip()
            continue
        if ln.strip().startswith("```"):
            continue
        if not in_footer and ln.strip() == "--":
            in_footer = True
            continue
        if in_footer:
            footer_lines.append(ln)
        else:
            body_lines.append(ln)

    if not subject_line:
        errors.append("cold-email.md: Missing `Subject:` line.")
    else:
        subj_words = len(subject_line.split())
        if subj_words < 2 or subj_words > 8:
            errors.append(f"cold-email.md: Subject line has {subj_words} words (target 3 to 6 words).")
        if re.match(r"^(re|fwd|fw)\s*:", subject_line, flags=re.IGNORECASE):
            errors.append("cold-email.md: Fake thread prefix (`Re:`/`Fwd:`) is forbidden.")
        if "!" in subject_line or "$" in subject_line:
            errors.append("cold-email.md: Subject line contains spam-trigger punctuation (`!` or `$`).")

    body_text = "\n".join(body_lines).strip()
    words = re.findall(r"\b[\w'-]+\b", body_text)
    word_count = len(words)

    if word_count < 70 or word_count > 105:
        errors.append(f"cold-email.md: Body word count is {word_count} (must be between 70 and 105 words).")

    if EMAIL_URL_PATTERN.search(body_text):
        errors.append("cold-email.md: Contains full URL or markdown link (zero links in cold email 1 for deliverability).")

    for ln in body_lines:
        if re.match(r"^\s*([-*+]|\d+\.)\s+", ln):
            errors.append(f"cold-email.md: Contains bullet or numbered list line: `{ln.strip()}`")

    for br in BRACKET_PATTERN.findall(body_text):
        if br.lower() not in ALLOWED_PLACEHOLDERS:
            errors.append(f"cold-email.md: Contains unexpected bracketed text `{br}`.")
        else:
            warnings.append(f"cold-email.md: Unfilled placeholder `{br}` (replace before sending).")

    lower_full = text.lower()
    for phrase in list(EMAIL_BANNED_PHRASES) + (agency_terms or []):
        if phrase in lower_full:
            errors.append(f"cold-email.md: Contains banned phrase `{phrase}`.")

    # AI-writing tells (advisory warning for crisp human voice)
    email_tells = find_ai_tells(body_text)
    if email_tells:
        warnings.append(f"cold-email.md: AI-style phrasing detected ({', '.join(email_tells)}); consider plainer words.")

    # Sentence length check (advisory warning)
    sentences = [s.strip() for s in re.split(r"[.!?]+", body_text) if s.strip()]
    long_sentences = [len(re.findall(r"\b[\w'-]+\b", s)) for s in sentences if len(re.findall(r"\b[\w'-]+\b", s)) > 28]
    if long_sentences:
        warnings.append(f"cold-email.md: Contains {len(long_sentences)} sentence(s) over 28 words (max {max(long_sentences)}).")

    if require_footer:
        footer_text = "\n".join(footer_lines).strip()
        if not FOOTER_OPT_OUT_RE.search(footer_text):
            errors.append(
                "cold-email.md: Missing opt-out sentence in footer (after `--` line)."
            )
        has_address = any(
            ("[postal address]" in ln.lower()) or (re.search(r"\d", ln) and "," in ln)
            for ln in footer_lines
            if ln.strip()
        )
        if not has_address:
            errors.append(
                "cold-email.md: Missing postal address line in footer (after `--` line; include street/city or `[Postal Address]`)."
            )

    return errors, warnings, {"subject": subject_line, "body_word_count": word_count}


def validate_reply_notes(text: str, agency_terms: list[str] | None = None) -> tuple[list[str], list[str], dict]:
    errors = check_common(text, "reply-notes.md")
    warnings: list[str] = []
    words = len(re.findall(r"\b[\w'-]+\b", text))
    if words < 120 or words > 360:
        errors.append(f"reply-notes.md: Word count is {words} (target 150 to 320 words).")
    lower_full = text.lower()
    for phrase in ["monthly retainer", "seo retainer", "our agency", "my agency"] + (agency_terms or []):
        if phrase in lower_full:
            errors.append(f"reply-notes.md: Contains agency pitch term `{phrase}`.")
    reply_tells = find_ai_tells(text)
    if reply_tells:
        warnings.append(f"reply-notes.md: AI-style phrasing detected ({', '.join(reply_tells)}); consider plainer words.")
    return errors, warnings, {"word_count": words}


def validate_private_brief(text: str) -> tuple[list[str], list[str], dict]:
    errors: list[str] = []
    warnings: list[str] = []
    words = len(re.findall(r"\b[\w'-]+\b", text))
    if words > 300:
        errors.append(f"private-brief.md: Word count is {words} (must stay compact, target under 250 words).")
    elif words > 250:
        warnings.append(f"private-brief.md: Word count is {words} (slightly over 250-word target).")
    for field in ("Fit Verdict", "Outreach Angle"):
        if field.lower() not in text.lower():
            warnings.append(f"private-brief.md: Expected field `{field}` not found.")
    return errors, warnings, {"word_count": words}


def validate_call_summary(text: str) -> tuple[list[str], list[str], dict]:
    errors = check_common(text, "call-summary.md")
    warnings: list[str] = []
    words = len(re.findall(r"\b[\w'-]+\b", text))
    if words > 480:
        errors.append(f"call-summary.md: Word count is {words} (keep first-call brief <= 450 words).")
    elif words > 450:
        warnings.append(f"call-summary.md: Word count is {words} (slightly over 450-word target).")
    low = text.lower()
    if not any(tok in low for tok in ("rubric", "not a google ranking", "measured")):
        warnings.append("call-summary.md: Missing rubric/coverage honesty note (explain score is measured checklist rubric).")
    return errors, warnings, {"word_count": words}


def validate_scorecard(raw_text: str) -> tuple[list[str], list[str], dict]:
    errors: list[str] = []
    warnings: list[str] = []
    try:
        data = json.loads(raw_text)
    except Exception as e:
        return [f"scorecard.json: Invalid JSON ({e})."], warnings, {}
    sc = data.get("overall_score")
    if sc is not None and (not isinstance(sc, (int, float)) or sc < 0 or sc > 100):
        errors.append(f"scorecard.json: overall_score out of 0-100 range ({sc}).")
    if not data.get("coverage"):
        errors.append("scorecard.json: Missing `coverage` field.")
    if not data.get("rubric_disclaimer"):
        errors.append("scorecard.json: Missing `rubric_disclaimer` field.")
    return errors, warnings, {"overall_score": sc, "coverage": data.get("coverage")}


def validate_schema_jsonld(raw_text: str) -> tuple[list[str], list[str], dict]:
    errors: list[str] = []
    warnings: list[str] = []
    cleaned = re.sub(r"^\s*<script[^>]*>|</script>\s*$", "", raw_text.strip(), flags=re.IGNORECASE)
    try:
        data = json.loads(cleaned)
    except Exception as e:
        return [f"schema-fixes.jsonld: Invalid JSON-LD syntax ({e})."], warnings, {}

    nodes = data if isinstance(data, list) else [data]
    types_found: list[str] = []
    for n in nodes:
        if not isinstance(n, dict):
            errors.append("schema-fixes.jsonld: Top-level entries must be JSON objects.")
            continue
        ctx = str(n.get("@context", "")).lower()
        if "schema.org" not in ctx:
            errors.append("schema-fixes.jsonld: Missing `@context` referencing schema.org.")
        t = n.get("@type")
        if t:
            types_found.append(str(t))
        elif "@graph" not in n:
            errors.append("schema-fixes.jsonld: Missing `@type` or `@graph`.")

    low = cleaned.lower()
    for bad in ("todo", "tbd", "replace_me", "example.com"):
        if re.search(rf"\b{re.escape(bad)}\b", low):
            errors.append(f"schema-fixes.jsonld: Contains placeholder value `{bad}`.")
    if "aggregaterating" in low or "reviewcount" in low:
        warnings.append("schema-fixes.jsonld: Contains rating fields — confirm every value matches visible, verified reviews on the live page.")
    return errors, warnings, {"types": types_found}


def main() -> int:
    ap = argparse.ArgumentParser(description="Validate prospect-growth-audit deliverables across modes.")
    ap.add_argument("audit_path", nargs="?", help="Path to client-audit.md (required for prospect/review)")
    ap.add_argument("email_path", nargs="?", help="Path to cold-email.md (required for prospect mode)")
    ap.add_argument("--dir", help="Audit folder path (auto-discovers mode files inside)")
    ap.add_argument("--mode", choices=("prospect", "call", "weekly", "review", "full", "page"), default="prospect")
    ap.add_argument("--brief", help="Optional path to private-brief.md")
    ap.add_argument("--reply", help="Optional path to reply-notes.md")
    ap.add_argument("--call-summary", help="Optional path to call-summary.md")
    ap.add_argument("--scorecard", help="Optional path to scorecard.json")
    ap.add_argument("--schema", help="Optional path to schema-fixes.jsonld")
    ap.add_argument(
        "--agency-name",
        default=None,
        help="Optional comma-separated agency name(s) to block from outreach (or set AUDIT_AGENCY_NAME).",
    )
    ap.add_argument(
        "--require-footer",
        action="store_true",
        help="Require opt-out sentence and postal address line in cold-email.md footer after `--`.",
    )
    args = ap.parse_args()
    agency_terms = parse_agency_terms(args.agency_name)

    base_dir = Path(args.dir) if args.dir else (Path(args.audit_path).parent if args.audit_path else None)
    if base_dir is None:
        print(json.dumps({"error": "Provide <client-audit.md> <cold-email.md> or --dir <audit-folder>."}))
        return 1

    all_errors: list[str] = []
    all_warnings: list[str] = []
    report: dict = {"mode": args.mode, "passed": False}

    audit_path = Path(args.audit_path) if args.audit_path else base_dir / "client-audit.md"
    email_path = Path(args.email_path) if args.email_path else base_dir / "cold-email.md"

    required_files = list(REQUIRED_FILES_BY_MODE.get(args.mode, ()))
    manifest_path = base_dir / "audit-manifest.json"
    if manifest_path.is_file():
        try:
            manifest_data = json.loads(manifest_path.read_text(encoding="utf-8"))
            if isinstance(manifest_data.get("expected_deliverables"), list) and manifest_data["expected_deliverables"]:
                required_files = [str(x) for x in manifest_data["expected_deliverables"]]
        except Exception as e:
            all_errors.append(f"audit-manifest.json: Invalid JSON ({e}).")

    for req_name in required_files:
        if not (base_dir / req_name).exists():
            msg = f"Missing required file for mode `{args.mode}`: {base_dir / req_name}"
            if req_name == "client-audit.md" and args.audit_path and Path(args.audit_path).exists():
                continue
            if req_name == "cold-email.md" and args.email_path and Path(args.email_path).exists():
                continue
            if req_name == "scorecard.json" and args.scorecard and Path(args.scorecard).exists():
                continue
            if req_name == "reply-notes.md" and args.reply and Path(args.reply).exists():
                continue
            if req_name == "call-summary.md" and args.call_summary and Path(args.call_summary).exists():
                continue
            if msg not in all_errors:
                all_errors.append(msg)

    if args.mode in ("prospect", "review", "full"):
        if audit_path.exists():
            ae, aw, ast = validate_audit(audit_path.read_text(encoding="utf-8"), require_sections=True)
            all_errors.extend(ae)
            all_warnings.extend(aw)
            report["audit_stats"] = ast

    if args.mode == "page":
        page_path = base_dir / "page-audit.md"
        if page_path.exists():
            pe = check_common(page_path.read_text(encoding="utf-8"), "page-audit.md")
            all_errors.extend(pe)
            report["page_audit_stats"] = {"word_count": len(re.findall(r"\b[\w'-]+\b", page_path.read_text(encoding="utf-8")))}

    crawl_path = base_dir / "site-crawl.json"
    if crawl_path.exists():
        try:
            cdata = json.loads(crawl_path.read_text(encoding="utf-8"))
            report["site_crawl_stats"] = cdata.get("summary", {})
        except Exception as e:
            all_errors.append(f"site-crawl.json: Invalid JSON ({e}).")

    if args.mode == "prospect":
        if email_path.exists():
            ee, ew, est = validate_email(
                email_path.read_text(encoding="utf-8"),
                agency_terms=agency_terms,
                require_footer=args.require_footer,
            )
            all_errors.extend(ee)
            all_warnings.extend(ew)
            report["email_stats"] = est

    brief_path = Path(args.brief) if args.brief else base_dir / "private-brief.md"
    if brief_path.exists():
        b_err, b_warn, b_stats = validate_private_brief(brief_path.read_text(encoding="utf-8"))
        all_errors.extend(b_err)
        all_warnings.extend(b_warn)
        report["brief_stats"] = b_stats

    reply_path = Path(args.reply) if args.reply else base_dir / "reply-notes.md"
    if reply_path.exists():
        r_err, r_warn, r_stats = validate_reply_notes(reply_path.read_text(encoding="utf-8"), agency_terms=agency_terms)
        all_errors.extend(r_err)
        all_warnings.extend(r_warn)
        report["reply_stats"] = r_stats

    call_path = Path(args.call_summary) if args.call_summary else base_dir / "call-summary.md"
    if call_path.exists():
        ce, cw, cst = validate_call_summary(call_path.read_text(encoding="utf-8"))
        all_errors.extend(ce)
        all_warnings.extend(cw)
        report["call_summary_stats"] = cst

    sc_path = Path(args.scorecard) if args.scorecard else base_dir / "scorecard.json"
    if sc_path.exists():
        se, sw, sst = validate_scorecard(sc_path.read_text(encoding="utf-8"))
        all_errors.extend(se)
        all_warnings.extend(sw)
        report["scorecard_stats"] = sst

    schema_path = Path(args.schema) if args.schema else base_dir / "schema-fixes.jsonld"
    if schema_path.exists():
        je, jw, jst = validate_schema_jsonld(schema_path.read_text(encoding="utf-8"))
        all_errors.extend(je)
        all_warnings.extend(jw)
        report["schema_stats"] = jst

    drift_path = base_dir / "drift-report.md"
    weekly_delta_path = base_dir / "weekly-delta.md"
    if args.mode == "weekly" and not drift_path.exists() and not weekly_delta_path.exists():
        all_errors.append(f"Missing required file for mode `weekly`: {drift_path} or weekly-delta.md")
    for w_label, w_path in (("drift-report.md", drift_path), ("weekly-delta.md", weekly_delta_path)):
        if w_path.exists():
            all_errors.extend(check_common(w_path.read_text(encoding="utf-8"), w_label))

    html_report_path = base_dir / "audit-report.html"
    if html_report_path.exists():
        visible_html = strip_html_visible_text(html_report_path.read_text(encoding="utf-8"))
        all_errors.extend(check_common(visible_html, "audit-report.html"))

    report["passed"] = len(all_errors) == 0
    report["error_count"] = len(all_errors)
    report["warning_count"] = len(all_warnings)
    report["errors"] = all_errors
    report["warnings"] = all_warnings

    print(json.dumps(report, indent=2))
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
