# M3.5a remediation §10 — supplemental semantic review pack

Targeted diagnostic cases (**not** the random 14-claim sample; seed **3401** unchanged in primary packs).

- Partition: `heldout_test`
- Cases: `4`
- Human validation completed: `False`

> **DISCLAIMER:** `human_label` is null for every case. This pack does **not** constitute human semantic validation.

## Primary sample (unchanged)

- `m3_benchmark_output/semantic_review/heldout_test/sample.json` (seed `3401`, n=`14`)
- `m3_5a_audit/review/heldout_semantic_review.{json,md}`

---

## Case 1: `M3TDOC014` — optional_lead_time (D2)

- Candidate: `M3TDOC014:A1`
- Edge: `['PRODUCES', 'M3TFAC-0091', 'M3TITM-006']`
- Summary: Sourcing alert PRODUCES without lead time blocked under frozen policy; admitted under D2 only (not in Ref A expected_final).
- Human label: `null` (NOT_PERFORMED)

### Source document

```
SOURCING ALERT

Beacon Stuttgart Plant has been identified as a new supplier for Thermal Probe. Lead time information has not yet been obtained from the facility. Filing id M3TDOC014.
```

### Document metadata

```json
{
  "document_type": "supplier_announcement",
  "title": "New sourcing \u2014 Thermal Probe",
  "publication_date": "2026-01-29",
  "source_name": "Generated Supplier Desk",
  "language": "en",
  "content_hash": "47f65587fa2f1094d7003ed529994e0fa78b781273d8baf28cbbf2d278f76949"
}
```

### Evidence spans

- “Beacon Stuttgart Plant has been identified as a new supplier for Thermal Probe.” (start=16, end=95)

### Extracted proposition (L2 grounded)

```json
{
  "assertion_id": "A1",
  "document_id": "M3TDOC014",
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
    "lead_time_days": null,
    "lead_time_text": null,
    "lead_time_status": "missing",
    "ceased_as_of": null,
    "ceased_as_of_precision": null,
    "notes": "Source says the facility is a new supplier for the item."
  },
  "evidence_spans": [
    {
      "quote": "Beacon Stuttgart Plant has been identified as a new supplier for Thermal Probe.",
      "start": 16,
      "end": 95
    }
  ],
  "stance_evidence_spans": [],
  "notes": "Conservative mapping from 'new supplier for' to production/supply relationship; lead time unavailable."
}
```

### Entity mentions & catalog records

```json
{
  "gold_identities": [
    {
      "mention_id": "M1",
      "entity_type": "Facility",
      "identity_status": "match",
      "canonical_id": "M3TFAC-0091",
      "candidate_canonical_ids": [],
      "underlying_identity": null,
      "notes": null
    },
    {
      "mention_id": "M2",
      "entity_type": "Item",
      "identity_status": "match",
      "canonical_id": "M3TITM-006",
      "candidate_canonical_ids": [],
      "underlying_identity": null,
      "notes": null
    }
  ],
  "runtime_identities": {
    "subject": {
      "canonical_id": "M3TFAC-0091",
      "resolution_status": "accepted",
      "reason": "accepted_by_threshold_and_margin",
      "local_ref_id": "LE1",
      "candidates": [
        {
          "canonical_id": "M3TFAC-0091",
          "score": 0.7000000000000001
        },
        {
          "canonical_id": "M3TFAC-0122",
          "score": 0.5534883720930233
        }
      ]
    },
    "object": {
      "canonical_id": "M3TITM-006",
      "resolution_status": "accepted",
      "reason": "unique_name_or_alias",
      "local_ref_id": "M2",
      "candidates": [
        {
          "canonical_id": "M3TITM-006"
        }
      ]
    }
  },
  "canonical_catalog_records": {
    "facilities": [
      {
        "id": "M3TFAC-0091",
        "name": "Beacon Stuttgart Plant",
        "country": "Germany",
        "city": "Stuttgart",
        "supplier_id": "M3TSUP-009"
      }
    ],
    "items": [
      {
        "id": "M3TITM-006",
        "name": "Thermal Probe",
        "category": "component"
      }
    ],
    "suppliers": []
  }
}
```

### Attributes

```json
{
  "relationship_attributes_extracted": {
    "attribute_kind": "produces",
    "lead_time_days": null,
    "lead_time_text": null,
    "lead_time_status": "missing",
    "ceased_as_of": null,
    "ceased_as_of_precision": null,
    "notes": "Source says the facility is a new supplier for the item."
  },
  "relationship_attributes_normalized_runtime": {
    "lead_time_days": null,
    "lead_time_text": null,
    "lead_time_status": "missing",
    "ceased_as_of": null,
    "ceased_as_of_precision": null
  },
  "incident_attributes_normalized_runtime": null,
  "polarity": "positive",
  "modality": "asserted",
  "temporal_scope": "current_at_publication",
  "source_stance_extracted": "endorsed",
  "source_stance_runtime": "endorsed"
}
```

### Original (frozen X2) promotion

```json
{
  "policy": "frozen_x2_promotion_m3.3",
  "candidate_id": "M3TDOC014:A1",
  "primary_disposition": "missing_required_attribute",
  "reason_codes": [
    "missing_required_lead_time"
  ],
  "eligible_for_materialization": false,
  "materialization_status": "withheld",
  "validation_outcomes": [
    {
      "check_id": "supported_predicate",
      "passed": true,
      "severity": "block",
      "message": "predicate=PRODUCES",
      "details": {}
    },
    {
      "check_id": "evidence_present",
      "passed": true,
      "severity": "block",
      "message": "candidate has evidence references",
      "details": {}
    },
    {
      "check_id": "produces_endpoint_types",
      "passed": true,
      "severity": "block",
      "message": "subject=Facility object=Item",
      "details": {}
    },
    {
      "check_id": "polarity_positive_for_novel",
      "passed": true,
      "severity": "info",
      "message": "polarity=positive",
      "details": {}
    },
    {
      "check_id": "modality_asserted",
      "passed": true,
      "severity": "info",
      "message": "modality=asserted",
      "details": {}
    },
    {
      "check_id": "stance_endorsed",
      "passed": true,
      "severity": "info",
      "message": "stance=endorsed",
      "details": {}
    },
    {
      "check_id": "publication_before_as_of",
      "passed": true,
      "severity": "block",
      "message": "publication_date=2026-01-29 as_of=2026-06-01",
      "details": {}
    },
    {
      "check_id": "lead_time_for_novel",
      "passed": false,
      "severity": "info",
      "message": "lead_time_days=None status=missing",
      "details": {}
    },
    {
      "check_id": "produces_endpoints_resolved",
      "passed": true,
      "severity": "block",
      "message": "facility=accepted item=accepted",
      "details": {}
    }
  ],
  "policy_version": "m3.3-promotion-1.0.0"
}
```

### Counterfactual promotion (D2)

```json
{
  "variant": "D2",
  "label": "require_produces_lead_time=False + analytical_partial_knowledge",
  "source_module": "src/supply_chain_kg/evaluation/e2e/domain_counterfactuals.py",
  "controls_relaxation": "require_produces_lead_time=False",
  "additional_predicted_edge_vs_D0": [
    "PRODUCES",
    "M3TFAC-0091",
    "M3TITM-006"
  ],
  "D2_accepted_facts_count": 18,
  "D0_accepted_facts_count": 16,
  "against_reference_a_classification": "fp_edge_vs_ref_a",
  "against_reference_a_fp_edges_include_this_case": true,
  "incomplete_unknown_lead_time_keys": [
    [
      "M3TFAC-0091",
      "M3TITM-006"
    ],
    [
      "M3TFAC-0071",
      "M3TITM-006"
    ]
  ],
  "materialization_blocked": true,
  "counterfactual_admission_note": "D2 relaxes require_produces_lead_time",
  "distinction": {
    "ref_a_agreement": false,
    "source_structural_support": true,
    "attribute_complete_under_frozen_policy": false,
    "blocked_attribute": "lead_time_days",
    "in_expected_final": false,
    "gold_eligibility": "missing_required_attribute"
  },
  "in_ref_a_novel_set": false,
  "ref_a_agreement": "not_in_ref_a",
  "source_support_assessment_AI_ASSISTED_NOT_HUMAN": "AI_ASSISTED: Source text supports a PRODUCES/new-supplier structural relation and explicitly states lead time has not been obtained. Ref A agreement: NO \u2014 absent from expected_final produces.csv; gold eligibility missing_required_attribute."
}
```

### Gold annotation & reference graph membership

```json
{
  "gold_annotation": {
    "eligibility": [
      {
        "assertion_id": "A1",
        "disposition": "missing_required_attribute",
        "notes": null
      }
    ],
    "canonical_facts": [],
    "identities": [
      {
        "mention_id": "M1",
        "entity_type": "Facility",
        "identity_status": "match",
        "canonical_id": "M3TFAC-0091",
        "candidate_canonical_ids": [],
        "underlying_identity": null,
        "notes": null
      },
      {
        "mention_id": "M2",
        "entity_type": "Item",
        "identity_status": "match",
        "canonical_id": "M3TITM-006",
        "candidate_canonical_ids": [],
        "underlying_identity": null,
        "notes": null
      }
    ],
    "authored_assertion": {
      "assertion_id": "A1",
      "document_id": "M3TDOC014",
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
        "lead_time_days": null,
        "lead_time_text": null,
        "lead_time_status": "missing",
        "ceased_as_of": null,
        "ceased_as_of_precision": null,
        "notes": null
      },
      "evidence_spans": [
        {
          "quote": "Beacon Stuttgart Plant has been identified as a new supplier for Thermal Probe.",
          "start": 16,
          "end": 95
        }
      ],
      "stance_evidence_spans": [],
      "notes": null
    }
  },
  "reference_graph_membership": {
    "edge": [
      "PRODUCES",
      "M3TFAC-0091",
      "M3TITM-006"
    ],
    "in_base_graph_produces": false,
    "in_expected_final_produces": false,
    "only_in_reference_a_vs_base": false,
    "in_reference_a_novel_edge_set": false,
    "in_x2_V0_predicted_edges": false,
    "in_V2_predicted_edges": false,
    "novel_fact_id": null,
    "graph_bundle_scenarios": [
      "S13_new_confirmed_production",
      "S20_production_without_lead_time"
    ]
  }
}
```

---

## Case 2: `M3TDOC040` — optional_lead_time (D2)

- Candidate: `M3TDOC040:A1`
- Edge: `['PRODUCES', 'M3TFAC-0071', 'M3TITM-006']`
- Summary: Zenith Manchester/new-supplier PRODUCES with missing lead time; D2 counterfactual adds edge Ref A treats as attribute-incomplete.
- Human label: `null` (NOT_PERFORMED)

### Source document

```
SOURCING ALERT

Zenith Manchester Plant has been identified as a new supplier for Thermal Probe. Lead time information has not yet been obtained from the facility. Filing id M3TDOC040.
```

### Document metadata

```json
{
  "document_type": "supplier_announcement",
  "title": "New sourcing \u2014 Thermal Probe",
  "publication_date": "2026-02-24",
  "source_name": "Generated Supplier Desk",
  "language": "en",
  "content_hash": "6f898667fb586e6e03e70ecc71173deeb40f6ae94a40c3407648529148bb58a4"
}
```

### Evidence spans

- “Zenith Manchester Plant has been identified as a new supplier for Thermal Probe.” (start=16, end=96)

### Extracted proposition (L2 grounded)

```json
{
  "assertion_id": "A1",
  "document_id": "M3TDOC040",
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
    "lead_time_days": null,
    "lead_time_text": null,
    "lead_time_status": "missing",
    "ceased_as_of": null,
    "ceased_as_of_precision": null,
    "notes": "Source says lead time information has not yet been obtained."
  },
  "evidence_spans": [
    {
      "quote": "Zenith Manchester Plant has been identified as a new supplier for Thermal Probe.",
      "start": 16,
      "end": 96
    }
  ],
  "stance_evidence_spans": [],
  "notes": "Conservatively treated as a production/supply claim about the facility and item."
}
```

### Entity mentions & catalog records

```json
{
  "gold_identities": [
    {
      "mention_id": "M1",
      "entity_type": "Facility",
      "identity_status": "match",
      "canonical_id": "M3TFAC-0071",
      "candidate_canonical_ids": [],
      "underlying_identity": null,
      "notes": null
    },
    {
      "mention_id": "M2",
      "entity_type": "Item",
      "identity_status": "match",
      "canonical_id": "M3TITM-006",
      "candidate_canonical_ids": [],
      "underlying_identity": null,
      "notes": null
    }
  ],
  "runtime_identities": {
    "subject": {
      "canonical_id": "M3TFAC-0071",
      "resolution_status": "accepted",
      "reason": "accepted_by_threshold_and_margin",
      "local_ref_id": "LE1",
      "candidates": [
        {
          "canonical_id": "M3TFAC-0071",
          "score": 0.7000000000000001
        },
        {
          "canonical_id": "M3TFAC-0061",
          "score": 0.4
        }
      ]
    },
    "object": {
      "canonical_id": "M3TITM-006",
      "resolution_status": "accepted",
      "reason": "unique_name_or_alias",
      "local_ref_id": "M2",
      "candidates": [
        {
          "canonical_id": "M3TITM-006"
        }
      ]
    }
  },
  "canonical_catalog_records": {
    "facilities": [
      {
        "id": "M3TFAC-0071",
        "name": "Zenith Manchester Plant",
        "country": "United Kingdom",
        "city": "Manchester",
        "supplier_id": "M3TSUP-007"
      }
    ],
    "items": [
      {
        "id": "M3TITM-006",
        "name": "Thermal Probe",
        "category": "component"
      }
    ],
    "suppliers": []
  }
}
```

### Attributes

```json
{
  "relationship_attributes_extracted": {
    "attribute_kind": "produces",
    "lead_time_days": null,
    "lead_time_text": null,
    "lead_time_status": "missing",
    "ceased_as_of": null,
    "ceased_as_of_precision": null,
    "notes": "Source says lead time information has not yet been obtained."
  },
  "relationship_attributes_normalized_runtime": {
    "lead_time_days": null,
    "lead_time_text": null,
    "lead_time_status": "missing",
    "ceased_as_of": null,
    "ceased_as_of_precision": null
  },
  "incident_attributes_normalized_runtime": null,
  "polarity": "positive",
  "modality": "asserted",
  "temporal_scope": "current_at_publication",
  "source_stance_extracted": "endorsed",
  "source_stance_runtime": "endorsed"
}
```

### Original (frozen X2) promotion

```json
{
  "policy": "frozen_x2_promotion_m3.3",
  "candidate_id": "M3TDOC040:A1",
  "primary_disposition": "missing_required_attribute",
  "reason_codes": [
    "missing_required_lead_time"
  ],
  "eligible_for_materialization": false,
  "materialization_status": "withheld",
  "validation_outcomes": [
    {
      "check_id": "supported_predicate",
      "passed": true,
      "severity": "block",
      "message": "predicate=PRODUCES",
      "details": {}
    },
    {
      "check_id": "evidence_present",
      "passed": true,
      "severity": "block",
      "message": "candidate has evidence references",
      "details": {}
    },
    {
      "check_id": "produces_endpoint_types",
      "passed": true,
      "severity": "block",
      "message": "subject=Facility object=Item",
      "details": {}
    },
    {
      "check_id": "polarity_positive_for_novel",
      "passed": true,
      "severity": "info",
      "message": "polarity=positive",
      "details": {}
    },
    {
      "check_id": "modality_asserted",
      "passed": true,
      "severity": "info",
      "message": "modality=asserted",
      "details": {}
    },
    {
      "check_id": "stance_endorsed",
      "passed": true,
      "severity": "info",
      "message": "stance=endorsed",
      "details": {}
    },
    {
      "check_id": "publication_before_as_of",
      "passed": true,
      "severity": "block",
      "message": "publication_date=2026-02-24 as_of=2026-06-01",
      "details": {}
    },
    {
      "check_id": "lead_time_for_novel",
      "passed": false,
      "severity": "info",
      "message": "lead_time_days=None status=missing",
      "details": {}
    },
    {
      "check_id": "produces_endpoints_resolved",
      "passed": true,
      "severity": "block",
      "message": "facility=accepted item=accepted",
      "details": {}
    }
  ],
  "policy_version": "m3.3-promotion-1.0.0"
}
```

### Counterfactual promotion (D2)

```json
{
  "variant": "D2",
  "label": "require_produces_lead_time=False + analytical_partial_knowledge",
  "source_module": "src/supply_chain_kg/evaluation/e2e/domain_counterfactuals.py",
  "controls_relaxation": "require_produces_lead_time=False",
  "additional_predicted_edge_vs_D0": [
    "PRODUCES",
    "M3TFAC-0071",
    "M3TITM-006"
  ],
  "D2_accepted_facts_count": 18,
  "D0_accepted_facts_count": 16,
  "against_reference_a_classification": "fp_edge_vs_ref_a",
  "against_reference_a_fp_edges_include_this_case": true,
  "incomplete_unknown_lead_time_keys": [
    [
      "M3TFAC-0091",
      "M3TITM-006"
    ],
    [
      "M3TFAC-0071",
      "M3TITM-006"
    ]
  ],
  "materialization_blocked": true,
  "counterfactual_admission_note": "D2 relaxes require_produces_lead_time",
  "distinction": {
    "ref_a_agreement": false,
    "source_structural_support": true,
    "attribute_complete_under_frozen_policy": false,
    "blocked_attribute": "lead_time_days",
    "in_expected_final": false,
    "gold_eligibility": "missing_required_attribute"
  },
  "in_ref_a_novel_set": false,
  "ref_a_agreement": "not_in_ref_a",
  "source_support_assessment_AI_ASSISTED_NOT_HUMAN": "AI_ASSISTED: Source text supports a PRODUCES/new-supplier structural relation and explicitly states lead time has not been obtained. Ref A agreement: NO \u2014 absent from expected_final produces.csv; gold eligibility missing_required_attribute."
}
```

### Gold annotation & reference graph membership

```json
{
  "gold_annotation": {
    "eligibility": [
      {
        "assertion_id": "A1",
        "disposition": "missing_required_attribute",
        "notes": null
      }
    ],
    "canonical_facts": [],
    "identities": [
      {
        "mention_id": "M1",
        "entity_type": "Facility",
        "identity_status": "match",
        "canonical_id": "M3TFAC-0071",
        "candidate_canonical_ids": [],
        "underlying_identity": null,
        "notes": null
      },
      {
        "mention_id": "M2",
        "entity_type": "Item",
        "identity_status": "match",
        "canonical_id": "M3TITM-006",
        "candidate_canonical_ids": [],
        "underlying_identity": null,
        "notes": null
      }
    ],
    "authored_assertion": {
      "assertion_id": "A1",
      "document_id": "M3TDOC040",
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
        "lead_time_days": null,
        "lead_time_text": null,
        "lead_time_status": "missing",
        "ceased_as_of": null,
        "ceased_as_of_precision": null,
        "notes": null
      },
      "evidence_spans": [
        {
          "quote": "Zenith Manchester Plant has been identified as a new supplier for Thermal Probe.",
          "start": 16,
          "end": 96
        }
      ],
      "stance_evidence_spans": [],
      "notes": null
    }
  },
  "reference_graph_membership": {
    "edge": [
      "PRODUCES",
      "M3TFAC-0071",
      "M3TITM-006"
    ],
    "in_base_graph_produces": false,
    "in_expected_final_produces": false,
    "only_in_reference_a_vs_base": false,
    "in_reference_a_novel_edge_set": false,
    "in_x2_V0_predicted_edges": false,
    "in_V2_predicted_edges": false,
    "novel_fact_id": null,
    "graph_bundle_scenarios": [
      "S13_new_confirmed_production",
      "S20_production_without_lead_time"
    ]
  }
}
```

---

## Case 3: `M3TDOC022` — source_stance (V2)

- Candidate: `M3TDOC022:A1`
- Edge: `['PRODUCES', 'M3TFAC-0031', 'M3TITM-001']`
- Summary: Reported-stance corroborated production; frozen X2 rejects, V2 admits only-in-Ref-A novel PRODUCES.
- Human label: `null` (NOT_PERFORMED)

### Source document

```
As reported by Ridge Industrial Ltd., Ridge Osaka Plant produces Actuator Arm with an average lead time of 11 days. The report has not been independently audited. Filing id M3TDOC022.
```

### Document metadata

```json
{
  "document_type": "supplier_announcement",
  "title": "Reported production \u2014 Actuator Arm",
  "publication_date": "2026-02-06",
  "source_name": "Generated Supplier Desk",
  "language": "en",
  "content_hash": "41c3102fe9b68e789ba1e79acdc6f95ff722fbaf0d4341850a70b236b4de5519"
}
```

### Evidence spans

- “Ridge Osaka Plant produces Actuator Arm with an average lead time of 11 days.” (start=38, end=115)

**Stance evidence:**
- “As reported by Ridge Industrial Ltd.,” (start=0, end=37)

### Extracted proposition (L2 grounded)

```json
{
  "assertion_id": "A1",
  "document_id": "M3TDOC022",
  "subject_reference": {
    "kind": "mention",
    "entity_type": "Facility",
    "mention_id": "M2"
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
  "source_stance": "reported",
  "attributed_to": "Ridge Industrial Ltd.",
  "relationship_attributes": {
    "attribute_kind": "produces",
    "lead_time_days": 11,
    "lead_time_text": "11 days",
    "lead_time_status": "stated",
    "ceased_as_of": null,
    "ceased_as_of_precision": null,
    "notes": "Average lead time stated."
  },
  "evidence_spans": [
    {
      "quote": "Ridge Osaka Plant produces Actuator Arm with an average lead time of 11 days.",
      "start": 38,
      "end": 115
    }
  ],
  "stance_evidence_spans": [
    {
      "quote": "As reported by Ridge Industrial Ltd.,",
      "start": 0,
      "end": 37
    }
  ],
  "notes": "Report not independently audited."
}
```

### Entity mentions & catalog records

```json
{
  "gold_identities": [
    {
      "mention_id": "M1",
      "entity_type": "Facility",
      "identity_status": "match",
      "canonical_id": "M3TFAC-0031",
      "candidate_canonical_ids": [],
      "underlying_identity": null,
      "notes": null
    },
    {
      "mention_id": "M2",
      "entity_type": "Item",
      "identity_status": "match",
      "canonical_id": "M3TITM-001",
      "candidate_canonical_ids": [],
      "underlying_identity": null,
      "notes": null
    }
  ],
  "runtime_identities": {
    "subject": {
      "canonical_id": "M3TFAC-0031",
      "resolution_status": "accepted",
      "reason": "accepted_by_threshold_and_margin",
      "local_ref_id": "LE2",
      "candidates": [
        {
          "canonical_id": "M3TFAC-0031",
          "score": 0.7000000000000001
        },
        {
          "canonical_id": "M3TFAC-0062",
          "score": 0.52
        }
      ]
    },
    "object": {
      "canonical_id": "M3TITM-001",
      "resolution_status": "accepted",
      "reason": "unique_name_or_alias",
      "local_ref_id": "M3",
      "candidates": [
        {
          "canonical_id": "M3TITM-001"
        }
      ]
    }
  },
  "canonical_catalog_records": {
    "facilities": [
      {
        "id": "M3TFAC-0031",
        "name": "Ridge Osaka Plant",
        "country": "Japan",
        "city": "Osaka",
        "supplier_id": "M3TSUP-003"
      }
    ],
    "items": [
      {
        "id": "M3TITM-001",
        "name": "Actuator Arm",
        "category": "component"
      }
    ],
    "suppliers": [
      {
        "id": "M3TSUP-003",
        "name": "Ridge Industrial Ltd."
      }
    ]
  }
}
```

### Attributes

```json
{
  "relationship_attributes_extracted": {
    "attribute_kind": "produces",
    "lead_time_days": 11,
    "lead_time_text": "11 days",
    "lead_time_status": "stated",
    "ceased_as_of": null,
    "ceased_as_of_precision": null,
    "notes": "Average lead time stated."
  },
  "relationship_attributes_normalized_runtime": {
    "lead_time_days": 11,
    "lead_time_text": "11 days",
    "lead_time_status": "stated",
    "ceased_as_of": null,
    "ceased_as_of_precision": null
  },
  "incident_attributes_normalized_runtime": null,
  "polarity": "positive",
  "modality": "asserted",
  "temporal_scope": "current_at_publication",
  "source_stance_extracted": "reported",
  "source_stance_runtime": "reported"
}
```

### Original (frozen X2) promotion

```json
{
  "policy": "frozen_x2_promotion_m3.3",
  "candidate_id": "M3TDOC022:A1",
  "primary_disposition": "rejected_or_unendorsed",
  "reason_codes": [
    "reported_not_endorsed",
    "eligible_novel_produces"
  ],
  "eligible_for_materialization": false,
  "materialization_status": "withheld",
  "validation_outcomes": [
    {
      "check_id": "supported_predicate",
      "passed": true,
      "severity": "block",
      "message": "predicate=PRODUCES",
      "details": {}
    },
    {
      "check_id": "evidence_present",
      "passed": true,
      "severity": "block",
      "message": "candidate has evidence references",
      "details": {}
    },
    {
      "check_id": "produces_endpoint_types",
      "passed": true,
      "severity": "block",
      "message": "subject=Facility object=Item",
      "details": {}
    },
    {
      "check_id": "polarity_positive_for_novel",
      "passed": true,
      "severity": "info",
      "message": "polarity=positive",
      "details": {}
    },
    {
      "check_id": "modality_asserted",
      "passed": true,
      "severity": "info",
      "message": "modality=asserted",
      "details": {}
    },
    {
      "check_id": "stance_endorsed",
      "passed": false,
      "severity": "info",
      "message": "stance=reported",
      "details": {}
    },
    {
      "check_id": "publication_before_as_of",
      "passed": true,
      "severity": "block",
      "message": "publication_date=2026-02-06 as_of=2026-06-01",
      "details": {}
    },
    {
      "check_id": "lead_time_for_novel",
      "passed": true,
      "severity": "info",
      "message": "lead_time_days=11 status=stated",
      "details": {}
    },
    {
      "check_id": "produces_endpoints_resolved",
      "passed": true,
      "severity": "block",
      "message": "facility=accepted item=accepted",
      "details": {}
    }
  ],
  "policy_version": "m3.3-promotion-1.0.0"
}
```

### Counterfactual promotion (V2)

```json
{
  "variant": "V2",
  "label": "enforce_stance=False (ablation analytical mode)",
  "source_module": "src/supply_chain_kg/evaluation/e2e/ablations.py",
  "controls_relaxation": {
    "V0_enforce_stance": true,
    "V2_enforce_stance": false
  },
  "additional_predicted_edge_vs_V0": [
    "PRODUCES",
    "M3TFAC-0031",
    "M3TITM-001"
  ],
  "V2_accepted_facts_count": 18,
  "V0_accepted_facts_count": 16,
  "edge_in_V2_novel_tp_edges": true,
  "edge_absent_from_V0_predicted": true,
  "materialization_blocked": true,
  "validation_marker": [
    "analytical_mode: not eligible for canonical Neo4j materialization"
  ]
}
```

### Gold annotation & reference graph membership

```json
{
  "gold_annotation": {
    "eligibility": [
      {
        "assertion_id": "A1",
        "disposition": "eligible_novel_fact",
        "notes": null
      }
    ],
    "canonical_facts": [
      {
        "fact_id": "F1",
        "predicate": "PRODUCES",
        "subject_canonical_id": "M3TFAC-0031",
        "object_canonical_id": "M3TITM-001",
        "relationship_attributes": {
          "lead_time_days": 11
        },
        "incident_attributes": null,
        "source_assertion_ids": [
          "A1"
        ],
        "is_novel": true,
        "notes": null
      }
    ],
    "identities": [
      {
        "mention_id": "M1",
        "entity_type": "Facility",
        "identity_status": "match",
        "canonical_id": "M3TFAC-0031",
        "candidate_canonical_ids": [],
        "underlying_identity": null,
        "notes": null
      },
      {
        "mention_id": "M2",
        "entity_type": "Item",
        "identity_status": "match",
        "canonical_id": "M3TITM-001",
        "candidate_canonical_ids": [],
        "underlying_identity": null,
        "notes": null
      }
    ],
    "authored_assertion": {
      "assertion_id": "A1",
      "document_id": "M3TDOC022",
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
      "source_stance": "reported",
      "attributed_to": "M3TSUP-003",
      "relationship_attributes": {
        "attribute_kind": "produces",
        "lead_time_days": 11,
        "lead_time_text": null,
        "lead_time_status": "stated",
        "ceased_as_of": null,
        "ceased_as_of_precision": null,
        "notes": null
      },
      "evidence_spans": [
        {
          "quote": "Ridge Osaka Plant produces Actuator Arm with an average lead time of 11 days.",
          "start": 38,
          "end": 115
        }
      ],
      "stance_evidence_spans": [
        {
          "quote": "As reported by Ridge Industrial Ltd.",
          "start": 0,
          "end": 36
        }
      ],
      "notes": null
    }
  },
  "reference_graph_membership": {
    "edge": [
      "PRODUCES",
      "M3TFAC-0031",
      "M3TITM-001"
    ],
    "in_base_graph_produces": false,
    "in_expected_final_produces": true,
    "only_in_reference_a_vs_base": true,
    "in_reference_a_novel_edge_set": true,
    "in_x2_V0_predicted_edges": false,
    "in_V2_predicted_edges": true,
    "novel_fact_id": "M3TDOC022:F1",
    "graph_bundle_scenarios": [
      "S14_corroborated_production"
    ]
  }
}
```

---

## Case 4: `M3TDOC048` — source_stance (V2)

- Candidate: `M3TDOC048:A1`
- Edge: `['PRODUCES', 'M3TFAC-0011', 'M3TITM-021']`
- Summary: Nova Lyon reported production; endorsed-only gate blocks X2, V2 relaxes stance to match Ref A novel edge.
- Human label: `null` (NOT_PERFORMED)

### Source document

```
As reported by Nova Industrial Ltd., Nova Lyon Plant produces Bearing Cage 21 with an average lead time of 16 days. The report has not been independently audited. Filing id M3TDOC048.
```

### Document metadata

```json
{
  "document_type": "supplier_announcement",
  "title": "Reported production \u2014 Bearing Cage 21",
  "publication_date": "2026-03-04",
  "source_name": "Generated Supplier Desk",
  "language": "en",
  "content_hash": "e93e64a2e91c3c56d7d2959ab4f3018e32fef7f019931edd65da1610c110329c"
}
```

### Evidence spans

- “As reported by Nova Industrial Ltd., Nova Lyon Plant produces Bearing Cage 21 with an average lead time of 16 days.” (start=0, end=115)

**Stance evidence:**
- “As reported by Nova Industrial Ltd.” (start=0, end=35)

### Extracted proposition (L2 grounded)

```json
{
  "assertion_id": "A1",
  "document_id": "M3TDOC048",
  "subject_reference": {
    "kind": "mention",
    "entity_type": "Facility",
    "mention_id": "M2"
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
  "source_stance": "reported",
  "attributed_to": "Nova Industrial Ltd.",
  "relationship_attributes": {
    "attribute_kind": "produces",
    "lead_time_days": 16,
    "lead_time_text": "an average lead time of 16 days",
    "lead_time_status": "stated",
    "ceased_as_of": null,
    "ceased_as_of_precision": null,
    "notes": null
  },
  "evidence_spans": [
    {
      "quote": "As reported by Nova Industrial Ltd., Nova Lyon Plant produces Bearing Cage 21 with an average lead time of 16 days.",
      "start": 0,
      "end": 115
    }
  ],
  "stance_evidence_spans": [
    {
      "quote": "As reported by Nova Industrial Ltd.",
      "start": 0,
      "end": 35
    }
  ],
  "notes": null
}
```

### Entity mentions & catalog records

```json
{
  "gold_identities": [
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
      "canonical_id": "M3TITM-021",
      "candidate_canonical_ids": [],
      "underlying_identity": null,
      "notes": null
    }
  ],
  "runtime_identities": {
    "subject": {
      "canonical_id": "M3TFAC-0011",
      "resolution_status": "accepted",
      "reason": "accepted_by_threshold_and_margin",
      "local_ref_id": "LE2",
      "candidates": [
        {
          "canonical_id": "M3TFAC-0011",
          "score": 0.7000000000000001
        },
        {
          "canonical_id": "M3TFAC-0111",
          "score": 0.4516129032258065
        }
      ]
    },
    "object": {
      "canonical_id": "M3TITM-021",
      "resolution_status": "accepted",
      "reason": "unique_name_or_alias",
      "local_ref_id": "M3",
      "candidates": [
        {
          "canonical_id": "M3TITM-021"
        }
      ]
    }
  },
  "canonical_catalog_records": {
    "facilities": [
      {
        "id": "M3TFAC-0011",
        "name": "Nova Lyon Plant",
        "country": "France",
        "city": "Lyon",
        "supplier_id": "M3TSUP-001"
      }
    ],
    "items": [
      {
        "id": "M3TITM-021",
        "name": "Bearing Cage 21",
        "category": "component"
      }
    ],
    "suppliers": [
      {
        "id": "M3TSUP-001",
        "name": "Nova Industrial Ltd."
      }
    ]
  }
}
```

### Attributes

```json
{
  "relationship_attributes_extracted": {
    "attribute_kind": "produces",
    "lead_time_days": 16,
    "lead_time_text": "an average lead time of 16 days",
    "lead_time_status": "stated",
    "ceased_as_of": null,
    "ceased_as_of_precision": null,
    "notes": null
  },
  "relationship_attributes_normalized_runtime": {
    "lead_time_days": 16,
    "lead_time_text": "an average lead time of 16 days",
    "lead_time_status": "stated",
    "ceased_as_of": null,
    "ceased_as_of_precision": null
  },
  "incident_attributes_normalized_runtime": null,
  "polarity": "positive",
  "modality": "asserted",
  "temporal_scope": "current_at_publication",
  "source_stance_extracted": "reported",
  "source_stance_runtime": "reported"
}
```

### Original (frozen X2) promotion

```json
{
  "policy": "frozen_x2_promotion_m3.3",
  "candidate_id": "M3TDOC048:A1",
  "primary_disposition": "rejected_or_unendorsed",
  "reason_codes": [
    "reported_not_endorsed",
    "eligible_novel_produces"
  ],
  "eligible_for_materialization": false,
  "materialization_status": "withheld",
  "validation_outcomes": [
    {
      "check_id": "supported_predicate",
      "passed": true,
      "severity": "block",
      "message": "predicate=PRODUCES",
      "details": {}
    },
    {
      "check_id": "evidence_present",
      "passed": true,
      "severity": "block",
      "message": "candidate has evidence references",
      "details": {}
    },
    {
      "check_id": "produces_endpoint_types",
      "passed": true,
      "severity": "block",
      "message": "subject=Facility object=Item",
      "details": {}
    },
    {
      "check_id": "polarity_positive_for_novel",
      "passed": true,
      "severity": "info",
      "message": "polarity=positive",
      "details": {}
    },
    {
      "check_id": "modality_asserted",
      "passed": true,
      "severity": "info",
      "message": "modality=asserted",
      "details": {}
    },
    {
      "check_id": "stance_endorsed",
      "passed": false,
      "severity": "info",
      "message": "stance=reported",
      "details": {}
    },
    {
      "check_id": "publication_before_as_of",
      "passed": true,
      "severity": "block",
      "message": "publication_date=2026-03-04 as_of=2026-06-01",
      "details": {}
    },
    {
      "check_id": "lead_time_for_novel",
      "passed": true,
      "severity": "info",
      "message": "lead_time_days=16 status=stated",
      "details": {}
    },
    {
      "check_id": "produces_endpoints_resolved",
      "passed": true,
      "severity": "block",
      "message": "facility=accepted item=accepted",
      "details": {}
    }
  ],
  "policy_version": "m3.3-promotion-1.0.0"
}
```

### Counterfactual promotion (V2)

```json
{
  "variant": "V2",
  "label": "enforce_stance=False (ablation analytical mode)",
  "source_module": "src/supply_chain_kg/evaluation/e2e/ablations.py",
  "controls_relaxation": {
    "V0_enforce_stance": true,
    "V2_enforce_stance": false
  },
  "additional_predicted_edge_vs_V0": [
    "PRODUCES",
    "M3TFAC-0011",
    "M3TITM-021"
  ],
  "V2_accepted_facts_count": 18,
  "V0_accepted_facts_count": 16,
  "edge_in_V2_novel_tp_edges": true,
  "edge_absent_from_V0_predicted": true,
  "materialization_blocked": true,
  "validation_marker": [
    "analytical_mode: not eligible for canonical Neo4j materialization"
  ]
}
```

### Gold annotation & reference graph membership

```json
{
  "gold_annotation": {
    "eligibility": [
      {
        "assertion_id": "A1",
        "disposition": "eligible_novel_fact",
        "notes": null
      }
    ],
    "canonical_facts": [
      {
        "fact_id": "F1",
        "predicate": "PRODUCES",
        "subject_canonical_id": "M3TFAC-0011",
        "object_canonical_id": "M3TITM-021",
        "relationship_attributes": {
          "lead_time_days": 16
        },
        "incident_attributes": null,
        "source_assertion_ids": [
          "A1"
        ],
        "is_novel": true,
        "notes": null
      }
    ],
    "identities": [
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
        "canonical_id": "M3TITM-021",
        "candidate_canonical_ids": [],
        "underlying_identity": null,
        "notes": null
      }
    ],
    "authored_assertion": {
      "assertion_id": "A1",
      "document_id": "M3TDOC048",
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
      "source_stance": "reported",
      "attributed_to": "M3TSUP-001",
      "relationship_attributes": {
        "attribute_kind": "produces",
        "lead_time_days": 16,
        "lead_time_text": null,
        "lead_time_status": "stated",
        "ceased_as_of": null,
        "ceased_as_of_precision": null,
        "notes": null
      },
      "evidence_spans": [
        {
          "quote": "Nova Lyon Plant produces Bearing Cage 21 with an average lead time of 16 days.",
          "start": 37,
          "end": 115
        }
      ],
      "stance_evidence_spans": [
        {
          "quote": "As reported by Nova Industrial Ltd.",
          "start": 0,
          "end": 35
        }
      ],
      "notes": null
    }
  },
  "reference_graph_membership": {
    "edge": [
      "PRODUCES",
      "M3TFAC-0011",
      "M3TITM-021"
    ],
    "in_base_graph_produces": false,
    "in_expected_final_produces": true,
    "only_in_reference_a_vs_base": true,
    "in_reference_a_novel_edge_set": true,
    "in_x2_V0_predicted_edges": false,
    "in_V2_predicted_edges": true,
    "novel_fact_id": "M3TDOC048:F1",
    "graph_bundle_scenarios": [
      "S14_corroborated_production"
    ]
  }
}
```

---

