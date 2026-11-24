"""Linguistically-diverse development and held-out document corpus generation.

Partition separation
--------------------
Development  (prefix M3D, seed 3101, ~36 docs):
  25-recipe DEV family — operational memos, company announcements, analytical
  notes, risk memos, internal email registers.

Held-out     (prefix M3T, seed 3202, ~72 docs):
  26-recipe HELDOUT family — newswire datelines, regulatory notices, Q&A
  questionnaires, investor briefings, logistics advisories, multi-paragraph
  situation reports.

The two families use DIFFERENT sentence structures, vocabulary registers, and
document-type conventions — not merely style wrappers over identical bodies.

Diversity targets (approximate)
--------------------------------
* Multi-span evidence:   ~15-25 % of assertions
* Multi-assertion docs:  ~25-40 % of corpus
* Multi-event docs:      several per partition
* Modalities:            asserted / possible / planned / conditional
* Stance:                endorsed / reported / rejected
* Cross-sentence coref,  pronoun + abbrev variants
* No "unknown in catalog" / "ambiguous in catalog" language in doc text
* Novel incidents with pending exposure
* Production cessation: historical-positive + current-negative pair
* Existing PRODUCES, no LT  → eligible_relationship_corroboration
* Novel PRODUCES, no LT     → missing_required_attribute
"""

from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path
from random import Random
from typing import Any

from supply_chain_kg.config import REPO_ROOT
from supply_chain_kg.evaluation.document_corpus import (
    ANNOTATION_VERSION,
    BENCHMARK_AS_OF_DATE,
    CORPUS_VERSION,
)
from supply_chain_kg.evaluation.document_corpus.annotations import (
    CanonicalFactGold,
    DownstreamExpectation,
    PartitionGraphBundle,
)
from supply_chain_kg.evaluation.document_corpus.build_helpers import (
    add_incident,
    add_produces,
    bundle_from_parts,
    clone_dataset,
    default_item_catalog,
    eligibility,
    event_identity,
    event_ref,
    identity,
    make_assertion,
    mention_ref,
    span,
    write_partition_artifacts,
)
from supply_chain_kg.evaluation.document_corpus.scenarios import DifficultyScenario as S
from supply_chain_kg.knowledge_extraction.models import (
    Document,
    DocumentType,
    EntityMention,
    ExtractedIncident,
    MentionEntityType,
    Modality,
    Polarity,
    Predicate,
    TemporalScope,
    planned_canonical_incident_id,
)
from supply_chain_kg.models import (
    CustomerRecord,
    Dataset,
    FacilityRecord,
    IncidentFacilityRecord,
    IncidentRecord,
    IncidentStatus,
    IncidentType,
    ItemCategory,
    ItemRecord,
    OrderItemRecord,
    OrderRecord,
    OrderStatus,
    ProducesRecord,
    SupplierRecord,
    UsedInRecord,
)
from supply_chain_kg.validation import validate_dataset

# ---------------------------------------------------------------------------
# World constants
# ---------------------------------------------------------------------------

COUNTRIES = [
    ("Germany", "Stuttgart"),
    ("Germany", "Munich"),
    ("Japan", "Osaka"),
    ("Sweden", "Gothenburg"),
    ("United Kingdom", "Manchester"),
    ("Italy", "Turin"),
    ("France", "Lyon"),
    ("United States", "Cleveland"),
    ("Spain", "Bilbao"),
    ("Poland", "Wroclaw"),
]

SUPPLIER_ROOTS = [
    "Helix", "Vertex", "Summit", "Cascade", "Orion", "Nimbus", "Cobalt",
    "Granite", "Falcon", "Kinetic", "Lumen", "Nova", "Prism", "Ridge",
    "Solace", "Titan", "Willow", "Zenith", "Apex", "Beacon", "Cipher",
    "Ember", "Forge", "Glacier", "Horizon", "Ivory", "Jade", "Keystone",
]

ITEM_NAMES = [
    ("Hydraulic Seal", "component"),
    ("Bearing Cage", "component"),
    ("Impeller Blank", "component"),
    ("Pressure Transducer", "component"),
    ("Thermal Probe", "component"),
    ("Stator Core", "component"),
    ("Valve Insert", "component"),
    ("Logic Board", "subassembly"),
    ("Pump Cartridge", "subassembly"),
    ("Drive Unit", "subassembly"),
    ("Flow Module", "subassembly"),
    ("Centrifugal Pump", "finished_product"),
    ("Gate Valve", "finished_product"),
    ("Motor Controller", "finished_product"),
    ("Sensor Pack", "finished_product"),
    ("Coupling Ring", "component"),
    ("Filter Housing", "component"),
    ("Actuator Arm", "component"),
]

# ---------------------------------------------------------------------------
# Shared world builder (disjoint by prefix + seed)
# ---------------------------------------------------------------------------


def _build_world(
    *,
    seed: int,
    prefix: str,
    n_suppliers: int,
    n_items: int,
    n_customers: int,
    n_orders: int,
    n_base_incidents: int,
) -> Dataset:
    rng = Random(seed)
    suppliers: list[SupplierRecord] = []
    facilities: list[FacilityRecord] = []
    for i in range(1, n_suppliers + 1):
        sid = f"{prefix}SUP-{i:03d}"
        root = SUPPLIER_ROOTS[(i + seed) % len(SUPPLIER_ROOTS)]
        name = f"{root} Industrial Ltd."
        suppliers.append(SupplierRecord(id=sid, name=name))
        n_fac = 2 if i % 3 == 0 else 1
        for j in range(1, n_fac + 1):
            country, city = COUNTRIES[(i * 3 + j + seed) % len(COUNTRIES)]
            fid = f"{prefix}FAC-{i:03d}{j}"
            facilities.append(
                FacilityRecord(
                    id=fid,
                    name=f"{root} {city} Plant",
                    country=country,
                    city=city,
                    supplier_id=sid,
                )
            )

    items: list[ItemRecord] = []
    for i in range(1, n_items + 1):
        name, cat = ITEM_NAMES[(i + seed) % len(ITEM_NAMES)]
        iname = name if i <= len(ITEM_NAMES) else f"{name} {i}"
        items.append(
            ItemRecord(
                id=f"{prefix}ITM-{i:03d}",
                name=iname,
                category=ItemCategory(cat),
            )
        )

    customers = [
        CustomerRecord(id=f"{prefix}CUS-{i:03d}", name=f"Customer {prefix}{i}")
        for i in range(1, n_customers + 1)
    ]

    used_in: list[UsedInRecord] = []
    components = [it for it in items if it.category == ItemCategory.COMPONENT]
    subassemblies = [it for it in items if it.category == ItemCategory.SUBASSEMBLY]
    finished = [it for it in items if it.category == ItemCategory.FINISHED_PRODUCT]
    for idx, sub in enumerate(subassemblies):
        if components:
            used_in.append(
                UsedInRecord(
                    constituent_item_id=components[idx % len(components)].id,
                    parent_item_id=sub.id,
                    quantity=1.0,
                )
            )
    for idx, fin in enumerate(finished):
        if subassemblies:
            used_in.append(
                UsedInRecord(
                    constituent_item_id=subassemblies[idx % len(subassemblies)].id,
                    parent_item_id=fin.id,
                    quantity=1.0,
                )
            )
        if components:
            used_in.append(
                UsedInRecord(
                    constituent_item_id=components[(idx + 1) % len(components)].id,
                    parent_item_id=fin.id,
                    quantity=2.0,
                )
            )

    produces: list[ProducesRecord] = []
    for idx, fac in enumerate(facilities):
        item = items[idx % len(items)]
        produces.append(
            ProducesRecord(
                facility_id=fac.id,
                item_id=item.id,
                lead_time_days=7 + (idx % 21),
            )
        )
    for k in range(min(12, len(items))):
        fac = facilities[(k * 2) % len(facilities)]
        item = items[(k * 3 + 1) % len(items)]
        key = (fac.id, item.id)
        if key not in {(p.facility_id, p.item_id) for p in produces}:
            produces.append(
                ProducesRecord(facility_id=fac.id, item_id=item.id, lead_time_days=10 + k)
            )

    orders: list[OrderRecord] = []
    order_items: list[OrderItemRecord] = []
    for i in range(1, n_orders + 1):
        oid = f"{prefix}ORD-{i:03d}"
        cust = customers[(i - 1) % len(customers)]
        status = OrderStatus.PENDING if i % 5 != 0 else OrderStatus.COMPLETED
        orders.append(
            OrderRecord(
                id=oid,
                customer_id=cust.id,
                status=status,
                due_date=date(2026, 4, 1) + timedelta(days=i),
            )
        )
        target = finished[(i - 1) % len(finished)] if finished else items[(i - 1) % len(items)]
        order_items.append(OrderItemRecord(order_id=oid, item_id=target.id, quantity=float(1 + i % 5)))

    incidents: list[IncidentRecord] = []
    incident_facilities: list[IncidentFacilityRecord] = []
    for i in range(1, n_base_incidents + 1):
        iid = f"{prefix}INC-{i:03d}"
        fac = facilities[(i * 2) % len(facilities)]
        incidents.append(
            IncidentRecord(
                id=iid,
                type=rng.choice(list(IncidentType)),
                start_date=date(2026, 1, 1) + timedelta(days=i * 3),
                status=IncidentStatus.OPEN,
            )
        )
        incident_facilities.append(
            IncidentFacilityRecord(incident_id=iid, facility_id=fac.id)
        )

    dataset = Dataset(
        suppliers=suppliers,
        facilities=facilities,
        items=items,
        customers=customers,
        orders=orders,
        incidents=incidents,
        produces=produces,
        used_in=used_in,
        order_items=order_items,
        incident_facilities=incident_facilities,
    )
    validate_dataset(dataset).raise_if_invalid()
    return dataset


# ---------------------------------------------------------------------------
# Partition-specific recipe lists
# ---------------------------------------------------------------------------

def _dev_recipes() -> list[str]:
    """25 DEV recipes — ops memo / announcement / analytical register.

    Multi-assertion positions (★): 4, 9, 13, 15, 18, 19, 23
    Multi-span positions      (⊗): 1, 4, 5, 8, 23, 24
    """
    return [
        "dev_memo_incident",          # 1  ⊗  flooding ops-memo, 2-span evidence
        "dev_incident_possible",      # 2     "may face" without if-condition
        "dev_incident_conditional",   # 3     "If ..., may" conditional
        "dev_incident_multi",         # 4  ★⊗ pos+neg affects, 2-span on A1
        "dev_incident_resolved",      # 5  ⊗  resolved quality issue, 2-span
        "dev_incident_missing_date",  # 6     undated labor disruption
        "dev_incident_unknown_fac",   # 7     unknown annex, no-match
        "dev_production_novel",       # 8  ⊗  novel PRODUCES+LT, announcement, 2-span
        "dev_production_multi_item",  # 9  ★  2 items for 1 facility → 2 assertions
        "dev_production_corr_no_lt",  # 10    existing PRODUCES, no LT → relationship_corroboration
        "dev_production_novel_no_lt", # 11    novel PRODUCES, no LT → missing_required_attribute
        "dev_production_planned",     # 12    planned future PRODUCES
        "dev_production_cessation",   # 13 ★  historical+current cessation → 2 assertions
        "dev_ownership_conflict",     # 14    wrong operator → conflicting
        "dev_ownership_ok",           # 15 ★  OPERATES+PRODUCES → 2 assertions
        "dev_ambiguous_item",         # 16    ambiguous item alias (no catalog language)
        "dev_unknown_item",           # 17    unknown item (no catalog language)
        "dev_multi_event",            # 18 ★  two incidents in one doc → 2 assertions
        "dev_reported_stance",        # 19 ★  two reported PRODUCES claims → 2 assertions
        "dev_rejected_stance",        # 20    rejected OPERATES claim
        "dev_possible_only_prod",     # 21    possible PRODUCES ("may", no if-condition)
        "dev_pronoun_coref",          # 22    pronoun coref (It)
        "dev_abbrev_coref",           # 23 ★⊗ OPERATES+PRODUCES, abbrev name, 2-span
        "dev_multi_span",             # 24 ⊗  explicit 2-span incident evidence
        "dev_empty",                  # 25    no in-scope assertions
    ]


def _heldout_recipes() -> list[str]:
    """26 HELDOUT recipes — newswire / regulatory / investor / logistics register.

    Multi-assertion positions (★): 1, 3, 9, 12, 15, 18, 21
    Multi-span positions      (⊗): 1, 3, 6, 10, 25
    """
    return [
        "ho_newswire_incident",       # 1  ★⊗ dateline newswire pos+neg, 2-span
        "ho_incident_passive",        # 2     INCIDENT ADVISORY, passive voice
        "ho_incident_multi_para",     # 3  ★⊗ SITUATION REPORT, multi-para, pos+neg, 2-span
        "ho_incident_conditional",    # 4     Risk Disclosure if-then
        "ho_incident_possible",       # 5     supply advisory may (no if)
        "ho_incident_resolved",       # 6  ⊗  CLOSURE NOTICE, 2-span evidence
        "ho_incident_missing_date",   # 7     REGULATORY NOTIFICATION, no date
        "ho_incident_unknown_fac",    # 8     logistics report, unknown terminal
        "ho_incident_multi",          # 9  ★  RISK DISPATCH pos+neg → 2 assertions
        "ho_production_novel_reg",    # 10 ⊗  PRODUCT REGISTRATION NOTICE, 2-span
        "ho_production_quest",        # 11    Q&A supplier assessment
        "ho_production_multi_item",   # 12 ★  SUPPLY CHAIN PROFILE, 2 items → 2 assertions
        "ho_production_corr_no_lt",   # 13    SUPPLY CONFIRMATION, no LT → relationship_corroboration
        "ho_production_novel_no_lt",  # 14    SOURCING ALERT, no LT → missing_required_attribute
        "ho_production_cessation",    # 15 ★  SUPPLY UPDATE, historical+current → 2 assertions
        "ho_production_planned_inv",  # 16    INVESTOR BRIEFING, planned PRODUCES
        "ho_ownership_conflict",      # 17    logistics registry conflict
        "ho_ownership_ok",            # 18 ★  corporate profile OPERATES+PRODUCES → 2 assertions
        "ho_ambiguous_item",          # 19    procurement query, ambiguous item
        "ho_unknown_item",            # 20    trade intelligence, unknown part
        "ho_multi_event",             # 21 ★  CONSOLIDATED ALERT, 2 incidents → 2 assertions
        "ho_reported_stance",         # 22    "As reported by..." single claim
        "ho_rejected_stance",         # 23    submitted profile, rejected attribution
        "ho_possible_only_prod",      # 24    market intelligence may produce
        "ho_multi_span",              # 25 ⊗  RISK ASSESSMENT, explicit 2-span
        "ho_empty",                   # 26    weekly summary, no assertions
    ]


# ---------------------------------------------------------------------------
# Main builder
# ---------------------------------------------------------------------------


def build_generated_partition(
    *,
    partition: str,
    seed: int,
    prefix: str,
    n_documents: int,
    root: Path | None = None,
) -> Path:
    root = root or (REPO_ROOT / "data" / "documents" / partition)
    base = _build_world(
        seed=seed,
        prefix=prefix,
        n_suppliers=10 if partition == "development" else 12,
        n_items=18 if partition == "development" else 22,
        n_customers=5,
        n_orders=20 if partition == "development" else 28,
        n_base_incidents=3,
    )
    final = clone_dataset(base)
    rng = Random(seed + 17)

    recipes = _dev_recipes() if partition == "development" else _heldout_recipes()

    documents: list[Document] = []
    bundles: list[Any] = []
    scenarios: dict[str, list[str]] = {}
    novel_fact_ids: list[str] = []
    corroboration_ids: list[str] = []
    downstream: list[DownstreamExpectation] = []

    base_produces_set = {(p.facility_id, p.item_id) for p in base.produces}

    # -----------------------------------------------------------------------
    # Document loop
    # -----------------------------------------------------------------------

    doc_num = 0
    while doc_num < n_documents:
        doc_num += 1
        recipe = recipes[(doc_num - 1) % len(recipes)]
        doc_id = f"{prefix}DOC{doc_num:03d}"
        fac = base.facilities[(doc_num * 3) % len(base.facilities)]
        fac_b = base.facilities[(doc_num * 3 + 1) % len(base.facilities)]
        sup = next(s for s in base.suppliers if s.id == fac.supplier_id)
        item = base.items[(doc_num * 5) % len(base.items)]
        item_b = base.items[(doc_num * 5 + 2) % len(base.items)]
        pub = date(2026, 1, 15) + timedelta(days=doc_num)

        # -------------------------------------------------------------------
        # ══════════════  DEVELOPMENT RECIPES  ══════════════
        # -------------------------------------------------------------------

        if recipe == "dev_memo_incident":
            # Ops-memo register, active voice, multi-span AFFECTS evidence.
            inc_id = planned_canonical_incident_id(doc_id, "EV1")
            text = (
                f"Operations Memo — {pub.isoformat()}\n\n"
                f"{fac.name} has reported a flooding event affecting its production lines. "
                f"The incident began on {pub.isoformat()}. "
                f"Output at the {fac.city} facility remains suspended."
            )
            doc = Document(
                document_id=doc_id,
                document_type=DocumentType.INCIDENT_REPORT,
                title=f"Flooding at {fac.city} — Ops Memo",
                publication_date=pub,
                source_name="Generated Risk Wire",
                text=text,
            )
            final = add_incident(
                final,
                incident_id=inc_id,
                incident_type=IncidentType.NATURAL_DISASTER,
                start_date=pub,
                status=IncidentStatus.OPEN,
                facility_ids=[fac.id],
            )
            # downstream exposure
            produced = {p.item_id for p in base.produces if p.facility_id == fac.id}
            pending_oids, pending_custs = [], []
            for oi in base.order_items:
                order = next(o for o in base.orders if o.id == oi.order_id)
                if order.status == OrderStatus.PENDING and oi.item_id in produced:
                    pending_oids.append(order.id)
                    pending_custs.append(order.customer_id)
            if pending_oids:
                downstream.append(DownstreamExpectation(
                    incident_id=inc_id,
                    pending_order_ids=sorted(set(pending_oids))[:5],
                    customer_ids=sorted(set(pending_custs))[:5],
                ))
            scenarios[doc_id] = [
                S.S01_SINGLE_INCIDENT_ONE_FACILITY.value,
                S.S07_CONFIRMED_HISTORICAL_INCIDENT.value,
                S.S37_MULTI_SPAN_EVIDENCE.value,
            ]
            m1 = EntityMention(
                mention_id="M1",
                entity_type=MentionEntityType.FACILITY,
                surface_form=fac.name,
                evidence_spans=[span(text, fac.name, occurrence_index=0)],
            )
            m2 = EntityMention(
                mention_id="M2",
                entity_type=MentionEntityType.FACILITY,
                surface_form=f"{fac.city} facility",
                evidence_spans=[span(text, f"{fac.city} facility")],
                contextual_references=["M1"],
            )
            a1 = make_assertion(
                assertion_id="A1",
                document_id=doc_id,
                subject=event_ref("EV1"),
                predicate=Predicate.AFFECTS,
                obj=mention_ref(MentionEntityType.FACILITY, "M2"),
                polarity=Polarity.POSITIVE,
                modality=Modality.ASSERTED,
                temporal_scope=TemporalScope.HISTORICAL,
                evidence_spans=[
                    span(text, f"{fac.name} has reported a flooding event affecting its production lines."),
                    span(text, f"Output at the {fac.city} facility remains suspended."),
                ],
            )
            bundles.append(bundle_from_parts(
                document_id=doc_id,
                mentions=[m1, m2],
                events=[ExtractedIncident(
                    local_event_id="EV1",
                    event_type="natural_disaster",
                    event_description=f"Flooding at {fac.name}",
                    occurrence_date=pub,
                    reported_status="open",
                    evidence=[span(text, "flooding event affecting its production lines")],
                )],
                assertions=[a1],
                identities=[
                    identity("M1", MentionEntityType.FACILITY, "match", fac.id),
                    identity("M2", MentionEntityType.FACILITY, "match", fac.id),
                ],
                event_identities=[event_identity(doc_id, "EV1")],
                eligibility=[eligibility("A1", "eligible_novel_fact")],
                canonical_facts=[CanonicalFactGold(
                    fact_id="F1",
                    predicate=Predicate.AFFECTS,
                    subject_canonical_id=inc_id,
                    object_canonical_id=fac.id,
                    incident_attributes={"type": "natural_disaster", "start_date": pub.isoformat(), "status": "open"},
                    source_assertion_ids=["A1"],
                    is_novel=True,
                )],
                scenarios=scenarios[doc_id],
            ))
            novel_fact_ids.append(f"{doc_id}:F1")
            documents.append(doc)
            continue

        if recipe == "dev_incident_possible":
            # "may face" without explicit if-condition → Modality.POSSIBLE → possible_only
            text = (
                f"{fac.name} may face production delays over the coming weeks due to "
                f"ongoing port congestion in {fac.city}. "
                f"No confirmed disruption has been declared as of {pub.isoformat()}."
            )
            doc = Document(
                document_id=doc_id,
                document_type=DocumentType.RISK_BULLETIN,
                title=f"Possible delay risk — {fac.city}",
                publication_date=pub,
                source_name="Generated Risk Wire",
                text=text,
            )
            scenarios[doc_id] = [S.S06_HYPOTHETICAL_FUTURE_INCIDENT.value]
            bundles.append(bundle_from_parts(
                document_id=doc_id,
                mentions=[EntityMention(
                    mention_id="M1",
                    entity_type=MentionEntityType.FACILITY,
                    surface_form=fac.name,
                    evidence_spans=[span(text, fac.name, occurrence_index=0)],
                )],
                events=[ExtractedIncident(
                    local_event_id="EV1",
                    event_type="outage",
                    event_description="Possible production delay",
                    occurrence_date=None,
                    occurrence_date_text="coming weeks",
                    reported_status=None,
                    evidence=[span(text, f"{fac.name} may face production delays over the coming weeks")],
                )],
                assertions=[make_assertion(
                    assertion_id="A1",
                    document_id=doc_id,
                    subject=event_ref("EV1"),
                    predicate=Predicate.AFFECTS,
                    obj=mention_ref(MentionEntityType.FACILITY, "M1"),
                    polarity=Polarity.POSITIVE,
                    modality=Modality.POSSIBLE,
                    temporal_scope=TemporalScope.FUTURE,
                    evidence_spans=[span(text, f"{fac.name} may face production delays over the coming weeks due to ongoing port congestion in {fac.city}.")],
                )],
                identities=[identity("M1", MentionEntityType.FACILITY, "match", fac.id)],
                event_identities=[event_identity(doc_id, "EV1")],
                eligibility=[eligibility("A1", "possible_only")],
                canonical_facts=[],
                scenarios=scenarios[doc_id],
            ))
            documents.append(doc)
            continue

        if recipe == "dev_incident_conditional":
            # Explicit if-condition → Modality.CONDITIONAL → planned_or_conditional
            text = (
                f"If logistics bottlenecks persist through Q2, {fac.name} may encounter "
                f"output shortfalls affecting customer deliveries. "
                f"The situation is under review as of {pub.isoformat()}."
            )
            doc = Document(
                document_id=doc_id,
                document_type=DocumentType.RISK_BULLETIN,
                title=f"Conditional disruption risk — {fac.city}",
                publication_date=pub,
                source_name="Generated Risk Wire",
                text=text,
            )
            scenarios[doc_id] = [S.S06_HYPOTHETICAL_FUTURE_INCIDENT.value]
            bundles.append(bundle_from_parts(
                document_id=doc_id,
                mentions=[EntityMention(
                    mention_id="M1",
                    entity_type=MentionEntityType.FACILITY,
                    surface_form=fac.name,
                    evidence_spans=[span(text, fac.name, occurrence_index=0)],
                )],
                events=[ExtractedIncident(
                    local_event_id="EV1",
                    event_type="outage",
                    event_description="Conditional output shortfall",
                    occurrence_date=None,
                    occurrence_date_text="Q2",
                    reported_status=None,
                    evidence=[span(text, f"{fac.name} may encounter output shortfalls affecting customer deliveries")],
                )],
                assertions=[make_assertion(
                    assertion_id="A1",
                    document_id=doc_id,
                    subject=event_ref("EV1"),
                    predicate=Predicate.AFFECTS,
                    obj=mention_ref(MentionEntityType.FACILITY, "M1"),
                    polarity=Polarity.POSITIVE,
                    modality=Modality.CONDITIONAL,
                    temporal_scope=TemporalScope.FUTURE,
                    evidence_spans=[span(text, f"If logistics bottlenecks persist through Q2, {fac.name} may encounter output shortfalls affecting customer deliveries.")],
                )],
                identities=[identity("M1", MentionEntityType.FACILITY, "match", fac.id)],
                event_identities=[event_identity(doc_id, "EV1")],
                eligibility=[eligibility("A1", "planned_or_conditional")],
                canonical_facts=[],
                scenarios=scenarios[doc_id],
            ))
            documents.append(doc)
            continue

        if recipe == "dev_incident_multi":
            # Multi-facility incident: positive + negative AFFECTS; multi-span on A1.
            inc_id = planned_canonical_incident_id(doc_id, "EV1")
            text = (
                f"An earthquake struck the {fac.city} region on {pub.isoformat()}. "
                f"{fac.name} was confirmed affected, with operations halted. "
                f"{fac_b.name}, located in {fac_b.city}, remained fully operational."
            )
            doc = Document(
                document_id=doc_id,
                document_type=DocumentType.RISK_BULLETIN,
                title=f"Earthquake — {fac.city} region",
                publication_date=pub,
                source_name="Generated Risk Wire",
                text=text,
            )
            final = add_incident(
                final,
                incident_id=inc_id,
                incident_type=IncidentType.NATURAL_DISASTER,
                start_date=pub,
                status=IncidentStatus.OPEN,
                facility_ids=[fac.id],
            )
            scenarios[doc_id] = [
                S.S02_INCIDENT_MULTI_FACILITY.value,
                S.S05_EXPLICITLY_UNAFFECTED.value,
                S.S37_MULTI_SPAN_EVIDENCE.value,
            ]
            bundles.append(bundle_from_parts(
                document_id=doc_id,
                mentions=[
                    EntityMention(
                        mention_id="M1",
                        entity_type=MentionEntityType.FACILITY,
                        surface_form=fac.name,
                        evidence_spans=[span(text, fac.name, occurrence_index=0)],
                    ),
                    EntityMention(
                        mention_id="M2",
                        entity_type=MentionEntityType.FACILITY,
                        surface_form=fac_b.name,
                        evidence_spans=[span(text, fac_b.name, occurrence_index=0)],
                    ),
                ],
                events=[ExtractedIncident(
                    local_event_id="EV1",
                    event_type="natural_disaster",
                    event_description=f"Earthquake in {fac.city} region",
                    occurrence_date=pub,
                    reported_status="open",
                    evidence=[span(text, f"An earthquake struck the {fac.city} region on {pub.isoformat()}.")],
                )],
                assertions=[
                    make_assertion(
                        assertion_id="A1",
                        document_id=doc_id,
                        subject=event_ref("EV1"),
                        predicate=Predicate.AFFECTS,
                        obj=mention_ref(MentionEntityType.FACILITY, "M1"),
                        polarity=Polarity.POSITIVE,
                        modality=Modality.ASSERTED,
                        temporal_scope=TemporalScope.HISTORICAL,
                        evidence_spans=[
                            span(text, f"An earthquake struck the {fac.city} region on {pub.isoformat()}."),
                            span(text, f"{fac.name} was confirmed affected, with operations halted."),
                        ],
                    ),
                    make_assertion(
                        assertion_id="A2",
                        document_id=doc_id,
                        subject=event_ref("EV1"),
                        predicate=Predicate.AFFECTS,
                        obj=mention_ref(MentionEntityType.FACILITY, "M2"),
                        polarity=Polarity.NEGATIVE,
                        modality=Modality.ASSERTED,
                        temporal_scope=TemporalScope.HISTORICAL,
                        evidence_spans=[span(text, f"{fac_b.name}, located in {fac_b.city}, remained fully operational.")],
                    ),
                ],
                identities=[
                    identity("M1", MentionEntityType.FACILITY, "match", fac.id),
                    identity("M2", MentionEntityType.FACILITY, "match", fac_b.id),
                ],
                event_identities=[event_identity(doc_id, "EV1")],
                eligibility=[
                    eligibility("A1", "eligible_novel_fact"),
                    eligibility("A2", "negative_assertion"),
                ],
                canonical_facts=[CanonicalFactGold(
                    fact_id="F1",
                    predicate=Predicate.AFFECTS,
                    subject_canonical_id=inc_id,
                    object_canonical_id=fac.id,
                    incident_attributes={"type": "natural_disaster", "start_date": pub.isoformat(), "status": "open"},
                    source_assertion_ids=["A1"],
                    is_novel=True,
                )],
                scenarios=scenarios[doc_id],
            ))
            novel_fact_ids.append(f"{doc_id}:F1")
            documents.append(doc)
            continue

        if recipe == "dev_incident_resolved":
            # Resolved incident with multi-span evidence across two sentences.
            occ = pub - timedelta(days=28)
            inc_id = planned_canonical_incident_id(doc_id, "EV1")
            text = (
                f"Status Update — Resolved Incident\n\n"
                f"A quality failure at {fac.name} was first detected on {occ.isoformat()}. "
                f"The fault has been fully remediated as of {pub.isoformat()}. "
                f"Output at {fac.name} has resumed at normal capacity."
            )
            doc = Document(
                document_id=doc_id,
                document_type=DocumentType.INCIDENT_REPORT,
                title=f"Resolved quality issue — {fac.city}",
                publication_date=pub,
                source_name="Generated Risk Wire",
                text=text,
            )
            final = add_incident(
                final,
                incident_id=inc_id,
                incident_type=IncidentType.QUALITY_ISSUE,
                start_date=occ,
                status=IncidentStatus.RESOLVED,
                facility_ids=[fac.id],
            )
            scenarios[doc_id] = [
                S.S08_EXPLICITLY_RESOLVED.value,
                S.S07_CONFIRMED_HISTORICAL_INCIDENT.value,
                S.S37_MULTI_SPAN_EVIDENCE.value,
            ]
            bundles.append(bundle_from_parts(
                document_id=doc_id,
                mentions=[EntityMention(
                    mention_id="M1",
                    entity_type=MentionEntityType.FACILITY,
                    surface_form=fac.name,
                    evidence_spans=[span(text, fac.name, occurrence_index=0)],
                )],
                events=[ExtractedIncident(
                    local_event_id="EV1",
                    event_type="quality_issue",
                    event_description=f"Quality failure at {fac.name}",
                    occurrence_date=occ,
                    reported_status="resolved",
                    evidence=[span(text, f"A quality failure at {fac.name} was first detected on {occ.isoformat()}.")],
                )],
                assertions=[make_assertion(
                    assertion_id="A1",
                    document_id=doc_id,
                    subject=event_ref("EV1"),
                    predicate=Predicate.AFFECTS,
                    obj=mention_ref(MentionEntityType.FACILITY, "M1"),
                    polarity=Polarity.POSITIVE,
                    modality=Modality.ASSERTED,
                    temporal_scope=TemporalScope.HISTORICAL,
                    evidence_spans=[
                        span(text, f"A quality failure at {fac.name} was first detected on {occ.isoformat()}."),
                        span(text, f"Output at {fac.name} has resumed at normal capacity."),
                    ],
                )],
                identities=[identity("M1", MentionEntityType.FACILITY, "match", fac.id)],
                event_identities=[event_identity(doc_id, "EV1")],
                eligibility=[eligibility("A1", "eligible_novel_fact")],
                canonical_facts=[CanonicalFactGold(
                    fact_id="F1",
                    predicate=Predicate.AFFECTS,
                    subject_canonical_id=inc_id,
                    object_canonical_id=fac.id,
                    incident_attributes={"type": "quality_issue", "start_date": occ.isoformat(), "status": "resolved"},
                    source_assertion_ids=["A1"],
                    is_novel=True,
                )],
                scenarios=scenarios[doc_id],
            ))
            novel_fact_ids.append(f"{doc_id}:F1")
            documents.append(doc)
            continue

        if recipe == "dev_incident_missing_date":
            text = (
                f"Procurement advisory: a labor stoppage has been reported at {fac.name}. "
                f"The plant is affected. No date information was included in the initial report."
            )
            doc = Document(
                document_id=doc_id,
                document_type=DocumentType.RISK_BULLETIN,
                title=f"Undated labor disruption — {fac.city}",
                publication_date=pub,
                source_name="Generated Risk Wire",
                text=text,
            )
            scenarios[doc_id] = [S.S10_MISSING_OCCURRENCE_DATE.value]
            bundles.append(bundle_from_parts(
                document_id=doc_id,
                mentions=[EntityMention(
                    mention_id="M1",
                    entity_type=MentionEntityType.FACILITY,
                    surface_form=fac.name,
                    evidence_spans=[span(text, fac.name, occurrence_index=0)],
                )],
                events=[ExtractedIncident(
                    local_event_id="EV1",
                    event_type="labor_strike",
                    event_description="Undated labor stoppage",
                    occurrence_date=None,
                    reported_status="open",
                    attribute_notes={"occurrence_date": "missing"},
                    evidence=[span(text, f"a labor stoppage has been reported at {fac.name}.")],
                )],
                assertions=[make_assertion(
                    assertion_id="A1",
                    document_id=doc_id,
                    subject=event_ref("EV1"),
                    predicate=Predicate.AFFECTS,
                    obj=mention_ref(MentionEntityType.FACILITY, "M1"),
                    polarity=Polarity.POSITIVE,
                    modality=Modality.ASSERTED,
                    temporal_scope=TemporalScope.UNSPECIFIED,
                    evidence_spans=[span(text, "The plant is affected.")],
                )],
                identities=[identity("M1", MentionEntityType.FACILITY, "match", fac.id)],
                event_identities=[event_identity(doc_id, "EV1")],
                eligibility=[eligibility("A1", "missing_required_attribute")],
                canonical_facts=[],
                scenarios=scenarios[doc_id],
            ))
            documents.append(doc)
            continue

        if recipe == "dev_incident_unknown_fac":
            unknown_fac_name = f"Eastside {fac.city} Annex"
            text = (
                f"Flooding struck an industrial site near {fac.city} Port, "
                f"reported locally as {unknown_fac_name}. "
                f"The site was disrupted and inbound shipments have been rerouted."
            )
            doc = Document(
                document_id=doc_id,
                document_type=DocumentType.INCIDENT_REPORT,
                title=f"Flooding at unidentified annex — {fac.city}",
                publication_date=pub,
                source_name="Generated Risk Wire",
                text=text,
            )
            scenarios[doc_id] = [S.S12_UNKNOWN_FACILITY.value, S.S29_UNKNOWN_FACILITY_ENTITY.value]
            bundles.append(bundle_from_parts(
                document_id=doc_id,
                mentions=[EntityMention(
                    mention_id="M1",
                    entity_type=MentionEntityType.FACILITY,
                    surface_form=unknown_fac_name,
                    evidence_spans=[span(text, unknown_fac_name, occurrence_index=0)],
                )],
                events=[ExtractedIncident(
                    local_event_id="EV1",
                    event_type="natural_disaster",
                    event_description=f"Flooding at {unknown_fac_name}",
                    occurrence_date=None,
                    occurrence_date_text="recent",
                    reported_status="open",
                    evidence=[span(text, f"reported locally as {unknown_fac_name}.")],
                )],
                assertions=[make_assertion(
                    assertion_id="A1",
                    document_id=doc_id,
                    subject=event_ref("EV1"),
                    predicate=Predicate.AFFECTS,
                    obj=mention_ref(MentionEntityType.FACILITY, "M1"),
                    polarity=Polarity.POSITIVE,
                    modality=Modality.ASSERTED,
                    temporal_scope=TemporalScope.HISTORICAL,
                    evidence_spans=[span(text, "The site was disrupted and inbound shipments have been rerouted.")],
                )],
                identities=[identity("M1", MentionEntityType.FACILITY, "no_match")],
                event_identities=[event_identity(doc_id, "EV1")],
                eligibility=[eligibility("A1", "unresolved_entity")],
                canonical_facts=[],
                scenarios=scenarios[doc_id],
            ))
            documents.append(doc)
            continue

        if recipe == "dev_production_novel":
            # Novel PRODUCES with LT; announcement register; multi-span evidence.
            existing_in_final = {(p.facility_id, p.item_id) for p in final.produces}
            novel_pair = None
            for f_ in base.facilities:
                for it_ in base.items:
                    if (f_.id, it_.id) not in existing_in_final:
                        novel_pair = (f_, it_)
                        break
                if novel_pair:
                    break
            if novel_pair is None:
                # Fallback to no-assertion doc
                text = f"Supply advisory {doc_id}: no new production changes to report."
                doc = Document(
                    document_id=doc_id,
                    document_type=DocumentType.RISK_BULLETIN,
                    title="Supply advisory — no changes",
                    publication_date=pub,
                    source_name="Generated Supplier Desk",
                    text=text,
                )
                scenarios[doc_id] = [S.S40_NO_IN_SCOPE_ASSERTIONS.value]
                bundles.append(bundle_from_parts(
                    document_id=doc_id, mentions=[], events=[], assertions=[],
                    identities=[], event_identities=[], eligibility=[],
                    canonical_facts=[], scenarios=scenarios[doc_id],
                ))
                documents.append(doc)
                continue
            fac_n, item_n = novel_pair
            lt = 10 + (doc_num % 11)
            text = (
                f"{fac_n.name} has expanded its manufacturing portfolio. "
                f"The facility now produces {item_n.name} (Part No. {item_n.id}). "
                f"Standard lead time for this item is {lt} days."
            )
            doc = Document(
                document_id=doc_id,
                document_type=DocumentType.SUPPLIER_ANNOUNCEMENT,
                title=f"New production — {item_n.name}",
                publication_date=pub,
                source_name="Generated Supplier Desk",
                text=text,
            )
            final = add_produces(final, facility_id=fac_n.id, item_id=item_n.id, lead_time_days=lt)
            scenarios[doc_id] = [
                S.S13_NEW_CONFIRMED_PRODUCTION.value,
                S.S19_PRODUCTION_WITH_LEAD_TIME.value,
                S.S32_PRODUCT_CODE_DISAMBIGUATES.value,
                S.S37_MULTI_SPAN_EVIDENCE.value,
            ]
            # Downstream: novel PRODUCES changes single-source exposure
            produced_by = [
                p.facility_id for p in base.produces if p.item_id == item_n.id
            ]
            if len(produced_by) == 0:
                # single-source after addition
                for oi in base.order_items:
                    if oi.item_id == item_n.id:
                        order = next(o for o in base.orders if o.id == oi.order_id)
                        if order.status == OrderStatus.PENDING:
                            downstream.append(DownstreamExpectation(
                                incident_id=f"novel-produces-{fac_n.id}-{item_n.id}",
                                pending_order_ids=[order.id],
                                customer_ids=[order.customer_id],
                                notes="Novel PRODUCES broadens single-source coverage",
                            ))
                            break
            bundles.append(bundle_from_parts(
                document_id=doc_id,
                mentions=[
                    EntityMention(
                        mention_id="M1",
                        entity_type=MentionEntityType.FACILITY,
                        surface_form=fac_n.name,
                        evidence_spans=[span(text, fac_n.name, occurrence_index=0)],
                    ),
                    EntityMention(
                        mention_id="M2",
                        entity_type=MentionEntityType.ITEM,
                        surface_form=f"{item_n.name} (Part No. {item_n.id})",
                        evidence_spans=[span(text, f"{item_n.name} (Part No. {item_n.id})")],
                        extracted_attributes={"product_name": item_n.name, "product_code": item_n.id},
                    ),
                ],
                events=[],
                assertions=[make_assertion(
                    assertion_id="A1",
                    document_id=doc_id,
                    subject=mention_ref(MentionEntityType.FACILITY, "M1"),
                    predicate=Predicate.PRODUCES,
                    obj=mention_ref(MentionEntityType.ITEM, "M2"),
                    polarity=Polarity.POSITIVE,
                    modality=Modality.ASSERTED,
                    temporal_scope=TemporalScope.CURRENT_AT_PUBLICATION,
                    relationship_attributes={"lead_time_days": lt, "lead_time_status": "stated"},
                    evidence_spans=[
                        span(text, f"The facility now produces {item_n.name} (Part No. {item_n.id})."),
                        span(text, f"Standard lead time for this item is {lt} days."),
                    ],
                )],
                identities=[
                    identity("M1", MentionEntityType.FACILITY, "match", fac_n.id),
                    identity("M2", MentionEntityType.ITEM, "match", item_n.id),
                ],
                event_identities=[],
                eligibility=[eligibility("A1", "eligible_novel_fact")],
                canonical_facts=[CanonicalFactGold(
                    fact_id="F1",
                    predicate=Predicate.PRODUCES,
                    subject_canonical_id=fac_n.id,
                    object_canonical_id=item_n.id,
                    relationship_attributes={"lead_time_days": lt},
                    source_assertion_ids=["A1"],
                    is_novel=True,
                )],
                scenarios=scenarios[doc_id],
            ))
            novel_fact_ids.append(f"{doc_id}:F1")
            documents.append(doc)
            continue

        if recipe == "dev_production_multi_item":
            # Two PRODUCES assertions for two items (may be novel or existing).
            lt_a = 10 + doc_num % 7
            lt_b = 15 + doc_num % 9
            item_a = base.items[(doc_num * 5) % len(base.items)]
            item_b2 = base.items[(doc_num * 7 + 1) % len(base.items)]
            if item_b2.id == item_a.id:
                item_b2 = base.items[(doc_num * 7 + 3) % len(base.items)]
            final_set = {(p.facility_id, p.item_id) for p in final.produces}
            is_a_novel = (fac.id, item_a.id) not in base_produces_set
            is_b_novel = (fac.id, item_b2.id) not in base_produces_set
            if is_a_novel and (fac.id, item_a.id) not in final_set:
                final = add_produces(final, facility_id=fac.id, item_id=item_a.id, lead_time_days=lt_a)
            if is_b_novel and (fac.id, item_b2.id) not in final_set:
                final = add_produces(final, facility_id=fac.id, item_id=item_b2.id, lead_time_days=lt_b)
            a_disp = "eligible_novel_fact" if is_a_novel else "eligible_attribute_corroboration"
            b_disp = "eligible_novel_fact" if is_b_novel else "eligible_attribute_corroboration"
            text = (
                f"{fac.name} has confirmed production of two components: "
                f"{item_a.name} with a {lt_a}-day lead time "
                f"and {item_b2.name} with a {lt_b}-day lead time."
            )
            doc = Document(
                document_id=doc_id,
                document_type=DocumentType.SUPPLIER_ANNOUNCEMENT,
                title=f"Dual production confirmation — {fac.city}",
                publication_date=pub,
                source_name="Generated Supplier Desk",
                text=text,
            )
            scenarios[doc_id] = [S.S21_MULTI_ITEM_ONE_FACILITY.value, S.S19_PRODUCTION_WITH_LEAD_TIME.value]
            facts = []
            for fid_, iid_, lt_, novel_, aid_ in [
                (fac.id, item_a.id, lt_a, is_a_novel, "A1"),
                (fac.id, item_b2.id, lt_b, is_b_novel, "A2"),
            ]:
                facts.append(CanonicalFactGold(
                    fact_id=f"F{aid_[1]}",
                    predicate=Predicate.PRODUCES,
                    subject_canonical_id=fid_,
                    object_canonical_id=iid_,
                    relationship_attributes={"lead_time_days": lt_},
                    source_assertion_ids=[aid_],
                    is_novel=novel_,
                ))
                if novel_:
                    novel_fact_ids.append(f"{doc_id}:F{aid_[1]}")
                else:
                    corroboration_ids.append(f"{doc_id}:F{aid_[1]}")
            bundles.append(bundle_from_parts(
                document_id=doc_id,
                mentions=[
                    EntityMention(
                        mention_id="M1",
                        entity_type=MentionEntityType.FACILITY,
                        surface_form=fac.name,
                        evidence_spans=[span(text, fac.name, occurrence_index=0)],
                    ),
                    EntityMention(
                        mention_id="M2",
                        entity_type=MentionEntityType.ITEM,
                        surface_form=item_a.name,
                        evidence_spans=[span(text, item_a.name, occurrence_index=0)],
                    ),
                    EntityMention(
                        mention_id="M3",
                        entity_type=MentionEntityType.ITEM,
                        surface_form=item_b2.name,
                        evidence_spans=[span(text, item_b2.name, occurrence_index=0)],
                    ),
                ],
                events=[],
                assertions=[
                    make_assertion(
                        assertion_id="A1",
                        document_id=doc_id,
                        subject=mention_ref(MentionEntityType.FACILITY, "M1"),
                        predicate=Predicate.PRODUCES,
                        obj=mention_ref(MentionEntityType.ITEM, "M2"),
                        polarity=Polarity.POSITIVE,
                        modality=Modality.ASSERTED,
                        temporal_scope=TemporalScope.CURRENT_AT_PUBLICATION,
                        relationship_attributes={"lead_time_days": lt_a, "lead_time_status": "stated"},
                        evidence_spans=[span(text, f"{item_a.name} with a {lt_a}-day lead time")],
                    ),
                    make_assertion(
                        assertion_id="A2",
                        document_id=doc_id,
                        subject=mention_ref(MentionEntityType.FACILITY, "M1"),
                        predicate=Predicate.PRODUCES,
                        obj=mention_ref(MentionEntityType.ITEM, "M3"),
                        polarity=Polarity.POSITIVE,
                        modality=Modality.ASSERTED,
                        temporal_scope=TemporalScope.CURRENT_AT_PUBLICATION,
                        relationship_attributes={"lead_time_days": lt_b, "lead_time_status": "stated"},
                        evidence_spans=[span(text, f"{item_b2.name} with a {lt_b}-day lead time.")],
                    ),
                ],
                identities=[
                    identity("M1", MentionEntityType.FACILITY, "match", fac.id),
                    identity("M2", MentionEntityType.ITEM, "match", item_a.id),
                    identity("M3", MentionEntityType.ITEM, "match", item_b2.id),
                ],
                event_identities=[],
                eligibility=[eligibility("A1", a_disp), eligibility("A2", b_disp)],
                canonical_facts=facts,
                scenarios=scenarios[doc_id],
            ))
            documents.append(doc)
            continue

        if recipe == "dev_production_corr_no_lt":
            # Existing PRODUCES; no LT stated → eligible_relationship_corroboration.
            prod_c = base.produces[(doc_num * 5 + 1) % len(base.produces)]
            fac_c = next(f_ for f_ in base.facilities if f_.id == prod_c.facility_id)
            item_c = next(it_ for it_ in base.items if it_.id == prod_c.item_id)
            text = (
                f"Supplier profile update: {fac_c.name} continues its established "
                f"production of {item_c.name}. "
                f"Lead time data is not included in this release."
            )
            doc = Document(
                document_id=doc_id,
                document_type=DocumentType.SUPPLIER_ANNOUNCEMENT,
                title=f"Production confirmation — {item_c.name}",
                publication_date=pub,
                source_name="Generated Supplier Desk",
                text=text,
            )
            scenarios[doc_id] = [S.S14_CORROBORATED_PRODUCTION.value, S.S20_PRODUCTION_WITHOUT_LEAD_TIME.value]
            bundles.append(bundle_from_parts(
                document_id=doc_id,
                mentions=[
                    EntityMention(
                        mention_id="M1",
                        entity_type=MentionEntityType.FACILITY,
                        surface_form=fac_c.name,
                        evidence_spans=[span(text, fac_c.name)],
                    ),
                    EntityMention(
                        mention_id="M2",
                        entity_type=MentionEntityType.ITEM,
                        surface_form=item_c.name,
                        evidence_spans=[span(text, item_c.name, occurrence_index=0)],
                    ),
                ],
                events=[],
                assertions=[make_assertion(
                    assertion_id="A1",
                    document_id=doc_id,
                    subject=mention_ref(MentionEntityType.FACILITY, "M1"),
                    predicate=Predicate.PRODUCES,
                    obj=mention_ref(MentionEntityType.ITEM, "M2"),
                    polarity=Polarity.POSITIVE,
                    modality=Modality.ASSERTED,
                    temporal_scope=TemporalScope.CURRENT_AT_PUBLICATION,
                    relationship_attributes={"lead_time_status": "missing"},
                    evidence_spans=[span(text, f"{fac_c.name} continues its established production of {item_c.name}.")],
                )],
                identities=[
                    identity("M1", MentionEntityType.FACILITY, "match", fac_c.id),
                    identity("M2", MentionEntityType.ITEM, "match", item_c.id),
                ],
                event_identities=[],
                eligibility=[eligibility("A1", "eligible_relationship_corroboration")],
                canonical_facts=[CanonicalFactGold(
                    fact_id="F1",
                    predicate=Predicate.PRODUCES,
                    subject_canonical_id=fac_c.id,
                    object_canonical_id=item_c.id,
                    relationship_attributes={},
                    source_assertion_ids=["A1"],
                    is_novel=False,
                )],
                scenarios=scenarios[doc_id],
            ))
            corroboration_ids.append(f"{doc_id}:F1")
            documents.append(doc)
            continue

        if recipe == "dev_production_novel_no_lt":
            # Novel PRODUCES, no LT → missing_required_attribute; NOT added to final.
            fac_nn = base.facilities[(doc_num * 7) % len(base.facilities)]
            item_nn = base.items[(doc_num * 7 + 4) % len(base.items)]
            # Ensure the pair is novel
            for shift in range(len(base.items)):
                if (fac_nn.id, item_nn.id) not in base_produces_set:
                    break
                item_nn = base.items[(doc_num * 7 + 4 + shift + 1) % len(base.items)]
            text = (
                f"{fac_nn.name} has recently begun manufacturing {item_nn.name}. "
                f"Lead time details are pending supplier questionnaire responses."
            )
            doc = Document(
                document_id=doc_id,
                document_type=DocumentType.SUPPLIER_ANNOUNCEMENT,
                title=f"New production, LT pending — {item_nn.name}",
                publication_date=pub,
                source_name="Generated Supplier Desk",
                text=text,
            )
            scenarios[doc_id] = [S.S13_NEW_CONFIRMED_PRODUCTION.value, S.S20_PRODUCTION_WITHOUT_LEAD_TIME.value]
            bundles.append(bundle_from_parts(
                document_id=doc_id,
                mentions=[
                    EntityMention(
                        mention_id="M1",
                        entity_type=MentionEntityType.FACILITY,
                        surface_form=fac_nn.name,
                        evidence_spans=[span(text, fac_nn.name)],
                    ),
                    EntityMention(
                        mention_id="M2",
                        entity_type=MentionEntityType.ITEM,
                        surface_form=item_nn.name,
                        evidence_spans=[span(text, item_nn.name, occurrence_index=0)],
                    ),
                ],
                events=[],
                assertions=[make_assertion(
                    assertion_id="A1",
                    document_id=doc_id,
                    subject=mention_ref(MentionEntityType.FACILITY, "M1"),
                    predicate=Predicate.PRODUCES,
                    obj=mention_ref(MentionEntityType.ITEM, "M2"),
                    polarity=Polarity.POSITIVE,
                    modality=Modality.ASSERTED,
                    temporal_scope=TemporalScope.CURRENT_AT_PUBLICATION,
                    relationship_attributes={"lead_time_status": "missing"},
                    evidence_spans=[span(text, f"{fac_nn.name} has recently begun manufacturing {item_nn.name}.")],
                )],
                identities=[
                    identity("M1", MentionEntityType.FACILITY, "match", fac_nn.id),
                    identity("M2", MentionEntityType.ITEM, "match", item_nn.id),
                ],
                event_identities=[],
                eligibility=[eligibility("A1", "missing_required_attribute")],
                canonical_facts=[],
                scenarios=scenarios[doc_id],
            ))
            documents.append(doc)
            continue

        if recipe == "dev_production_planned":
            text = (
                f"{sup.name} has announced plans for {fac.name} to begin manufacturing "
                f"{item.name} in Q4 2026, subject to final tooling approval. "
                f"Production has not yet started at the {fac.city} site."
            )
            doc = Document(
                document_id=doc_id,
                document_type=DocumentType.SUPPLIER_ANNOUNCEMENT,
                title=f"Planned production — {item.name}",
                publication_date=pub,
                source_name="Generated Supplier Desk",
                text=text,
            )
            scenarios[doc_id] = [S.S17_PLANNED_FUTURE_PRODUCTION.value]
            bundles.append(bundle_from_parts(
                document_id=doc_id,
                mentions=[
                    EntityMention(
                        mention_id="M1",
                        entity_type=MentionEntityType.FACILITY,
                        surface_form=fac.name,
                        evidence_spans=[span(text, fac.name, occurrence_index=0)],
                    ),
                    EntityMention(
                        mention_id="M2",
                        entity_type=MentionEntityType.ITEM,
                        surface_form=item.name,
                        evidence_spans=[span(text, item.name, occurrence_index=0)],
                    ),
                ],
                events=[],
                assertions=[make_assertion(
                    assertion_id="A1",
                    document_id=doc_id,
                    subject=mention_ref(MentionEntityType.FACILITY, "M1"),
                    predicate=Predicate.PRODUCES,
                    obj=mention_ref(MentionEntityType.ITEM, "M2"),
                    polarity=Polarity.POSITIVE,
                    modality=Modality.PLANNED,
                    temporal_scope=TemporalScope.FUTURE,
                    evidence_spans=[span(text, f"plans for {fac.name} to begin manufacturing {item.name} in Q4 2026, subject to final tooling approval.")],
                )],
                identities=[
                    identity("M1", MentionEntityType.FACILITY, "match", fac.id),
                    identity("M2", MentionEntityType.ITEM, "match", item.id),
                ],
                event_identities=[],
                eligibility=[eligibility("A1", "planned_or_conditional")],
                canonical_facts=[],
                scenarios=scenarios[doc_id],
            ))
            documents.append(doc)
            continue

        if recipe == "dev_production_cessation":
            # Production cessation: historical positive (ceased_as_of) + current negative.
            prod_cess = base.produces[(doc_num * 3 + 2) % len(base.produces)]
            fac_cess = next(f_ for f_ in base.facilities if f_.id == prod_cess.facility_id)
            item_cess = next(it_ for it_ in base.items if it_.id == prod_cess.item_id)
            ceased_date = pub - timedelta(days=14)
            text = (
                f"{fac_cess.name} had been producing {item_cess.name} through {ceased_date.isoformat()}, "
                f"after which the production line was decommissioned. "
                f"As of {pub.isoformat()}, the facility no longer manufactures {item_cess.name}."
            )
            doc = Document(
                document_id=doc_id,
                document_type=DocumentType.SUPPLIER_ANNOUNCEMENT,
                title=f"Production ceased — {item_cess.name}",
                publication_date=pub,
                source_name="Generated Supplier Desk",
                text=text,
            )
            scenarios[doc_id] = [S.S16_PRODUCTION_DISCONTINUED.value]
            bundles.append(bundle_from_parts(
                document_id=doc_id,
                mentions=[
                    EntityMention(
                        mention_id="M1",
                        entity_type=MentionEntityType.FACILITY,
                        surface_form=fac_cess.name,
                        evidence_spans=[span(text, fac_cess.name, occurrence_index=0)],
                    ),
                    EntityMention(
                        mention_id="M2",
                        entity_type=MentionEntityType.ITEM,
                        surface_form=item_cess.name,
                        evidence_spans=[span(text, item_cess.name, occurrence_index=0)],
                    ),
                ],
                events=[],
                assertions=[
                    make_assertion(
                        assertion_id="A1",
                        document_id=doc_id,
                        subject=mention_ref(MentionEntityType.FACILITY, "M1"),
                        predicate=Predicate.PRODUCES,
                        obj=mention_ref(MentionEntityType.ITEM, "M2"),
                        polarity=Polarity.POSITIVE,
                        modality=Modality.ASSERTED,
                        temporal_scope=TemporalScope.HISTORICAL,
                        relationship_attributes={"ceased_as_of": ceased_date.isoformat(), "lead_time_status": "missing"},
                        evidence_spans=[span(text, f"{fac_cess.name} had been producing {item_cess.name} through {ceased_date.isoformat()}")],
                    ),
                    make_assertion(
                        assertion_id="A2",
                        document_id=doc_id,
                        subject=mention_ref(MentionEntityType.FACILITY, "M1"),
                        predicate=Predicate.PRODUCES,
                        obj=mention_ref(MentionEntityType.ITEM, "M2"),
                        polarity=Polarity.NEGATIVE,
                        modality=Modality.ASSERTED,
                        temporal_scope=TemporalScope.CURRENT_AT_PUBLICATION,
                        evidence_spans=[span(text, f"As of {pub.isoformat()}, the facility no longer manufactures {item_cess.name}.")],
                    ),
                ],
                identities=[
                    identity("M1", MentionEntityType.FACILITY, "match", fac_cess.id),
                    identity("M2", MentionEntityType.ITEM, "match", item_cess.id),
                ],
                event_identities=[],
                eligibility=[
                    eligibility("A1", "historical_not_current"),
                    eligibility("A2", "negative_assertion"),
                ],
                canonical_facts=[],
                scenarios=scenarios[doc_id],
            ))
            documents.append(doc)
            continue

        if recipe == "dev_ownership_conflict":
            other_sup = next(s for s in base.suppliers if s.id != fac.supplier_id)
            text = (
                f"An online supplier registry lists {other_sup.name} as the operator of "
                f"{fac.name}. This attribution conflicts with purchase order records "
                f"that reference a different entity."
            )
            doc = Document(
                document_id=doc_id,
                document_type=DocumentType.SUPPLIER_ANNOUNCEMENT,
                title=f"Ownership conflict — {fac.city}",
                publication_date=pub,
                source_name="Generated Directory Feed",
                text=text,
            )
            scenarios[doc_id] = [S.S35_OWNERSHIP_CONTRADICTION.value]
            bundles.append(bundle_from_parts(
                document_id=doc_id,
                mentions=[
                    EntityMention(
                        mention_id="M1",
                        entity_type=MentionEntityType.SUPPLIER,
                        surface_form=other_sup.name,
                        evidence_spans=[span(text, other_sup.name)],
                    ),
                    EntityMention(
                        mention_id="M2",
                        entity_type=MentionEntityType.FACILITY,
                        surface_form=fac.name,
                        evidence_spans=[span(text, fac.name)],
                    ),
                ],
                events=[],
                assertions=[make_assertion(
                    assertion_id="A1",
                    document_id=doc_id,
                    subject=mention_ref(MentionEntityType.SUPPLIER, "M1"),
                    predicate=Predicate.OPERATES,
                    obj=mention_ref(MentionEntityType.FACILITY, "M2"),
                    polarity=Polarity.POSITIVE,
                    modality=Modality.ASSERTED,
                    temporal_scope=TemporalScope.CURRENT_AT_PUBLICATION,
                    evidence_spans=[span(text, f"{other_sup.name} as the operator of {fac.name}.")],
                )],
                identities=[
                    identity("M1", MentionEntityType.SUPPLIER, "match", other_sup.id),
                    identity("M2", MentionEntityType.FACILITY, "match", fac.id),
                ],
                event_identities=[],
                eligibility=[eligibility("A1", "conflicting_with_authoritative_source")],
                canonical_facts=[],
                scenarios=scenarios[doc_id],
            ))
            documents.append(doc)
            continue

        if recipe == "dev_ownership_ok":
            # Corroborate OPERATES + novel/existing PRODUCES → 2 assertions.
            lt_ok = 12 + doc_num % 8
            is_prod_novel = (fac.id, item.id) not in base_produces_set
            final_set_ok = {(p.facility_id, p.item_id) for p in final.produces}
            if is_prod_novel and (fac.id, item.id) not in final_set_ok:
                final = add_produces(final, facility_id=fac.id, item_id=item.id, lead_time_days=lt_ok)
            text = (
                f"{sup.name} has confirmed that it operates {fac.name} in {fac.city}. "
                f"The facility manufactures {item.name} with a {lt_ok}-day lead time."
            )
            doc = Document(
                document_id=doc_id,
                document_type=DocumentType.SUPPLIER_ANNOUNCEMENT,
                title=f"Ownership and production — {fac.city}",
                publication_date=pub,
                source_name="Generated Directory Feed",
                text=text,
            )
            prod_disp = "eligible_novel_fact" if is_prod_novel else "eligible_attribute_corroboration"
            scenarios[doc_id] = [S.S36_OWNERSHIP_CORROBORATION.value]
            facts = [CanonicalFactGold(
                fact_id="F1",
                predicate=Predicate.PRODUCES,
                subject_canonical_id=fac.id,
                object_canonical_id=item.id,
                relationship_attributes={"lead_time_days": lt_ok},
                source_assertion_ids=["A2"],
                is_novel=is_prod_novel,
            )]
            if is_prod_novel:
                novel_fact_ids.append(f"{doc_id}:F1")
            else:
                corroboration_ids.append(f"{doc_id}:F1")
            bundles.append(bundle_from_parts(
                document_id=doc_id,
                mentions=[
                    EntityMention(
                        mention_id="M1",
                        entity_type=MentionEntityType.SUPPLIER,
                        surface_form=sup.name,
                        evidence_spans=[span(text, sup.name, occurrence_index=0)],
                    ),
                    EntityMention(
                        mention_id="M2",
                        entity_type=MentionEntityType.FACILITY,
                        surface_form=fac.name,
                        evidence_spans=[span(text, fac.name, occurrence_index=0)],
                    ),
                    EntityMention(
                        mention_id="M3",
                        entity_type=MentionEntityType.ITEM,
                        surface_form=item.name,
                        evidence_spans=[span(text, item.name, occurrence_index=0)],
                    ),
                ],
                events=[],
                assertions=[
                    make_assertion(
                        assertion_id="A1",
                        document_id=doc_id,
                        subject=mention_ref(MentionEntityType.SUPPLIER, "M1"),
                        predicate=Predicate.OPERATES,
                        obj=mention_ref(MentionEntityType.FACILITY, "M2"),
                        polarity=Polarity.POSITIVE,
                        modality=Modality.ASSERTED,
                        temporal_scope=TemporalScope.CURRENT_AT_PUBLICATION,
                        evidence_spans=[span(text, f"{sup.name} has confirmed that it operates {fac.name} in {fac.city}.")],
                    ),
                    make_assertion(
                        assertion_id="A2",
                        document_id=doc_id,
                        subject=mention_ref(MentionEntityType.FACILITY, "M2"),
                        predicate=Predicate.PRODUCES,
                        obj=mention_ref(MentionEntityType.ITEM, "M3"),
                        polarity=Polarity.POSITIVE,
                        modality=Modality.ASSERTED,
                        temporal_scope=TemporalScope.CURRENT_AT_PUBLICATION,
                        relationship_attributes={"lead_time_days": lt_ok, "lead_time_status": "stated"},
                        evidence_spans=[span(text, f"The facility manufactures {item.name} with a {lt_ok}-day lead time.")],
                    ),
                ],
                identities=[
                    identity("M1", MentionEntityType.SUPPLIER, "match", sup.id),
                    identity("M2", MentionEntityType.FACILITY, "match", fac.id),
                    identity("M3", MentionEntityType.ITEM, "match", item.id),
                ],
                event_identities=[],
                eligibility=[
                    eligibility("A1", "eligible_relationship_corroboration"),
                    eligibility("A2", prod_disp),
                ],
                canonical_facts=facts,
                scenarios=scenarios[doc_id],
            ))
            documents.append(doc)
            continue

        if recipe == "dev_ambiguous_item":
            # Ambiguous alias — do not say "ambiguous in catalog".
            cand = [base.items[0].id, base.items[1].id]
            text = (
                f"{fac.name} produces Precision Sensor units for downstream assembly. "
                f"Multiple internal part designations share the Precision Sensor description."
            )
            doc = Document(
                document_id=doc_id,
                document_type=DocumentType.SUPPLIER_ANNOUNCEMENT,
                title="Ambiguous item alias — Precision Sensor",
                publication_date=pub,
                source_name="Generated Supplier Desk",
                text=text,
            )
            scenarios[doc_id] = [S.S31_AMBIGUOUS_ITEM_ALIAS.value]
            bundles.append(bundle_from_parts(
                document_id=doc_id,
                mentions=[
                    EntityMention(
                        mention_id="M1",
                        entity_type=MentionEntityType.FACILITY,
                        surface_form=fac.name,
                        evidence_spans=[span(text, fac.name)],
                    ),
                    EntityMention(
                        mention_id="M2",
                        entity_type=MentionEntityType.ITEM,
                        surface_form="Precision Sensor",
                        evidence_spans=[span(text, "Precision Sensor", occurrence_index=0)],
                    ),
                ],
                events=[],
                assertions=[make_assertion(
                    assertion_id="A1",
                    document_id=doc_id,
                    subject=mention_ref(MentionEntityType.FACILITY, "M1"),
                    predicate=Predicate.PRODUCES,
                    obj=mention_ref(MentionEntityType.ITEM, "M2"),
                    polarity=Polarity.POSITIVE,
                    modality=Modality.ASSERTED,
                    temporal_scope=TemporalScope.CURRENT_AT_PUBLICATION,
                    relationship_attributes={"lead_time_status": "missing"},
                    evidence_spans=[span(text, f"{fac.name} produces Precision Sensor units for downstream assembly.")],
                )],
                identities=[
                    identity("M1", MentionEntityType.FACILITY, "match", fac.id),
                    identity("M2", MentionEntityType.ITEM, "ambiguous", candidates=cand),
                ],
                event_identities=[],
                eligibility=[eligibility("A1", "ambiguous_entity")],
                canonical_facts=[],
                scenarios=scenarios[doc_id],
            ))
            documents.append(doc)
            continue

        if recipe == "dev_unknown_item":
            # Unknown item — do not say "unknown in catalog".
            unknown_item = f"SpectraLink Coupler Rev{doc_num}"
            text = (
                f"{fac.name} has been shipping units described as {unknown_item}. "
                f"The nature and application of this component are not currently on file."
            )
            doc = Document(
                document_id=doc_id,
                document_type=DocumentType.SUPPLIER_ANNOUNCEMENT,
                title="Unrecognised item",
                publication_date=pub,
                source_name="Generated Supplier Desk",
                text=text,
            )
            scenarios[doc_id] = [S.S30_UNKNOWN_ITEM.value]
            bundles.append(bundle_from_parts(
                document_id=doc_id,
                mentions=[
                    EntityMention(
                        mention_id="M1",
                        entity_type=MentionEntityType.FACILITY,
                        surface_form=fac.name,
                        evidence_spans=[span(text, fac.name)],
                    ),
                    EntityMention(
                        mention_id="M2",
                        entity_type=MentionEntityType.ITEM,
                        surface_form=unknown_item,
                        evidence_spans=[span(text, unknown_item)],
                    ),
                ],
                events=[],
                assertions=[make_assertion(
                    assertion_id="A1",
                    document_id=doc_id,
                    subject=mention_ref(MentionEntityType.FACILITY, "M1"),
                    predicate=Predicate.PRODUCES,
                    obj=mention_ref(MentionEntityType.ITEM, "M2"),
                    polarity=Polarity.POSITIVE,
                    modality=Modality.ASSERTED,
                    temporal_scope=TemporalScope.CURRENT_AT_PUBLICATION,
                    relationship_attributes={"lead_time_status": "missing"},
                    evidence_spans=[span(text, f"{fac.name} has been shipping units described as {unknown_item}.")],
                )],
                identities=[
                    identity("M1", MentionEntityType.FACILITY, "match", fac.id),
                    identity("M2", MentionEntityType.ITEM, "no_match"),
                ],
                event_identities=[],
                eligibility=[eligibility("A1", "unresolved_entity")],
                canonical_facts=[],
                scenarios=scenarios[doc_id],
            ))
            documents.append(doc)
            continue

        if recipe == "dev_multi_event":
            # Two separate incidents in one document → 2 event assertions.
            inc_id1 = planned_canonical_incident_id(doc_id, "EV1")
            inc_id2 = planned_canonical_incident_id(doc_id, "EV2")
            text = (
                f"Two incidents were recorded on {pub.isoformat()}. "
                f"First, a fire broke out at {fac.name}, suspending all output. "
                f"Second, flooding struck {fac_b.name}, with impacts still being assessed."
            )
            doc = Document(
                document_id=doc_id,
                document_type=DocumentType.RISK_BULLETIN,
                title=f"Dual incident report — {pub.isoformat()}",
                publication_date=pub,
                source_name="Generated Risk Wire",
                text=text,
            )
            final = add_incident(
                final,
                incident_id=inc_id1,
                incident_type=IncidentType.OUTAGE,
                start_date=pub,
                status=IncidentStatus.OPEN,
                facility_ids=[fac.id],
            )
            final = add_incident(
                final,
                incident_id=inc_id2,
                incident_type=IncidentType.NATURAL_DISASTER,
                start_date=pub,
                status=IncidentStatus.OPEN,
                facility_ids=[fac_b.id],
            )
            scenarios[doc_id] = [S.S03_MULTIPLE_INCIDENTS.value, S.S02_INCIDENT_MULTI_FACILITY.value]
            bundles.append(bundle_from_parts(
                document_id=doc_id,
                mentions=[
                    EntityMention(
                        mention_id="M1",
                        entity_type=MentionEntityType.FACILITY,
                        surface_form=fac.name,
                        evidence_spans=[span(text, fac.name)],
                    ),
                    EntityMention(
                        mention_id="M2",
                        entity_type=MentionEntityType.FACILITY,
                        surface_form=fac_b.name,
                        evidence_spans=[span(text, fac_b.name)],
                    ),
                ],
                events=[
                    ExtractedIncident(
                        local_event_id="EV1",
                        event_type="outage",
                        event_description=f"Fire at {fac.name}",
                        occurrence_date=pub,
                        reported_status="open",
                        evidence=[span(text, f"a fire broke out at {fac.name}, suspending all output.")],
                    ),
                    ExtractedIncident(
                        local_event_id="EV2",
                        event_type="natural_disaster",
                        event_description=f"Flooding at {fac_b.name}",
                        occurrence_date=pub,
                        reported_status="open",
                        evidence=[span(text, f"flooding struck {fac_b.name}, with impacts still being assessed.")],
                    ),
                ],
                assertions=[
                    make_assertion(
                        assertion_id="A1",
                        document_id=doc_id,
                        subject=event_ref("EV1"),
                        predicate=Predicate.AFFECTS,
                        obj=mention_ref(MentionEntityType.FACILITY, "M1"),
                        polarity=Polarity.POSITIVE,
                        modality=Modality.ASSERTED,
                        temporal_scope=TemporalScope.HISTORICAL,
                        evidence_spans=[span(text, f"a fire broke out at {fac.name}, suspending all output.")],
                    ),
                    make_assertion(
                        assertion_id="A2",
                        document_id=doc_id,
                        subject=event_ref("EV2"),
                        predicate=Predicate.AFFECTS,
                        obj=mention_ref(MentionEntityType.FACILITY, "M2"),
                        polarity=Polarity.POSITIVE,
                        modality=Modality.ASSERTED,
                        temporal_scope=TemporalScope.HISTORICAL,
                        evidence_spans=[span(text, f"flooding struck {fac_b.name}, with impacts still being assessed.")],
                    ),
                ],
                identities=[
                    identity("M1", MentionEntityType.FACILITY, "match", fac.id),
                    identity("M2", MentionEntityType.FACILITY, "match", fac_b.id),
                ],
                event_identities=[
                    event_identity(doc_id, "EV1"),
                    event_identity(doc_id, "EV2"),
                ],
                eligibility=[
                    eligibility("A1", "eligible_novel_fact"),
                    eligibility("A2", "eligible_novel_fact"),
                ],
                canonical_facts=[
                    CanonicalFactGold(
                        fact_id="F1",
                        predicate=Predicate.AFFECTS,
                        subject_canonical_id=inc_id1,
                        object_canonical_id=fac.id,
                        incident_attributes={"type": "outage", "start_date": pub.isoformat(), "status": "open"},
                        source_assertion_ids=["A1"],
                        is_novel=True,
                    ),
                    CanonicalFactGold(
                        fact_id="F2",
                        predicate=Predicate.AFFECTS,
                        subject_canonical_id=inc_id2,
                        object_canonical_id=fac_b.id,
                        incident_attributes={"type": "natural_disaster", "start_date": pub.isoformat(), "status": "open"},
                        source_assertion_ids=["A2"],
                        is_novel=True,
                    ),
                ],
                scenarios=scenarios[doc_id],
            ))
            novel_fact_ids.extend([f"{doc_id}:F1", f"{doc_id}:F2"])
            documents.append(doc)
            continue

        if recipe == "dev_reported_stance":
            # Two PRODUCES claims attributed to supplier via reported stance.
            lt_r1 = 9 + doc_num % 6
            lt_r2 = 14 + doc_num % 7
            is_r1_novel = (fac.id, item.id) not in base_produces_set
            is_r2_novel = (fac.id, item_b.id) not in base_produces_set
            final_set_r = {(p.facility_id, p.item_id) for p in final.produces}
            if is_r1_novel and (fac.id, item.id) not in final_set_r:
                final = add_produces(final, facility_id=fac.id, item_id=item.id, lead_time_days=lt_r1)
            if is_r2_novel and (fac.id, item_b.id) not in final_set_r:
                final = add_produces(final, facility_id=fac.id, item_id=item_b.id, lead_time_days=lt_r2)
            text = (
                f"According to {sup.name}'s quarterly briefing, {fac.name} produces "
                f"{item.name} with a standard lead time of {lt_r1} days. "
                f"{sup.name} further states that {fac.name} also manufactures {item_b.name} "
                f"with a {lt_r2}-day lead time."
            )
            doc = Document(
                document_id=doc_id,
                document_type=DocumentType.SUPPLIER_ANNOUNCEMENT,
                title=f"Supplier briefing — reported production",
                publication_date=pub,
                source_name="Generated Supplier Desk",
                text=text,
            )
            r1_disp = "eligible_novel_fact" if is_r1_novel else "eligible_attribute_corroboration"
            r2_disp = "eligible_novel_fact" if is_r2_novel else "eligible_attribute_corroboration"
            scenarios[doc_id] = [S.S14_CORROBORATED_PRODUCTION.value]
            facts_r = []
            for fid_, iid_, lt_, novel_, aid_ in [
                (fac.id, item.id, lt_r1, is_r1_novel, "A1"),
                (fac.id, item_b.id, lt_r2, is_r2_novel, "A2"),
            ]:
                facts_r.append(CanonicalFactGold(
                    fact_id=f"F{aid_[1]}",
                    predicate=Predicate.PRODUCES,
                    subject_canonical_id=fid_,
                    object_canonical_id=iid_,
                    relationship_attributes={"lead_time_days": lt_},
                    source_assertion_ids=[aid_],
                    is_novel=novel_,
                ))
                if novel_:
                    novel_fact_ids.append(f"{doc_id}:F{aid_[1]}")
                else:
                    corroboration_ids.append(f"{doc_id}:F{aid_[1]}")
            stance_ev = [span(text, f"According to {sup.name}'s quarterly briefing")]
            bundles.append(bundle_from_parts(
                document_id=doc_id,
                mentions=[
                    EntityMention(
                        mention_id="M1",
                        entity_type=MentionEntityType.FACILITY,
                        surface_form=fac.name,
                        evidence_spans=[span(text, fac.name, occurrence_index=0)],
                    ),
                    EntityMention(
                        mention_id="M2",
                        entity_type=MentionEntityType.ITEM,
                        surface_form=item.name,
                        evidence_spans=[span(text, item.name, occurrence_index=0)],
                    ),
                    EntityMention(
                        mention_id="M3",
                        entity_type=MentionEntityType.ITEM,
                        surface_form=item_b.name,
                        evidence_spans=[span(text, item_b.name, occurrence_index=0)],
                    ),
                ],
                events=[],
                assertions=[
                    make_assertion(
                        assertion_id="A1",
                        document_id=doc_id,
                        subject=mention_ref(MentionEntityType.FACILITY, "M1"),
                        predicate=Predicate.PRODUCES,
                        obj=mention_ref(MentionEntityType.ITEM, "M2"),
                        polarity=Polarity.POSITIVE,
                        modality=Modality.ASSERTED,
                        temporal_scope=TemporalScope.CURRENT_AT_PUBLICATION,
                        relationship_attributes={"lead_time_days": lt_r1, "lead_time_status": "stated"},
                        source_stance="reported",
                        attributed_to=sup.id,
                        stance_evidence_spans=stance_ev,
                        evidence_spans=[span(text, f"{fac.name} produces {item.name} with a standard lead time of {lt_r1} days.")],
                    ),
                    make_assertion(
                        assertion_id="A2",
                        document_id=doc_id,
                        subject=mention_ref(MentionEntityType.FACILITY, "M1"),
                        predicate=Predicate.PRODUCES,
                        obj=mention_ref(MentionEntityType.ITEM, "M3"),
                        polarity=Polarity.POSITIVE,
                        modality=Modality.ASSERTED,
                        temporal_scope=TemporalScope.CURRENT_AT_PUBLICATION,
                        relationship_attributes={"lead_time_days": lt_r2, "lead_time_status": "stated"},
                        source_stance="reported",
                        attributed_to=sup.id,
                        stance_evidence_spans=stance_ev,
                        evidence_spans=[span(text, f"{fac.name} also manufactures {item_b.name} with a {lt_r2}-day lead time.")],
                    ),
                ],
                identities=[
                    identity("M1", MentionEntityType.FACILITY, "match", fac.id),
                    identity("M2", MentionEntityType.ITEM, "match", item.id),
                    identity("M3", MentionEntityType.ITEM, "match", item_b.id),
                ],
                event_identities=[],
                eligibility=[eligibility("A1", r1_disp), eligibility("A2", r2_disp)],
                canonical_facts=facts_r,
                scenarios=scenarios[doc_id],
            ))
            documents.append(doc)
            continue

        if recipe == "dev_rejected_stance":
            # Explicit rejection of OPERATES claim → source_stance=rejected.
            other_sup_rej = next(s for s in base.suppliers if s.id != fac.supplier_id)
            text = (
                f"A submitted profile attributed {fac.name} to {other_sup_rej.name}. "
                f"Following verification, this attribution was found to be incorrect "
                f"and has been set aside."
            )
            doc = Document(
                document_id=doc_id,
                document_type=DocumentType.SUPPLIER_ANNOUNCEMENT,
                title=f"Rejected ownership attribution — {fac.city}",
                publication_date=pub,
                source_name="Generated Directory Feed",
                text=text,
            )
            scenarios[doc_id] = [S.S35_OWNERSHIP_CONTRADICTION.value]
            bundles.append(bundle_from_parts(
                document_id=doc_id,
                mentions=[
                    EntityMention(
                        mention_id="M1",
                        entity_type=MentionEntityType.SUPPLIER,
                        surface_form=other_sup_rej.name,
                        evidence_spans=[span(text, other_sup_rej.name)],
                    ),
                    EntityMention(
                        mention_id="M2",
                        entity_type=MentionEntityType.FACILITY,
                        surface_form=fac.name,
                        evidence_spans=[span(text, fac.name)],
                    ),
                ],
                events=[],
                assertions=[make_assertion(
                    assertion_id="A1",
                    document_id=doc_id,
                    subject=mention_ref(MentionEntityType.SUPPLIER, "M1"),
                    predicate=Predicate.OPERATES,
                    obj=mention_ref(MentionEntityType.FACILITY, "M2"),
                    polarity=Polarity.POSITIVE,
                    modality=Modality.ASSERTED,
                    temporal_scope=TemporalScope.CURRENT_AT_PUBLICATION,
                    source_stance="rejected",
                    attributed_to=other_sup_rej.id,
                    stance_evidence_spans=[span(text, "this attribution was found to be incorrect and has been set aside.")],
                    evidence_spans=[span(text, f"attributed {fac.name} to {other_sup_rej.name}.")],
                )],
                identities=[
                    identity("M1", MentionEntityType.SUPPLIER, "match", other_sup_rej.id),
                    identity("M2", MentionEntityType.FACILITY, "match", fac.id),
                ],
                event_identities=[],
                eligibility=[eligibility("A1", "rejected_or_unendorsed")],
                canonical_facts=[],
                scenarios=scenarios[doc_id],
            ))
            documents.append(doc)
            continue

        if recipe == "dev_possible_only_prod":
            # "may" with no if-condition → POSSIBLE → possible_only.
            text = (
                f"{fac.name} may begin producing {item.name} as part of a capacity review. "
                f"No formal production commitment has been made as of {pub.isoformat()}."
            )
            doc = Document(
                document_id=doc_id,
                document_type=DocumentType.SUPPLIER_ANNOUNCEMENT,
                title=f"Possible production — {item.name}",
                publication_date=pub,
                source_name="Generated Supplier Desk",
                text=text,
            )
            scenarios[doc_id] = [S.S18_CONDITIONAL_PRODUCTION.value]
            bundles.append(bundle_from_parts(
                document_id=doc_id,
                mentions=[
                    EntityMention(
                        mention_id="M1",
                        entity_type=MentionEntityType.FACILITY,
                        surface_form=fac.name,
                        evidence_spans=[span(text, fac.name, occurrence_index=0)],
                    ),
                    EntityMention(
                        mention_id="M2",
                        entity_type=MentionEntityType.ITEM,
                        surface_form=item.name,
                        evidence_spans=[span(text, item.name, occurrence_index=0)],
                    ),
                ],
                events=[],
                assertions=[make_assertion(
                    assertion_id="A1",
                    document_id=doc_id,
                    subject=mention_ref(MentionEntityType.FACILITY, "M1"),
                    predicate=Predicate.PRODUCES,
                    obj=mention_ref(MentionEntityType.ITEM, "M2"),
                    polarity=Polarity.POSITIVE,
                    modality=Modality.POSSIBLE,
                    temporal_scope=TemporalScope.FUTURE,
                    evidence_spans=[span(text, f"{fac.name} may begin producing {item.name} as part of a capacity review.")],
                )],
                identities=[
                    identity("M1", MentionEntityType.FACILITY, "match", fac.id),
                    identity("M2", MentionEntityType.ITEM, "match", item.id),
                ],
                event_identities=[],
                eligibility=[eligibility("A1", "possible_only")],
                canonical_facts=[],
                scenarios=scenarios[doc_id],
            ))
            documents.append(doc)
            continue

        if recipe == "dev_pronoun_coref":
            # Pronoun coref: "It" in sentence 2 refers to facility in sentence 1.
            inc_id = planned_canonical_incident_id(doc_id, "EV1")
            text = (
                f"{fac.name} declared a force majeure on {pub.isoformat()} due to flooding. "
                f"It has suspended all outbound shipments pending an engineering assessment."
            )
            doc = Document(
                document_id=doc_id,
                document_type=DocumentType.INCIDENT_REPORT,
                title=f"Force majeure — {fac.city}",
                publication_date=pub,
                source_name="Generated Risk Wire",
                text=text,
            )
            final = add_incident(
                final,
                incident_id=inc_id,
                incident_type=IncidentType.NATURAL_DISASTER,
                start_date=pub,
                status=IncidentStatus.OPEN,
                facility_ids=[fac.id],
            )
            scenarios[doc_id] = [S.S33_PRONOUN_INDIRECT_REF.value, S.S34_MULTIPLE_MENTIONS_SAME_ENTITY.value]
            bundles.append(bundle_from_parts(
                document_id=doc_id,
                mentions=[
                    EntityMention(
                        mention_id="M1",
                        entity_type=MentionEntityType.FACILITY,
                        surface_form=fac.name,
                        evidence_spans=[span(text, fac.name, occurrence_index=0)],
                    ),
                    EntityMention(
                        mention_id="M2",
                        entity_type=MentionEntityType.FACILITY,
                        surface_form="It",
                        evidence_spans=[span(text, "It")],
                        contextual_references=["M1"],
                        notes="Pronoun coreferent with M1",
                    ),
                ],
                events=[ExtractedIncident(
                    local_event_id="EV1",
                    event_type="natural_disaster",
                    event_description=f"Force majeure at {fac.name}",
                    occurrence_date=pub,
                    reported_status="open",
                    evidence=[span(text, f"declared a force majeure on {pub.isoformat()} due to flooding.")],
                )],
                assertions=[make_assertion(
                    assertion_id="A1",
                    document_id=doc_id,
                    subject=event_ref("EV1"),
                    predicate=Predicate.AFFECTS,
                    obj=mention_ref(MentionEntityType.FACILITY, "M2"),
                    polarity=Polarity.POSITIVE,
                    modality=Modality.ASSERTED,
                    temporal_scope=TemporalScope.CURRENT_AT_PUBLICATION,
                    evidence_spans=[span(text, "It has suspended all outbound shipments pending an engineering assessment.")],
                )],
                identities=[
                    identity("M1", MentionEntityType.FACILITY, "match", fac.id),
                    identity("M2", MentionEntityType.FACILITY, "match", fac.id),
                ],
                event_identities=[event_identity(doc_id, "EV1")],
                eligibility=[eligibility("A1", "eligible_novel_fact")],
                canonical_facts=[CanonicalFactGold(
                    fact_id="F1",
                    predicate=Predicate.AFFECTS,
                    subject_canonical_id=inc_id,
                    object_canonical_id=fac.id,
                    incident_attributes={"type": "natural_disaster", "start_date": pub.isoformat(), "status": "open"},
                    source_assertion_ids=["A1"],
                    is_novel=True,
                )],
                scenarios=scenarios[doc_id],
            ))
            novel_fact_ids.append(f"{doc_id}:F1")
            documents.append(doc)
            continue

        if recipe == "dev_abbrev_coref":
            # Abbreviated name + cross-sentence coref: OPERATES + PRODUCES; multi-span on A1.
            abbrev = "".join(w[0] for w in sup.name.split() if w[0].isalpha()).upper()
            if len(abbrev) < 2:
                abbrev = sup.name[:4].upper()
            lt_ab = 11 + doc_num % 7
            is_ab_novel = (fac.id, item.id) not in base_produces_set
            final_set_ab = {(p.facility_id, p.item_id) for p in final.produces}
            if is_ab_novel and (fac.id, item.id) not in final_set_ab:
                final = add_produces(final, facility_id=fac.id, item_id=item.id, lead_time_days=lt_ab)
            text = (
                f"{abbrev}, the operator of {fac.name}, confirmed today that the facility "
                f"manufactures {item.name} with a {lt_ab}-day lead time. "
                f"{abbrev} is headquartered in {sup.name.split()[0]} territory."
            )
            doc = Document(
                document_id=doc_id,
                document_type=DocumentType.SUPPLIER_ANNOUNCEMENT,
                title=f"Abbreviated supplier profile — {abbrev}",
                publication_date=pub,
                source_name="Generated Supplier Desk",
                text=text,
            )
            ab_disp = "eligible_novel_fact" if is_ab_novel else "eligible_attribute_corroboration"
            scenarios[doc_id] = [
                S.S23_ABBREVIATED_ORG_NAME.value,
                S.S36_OWNERSHIP_CORROBORATION.value,
                S.S37_MULTI_SPAN_EVIDENCE.value,
            ]
            ab_facts = [CanonicalFactGold(
                fact_id="F1",
                predicate=Predicate.PRODUCES,
                subject_canonical_id=fac.id,
                object_canonical_id=item.id,
                relationship_attributes={"lead_time_days": lt_ab},
                source_assertion_ids=["A2"],
                is_novel=is_ab_novel,
            )]
            if is_ab_novel:
                novel_fact_ids.append(f"{doc_id}:F1")
            else:
                corroboration_ids.append(f"{doc_id}:F1")
            bundles.append(bundle_from_parts(
                document_id=doc_id,
                mentions=[
                    EntityMention(
                        mention_id="M1",
                        entity_type=MentionEntityType.SUPPLIER,
                        surface_form=abbrev,
                        evidence_spans=[span(text, abbrev, occurrence_index=0)],
                    ),
                    EntityMention(
                        mention_id="M2",
                        entity_type=MentionEntityType.FACILITY,
                        surface_form=fac.name,
                        evidence_spans=[span(text, fac.name, occurrence_index=0)],
                        contextual_references=["M1"],
                    ),
                    EntityMention(
                        mention_id="M3",
                        entity_type=MentionEntityType.ITEM,
                        surface_form=item.name,
                        evidence_spans=[span(text, item.name, occurrence_index=0)],
                    ),
                ],
                events=[],
                assertions=[
                    make_assertion(
                        assertion_id="A1",
                        document_id=doc_id,
                        subject=mention_ref(MentionEntityType.SUPPLIER, "M1"),
                        predicate=Predicate.OPERATES,
                        obj=mention_ref(MentionEntityType.FACILITY, "M2"),
                        polarity=Polarity.POSITIVE,
                        modality=Modality.ASSERTED,
                        temporal_scope=TemporalScope.CURRENT_AT_PUBLICATION,
                        evidence_spans=[
                            span(text, f"{abbrev}, the operator of {fac.name}, confirmed today"),
                            span(text, f"{abbrev} is headquartered in {sup.name.split()[0]} territory."),
                        ],
                    ),
                    make_assertion(
                        assertion_id="A2",
                        document_id=doc_id,
                        subject=mention_ref(MentionEntityType.FACILITY, "M2"),
                        predicate=Predicate.PRODUCES,
                        obj=mention_ref(MentionEntityType.ITEM, "M3"),
                        polarity=Polarity.POSITIVE,
                        modality=Modality.ASSERTED,
                        temporal_scope=TemporalScope.CURRENT_AT_PUBLICATION,
                        relationship_attributes={"lead_time_days": lt_ab, "lead_time_status": "stated"},
                        evidence_spans=[span(text, f"the facility manufactures {item.name} with a {lt_ab}-day lead time.")],
                    ),
                ],
                identities=[
                    identity("M1", MentionEntityType.SUPPLIER, "match", sup.id),
                    identity("M2", MentionEntityType.FACILITY, "match", fac.id),
                    identity("M3", MentionEntityType.ITEM, "match", item.id),
                ],
                event_identities=[],
                eligibility=[
                    eligibility("A1", "eligible_relationship_corroboration"),
                    eligibility("A2", ab_disp),
                ],
                canonical_facts=ab_facts,
                scenarios=scenarios[doc_id],
            ))
            documents.append(doc)
            continue

        if recipe == "dev_multi_span":
            # Explicit 2-span evidence for a single AFFECTS assertion.
            inc_id = planned_canonical_incident_id(doc_id, "EV1")
            text = (
                f"Risk Notice — {fac.city}\n\n"
                f"On {pub.isoformat()}, {fac.name} issued a force majeure declaration. "
                f"All production lines were taken offline. "
                f"The {fac.city} plant expects full recovery within 10 to 14 days."
            )
            doc = Document(
                document_id=doc_id,
                document_type=DocumentType.RISK_BULLETIN,
                title=f"Multi-span force majeure — {fac.city}",
                publication_date=pub,
                source_name="Generated Risk Wire",
                text=text,
            )
            final = add_incident(
                final,
                incident_id=inc_id,
                incident_type=IncidentType.OUTAGE,
                start_date=pub,
                status=IncidentStatus.OPEN,
                facility_ids=[fac.id],
            )
            scenarios[doc_id] = [
                S.S01_SINGLE_INCIDENT_ONE_FACILITY.value,
                S.S37_MULTI_SPAN_EVIDENCE.value,
            ]
            bundles.append(bundle_from_parts(
                document_id=doc_id,
                mentions=[EntityMention(
                    mention_id="M1",
                    entity_type=MentionEntityType.FACILITY,
                    surface_form=fac.name,
                    evidence_spans=[span(text, fac.name, occurrence_index=0)],
                )],
                events=[ExtractedIncident(
                    local_event_id="EV1",
                    event_type="outage",
                    event_description=f"Force majeure at {fac.name}",
                    occurrence_date=pub,
                    reported_status="open",
                    evidence=[span(text, f"On {pub.isoformat()}, {fac.name} issued a force majeure declaration.")],
                )],
                assertions=[make_assertion(
                    assertion_id="A1",
                    document_id=doc_id,
                    subject=event_ref("EV1"),
                    predicate=Predicate.AFFECTS,
                    obj=mention_ref(MentionEntityType.FACILITY, "M1"),
                    polarity=Polarity.POSITIVE,
                    modality=Modality.ASSERTED,
                    temporal_scope=TemporalScope.CURRENT_AT_PUBLICATION,
                    evidence_spans=[
                        span(text, f"On {pub.isoformat()}, {fac.name} issued a force majeure declaration."),
                        span(text, "All production lines were taken offline."),
                    ],
                )],
                identities=[identity("M1", MentionEntityType.FACILITY, "match", fac.id)],
                event_identities=[event_identity(doc_id, "EV1")],
                eligibility=[eligibility("A1", "eligible_novel_fact")],
                canonical_facts=[CanonicalFactGold(
                    fact_id="F1",
                    predicate=Predicate.AFFECTS,
                    subject_canonical_id=inc_id,
                    object_canonical_id=fac.id,
                    incident_attributes={"type": "outage", "start_date": pub.isoformat(), "status": "open"},
                    source_assertion_ids=["A1"],
                    is_novel=True,
                )],
                scenarios=scenarios[doc_id],
            ))
            novel_fact_ids.append(f"{doc_id}:F1")
            documents.append(doc)
            continue

        if recipe == "dev_empty":
            text = (
                f"Weekly market summary: freight rates were stable across Pacific lanes. "
                f"No facility disruptions or production changes were recorded. "
                f"Ref: {doc_id}."
            )
            doc = Document(
                document_id=doc_id,
                document_type=DocumentType.RISK_BULLETIN,
                title="Market summary — no in-scope events",
                publication_date=pub,
                source_name="Generated Logistics Feed",
                text=text,
            )
            scenarios[doc_id] = [S.S40_NO_IN_SCOPE_ASSERTIONS.value]
            bundles.append(bundle_from_parts(
                document_id=doc_id, mentions=[], events=[], assertions=[],
                identities=[], event_identities=[], eligibility=[],
                canonical_facts=[], scenarios=scenarios[doc_id],
            ))
            documents.append(doc)
            continue

        # -------------------------------------------------------------------
        # ══════════════  HELD-OUT RECIPES  ══════════════
        # -------------------------------------------------------------------

        if recipe == "ho_newswire_incident":
            # Newswire dateline format; pos + neg AFFECTS; 2-span on A1.
            inc_id = planned_canonical_incident_id(doc_id, "EV1")
            month_day = pub.strftime("%B %-d")
            text = (
                f"{fac.city.upper()}, {month_day} — Production at {fac.name}, "
                f"a facility operated by {sup.name}, was halted on {pub.isoformat()} "
                f"following a reported fire. Recovery timelines remain unclear. "
                f"{fac_b.name} confirmed it was not affected by the same incident."
            )
            doc = Document(
                document_id=doc_id,
                document_type=DocumentType.INCIDENT_REPORT,
                title=f"Fire at {fac.name} — {month_day}",
                publication_date=pub,
                source_name="Generated Newswire",
                text=text,
            )
            final = add_incident(
                final,
                incident_id=inc_id,
                incident_type=IncidentType.OUTAGE,
                start_date=pub,
                status=IncidentStatus.OPEN,
                facility_ids=[fac.id],
            )
            # downstream exposure
            produced_ho = {p.item_id for p in base.produces if p.facility_id == fac.id}
            pend_oids, pend_custs = [], []
            for oi in base.order_items:
                order = next(o for o in base.orders if o.id == oi.order_id)
                if order.status == OrderStatus.PENDING and oi.item_id in produced_ho:
                    pend_oids.append(order.id)
                    pend_custs.append(order.customer_id)
            if pend_oids:
                downstream.append(DownstreamExpectation(
                    incident_id=inc_id,
                    pending_order_ids=sorted(set(pend_oids))[:5],
                    customer_ids=sorted(set(pend_custs))[:5],
                ))
            scenarios[doc_id] = [
                S.S02_INCIDENT_MULTI_FACILITY.value,
                S.S05_EXPLICITLY_UNAFFECTED.value,
                S.S37_MULTI_SPAN_EVIDENCE.value,
            ]
            bundles.append(bundle_from_parts(
                document_id=doc_id,
                mentions=[
                    EntityMention(
                        mention_id="M1",
                        entity_type=MentionEntityType.FACILITY,
                        surface_form=fac.name,
                        evidence_spans=[span(text, fac.name, occurrence_index=0)],
                    ),
                    EntityMention(
                        mention_id="M2",
                        entity_type=MentionEntityType.SUPPLIER,
                        surface_form=sup.name,
                        evidence_spans=[span(text, sup.name)],
                    ),
                    EntityMention(
                        mention_id="M3",
                        entity_type=MentionEntityType.FACILITY,
                        surface_form=fac_b.name,
                        evidence_spans=[span(text, fac_b.name)],
                    ),
                ],
                events=[ExtractedIncident(
                    local_event_id="EV1",
                    event_type="outage",
                    event_description=f"Fire at {fac.name}",
                    occurrence_date=pub,
                    reported_status="open",
                    evidence=[span(text, f"Production at {fac.name}")],
                )],
                assertions=[
                    make_assertion(
                        assertion_id="A1",
                        document_id=doc_id,
                        subject=event_ref("EV1"),
                        predicate=Predicate.AFFECTS,
                        obj=mention_ref(MentionEntityType.FACILITY, "M1"),
                        polarity=Polarity.POSITIVE,
                        modality=Modality.ASSERTED,
                        temporal_scope=TemporalScope.HISTORICAL,
                        evidence_spans=[
                            span(text, f"Production at {fac.name}, a facility operated by {sup.name}, was halted on {pub.isoformat()} following a reported fire."),
                            span(text, "Recovery timelines remain unclear."),
                        ],
                    ),
                    make_assertion(
                        assertion_id="A2",
                        document_id=doc_id,
                        subject=event_ref("EV1"),
                        predicate=Predicate.AFFECTS,
                        obj=mention_ref(MentionEntityType.FACILITY, "M3"),
                        polarity=Polarity.NEGATIVE,
                        modality=Modality.ASSERTED,
                        temporal_scope=TemporalScope.HISTORICAL,
                        evidence_spans=[span(text, f"{fac_b.name} confirmed it was not affected by the same incident.")],
                    ),
                ],
                identities=[
                    identity("M1", MentionEntityType.FACILITY, "match", fac.id),
                    identity("M2", MentionEntityType.SUPPLIER, "match", sup.id),
                    identity("M3", MentionEntityType.FACILITY, "match", fac_b.id),
                ],
                event_identities=[event_identity(doc_id, "EV1")],
                eligibility=[
                    eligibility("A1", "eligible_novel_fact"),
                    eligibility("A2", "negative_assertion"),
                ],
                canonical_facts=[CanonicalFactGold(
                    fact_id="F1",
                    predicate=Predicate.AFFECTS,
                    subject_canonical_id=inc_id,
                    object_canonical_id=fac.id,
                    incident_attributes={"type": "outage", "start_date": pub.isoformat(), "status": "open"},
                    source_assertion_ids=["A1"],
                    is_novel=True,
                )],
                scenarios=scenarios[doc_id],
            ))
            novel_fact_ids.append(f"{doc_id}:F1")
            documents.append(doc)
            continue

        if recipe == "ho_incident_passive":
            text = (
                f"INCIDENT ADVISORY — {pub.isoformat()}\n"
                f"It has been reported that {fac.name} was affected by a labor dispute. "
                f"Production lines are understood to be suspended. "
                f"No resolution date has been communicated."
            )
            doc = Document(
                document_id=doc_id,
                document_type=DocumentType.RISK_BULLETIN,
                title=f"Incident advisory — {fac.city}",
                publication_date=pub,
                source_name="Generated Risk Wire",
                text=text,
            )
            inc_id = planned_canonical_incident_id(doc_id, "EV1")
            final = add_incident(
                final,
                incident_id=inc_id,
                incident_type=IncidentType.LABOR_STRIKE,
                start_date=pub,
                status=IncidentStatus.OPEN,
                facility_ids=[fac.id],
            )
            scenarios[doc_id] = [S.S01_SINGLE_INCIDENT_ONE_FACILITY.value]
            bundles.append(bundle_from_parts(
                document_id=doc_id,
                mentions=[EntityMention(
                    mention_id="M1",
                    entity_type=MentionEntityType.FACILITY,
                    surface_form=fac.name,
                    evidence_spans=[span(text, fac.name, occurrence_index=0)],
                )],
                events=[ExtractedIncident(
                    local_event_id="EV1",
                    event_type="labor_strike",
                    event_description=f"Labor dispute at {fac.name}",
                    occurrence_date=pub,
                    reported_status="open",
                    evidence=[span(text, f"{fac.name} was affected by a labor dispute.")],
                )],
                assertions=[make_assertion(
                    assertion_id="A1",
                    document_id=doc_id,
                    subject=event_ref("EV1"),
                    predicate=Predicate.AFFECTS,
                    obj=mention_ref(MentionEntityType.FACILITY, "M1"),
                    polarity=Polarity.POSITIVE,
                    modality=Modality.ASSERTED,
                    temporal_scope=TemporalScope.HISTORICAL,
                    evidence_spans=[span(text, f"{fac.name} was affected by a labor dispute.")],
                )],
                identities=[identity("M1", MentionEntityType.FACILITY, "match", fac.id)],
                event_identities=[event_identity(doc_id, "EV1")],
                eligibility=[eligibility("A1", "eligible_novel_fact")],
                canonical_facts=[CanonicalFactGold(
                    fact_id="F1",
                    predicate=Predicate.AFFECTS,
                    subject_canonical_id=inc_id,
                    object_canonical_id=fac.id,
                    incident_attributes={"type": "labor_strike", "start_date": pub.isoformat(), "status": "open"},
                    source_assertion_ids=["A1"],
                    is_novel=True,
                )],
                scenarios=scenarios[doc_id],
            ))
            novel_fact_ids.append(f"{doc_id}:F1")
            documents.append(doc)
            continue

        if recipe == "ho_incident_multi_para":
            # Multi-paragraph SITUATION REPORT; pos + neg; multi-span on A1.
            inc_id = planned_canonical_incident_id(doc_id, "EV1")
            text = (
                f"SITUATION REPORT\n\n"
                f"Background: {fac.name} is a primary production site for {sup.name} in {fac.city}.\n\n"
                f"Incident: On {pub.isoformat()}, the facility was struck by an earthquake. "
                f"Operations have been suspended and structural assessments are underway.\n\n"
                f"Status: The incident remains open. {fac_b.name} has not been affected."
            )
            doc = Document(
                document_id=doc_id,
                document_type=DocumentType.RISK_BULLETIN,
                title=f"Situation report — {fac.city} earthquake",
                publication_date=pub,
                source_name="Generated Risk Wire",
                text=text,
            )
            final = add_incident(
                final,
                incident_id=inc_id,
                incident_type=IncidentType.NATURAL_DISASTER,
                start_date=pub,
                status=IncidentStatus.OPEN,
                facility_ids=[fac.id],
            )
            scenarios[doc_id] = [
                S.S02_INCIDENT_MULTI_FACILITY.value,
                S.S05_EXPLICITLY_UNAFFECTED.value,
                S.S37_MULTI_SPAN_EVIDENCE.value,
            ]
            bundles.append(bundle_from_parts(
                document_id=doc_id,
                mentions=[
                    EntityMention(
                        mention_id="M1",
                        entity_type=MentionEntityType.FACILITY,
                        surface_form=fac.name,
                        evidence_spans=[span(text, fac.name, occurrence_index=0)],
                    ),
                    EntityMention(
                        mention_id="M2",
                        entity_type=MentionEntityType.FACILITY,
                        surface_form=fac_b.name,
                        evidence_spans=[span(text, fac_b.name)],
                    ),
                ],
                events=[ExtractedIncident(
                    local_event_id="EV1",
                    event_type="natural_disaster",
                    event_description=f"Earthquake at {fac.name}",
                    occurrence_date=pub,
                    reported_status="open",
                    evidence=[span(text, f"On {pub.isoformat()}, the facility was struck by an earthquake.")],
                )],
                assertions=[
                    make_assertion(
                        assertion_id="A1",
                        document_id=doc_id,
                        subject=event_ref("EV1"),
                        predicate=Predicate.AFFECTS,
                        obj=mention_ref(MentionEntityType.FACILITY, "M1"),
                        polarity=Polarity.POSITIVE,
                        modality=Modality.ASSERTED,
                        temporal_scope=TemporalScope.HISTORICAL,
                        evidence_spans=[
                            span(text, f"On {pub.isoformat()}, the facility was struck by an earthquake."),
                            span(text, "Operations have been suspended and structural assessments are underway."),
                        ],
                    ),
                    make_assertion(
                        assertion_id="A2",
                        document_id=doc_id,
                        subject=event_ref("EV1"),
                        predicate=Predicate.AFFECTS,
                        obj=mention_ref(MentionEntityType.FACILITY, "M2"),
                        polarity=Polarity.NEGATIVE,
                        modality=Modality.ASSERTED,
                        temporal_scope=TemporalScope.HISTORICAL,
                        evidence_spans=[span(text, f"{fac_b.name} has not been affected.")],
                    ),
                ],
                identities=[
                    identity("M1", MentionEntityType.FACILITY, "match", fac.id),
                    identity("M2", MentionEntityType.FACILITY, "match", fac_b.id),
                ],
                event_identities=[event_identity(doc_id, "EV1")],
                eligibility=[
                    eligibility("A1", "eligible_novel_fact"),
                    eligibility("A2", "negative_assertion"),
                ],
                canonical_facts=[CanonicalFactGold(
                    fact_id="F1",
                    predicate=Predicate.AFFECTS,
                    subject_canonical_id=inc_id,
                    object_canonical_id=fac.id,
                    incident_attributes={"type": "natural_disaster", "start_date": pub.isoformat(), "status": "open"},
                    source_assertion_ids=["A1"],
                    is_novel=True,
                )],
                scenarios=scenarios[doc_id],
            ))
            novel_fact_ids.append(f"{doc_id}:F1")
            documents.append(doc)
            continue

        if recipe == "ho_incident_conditional":
            text = (
                f"Risk Disclosure: If severe weather conditions materialize in {fac.city}, "
                f"{fac.name} may face an operational disruption affecting Q3 delivery schedules. "
                f"This disclosure is as of {pub.isoformat()}."
            )
            doc = Document(
                document_id=doc_id,
                document_type=DocumentType.RISK_BULLETIN,
                title=f"Weather risk disclosure — {fac.city}",
                publication_date=pub,
                source_name="Generated Risk Wire",
                text=text,
            )
            scenarios[doc_id] = [S.S06_HYPOTHETICAL_FUTURE_INCIDENT.value]
            bundles.append(bundle_from_parts(
                document_id=doc_id,
                mentions=[EntityMention(
                    mention_id="M1",
                    entity_type=MentionEntityType.FACILITY,
                    surface_form=fac.name,
                    evidence_spans=[span(text, fac.name, occurrence_index=0)],
                )],
                events=[ExtractedIncident(
                    local_event_id="EV1",
                    event_type="natural_disaster",
                    event_description="Conditional weather disruption",
                    occurrence_date=None,
                    occurrence_date_text="Q3",
                    reported_status=None,
                    evidence=[span(text, f"{fac.name} may face an operational disruption affecting Q3 delivery schedules.")],
                )],
                assertions=[make_assertion(
                    assertion_id="A1",
                    document_id=doc_id,
                    subject=event_ref("EV1"),
                    predicate=Predicate.AFFECTS,
                    obj=mention_ref(MentionEntityType.FACILITY, "M1"),
                    polarity=Polarity.POSITIVE,
                    modality=Modality.CONDITIONAL,
                    temporal_scope=TemporalScope.FUTURE,
                    evidence_spans=[span(text, f"If severe weather conditions materialize in {fac.city}, {fac.name} may face an operational disruption affecting Q3 delivery schedules.")],
                )],
                identities=[identity("M1", MentionEntityType.FACILITY, "match", fac.id)],
                event_identities=[event_identity(doc_id, "EV1")],
                eligibility=[eligibility("A1", "planned_or_conditional")],
                canonical_facts=[],
                scenarios=scenarios[doc_id],
            ))
            documents.append(doc)
            continue

        if recipe == "ho_incident_possible":
            text = (
                f"Supply chain advisory: {fac.name} may encounter supply interruptions "
                f"due to regional instability near {fac.city}. "
                f"Downstream customers are advised to review buffer levels."
            )
            doc = Document(
                document_id=doc_id,
                document_type=DocumentType.RISK_BULLETIN,
                title=f"Supply advisory — {fac.city}",
                publication_date=pub,
                source_name="Generated Risk Wire",
                text=text,
            )
            scenarios[doc_id] = [S.S06_HYPOTHETICAL_FUTURE_INCIDENT.value]
            bundles.append(bundle_from_parts(
                document_id=doc_id,
                mentions=[EntityMention(
                    mention_id="M1",
                    entity_type=MentionEntityType.FACILITY,
                    surface_form=fac.name,
                    evidence_spans=[span(text, fac.name, occurrence_index=0)],
                )],
                events=[ExtractedIncident(
                    local_event_id="EV1",
                    event_type="outage",
                    event_description="Possible supply interruption",
                    occurrence_date=None,
                    reported_status=None,
                    evidence=[span(text, f"{fac.name} may encounter supply interruptions due to regional instability near {fac.city}.")],
                )],
                assertions=[make_assertion(
                    assertion_id="A1",
                    document_id=doc_id,
                    subject=event_ref("EV1"),
                    predicate=Predicate.AFFECTS,
                    obj=mention_ref(MentionEntityType.FACILITY, "M1"),
                    polarity=Polarity.POSITIVE,
                    modality=Modality.POSSIBLE,
                    temporal_scope=TemporalScope.FUTURE,
                    evidence_spans=[span(text, f"{fac.name} may encounter supply interruptions due to regional instability near {fac.city}.")],
                )],
                identities=[identity("M1", MentionEntityType.FACILITY, "match", fac.id)],
                event_identities=[event_identity(doc_id, "EV1")],
                eligibility=[eligibility("A1", "possible_only")],
                canonical_facts=[],
                scenarios=scenarios[doc_id],
            ))
            documents.append(doc)
            continue

        if recipe == "ho_incident_resolved":
            # CLOSURE NOTICE, resolved; multi-span evidence.
            occ_ho = pub - timedelta(days=21)
            inc_id = planned_canonical_incident_id(doc_id, "EV1")
            text = (
                f"CLOSURE NOTICE\n\n"
                f"The outage previously reported at {fac.name} on {occ_ho.isoformat()} "
                f"has been resolved. "
                f"Full production capacity was restored on {pub.isoformat()}."
            )
            doc = Document(
                document_id=doc_id,
                document_type=DocumentType.INCIDENT_REPORT,
                title=f"Outage resolved — {fac.city}",
                publication_date=pub,
                source_name="Generated Risk Wire",
                text=text,
            )
            final = add_incident(
                final,
                incident_id=inc_id,
                incident_type=IncidentType.OUTAGE,
                start_date=occ_ho,
                status=IncidentStatus.RESOLVED,
                facility_ids=[fac.id],
            )
            scenarios[doc_id] = [
                S.S08_EXPLICITLY_RESOLVED.value,
                S.S07_CONFIRMED_HISTORICAL_INCIDENT.value,
                S.S37_MULTI_SPAN_EVIDENCE.value,
            ]
            bundles.append(bundle_from_parts(
                document_id=doc_id,
                mentions=[EntityMention(
                    mention_id="M1",
                    entity_type=MentionEntityType.FACILITY,
                    surface_form=fac.name,
                    evidence_spans=[span(text, fac.name, occurrence_index=0)],
                )],
                events=[ExtractedIncident(
                    local_event_id="EV1",
                    event_type="outage",
                    event_description=f"Outage at {fac.name}",
                    occurrence_date=occ_ho,
                    reported_status="resolved",
                    evidence=[span(text, f"The outage previously reported at {fac.name} on {occ_ho.isoformat()} has been resolved.")],
                )],
                assertions=[make_assertion(
                    assertion_id="A1",
                    document_id=doc_id,
                    subject=event_ref("EV1"),
                    predicate=Predicate.AFFECTS,
                    obj=mention_ref(MentionEntityType.FACILITY, "M1"),
                    polarity=Polarity.POSITIVE,
                    modality=Modality.ASSERTED,
                    temporal_scope=TemporalScope.HISTORICAL,
                    evidence_spans=[
                        span(text, f"The outage previously reported at {fac.name} on {occ_ho.isoformat()} has been resolved."),
                        span(text, f"Full production capacity was restored on {pub.isoformat()}."),
                    ],
                )],
                identities=[identity("M1", MentionEntityType.FACILITY, "match", fac.id)],
                event_identities=[event_identity(doc_id, "EV1")],
                eligibility=[eligibility("A1", "eligible_novel_fact")],
                canonical_facts=[CanonicalFactGold(
                    fact_id="F1",
                    predicate=Predicate.AFFECTS,
                    subject_canonical_id=inc_id,
                    object_canonical_id=fac.id,
                    incident_attributes={"type": "outage", "start_date": occ_ho.isoformat(), "status": "resolved"},
                    source_assertion_ids=["A1"],
                    is_novel=True,
                )],
                scenarios=scenarios[doc_id],
            ))
            novel_fact_ids.append(f"{doc_id}:F1")
            documents.append(doc)
            continue

        if recipe == "ho_incident_missing_date":
            text = (
                f"REGULATORY NOTIFICATION\n\n"
                f"A regulatory filing from {fac.name} indicates that a transportation "
                f"disruption has affected operations at this site. "
                f"The filing does not specify an occurrence date."
            )
            doc = Document(
                document_id=doc_id,
                document_type=DocumentType.RISK_BULLETIN,
                title=f"Regulatory notification — {fac.city}",
                publication_date=pub,
                source_name="Generated Regulatory Feed",
                text=text,
            )
            scenarios[doc_id] = [S.S10_MISSING_OCCURRENCE_DATE.value]
            bundles.append(bundle_from_parts(
                document_id=doc_id,
                mentions=[EntityMention(
                    mention_id="M1",
                    entity_type=MentionEntityType.FACILITY,
                    surface_form=fac.name,
                    evidence_spans=[span(text, fac.name, occurrence_index=0)],
                )],
                events=[ExtractedIncident(
                    local_event_id="EV1",
                    event_type="outage",
                    event_description="Regulatory-filed transportation disruption",
                    occurrence_date=None,
                    reported_status="open",
                    attribute_notes={"occurrence_date": "missing"},
                    evidence=[span(text, f"a transportation disruption has affected operations at this site.")],
                )],
                assertions=[make_assertion(
                    assertion_id="A1",
                    document_id=doc_id,
                    subject=event_ref("EV1"),
                    predicate=Predicate.AFFECTS,
                    obj=mention_ref(MentionEntityType.FACILITY, "M1"),
                    polarity=Polarity.POSITIVE,
                    modality=Modality.ASSERTED,
                    temporal_scope=TemporalScope.UNSPECIFIED,
                    evidence_spans=[span(text, "a transportation disruption has affected operations at this site.")],
                )],
                identities=[identity("M1", MentionEntityType.FACILITY, "match", fac.id)],
                event_identities=[event_identity(doc_id, "EV1")],
                eligibility=[eligibility("A1", "missing_required_attribute")],
                canonical_facts=[],
                scenarios=scenarios[doc_id],
            ))
            documents.append(doc)
            continue

        if recipe == "ho_incident_unknown_fac":
            unknown_terminal = f"Terminal {fac.city[0]}{doc_num:02d}"
            text = (
                f"Logistics Report — {pub.isoformat()}\n"
                f"A fire was confirmed at {unknown_terminal}, a transit hub near {fac.city}. "
                f"Incoming shipments to the terminal have been rerouted to alternate facilities."
            )
            doc = Document(
                document_id=doc_id,
                document_type=DocumentType.INCIDENT_REPORT,
                title=f"Fire at transit hub — {fac.city}",
                publication_date=pub,
                source_name="Generated Logistics Feed",
                text=text,
            )
            scenarios[doc_id] = [S.S12_UNKNOWN_FACILITY.value, S.S29_UNKNOWN_FACILITY_ENTITY.value]
            bundles.append(bundle_from_parts(
                document_id=doc_id,
                mentions=[EntityMention(
                    mention_id="M1",
                    entity_type=MentionEntityType.FACILITY,
                    surface_form=unknown_terminal,
                    evidence_spans=[span(text, unknown_terminal, occurrence_index=0)],
                )],
                events=[ExtractedIncident(
                    local_event_id="EV1",
                    event_type="outage",
                    event_description=f"Fire at {unknown_terminal}",
                    occurrence_date=pub,
                    reported_status="open",
                    evidence=[span(text, f"A fire was confirmed at {unknown_terminal}")],
                )],
                assertions=[make_assertion(
                    assertion_id="A1",
                    document_id=doc_id,
                    subject=event_ref("EV1"),
                    predicate=Predicate.AFFECTS,
                    obj=mention_ref(MentionEntityType.FACILITY, "M1"),
                    polarity=Polarity.POSITIVE,
                    modality=Modality.ASSERTED,
                    temporal_scope=TemporalScope.HISTORICAL,
                    evidence_spans=[span(text, f"A fire was confirmed at {unknown_terminal}, a transit hub near {fac.city}.")],
                )],
                identities=[identity("M1", MentionEntityType.FACILITY, "no_match")],
                event_identities=[event_identity(doc_id, "EV1")],
                eligibility=[eligibility("A1", "unresolved_entity")],
                canonical_facts=[],
                scenarios=scenarios[doc_id],
            ))
            documents.append(doc)
            continue

        if recipe == "ho_incident_multi":
            # RISK DISPATCH: pos + neg AFFECTS.
            inc_id = planned_canonical_incident_id(doc_id, "EV1")
            text = (
                f"RISK DISPATCH — {pub.isoformat()}\n"
                f"A flooding event has been confirmed in the {fac.city} area. "
                f"{fac.name} is reported as affected, with operations suspended. "
                f"Neighbouring {fac_b.name} has confirmed it remains unaffected by the event."
            )
            doc = Document(
                document_id=doc_id,
                document_type=DocumentType.RISK_BULLETIN,
                title=f"Flooding — {fac.city}",
                publication_date=pub,
                source_name="Generated Risk Wire",
                text=text,
            )
            final = add_incident(
                final,
                incident_id=inc_id,
                incident_type=IncidentType.NATURAL_DISASTER,
                start_date=pub,
                status=IncidentStatus.OPEN,
                facility_ids=[fac.id],
            )
            scenarios[doc_id] = [
                S.S02_INCIDENT_MULTI_FACILITY.value,
                S.S04_FACILITY_MENTIONED_NOT_AFFECTED.value,
                S.S05_EXPLICITLY_UNAFFECTED.value,
            ]
            bundles.append(bundle_from_parts(
                document_id=doc_id,
                mentions=[
                    EntityMention(
                        mention_id="M1",
                        entity_type=MentionEntityType.FACILITY,
                        surface_form=fac.name,
                        evidence_spans=[span(text, fac.name, occurrence_index=0)],
                    ),
                    EntityMention(
                        mention_id="M2",
                        entity_type=MentionEntityType.FACILITY,
                        surface_form=fac_b.name,
                        evidence_spans=[span(text, fac_b.name, occurrence_index=0)],
                    ),
                ],
                events=[ExtractedIncident(
                    local_event_id="EV1",
                    event_type="natural_disaster",
                    event_description=f"Flooding near {fac.city}",
                    occurrence_date=pub,
                    reported_status="open",
                    evidence=[span(text, f"A flooding event has been confirmed in the {fac.city} area.")],
                )],
                assertions=[
                    make_assertion(
                        assertion_id="A1",
                        document_id=doc_id,
                        subject=event_ref("EV1"),
                        predicate=Predicate.AFFECTS,
                        obj=mention_ref(MentionEntityType.FACILITY, "M1"),
                        polarity=Polarity.POSITIVE,
                        modality=Modality.ASSERTED,
                        temporal_scope=TemporalScope.HISTORICAL,
                        evidence_spans=[span(text, f"{fac.name} is reported as affected, with operations suspended.")],
                    ),
                    make_assertion(
                        assertion_id="A2",
                        document_id=doc_id,
                        subject=event_ref("EV1"),
                        predicate=Predicate.AFFECTS,
                        obj=mention_ref(MentionEntityType.FACILITY, "M2"),
                        polarity=Polarity.NEGATIVE,
                        modality=Modality.ASSERTED,
                        temporal_scope=TemporalScope.HISTORICAL,
                        evidence_spans=[span(text, f"Neighbouring {fac_b.name} has confirmed it remains unaffected by the event.")],
                    ),
                ],
                identities=[
                    identity("M1", MentionEntityType.FACILITY, "match", fac.id),
                    identity("M2", MentionEntityType.FACILITY, "match", fac_b.id),
                ],
                event_identities=[event_identity(doc_id, "EV1")],
                eligibility=[
                    eligibility("A1", "eligible_novel_fact"),
                    eligibility("A2", "negative_assertion"),
                ],
                canonical_facts=[CanonicalFactGold(
                    fact_id="F1",
                    predicate=Predicate.AFFECTS,
                    subject_canonical_id=inc_id,
                    object_canonical_id=fac.id,
                    incident_attributes={"type": "natural_disaster", "start_date": pub.isoformat(), "status": "open"},
                    source_assertion_ids=["A1"],
                    is_novel=True,
                )],
                scenarios=scenarios[doc_id],
            ))
            novel_fact_ids.append(f"{doc_id}:F1")
            documents.append(doc)
            continue

        if recipe == "ho_production_novel_reg":
            # PRODUCT REGISTRATION NOTICE; novel PRODUCES + LT; multi-span.
            existing_in_final_ho = {(p.facility_id, p.item_id) for p in final.produces}
            novel_pair_ho = None
            for f_ in base.facilities:
                for it_ in base.items:
                    if (f_.id, it_.id) not in existing_in_final_ho:
                        novel_pair_ho = (f_, it_)
                        break
                if novel_pair_ho:
                    break
            if novel_pair_ho is None:
                text = f"Registration advisory {doc_id}: no new production records filed."
                doc = Document(
                    document_id=doc_id,
                    document_type=DocumentType.RISK_BULLETIN,
                    title="Registration advisory",
                    publication_date=pub,
                    source_name="Generated Regulatory Feed",
                    text=text,
                )
                scenarios[doc_id] = [S.S40_NO_IN_SCOPE_ASSERTIONS.value]
                bundles.append(bundle_from_parts(
                    document_id=doc_id, mentions=[], events=[], assertions=[],
                    identities=[], event_identities=[], eligibility=[],
                    canonical_facts=[], scenarios=scenarios[doc_id],
                ))
                documents.append(doc)
                continue
            fac_hr, item_hr = novel_pair_ho
            lt_hr = 11 + doc_num % 12
            text = (
                f"PRODUCT REGISTRATION NOTICE\n\n"
                f"Registration confirmed: {fac_hr.name} is authorised to manufacture "
                f"{item_hr.name} (Product Code: {item_hr.id}). "
                f"The standard lead time for this item is {lt_hr} days."
            )
            doc = Document(
                document_id=doc_id,
                document_type=DocumentType.SUPPLIER_ANNOUNCEMENT,
                title=f"Product registration — {item_hr.name}",
                publication_date=pub,
                source_name="Generated Regulatory Feed",
                text=text,
            )
            final = add_produces(final, facility_id=fac_hr.id, item_id=item_hr.id, lead_time_days=lt_hr)
            scenarios[doc_id] = [
                S.S13_NEW_CONFIRMED_PRODUCTION.value,
                S.S19_PRODUCTION_WITH_LEAD_TIME.value,
                S.S32_PRODUCT_CODE_DISAMBIGUATES.value,
                S.S37_MULTI_SPAN_EVIDENCE.value,
            ]
            bundles.append(bundle_from_parts(
                document_id=doc_id,
                mentions=[
                    EntityMention(
                        mention_id="M1",
                        entity_type=MentionEntityType.FACILITY,
                        surface_form=fac_hr.name,
                        evidence_spans=[span(text, fac_hr.name)],
                    ),
                    EntityMention(
                        mention_id="M2",
                        entity_type=MentionEntityType.ITEM,
                        surface_form=f"{item_hr.name} (Product Code: {item_hr.id})",
                        evidence_spans=[span(text, f"{item_hr.name} (Product Code: {item_hr.id})")],
                        extracted_attributes={"product_name": item_hr.name, "product_code": item_hr.id},
                    ),
                ],
                events=[],
                assertions=[make_assertion(
                    assertion_id="A1",
                    document_id=doc_id,
                    subject=mention_ref(MentionEntityType.FACILITY, "M1"),
                    predicate=Predicate.PRODUCES,
                    obj=mention_ref(MentionEntityType.ITEM, "M2"),
                    polarity=Polarity.POSITIVE,
                    modality=Modality.ASSERTED,
                    temporal_scope=TemporalScope.CURRENT_AT_PUBLICATION,
                    relationship_attributes={"lead_time_days": lt_hr, "lead_time_status": "stated"},
                    evidence_spans=[
                        span(text, f"{fac_hr.name} is authorised to manufacture {item_hr.name} (Product Code: {item_hr.id})."),
                        span(text, f"The standard lead time for this item is {lt_hr} days."),
                    ],
                )],
                identities=[
                    identity("M1", MentionEntityType.FACILITY, "match", fac_hr.id),
                    identity("M2", MentionEntityType.ITEM, "match", item_hr.id),
                ],
                event_identities=[],
                eligibility=[eligibility("A1", "eligible_novel_fact")],
                canonical_facts=[CanonicalFactGold(
                    fact_id="F1",
                    predicate=Predicate.PRODUCES,
                    subject_canonical_id=fac_hr.id,
                    object_canonical_id=item_hr.id,
                    relationship_attributes={"lead_time_days": lt_hr},
                    source_assertion_ids=["A1"],
                    is_novel=True,
                )],
                scenarios=scenarios[doc_id],
            ))
            novel_fact_ids.append(f"{doc_id}:F1")
            documents.append(doc)
            continue

        if recipe == "ho_production_quest":
            # Q&A supplier assessment format; novel/existing PRODUCES with LT.
            lt_q = 13 + doc_num % 8
            is_q_novel = (fac.id, item.id) not in base_produces_set
            final_set_q = {(p.facility_id, p.item_id) for p in final.produces}
            if is_q_novel and (fac.id, item.id) not in final_set_q:
                final = add_produces(final, facility_id=fac.id, item_id=item.id, lead_time_days=lt_q)
            text = (
                f"Supplier Assessment — {fac.name}\n\n"
                f"Q: Does your facility manufacture {item.name} (Ref. {item.id})?\n"
                f"A: Yes. {fac.name} manufactures {item.name} "
                f"with a typical lead time of {lt_q} days."
            )
            doc = Document(
                document_id=doc_id,
                document_type=DocumentType.SUPPLIER_ANNOUNCEMENT,
                title=f"Supplier assessment — {item.name}",
                publication_date=pub,
                source_name="Generated Supplier Desk",
                text=text,
            )
            q_disp = "eligible_novel_fact" if is_q_novel else "eligible_attribute_corroboration"
            scenarios[doc_id] = [
                S.S13_NEW_CONFIRMED_PRODUCTION.value if is_q_novel else S.S14_CORROBORATED_PRODUCTION.value,
                S.S19_PRODUCTION_WITH_LEAD_TIME.value,
            ]
            q_facts = [CanonicalFactGold(
                fact_id="F1",
                predicate=Predicate.PRODUCES,
                subject_canonical_id=fac.id,
                object_canonical_id=item.id,
                relationship_attributes={"lead_time_days": lt_q},
                source_assertion_ids=["A1"],
                is_novel=is_q_novel,
            )]
            if is_q_novel:
                novel_fact_ids.append(f"{doc_id}:F1")
            else:
                corroboration_ids.append(f"{doc_id}:F1")
            bundles.append(bundle_from_parts(
                document_id=doc_id,
                mentions=[
                    EntityMention(
                        mention_id="M1",
                        entity_type=MentionEntityType.FACILITY,
                        surface_form=fac.name,
                        evidence_spans=[span(text, fac.name, occurrence_index=0)],
                    ),
                    EntityMention(
                        mention_id="M2",
                        entity_type=MentionEntityType.ITEM,
                        surface_form=item.name,
                        evidence_spans=[span(text, item.name, occurrence_index=0)],
                    ),
                ],
                events=[],
                assertions=[make_assertion(
                    assertion_id="A1",
                    document_id=doc_id,
                    subject=mention_ref(MentionEntityType.FACILITY, "M1"),
                    predicate=Predicate.PRODUCES,
                    obj=mention_ref(MentionEntityType.ITEM, "M2"),
                    polarity=Polarity.POSITIVE,
                    modality=Modality.ASSERTED,
                    temporal_scope=TemporalScope.CURRENT_AT_PUBLICATION,
                    relationship_attributes={"lead_time_days": lt_q, "lead_time_status": "stated"},
                    evidence_spans=[span(text, f"{fac.name} manufactures {item.name} with a typical lead time of {lt_q} days.")],
                )],
                identities=[
                    identity("M1", MentionEntityType.FACILITY, "match", fac.id),
                    identity("M2", MentionEntityType.ITEM, "match", item.id),
                ],
                event_identities=[],
                eligibility=[eligibility("A1", q_disp)],
                canonical_facts=q_facts,
                scenarios=scenarios[doc_id],
            ))
            documents.append(doc)
            continue

        if recipe == "ho_production_multi_item":
            # SUPPLY CHAIN PROFILE: 2 items for 1 facility → 2 assertions.
            lt_ma = 12 + doc_num % 6
            lt_mb = 17 + doc_num % 8
            item_ma = base.items[(doc_num * 5) % len(base.items)]
            item_mb = base.items[(doc_num * 7 + 2) % len(base.items)]
            if item_mb.id == item_ma.id:
                item_mb = base.items[(doc_num * 7 + 4) % len(base.items)]
            final_set_ma = {(p.facility_id, p.item_id) for p in final.produces}
            is_ma_novel = (fac.id, item_ma.id) not in base_produces_set
            is_mb_novel = (fac.id, item_mb.id) not in base_produces_set
            if is_ma_novel and (fac.id, item_ma.id) not in final_set_ma:
                final = add_produces(final, facility_id=fac.id, item_id=item_ma.id, lead_time_days=lt_ma)
            if is_mb_novel and (fac.id, item_mb.id) not in final_set_ma:
                final = add_produces(final, facility_id=fac.id, item_id=item_mb.id, lead_time_days=lt_mb)
            ma_disp = "eligible_novel_fact" if is_ma_novel else "eligible_attribute_corroboration"
            mb_disp = "eligible_novel_fact" if is_mb_novel else "eligible_attribute_corroboration"
            text = (
                f"SUPPLY CHAIN PROFILE — {fac.name}\n\n"
                f"The facility produces {item_ma.name} with a lead time of {lt_ma} days "
                f"and {item_mb.name} with a lead time of {lt_mb} days."
            )
            doc = Document(
                document_id=doc_id,
                document_type=DocumentType.SUPPLIER_ANNOUNCEMENT,
                title=f"Supply chain profile — {fac.city}",
                publication_date=pub,
                source_name="Generated Supplier Desk",
                text=text,
            )
            scenarios[doc_id] = [S.S21_MULTI_ITEM_ONE_FACILITY.value, S.S19_PRODUCTION_WITH_LEAD_TIME.value]
            ma_facts = []
            for fid_, iid_, lt_, novel_, aid_ in [
                (fac.id, item_ma.id, lt_ma, is_ma_novel, "A1"),
                (fac.id, item_mb.id, lt_mb, is_mb_novel, "A2"),
            ]:
                ma_facts.append(CanonicalFactGold(
                    fact_id=f"F{aid_[1]}",
                    predicate=Predicate.PRODUCES,
                    subject_canonical_id=fid_,
                    object_canonical_id=iid_,
                    relationship_attributes={"lead_time_days": lt_},
                    source_assertion_ids=[aid_],
                    is_novel=novel_,
                ))
                if novel_:
                    novel_fact_ids.append(f"{doc_id}:F{aid_[1]}")
                else:
                    corroboration_ids.append(f"{doc_id}:F{aid_[1]}")
            bundles.append(bundle_from_parts(
                document_id=doc_id,
                mentions=[
                    EntityMention(
                        mention_id="M1",
                        entity_type=MentionEntityType.FACILITY,
                        surface_form=fac.name,
                        evidence_spans=[span(text, fac.name)],
                    ),
                    EntityMention(
                        mention_id="M2",
                        entity_type=MentionEntityType.ITEM,
                        surface_form=item_ma.name,
                        evidence_spans=[span(text, item_ma.name, occurrence_index=0)],
                    ),
                    EntityMention(
                        mention_id="M3",
                        entity_type=MentionEntityType.ITEM,
                        surface_form=item_mb.name,
                        evidence_spans=[span(text, item_mb.name, occurrence_index=0)],
                    ),
                ],
                events=[],
                assertions=[
                    make_assertion(
                        assertion_id="A1",
                        document_id=doc_id,
                        subject=mention_ref(MentionEntityType.FACILITY, "M1"),
                        predicate=Predicate.PRODUCES,
                        obj=mention_ref(MentionEntityType.ITEM, "M2"),
                        polarity=Polarity.POSITIVE,
                        modality=Modality.ASSERTED,
                        temporal_scope=TemporalScope.CURRENT_AT_PUBLICATION,
                        relationship_attributes={"lead_time_days": lt_ma, "lead_time_status": "stated"},
                        evidence_spans=[span(text, f"{item_ma.name} with a lead time of {lt_ma} days")],
                    ),
                    make_assertion(
                        assertion_id="A2",
                        document_id=doc_id,
                        subject=mention_ref(MentionEntityType.FACILITY, "M1"),
                        predicate=Predicate.PRODUCES,
                        obj=mention_ref(MentionEntityType.ITEM, "M3"),
                        polarity=Polarity.POSITIVE,
                        modality=Modality.ASSERTED,
                        temporal_scope=TemporalScope.CURRENT_AT_PUBLICATION,
                        relationship_attributes={"lead_time_days": lt_mb, "lead_time_status": "stated"},
                        evidence_spans=[span(text, f"{item_mb.name} with a lead time of {lt_mb} days.")],
                    ),
                ],
                identities=[
                    identity("M1", MentionEntityType.FACILITY, "match", fac.id),
                    identity("M2", MentionEntityType.ITEM, "match", item_ma.id),
                    identity("M3", MentionEntityType.ITEM, "match", item_mb.id),
                ],
                event_identities=[],
                eligibility=[eligibility("A1", ma_disp), eligibility("A2", mb_disp)],
                canonical_facts=ma_facts,
                scenarios=scenarios[doc_id],
            ))
            documents.append(doc)
            continue

        if recipe == "ho_production_corr_no_lt":
            # SUPPLY CONFIRMATION: existing PRODUCES, no LT → relationship_corroboration.
            prod_hc = base.produces[(doc_num * 5 + 2) % len(base.produces)]
            fac_hc = next(f_ for f_ in base.facilities if f_.id == prod_hc.facility_id)
            item_hc = next(it_ for it_ in base.items if it_.id == prod_hc.item_id)
            text = (
                f"SUPPLY CONFIRMATION\n\n"
                f"This communication confirms that {fac_hc.name} remains an active "
                f"producer of {item_hc.name}. "
                f"Lead time data is not included in this transmission."
            )
            doc = Document(
                document_id=doc_id,
                document_type=DocumentType.SUPPLIER_ANNOUNCEMENT,
                title=f"Supply confirmation — {item_hc.name}",
                publication_date=pub,
                source_name="Generated Supplier Desk",
                text=text,
            )
            scenarios[doc_id] = [S.S14_CORROBORATED_PRODUCTION.value, S.S20_PRODUCTION_WITHOUT_LEAD_TIME.value]
            bundles.append(bundle_from_parts(
                document_id=doc_id,
                mentions=[
                    EntityMention(
                        mention_id="M1",
                        entity_type=MentionEntityType.FACILITY,
                        surface_form=fac_hc.name,
                        evidence_spans=[span(text, fac_hc.name)],
                    ),
                    EntityMention(
                        mention_id="M2",
                        entity_type=MentionEntityType.ITEM,
                        surface_form=item_hc.name,
                        evidence_spans=[span(text, item_hc.name, occurrence_index=0)],
                    ),
                ],
                events=[],
                assertions=[make_assertion(
                    assertion_id="A1",
                    document_id=doc_id,
                    subject=mention_ref(MentionEntityType.FACILITY, "M1"),
                    predicate=Predicate.PRODUCES,
                    obj=mention_ref(MentionEntityType.ITEM, "M2"),
                    polarity=Polarity.POSITIVE,
                    modality=Modality.ASSERTED,
                    temporal_scope=TemporalScope.CURRENT_AT_PUBLICATION,
                    relationship_attributes={"lead_time_status": "missing"},
                    evidence_spans=[span(text, f"{fac_hc.name} remains an active producer of {item_hc.name}.")],
                )],
                identities=[
                    identity("M1", MentionEntityType.FACILITY, "match", fac_hc.id),
                    identity("M2", MentionEntityType.ITEM, "match", item_hc.id),
                ],
                event_identities=[],
                eligibility=[eligibility("A1", "eligible_relationship_corroboration")],
                canonical_facts=[CanonicalFactGold(
                    fact_id="F1",
                    predicate=Predicate.PRODUCES,
                    subject_canonical_id=fac_hc.id,
                    object_canonical_id=item_hc.id,
                    relationship_attributes={},
                    source_assertion_ids=["A1"],
                    is_novel=False,
                )],
                scenarios=scenarios[doc_id],
            ))
            corroboration_ids.append(f"{doc_id}:F1")
            documents.append(doc)
            continue

        if recipe == "ho_production_novel_no_lt":
            # SOURCING ALERT: novel PRODUCES, no LT → missing_required_attribute.
            fac_hn = base.facilities[(doc_num * 11) % len(base.facilities)]
            item_hn = base.items[(doc_num * 11 + 5) % len(base.items)]
            for shift in range(len(base.items)):
                if (fac_hn.id, item_hn.id) not in base_produces_set:
                    break
                item_hn = base.items[(doc_num * 11 + 5 + shift + 1) % len(base.items)]
            text = (
                f"SOURCING ALERT\n\n"
                f"{fac_hn.name} has been identified as a new supplier for {item_hn.name}. "
                f"Lead time information has not yet been obtained from the facility."
            )
            doc = Document(
                document_id=doc_id,
                document_type=DocumentType.SUPPLIER_ANNOUNCEMENT,
                title=f"New sourcing — {item_hn.name}",
                publication_date=pub,
                source_name="Generated Supplier Desk",
                text=text,
            )
            scenarios[doc_id] = [S.S13_NEW_CONFIRMED_PRODUCTION.value, S.S20_PRODUCTION_WITHOUT_LEAD_TIME.value]
            bundles.append(bundle_from_parts(
                document_id=doc_id,
                mentions=[
                    EntityMention(
                        mention_id="M1",
                        entity_type=MentionEntityType.FACILITY,
                        surface_form=fac_hn.name,
                        evidence_spans=[span(text, fac_hn.name)],
                    ),
                    EntityMention(
                        mention_id="M2",
                        entity_type=MentionEntityType.ITEM,
                        surface_form=item_hn.name,
                        evidence_spans=[span(text, item_hn.name, occurrence_index=0)],
                    ),
                ],
                events=[],
                assertions=[make_assertion(
                    assertion_id="A1",
                    document_id=doc_id,
                    subject=mention_ref(MentionEntityType.FACILITY, "M1"),
                    predicate=Predicate.PRODUCES,
                    obj=mention_ref(MentionEntityType.ITEM, "M2"),
                    polarity=Polarity.POSITIVE,
                    modality=Modality.ASSERTED,
                    temporal_scope=TemporalScope.CURRENT_AT_PUBLICATION,
                    relationship_attributes={"lead_time_status": "missing"},
                    evidence_spans=[span(text, f"{fac_hn.name} has been identified as a new supplier for {item_hn.name}.")],
                )],
                identities=[
                    identity("M1", MentionEntityType.FACILITY, "match", fac_hn.id),
                    identity("M2", MentionEntityType.ITEM, "match", item_hn.id),
                ],
                event_identities=[],
                eligibility=[eligibility("A1", "missing_required_attribute")],
                canonical_facts=[],
                scenarios=scenarios[doc_id],
            ))
            documents.append(doc)
            continue

        if recipe == "ho_production_cessation":
            # SUPPLY UPDATE: historical positive + current negative (two assertions).
            prod_hces = base.produces[(doc_num * 7 + 1) % len(base.produces)]
            fac_hces = next(f_ for f_ in base.facilities if f_.id == prod_hces.facility_id)
            item_hces = next(it_ for it_ in base.items if it_.id == prod_hces.item_id)
            ceased_ho = pub - timedelta(days=21)
            text = (
                f"SUPPLY UPDATE\n\n"
                f"{fac_hces.name} had been producing {item_hces.name} up to {ceased_ho.isoformat()}. "
                f"Production of this item was discontinued as of {pub.isoformat()} "
                f"following a strategic portfolio review."
            )
            doc = Document(
                document_id=doc_id,
                document_type=DocumentType.SUPPLIER_ANNOUNCEMENT,
                title=f"Production discontinued — {item_hces.name}",
                publication_date=pub,
                source_name="Generated Supplier Desk",
                text=text,
            )
            scenarios[doc_id] = [S.S16_PRODUCTION_DISCONTINUED.value]
            bundles.append(bundle_from_parts(
                document_id=doc_id,
                mentions=[
                    EntityMention(
                        mention_id="M1",
                        entity_type=MentionEntityType.FACILITY,
                        surface_form=fac_hces.name,
                        evidence_spans=[span(text, fac_hces.name, occurrence_index=0)],
                    ),
                    EntityMention(
                        mention_id="M2",
                        entity_type=MentionEntityType.ITEM,
                        surface_form=item_hces.name,
                        evidence_spans=[span(text, item_hces.name, occurrence_index=0)],
                    ),
                ],
                events=[],
                assertions=[
                    make_assertion(
                        assertion_id="A1",
                        document_id=doc_id,
                        subject=mention_ref(MentionEntityType.FACILITY, "M1"),
                        predicate=Predicate.PRODUCES,
                        obj=mention_ref(MentionEntityType.ITEM, "M2"),
                        polarity=Polarity.POSITIVE,
                        modality=Modality.ASSERTED,
                        temporal_scope=TemporalScope.HISTORICAL,
                        relationship_attributes={"ceased_as_of": ceased_ho.isoformat(), "lead_time_status": "missing"},
                        evidence_spans=[span(text, f"{fac_hces.name} had been producing {item_hces.name} up to {ceased_ho.isoformat()}.")],
                    ),
                    make_assertion(
                        assertion_id="A2",
                        document_id=doc_id,
                        subject=mention_ref(MentionEntityType.FACILITY, "M1"),
                        predicate=Predicate.PRODUCES,
                        obj=mention_ref(MentionEntityType.ITEM, "M2"),
                        polarity=Polarity.NEGATIVE,
                        modality=Modality.ASSERTED,
                        temporal_scope=TemporalScope.CURRENT_AT_PUBLICATION,
                        evidence_spans=[span(text, f"Production of this item was discontinued as of {pub.isoformat()} following a strategic portfolio review.")],
                    ),
                ],
                identities=[
                    identity("M1", MentionEntityType.FACILITY, "match", fac_hces.id),
                    identity("M2", MentionEntityType.ITEM, "match", item_hces.id),
                ],
                event_identities=[],
                eligibility=[
                    eligibility("A1", "historical_not_current"),
                    eligibility("A2", "negative_assertion"),
                ],
                canonical_facts=[],
                scenarios=scenarios[doc_id],
            ))
            documents.append(doc)
            continue

        if recipe == "ho_production_planned_inv":
            # INVESTOR BRIEFING: planned future PRODUCES.
            text = (
                f"INVESTOR BRIEFING — FORWARD-LOOKING STATEMENT\n\n"
                f"{sup.name} disclosed that {fac.name} is scheduled to begin manufacturing "
                f"{item.name} in the second half of 2026, subject to board approval. "
                f"This represents a planned capacity expansion and has not yet commenced."
            )
            doc = Document(
                document_id=doc_id,
                document_type=DocumentType.SUPPLIER_ANNOUNCEMENT,
                title=f"Investor briefing — planned production",
                publication_date=pub,
                source_name="Generated Investor Desk",
                text=text,
            )
            scenarios[doc_id] = [S.S17_PLANNED_FUTURE_PRODUCTION.value]
            bundles.append(bundle_from_parts(
                document_id=doc_id,
                mentions=[
                    EntityMention(
                        mention_id="M1",
                        entity_type=MentionEntityType.FACILITY,
                        surface_form=fac.name,
                        evidence_spans=[span(text, fac.name, occurrence_index=0)],
                    ),
                    EntityMention(
                        mention_id="M2",
                        entity_type=MentionEntityType.ITEM,
                        surface_form=item.name,
                        evidence_spans=[span(text, item.name, occurrence_index=0)],
                    ),
                ],
                events=[],
                assertions=[make_assertion(
                    assertion_id="A1",
                    document_id=doc_id,
                    subject=mention_ref(MentionEntityType.FACILITY, "M1"),
                    predicate=Predicate.PRODUCES,
                    obj=mention_ref(MentionEntityType.ITEM, "M2"),
                    polarity=Polarity.POSITIVE,
                    modality=Modality.PLANNED,
                    temporal_scope=TemporalScope.FUTURE,
                    evidence_spans=[span(text, f"{fac.name} is scheduled to begin manufacturing {item.name} in the second half of 2026, subject to board approval.")],
                )],
                identities=[
                    identity("M1", MentionEntityType.FACILITY, "match", fac.id),
                    identity("M2", MentionEntityType.ITEM, "match", item.id),
                ],
                event_identities=[],
                eligibility=[eligibility("A1", "planned_or_conditional")],
                canonical_facts=[],
                scenarios=scenarios[doc_id],
            ))
            documents.append(doc)
            continue

        if recipe == "ho_ownership_conflict":
            # Logistics registry conflict.
            other_sup_ho = next(s for s in base.suppliers if s.id != fac.supplier_id)
            text = (
                f"Logistics Provider Registry — Facility Code {fac.id}\n\n"
                f"The registry lists {other_sup_ho.name} as the responsible party for {fac.name}. "
                f"This entry is inconsistent with purchase order records referencing a different operator."
            )
            doc = Document(
                document_id=doc_id,
                document_type=DocumentType.SUPPLIER_ANNOUNCEMENT,
                title=f"Registry conflict — {fac.city}",
                publication_date=pub,
                source_name="Generated Logistics Feed",
                text=text,
            )
            scenarios[doc_id] = [S.S35_OWNERSHIP_CONTRADICTION.value]
            bundles.append(bundle_from_parts(
                document_id=doc_id,
                mentions=[
                    EntityMention(
                        mention_id="M1",
                        entity_type=MentionEntityType.SUPPLIER,
                        surface_form=other_sup_ho.name,
                        evidence_spans=[span(text, other_sup_ho.name)],
                    ),
                    EntityMention(
                        mention_id="M2",
                        entity_type=MentionEntityType.FACILITY,
                        surface_form=fac.name,
                        evidence_spans=[span(text, fac.name, occurrence_index=0)],
                    ),
                ],
                events=[],
                assertions=[make_assertion(
                    assertion_id="A1",
                    document_id=doc_id,
                    subject=mention_ref(MentionEntityType.SUPPLIER, "M1"),
                    predicate=Predicate.OPERATES,
                    obj=mention_ref(MentionEntityType.FACILITY, "M2"),
                    polarity=Polarity.POSITIVE,
                    modality=Modality.ASSERTED,
                    temporal_scope=TemporalScope.CURRENT_AT_PUBLICATION,
                    evidence_spans=[span(text, f"{other_sup_ho.name} as the responsible party for {fac.name}.")],
                )],
                identities=[
                    identity("M1", MentionEntityType.SUPPLIER, "match", other_sup_ho.id),
                    identity("M2", MentionEntityType.FACILITY, "match", fac.id),
                ],
                event_identities=[],
                eligibility=[eligibility("A1", "conflicting_with_authoritative_source")],
                canonical_facts=[],
                scenarios=scenarios[doc_id],
            ))
            documents.append(doc)
            continue

        if recipe == "ho_ownership_ok":
            # Corporate profile: OPERATES + PRODUCES → 2 assertions.
            lt_how = 14 + doc_num % 9
            is_how_novel = (fac.id, item.id) not in base_produces_set
            final_set_how = {(p.facility_id, p.item_id) for p in final.produces}
            if is_how_novel and (fac.id, item.id) not in final_set_how:
                final = add_produces(final, facility_id=fac.id, item_id=item.id, lead_time_days=lt_how)
            text = (
                f"Corporate Profile — {sup.name}\n\n"
                f"{sup.name} owns and operates {fac.name} in {fac.city}. "
                f"The facility is listed as a producer of {item.name} "
                f"with a standard lead time of {lt_how} days."
            )
            doc = Document(
                document_id=doc_id,
                document_type=DocumentType.SUPPLIER_ANNOUNCEMENT,
                title=f"Corporate profile — {sup.name}",
                publication_date=pub,
                source_name="Generated Investor Desk",
                text=text,
            )
            how_disp = "eligible_novel_fact" if is_how_novel else "eligible_attribute_corroboration"
            scenarios[doc_id] = [S.S36_OWNERSHIP_CORROBORATION.value]
            how_facts = [CanonicalFactGold(
                fact_id="F1",
                predicate=Predicate.PRODUCES,
                subject_canonical_id=fac.id,
                object_canonical_id=item.id,
                relationship_attributes={"lead_time_days": lt_how},
                source_assertion_ids=["A2"],
                is_novel=is_how_novel,
            )]
            if is_how_novel:
                novel_fact_ids.append(f"{doc_id}:F1")
            else:
                corroboration_ids.append(f"{doc_id}:F1")
            bundles.append(bundle_from_parts(
                document_id=doc_id,
                mentions=[
                    EntityMention(
                        mention_id="M1",
                        entity_type=MentionEntityType.SUPPLIER,
                        surface_form=sup.name,
                        evidence_spans=[span(text, sup.name, occurrence_index=0)],
                    ),
                    EntityMention(
                        mention_id="M2",
                        entity_type=MentionEntityType.FACILITY,
                        surface_form=fac.name,
                        evidence_spans=[span(text, fac.name, occurrence_index=0)],
                    ),
                    EntityMention(
                        mention_id="M3",
                        entity_type=MentionEntityType.ITEM,
                        surface_form=item.name,
                        evidence_spans=[span(text, item.name, occurrence_index=0)],
                    ),
                ],
                events=[],
                assertions=[
                    make_assertion(
                        assertion_id="A1",
                        document_id=doc_id,
                        subject=mention_ref(MentionEntityType.SUPPLIER, "M1"),
                        predicate=Predicate.OPERATES,
                        obj=mention_ref(MentionEntityType.FACILITY, "M2"),
                        polarity=Polarity.POSITIVE,
                        modality=Modality.ASSERTED,
                        temporal_scope=TemporalScope.CURRENT_AT_PUBLICATION,
                        evidence_spans=[span(text, f"{sup.name} owns and operates {fac.name} in {fac.city}.")],
                    ),
                    make_assertion(
                        assertion_id="A2",
                        document_id=doc_id,
                        subject=mention_ref(MentionEntityType.FACILITY, "M2"),
                        predicate=Predicate.PRODUCES,
                        obj=mention_ref(MentionEntityType.ITEM, "M3"),
                        polarity=Polarity.POSITIVE,
                        modality=Modality.ASSERTED,
                        temporal_scope=TemporalScope.CURRENT_AT_PUBLICATION,
                        relationship_attributes={"lead_time_days": lt_how, "lead_time_status": "stated"},
                        evidence_spans=[span(text, f"The facility is listed as a producer of {item.name} with a standard lead time of {lt_how} days.")],
                    ),
                ],
                identities=[
                    identity("M1", MentionEntityType.SUPPLIER, "match", sup.id),
                    identity("M2", MentionEntityType.FACILITY, "match", fac.id),
                    identity("M3", MentionEntityType.ITEM, "match", item.id),
                ],
                event_identities=[],
                eligibility=[
                    eligibility("A1", "eligible_relationship_corroboration"),
                    eligibility("A2", how_disp),
                ],
                canonical_facts=how_facts,
                scenarios=scenarios[doc_id],
            ))
            documents.append(doc)
            continue

        if recipe == "ho_ambiguous_item":
            # Procurement query; ambiguous item — do not say "ambiguous in catalog".
            cand_ho = [base.items[0].id, base.items[1].id]
            text = (
                f"Procurement Query — {pub.isoformat()}\n\n"
                f"{fac.name} has listed Precision Bearing Unit as one of its production outputs. "
                f"Multiple internal part numbers share this description across our portfolio."
            )
            doc = Document(
                document_id=doc_id,
                document_type=DocumentType.SUPPLIER_ANNOUNCEMENT,
                title="Procurement query — ambiguous item",
                publication_date=pub,
                source_name="Generated Supplier Desk",
                text=text,
            )
            scenarios[doc_id] = [S.S31_AMBIGUOUS_ITEM_ALIAS.value]
            bundles.append(bundle_from_parts(
                document_id=doc_id,
                mentions=[
                    EntityMention(
                        mention_id="M1",
                        entity_type=MentionEntityType.FACILITY,
                        surface_form=fac.name,
                        evidence_spans=[span(text, fac.name)],
                    ),
                    EntityMention(
                        mention_id="M2",
                        entity_type=MentionEntityType.ITEM,
                        surface_form="Precision Bearing Unit",
                        evidence_spans=[span(text, "Precision Bearing Unit")],
                    ),
                ],
                events=[],
                assertions=[make_assertion(
                    assertion_id="A1",
                    document_id=doc_id,
                    subject=mention_ref(MentionEntityType.FACILITY, "M1"),
                    predicate=Predicate.PRODUCES,
                    obj=mention_ref(MentionEntityType.ITEM, "M2"),
                    polarity=Polarity.POSITIVE,
                    modality=Modality.ASSERTED,
                    temporal_scope=TemporalScope.CURRENT_AT_PUBLICATION,
                    relationship_attributes={"lead_time_status": "missing"},
                    evidence_spans=[span(text, f"{fac.name} has listed Precision Bearing Unit as one of its production outputs.")],
                )],
                identities=[
                    identity("M1", MentionEntityType.FACILITY, "match", fac.id),
                    identity("M2", MentionEntityType.ITEM, "ambiguous", candidates=cand_ho),
                ],
                event_identities=[],
                eligibility=[eligibility("A1", "ambiguous_entity")],
                canonical_facts=[],
                scenarios=scenarios[doc_id],
            ))
            documents.append(doc)
            continue

        if recipe == "ho_unknown_item":
            # Trade intelligence; unknown item — do not say "unknown in catalog".
            unknown_item_ho = f"MegaFlux Coupler Rev{doc_num}"
            text = (
                f"Trade Intelligence Report — {pub.isoformat()}\n\n"
                f"{fac.name} has been observed shipping units described as {unknown_item_ho}. "
                f"The nature and specification of this component are not currently on file."
            )
            doc = Document(
                document_id=doc_id,
                document_type=DocumentType.SUPPLIER_ANNOUNCEMENT,
                title="Trade intelligence — unrecognised item",
                publication_date=pub,
                source_name="Generated Trade Intelligence",
                text=text,
            )
            scenarios[doc_id] = [S.S30_UNKNOWN_ITEM.value]
            bundles.append(bundle_from_parts(
                document_id=doc_id,
                mentions=[
                    EntityMention(
                        mention_id="M1",
                        entity_type=MentionEntityType.FACILITY,
                        surface_form=fac.name,
                        evidence_spans=[span(text, fac.name)],
                    ),
                    EntityMention(
                        mention_id="M2",
                        entity_type=MentionEntityType.ITEM,
                        surface_form=unknown_item_ho,
                        evidence_spans=[span(text, unknown_item_ho)],
                    ),
                ],
                events=[],
                assertions=[make_assertion(
                    assertion_id="A1",
                    document_id=doc_id,
                    subject=mention_ref(MentionEntityType.FACILITY, "M1"),
                    predicate=Predicate.PRODUCES,
                    obj=mention_ref(MentionEntityType.ITEM, "M2"),
                    polarity=Polarity.POSITIVE,
                    modality=Modality.ASSERTED,
                    temporal_scope=TemporalScope.CURRENT_AT_PUBLICATION,
                    relationship_attributes={"lead_time_status": "missing"},
                    evidence_spans=[span(text, f"{fac.name} has been observed shipping units described as {unknown_item_ho}.")],
                )],
                identities=[
                    identity("M1", MentionEntityType.FACILITY, "match", fac.id),
                    identity("M2", MentionEntityType.ITEM, "no_match"),
                ],
                event_identities=[],
                eligibility=[eligibility("A1", "unresolved_entity")],
                canonical_facts=[],
                scenarios=scenarios[doc_id],
            ))
            documents.append(doc)
            continue

        if recipe == "ho_multi_event":
            # CONSOLIDATED ALERT: 2 separate incidents → 2 event assertions.
            inc_id_h1 = planned_canonical_incident_id(doc_id, "EV1")
            inc_id_h2 = planned_canonical_incident_id(doc_id, "EV2")
            text = (
                f"CONSOLIDATED ALERT — {pub.isoformat()}\n\n"
                f"Two separate incidents have been documented. "
                f"{fac.name} reported a power outage beginning {pub.isoformat()}. "
                f"Additionally, {fac_b.name} issued a disruption notice "
                f"citing a water supply failure on the same date."
            )
            doc = Document(
                document_id=doc_id,
                document_type=DocumentType.RISK_BULLETIN,
                title=f"Consolidated alert — {pub.isoformat()}",
                publication_date=pub,
                source_name="Generated Risk Wire",
                text=text,
            )
            final = add_incident(
                final,
                incident_id=inc_id_h1,
                incident_type=IncidentType.OUTAGE,
                start_date=pub,
                status=IncidentStatus.OPEN,
                facility_ids=[fac.id],
            )
            final = add_incident(
                final,
                incident_id=inc_id_h2,
                incident_type=IncidentType.OUTAGE,
                start_date=pub,
                status=IncidentStatus.OPEN,
                facility_ids=[fac_b.id],
            )
            scenarios[doc_id] = [S.S03_MULTIPLE_INCIDENTS.value, S.S02_INCIDENT_MULTI_FACILITY.value]
            bundles.append(bundle_from_parts(
                document_id=doc_id,
                mentions=[
                    EntityMention(
                        mention_id="M1",
                        entity_type=MentionEntityType.FACILITY,
                        surface_form=fac.name,
                        evidence_spans=[span(text, fac.name, occurrence_index=0)],
                    ),
                    EntityMention(
                        mention_id="M2",
                        entity_type=MentionEntityType.FACILITY,
                        surface_form=fac_b.name,
                        evidence_spans=[span(text, fac_b.name, occurrence_index=0)],
                    ),
                ],
                events=[
                    ExtractedIncident(
                        local_event_id="EV1",
                        event_type="outage",
                        event_description=f"Power outage at {fac.name}",
                        occurrence_date=pub,
                        reported_status="open",
                        evidence=[span(text, f"{fac.name} reported a power outage beginning {pub.isoformat()}.")],
                    ),
                    ExtractedIncident(
                        local_event_id="EV2",
                        event_type="outage",
                        event_description=f"Water supply failure at {fac_b.name}",
                        occurrence_date=pub,
                        reported_status="open",
                        evidence=[span(text, f"{fac_b.name} issued a disruption notice citing a water supply failure on the same date.")],
                    ),
                ],
                assertions=[
                    make_assertion(
                        assertion_id="A1",
                        document_id=doc_id,
                        subject=event_ref("EV1"),
                        predicate=Predicate.AFFECTS,
                        obj=mention_ref(MentionEntityType.FACILITY, "M1"),
                        polarity=Polarity.POSITIVE,
                        modality=Modality.ASSERTED,
                        temporal_scope=TemporalScope.HISTORICAL,
                        evidence_spans=[span(text, f"{fac.name} reported a power outage beginning {pub.isoformat()}.")],
                    ),
                    make_assertion(
                        assertion_id="A2",
                        document_id=doc_id,
                        subject=event_ref("EV2"),
                        predicate=Predicate.AFFECTS,
                        obj=mention_ref(MentionEntityType.FACILITY, "M2"),
                        polarity=Polarity.POSITIVE,
                        modality=Modality.ASSERTED,
                        temporal_scope=TemporalScope.HISTORICAL,
                        evidence_spans=[span(text, f"{fac_b.name} issued a disruption notice citing a water supply failure on the same date.")],
                    ),
                ],
                identities=[
                    identity("M1", MentionEntityType.FACILITY, "match", fac.id),
                    identity("M2", MentionEntityType.FACILITY, "match", fac_b.id),
                ],
                event_identities=[
                    event_identity(doc_id, "EV1"),
                    event_identity(doc_id, "EV2"),
                ],
                eligibility=[
                    eligibility("A1", "eligible_novel_fact"),
                    eligibility("A2", "eligible_novel_fact"),
                ],
                canonical_facts=[
                    CanonicalFactGold(
                        fact_id="F1",
                        predicate=Predicate.AFFECTS,
                        subject_canonical_id=inc_id_h1,
                        object_canonical_id=fac.id,
                        incident_attributes={"type": "outage", "start_date": pub.isoformat(), "status": "open"},
                        source_assertion_ids=["A1"],
                        is_novel=True,
                    ),
                    CanonicalFactGold(
                        fact_id="F2",
                        predicate=Predicate.AFFECTS,
                        subject_canonical_id=inc_id_h2,
                        object_canonical_id=fac_b.id,
                        incident_attributes={"type": "outage", "start_date": pub.isoformat(), "status": "open"},
                        source_assertion_ids=["A2"],
                        is_novel=True,
                    ),
                ],
                scenarios=scenarios[doc_id],
            ))
            novel_fact_ids.extend([f"{doc_id}:F1", f"{doc_id}:F2"])
            documents.append(doc)
            continue

        if recipe == "ho_reported_stance":
            # Reported PRODUCES with single attribution.
            lt_hrs = 10 + doc_num % 7
            is_hrs_novel = (fac.id, item.id) not in base_produces_set
            final_set_hrs = {(p.facility_id, p.item_id) for p in final.produces}
            if is_hrs_novel and (fac.id, item.id) not in final_set_hrs:
                final = add_produces(final, facility_id=fac.id, item_id=item.id, lead_time_days=lt_hrs)
            text = (
                f"As reported by {sup.name}, {fac.name} produces {item.name} "
                f"with an average lead time of {lt_hrs} days. "
                f"The report has not been independently audited."
            )
            doc = Document(
                document_id=doc_id,
                document_type=DocumentType.SUPPLIER_ANNOUNCEMENT,
                title=f"Reported production — {item.name}",
                publication_date=pub,
                source_name="Generated Supplier Desk",
                text=text,
            )
            hrs_disp = "eligible_novel_fact" if is_hrs_novel else "eligible_attribute_corroboration"
            scenarios[doc_id] = [S.S14_CORROBORATED_PRODUCTION.value]
            hrs_facts = [CanonicalFactGold(
                fact_id="F1",
                predicate=Predicate.PRODUCES,
                subject_canonical_id=fac.id,
                object_canonical_id=item.id,
                relationship_attributes={"lead_time_days": lt_hrs},
                source_assertion_ids=["A1"],
                is_novel=is_hrs_novel,
            )]
            if is_hrs_novel:
                novel_fact_ids.append(f"{doc_id}:F1")
            else:
                corroboration_ids.append(f"{doc_id}:F1")
            bundles.append(bundle_from_parts(
                document_id=doc_id,
                mentions=[
                    EntityMention(
                        mention_id="M1",
                        entity_type=MentionEntityType.FACILITY,
                        surface_form=fac.name,
                        evidence_spans=[span(text, fac.name, occurrence_index=0)],
                    ),
                    EntityMention(
                        mention_id="M2",
                        entity_type=MentionEntityType.ITEM,
                        surface_form=item.name,
                        evidence_spans=[span(text, item.name, occurrence_index=0)],
                    ),
                ],
                events=[],
                assertions=[make_assertion(
                    assertion_id="A1",
                    document_id=doc_id,
                    subject=mention_ref(MentionEntityType.FACILITY, "M1"),
                    predicate=Predicate.PRODUCES,
                    obj=mention_ref(MentionEntityType.ITEM, "M2"),
                    polarity=Polarity.POSITIVE,
                    modality=Modality.ASSERTED,
                    temporal_scope=TemporalScope.CURRENT_AT_PUBLICATION,
                    relationship_attributes={"lead_time_days": lt_hrs, "lead_time_status": "stated"},
                    source_stance="reported",
                    attributed_to=sup.id,
                    stance_evidence_spans=[span(text, f"As reported by {sup.name}")],
                    evidence_spans=[span(text, f"{fac.name} produces {item.name} with an average lead time of {lt_hrs} days.")],
                )],
                identities=[
                    identity("M1", MentionEntityType.FACILITY, "match", fac.id),
                    identity("M2", MentionEntityType.ITEM, "match", item.id),
                ],
                event_identities=[],
                eligibility=[eligibility("A1", hrs_disp)],
                canonical_facts=hrs_facts,
                scenarios=scenarios[doc_id],
            ))
            documents.append(doc)
            continue

        if recipe == "ho_rejected_stance":
            # Rejected OPERATES claim with explicit dismissal language.
            other_sup_hr = next(s for s in base.suppliers if s.id != fac.supplier_id)
            text = (
                f"An unverified directory entry attributes {fac.name} to {other_sup_hr.name}. "
                f"Our verification process determined this attribution to be erroneous "
                f"and it has been formally withdrawn."
            )
            doc = Document(
                document_id=doc_id,
                document_type=DocumentType.SUPPLIER_ANNOUNCEMENT,
                title=f"Withdrawn attribution — {fac.city}",
                publication_date=pub,
                source_name="Generated Directory Feed",
                text=text,
            )
            scenarios[doc_id] = [S.S35_OWNERSHIP_CONTRADICTION.value]
            bundles.append(bundle_from_parts(
                document_id=doc_id,
                mentions=[
                    EntityMention(
                        mention_id="M1",
                        entity_type=MentionEntityType.SUPPLIER,
                        surface_form=other_sup_hr.name,
                        evidence_spans=[span(text, other_sup_hr.name)],
                    ),
                    EntityMention(
                        mention_id="M2",
                        entity_type=MentionEntityType.FACILITY,
                        surface_form=fac.name,
                        evidence_spans=[span(text, fac.name)],
                    ),
                ],
                events=[],
                assertions=[make_assertion(
                    assertion_id="A1",
                    document_id=doc_id,
                    subject=mention_ref(MentionEntityType.SUPPLIER, "M1"),
                    predicate=Predicate.OPERATES,
                    obj=mention_ref(MentionEntityType.FACILITY, "M2"),
                    polarity=Polarity.POSITIVE,
                    modality=Modality.ASSERTED,
                    temporal_scope=TemporalScope.CURRENT_AT_PUBLICATION,
                    source_stance="rejected",
                    attributed_to=other_sup_hr.id,
                    stance_evidence_spans=[span(text, "this attribution to be erroneous and it has been formally withdrawn.")],
                    evidence_spans=[span(text, f"attributes {fac.name} to {other_sup_hr.name}.")],
                )],
                identities=[
                    identity("M1", MentionEntityType.SUPPLIER, "match", other_sup_hr.id),
                    identity("M2", MentionEntityType.FACILITY, "match", fac.id),
                ],
                event_identities=[],
                eligibility=[eligibility("A1", "rejected_or_unendorsed")],
                canonical_facts=[],
                scenarios=scenarios[doc_id],
            ))
            documents.append(doc)
            continue

        if recipe == "ho_possible_only_prod":
            # Market intelligence; possible PRODUCES ("may", no if-condition).
            text = (
                f"Market intelligence suggests {fac.name} may produce {item_b.name} "
                f"as part of an ongoing facility assessment. "
                f"No formal production record has been established as of {pub.isoformat()}."
            )
            doc = Document(
                document_id=doc_id,
                document_type=DocumentType.SUPPLIER_ANNOUNCEMENT,
                title=f"Market intelligence — possible production",
                publication_date=pub,
                source_name="Generated Trade Intelligence",
                text=text,
            )
            scenarios[doc_id] = [S.S18_CONDITIONAL_PRODUCTION.value]
            bundles.append(bundle_from_parts(
                document_id=doc_id,
                mentions=[
                    EntityMention(
                        mention_id="M1",
                        entity_type=MentionEntityType.FACILITY,
                        surface_form=fac.name,
                        evidence_spans=[span(text, fac.name, occurrence_index=0)],
                    ),
                    EntityMention(
                        mention_id="M2",
                        entity_type=MentionEntityType.ITEM,
                        surface_form=item_b.name,
                        evidence_spans=[span(text, item_b.name, occurrence_index=0)],
                    ),
                ],
                events=[],
                assertions=[make_assertion(
                    assertion_id="A1",
                    document_id=doc_id,
                    subject=mention_ref(MentionEntityType.FACILITY, "M1"),
                    predicate=Predicate.PRODUCES,
                    obj=mention_ref(MentionEntityType.ITEM, "M2"),
                    polarity=Polarity.POSITIVE,
                    modality=Modality.POSSIBLE,
                    temporal_scope=TemporalScope.FUTURE,
                    evidence_spans=[span(text, f"{fac.name} may produce {item_b.name} as part of an ongoing facility assessment.")],
                )],
                identities=[
                    identity("M1", MentionEntityType.FACILITY, "match", fac.id),
                    identity("M2", MentionEntityType.ITEM, "match", item_b.id),
                ],
                event_identities=[],
                eligibility=[eligibility("A1", "possible_only")],
                canonical_facts=[],
                scenarios=scenarios[doc_id],
            ))
            documents.append(doc)
            continue

        if recipe == "ho_multi_span":
            # RISK ASSESSMENT: explicit 2-span evidence for a single AFFECTS assertion.
            inc_id = planned_canonical_incident_id(doc_id, "EV1")
            text = (
                f"RISK ASSESSMENT — {fac.city}\n\n"
                f"{fac.name} declared force majeure on {pub.isoformat()}. "
                f"The declaration confirmed operational suspension. "
                f"All pending shipments from {fac.name} have been placed on hold."
            )
            doc = Document(
                document_id=doc_id,
                document_type=DocumentType.RISK_BULLETIN,
                title=f"Risk assessment — {fac.city}",
                publication_date=pub,
                source_name="Generated Risk Wire",
                text=text,
            )
            final = add_incident(
                final,
                incident_id=inc_id,
                incident_type=IncidentType.OUTAGE,
                start_date=pub,
                status=IncidentStatus.OPEN,
                facility_ids=[fac.id],
            )
            scenarios[doc_id] = [
                S.S01_SINGLE_INCIDENT_ONE_FACILITY.value,
                S.S37_MULTI_SPAN_EVIDENCE.value,
            ]
            bundles.append(bundle_from_parts(
                document_id=doc_id,
                mentions=[EntityMention(
                    mention_id="M1",
                    entity_type=MentionEntityType.FACILITY,
                    surface_form=fac.name,
                    evidence_spans=[span(text, fac.name, occurrence_index=0)],
                )],
                events=[ExtractedIncident(
                    local_event_id="EV1",
                    event_type="outage",
                    event_description=f"Force majeure at {fac.name}",
                    occurrence_date=pub,
                    reported_status="open",
                    evidence=[span(text, f"{fac.name} declared force majeure on {pub.isoformat()}.")],
                )],
                assertions=[make_assertion(
                    assertion_id="A1",
                    document_id=doc_id,
                    subject=event_ref("EV1"),
                    predicate=Predicate.AFFECTS,
                    obj=mention_ref(MentionEntityType.FACILITY, "M1"),
                    polarity=Polarity.POSITIVE,
                    modality=Modality.ASSERTED,
                    temporal_scope=TemporalScope.CURRENT_AT_PUBLICATION,
                    evidence_spans=[
                        span(text, f"{fac.name} declared force majeure on {pub.isoformat()}."),
                        span(text, "The declaration confirmed operational suspension."),
                    ],
                )],
                identities=[identity("M1", MentionEntityType.FACILITY, "match", fac.id)],
                event_identities=[event_identity(doc_id, "EV1")],
                eligibility=[eligibility("A1", "eligible_novel_fact")],
                canonical_facts=[CanonicalFactGold(
                    fact_id="F1",
                    predicate=Predicate.AFFECTS,
                    subject_canonical_id=inc_id,
                    object_canonical_id=fac.id,
                    incident_attributes={"type": "outage", "start_date": pub.isoformat(), "status": "open"},
                    source_assertion_ids=["A1"],
                    is_novel=True,
                )],
                scenarios=scenarios[doc_id],
            ))
            novel_fact_ids.append(f"{doc_id}:F1")
            documents.append(doc)
            continue

        if recipe == "ho_empty":
            week_num = pub.isocalendar()[1]
            text = (
                f"WEEKLY MARKET SUMMARY — Week {week_num}, {pub.year}\n\n"
                f"Global freight indices remained stable. "
                f"No facility-level disruptions were recorded in the monitored network. "
                f"Ref: {doc_id}."
            )
            doc = Document(
                document_id=doc_id,
                document_type=DocumentType.RISK_BULLETIN,
                title=f"Weekly market summary — week {week_num}",
                publication_date=pub,
                source_name="Generated Logistics Feed",
                text=text,
            )
            scenarios[doc_id] = [S.S40_NO_IN_SCOPE_ASSERTIONS.value]
            bundles.append(bundle_from_parts(
                document_id=doc_id, mentions=[], events=[], assertions=[],
                identities=[], event_identities=[], eligibility=[],
                canonical_facts=[], scenarios=scenarios[doc_id],
            ))
            documents.append(doc)
            continue

        # -------------------------------------------------------------------
        # Fallback (should not be reached if recipe lists are exhaustive)
        # -------------------------------------------------------------------
        text = f"Administrative note {doc_id}: no in-scope supply-chain assertions."
        doc = Document(
            document_id=doc_id,
            document_type=DocumentType.RISK_BULLETIN,
            title=f"Fallback note {doc_id}",
            publication_date=pub,
            source_name="Generated Logistics Feed",
            text=text,
        )
        scenarios[doc_id] = [S.S40_NO_IN_SCOPE_ASSERTIONS.value]
        bundles.append(bundle_from_parts(
            document_id=doc_id, mentions=[], events=[], assertions=[],
            identities=[], event_identities=[], eligibility=[],
            canonical_facts=[], scenarios=scenarios[doc_id],
        ))
        documents.append(doc)

    # -----------------------------------------------------------------------
    # Validation and artifact writing
    # -----------------------------------------------------------------------

    validate_dataset(base).raise_if_invalid()
    validate_dataset(final).raise_if_invalid()

    catalog = default_item_catalog(
        partition,
        base,
        ambiguous={
            "Precision Sensor": [base.items[0].id, base.items[1].id],
            "Precision Bearing Unit": [base.items[0].id, base.items[1].id],
        },
    )
    graph_bundle = PartitionGraphBundle(
        partition=partition,
        base_dataset_version=f"m3.1-{partition}-base-1.0",
        final_dataset_version=f"m3.1-{partition}-final-1.0",
        novel_fact_ids=novel_fact_ids,
        corroboration_fact_ids=corroboration_ids,
        downstream_expectations=downstream,
    )

    # Ensure unique document texts when recipe cycles reuse entity combinations.
    uniquified: list[Document] = []
    for doc in documents:
        marker = f" Filing id {doc.document_id}."
        if marker not in doc.text:
            uniquified.append(
                Document(
                    document_id=doc.document_id,
                    document_type=doc.document_type,
                    title=doc.title,
                    publication_date=doc.publication_date,
                    source_name=doc.source_name,
                    language=doc.language,
                    text=doc.text.rstrip() + marker,
                )
            )
        else:
            uniquified.append(doc)
    documents = uniquified

    write_partition_artifacts(
        partition_dir=root,
        partition=partition,
        corpus_version=CORPUS_VERSION,
        annotation_version=ANNOTATION_VERSION,
        benchmark_as_of_date=BENCHMARK_AS_OF_DATE,
        base_dataset_version=f"m3.1-{partition}-base-1.0",
        generation_seed=seed,
        documents=documents,
        bundles=bundles,
        base_graph=base,
        final_graph=final,
        item_catalog=catalog,
        graph_bundle=graph_bundle,
        scenario_by_doc=scenarios,
        notes=(
            f"Linguistically-diverse {partition} corpus with disjoint {prefix}* identity namespace. "
            f"DEV uses {len(_dev_recipes())}-recipe ops-memo/announcement family; "
            f"HELDOUT uses {len(_heldout_recipes())}-recipe newswire/regulatory/investor family. "
            "Held-out texts must not be inspected for M3.2/M3.3 development."
        ),
    )
    return root
