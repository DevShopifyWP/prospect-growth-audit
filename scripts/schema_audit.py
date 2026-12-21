#!/usr/bin/env python3
"""Zero-dependency Schema.org JSON-LD auditor & verified starter generator."""

import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _rules  # noqa: E402

STAGING_HINTS = ("mybluehost.me", "wpengine.com", "kinsta.cloud", "pantheonsite.io", "staging.", "dev.", "localhost")

DEPRECATED_OR_RESTRICTED = {
    "HowTo": "HowTo (Google removed rich results in September 2023): valid Schema.org; no longer shown as a Google rich result; harmless.",
    "FAQPage": "FAQPage (Google restricted rich results in August 2023 to well-known authoritative government and health websites): valid Schema.org; no longer shown as a Google rich result for most sites; harmless.",
}


def _load_feature_status() -> dict[str, str]:
    status_path = Path(__file__).resolve().parent.parent / "references" / "google-feature-status.json"
    if status_path.is_file():
        try:
            entries = json.loads(status_path.read_text(encoding="utf-8"))
            if isinstance(entries, list):
                loaded = {
                    str(e["type"]): str(e["message"])
                    for e in entries
                    if isinstance(e, dict) and e.get("type") and e.get("message")
                }
                if loaded:
                    return loaded
        except Exception:
            pass
    return dict(DEPRECATED_OR_RESTRICTED)


FEATURE_STATUS_MESSAGES = _load_feature_status()

REQUIRED_FIELDS: dict[str, tuple[str, ...]] = {
    "Product": ("name",),
    "ProductGroup": ("name", "hasVariant"),
    "Offer": ("price", "priceCurrency", "availability"),
    "AggregateOffer": ("lowPrice", "priceCurrency"),
    "LocalBusiness": ("name", "address"),
    "BreadcrumbList": ("itemListElement",),
    "SoftwareApplication": ("name", "offers.price"),
}

REQUIRED_ONE_OF_FIELDS: dict[str, list[tuple[str, ...]]] = {
    "SoftwareApplication": [("aggregateRating", "review")],
    "Product": [("review", "aggregateRating", "offers")],
}

RECOMMENDED_FIELDS: dict[str, tuple[str, ...]] = {
    "Organization": ("name", "url", "logo", "sameAs", "contactPoint"),
    "LocalBusiness": ("url", "telephone", "openingHoursSpecification", "geo"),
    "Product": ("description", "brand", "sku", "image"),
    "ProductGroup": ("variesBy", "productGroupID"),
    "AggregateOffer": ("highPrice", "offerCount", "availability"),
    "MerchantReturnPolicy": ("applicableCountry", "returnPolicyCategory", "merchantReturnDays", "returnFees"),
    "ShippingService": ("shippingConditions",),
    "Article": ("headline", "image", "datePublished", "dateModified", "author"),
    "NewsArticle": ("headline", "image", "datePublished", "dateModified", "author"),
    "SoftwareApplication": ("applicationCategory", "operatingSystem"),
}


def _load_schema_requirements() -> None:
    req_path = Path(__file__).resolve().parent.parent / "references" / "google-schema-requirements.json"
    if not req_path.is_file():
        return
    try:
        entries = json.loads(req_path.read_text(encoding="utf-8"))
    except Exception:
        return
    if not isinstance(entries, list):
        return
    for e in entries:
        if not isinstance(e, dict) or not e.get("type"):
            continue
        t = str(e["type"])
        REQUIRED_FIELDS[t] = tuple(str(x) for x in (e.get("required") or ()))
        groups = [tuple(str(x) for x in g) for g in (e.get("required_one_of") or ()) if isinstance(g, list) and g]
        if groups:
            REQUIRED_ONE_OF_FIELDS[t] = groups
        else:
            REQUIRED_ONE_OF_FIELDS.pop(t, None)
        RECOMMENDED_FIELDS[t] = tuple(str(x) for x in (e.get("recommended") or ()))


_load_schema_requirements()


def _has_property(node: dict, path: str) -> bool:
    parts = path.split(".")
    curr: object = node
    for part in parts:
        if isinstance(curr, list):
            return any(isinstance(el, dict) and _has_property(el, ".".join(parts[parts.index(part) :])) for el in curr)
        if not isinstance(curr, dict) or part not in curr:
            return False
        curr = curr[part]
    return curr is not None and curr != "" and curr != []


def flatten_nodes(obj: object) -> list[dict]:
    out: list[dict] = []
    if isinstance(obj, list):
        for item in obj:
            out.extend(flatten_nodes(item))
    elif isinstance(obj, dict):
        if "@graph" in obj and isinstance(obj["@graph"], list):
            for g in obj["@graph"]:
                out.extend(flatten_nodes(g))
        else:
            out.append(obj)
            # Also audit nested Offer/AggregateOffer/ProductGroup variants/MerchantReturnPolicy/ShippingService
            for k in ("offers", "hasVariant", "hasMerchantReturnPolicy", "hasShippingService"):
                if k in obj:
                    out.extend(flatten_nodes(obj[k]))
    return out


def audit_jsonld_blocks(blocks: list[str], own_hosts: set[str] | None = None) -> dict:
    findings: list[dict] = []
    types_seen: list[str] = []
    invalid_syntax = 0

    for idx, raw in enumerate(blocks):
        cleaned = re.sub(r"^\s*<script[^>]*>|</script>\s*$", "", raw.strip(), flags=re.IGNORECASE)
        try:
            data = json.loads(cleaned)
        except Exception as e:
            invalid_syntax += 1
            findings.append({"severity": "ERROR", "type": "JSON", "block": idx, "message": f"Invalid JSON-LD syntax: {e}"})
            continue

        top_items = data if isinstance(data, list) else [data]
        for top in top_items:
            if isinstance(top, dict) and "schema.org" not in str(top.get("@context", "")).lower():
                findings.append({"severity": "ERROR", "type": "Context", "block": idx, "message": "Missing `@context` referencing https://schema.org."})

        low = cleaned.lower()
        for hint in _rules.find_staging_urls(data, own_hosts=own_hosts):
            findings.append({"severity": "ERROR", "type": "URL", "block": idx, "message": f"Staging/local domain leak (`{hint}`) inside JSON-LD URL field."})
        if re.search(r'http://(?!schema\.org\b)', low):
            findings.append({"severity": "WARNING", "type": "URL", "block": idx, "message": "Insecure `http://` URL found inside JSON-LD (prefer HTTPS)."})

        sw_offer_ids: set[int] = set()
        for node in flatten_nodes(data):
            nt = node.get("@type")
            nt_list = [nt] if isinstance(nt, str) else ([str(x) for x in nt] if isinstance(nt, list) else [])
            if "SoftwareApplication" in nt_list:
                raw_off = node.get("offers")
                off_items = raw_off if isinstance(raw_off, list) else ([raw_off] if isinstance(raw_off, dict) else [])
                for off in off_items:
                    if isinstance(off, dict):
                        sw_offer_ids.add(id(off))
            for t in nt_list:
                types_seen.append(t)
                if t in FEATURE_STATUS_MESSAGES:
                    findings.append({"severity": "INFO", "type": t, "block": idx, "message": FEATURE_STATUS_MESSAGES[t]})
                if not (t == "Offer" and id(node) in sw_offer_ids):
                    for req in REQUIRED_FIELDS.get(t, ()):
                        if not _has_property(node, req):
                            findings.append({"severity": "ERROR", "type": t, "block": idx, "message": f"Missing required Google field `{req}` on `{t}`."})
                for group in REQUIRED_ONE_OF_FIELDS.get(t, []):
                    if not any(_has_property(node, fld) for fld in group):
                        opts = " or ".join(f"`{f}`" for f in group)
                        findings.append({"severity": "ERROR", "type": t, "block": idx, "message": f"`{t}` requires at least one of: {opts}."})
                for rec in RECOMMENDED_FIELDS.get(t, ()):
                    if not node.get(rec):
                        findings.append({"severity": "WARNING", "type": t, "block": idx, "message": f"Missing recommended field `{rec}` on `{t}`."})
                if t == "Product" and node.get("aggregateRating"):
                    findings.append({"severity": "WARNING", "type": t, "block": idx, "message": "Verify `aggregateRating` strictly matches visible, verified reviews on the live page."})
                if t in ("Organization", "LocalBusiness"):
                    for u_field in ("url", "logo"):
                        u_val = node.get(u_field)
                        if isinstance(u_val, str) and u_val and not u_val.startswith(("https://", "http://")):
                            findings.append({"severity": "WARNING", "type": t, "block": idx, "message": f"`{u_field}` on `{t}` should be an absolute HTTPS URL (got `{u_val[:40]}`)."})
                    same_as = node.get("sameAs")
                    if isinstance(same_as, list):
                        for s_url in same_as:
                            if not isinstance(s_url, str) or not s_url.startswith(("https://", "http://")):
                                findings.append({"severity": "WARNING", "type": t, "block": idx, "message": f"Invalid `sameAs` URL on `{t}`: `{str(s_url)[:40]}`."})
                if t == "BreadcrumbList" and isinstance(node.get("itemListElement"), list):
                    for exp_pos, crumb in enumerate(node["itemListElement"], 1):
                        if not isinstance(crumb, dict):
                            continue
                        if crumb.get("position") != exp_pos or not crumb.get("name"):
                            findings.append({"severity": "WARNING", "type": t, "block": idx, "message": f"Breadcrumb item #{exp_pos} missing `name` or sequential `position` ({crumb.get('position')})."})
                            break

    return {
        "blocks_analyzed": len(blocks),
        "invalid_syntax_blocks": invalid_syntax,
        "types_found": sorted(set(types_seen)),
        "counts": {
            "ERROR": sum(1 for f in findings if f["severity"] == "ERROR"),
            "WARNING": sum(1 for f in findings if f["severity"] == "WARNING"),
            "INFO": sum(1 for f in findings if f["severity"] == "INFO"),
        },
        "findings": findings,
    }


def generate_verified_starter(facts: dict) -> dict:
    """Build valid JSON-LD strictly from caller-supplied verified visible page facts."""
    graph: list[dict] = []
    name = (facts.get("name") or "").strip()
    url = (facts.get("url") or "").strip()
    if name and url and url.startswith("https://"):
        org: dict = {"@type": "Organization", "name": name, "url": url}
        if facts.get("logo", "").startswith("https://"):
            org["logo"] = facts["logo"]
        same_as = [s for s in (facts.get("same_as") or []) if isinstance(s, str) and s.startswith("https://")]
        if same_as:
            org["sameAs"] = same_as
        if facts.get("telephone"):
            org["contactPoint"] = {"@type": "ContactPoint", "telephone": str(facts["telephone"]), "contactType": "customer service"}
        if facts.get("return_days") is not None and facts.get("country"):
            org["hasMerchantReturnPolicy"] = {
                "@type": "MerchantReturnPolicy",
                "applicableCountry": facts["country"],
                "returnPolicyCategory": "https://schema.org/MerchantReturnFiniteReturnWindow",
                "merchantReturnDays": int(facts["return_days"]),
            }
        graph.append(org)

    product_url = (facts.get("product_url") or "").strip()
    if facts.get("product_name") and facts.get("price") is not None and facts.get("currency"):
        offer: dict = {
            "@type": "Offer",
            "priceCurrency": str(facts["currency"]),
            "price": str(facts["price"]),
            "availability": facts.get("availability", "https://schema.org/InStock"),
        }
        if product_url.startswith("https://"):
            offer["url"] = product_url
        prod: dict = {
            "@type": "Product",
            "name": facts["product_name"],
            "offers": offer,
        }
        if facts.get("product_image", "").startswith("https://"):
            prod["image"] = facts["product_image"]
        if facts.get("description"):
            prod["description"] = facts["description"]
        if facts.get("brand"):
            prod["brand"] = {"@type": "Brand", "name": str(facts["brand"]).strip()}
        graph.append(prod)

    if facts.get("breadcrumbs"):
        items = []
        for i, crumb in enumerate(facts["breadcrumbs"], 1):
            if crumb.get("name") and str(crumb.get("url", "")).startswith("https://"):
                items.append({"@type": "ListItem", "position": i, "name": crumb["name"], "item": crumb["url"]})
        if items:
            graph.append({"@type": "BreadcrumbList", "itemListElement": items})

    return {"@context": "https://schema.org", "@graph": graph}


def main() -> int:
    ap = argparse.ArgumentParser(description="Validate JSON-LD blocks and optionally generate verified starter schema.")
    ap.add_argument("--input", help="JSON file containing a list of raw JSON-LD strings (or a single .jsonld file)")
    ap.add_argument("--generate-from", help="JSON file of verified visible page facts to generate schema-fixes.jsonld")
    ap.add_argument("--site-url", help="Audited site URL so its own hostname is ignored by staging checks")
    ap.add_argument("--out-report", help="Optional path for schema-report.json")
    ap.add_argument("--out-jsonld", help="Optional path for generated schema-fixes.jsonld")
    args = ap.parse_args()

    if args.generate_from:
        facts = json.loads(Path(args.generate_from).read_text(encoding="utf-8"))
        generated = generate_verified_starter(facts)
        gen_text = json.dumps(generated, indent=2) + "\n"
        if args.out_jsonld:
            Path(args.out_jsonld).write_text(gen_text, encoding="utf-8")
        else:
            print(gen_text)
        return 0

    if not args.input:
        print(json.dumps({"error": "Provide --input <file> or --generate-from <facts.json>."}))
        return 1

    raw = Path(args.input).read_text(encoding="utf-8")
    if args.input.lower().endswith(".json"):
        try:
            parsed = json.loads(raw)
            blocks = [json.dumps(x) if not isinstance(x, str) else x for x in parsed] if isinstance(parsed, list) else [raw]
        except Exception:
            blocks = [raw]
    else:
        blocks = [raw]

    own_hosts = _rules.normalize_own_hosts([args.site_url]) if args.site_url else None
    report = audit_jsonld_blocks(blocks, own_hosts=own_hosts)
    payload = json.dumps(report, indent=2)
    if args.out_report:
        Path(args.out_report).write_text(payload + "\n", encoding="utf-8")
    else:
        print(payload)
    return 0


if __name__ == "__main__":
    sys.exit(main())
