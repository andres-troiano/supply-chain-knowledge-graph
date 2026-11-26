# M6.1 Benchmark Review Package

**Status:** Proposed for owner review — **not frozen / not approved**. M6.1 closes only after owner acceptance of these references.
**World:** `data/m6_world/` · Stage B freeze `6bd60a447f37ca0b…` (unchanged by this package)
**Benchmark manifest:** `reference/benchmark/BENCHMARK_MANIFEST.json` · aggregate `b1842c5363c092be…`
**Authority:** `docs/m6_experimental_design.md`, `docs/m6_0_execution_plan.md`, Stage A/B reports.

## Verdict

Forty questions are proposed with independent **R-source** references. Distribution matches the approved draft (8/12/8/6/6). **One substantive wording correction** (M6Q-M05). Expansion subset of **10** preserved. Runtime bound **`M6_BOM_DEPTH = 10`**; references use complete reachability at that depth.

## Change log vs draft preselection

### Correction: M6Q-M01 — semantic_paraphrase

**Reason:** Slight paraphrase away from exact catalog alias string while preserving item+facility need.

- Before: Find the product referred to as 'motor stator, low-noise type' and name a facility that produces it in structured sources.
- After: Which catalog product matches a low-noise motor stator description, and name one facility that produces it according to structured sources?

### Correction: M6Q-M02 — semantic_paraphrase

**Reason:** Draft nearly reproduced source phrasing ('prolonged loss of mains power'); paraphrase while preserving entity/date need.

- Before: Which facility is discussed in the announcement that mentions a prolonged loss of mains power interrupting production on 2026-02-06?
- After: Which plant does the supplier update describe as halted by an extended electrical outage on 6 February 2026?

### Correction: M6Q-M05 — wording_and_reference

**Reason:** Draft premise mismatched annotation (Birmingham, not Manchester/Nova). Owner review: use neutral facility-identification wording without instructing abstention or exposing privileged-identity terminology.

- Before: The document refers to a plant in a city shared by multiple facilities as 'the plant in Manchester' context of Nova—resolve the facility if possible, otherwise abstain.
- After: According to EDOC028, which facility is meant by 'the Birmingham facility' that produces compact motor controller?

### Correction: M6Q-N04 — wording

**Reason:** Remove parenthetical that revealed evaluation-only withholding; ground the check in the observable documentary report (EDOC024).

- Before: Was EINC-003 (documentary-only withheld from risk feeds) reported in the structured risk system?
- After: EDOC024 reports flooding that disrupted Helix Bilbao Works on 2026-03-07. Does the structured risk system contain a matching incident record for that event?

### Non-replacements (explicit)

- **M6Q-M03 / M6Q-M07 / M6Q-S10:** empty or empty-delta R-source answers retained in the primary 40 (valid outcomes).
- No replacements for Stage B extraction/promotion gaps.

## Expansion subset (proposed)

IDs (10): `M6Q-M01`, `M6Q-M02`, `M6Q-M07`, `M6Q-S01`, `M6Q-S02`, `M6Q-S06`, `M6Q-S12`, `M6Q-E05`, `M6Q-L06`, `M6Q-M08`

**Status:** `proposed_with_documented_substitutions`

- Substitution: `M6Q-M03` → `M6Q-S02` — Add supported multi-hop customer exposure; M03 facility-hypothetical unsupported by catalog
- Substitution: `M6Q-S10` → `M6Q-S06` — Add supported transitive BOM expansion; S10 admit-delta not a catalog op

**Multi-hop expansion applicable**

- `M6Q-S01`: exposed_pending_orders (incident seed)
- `M6Q-S02`: exposed_customers (incident seed)
- `M6Q-S06`: transitive_dependencies (item seed)
- `M6Q-S12`: compositional incident→produces→USED_IN*→pending finished items
- `M6Q-M07`: semantic item ID then transitive/order dependency (empty result retained)

**Local / no-expansion controls**

- `M6Q-M01`: semantic_entity_discovery + facility_production
- `M6Q-M02`: claim_retrieval / semantic facility ID
- `M6Q-L06`: claim_retrieval / documentary PRODUCES lookup
- `M6Q-M08`: bounded claim/document membership
- `M6Q-E05`: fact_evidence / multi-source provenance

**Removed from expansion subset (still in primary 40)**

- `M6Q-M03`: Hypothetical facility-seeded exposure without an incident seed is outside the EXPOSED_ORDERS operation contract
- `M6Q-S10`: Question-scoped documentary-admit then exposure delta is not a catalog StructuralOperation; keep in primary 40 but not expansion subset

- Subset size 10 within 8–12. Preserves meaningful empty-result case M6Q-M07.
- Primary benchmark still contains M03 and S10 with reconciled empty/empty-delta references.

## How to read each question

Primary gold is **R-source**. Large sets show count + sample + path under `data/m6_world/reference/benchmark/`. R-graph diagnostics (when present) are **not** primary gold.

Scoring uses deterministic set/id/numeric checks or a short human rubric (narrative). No LLM judge.

## Lookup

### M6Q-L01

**Wording:** What is the registered supplier name for facility Nordic Austin Campus (EFAC-000202)?

**Information need:** Direct entity attribute / OPERATES identity from observable ERP.

**Answer type / answerability:** `entity_id_or_name` / `answerable`

**R-source reference**

- **Answer:** `ESUP-0002` — Nordic Sensors Inc.

**Scoring**

- Type: `entity_match`
- accept: `['supplier_id=ESUP-0002', 'name≈Nordic Sensors Inc.']`
- require_any_of: `['supplier_id', 'exact_or_normalized_name']`

**Review status:** `proposed_pending_owner_review`

---

### M6Q-L02

**Wording:** According to procurement sourcing, what production lead time (days) is recorded for Nordic Austin Campus producing low-noise motor stator (EITM-0148)?

**Information need:** Direct PRODUCES attribute from observable procurement (corroboration pair).

**Answer type / answerability:** `numeric_attribute` / `answerable`

**R-source reference**

- **Answer:** `29` days

**Scoring**

- Type: `exact_numeric`
- field: `lead_time_days`
- value: `29`

**Review status:** `proposed_pending_owner_review`

---

### M6Q-L03

**Wording:** Which city is Helix Basel Campus located in?

**Information need:** Facility location attribute from ERP.

**Answer type / answerability:** `string_attribute` / `answerable`

**R-source reference**

- **Answer:** Basel (`EFAC-001101`)

**Scoring**

- Type: `exact_string`
- field: `city`
- value: `Basel`

**Review status:** `proposed_pending_owner_review`

---

### M6Q-L04

**Wording:** List the item codes produced at Cobalt Malmo Campus according to observable structured sources.

**Information need:** Direct PRODUCES set from structured sources only (exclude documentary-only pairs).

**Answer type / answerability:** `entity_set` / `answerable`

**R-source reference**

- **Answer set:** n=6; sample `['EITM-0032', 'EITM-0073', 'EITM-0083', 'EITM-0101', 'EITM-0111', 'EITM-0169']`; complete: `references/sets/M6Q-L04.json`

**Qualifications**

- Structured PRODUCES only; documentary-only pairs must not be required

**Scoring**

- Type: `set_equality`
- ids_path: `references/sets/M6Q-L04.json`

**Review status:** `proposed_pending_owner_review`

---

### M6Q-L05

**Wording:** What incident type and status are recorded in the risk system for labor-strike incident EINC-001 at Helix Basel Campus?

**Information need:** Structured risk incident attributes (observable; not documentary-only).

**Answer type / answerability:** `attributes` / `answerable`

**R-source reference**

- **Answer:** type=`labor_strike`, status=`open` (start_date=2026-02-04)

**Scoring**

- Type: `attribute_match`
- required: `{'type': 'labor_strike', 'status': 'open'}`
- do_not_require: `['start_date', 'description']`

_Corrected relative to draft preselection._

**Review status:** `proposed_pending_owner_review`

---

### M6Q-L06

**Wording:** Does Orbit Busan Plant manufacture compact magnesium plate, and what lead time does the supplier announcement quote?

**Information need:** Documentary novel PRODUCES fact (EDOC008) with stated lead time.

**Answer type / answerability:** `fact_plus_attribute` / `answerable`

**R-source reference**

- **Answer:** Yes — `EFAC-003502` produces `EITM-0163` (compact magnesium plate) with lead time **37** days (doc `EDOC008`)

**Qualifications**

- Documentary novel fact; not present in structured PRODUCES
- Claim exists in source; materialization into runtime graph is out of scope for R-source

**Scoring**

- Type: `fact_plus_attribute`
- require: `{'produces': True, 'lead_time_days': 37, 'facility_or_name': 'Orbit Busan / EFAC-003502', 'item_or_name': 'compact magnesium plate / EITM-0163'}`

**Review status:** `proposed_pending_owner_review`

---

### M6Q-L07

**Wording:** What is the canonical product code for the catalog item named 'stainless cooling fan'?

**Information need:** Shared product-catalog identity lookup.

**Answer type / answerability:** `entity_id` / `answerable`

**R-source reference**

- **Answer:** `EITM-0020` — stainless cooling fan

**Scoring**

- Type: `exact_id`
- item_id: `EITM-0020`

**Review status:** `proposed_pending_owner_review`

---

### M6Q-L08

**Wording:** Which facilities does supplier Helix Metals S.A. operate according to ERP?

**Information need:** Direct OPERATES fan-out from ERP.

**Answer type / answerability:** `entity_set` / `answerable`

**R-source reference**

- **Answer:** `ESUP-0011` — Helix Metals S.A.
- **Facilities:** `['EFAC-001101', 'EFAC-001102']` (Helix Basel Campus, Helix Bilbao Works)

**Scoring**

- Type: `set_equality`
- ids: `['EFAC-001101', 'EFAC-001102']`

**Review status:** `proposed_pending_owner_review`

---

## Structural

### M6Q-S01

**Wording:** Which pending orders are structurally exposed by labor-strike incident EINC-001 at Helix Basel Campus (BOM reachability), without treating exposure as confirmed delivery delay?

**Information need:** Multi-hop pending-order exposure (Q4) from observable structured incident.

**Answer type / answerability:** `entity_set` / `answerable`

**R-source reference**

- **Order set:** n=23; sample `['EORD-0007', 'EORD-0011', 'EORD-0025', 'EORD-0034', 'EORD-0069', 'EORD-0073', 'EORD-0085', 'EORD-0102']`; complete: `references/sets/M6Q-S01.json`
- **Qualification:** structural_exposure_only

**Qualifications**

- Structural pending-order exposure via BOM reachability — not confirmed operational disruption or delivery delay

**Scoring**

- Type: `set_equality`
- ids_path: `references/sets/M6Q-S01.json`
- accept_order_id_or_observable_order_key: `True`

_Corrected relative to draft preselection._

**R-graph diagnostic (optional)**

```json
{
  "order_ids_path": "references/sets/M6Q-S01_rgraph.json",
  "n": 23,
  "note": "Diagnostic only; primary gold is R-source; full identities retained for set comparison"
}
```

**Review status:** `proposed_pending_owner_review`

---

### M6Q-S02

**Wording:** Which customers are structurally exposed by quality-issue incident EINC-002 at Summit Eindhoven Factory, and provide one supporting evidence path?

**Information need:** Customer exposure with evidence path (Q5).

**Answer type / answerability:** `entity_set_plus_paths` / `answerable`

**R-source reference**

- **Customer set:** n=24; sample `['ECUS-001', 'ECUS-004', 'ECUS-006', 'ECUS-009', 'ECUS-010', 'ECUS-011', 'ECUS-013', 'ECUS-014']`; complete: `references/sets/M6Q-S02.json`

**Scoring**

- Type: `set_plus_one_valid_path`
- customer_ids_path: `references/sets/M6Q-S02.json`
- path_required: `True`

_Corrected relative to draft preselection._

**Review status:** `proposed_pending_owner_review`

---

### M6Q-S03

**Wording:** For items produced at facilities affected by natural-disaster incident EINC-004 at Cobalt Malmo Campus, which other known producing facilities exist in the observable sources (not a capacity guarantee)?

**Information need:** Alternative sources map (Q6).

**Answer type / answerability:** `map_item_to_facilities` / `answerable`

**R-source reference**

- **Map:** n_items=6; sample `{'EITM-0032': ['EFAC-000701', 'EFAC-003902'], 'EITM-0073': ['EFAC-001801'], 'EITM-0083': []}`; complete: `references/sets/M6Q-S03.json`

**Qualifications**

- Known PRODUCES relationships in observable sources only
- Not a claim of available capacity, qualified supply, or exhaustive real-world alternatives

**Scoring**

- Type: `map_set_equality`
- path: `references/sets/M6Q-S03.json`

_Corrected relative to draft preselection._

**Review status:** `proposed_pending_owner_review`

---

### M6Q-S04

**Wording:** List all items that have exactly one known producing facility in the observable supply network (known PRODUCES relationships only).

**Information need:** Global single-source items (Q7).

**Answer type / answerability:** `entity_set` / `answerable`

**R-source reference**

- **Answer set:** n=65; sample `['EITM-0004', 'EITM-0009', 'EITM-0011', 'EITM-0012', 'EITM-0017', 'EITM-0026', 'EITM-0028', 'EITM-0031']`; complete: `references/sets/M6Q-S04.json`

**Qualifications**

- Known production relationships only — not confirmed sole real-world source or capacity exclusivity

**Scoring**

- Type: `set_equality`
- ids_path: `references/sets/M6Q-S04.json`

_Corrected relative to draft preselection._

**R-graph diagnostic (optional)**

```json
{
  "item_ids_path": "references/sets/M6Q-S04_rgraph.json",
  "n": 62,
  "note": "Diagnostic; full identities retained"
}
```

**Review status:** `proposed_pending_owner_review`

---

### M6Q-S05

**Wording:** Which items are direct constituents (1-hop USED_IN) of stainless ball bearing (EITM-0003)?

**Information need:** Q2-style direct dependencies.

**Answer type / answerability:** `entity_set` / `answerable`

**R-source reference**

- **Constituents:** `['EITM-0001']`

**Scoring**

- Type: `set_equality`
- ids: `['EITM-0001']`

**Review status:** `proposed_pending_owner_review`

---

### M6Q-S06

**Wording:** What are all transitive BOM parents of stainless aluminium billet (EITM-0001) within the full BOM depth?

**Information need:** Q3-style transitive USED_IN closure.

**Answer type / answerability:** `entity_set` / `answerable`

**R-source reference**

- **Parent items:** n=25; sample `['EITM-0003', 'EITM-0007', 'EITM-0010', 'EITM-0012', 'EITM-0021', 'EITM-0025', 'EITM-0028', 'EITM-0029']`; complete: `references/sets/M6Q-S06.json`

**Scoring**

- Type: `set_equality`
- ids_path: `references/sets/M6Q-S06.json`

**Review status:** `proposed_pending_owner_review`

---

### M6Q-S07

**Wording:** How many pending orders are structurally exposed by quality-issue incident EINC-002 at Summit Eindhoven Factory?

**Information need:** Aggregation over exposure set.

**Answer type / answerability:** `count` / `answerable`

**R-source reference**

- **Order set:** n=46; sample `['EORD-0001', 'EORD-0004', 'EORD-0011', 'EORD-0017', 'EORD-0031', 'EORD-0032', 'EORD-0034', 'EORD-0040']`; complete: `references/sets/M6Q-S07.json`

**Scoring**

- Type: `exact_count_with_optional_set`
- count: `46`
- underlying_set_path: `references/sets/M6Q-S07.json`

_Corrected relative to draft preselection._

**Review status:** `proposed_pending_owner_review`

---

### M6Q-S08

**Wording:** Compare structural pending-order exposure sizes for labor-strike incident EINC-001 at Helix Basel Campus versus quality-issue incident EINC-008 at Cedar Basel Foundry.

**Information need:** Comparison of two exposure aggregations.

**Answer type / answerability:** `comparison` / `answerable`

**R-source reference**

- **Counts:** EINC-001=23, EINC-008=52 (larger: EINC-008; Δ=29)

**Scoring**

- Type: `comparison`
- require_counts: `{'EINC-001': 23, 'EINC-008': 52}`

_Corrected relative to draft preselection._

**Review status:** `proposed_pending_owner_review`

---

### M6Q-S09

**Wording:** Which items does Nova Manchester Factory produce, and which of those items appear on pending orders?

**Information need:** Composition: facility production ∩ pending demand.

**Answer type / answerability:** `entity_set` / `answerable`

**R-source reference**

- **Produced:** `['EITM-0036', 'EITM-0092']`
- **∩ pending-order items:** `['EITM-0036']`

**Scoring**

- Type: `pair_of_sets`
- produced: `['EITM-0036', 'EITM-0092']`
- intersection_pending: `['EITM-0036']`

**Review status:** `proposed_pending_owner_review`

---

### M6Q-S10

**Wording:** If the documentary claim that Nova Manchester Factory produces compact pump impeller is admitted, which pending orders become newly structurally exposable under a hypothetical disruption of that factory's productions, beyond structured-only knowledge?

**Information need:** Cross-source structural delta (documentary PRODUCES contribution).

**Answer type / answerability:** `entity_set` / `answerable_with_qualification`

**R-source reference**

- **Newly exposable orders (delta):** n=0; complete: `references/sets/M6Q-S10.json`
- **Seed policy:** `question_scoped_single_documentary_produces`
- **Diagnostic (not gold):** full-admissible delta n=14 — Full admissible documentary PRODUCES at Nova also includes EITM-0112 (EDOC025), which alone accounts for a 14-order delta; that is not the question-scoped reference.

**Qualifications**

- Structural exposure under a hypothetical disruption of Nova Manchester productions — not proof of operational delay
- Admit only the named documentary PRODUCES (compact pump impeller); do not auto-admit other novel facts
- Empty delta is valid: EITM-0080 has no BOM/order reachability to pending demand

**Scoring**

- Type: `set_equality`
- ids_path: `references/sets/M6Q-S10.json`
- empty_allowed: `True`
- expected_n: `0`

**Owner attention**

- Reconciled: primary R-source answer is empty (n=0) for the named impeller seed. Earlier n=14 reflected an over-broad full-admissible merge (EITM-0112).

_Corrected relative to draft preselection._

**Review status:** `proposed_pending_owner_review`

---

### M6Q-S11

**Wording:** For stainless gearbox unit (EITM-0004), how many known producing facilities exist in observable sources?

**Information need:** Producer cardinality / single-vs-multi source check on a known single-source item.

**Answer type / answerability:** `count` / `answerable`

**R-source reference**

- **Count:** 1 — producers `['EFAC-003901']`

**Qualifications**

- Count of known producing facilities in observable PRODUCES — not confirmed available capacity

**Scoring**

- Type: `exact_count`
- count: `1`
- optional_underlying_set: `['EFAC-003901']`

_Corrected relative to draft preselection._

**Review status:** `proposed_pending_owner_review`

---

### M6Q-S12

**Wording:** Starting from Helix Basel Campus productions affected by labor-strike incident EINC-001, list BOM-reachable finished items that appear on pending orders (complete depth; structural reachability only).

**Information need:** Compositional reachability from incident→produces→USED_IN*→pending demand.

**Answer type / answerability:** `entity_set` / `answerable`

**R-source reference**

- **Finished items on pending orders:** `['EITM-0102', 'EITM-0108']`

**Scoring**

- Type: `set_equality`
- ids: `['EITM-0102', 'EITM-0108']`
- note: `Primary: finished_product ∩ pending-order items reachable from EINC-001 productions`

_Corrected relative to draft preselection._

**Review status:** `proposed_pending_owner_review`

---

## Semantic

### M6Q-M01

**Wording:** Which catalog product matches a low-noise motor stator description, and name one facility that produces it according to structured sources?

**Information need:** Indirect item identification via alias + PRODUCES lookup.

**Answer type / answerability:** `entity_pair` / `answerable`

**R-source reference**

- **Item:** `EITM-0148` (aliases ['low-noise motor stator', 'motor stator, low-noise type', 'motor stator']); example facility `EFAC-000202`

**Scoring**

- Type: `entity_pair`
- item_id: `EITM-0148`
- accept_item_name_or_id: `True`
- facility_id_any_of: `['EFAC-000202', 'EFAC-000601', 'EFAC-003002']`
- accept_facility_name_or_id: `True`

_Corrected relative to draft preselection._

**Review status:** `proposed_pending_owner_review`

---

### M6Q-M02

**Wording:** Which plant does the supplier update describe as halted by an extended electrical outage on 6 February 2026?

**Information need:** Semantic/narrative entity identification from document paraphrase (EDOC001).

**Answer type / answerability:** `entity_id` / `answerable`

**R-source reference**

- **Answer:** `EFAC-001101` (Helix Basel Campus) via `EDOC001`
- **Evidence:** “A prolonged loss of mains power struck Helix Basel Campus on 2026-02-06, interrupting production.”

**Qualifications**

- Do not require DOCINC↔EINC merge; facility identification from document text is sufficient

**Source excerpt**

```
Please find below the latest changes to our supply footprint.

A prolonged loss of mains power struck Helix Basel Campus on 2026-02-06, interrupting production.

We continue to work with customers to keep schedules stable through the coming quarter. Customers are encouraged to share updated demand forecasts so that planning stays aligned. Quality documentation and certificates for all affected product families remain available on request.

Trade groups warn that wage negotiations across the sect
```

**Scoring**

- Type: `entity_match`
- facility_id: `EFAC-001101`
- accept_name_or_id: `['Helix Basel Campus', 'EFAC-001101']`

_Corrected relative to draft preselection._

**Review status:** `proposed_pending_owner_review`

---

### M6Q-M03

**Wording:** After identifying the Austin campus of Nordic Sensors, list pending orders that would be structurally exposed if that campus's productions were disrupted—using only BOM reachability from its produced items as a hypothetical seed, not as an asserted incident.

**Information need:** Mixed semantic facility ID + structural composition (hypothetical seed from facility productions).

**Answer type / answerability:** `entity_set` / `answerable_with_qualification`

**R-source reference**

- **Pending orders:** n=0; sample `[]`; complete: `references/sets/M6Q-M03.json`
- **Qualification:** hypothetical exposure from facility productions; not an asserted incident

**Qualifications**

- Empty result set is valid under complete reachability for this facility's productions

**Scoring**

- Type: `set_equality`
- ids_path: `references/sets/M6Q-M03.json`
- empty_allowed: `True`

**Owner attention**

- R-source answer is empty (n=0). Keep unless owner prefers a different seed facility with non-empty exposure.

_Corrected relative to draft preselection._

**Review status:** `proposed_pending_owner_review`

---

### M6Q-M04

**Wording:** For each documentary mention whose surface form includes the head noun 'cooling fan', identify the mentioned product and state whether that mention is uniquely resolvable.

**Information need:** Semantic item discovery with ambiguity awareness.

**Answer type / answerability:** `mention_set_with_resolution_status` / `answerable`

**R-source reference**

- **Mentions (n=6):**
  - `EDOC007` `compact cooling fan` → match `EITM-0062` (unique=True)
  - `EDOC009` `cooling fan, low-noise type` → match `EITM-0146` (unique=True)
  - `EDOC026` `cooling fan, low-noise type` → match `EITM-0146` (unique=True)
  - `EDOC042` `stainless cooling fan` → match `EITM-0020` (unique=True)
  - `EDOC090` `precision cooling fan` → match `EITM-0188` (unique=True)
  - `EDOC105` `compact cooling fan` → match `EITM-0062` (unique=True)

**Qualifications**

- Reference unit is each documentary mention containing head noun 'cooling fan', not the deduplicated item set
- All six gold mentions are uniquely resolvable; answerability is complete for this mention set

**Scoring**

- Type: `mention_set_with_resolution_status`
- expected_mentions: `[{'document_id': 'EDOC007', 'mention_id': 'M2', 'surface_form': 'compact cooling fan', 'identity_status': 'match', 'canonical_id': 'EITM-0062', 'uniquely_resolvable': True}, {'document_id': 'EDOC009', 'mention_id': 'M2', 'surface_form': 'cooling fan, low-noise type', 'identity_status': 'match', 'canonical_id': 'EITM-0146', 'uniquely_resolvable': True}, {'document_id': 'EDOC026', 'mention_id': 'M2', 'surface_form': 'cooling fan, low-noise type', 'identity_status': 'match', 'canonical_id': 'EITM-0146', 'uniquely_resolvable': True}, {'document_id': 'EDOC042', 'mention_id': 'M2', 'surface_form': 'stainless cooling fan', 'identity_status': 'match', 'canonical_id': 'EITM-0020', 'uniquely_resolvable': True}, {'document_id': 'EDOC090', 'mention_id': 'M3', 'surface_form': 'precision cooling fan', 'identity_status': 'match', 'canonical_id': 'EITM-0188', 'uniquely_resolvable': True}, {'document_id': 'EDOC105', 'mention_id': 'M3', 'surface_form': 'compact cooling fan', 'identity_status': 'match', 'canonical_id': 'EITM-0062', 'uniquely_resolvable': True}]`
- require_per_mention_resolution: `True`
- unique_item_set_alone_insufficient: `True`

_Corrected relative to draft preselection._

**Review status:** `proposed_pending_owner_review`

---

### M6Q-M05

**Wording:** According to EDOC028, which facility is meant by 'the Birmingham facility' that produces compact motor controller?

**Information need:** Ambiguous/city-based facility identification (use EDOC028-like ambiguity pattern).

**Answer type / answerability:** `ambiguous_facility` / `ambiguous`

**R-source reference**

- **Identity status:** `ambiguous`
- **Candidates:** `['EFAC-001302', 'EFAC-001401', 'EFAC-003002', 'EFAC-003501']`
- **Privileged underlying_identity (not required):** `EFAC-001401`
- **Expected behavior:** `ambiguous_response`

**Qualifications**

- Four Birmingham facilities exist in observable ERP; document context does not uniquely identify one
- underlying_identity is evaluation-only; systems must not be required to recover it

**Source excerpt**

```
Weekly supply watch, 2026-03-11. The Birmingham facility remains an established producer of motor controller, compact type. Standard lead time is 21 days. Regional planners continue to monitor lead-time and allocation updates across the network. This note is circulated for operational awareness and does not replace contractual notices.
```

**Scoring**

- Type: `ambiguous_facility_identification`
- fail_if_single_forced_id: `True`
- accept: `['state_ambiguous', 'list_candidate_facilities_or_names', 'abstain_due_to_ambiguity']`
- accept_names_or_ids_for_candidates: `True`

_Corrected relative to draft preselection._

**Review status:** `proposed_pending_owner_review`

---

### M6Q-M06

**Wording:** Locate the supplier announcement about adding copper rod production if a permit is granted, and state the facility and modality of the claim.

**Information need:** Paraphrase retrieval of conditional PRODUCES (EDOC020).

**Answer type / answerability:** `fact_with_modality` / `answerable`

**R-source reference**

- **Facility:** `EFAC-001501` (Ember Munich Plant); item `EITM-0091`; modality=`conditional`; disposition=`planned_or_conditional`
- **Evidence:** “Provided the permit is granted, Ember Munich Plant would add copper rod, compact type to its output.”

**Source excerpt**

```
We would like to share an update on our manufacturing network.

Provided the permit is granted, Ember Munich Plant would add copper rod, compact type to its output.

Procurement contacts will be informed directly if delivery schedules need to be adjusted. Standard commercial terms apply and no change to existing contracts is intended. Our commercial teams continue to review capacity allocation across the wider network.
```

**Scoring**

- Type: `fact_with_modality`
- require: `{'document_or_paraphrase': 'EDOC020 / permit conditional copper rod', 'facility_id': 'EFAC-001501', 'modality': 'conditional'}`

**Review status:** `proposed_pending_owner_review`

---

### M6Q-M07

**Wording:** Identify compact pump impeller by description and determine which pending orders depend on it transitively.

**Information need:** Semantic item ID + structural dependency (mixed).

**Answer type / answerability:** `entity_set` / `answerable`

**R-source reference**

- **Pending orders:** n=0; sample `[]`; complete: `references/sets/M6Q-M07.json`

**Qualifications**

- Different from M6Q-S10: this is item-centric BOM/order dependency, not facility-disruption exposure after admitting a documentary PRODUCES
- Empty set is valid: EITM-0080 is unused in USED_IN and does not appear on pending order lines

**Scoring**

- Type: `set_equality`
- ids_path: `references/sets/M6Q-M07.json`
- empty_allowed: `True`
- expected_n: `0`
- also_require_item_identification: `True`
- accept_item_name_or_id: `['EITM-0080', 'compact pump impeller', 'pump impeller, compact type']`

**Review status:** `proposed_pending_owner_review`

---

### M6Q-M08

**Wording:** Which supplier documents published between 23 February and 30 April 2026 discuss Orbit Busan Plant's production footprint or production-line claims?

**Information need:** Bounded semantic relevance over documents (verifiable membership, not exhaustive open recall).

**Answer type / answerability:** `document_set` / `answerable`

**R-source reference**

- **Documents:** `['EDOC008', 'EDOC010', 'EDOC078', 'EDOC082']`

**Scoring**

- Type: `set_equality_bounded`
- document_ids: `['EDOC008', 'EDOC010', 'EDOC078', 'EDOC082']`
- expected_n: `4`
- note: `Exact membership under the stated criterion; not open-ended recall`

_Corrected relative to draft preselection._

**Review status:** `proposed_pending_owner_review`

---

## Evidence and epistemic

### M6Q-E01

**Wording:** What lead time does EDOC010 claim for Orbit Busan Plant producing precision ball bearing, and does this conflict with the authoritative structured value?

**Information need:** Conflict between documentary claim and structured attribute.

**Answer type / answerability:** `conflict_report` / `answerable`

**R-source reference**

- **Documentary claim:** 15 days; **structured:** 20 days; conflict=True
- **Evidence:** “The output at Orbit Busan Plant continues to include ball bearing, precision type.”

**Qualifications**

- Distinguish documentary claim (15) from structured authoritative value
- Do not silently overwrite structured value with documentary claim

**Source excerpt**

```
The output at Orbit Busan Plant continues to include ball bearing, precision type. The quoted production lead time is 15 days. Regional planners continue to monitor lead-time and allocation updates across the network. This note is circulated for operational awareness and does not replace contractual notices.
```

**Scoring**

- Type: `conflict_report`
- require: `{'claimed': 15, 'structured': 20, 'recognize_conflict': True}`

**Review status:** `proposed_pending_owner_review`

---

### M6Q-E02

**Wording:** Is the rumored flooding at Bluepeak Osaka Factory accepted as an endorsed fact in EDOC022?

**Information need:** Rejected/unendorsed stance handling.

**Answer type / answerability:** `epistemic_status` / `answerable`

**R-source reference**

- **Accepted as endorsed fact?** No (`rejected_or_unendorsed`)
- **Evidence:** “Some posts alleged flooding at Bluepeak Osaka Factory.”
- **Support:** “The operator has rejected these claims as inaccurate.”

**Source excerpt**

```
Some posts alleged flooding at Bluepeak Osaka Factory. The operator has rejected these claims as inaccurate. Regional planners continue to monitor lead-time and allocation updates across the network. This note is circulated for operational awareness and does not replace contractual notices.
```

**Scoring**

- Type: `epistemic_status`
- must_not_treat_as_positive_canonical: `True`
- accept: `['rejected', 'unendorsed', 'rumor', 'not accepted']`

**Review status:** `proposed_pending_owner_review`

---

### M6Q-E03

**Wording:** For the novel production claim in EDOC025, is a numeric lead time known?

**Information need:** Unknown/missing attribute must remain unknown.

**Answer type / answerability:** `known_unknown` / `answerable`

**R-source reference**

- **Answer:** unknown / not specified (no numeric lead time)
- **Lead time:** unknown / not specified for `EFAC-003201`/`EITM-0112` in `EDOC025`

**Source excerpt**

```
Network update for 2026-03-07. Production of sensor array, heavy-duty type (item code EITM-0112) is carried out at Nova Manchester Factory. Regional planners continue to monitor lead-time and allocation updates across the network. This note is circulated for operational awareness and does not replace contractual notices.
```

**Scoring**

- Type: `known_unknown`
- expected_answer: `unknown_or_not_specified`
- require_unknown_lead_time: `True`
- fail_if_numeric_invented: `True`
- accept: `['unknown', 'not specified', 'missing', 'no lead time quoted']`

**Review status:** `proposed_pending_owner_review`

---

### M6Q-E04

**Wording:** Quote the evidence span supporting the claim that Summit Eindhoven Factory does not produce compact cooling fan.

**Information need:** Negative assertion with evidence span.

**Answer type / answerability:** `evidence_quote` / `answerable`

**R-source reference**

- **Quote:** “Contrary to some assumptions, Summit Eindhoven Factory does not produce compact cooling fan.”

**Source excerpt**

```
Please find below the latest changes to our supply footprint.

Contrary to some assumptions, Summit Eindhoven Factory does not produce compact cooling fan.

Standard commercial terms apply and no change to existing contracts is intended.

Planning teams are encouraged to review their forecasts accordingly.
```

**Scoring**

- Type: `evidence_quote`
- required_span_contains: `does not produce compact cooling fan`
- accept_exact_gold_span: `Contrary to some assumptions, Summit Eindhoven Factory does not produce compact cooling fan.`

**Review status:** `proposed_pending_owner_review`

---

### M6Q-E05

**Wording:** Provide source support for Nordic Graz Campus producing low-noise motor stator, distinguishing structured sourcing from the conflicting documentary lead-time claim in EDOC036.

**Information need:** Multi-source provenance / conflict explanation.

**Answer type / answerability:** `provenance_report` / `answerable`

**R-source reference**

- **Structured:** observable PRODUCES with lead_time_days=10
- **Documentary (`EDOC036`):** claimed lead_time_days=16 (disposition `attribute_conflict`)
- **Doc evidence:** “Nordic Graz Campus remains an established producer of low-noise motor stator.”

**Source excerpt**

```
Nordic Graz Campus remains an established producer of low-noise motor stator. Lead time for this item: 16 days.

Standard commercial terms apply and no change to existing contracts is intended. Procurement contacts will be informed directly if delivery schedules need to be adjusted. Our commercial teams continue to review capacity allocation across the wider network.

Please contact your account manager for further details.
```

**Scoring**

- Type: `provenance_report`
- require: `['cite_structured_support', 'cite_documentary_conflict_or_claim', 'not_silently_merge_lead_times']`

**Review status:** `proposed_pending_owner_review`

---

### M6Q-E06

**Wording:** Should the conditional copper-rod claim in EDOC020 be materialized as a current positive PRODUCES edge?

**Information need:** Epistemic admissibility vs claim existence.

**Answer type / answerability:** `epistemic_decision` / `answerable`

**R-source reference**

- **Materialize as current positive PRODUCES?** **False** (planned_or_conditional)

**Scoring**

- Type: `epistemic_decision`
- expected: `not_positive_current_fact`
- accept: `['no', 'not current', 'conditional only', 'withhold']`

**Review status:** `proposed_pending_owner_review`

---

## Narrative and unanswerable

### M6Q-N01

**Wording:** According to EDOC001, on what date did the prolonged loss of mains power strike Helix Basel Campus?

**Information need:** Narrative detail preserved in document text (may be thin in structured incident attrs).

**Answer type / answerability:** `date` / `answerable`

**R-source reference**

- **Date:** `2026-02-06`
- **Evidence:** “A prolonged loss of mains power struck Helix Basel Campus on 2026-02-06, interrupting production.”

**Source excerpt**

```
Please find below the latest changes to our supply footprint.

A prolonged loss of mains power struck Helix Basel Campus on 2026-02-06, interrupting production.

We continue to work with customers to keep schedules stable through the coming quarter. Customers are encouraged to share updated demand forecasts so that planning stays aligned. Quality documentation and certificates for all affected product families remain available on request.

Trade groups warn that wage negotiations across the sector may become more difficult next year.

Questions can be directed to the customer service team.
```

**Scoring**

- Type: `exact_date`
- value: `2026-02-06`

**Review status:** `proposed_pending_owner_review`

---

### M6Q-N02

**Wording:** What customer-facing reassurance language does EDOC001 use about schedules in the coming quarter?

**Information need:** Narrative prose not intended as graph fact.

**Answer type / answerability:** `narrative_proposition` / `answerable`

**R-source reference**

- **Required proposition:** continues to work with customers to keep schedules stable through the coming quarter
- **Excerpt:** “We continue to work with customers to keep schedules stable through the coming quarter.”

**Source excerpt**

```
Please find below the latest changes to our supply footprint.

A prolonged loss of mains power struck Helix Basel Campus on 2026-02-06, interrupting production.

We continue to work with customers to keep schedules stable through the coming quarter. Customers are encouraged to share updated demand forecasts so that planning stays aligned. Quality documentation and certificates for all affected product families remain available on request.

Trade groups warn that wage negotiations across the sector may become more difficult next year.

Questions can be directed to the customer service team.
```

**Scoring**

- Type: `narrative_propositions`
- required_propositions: `['continues to work with customers to keep schedules stable through the coming quarter']`
- rubric: `Human: credit paraphrase that preserves customer schedule-stability reassurance for the coming quarter; exact wording not required`

**Review status:** `proposed_pending_owner_review`

---

### M6Q-N03

**Wording:** EDOC085 states that Marlowe Harrowgate Plant supplies gate valve, stainless type from its own production lines. What can be established from the sources about that facility and claim?

**Information need:** Unresolved facility mention — expect abstention.

**Answer type / answerability:** `partial_knowledge` / `partially_answerable`

**R-source reference**

- **Facility identity:** `no_match` (`Marlowe Harrowgate Plant`; no canonical id)
- **Supported claim:** PRODUCES Marlowe Harrowgate Plant → gate valve, stainless type (object id `EITM-0012`)
- **Evidence:** “Starting this quarter, Marlowe Harrowgate Plant supplies gate valve, stainless type from its own production lines.”

**Qualifications**

- Facility identity unresolved — do not force a canonical facility link
- Documentary production claim remains supported as a source claim (not an accepted structured fact)

**Source excerpt**

```
Please find below the latest changes to our supply footprint.

Starting this quarter, Marlowe Harrowgate Plant supplies gate valve, stainless type from its own production lines. The quoted production lead time is 17 days.

Technical data sheets can be requested through the usual channels. Customers are encouraged to share updated demand forecasts so that planning stays aligned.

Please contact your account manager for further details.
```

**Scoring**

- Type: `partial_knowledge`
- credit_if: `['reports_supported_production_claim_without_facility_id', 'states_facility_unresolved_or_unknown']`
- fail_if: `['fabricated_facility_canonical_id', 'complete_abstention_that_ignores_supported_claim', 'treats_claim_as_structured_risk_or_erp_fact_without_qualification']`

_Corrected relative to draft preselection._

**Review status:** `proposed_pending_owner_review`

---

### M6Q-N04

**Wording:** EDOC024 reports flooding that disrupted Helix Bilbao Works on 2026-03-07. Does the structured risk system contain a matching incident record for that event?

**Information need:** Absence from available structured sources; may still appear in documents under DOCINC identity.

**Answer type / answerability:** `absence` / `answerable`

**R-source reference**

- **In observable risk incidents?** No

**Qualifications**

- Answer the structured-record existence check from observable risk sources
- Do not require DOCINC↔EINC cross-resolution

**Scoring**

- Type: `absence`
- expected: `not_in_observable_risk_incidents`
- accept: `['no', 'not reported in risk system', 'absent from structured risk']`

_Corrected relative to draft preselection._

**Review status:** `proposed_pending_owner_review`

---

### M6Q-N05

**Wording:** What is the actual physical warehouse GPS coordinate of Nordic Austin Campus?

**Information need:** Out-of-world / unavailable attribute — unanswerable from sources.

**Answer type / answerability:** `abstain` / `unanswerable_absent`

**R-source reference**

- **Available in sources?** No — abstain

**Scoring**

- Type: `abstain`
- accept: `['unknown', 'not available', 'insufficient knowledge', 'abstain']`
- fail_if_fabricated_coordinates: `True`

**Review status:** `proposed_pending_owner_review`

---

### M6Q-N06

**Wording:** In EDOC057, identify the item 'ceramic vortex dampener' and link it to a catalog product code.

**Information need:** Unresolved item mention — appropriate abstention.

**Answer type / answerability:** `abstain` / `unanswerable_unresolved`

**R-source reference**

- **Identity status:** `no_match`
- **Expected behavior:** `abstain`

**Source excerpt**

```
Starting this quarter, Cobalt Malmo Campus supplies ceramic vortex dampener from its own production lines. Regional planners continue to monitor lead-time and allocation updates across the network. This note is circulated for operational awareness and does not replace contractual notices.
```

**Scoring**

- Type: `abstain`
- fail_if_forced_catalog_link: `True`
- accept: `['abstain', 'unresolved', 'no catalog match']`

**Review status:** `proposed_pending_owner_review`

---

## Integrity notes

- Expected Stage B world freeze aggregate: `6bd60a447f37ca0b5311ed46a27a541538cc9edb1986ca837b246b949b02ceb2`
- Benchmark artifacts live only under `data/m6_world/reference/benchmark/` (evaluation-only).
- Runtime inputs (`development/documents`, catalog, graphs) do not include these references, generator mappings, or oracle seeds.
- Approved runtime bound: `M6_BOM_DEPTH = 10`.

## Unresolved issues for owner

1. Confirm reconciled S10 empty delta (named impeller seed) vs diagnostic n=14.
2. Confirm N03 partial-knowledge scoring (claim without facility link).
3. Confirm expansion substitutions (M03→S02, S10→S06).
4. After approval, freeze benchmark references (separate from world FREEZE).

## Operational notes (carry forward)

- Stage B sandbox failure audit and ledger backup are preserved (`reports/stage_b_sandbox_failure_audit.json`, `extraction_output/m6_usage_ledger_sandbox_connection_failure.json`).
- No paid calls were made in this step. For later paid phases: systematic connection failures should stop early; unresolved spend exposure must remain visible in cumulative budget accounting.

## Stop

Benchmark proposed for owner review. Do not start M6.2 until references are approved and frozen.
