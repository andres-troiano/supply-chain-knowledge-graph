# Owner Semantic Review Pack (Held-out)

- Seed: `3401`
- Claims: 14
- Human validation: **not completed**
- AI assessments: explicitly non-authoritative

## Claim 1: M3TDOC011 (random_promoted_x2)

### Source text

```
Supplier Assessment — Prism Wroclaw Plant

Q: Does your facility manufacture Flow Module (Ref. M3TITM-012)?
A: Yes. Prism Wroclaw Plant manufactures Flow Module with a typical lead time of 16 days. Filing id M3TDOC011.
```

### Claim payload

```json
{
  "stratum": "random_promoted_x2",
  "document_id": "M3TDOC011",
  "assertion_id": "A1",
  "predicate": "PRODUCES",
  "subject": "M3TFAC-0021",
  "object": "M3TITM-012",
  "evidence_quotations": [
    "A: Yes. Prism Wroclaw Plant manufactures Flow Module with a typical lead time of 16 days."
  ],
  "disposition": "eligible_novel_fact",
  "reason_codes": [
    "eligible_novel_produces"
  ],
  "review_labels_suggested": [
    "supported",
    "partially_supported",
    "unsupported",
    "uncertain",
    "possible_annotation_issue"
  ],
  "human_label": null,
  "ai_assisted_inspection": null
}
```

### AI-assisted assessment (NOT human-validated)

- Suggested: `uncertain`
- See source text and extracted proposition; owner must assign final label.

## Claim 2: M3TDOC012 (random_promoted_x2)

### Source text

```
SUPPLY CHAIN PROFILE — Solace Turin Plant

The facility produces Coupling Ring with a lead time of 12 days and Bearing Cage 21 with a lead time of 21 days. Filing id M3TDOC012.
```

### Claim payload

```json
{
  "stratum": "random_promoted_x2",
  "document_id": "M3TDOC012",
  "assertion_id": "A2",
  "predicate": "PRODUCES",
  "subject": "M3TFAC-0041",
  "object": "M3TITM-021",
  "evidence_quotations": [
    "The facility produces Coupling Ring with a lead time of 12 days and Bearing Cage 21 with a lead time of 21 days."
  ],
  "disposition": "eligible_novel_fact",
  "reason_codes": [
    "eligible_novel_produces"
  ],
  "review_labels_suggested": [
    "supported",
    "partially_supported",
    "unsupported",
    "uncertain",
    "possible_annotation_issue"
  ],
  "human_label": null,
  "ai_assisted_inspection": null
}
```

### AI-assisted assessment (NOT human-validated)

- Suggested: `uncertain`
- See source text and extracted proposition; owner must assign final label.

## Claim 3: M3TDOC064 (random_promoted_x2)

### Source text

```
SUPPLY CHAIN PROFILE — Nova Lyon Plant

The facility produces Centrifugal Pump with a lead time of 16 days and Drive Unit with a lead time of 17 days. Filing id M3TDOC064.
```

### Claim payload

```json
{
  "stratum": "random_promoted_x2",
  "document_id": "M3TDOC064",
  "assertion_id": "A2",
  "predicate": "PRODUCES",
  "subject": "M3TFAC-0011",
  "object": "M3TITM-011",
  "evidence_quotations": [
    "The facility produces Centrifugal Pump with a lead time of 16 days and Drive Unit with a lead time of 17 days."
  ],
  "disposition": "eligible_novel_fact",
  "reason_codes": [
    "eligible_novel_produces"
  ],
  "review_labels_suggested": [
    "supported",
    "partially_supported",
    "unsupported",
    "uncertain",
    "possible_annotation_issue"
  ],
  "human_label": null,
  "ai_assisted_inspection": null
}
```

### AI-assisted assessment (NOT human-validated)

- Suggested: `uncertain`
- See source text and extracted proposition; owner must assign final label.

## Claim 4: M3TDOC063 (random_promoted_x2)

### Source text

```
Supplier Assessment — Ember Lyon Plant

Q: Does your facility manufacture Valve Insert (Ref. M3TITM-008)?
A: Yes. Ember Lyon Plant manufactures Valve Insert with a typical lead time of 20 days. Filing id M3TDOC063.
```

### Claim payload

```json
{
  "stratum": "random_promoted_x2",
  "document_id": "M3TDOC063",
  "assertion_id": "A1",
  "predicate": "PRODUCES",
  "subject": "M3TFAC-0111",
  "object": "M3TITM-008",
  "evidence_quotations": [
    "Ember Lyon Plant manufactures Valve Insert with a typical lead time of 20 days."
  ],
  "disposition": "eligible_novel_fact",
  "reason_codes": [
    "eligible_novel_produces"
  ],
  "review_labels_suggested": [
    "supported",
    "partially_supported",
    "unsupported",
    "uncertain",
    "possible_annotation_issue"
  ],
  "human_label": null,
  "ai_assisted_inspection": null
}
```

### AI-assisted assessment (NOT human-validated)

- Suggested: `uncertain`
- See source text and extracted proposition; owner must assign final label.

## Claim 5: M3TDOC064 (random_promoted_x2)

### Source text

```
SUPPLY CHAIN PROFILE — Nova Lyon Plant

The facility produces Centrifugal Pump with a lead time of 16 days and Drive Unit with a lead time of 17 days. Filing id M3TDOC064.
```

### Claim payload

```json
{
  "stratum": "random_promoted_x2",
  "document_id": "M3TDOC064",
  "assertion_id": "A1",
  "predicate": "PRODUCES",
  "subject": "M3TFAC-0011",
  "object": "M3TITM-013",
  "evidence_quotations": [
    "The facility produces Centrifugal Pump with a lead time of 16 days and Drive Unit with a lead time of 17 days."
  ],
  "disposition": "eligible_novel_fact",
  "reason_codes": [
    "eligible_novel_produces"
  ],
  "review_labels_suggested": [
    "supported",
    "partially_supported",
    "unsupported",
    "uncertain",
    "possible_annotation_issue"
  ],
  "human_label": null,
  "ai_assisted_inspection": null
}
```

### AI-assisted assessment (NOT human-validated)

- Suggested: `uncertain`
- See source text and extracted proposition; owner must assign final label.

## Claim 6: M3TDOC058 (random_promoted_x2)

### Source text

```
CLOSURE NOTICE

The outage previously reported at Forge Wroclaw Plant on 2026-02-21 has been resolved. Full production capacity was restored on 2026-03-14. Filing id M3TDOC058.
```

### Claim payload

```json
{
  "stratum": "random_promoted_x2",
  "document_id": "M3TDOC058",
  "assertion_id": "A1",
  "predicate": "AFFECTS",
  "subject": "DOCINC-M3TDOC058-EV1",
  "object": "M3TFAC-0121",
  "evidence_quotations": [
    "The outage previously reported at Forge Wroclaw Plant on 2026-02-21 has been resolved."
  ],
  "disposition": "eligible_novel_fact",
  "reason_codes": [
    "eligible_novel_affects"
  ],
  "review_labels_suggested": [
    "supported",
    "partially_supported",
    "unsupported",
    "uncertain",
    "possible_annotation_issue"
  ],
  "human_label": null,
  "ai_assisted_inspection": null
}
```

### AI-assisted assessment (NOT human-validated)

- Suggested: `uncertain`
- See source text and extracted proposition; owner must assign final label.

## Claim 7: M3TDOC059 (rejected_assertion)

### Source text

```
REGULATORY NOTIFICATION

A regulatory filing from Prism Wroclaw Plant indicates that a transportation disruption has affected operations at this site. The filing does not specify an occurrence date. Filing id M3TDOC059.
```

### Claim payload

```json
{
  "stratum": "rejected_assertion",
  "document_id": "M3TDOC059",
  "assertion_id": "A1",
  "predicate": "AFFECTS",
  "subject": "DOCINC-M3TDOC059-EV1",
  "object": "M3TFAC-0021",
  "evidence_quotations": [
    "a transportation disruption has affected operations at this site"
  ],
  "disposition": "missing_required_attribute",
  "reason_codes": [
    "missing_incident_type",
    "missing_incident_date",
    "missing_incident_status"
  ],
  "review_labels_suggested": [
    "supported",
    "partially_supported",
    "unsupported",
    "uncertain",
    "possible_annotation_issue"
  ],
  "human_label": null,
  "ai_assisted_inspection": null
}
```

### AI-assisted assessment (NOT human-validated)

- Suggested: `uncertain`
- See source text and extracted proposition; owner must assign final label.

## Claim 8: M3TDOC056 (rejected_assertion)

### Source text

```
Risk Disclosure: If severe weather conditions materialize in Manchester, Zenith Manchester Plant may face an operational disruption affecting Q3 delivery schedules. This disclosure is as of 2026-03-12. Filing id M3TDOC056.
```

### Claim payload

```json
{
  "stratum": "rejected_assertion",
  "document_id": "M3TDOC056",
  "assertion_id": "A1",
  "predicate": "AFFECTS",
  "subject": "DOCINC-M3TDOC056-EV1",
  "object": "M3TFAC-0071",
  "evidence_quotations": [
    "If severe weather conditions materialize in Manchester, Zenith Manchester Plant may face an operational disruption affecting Q3 delivery schedules."
  ],
  "disposition": "planned_or_conditional",
  "reason_codes": [
    "planned_or_conditional",
    "future_incident"
  ],
  "review_labels_suggested": [
    "supported",
    "partially_supported",
    "unsupported",
    "uncertain",
    "possible_annotation_issue"
  ],
  "human_label": null,
  "ai_assisted_inspection": null
}
```

### AI-assisted assessment (NOT human-validated)

- Suggested: `uncertain`
- See source text and extracted proposition; owner must assign final label.

## Claim 9: M3TDOC031 (rejected_assertion)

### Source text

```
Supply chain advisory: Ember Lyon Plant may encounter supply interruptions due to regional instability near Lyon. Downstream customers are advised to review buffer levels. Filing id M3TDOC031.
```

### Claim payload

```json
{
  "stratum": "rejected_assertion",
  "document_id": "M3TDOC031",
  "assertion_id": "A1",
  "predicate": "AFFECTS",
  "subject": "DOCINC-M3TDOC031-EV1",
  "object": "M3TFAC-0111",
  "evidence_quotations": [
    "Ember Lyon Plant may encounter supply interruptions due to regional instability near Lyon."
  ],
  "disposition": "possible_only",
  "reason_codes": [
    "possible_only",
    "missing_incident_type",
    "missing_incident_date",
    "missing_incident_status"
  ],
  "review_labels_suggested": [
    "supported",
    "partially_supported",
    "unsupported",
    "uncertain",
    "possible_annotation_issue"
  ],
  "human_label": null,
  "ai_assisted_inspection": null
}
```

### AI-assisted assessment (NOT human-validated)

- Suggested: `uncertain`
- See source text and extracted proposition; owner must assign final label.

## Claim 10: M3TDOC009 (rejected_assertion)

### Source text

```
RISK DISPATCH — 2026-01-24
A flooding event has been confirmed in the Munich area. Beacon Munich Plant is reported as affected, with operations suspended. Neighbouring Cipher Gothenburg Plant has confirmed it remains unaffected by the event. Filing id M3TDOC009.
```

### Claim payload

```json
{
  "stratum": "rejected_assertion",
  "document_id": "M3TDOC009",
  "assertion_id": "A2",
  "predicate": "AFFECTS",
  "subject": "DOCINC-M3TDOC009-EV1",
  "object": "M3TFAC-0101",
  "evidence_quotations": [
    "Neighbouring Cipher Gothenburg Plant has confirmed it remains unaffected by the event."
  ],
  "disposition": "negative_assertion",
  "reason_codes": [
    "negative_assertion",
    "missing_incident_status"
  ],
  "review_labels_suggested": [
    "supported",
    "partially_supported",
    "unsupported",
    "uncertain",
    "possible_annotation_issue"
  ],
  "human_label": null,
  "ai_assisted_inspection": null
}
```

### AI-assisted assessment (NOT human-validated)

- Suggested: `uncertain`
- See source text and extracted proposition; owner must assign final label.

## Claim 11: None (domain_counterfactual_admitted)

### Source text

```

```

### Claim payload

```json
{
  "stratum": "domain_counterfactual_admitted",
  "edge": [
    "AFFECTS",
    "DOCINC-M3TDOC009-EV1",
    "M3TFAC-0092"
  ],
  "review_labels_suggested": [
    "supported",
    "partially_supported",
    "unsupported",
    "uncertain",
    "possible_annotation_issue"
  ],
  "human_label": null,
  "note": "Fact admitted only under analytical attribute optionality"
}
```

### AI-assisted assessment (NOT human-validated)

- Suggested: `uncertain`
- See source text and extracted proposition; owner must assign final label.

## Claim 12: None (domain_counterfactual_admitted)

### Source text

```

```

### Claim payload

```json
{
  "stratum": "domain_counterfactual_admitted",
  "edge": [
    "AFFECTS",
    "DOCINC-M3TDOC021-EV1",
    "M3TFAC-0122"
  ],
  "review_labels_suggested": [
    "supported",
    "partially_supported",
    "unsupported",
    "uncertain",
    "possible_annotation_issue"
  ],
  "human_label": null,
  "note": "Fact admitted only under analytical attribute optionality"
}
```

### AI-assisted assessment (NOT human-validated)

- Suggested: `uncertain`
- See source text and extracted proposition; owner must assign final label.

## Claim 13: None (domain_counterfactual_admitted)

### Source text

```

```

### Claim payload

```json
{
  "stratum": "domain_counterfactual_admitted",
  "edge": [
    "AFFECTS",
    "DOCINC-M3TDOC047-EV1",
    "M3TFAC-0111"
  ],
  "review_labels_suggested": [
    "supported",
    "partially_supported",
    "unsupported",
    "uncertain",
    "possible_annotation_issue"
  ],
  "human_label": null,
  "note": "Fact admitted only under analytical attribute optionality"
}
```

### AI-assisted assessment (NOT human-validated)

- Suggested: `uncertain`
- See source text and extracted proposition; owner must assign final label.

## Claim 14: None (domain_counterfactual_admitted)

### Source text

```

```

### Claim payload

```json
{
  "stratum": "domain_counterfactual_admitted",
  "edge": [
    "AFFECTS",
    "DOCINC-M3TDOC061-EV1",
    "M3TFAC-0062"
  ],
  "review_labels_suggested": [
    "supported",
    "partially_supported",
    "unsupported",
    "uncertain",
    "possible_annotation_issue"
  ],
  "human_label": null,
  "note": "Fact admitted only under analytical attribute optionality"
}
```

### AI-assisted assessment (NOT human-validated)

- Suggested: `uncertain`
- See source text and extracted proposition; owner must assign final label.
