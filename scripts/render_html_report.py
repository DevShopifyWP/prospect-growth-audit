#!/usr/bin/env python3
"""Zero-dependency single-file HTML report exporter (print-to-PDF ready, XSS-safe)."""

import argparse
import html
import json
import re
import sys
from pathlib import Path


def _md_to_safe_html(md_text: str) -> str:
    """Minimal, XSS-safe Markdown subset converter (headings, tables, lists, code, bold, inline)."""
    lines = md_text.splitlines()
    out: list[str] = []
    list_tag: str | None = None
    in_table = False
    in_code = False

    def inline_fmt(s: str) -> str:
        # Replace safe [label](https://...) links with placeholders before escaping so href is validated cleanly.
        links: list[str] = []

        def _stash_link(m: re.Match) -> str:
            lbl, url = m.group(1), m.group(2).strip()
            if not re.match(r"^https?://", url, flags=re.IGNORECASE):
                return html.escape(lbl)
            idx = len(links)
            links.append(
                f'<a href="{html.escape(url, quote=True)}" target="_blank" rel="noopener noreferrer">{html.escape(lbl)}</a>'
            )
            return f"@@LINK{idx}@@"

        s = re.sub(r"\[([^\]]+)\]\(([^)\s]+)\)", _stash_link, s)
        s = html.escape(s)
        s = re.sub(r"`([^`]+)`", r"<code>\1</code>", s)
        s = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", s)
        s = re.sub(r"\*([^*]+)\*", r"<em>\1</em>", s)
        for i, anchor in enumerate(links):
            s = s.replace(f"@@LINK{i}@@", anchor)
        return s

    def close_blocks() -> None:
        nonlocal list_tag, in_table
        if list_tag:
            out.append(f"</{list_tag}>")
            list_tag = None
        if in_table:
            out.append("</tbody></table></div>")
            in_table = False

    for raw in lines:
        ln = raw.rstrip()
        if ln.strip().startswith("```"):
            close_blocks()
            if not in_code:
                out.append("<pre><code>")
                in_code = True
            else:
                out.append("</code></pre>")
                in_code = False
            continue
        if in_code:
            out.append(html.escape(ln))
            continue
        if not ln.strip():
            close_blocks()
            continue
        if ln.startswith("### "):
            close_blocks()
            out.append(f"<h3>{inline_fmt(ln[4:])}</h3>")
        elif ln.startswith("## "):
            close_blocks()
            out.append(f"<h2>{inline_fmt(ln[3:])}</h2>")
        elif ln.startswith("# "):
            close_blocks()
            out.append(f"<h1>{inline_fmt(ln[2:])}</h1>")
        elif re.match(r"^\s*\|.+\|\s*$", ln):
            cells = [c.strip() for c in ln.strip().strip("|").split("|")]
            if all(re.match(r"^:?-{2,}:?$", c) for c in cells):
                continue
            if not in_table:
                if list_tag:
                    out.append(f"</{list_tag}>")
                    list_tag = None
                out.append('<div class="table-wrap"><table><thead><tr>' + "".join(f"<th>{inline_fmt(c)}</th>" for c in cells) + "</tr></thead><tbody>")
                in_table = True
            else:
                out.append("<tr>" + "".join(f"<td>{inline_fmt(c)}</td>" for c in cells) + "</tr>")
        elif re.match(r"^\s*[-*]\s+", ln) or re.match(r"^\s*\d+\.\s+", ln):
            desired = "ol" if re.match(r"^\s*\d+\.\s+", ln) else "ul"
            if in_table:
                out.append("</tbody></table></div>")
                in_table = False
            if list_tag != desired:
                if list_tag:
                    out.append(f"</{list_tag}>")
                out.append(f"<{desired}>")
                list_tag = desired
            item = re.sub(r"^\s*([-*]|\d+\.)\s+", "", ln)
            out.append(f"<li>{inline_fmt(item)}</li>")
        elif ln.strip() == "---":
            close_blocks()
            out.append("<hr>")
        else:
            close_blocks()
            out.append(f"<p>{inline_fmt(ln)}</p>")

    close_blocks()
    if in_code:
        out.append("</code></pre>")
    return "\n".join(out)


def render_html_report(
    title: str,
    scorecard: dict | None,
    markdown_sections: list[tuple[str, str]],
    crawl_summary: dict | None = None,
    schema_jsonld: str | None = None,
    gsc_insights: dict | None = None,
) -> str:
    safe_title = html.escape(title)
    score_html = ""
    if scorecard:
        ov = scorecard.get("overall_score")
        grade = html.escape(str(scorecard.get("grade", "N/A")))
        cov = html.escape(str(scorecard.get("coverage", "")))
        disc = html.escape(str(scorecard.get("rubric_disclaimer", "")))
        pillar_cards = []
        for p in (scorecard.get("pillars") or {}).values():
            pv = p.get("score")
            pval = f"{pv}/100" if pv is not None else "Unverified"
            pillar_cards.append(
                f'<div class="pillar"><div class="p-label">{html.escape(str(p.get("label","")))}</div>'
                f'<div class="p-val">{html.escape(pval)} <span class="badge">{html.escape(str(p.get("grade","N/A")))}</span></div>'
                f'<div class="p-meta">{p.get("measured_checks",0)}/{p.get("total_checks",0)} measured · {p.get("weight_pct",0)}% weight</div></div>'
            )
        delta_html = ""
        if scorecard.get("delta_vs_previous") is not None:
            d = scorecard["delta_vs_previous"]
            delta_html = f'<span class="delta">{"+" if d >= 0 else ""}{d} vs prev</span>'
        score_html = (
            f'<section class="hero">'
            f'<div class="score-box"><div class="score-num">{html.escape(str(ov if ov is not None else "N/A"))}</div>'
            f'<div class="score-sub">Grade {grade} · {cov} {delta_html}</div></div>'
            f'<div class="pillars">{"".join(pillar_cards)}</div>'
            f'<p class="disclaimer">{disc}</p></section>'
        )

    crawl_html = ""
    if crawl_summary and isinstance(crawl_summary.get("summary"), dict):
        s = crawl_summary["summary"]
        ic = s.get("issue_counts") or {}
        cov_note = html.escape(str(s.get("coverage_disclosure") or f"{int(s.get('pages_crawled',0))} pages crawled · {int(s.get('sitemap_urls_discovered',0))} sitemap URLs discovered"))
        trunc_badge = ' <span class="badge warn-badge">truncated</span>' if s.get("sitemap_truncated") else ""
        rows = "".join(
            f"<tr><td>{html.escape(k.replace('_',' ').title())}</td><td><strong>{'not evaluated' if v is None else int(v)}</strong></td></tr>"
            for k, v in ic.items()
        )
        crawl_html = (
            f'<section class="card"><h2>Full-Site Crawl Snapshot</h2>'
            f'<p class="coverage-banner"><strong>Coverage:</strong> {cov_note}{trunc_badge}</p>'
            f'<div class="table-wrap"><table><thead><tr><th>Check</th><th>Count</th></tr></thead><tbody>{rows}</tbody></table></div></section>'
        )

    schema_html = ""
    if schema_jsonld and schema_jsonld.strip():
        escaped_ld = html.escape(schema_jsonld.strip())
        schema_html = (
            '<section class="card"><div class="sec-tag">Verified Fix Kit</div>'
            '<div class="kit-head"><h2>Schema.org JSON-LD fix kit</h2>'
            '<button class="copy-btn" type="button" onclick="copySchema(this)">Copy JSON-LD</button></div>'
            f'<pre><code id="schema-kit">{escaped_ld}</code></pre></section>'
        )

    gsc_html = ""
    if isinstance(gsc_insights, dict):
        warns = gsc_insights.get("warnings") or []
        warn_html = "".join(
            f'<p class="disclaimer">{html.escape(str(w), quote=True)}</p>' for w in warns
        )

        def _gsc_rows(rows: list[dict], include_median: bool = False) -> str:
            parts = []
            for r in rows:
                item = html.escape(str(r.get("item", "")), quote=True)
                imp = html.escape(str(r.get("impressions", 0)), quote=True)
                clk = html.escape(str(r.get("clicks", 0)), quote=True)
                ctr = html.escape(str(r.get("ctr_pct", 0)), quote=True)
                pos = html.escape(str(r.get("position", 0)), quote=True)
                if include_median:
                    med = html.escape(str(r.get("bucket_median_ctr_pct", "")), quote=True)
                    parts.append(f"<tr><td>{item}</td><td>{imp}</td><td>{clk}</td><td>{ctr}% (median {med}%)</td><td>{pos}</td></tr>")
                else:
                    parts.append(f"<tr><td>{item}</td><td>{imp}</td><td>{clk}</td><td>{ctr}%</td><td>{pos}</td></tr>")
            return "".join(parts)

        striking = gsc_insights.get("striking_distance_pos_8_20") or []
        low_ctr = gsc_insights.get("low_ctr_opportunities") or []
        gsc_html = (
            '<section class="card"><h2>Search Console opportunities</h2>'
            f'{warn_html}'
            '<h3>Striking distance (positions 8&ndash;20)</h3>'
            '<div class="table-wrap"><table><thead><tr><th>Query / Page</th><th>Impressions</th><th>Clicks</th><th>CTR</th><th>Position</th></tr></thead>'
            f'<tbody>{_gsc_rows(striking)}</tbody></table></div>'
            '<h3>Low CTR vs same-position median (positions 1&ndash;10)</h3>'
            '<div class="table-wrap"><table><thead><tr><th>Query / Page</th><th>Impressions</th><th>Clicks</th><th>CTR</th><th>Position</th></tr></thead>'
            f'<tbody>{_gsc_rows(low_ctr, include_median=True)}</tbody></table></div>'
            '</section>'
        )

    body_sections = "".join(
        f'<section class="card"><div class="sec-tag">{html.escape(lbl)}</div>{_md_to_safe_html(md)}</section>'
        for lbl, md in markdown_sections
    )

    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{safe_title}</title>
<style>
  :root {{ --bg:#f8fafc; --card:#fff; --ink:#0f172a; --muted:#475569; --line:#e2e8f0; --accent:#0f766e; }}
  * {{ box-sizing:border-box; }}
  body {{ margin:0; font:15px/1.6 system-ui,-apple-system,Segoe UI,Roboto,sans-serif; background:var(--bg); color:var(--ink); }}
  .wrap {{ max-width:1040px; margin:0 auto; padding:28px 20px 60px; }}
  header {{ display:flex; justify-content:space-between; align-items:center; gap:16px; margin-bottom:20px; border-bottom:2px solid var(--line); padding-bottom:14px; }}
  header h1 {{ margin:0; font-size:1.5rem; }}
  .print-btn,.copy-btn {{ background:var(--accent); color:#fff; border:0; border-radius:8px; padding:8px 14px; font-weight:600; cursor:pointer; }}
  .copy-btn {{ padding:5px 11px; font-size:.82rem; }}
  .kit-head {{ display:flex; justify-content:space-between; align-items:center; gap:12px; flex-wrap:wrap; }}
  a {{ color:var(--accent); text-decoration:underline; }}
  .hero,.card {{ background:var(--card); border:1px solid var(--line); border-radius:12px; padding:22px; margin-bottom:18px; }}
  .score-box {{ display:flex; align-items:baseline; gap:14px; flex-wrap:wrap; margin-bottom:16px; }}
  .score-num {{ font-size:2.6rem; font-weight:800; color:var(--accent); }}
  .score-sub {{ color:var(--muted); font-weight:600; }}
  .delta {{ background:#ecfdf5; color:#065f46; padding:2px 8px; border-radius:999px; font-size:.82rem; margin-left:6px; }}
  .pillars {{ display:grid; grid-template-columns:repeat(auto-fit,minmax(220px,1fr)); gap:10px; }}
  .pillar {{ border:1px solid var(--line); border-radius:8px; padding:12px; background:#fcfdff; }}
  .p-label {{ font-size:.82rem; color:var(--muted); font-weight:600; }}
  .p-val {{ font-size:1.15rem; font-weight:700; margin:4px 0; }}
  .p-meta {{ font-size:.78rem; color:var(--muted); }}
  .badge {{ background:#e2e8f0; color:#0f172a; border-radius:6px; padding:1px 6px; font-size:.78rem; }}
  .warn-badge {{ background:#fef3c7; color:#92400e; }}
  .disclaimer {{ font-size:.82rem; color:var(--muted); margin:12px 0 0; font-style:italic; }}
  .sec-tag {{ display:inline-block; font-size:.72rem; font-weight:700; letter-spacing:.06em; text-transform:uppercase; color:var(--accent); margin-bottom:6px; }}
  .table-wrap {{ overflow-x:auto; }}
  table {{ width:100%; border-collapse:collapse; margin:12px 0; font-size:.9rem; }}
  th,td {{ border:1px solid var(--line); padding:8px 10px; text-align:left; vertical-align:top; }}
  th {{ background:#f1f5f9; }}
  code {{ background:#f1f5f9; padding:1px 5px; border-radius:4px; font-size:.88em; }}
  pre {{ background:#0f172a; color:#f8fafc; padding:12px; border-radius:8px; overflow-x:auto; }}
  pre code {{ background:transparent; color:inherit; padding:0; }}
  @media print {{ .print-btn,.copy-btn {{ display:none; }} body {{ background:#fff; }} .hero,.card {{ break-inside:avoid; box-shadow:none; }} }}
</style>
</head>
<body>
<div class="wrap">
  <header><h1>{safe_title}</h1><button class="print-btn" onclick="window.print()">Print / Save PDF</button></header>
  {score_html}
  {crawl_html}
  {gsc_html}
  {schema_html}
  {body_sections}
</div>
<script>
function copySchema(btn){{
  var el=document.getElementById('schema-kit');
  if(!el||!navigator.clipboard)return;
  navigator.clipboard.writeText(el.innerText).then(function(){{btn.textContent='Copied';setTimeout(function(){{btn.textContent='Copy JSON-LD';}},1600);}});
}}
</script>
</body>
</html>
"""


def main() -> int:
    ap = argparse.ArgumentParser(description="Export audit deliverables to a single print-ready HTML file.")
    ap.add_argument("--dir", required=True, help="Audit directory containing scorecard.json / audit markdown")
    ap.add_argument("--title", default="Website Growth & SEO Audit Report")
    ap.add_argument("--out", help="Output HTML path (default: <dir>/audit-report.html)")
    args = ap.parse_args()

    base = Path(args.dir)
    sc_path = base / "scorecard.json"
    scorecard = json.loads(sc_path.read_text(encoding="utf-8")) if sc_path.exists() else None
    crawl_path = base / "site-crawl.json"
    crawl = json.loads(crawl_path.read_text(encoding="utf-8")) if crawl_path.exists() else None
    schema_path = base / "schema-fixes.jsonld"
    schema_ld = schema_path.read_text(encoding="utf-8") if schema_path.exists() else None
    gsc_path = base / "gsc-insights.json"
    gsc_insights = json.loads(gsc_path.read_text(encoding="utf-8")) if gsc_path.exists() else None

    sections: list[tuple[str, str]] = []
    for fname, label in (
        ("client-audit.md", "Complete Audit & Prioritized Plan"),
        ("page-audit.md", "In-Depth Single-Page Audit"),
        ("call-summary.md", "Executive First-Call Summary"),
        ("drift-report.md", "Weekly Change & Drift Report"),
        ("weekly-delta.md", "Weekly Delta Summary"),
    ):
        fp = base / fname
        if fp.exists():
            sections.append((label, fp.read_text(encoding="utf-8")))

    out_path = Path(args.out) if args.out else base / "audit-report.html"
    out_path.write_text(
        render_html_report(args.title, scorecard, sections, crawl, schema_ld, gsc_insights=gsc_insights),
        encoding="utf-8",
    )
    print(json.dumps({"written": str(out_path), "sections": len(sections)}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
