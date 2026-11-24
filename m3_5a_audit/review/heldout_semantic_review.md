# Held-out semantic review (owner-reviewable export)

- Partition: `heldout_test`
- Seed: `3401`
- Claims: `14`
- Sampling: `{"random_promoted_x2": 6, "rejected_assertions": 4, "domain_counterfactual_admitted": 4, "note": "Targeted diagnostic examples (incorrect promotions) added post-metrics in Phase B"}`

> **DISCLAIMER:** AI-assisted semantic assessments only. **Not human validation.** `human_label` is null for every claim.

## Claim 1: random_promoted_x2 — PRODUCES

- Document: `M3TDOC011` / Assertion: `A1`
- Proposition: `PRODUCES(M3TFAC-0021, M3TITM-012)`
- Runtime disposition: `eligible_novel_fact` reasons=`['eligible_novel_produces']`
- Human label: `null` (NOT_PERFORMED)

### Full source document text

```
Supplier Assessment — Prism Wroclaw Plant

Q: Does your facility manufacture Flow Module (Ref. M3TITM-012)?
A: Yes. Prism Wroclaw Plant manufactures Flow Module with a typical lead time of 16 days. Filing id M3TDOC011.
```

### Evidence spans

- “A: Yes. Prism Wroclaw Plant manufactures Flow Module with a typical lead time of 16 days.”

### Extracted proposition

```json
{
  "assertion_id": "A1",
  "document_id": "M3TDOC011",
  "subject_reference": {
    "kind": "mention",
    "entity_type": "Facility",
    "mention_id": "M1"
  },
  "predicate": "PRODUCES",
  "object_reference": {
    "kind": "mention",
    "entity_type": "Item",
    "mention_id": "M2"
  },
  "polarity": "positive",
  "modality": "asserted",
  "temporal_scope": "current_at_publication",
  "source_stance": "endorsed",
  "attributed_to": null,
  "relationship_attributes": {
    "attribute_kind": "produces",
    "lead_time_days": 16,
    "lead_time_text": "16 days",
    "lead_time_status": "stated",
    "ceased_as_of": null,
    "ceased_as_of_precision": null,
    "notes": "The source answers 'Yes' to the manufacturing question and states a typical lead time of 16 days."
  },
  "evidence_spans": [
    {
      "quote": "A: Yes. Prism Wroclaw Plant manufactures Flow Module with a typical lead time of 16 days.",
      "start": 108,
      "end": 197
    }
  ],
  "stance_evidence_spans": [],
  "notes": null
}
```

### Identities

```json
{
  "runtime": {
    "subject": {
      "canonical_id": "M3TFAC-0021",
      "resolution_status": "accepted",
      "reason": "accepted_by_threshold_and_margin",
      "local_ref_id": "LE1"
    },
    "object": {
      "canonical_id": "M3TITM-012",
      "resolution_status": "accepted",
      "reason": "unique_name_or_alias",
      "local_ref_id": "M2"
    }
  },
  "gold": [
    {
      "mention_id": "M1",
      "entity_type": "Facility",
      "identity_status": "match",
      "canonical_id": "M3TFAC-0021",
      "candidate_canonical_ids": [],
      "underlying_identity": null,
      "notes": null
    },
    {
      "mention_id": "M2",
      "entity_type": "Item",
      "identity_status": "match",
      "canonical_id": "M3TITM-012",
      "candidate_canonical_ids": [],
      "underlying_identity": null,
      "notes": null
    }
  ]
}
```

### Attributes

```json
{
  "relationship_attributes": {
    "lead_time_days": 16,
    "lead_time_text": "16 days",
    "lead_time_status": "stated",
    "ceased_as_of": null,
    "ceased_as_of_precision": null
  },
  "incident_attributes": null
}
```

### AI-assisted semantic assessment (NOT human validation)

- Label: **AI_ASSISTED_SEMANTIC_ASSESSMENT**
- not_human_validation: `True`
- Support category: `apparently_supported_pending_owner_review`
- Judgment: AI_ASSISTED_JUDGMENT: promoted claim appears to have direct evidence span overlap; owner should verify entity identity and attribute fidelity
- Structural cue match: `True`
- In Ref A (if edge): `None`
- Gold eligibility: `{'assertion_id': 'A1', 'disposition': 'eligible_novel_fact', 'notes': None}`

---

## Claim 2: random_promoted_x2 — PRODUCES

- Document: `M3TDOC012` / Assertion: `A2`
- Proposition: `PRODUCES(M3TFAC-0041, M3TITM-021)`
- Runtime disposition: `eligible_novel_fact` reasons=`['eligible_novel_produces']`
- Human label: `null` (NOT_PERFORMED)

### Full source document text

```
SUPPLY CHAIN PROFILE — Solace Turin Plant

The facility produces Coupling Ring with a lead time of 12 days and Bearing Cage 21 with a lead time of 21 days. Filing id M3TDOC012.
```

### Evidence spans

- “The facility produces Coupling Ring with a lead time of 12 days and Bearing Cage 21 with a lead time of 21 days.”

### Extracted proposition

```json
{
  "assertion_id": "A2",
  "document_id": "M3TDOC012",
  "subject_reference": {
    "kind": "mention",
    "entity_type": "Facility",
    "mention_id": "M1"
  },
  "predicate": "PRODUCES",
  "object_reference": {
    "kind": "mention",
    "entity_type": "Item",
    "mention_id": "M3"
  },
  "polarity": "positive",
  "modality": "asserted",
  "temporal_scope": "current_at_publication",
  "source_stance": "endorsed",
  "attributed_to": null,
  "relationship_attributes": {
    "attribute_kind": "produces",
    "lead_time_days": 21,
    "lead_time_text": "21 days",
    "lead_time_status": "stated",
    "ceased_as_of": null,
    "ceased_as_of_precision": null,
    "notes": null
  },
  "evidence_spans": [
    {
      "quote": "The facility produces Coupling Ring with a lead time of 12 days and Bearing Cage 21 with a lead time of 21 days.",
      "start": 43,
      "end": 155
    }
  ],
  "stance_evidence_spans": [],
  "notes": null
}
```

### Identities

```json
{
  "runtime": {
    "subject": {
      "canonical_id": "M3TFAC-0041",
      "resolution_status": "accepted",
      "reason": "accepted_by_threshold_and_margin",
      "local_ref_id": "LE1"
    },
    "object": {
      "canonical_id": "M3TITM-021",
      "resolution_status": "accepted",
      "reason": "unique_name_or_alias",
      "local_ref_id": "M3"
    }
  },
  "gold": [
    {
      "mention_id": "M1",
      "entity_type": "Facility",
      "identity_status": "match",
      "canonical_id": "M3TFAC-0041",
      "candidate_canonical_ids": [],
      "underlying_identity": null,
      "notes": null
    },
    {
      "mention_id": "M2",
      "entity_type": "Item",
      "identity_status": "match",
      "canonical_id": "M3TITM-017",
      "candidate_canonical_ids": [],
      "underlying_identity": null,
      "notes": null
    },
    {
      "mention_id": "M3",
      "entity_type": "Item",
      "identity_status": "match",
      "canonical_id": "M3TITM-021",
      "candidate_canonical_ids": [],
      "underlying_identity": null,
      "notes": null
    }
  ]
}
```

### Attributes

```json
{
  "relationship_attributes": {
    "lead_time_days": 21,
    "lead_time_text": "21 days",
    "lead_time_status": "stated",
    "ceased_as_of": null,
    "ceased_as_of_precision": null
  },
  "incident_attributes": null
}
```

### AI-assisted semantic assessment (NOT human validation)

- Label: **AI_ASSISTED_SEMANTIC_ASSESSMENT**
- not_human_validation: `True`
- Support category: `apparently_supported_pending_owner_review`
- Judgment: AI_ASSISTED_JUDGMENT: promoted claim appears to have direct evidence span overlap; owner should verify entity identity and attribute fidelity
- Structural cue match: `True`
- In Ref A (if edge): `None`
- Gold eligibility: `{'assertion_id': 'A2', 'disposition': 'eligible_novel_fact', 'notes': None}`

---

## Claim 3: random_promoted_x2 — PRODUCES

- Document: `M3TDOC064` / Assertion: `A2`
- Proposition: `PRODUCES(M3TFAC-0011, M3TITM-011)`
- Runtime disposition: `eligible_novel_fact` reasons=`['eligible_novel_produces']`
- Human label: `null` (NOT_PERFORMED)

### Full source document text

```
SUPPLY CHAIN PROFILE — Nova Lyon Plant

The facility produces Centrifugal Pump with a lead time of 16 days and Drive Unit with a lead time of 17 days. Filing id M3TDOC064.
```

### Evidence spans

- “The facility produces Centrifugal Pump with a lead time of 16 days and Drive Unit with a lead time of 17 days.”

### Extracted proposition

```json
{
  "assertion_id": "A2",
  "document_id": "M3TDOC064",
  "subject_reference": {
    "kind": "mention",
    "entity_type": "Facility",
    "mention_id": "M1"
  },
  "predicate": "PRODUCES",
  "object_reference": {
    "kind": "mention",
    "entity_type": "Item",
    "mention_id": "M3"
  },
  "polarity": "positive",
  "modality": "asserted",
  "temporal_scope": "current_at_publication",
  "source_stance": "endorsed",
  "attributed_to": null,
  "relationship_attributes": {
    "attribute_kind": "produces",
    "lead_time_days": 17,
    "lead_time_text": "17 days",
    "lead_time_status": "stated",
    "ceased_as_of": null,
    "ceased_as_of_precision": null,
    "notes": null
  },
  "evidence_spans": [
    {
      "quote": "The facility produces Centrifugal Pump with a lead time of 16 days and Drive Unit with a lead time of 17 days.",
      "start": 40,
      "end": 150
    }
  ],
  "stance_evidence_spans": [],
  "notes": null
}
```

### Identities

```json
{
  "runtime": {
    "subject": {
      "canonical_id": "M3TFAC-0011",
      "resolution_status": "accepted",
      "reason": "accepted_by_threshold_and_margin",
      "local_ref_id": "LE1"
    },
    "object": {
      "canonical_id": "M3TITM-011",
      "resolution_status": "accepted",
      "reason": "unique_name_or_alias",
      "local_ref_id": "M3"
    }
  },
  "gold": [
    {
      "mention_id": "M1",
      "entity_type": "Facility",
      "identity_status": "match",
      "canonical_id": "M3TFAC-0011",
      "candidate_canonical_ids": [],
      "underlying_identity": null,
      "notes": null
    },
    {
      "mention_id": "M2",
      "entity_type": "Item",
      "identity_status": "match",
      "canonical_id": "M3TITM-013",
      "candidate_canonical_ids": [],
      "underlying_identity": null,
      "notes": null
    },
    {
      "mention_id": "M3",
      "entity_type": "Item",
      "identity_status": "match",
      "canonical_id": "M3TITM-011",
      "candidate_canonical_ids": [],
      "underlying_identity": null,
      "notes": null
    }
  ]
}
```

### Attributes

```json
{
  "relationship_attributes": {
    "lead_time_days": 17,
    "lead_time_text": "17 days",
    "lead_time_status": "stated",
    "ceased_as_of": null,
    "ceased_as_of_precision": null
  },
  "incident_attributes": null
}
```

### AI-assisted semantic assessment (NOT human validation)

- Label: **AI_ASSISTED_SEMANTIC_ASSESSMENT**
- not_human_validation: `True`
- Support category: `apparently_supported_pending_owner_review`
- Judgment: AI_ASSISTED_JUDGMENT: promoted claim appears to have direct evidence span overlap; owner should verify entity identity and attribute fidelity
- Structural cue match: `True`
- In Ref A (if edge): `None`
- Gold eligibility: `{'assertion_id': 'A2', 'disposition': 'eligible_novel_fact', 'notes': None}`

---

## Claim 4: random_promoted_x2 — PRODUCES

- Document: `M3TDOC063` / Assertion: `A1`
- Proposition: `PRODUCES(M3TFAC-0111, M3TITM-008)`
- Runtime disposition: `eligible_novel_fact` reasons=`['eligible_novel_produces']`
- Human label: `null` (NOT_PERFORMED)

### Full source document text

```
Supplier Assessment — Ember Lyon Plant

Q: Does your facility manufacture Valve Insert (Ref. M3TITM-008)?
A: Yes. Ember Lyon Plant manufactures Valve Insert with a typical lead time of 20 days. Filing id M3TDOC063.
```

### Evidence spans

- “Ember Lyon Plant manufactures Valve Insert with a typical lead time of 20 days.”

### Extracted proposition

```json
{
  "assertion_id": "A1",
  "document_id": "M3TDOC063",
  "subject_reference": {
    "kind": "mention",
    "entity_type": "Facility",
    "mention_id": "M1"
  },
  "predicate": "PRODUCES",
  "object_reference": {
    "kind": "mention",
    "entity_type": "Item",
    "mention_id": "M2"
  },
  "polarity": "positive",
  "modality": "asserted",
  "temporal_scope": "current_at_publication",
  "source_stance": "endorsed",
  "attributed_to": null,
  "relationship_attributes": {
    "attribute_kind": "produces",
    "lead_time_days": 20,
    "lead_time_text": "20 days",
    "lead_time_status": "stated",
    "ceased_as_of": null,
    "ceased_as_of_precision": null,
    "notes": "Typical lead time stated."
  },
  "evidence_spans": [
    {
      "quote": "Ember Lyon Plant manufactures Valve Insert with a typical lead time of 20 days.",
      "start": 114,
      "end": 193
    }
  ],
  "stance_evidence_spans": [],
  "notes": null
}
```

### Identities

```json
{
  "runtime": {
    "subject": {
      "canonical_id": "M3TFAC-0111",
      "resolution_status": "accepted",
      "reason": "accepted_by_threshold_and_margin",
      "local_ref_id": "LE1"
    },
    "object": {
      "canonical_id": "M3TITM-008",
      "resolution_status": "accepted",
      "reason": "unique_name_or_alias",
      "local_ref_id": "M2"
    }
  },
  "gold": [
    {
      "mention_id": "M1",
      "entity_type": "Facility",
      "identity_status": "match",
      "canonical_id": "M3TFAC-0111",
      "candidate_canonical_ids": [],
      "underlying_identity": null,
      "notes": null
    },
    {
      "mention_id": "M2",
      "entity_type": "Item",
      "identity_status": "match",
      "canonical_id": "M3TITM-008",
      "candidate_canonical_ids": [],
      "underlying_identity": null,
      "notes": null
    }
  ]
}
```

### Attributes

```json
{
  "relationship_attributes": {
    "lead_time_days": 20,
    "lead_time_text": "20 days",
    "lead_time_status": "stated",
    "ceased_as_of": null,
    "ceased_as_of_precision": null
  },
  "incident_attributes": null
}
```

### AI-assisted semantic assessment (NOT human validation)

- Label: **AI_ASSISTED_SEMANTIC_ASSESSMENT**
- not_human_validation: `True`
- Support category: `apparently_supported_pending_owner_review`
- Judgment: AI_ASSISTED_JUDGMENT: promoted claim appears to have direct evidence span overlap; owner should verify entity identity and attribute fidelity
- Structural cue match: `True`
- In Ref A (if edge): `None`
- Gold eligibility: `{'assertion_id': 'A1', 'disposition': 'eligible_novel_fact', 'notes': None}`

---

## Claim 5: random_promoted_x2 — PRODUCES

- Document: `M3TDOC064` / Assertion: `A1`
- Proposition: `PRODUCES(M3TFAC-0011, M3TITM-013)`
- Runtime disposition: `eligible_novel_fact` reasons=`['eligible_novel_produces']`
- Human label: `null` (NOT_PERFORMED)

### Full source document text

```
SUPPLY CHAIN PROFILE — Nova Lyon Plant

The facility produces Centrifugal Pump with a lead time of 16 days and Drive Unit with a lead time of 17 days. Filing id M3TDOC064.
```

### Evidence spans

- “The facility produces Centrifugal Pump with a lead time of 16 days and Drive Unit with a lead time of 17 days.”

### Extracted proposition

```json
{
  "assertion_id": "A1",
  "document_id": "M3TDOC064",
  "subject_reference": {
    "kind": "mention",
    "entity_type": "Facility",
    "mention_id": "M1"
  },
  "predicate": "PRODUCES",
  "object_reference": {
    "kind": "mention",
    "entity_type": "Item",
    "mention_id": "M2"
  },
  "polarity": "positive",
  "modality": "asserted",
  "temporal_scope": "current_at_publication",
  "source_stance": "endorsed",
  "attributed_to": null,
  "relationship_attributes": {
    "attribute_kind": "produces",
    "lead_time_days": 16,
    "lead_time_text": "16 days",
    "lead_time_status": "stated",
    "ceased_as_of": null,
    "ceased_as_of_precision": null,
    "notes": null
  },
  "evidence_spans": [
    {
      "quote": "The facility produces Centrifugal Pump with a lead time of 16 days and Drive Unit with a lead time of 17 days.",
      "start": 40,
      "end": 150
    }
  ],
  "stance_evidence_spans": [],
  "notes": null
}
```

### Identities

```json
{
  "runtime": {
    "subject": {
      "canonical_id": "M3TFAC-0011",
      "resolution_status": "accepted",
      "reason": "accepted_by_threshold_and_margin",
      "local_ref_id": "LE1"
    },
    "object": {
      "canonical_id": "M3TITM-013",
      "resolution_status": "accepted",
      "reason": "unique_name_or_alias",
      "local_ref_id": "M2"
    }
  },
  "gold": [
    {
      "mention_id": "M1",
      "entity_type": "Facility",
      "identity_status": "match",
      "canonical_id": "M3TFAC-0011",
      "candidate_canonical_ids": [],
      "underlying_identity": null,
      "notes": null
    },
    {
      "mention_id": "M2",
      "entity_type": "Item",
      "identity_status": "match",
      "canonical_id": "M3TITM-013",
      "candidate_canonical_ids": [],
      "underlying_identity": null,
      "notes": null
    },
    {
      "mention_id": "M3",
      "entity_type": "Item",
      "identity_status": "match",
      "canonical_id": "M3TITM-011",
      "candidate_canonical_ids": [],
      "underlying_identity": null,
      "notes": null
    }
  ]
}
```

### Attributes

```json
{
  "relationship_attributes": {
    "lead_time_days": 16,
    "lead_time_text": "16 days",
    "lead_time_status": "stated",
    "ceased_as_of": null,
    "ceased_as_of_precision": null
  },
  "incident_attributes": null
}
```

### AI-assisted semantic assessment (NOT human validation)

- Label: **AI_ASSISTED_SEMANTIC_ASSESSMENT**
- not_human_validation: `True`
- Support category: `apparently_supported_pending_owner_review`
- Judgment: AI_ASSISTED_JUDGMENT: promoted claim appears to have direct evidence span overlap; owner should verify entity identity and attribute fidelity
- Structural cue match: `True`
- In Ref A (if edge): `None`
- Gold eligibility: `{'assertion_id': 'A1', 'disposition': 'eligible_novel_fact', 'notes': None}`

---

## Claim 6: random_promoted_x2 — AFFECTS

- Document: `M3TDOC058` / Assertion: `A1`
- Proposition: `AFFECTS(DOCINC-M3TDOC058-EV1, M3TFAC-0121)`
- Runtime disposition: `eligible_novel_fact` reasons=`['eligible_novel_affects']`
- Human label: `null` (NOT_PERFORMED)

### Full source document text

```
CLOSURE NOTICE

The outage previously reported at Forge Wroclaw Plant on 2026-02-21 has been resolved. Full production capacity was restored on 2026-03-14. Filing id M3TDOC058.
```

### Evidence spans

- “The outage previously reported at Forge Wroclaw Plant on 2026-02-21 has been resolved.”

### Extracted proposition

```json
{
  "assertion_id": "A1",
  "document_id": "M3TDOC058",
  "subject_reference": {
    "kind": "local_event",
    "entity_type": "Incident",
    "local_event_id": "EV1"
  },
  "predicate": "AFFECTS",
  "object_reference": {
    "kind": "mention",
    "entity_type": "Facility",
    "mention_id": "M1"
  },
  "polarity": "positive",
  "modality": "asserted",
  "temporal_scope": "historical",
  "source_stance": "endorsed",
  "attributed_to": null,
  "relationship_attributes": {
    "attribute_kind": "affects",
    "notes": "Outage at facility, resolved by publication."
  },
  "evidence_spans": [
    {
      "quote": "The outage previously reported at Forge Wroclaw Plant on 2026-02-21 has been resolved.",
      "start": 16,
      "end": 102
    }
  ],
  "stance_evidence_spans": [],
  "notes": null
}
```

### Identities

```json
{
  "runtime": {
    "subject": {
      "canonical_id": "DOCINC-M3TDOC058-EV1",
      "resolution_status": "new_incident",
      "reason": "new_document_incident",
      "local_ref_id": "EV1"
    },
    "object": {
      "canonical_id": "M3TFAC-0121",
      "resolution_status": "accepted",
      "reason": "accepted_by_threshold_and_margin",
      "local_ref_id": "LE1"
    }
  },
  "gold": [
    {
      "mention_id": "M1",
      "entity_type": "Facility",
      "identity_status": "match",
      "canonical_id": "M3TFAC-0121",
      "candidate_canonical_ids": [],
      "underlying_identity": null,
      "notes": null
    }
  ]
}
```

### Attributes

```json
{
  "relationship_attributes": {},
  "incident_attributes": {
    "type": "outage",
    "type_original": "outage",
    "type_normalization": {
      "original": "outage",
      "normalized": "outage",
      "status": "canonical",
      "rule_id": "exact.m1_canonical",
      "message": "already an M1 IncidentType value",
      "version": "m3.2-incident-type-norm-1.0.0"
    },
    "start_date": "2026-02-21",
    "start_date_text": "2026-02-21",
    "status": "resolved",
    "status_original": "resolved",
    "status_normalization": {
      "original": "resolved",
      "normalized": "resolved",
      "status": "canonical",
      "rule_id": "exact.m1_canonical",
      "message": "already an M1 IncidentStatus value",
      "version": "m3.3-incident-status-norm-1.0.0"
    },
    "description": "Outage previously reported at Forge Wroclaw Plant"
  }
}
```

### AI-assisted semantic assessment (NOT human validation)

- Label: **AI_ASSISTED_SEMANTIC_ASSESSMENT**
- not_human_validation: `True`
- Support category: `apparently_supported_pending_owner_review`
- Judgment: AI_ASSISTED_JUDGMENT: promoted claim appears to have direct evidence span overlap; owner should verify entity identity and attribute fidelity
- Structural cue match: `True`
- In Ref A (if edge): `None`
- Gold eligibility: `{'assertion_id': 'A1', 'disposition': 'eligible_novel_fact', 'notes': None}`

---

## Claim 7: rejected_assertion — AFFECTS

- Document: `M3TDOC059` / Assertion: `A1`
- Proposition: `AFFECTS(DOCINC-M3TDOC059-EV1, M3TFAC-0021)`
- Runtime disposition: `missing_required_attribute` reasons=`['missing_incident_type', 'missing_incident_date', 'missing_incident_status']`
- Human label: `null` (NOT_PERFORMED)

### Full source document text

```
REGULATORY NOTIFICATION

A regulatory filing from Prism Wroclaw Plant indicates that a transportation disruption has affected operations at this site. The filing does not specify an occurrence date. Filing id M3TDOC059.
```

### Evidence spans

- “a transportation disruption has affected operations at this site”

### Extracted proposition

```json
{
  "assertion_id": "A1",
  "document_id": "M3TDOC059",
  "subject_reference": {
    "kind": "local_event",
    "entity_type": "Incident",
    "local_event_id": "EV1"
  },
  "predicate": "AFFECTS",
  "object_reference": {
    "kind": "mention",
    "entity_type": "Facility",
    "mention_id": "M1"
  },
  "polarity": "positive",
  "modality": "asserted",
  "temporal_scope": "current_at_publication",
  "source_stance": "endorsed",
  "attributed_to": "a regulatory filing",
  "relationship_attributes": {
    "attribute_kind": "affects",
    "notes": null
  },
  "evidence_spans": [
    {
      "quote": "a transportation disruption has affected operations at this site",
      "start": 85,
      "end": 149
    }
  ],
  "stance_evidence_spans": [
    {
      "quote": "A regulatory filing from Prism Wroclaw Plant indicates that",
      "start": 25,
      "end": 84
    }
  ],
  "notes": "Occurrence date not specified."
}
```

### Identities

```json
{
  "runtime": {
    "subject": {
      "canonical_id": "DOCINC-M3TDOC059-EV1",
      "resolution_status": "new_incident",
      "reason": "new_document_incident",
      "local_ref_id": "EV1"
    },
    "object": {
      "canonical_id": "M3TFAC-0021",
      "resolution_status": "accepted",
      "reason": "accepted_by_threshold_and_margin",
      "local_ref_id": "LE1"
    }
  },
  "gold": [
    {
      "mention_id": "M1",
      "entity_type": "Facility",
      "identity_status": "match",
      "canonical_id": "M3TFAC-0021",
      "candidate_canonical_ids": [],
      "underlying_identity": null,
      "notes": null
    }
  ]
}
```

### Attributes

```json
{
  "relationship_attributes": {},
  "incident_attributes": {
    "type": null,
    "type_original": "transportation_disruption",
    "type_normalization": {
      "original": "transportation_disruption",
      "normalized": null,
      "status": "abstain_unsupported",
      "rule_id": "abstain.unsupported",
      "message": "no justified mapping to M1 IncidentType vocabulary",
      "version": "m3.2-incident-type-norm-1.0.0"
    },
    "start_date": null,
    "start_date_text": null,
    "status": null,
    "status_original": "reported",
    "status_normalization": {
      "original": "reported",
      "normalized": null,
      "status": "abstain_ambiguous",
      "rule_id": "abstain.ambiguous_or_facility_state",
      "message": "label is a reporting verb, occurrence verb, review state, or facility operational phrasing \u2014 not a justified incident status",
      "version": "m3.3-incident-status-norm-1.0.0"
    },
    "description": "Transportation disruption affecting operations at Prism Wroclaw Plant"
  }
}
```

### AI-assisted semantic assessment (NOT human validation)

- Label: **AI_ASSISTED_SEMANTIC_ASSESSMENT**
- not_human_validation: `True`
- Support category: `needs_owner_review`
- Judgment: AI_ASSISTED_JUDGMENT: inspect evidence spans vs asserted endpoints/attributes; no human validation performed
- Structural cue match: `True`
- In Ref A (if edge): `None`
- Gold eligibility: `{'assertion_id': 'A1', 'disposition': 'missing_required_attribute', 'notes': None}`

---

## Claim 8: rejected_assertion — AFFECTS

- Document: `M3TDOC056` / Assertion: `A1`
- Proposition: `AFFECTS(DOCINC-M3TDOC056-EV1, M3TFAC-0071)`
- Runtime disposition: `planned_or_conditional` reasons=`['planned_or_conditional', 'future_incident']`
- Human label: `null` (NOT_PERFORMED)

### Full source document text

```
Risk Disclosure: If severe weather conditions materialize in Manchester, Zenith Manchester Plant may face an operational disruption affecting Q3 delivery schedules. This disclosure is as of 2026-03-12. Filing id M3TDOC056.
```

### Evidence spans

- “If severe weather conditions materialize in Manchester, Zenith Manchester Plant may face an operational disruption affecting Q3 delivery schedules.”

### Extracted proposition

```json
{
  "assertion_id": "A1",
  "document_id": "M3TDOC056",
  "subject_reference": {
    "kind": "local_event",
    "entity_type": "Incident",
    "local_event_id": "EV1"
  },
  "predicate": "AFFECTS",
  "object_reference": {
    "kind": "mention",
    "entity_type": "Facility",
    "mention_id": "M1"
  },
  "polarity": "positive",
  "modality": "conditional",
  "temporal_scope": "future",
  "source_stance": "endorsed",
  "attributed_to": null,
  "relationship_attributes": {
    "attribute_kind": "affects",
    "notes": "Operational disruption affecting Q3 delivery schedules."
  },
  "evidence_spans": [
    {
      "quote": "If severe weather conditions materialize in Manchester, Zenith Manchester Plant may face an operational disruption affecting Q3 delivery schedules.",
      "start": 17,
      "end": 164
    }
  ],
  "stance_evidence_spans": [],
  "notes": "Conditional risk statement; no confirmed disruption asserted."
}
```

### Identities

```json
{
  "runtime": {
    "subject": {
      "canonical_id": "DOCINC-M3TDOC056-EV1",
      "resolution_status": "new_incident",
      "reason": "new_document_incident",
      "local_ref_id": "EV1"
    },
    "object": {
      "canonical_id": "M3TFAC-0071",
      "resolution_status": "accepted",
      "reason": "accepted_by_threshold_and_margin",
      "local_ref_id": "LE1"
    }
  },
  "gold": [
    {
      "mention_id": "M1",
      "entity_type": "Facility",
      "identity_status": "match",
      "canonical_id": "M3TFAC-0071",
      "candidate_canonical_ids": [],
      "underlying_identity": null,
      "notes": null
    }
  ]
}
```

### Attributes

```json
{
  "relationship_attributes": {},
  "incident_attributes": {
    "type": null,
    "type_original": "weather_event",
    "type_normalization": {
      "original": "weather_event",
      "normalized": null,
      "status": "abstain_unsupported",
      "rule_id": "abstain.unsupported",
      "message": "no justified mapping to M1 IncidentType vocabulary",
      "version": "m3.2-incident-type-norm-1.0.0"
    },
    "start_date": null,
    "start_date_text": "Q3",
    "status": null,
    "status_original": "possible",
    "status_normalization": {
      "original": "possible",
      "normalized": null,
      "status": "abstain_unsupported",
      "rule_id": "abstain.unsupported",
      "message": "no justified mapping to M1 IncidentStatus vocabulary",
      "version": "m3.3-incident-status-norm-1.0.0"
    },
    "description": "Severe weather conditions materialize in Manchester"
  }
}
```

### AI-assisted semantic assessment (NOT human validation)

- Label: **AI_ASSISTED_SEMANTIC_ASSESSMENT**
- not_human_validation: `True`
- Support category: `uncertain_policy_consistent_rejection`
- Judgment: AI_ASSISTED_JUDGMENT: runtime rejection appears policy-consistent; verify quote polarity carefully
- Structural cue match: `True`
- In Ref A (if edge): `None`
- Gold eligibility: `{'assertion_id': 'A1', 'disposition': 'planned_or_conditional', 'notes': None}`

---

## Claim 9: rejected_assertion — AFFECTS

- Document: `M3TDOC031` / Assertion: `A1`
- Proposition: `AFFECTS(DOCINC-M3TDOC031-EV1, M3TFAC-0111)`
- Runtime disposition: `possible_only` reasons=`['possible_only', 'missing_incident_type', 'missing_incident_date', 'missing_incident_status']`
- Human label: `null` (NOT_PERFORMED)

### Full source document text

```
Supply chain advisory: Ember Lyon Plant may encounter supply interruptions due to regional instability near Lyon. Downstream customers are advised to review buffer levels. Filing id M3TDOC031.
```

### Evidence spans

- “Ember Lyon Plant may encounter supply interruptions due to regional instability near Lyon.”

### Extracted proposition

```json
{
  "assertion_id": "A1",
  "document_id": "M3TDOC031",
  "subject_reference": {
    "kind": "local_event",
    "entity_type": "Incident",
    "local_event_id": "EV1"
  },
  "predicate": "AFFECTS",
  "object_reference": {
    "kind": "mention",
    "entity_type": "Facility",
    "mention_id": "M1"
  },
  "polarity": "positive",
  "modality": "possible",
  "temporal_scope": "current_at_publication",
  "source_stance": "endorsed",
  "attributed_to": null,
  "relationship_attributes": {
    "attribute_kind": "affects",
    "notes": "Possible supply interruption event."
  },
  "evidence_spans": [
    {
      "quote": "Ember Lyon Plant may encounter supply interruptions due to regional instability near Lyon.",
      "start": 23,
      "end": 113
    }
  ],
  "stance_evidence_spans": [],
  "notes": null
}
```

### Identities

```json
{
  "runtime": {
    "subject": {
      "canonical_id": "DOCINC-M3TDOC031-EV1",
      "resolution_status": "new_incident",
      "reason": "new_document_incident",
      "local_ref_id": "EV1"
    },
    "object": {
      "canonical_id": "M3TFAC-0111",
      "resolution_status": "accepted",
      "reason": "accepted_by_threshold_and_margin",
      "local_ref_id": "LE1"
    }
  },
  "gold": [
    {
      "mention_id": "M1",
      "entity_type": "Facility",
      "identity_status": "match",
      "canonical_id": "M3TFAC-0111",
      "candidate_canonical_ids": [],
      "underlying_identity": null,
      "notes": null
    }
  ]
}
```

### Attributes

```json
{
  "relationship_attributes": {},
  "incident_attributes": {
    "type": null,
    "type_original": "supply_disruption",
    "type_normalization": {
      "original": "supply_disruption",
      "normalized": null,
      "status": "abstain_unsupported",
      "rule_id": "abstain.unsupported",
      "message": "no justified mapping to M1 IncidentType vocabulary",
      "version": "m3.2-incident-type-norm-1.0.0"
    },
    "start_date": null,
    "start_date_text": null,
    "status": null,
    "status_original": "possible",
    "status_normalization": {
      "original": "possible",
      "normalized": null,
      "status": "abstain_unsupported",
      "rule_id": "abstain.unsupported",
      "message": "no justified mapping to M1 IncidentStatus vocabulary",
      "version": "m3.3-incident-status-norm-1.0.0"
    },
    "description": "Possible supply interruptions near Lyon affecting Ember Lyon Plant"
  }
}
```

### AI-assisted semantic assessment (NOT human validation)

- Label: **AI_ASSISTED_SEMANTIC_ASSESSMENT**
- not_human_validation: `True`
- Support category: `uncertain_policy_consistent_rejection`
- Judgment: AI_ASSISTED_JUDGMENT: runtime rejection appears policy-consistent; verify quote polarity carefully
- Structural cue match: `False`
- In Ref A (if edge): `None`
- Gold eligibility: `{'assertion_id': 'A1', 'disposition': 'possible_only', 'notes': None}`

---

## Claim 10: rejected_assertion — AFFECTS

- Document: `M3TDOC009` / Assertion: `A2`
- Proposition: `AFFECTS(DOCINC-M3TDOC009-EV1, M3TFAC-0101)`
- Runtime disposition: `negative_assertion` reasons=`['negative_assertion', 'missing_incident_status']`
- Human label: `null` (NOT_PERFORMED)

### Full source document text

```
RISK DISPATCH — 2026-01-24
A flooding event has been confirmed in the Munich area. Beacon Munich Plant is reported as affected, with operations suspended. Neighbouring Cipher Gothenburg Plant has confirmed it remains unaffected by the event. Filing id M3TDOC009.
```

### Evidence spans

- “Neighbouring Cipher Gothenburg Plant has confirmed it remains unaffected by the event.”

### Extracted proposition

```json
{
  "assertion_id": "A2",
  "document_id": "M3TDOC009",
  "subject_reference": {
    "kind": "local_event",
    "entity_type": "Incident",
    "local_event_id": "EV1"
  },
  "predicate": "AFFECTS",
  "object_reference": {
    "kind": "mention",
    "entity_type": "Facility",
    "mention_id": "M2"
  },
  "polarity": "negative",
  "modality": "asserted",
  "temporal_scope": "current_at_publication",
  "source_stance": "endorsed",
  "attributed_to": null,
  "relationship_attributes": {
    "attribute_kind": "affects",
    "notes": "explicitly unaffected"
  },
  "evidence_spans": [
    {
      "quote": "Neighbouring Cipher Gothenburg Plant has confirmed it remains unaffected by the event.",
      "start": 155,
      "end": 241
    }
  ],
  "stance_evidence_spans": [],
  "notes": null
}
```

### Identities

```json
{
  "runtime": {
    "subject": {
      "canonical_id": "DOCINC-M3TDOC009-EV1",
      "resolution_status": "new_incident",
      "reason": "new_document_incident",
      "local_ref_id": "EV1"
    },
    "object": {
      "canonical_id": "M3TFAC-0101",
      "resolution_status": "accepted",
      "reason": "accepted_by_threshold_and_margin",
      "local_ref_id": "LE2"
    }
  },
  "gold": [
    {
      "mention_id": "M1",
      "entity_type": "Facility",
      "identity_status": "match",
      "canonical_id": "M3TFAC-0092",
      "candidate_canonical_ids": [],
      "underlying_identity": null,
      "notes": null
    },
    {
      "mention_id": "M2",
      "entity_type": "Facility",
      "identity_status": "match",
      "canonical_id": "M3TFAC-0101",
      "candidate_canonical_ids": [],
      "underlying_identity": null,
      "notes": null
    }
  ]
}
```

### Attributes

```json
{
  "relationship_attributes": {},
  "incident_attributes": {
    "type": "natural_disaster",
    "type_original": "flooding",
    "type_normalization": {
      "original": "flooding",
      "normalized": "natural_disaster",
      "status": "mapped",
      "rule_id": "lex.natural.flood",
      "message": "lexical variant mapped to natural_disaster",
      "version": "m3.2-incident-type-norm-1.0.0"
    },
    "start_date": "2026-01-24",
    "start_date_text": "2026-01-24",
    "status": null,
    "status_original": "confirmed",
    "status_normalization": {
      "original": "confirmed",
      "normalized": null,
      "status": "abstain_unsupported",
      "rule_id": "abstain.unsupported",
      "message": "no justified mapping to M1 IncidentStatus vocabulary",
      "version": "m3.3-incident-status-norm-1.0.0"
    },
    "description": "Flooding event in the Munich area"
  }
}
```

### AI-assisted semantic assessment (NOT human validation)

- Label: **AI_ASSISTED_SEMANTIC_ASSESSMENT**
- not_human_validation: `True`
- Support category: `uncertain_policy_consistent_rejection`
- Judgment: AI_ASSISTED_JUDGMENT: runtime rejection appears policy-consistent; verify quote polarity carefully
- Structural cue match: `True`
- In Ref A (if edge): `None`
- Gold eligibility: `{'assertion_id': 'A2', 'disposition': 'negative_assertion', 'notes': None}`

---

## Claim 11: domain_counterfactual_admitted — AFFECTS

- Document: `M3TDOC009` / Assertion: `A1`
- Edge: `['AFFECTS', 'DOCINC-M3TDOC009-EV1', 'M3TFAC-0092']`
- Runtime disposition: `None` reasons=`None`
- Human label: `null` (NOT_PERFORMED)

### Full source document text

```
RISK DISPATCH — 2026-01-24
A flooding event has been confirmed in the Munich area. Beacon Munich Plant is reported as affected, with operations suspended. Neighbouring Cipher Gothenburg Plant has confirmed it remains unaffected by the event. Filing id M3TDOC009.
```

### Evidence spans

- “Beacon Munich Plant is reported as affected, with operations suspended.”

### Extracted proposition

```json
{
  "assertion_id": "A1",
  "document_id": "M3TDOC009",
  "subject_reference": {
    "kind": "local_event",
    "entity_type": "Incident",
    "local_event_id": "EV1"
  },
  "predicate": "AFFECTS",
  "object_reference": {
    "kind": "mention",
    "entity_type": "Facility",
    "mention_id": "M1"
  },
  "polarity": "positive",
  "modality": "asserted",
  "temporal_scope": "current_at_publication",
  "source_stance": "endorsed",
  "attributed_to": null,
  "relationship_attributes": {
    "attribute_kind": "affects",
    "notes": "operations suspended"
  },
  "evidence_spans": [
    {
      "quote": "Beacon Munich Plant is reported as affected, with operations suspended.",
      "start": 83,
      "end": 154
    }
  ],
  "stance_evidence_spans": [],
  "notes": null
}
```

### Identities

```json
{
  "runtime": {
    "subject": {
      "canonical_id": "DOCINC-M3TDOC009-EV1",
      "resolution_status": "new_incident",
      "reason": "new_document_incident",
      "local_ref_id": "EV1"
    },
    "object": {
      "canonical_id": "M3TFAC-0092",
      "resolution_status": "accepted",
      "reason": "accepted_by_threshold_and_margin",
      "local_ref_id": "LE1"
    }
  },
  "gold": [
    {
      "mention_id": "M1",
      "entity_type": "Facility",
      "identity_status": "match",
      "canonical_id": "M3TFAC-0092",
      "candidate_canonical_ids": [],
      "underlying_identity": null,
      "notes": null
    },
    {
      "mention_id": "M2",
      "entity_type": "Facility",
      "identity_status": "match",
      "canonical_id": "M3TFAC-0101",
      "candidate_canonical_ids": [],
      "underlying_identity": null,
      "notes": null
    }
  ]
}
```

### Attributes

```json
{
  "relationship_attributes": {},
  "incident_attributes": {
    "type": "natural_disaster",
    "type_original": "flooding",
    "type_normalization": {
      "original": "flooding",
      "normalized": "natural_disaster",
      "status": "mapped",
      "rule_id": "lex.natural.flood",
      "message": "lexical variant mapped to natural_disaster",
      "version": "m3.2-incident-type-norm-1.0.0"
    },
    "start_date": "2026-01-24",
    "start_date_text": "2026-01-24",
    "status": null,
    "status_original": "confirmed",
    "status_normalization": {
      "original": "confirmed",
      "normalized": null,
      "status": "abstain_unsupported",
      "rule_id": "abstain.unsupported",
      "message": "no justified mapping to M1 IncidentStatus vocabulary",
      "version": "m3.3-incident-status-norm-1.0.0"
    },
    "description": "Flooding event in the Munich area"
  }
}
```

### AI-assisted semantic assessment (NOT human validation)

- Label: **AI_ASSISTED_SEMANTIC_ASSESSMENT**
- not_human_validation: `True`
- Support category: `structurally_supported_attribute_incomplete_ref_a_yes`
- Judgment: AI_ASSISTED_JUDGMENT: structural relation appears source-supported; frozen attribute gate blocked; agrees with Ref A
- Structural cue match: `True`
- In Ref A (if edge): `True`
- Gold eligibility: `None`

---

## Claim 12: domain_counterfactual_admitted — AFFECTS

- Document: `M3TDOC021` / Assertion: `A1`
- Edge: `['AFFECTS', 'DOCINC-M3TDOC021-EV1', 'M3TFAC-0122']`
- Runtime disposition: `None` reasons=`None`
- Human label: `null` (NOT_PERFORMED)

### Full source document text

```
CONSOLIDATED ALERT — 2026-02-05

Two separate incidents have been documented. Forge Stuttgart Plant reported a power outage beginning 2026-02-05. Additionally, Nova Lyon Plant issued a disruption notice citing a water supply failure on the same date. Filing id M3TDOC021.
```

### Evidence spans

- “Forge Stuttgart Plant reported a power outage beginning 2026-02-05.”

### Extracted proposition

```json
{
  "assertion_id": "A1",
  "document_id": "M3TDOC021",
  "subject_reference": {
    "kind": "local_event",
    "entity_type": "Incident",
    "local_event_id": "EV1"
  },
  "predicate": "AFFECTS",
  "object_reference": {
    "kind": "mention",
    "entity_type": "Facility",
    "mention_id": "M1"
  },
  "polarity": "positive",
  "modality": "asserted",
  "temporal_scope": "current_at_publication",
  "source_stance": "endorsed",
  "attributed_to": null,
  "relationship_attributes": {
    "attribute_kind": "affects",
    "notes": "Power outage at facility"
  },
  "evidence_spans": [
    {
      "quote": "Forge Stuttgart Plant reported a power outage beginning 2026-02-05.",
      "start": 78,
      "end": 145
    }
  ],
  "stance_evidence_spans": [],
  "notes": null
}
```

### Identities

```json
{
  "runtime": {
    "subject": {
      "canonical_id": "DOCINC-M3TDOC021-EV1",
      "resolution_status": "new_incident",
      "reason": "new_document_incident",
      "local_ref_id": "EV1"
    },
    "object": {
      "canonical_id": "M3TFAC-0122",
      "resolution_status": "accepted",
      "reason": "accepted_by_threshold_and_margin",
      "local_ref_id": "LE1"
    }
  },
  "gold": [
    {
      "mention_id": "M1",
      "entity_type": "Facility",
      "identity_status": "match",
      "canonical_id": "M3TFAC-0122",
      "candidate_canonical_ids": [],
      "underlying_identity": null,
      "notes": null
    },
    {
      "mention_id": "M2",
      "entity_type": "Facility",
      "identity_status": "match",
      "canonical_id": "M3TFAC-0011",
      "candidate_canonical_ids": [],
      "underlying_identity": null,
      "notes": null
    }
  ]
}
```

### Attributes

```json
{
  "relationship_attributes": {},
  "incident_attributes": {
    "type": "outage",
    "type_original": "power_outage",
    "type_normalization": {
      "original": "power_outage",
      "normalized": "outage",
      "status": "mapped",
      "rule_id": "lex.outage.power",
      "message": "lexical variant mapped to outage",
      "version": "m3.2-incident-type-norm-1.0.0"
    },
    "start_date": "2026-02-05",
    "start_date_text": null,
    "status": null,
    "status_original": "reported",
    "status_normalization": {
      "original": "reported",
      "normalized": null,
      "status": "abstain_ambiguous",
      "rule_id": "abstain.ambiguous_or_facility_state",
      "message": "label is a reporting verb, occurrence verb, review state, or facility operational phrasing \u2014 not a justified incident status",
      "version": "m3.3-incident-status-norm-1.0.0"
    },
    "description": "Power outage reported at Forge Stuttgart Plant"
  }
}
```

### AI-assisted semantic assessment (NOT human validation)

- Label: **AI_ASSISTED_SEMANTIC_ASSESSMENT**
- not_human_validation: `True`
- Support category: `structurally_supported_attribute_incomplete_ref_a_yes`
- Judgment: AI_ASSISTED_JUDGMENT: structural relation appears source-supported; frozen attribute gate blocked; agrees with Ref A
- Structural cue match: `True`
- In Ref A (if edge): `True`
- Gold eligibility: `None`

---

## Claim 13: domain_counterfactual_admitted — AFFECTS

- Document: `M3TDOC047` / Assertion: `A1`
- Edge: `['AFFECTS', 'DOCINC-M3TDOC047-EV1', 'M3TFAC-0111']`
- Runtime disposition: `None` reasons=`None`
- Human label: `null` (NOT_PERFORMED)

### Full source document text

```
CONSOLIDATED ALERT — 2026-03-03

Two separate incidents have been documented. Ember Lyon Plant reported a power outage beginning 2026-03-03. Additionally, Forge Wroclaw Plant issued a disruption notice citing a water supply failure on the same date. Filing id M3TDOC047.
```

### Evidence spans

- “Ember Lyon Plant reported a power outage beginning 2026-03-03.”

### Extracted proposition

```json
{
  "assertion_id": "A1",
  "document_id": "M3TDOC047",
  "subject_reference": {
    "kind": "local_event",
    "entity_type": "Incident",
    "local_event_id": "EV1"
  },
  "predicate": "AFFECTS",
  "object_reference": {
    "kind": "mention",
    "entity_type": "Facility",
    "mention_id": "M1"
  },
  "polarity": "positive",
  "modality": "asserted",
  "temporal_scope": "historical",
  "source_stance": "endorsed",
  "attributed_to": null,
  "relationship_attributes": {
    "attribute_kind": "affects",
    "notes": null
  },
  "evidence_spans": [
    {
      "quote": "Ember Lyon Plant reported a power outage beginning 2026-03-03.",
      "start": 78,
      "end": 140
    }
  ],
  "stance_evidence_spans": [],
  "notes": null
}
```

### Identities

```json
{
  "runtime": {
    "subject": {
      "canonical_id": "DOCINC-M3TDOC047-EV1",
      "resolution_status": "new_incident",
      "reason": "new_document_incident",
      "local_ref_id": "EV1"
    },
    "object": {
      "canonical_id": "M3TFAC-0111",
      "resolution_status": "accepted",
      "reason": "accepted_by_threshold_and_margin",
      "local_ref_id": "LE1"
    }
  },
  "gold": [
    {
      "mention_id": "M1",
      "entity_type": "Facility",
      "identity_status": "match",
      "canonical_id": "M3TFAC-0111",
      "candidate_canonical_ids": [],
      "underlying_identity": null,
      "notes": null
    },
    {
      "mention_id": "M2",
      "entity_type": "Facility",
      "identity_status": "match",
      "canonical_id": "M3TFAC-0121",
      "candidate_canonical_ids": [],
      "underlying_identity": null,
      "notes": null
    }
  ]
}
```

### Attributes

```json
{
  "relationship_attributes": {},
  "incident_attributes": {
    "type": "outage",
    "type_original": "power_outage",
    "type_normalization": {
      "original": "power_outage",
      "normalized": "outage",
      "status": "mapped",
      "rule_id": "lex.outage.power",
      "message": "lexical variant mapped to outage",
      "version": "m3.2-incident-type-norm-1.0.0"
    },
    "start_date": "2026-03-03",
    "start_date_text": "2026-03-03",
    "status": null,
    "status_original": "reported",
    "status_normalization": {
      "original": "reported",
      "normalized": null,
      "status": "abstain_ambiguous",
      "rule_id": "abstain.ambiguous_or_facility_state",
      "message": "label is a reporting verb, occurrence verb, review state, or facility operational phrasing \u2014 not a justified incident status",
      "version": "m3.3-incident-status-norm-1.0.0"
    },
    "description": "Power outage reported at Ember Lyon Plant"
  }
}
```

### AI-assisted semantic assessment (NOT human validation)

- Label: **AI_ASSISTED_SEMANTIC_ASSESSMENT**
- not_human_validation: `True`
- Support category: `structurally_supported_attribute_incomplete_ref_a_yes`
- Judgment: AI_ASSISTED_JUDGMENT: structural relation appears source-supported; frozen attribute gate blocked; agrees with Ref A
- Structural cue match: `True`
- In Ref A (if edge): `True`
- Gold eligibility: `None`

---

## Claim 14: domain_counterfactual_admitted — AFFECTS

- Document: `M3TDOC061` / Assertion: `A1`
- Edge: `['AFFECTS', 'DOCINC-M3TDOC061-EV1', 'M3TFAC-0062']`
- Runtime disposition: `None` reasons=`None`
- Human label: `null` (NOT_PERFORMED)

### Full source document text

```
RISK DISPATCH — 2026-03-17
A flooding event has been confirmed in the Osaka area. Willow Osaka Plant is reported as affected, with operations suspended. Neighbouring Zenith Manchester Plant has confirmed it remains unaffected by the event. Filing id M3TDOC061.
```

### Evidence spans

- “Willow Osaka Plant is reported as affected, with operations suspended.”

### Extracted proposition

```json
{
  "assertion_id": "A1",
  "document_id": "M3TDOC061",
  "subject_reference": {
    "kind": "local_event",
    "entity_type": "Incident",
    "local_event_id": "EV1"
  },
  "predicate": "AFFECTS",
  "object_reference": {
    "kind": "mention",
    "entity_type": "Facility",
    "mention_id": "M1"
  },
  "polarity": "positive",
  "modality": "asserted",
  "temporal_scope": "current_at_publication",
  "source_stance": "endorsed",
  "attributed_to": null,
  "relationship_attributes": {
    "attribute_kind": "affects",
    "notes": "operations suspended"
  },
  "evidence_spans": [
    {
      "quote": "Willow Osaka Plant is reported as affected, with operations suspended.",
      "start": 82,
      "end": 152
    }
  ],
  "stance_evidence_spans": [],
  "notes": null
}
```

### Identities

```json
{
  "runtime": {
    "subject": {
      "canonical_id": "DOCINC-M3TDOC061-EV1",
      "resolution_status": "new_incident",
      "reason": "new_document_incident",
      "local_ref_id": "EV1"
    },
    "object": {
      "canonical_id": "M3TFAC-0062",
      "resolution_status": "accepted",
      "reason": "accepted_by_threshold_and_margin",
      "local_ref_id": "LE1"
    }
  },
  "gold": [
    {
      "mention_id": "M1",
      "entity_type": "Facility",
      "identity_status": "match",
      "canonical_id": "M3TFAC-0062",
      "candidate_canonical_ids": [],
      "underlying_identity": null,
      "notes": null
    },
    {
      "mention_id": "M2",
      "entity_type": "Facility",
      "identity_status": "match",
      "canonical_id": "M3TFAC-0071",
      "candidate_canonical_ids": [],
      "underlying_identity": null,
      "notes": null
    }
  ]
}
```

### Attributes

```json
{
  "relationship_attributes": {},
  "incident_attributes": {
    "type": "natural_disaster",
    "type_original": "flooding",
    "type_normalization": {
      "original": "flooding",
      "normalized": "natural_disaster",
      "status": "mapped",
      "rule_id": "lex.natural.flood",
      "message": "lexical variant mapped to natural_disaster",
      "version": "m3.2-incident-type-norm-1.0.0"
    },
    "start_date": "2026-03-17",
    "start_date_text": "2026-03-17",
    "status": null,
    "status_original": "confirmed",
    "status_normalization": {
      "original": "confirmed",
      "normalized": null,
      "status": "abstain_unsupported",
      "rule_id": "abstain.unsupported",
      "message": "no justified mapping to M1 IncidentStatus vocabulary",
      "version": "m3.3-incident-status-norm-1.0.0"
    },
    "description": "Flooding event in the Osaka area"
  }
}
```

### AI-assisted semantic assessment (NOT human validation)

- Label: **AI_ASSISTED_SEMANTIC_ASSESSMENT**
- not_human_validation: `True`
- Support category: `structurally_supported_attribute_incomplete_ref_a_yes`
- Judgment: AI_ASSISTED_JUDGMENT: structural relation appears source-supported; frozen attribute gate blocked; agrees with Ref A
- Structural cue match: `True`
- In Ref A (if edge): `True`
- Gold eligibility: `None`

---

