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


def _normalize_numeric_tokens(text: str) -> set[str]:
    """Extract normalized decimal representations from text (handles 1,299.00, 1.299,00, 1299)."""
    tokens: set[str] = set()
    for raw in re.findall(r"\d+(?:[.,\s]\d{3})*(?:[.,]\d{1,2})?|\d+", text):
        cleaned = raw.replace(" ", "").replace("\u00a0", "")
        if "," in cleaned and "." in cleaned:
            if cleaned.rfind(",") > cleaned.rfind("."):
                norm = cleaned.replace(".", "").replace(",", ".")
            else:
                norm = cleaned.replace(",", "")
        elif "," in cleaned:
            parts = cleaned.split(",")
            norm = cleaned.replace(",", ".") if len(parts[-1]) in (1, 2) else cleaned.replace(",", "")
        else:
            norm = cleaned
        try:
            val = float(norm)
            tokens.add(f"{val:.2f}")
            if val.is_integer():
                tokens.add(str(int(val)))
        except ValueError:
            continue
    return tokens


def _extract_graph_ids(obj: object) -> tuple[set[str], set[str]]:
    """Return (defined_node_ids, referenced_ids) across parsed JSON-LD object."""
    defined: set[str] = set()
    referenced: set[str] = set()

    def walk(node: object) -> None:
        if isinstance(node, dict):
            node_id = node.get("@id")
            if isinstance(node_id, str) and node_id.strip():
                keys = set(node.keys())
                if keys <= {"@id"}:
                    referenced.add(node_id.strip())
                else:
                    defined.add(node_id.strip())
            for k, v in node.items():
                if k != "@id":
                    walk(v)
        elif isinstance(node, list):
            for item in node:
                walk(item)

    walk(obj)
    return defined, referenced


def audit_jsonld_blocks(
    blocks: list[str],
    own_hosts: set[str] | None = None,
    page_text: str | None = None,
) -> dict:
    findings: list[dict] = []
    types_seen: list[str] = []
    invalid_syntax = 0
    all_defined_ids: set[str] = set()
    all_referenced_ids: set[str] = set()
    top_level_product_count = 0
    vis_nums = _normalize_numeric_tokens(page_text) if page_text is not None else set()
    vis_low = page_text.lower() if page_text is not None else ""

    for idx, raw in enumerate(blocks):
        cleaned = re.sub(r"^\s*<script[^>]*>|</script>\s*$", "", raw.strip(), flags=re.IGNORECASE)
        try:
            data = json.loads(cleaned)
        except Exception as e:
            invalid_syntax += 1
            findings.append({"severity": "ERROR", "type": "JSON", "block": idx, "message": f"Invalid JSON-LD syntax: {e}"})
            continue

        top_items = data if isinstance(data, list) else [data]
        def_ids, ref_ids = _extract_graph_ids(data)
        all_defined_ids.update(def_ids)
        all_referenced_ids.update(ref_ids)
        for top in top_items:
            if isinstance(top, dict) and "schema.org" not in str(top.get("@context", "")).lower():
                findings.append({"severity": "ERROR", "type": "Context", "block": idx, "message": "Missing `@context` referencing https://schema.org."})
            if isinstance(top, dict):
                raw_graph = top.get("@graph")
                graph_nodes = raw_graph if isinstance(raw_graph, list) else [top]
                for gn in graph_nodes:
                    if isinstance(gn, dict):
                        gt = gn.get("@type")
                        gt_list = [gt] if isinstance(gt, str) else ([str(x) for x in gt] if isinstance(gt, list) else [])
                        if "Product" in gt_list:
                            top_level_product_count += 1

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
                    if page_text is not None and isinstance(node.get("aggregateRating"), dict):
                        ar = node["aggregateRating"]
                        for rf in ("ratingCount", "reviewCount"):
                            if ar.get(rf) is not None:
                                r_tokens = _normalize_numeric_tokens(str(ar.get(rf)))
                                if r_tokens and not (r_tokens & vis_nums):
                                    findings.append({"severity": "WARNING", "type": "Parity", "block": idx, "message": f"`{rf}` ({ar.get(rf)}) not found in visible page text."})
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
                if page_text is not None:
                    if t == "Offer" and node.get("price") is not None:
                        p_tokens = _normalize_numeric_tokens(str(node.get("price")))
                        if p_tokens and not (p_tokens & vis_nums):
                            findings.append({"severity": "WARNING", "type": "Parity", "block": idx, "message": f"`Offer.price` ({node.get('price')}) not found in visible page text."})
                        avail = str(node.get("availability") or "")
                        if "OutOfStock" in avail and not any(tok in vis_low for tok in ("out of stock", "sold out", "unavailable")):
                            findings.append({"severity": "WARNING", "type": "Parity", "block": idx, "message": "`Offer.availability` says OutOfStock but visible text lacks out-of-stock wording."})
                    if t == "AggregateRating":
                        for rf in ("ratingCount", "reviewCount"):
                            if node.get(rf) is not None:
                                r_tokens = _normalize_numeric_tokens(str(node.get(rf)))
                                if r_tokens and not (r_tokens & vis_nums):
                                    findings.append({"severity": "WARNING", "type": "Parity", "block": idx, "message": f"`{rf}` ({node.get(rf)}) not found in visible page text."})

    if top_level_product_count > 1:
        findings.append({
            "severity": "WARNING",
            "type": "Graph",
            "block": None,
            "message": f"Duplicate top-level `Product` entities detected ({top_level_product_count} nodes; check theme + review app overlap).",
        })
    for dangling in sorted(all_referenced_ids - all_defined_ids):
        findings.append({
            "severity": "WARNING",
            "type": "Graph",
            "block": None,
            "message": f"Dangling `@id` reference `{dangling}` (never defined in parsed JSON-LD).",
        })

    return {
        "blocks_analyzed": len(blocks),
        "invalid_syntax_blocks": invalid_syntax,
        "types_found": sorted(set(types_seen)),
        "top_level_product_count": top_level_product_count,
        "dangling_ids": sorted(all_referenced_ids - all_defined_ids),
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


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Validate JSON-LD blocks and optionally generate verified starter schema.")
    ap.add_argument("--input", help="JSON file containing a list of raw JSON-LD strings (or a single .jsonld file)")
    ap.add_argument("--generate-from", help="JSON file of verified visible page facts to generate schema-fixes.jsonld")
    ap.add_argument("--site-url", help="Audited site URL so its own hostname is ignored by staging checks")
    ap.add_argument("--page-text", help="Optional visible page text file for price/availability/rating parity checks")
    ap.add_argument("--out-report", help="Optional path for schema-report.json")
    ap.add_argument("--out-jsonld", help="Optional path for generated schema-fixes.jsonld")
    args = ap.parse_args(argv)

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
    page_text = Path(args.page_text).read_text(encoding="utf-8", errors="replace") if args.page_text else None
    report = audit_jsonld_blocks(blocks, own_hosts=own_hosts, page_text=page_text)
    payload = json.dumps(report, indent=2)
    if args.out_report:
        Path(args.out_report).write_text(payload + "\n", encoding="utf-8")
    else:
        print(payload)
    return 0


if __name__ == "__main__":
    sys.exit(main())
