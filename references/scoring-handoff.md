# Scoring Hand-Off (`--checks` Override Contract)

Use this reference when passing live browser/DevTools observations into `scripts/score_audit.py --checks checks.json`.

## Core Rule
**If browser or DevTools tools are unavailable, leave browser checks unset (`unverified`). Do not guess.**

Unverified checks are excluded from the denominator, and any pillar below `min_pillar_evidence_share` (`0.30` in `scoring.json`) is reported as `insufficient_evidence` (making the overall score `provisional: true`).

## Allowed Statuses & Weights
- **Allowed `status` values:** `pass`, `warn`, `fail`, `unverified`, `not_applicable`
- **Allowed `weight` range:** finite number `0.0` to `5.0` (invalid statuses, non-numeric/out-of-range weights, or unknown IDs without a valid `pillar` are skipped with a warning in `scorecard.json`).

## Example `checks.json`
```json
{
  "checks": [
    {
      "id": "lab_lcp_ttfb",
      "status": "pass",
      "note": "Lab LCP 1.9s, TTFB 380ms on mobile throttle (single run)."
    },
    {
      "id": "lab_inp_cls",
      "status": "warn",
      "note": "Lab CLS 0.14 from unsized hero banner at 390x844."
    },
    {
      "id": "mobile_overflow_tap",
      "status": "fail",
      "note": "42px horizontal overflow at 390px; 3 buttons under 24x24px."
    },
    {
      "id": "three_answers_cta",
      "status": "pass",
      "note": "Clear value prop, offer, and primary CTA above the fold."
    },
    {
      "id": "conversion_flow",
      "status": "pass",
      "note": "Walked enquiry form to pre-submit step with clear validation."
    },
    {
      "id": "eeat_and_depth",
      "status": "pass",
      "note": "Named author bio, dated specs, and original product photos."
    },
    {
      "id": "entity_and_fanout",
      "status": "warn",
      "note": "Pricing clear; missing shipping/compatibility sub-questions."
    },
    {
      "id": "rendered_schema",
      "status": "pass",
      "note": "Confirmed rendered Product + Organization JSON-LD matches visible page."
    }
  ]
}
```

## Browser-Overrideable Check IDs (Matches `score_audit.py --list-checks`)
| Check ID | Pillar | Default Source |
| :--- | :--- | :--- |
| `lab_lcp_ttfb` | `performance_cwv` | `browser` |
| `lab_inp_cls` | `performance_cwv` | `browser` |
| `eeat_and_depth` | `onpage_content` | `browser` |
| `rendered_schema` | `structured_data` | `browser` |
| `entity_and_fanout` | `ai_search_readiness` | `browser` |
| `mobile_overflow_tap` | `ux_accessibility_cro` | `browser` |
| `three_answers_cta` | `ux_accessibility_cro` | `browser` |
| `conversion_flow` | `ux_accessibility_cro` | `browser` |

You can also inspect the full catalog at any time:
```bash
python scripts/score_audit.py --list-checks
```
