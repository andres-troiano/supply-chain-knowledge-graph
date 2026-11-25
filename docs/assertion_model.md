# Assertion Model (M3.1 v1.1)

## Document representation

`Document.text` is the only evidence-addressable string. Title is metadata. `content_hash` is SHA-256 of UTF-8 text.

## Mentions and events

Mentions are document-local and do not carry canonical ids. Multiple mentions may corefer via `contextual_references`.

`ExtractedIncident` supports optional `attribute_evidence` for `event_type`, `occurrence_date`, and `reported_status`. Missing optional fields must not receive fabricated evidence. An expected recovery date does not establish `resolved` status.

Future canonical incident ids: `DOCINC-{document_id}-{local_event_id}`.

## Typed assertions

Required dimensions:

| Field | Role |
|---|---|
| `polarity` | positive / negative |
| `modality` | asserted / possible / planned / conditional / unknown |
| `temporal_scope` | current_at_publication / historical / future / unspecified |
| `source_stance` | endorsed / reported / rejected / unclear |
| `attributed_to` | optional third-party attribution label |

These dimensions are independent. Do not collapse them into a confidence score.

### Source stance

- **endorsed** — document presents the proposition as valid (default for ordinary factual reporting).
- **reported** — attributed to another source without clear endorsement.
- **rejected** — document disputes the proposition (preserve the proposition for M4; not materialization-eligible).
- **unclear** — stance cannot be determined.

Example (FXDOC12): a trade directory claim that Pacific operates Meridian Stuttgart is annotated as positive OPERATES with `source_stance=rejected` and `attributed_to="trade directory"`.

Ordinary direct reporting (“X was affected”) is endorsed asserted content, not automatically “reported.”

### Modality × temporal scope

| Example | Modality | Temporal |
|---|---|---|
| “may have been affected yesterday” | possible | historical |
| “may be affected next week” (no if) | possible | future |
| “If rainfall intensifies, may be affected” | conditional | future |
| “plans to start production in Q4” | planned | future |

### Predicate-specific attributes

`PRODUCES` uses typed `ProducesAttributes` (`attribute_kind="produces"`):

- `lead_time_status`: stated | missing | ambiguous
- stated requires `lead_time_days ≥ 0`
- optional `ceased_as_of` / `ceased_as_of_precision` for cessation boundaries

`OPERATES` / `AFFECTS` use typed attribute models with `attribute_kind` discriminators.

### Production cessation

“Discontinued Temperature Sensor production in 2023” yields **two** endorsed assertions when linguistically supported:

1. Positive historical PRODUCES with `ceased_as_of=2023` (`historical_not_current`)
2. Negative current PRODUCES (`negative_assertion`)

Do not assume indefinite future non-production beyond what the text and benchmark as-of date support.

### Corroboration

| Case | Eligibility (M3 frozen policy) | M4.1 live default |
|---|---|---|
| Novel PRODUCES missing LT | `missing_required_attribute` | eligible novel fact (LT unknown) |
| Existing PRODUCES, LT omitted | `eligible_relationship_corroboration` | unchanged |
| Existing PRODUCES, matching LT stated | `eligible_attribute_corroboration` | unchanged |
| Existing PRODUCES, conflicting LT | `attribute_conflict` | unchanged |

Ambiguous stated lead times remain non-optional under both policies (not converted to unknown).

### Evidence contract

Grounded assertions require exact offsets (`document.text[start:end] == quote`).

Future raw extraction may return quotations without offsets; recovery uses deterministic `align_quote_to_offsets` and must not silently pick among repeated quotations.

Optional `stance_evidence_spans` support stance/attribution wording.

### M1 compatibility

- Incident materialization needs type, `start_date`, status, ≥1 AFFECTS.
- PRODUCES materialization needs `lead_time_days`.
- OPERATES must not overwrite ERP authority.
- Only `source_stance=endorsed` claims are candidates under the planned conservative promotion policy.
