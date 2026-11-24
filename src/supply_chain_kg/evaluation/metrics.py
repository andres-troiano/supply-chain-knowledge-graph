"""Entity resolution, graph reconstruction, and downstream evaluation metrics.

Metric definitions (link-level ER)
---------------------------------
- True positive (TP): accepted link to the correct canonical identity.
- False positive (FP): accepted link to an incorrect identity, including
  accepted links for records with no valid counterpart.
- False negative (FN): resolvable record not correctly linked (missed or wrong).
  An incorrect accepted link for a resolvable record counts as both FP and FN.

Scores are not treated as probabilities.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import asdict, dataclass, field

from supply_chain_kg.entity_resolution.models import (
    DecisionStatus,
    EntityType,
    ResolutionBundle,
)
from supply_chain_kg.evaluation.ground_truth import EvaluationGroundTruth, RelationshipFact
from supply_chain_kg.evaluation.reference_graph import (
    alternative_sources,
    customer_exposure,
    evidence_path_key,
    pending_order_exposure,
    single_source_items,
)
from supply_chain_kg.integration.reconstruction import ReconstructionResult
from supply_chain_kg.models import Dataset


def _safe_div(num: float, den: float) -> float | None:
    if den == 0:
        return None
    return num / den


def _f1(precision: float | None, recall: float | None) -> float | None:
    if precision is None or recall is None:
        return None
    if precision + recall == 0:
        return 0.0
    return 2 * precision * recall / (precision + recall)


@dataclass
class EntityMetrics:
    entity_type: str
    n_records: int
    n_resolvable: int
    n_no_match: int
    candidate_recall_at_1: float | None
    top1_accuracy: float | None
    accepted_precision: float | None
    accepted_recall: float | None
    accepted_f1: float | None
    acceptance_coverage: float | None
    ambiguous_rate: float | None
    unresolved_rate: float | None
    no_match_false_accept_rate: float | None
    tp: int = 0
    fp: int = 0
    fn: int = 0
    by_difficulty: dict[str, dict[str, float | int | None]] = field(default_factory=dict)


def evaluate_entity_resolution(
    bundle: ResolutionBundle,
    ground_truth: EvaluationGroundTruth,
    *,
    ranked_top1: dict[tuple[str, str, str], str | None] | None = None,
) -> list[EntityMetrics]:
    """Compute ER metrics overall and per entity type.

    ``ranked_top1`` optional map source_key -> top candidate id for recall@1 /
    top-1 accuracy among resolvable records (defaults to decision top candidate).

    ``candidate_recall_at_1`` measures whether the correct canonical id is the
    top-ranked candidate under the method's exhaustive type-compatible
    comparison. It is not an independent blocking / candidate-generation recall
    metric.
    """
    lookup = ground_truth.mapping_lookup()
    difficulty = {
        (m.source_system.value, m.entity_type.value, m.source_record_id): m.difficulty_labels
        for m in ground_truth.identity_mappings
    }

    results: list[EntityMetrics] = []
    for entity_type in [None, EntityType.SUPPLIER, EntityType.FACILITY]:
        decisions = [
            d
            for d in bundle.decisions
            if entity_type is None or d.entity_type == entity_type
        ]
        tp = fp = fn = 0
        resolvable = 0
        no_match = 0
        accepted = 0
        ambiguous = 0
        unresolved = 0
        top1_correct = 0
        no_match_accepted = 0
        diff_stats: dict[str, dict[str, int]] = defaultdict(
            lambda: {"tp": 0, "fp": 0, "fn": 0, "n": 0, "accepted": 0}
        )

        for d in decisions:
            key = (d.source_system.value, d.entity_type.value, d.source_record_id)
            true_id = lookup.get(key, None)
            labels = difficulty.get(key, [])
            if key not in lookup:
                # Fixture incompleteness; skip from denominators
                continue

            is_resolvable = true_id is not None
            if is_resolvable:
                resolvable += 1
            else:
                no_match += 1

            for lab in labels or ["unlabeled"]:
                diff_stats[lab]["n"] += 1

            top1 = None
            if ranked_top1 is not None:
                top1 = ranked_top1.get(key)
            else:
                top1 = d.top_candidate_id
            if is_resolvable and top1 == true_id:
                top1_correct += 1

            if d.decision_status == DecisionStatus.ACCEPTED:
                accepted += 1
                for lab in labels or ["unlabeled"]:
                    diff_stats[lab]["accepted"] += 1
                if d.accepted_canonical_id == true_id and true_id is not None:
                    tp += 1
                    for lab in labels or ["unlabeled"]:
                        diff_stats[lab]["tp"] += 1
                else:
                    fp += 1
                    for lab in labels or ["unlabeled"]:
                        diff_stats[lab]["fp"] += 1
                    if is_resolvable:
                        fn += 1
                        for lab in labels or ["unlabeled"]:
                            diff_stats[lab]["fn"] += 1
                    else:
                        no_match_accepted += 1
            elif d.decision_status == DecisionStatus.AMBIGUOUS:
                ambiguous += 1
                if is_resolvable:
                    fn += 1
                    for lab in labels or ["unlabeled"]:
                        diff_stats[lab]["fn"] += 1
            else:
                unresolved += 1
                if is_resolvable:
                    fn += 1
                    for lab in labels or ["unlabeled"]:
                        diff_stats[lab]["fn"] += 1

        n = len(decisions)
        precision = _safe_div(tp, tp + fp)
        recall = _safe_div(tp, tp + fn)
        by_diff = {}
        for lab, st in sorted(diff_stats.items()):
            p = _safe_div(st["tp"], st["tp"] + st["fp"])
            r = _safe_div(st["tp"], st["tp"] + st["fn"])
            by_diff[lab] = {
                **st,
                "precision": p,
                "recall": r,
                "f1": _f1(p, r),
            }

        results.append(
            EntityMetrics(
                entity_type="overall" if entity_type is None else entity_type.value,
                n_records=n,
                n_resolvable=resolvable,
                n_no_match=no_match,
                candidate_recall_at_1=_safe_div(top1_correct, resolvable),
                top1_accuracy=_safe_div(top1_correct, resolvable),
                accepted_precision=precision,
                accepted_recall=recall,
                accepted_f1=_f1(precision, recall),
                acceptance_coverage=_safe_div(accepted, n),
                ambiguous_rate=_safe_div(ambiguous, n),
                unresolved_rate=_safe_div(unresolved, n),
                no_match_false_accept_rate=_safe_div(no_match_accepted, no_match),
                tp=tp,
                fp=fp,
                fn=fn,
                by_difficulty=by_diff,
            )
        )
    return results


def _rel_key(fact: RelationshipFact) -> tuple:
    return (
        fact.relationship_type,
        fact.start_label,
        fact.start_id,
        fact.end_label,
        fact.end_id,
    )


def dataset_relationship_facts(dataset: Dataset) -> list[RelationshipFact]:
    facts: list[RelationshipFact] = []
    for f in dataset.facilities:
        facts.append(
            RelationshipFact(
                relationship_type="OPERATES",
                start_label="Supplier",
                start_id=f.supplier_id,
                end_label="Facility",
                end_id=f.id,
                source_origin="reconstructed",
            )
        )
    for r in dataset.produces:
        facts.append(
            RelationshipFact(
                relationship_type="PRODUCES",
                start_label="Facility",
                start_id=r.facility_id,
                end_label="Item",
                end_id=r.item_id,
                properties={"lead_time_days": r.lead_time_days},
                source_origin="reconstructed",
                depends_on_er=True,
            )
        )
    for r in dataset.used_in:
        facts.append(
            RelationshipFact(
                relationship_type="USED_IN",
                start_label="Item",
                start_id=r.constituent_item_id,
                end_label="Item",
                end_id=r.parent_item_id,
                properties={"quantity": r.quantity},
                source_origin="reconstructed",
            )
        )
    for o in dataset.orders:
        facts.append(
            RelationshipFact(
                relationship_type="PLACES",
                start_label="Customer",
                start_id=o.customer_id,
                end_label="Order",
                end_id=o.id,
                source_origin="reconstructed",
            )
        )
    for r in dataset.order_items:
        facts.append(
            RelationshipFact(
                relationship_type="REQUIRED_BY",
                start_label="Item",
                start_id=r.item_id,
                end_label="Order",
                end_id=r.order_id,
                properties={"quantity": r.quantity},
                source_origin="reconstructed",
            )
        )
    for r in dataset.incident_facilities:
        facts.append(
            RelationshipFact(
                relationship_type="AFFECTS",
                start_label="Incident",
                start_id=r.incident_id,
                end_label="Facility",
                end_id=r.facility_id,
                source_origin="reconstructed",
                depends_on_er=True,
            )
        )
    return facts


@dataclass
class GraphMetrics:
    scope: str
    precision: float | None
    recall: float | None
    f1: float | None
    tp: int
    fp: int
    fn: int
    node_coverage: float | None
    unresolved_relationship_count: int
    quarantined_conflict_count: int


def evaluate_graph_reconstruction(
    reconstructed: ReconstructionResult,
    ground_truth: EvaluationGroundTruth,
) -> list[GraphMetrics]:
    pred_facts = dataset_relationship_facts(reconstructed.dataset)
    gold_facts = ground_truth.in_scope_relationships
    pred_keys = {_rel_key(f) for f in pred_facts}
    gold_keys = {_rel_key(f) for f in gold_facts}

    def pack(scope: str, gold: set, pred: set) -> GraphMetrics:
        tp = len(gold & pred)
        fp = len(pred - gold)
        fn = len(gold - pred)
        p = _safe_div(tp, tp + fp)
        r = _safe_div(tp, tp + fn)
        return GraphMetrics(
            scope=scope,
            precision=p,
            recall=r,
            f1=_f1(p, r),
            tp=tp,
            fp=fp,
            fn=fn,
            node_coverage=None,
            unresolved_relationship_count=len(reconstructed.quarantined),
            quarantined_conflict_count=len(reconstructed.ownership_conflicts),
        )

    metrics = [pack("overall", gold_keys, pred_keys)]
    for rel_type in ["OPERATES", "PRODUCES", "USED_IN", "REQUIRED_BY", "PLACES", "AFFECTS"]:
        g = {k for k in gold_keys if k[0] == rel_type}
        p = {k for k in pred_keys if k[0] == rel_type}
        metrics.append(pack(rel_type, g, p))

    er_gold = {_rel_key(f) for f in gold_facts if f.depends_on_er}
    er_pred = {_rel_key(f) for f in pred_facts if f.relationship_type in {"PRODUCES", "AFFECTS"}}
    metrics.append(pack("er_dependent", er_gold, er_pred))
    non_er_gold = {_rel_key(f) for f in gold_facts if not f.depends_on_er}
    non_er_pred = {
        _rel_key(f)
        for f in pred_facts
        if f.relationship_type not in {"PRODUCES", "AFFECTS"}
    }
    metrics.append(pack("erp_deterministic", non_er_gold, non_er_pred))

    # Node coverage: fraction of reference entity ids present
    ref = ground_truth.reference_dataset
    pred = reconstructed.dataset
    ref_nodes = (
        {("Supplier", s.id) for s in ref.suppliers}
        | {("Facility", f.id) for f in ref.facilities}
        | {("Item", i.id) for i in ref.items}
        | {("Customer", c.id) for c in ref.customers}
        | {("Order", o.id) for o in ref.orders}
        | {("Incident", i.id) for i in ref.incidents}
    )
    pred_nodes = (
        {("Supplier", s.id) for s in pred.suppliers}
        | {("Facility", f.id) for f in pred.facilities}
        | {("Item", i.id) for i in pred.items}
        | {("Customer", c.id) for c in pred.customers}
        | {("Order", o.id) for o in pred.orders}
        | {("Incident", i.id) for i in pred.incidents}
    )
    coverage = _safe_div(len(ref_nodes & pred_nodes), len(ref_nodes))
    metrics[0].node_coverage = coverage
    return metrics


@dataclass
class DownstreamIncidentMetrics:
    incident_id: str
    available: bool
    partial_facilities: bool
    order_precision: float | None
    order_recall: float | None
    order_f1: float | None
    customer_precision: float | None
    customer_recall: float | None
    customer_f1: float | None
    evidence_precision: float | None
    evidence_recall: float | None
    evidence_f1: float | None
    alt_precision: float | None
    alt_recall: float | None
    false_exposed_orders: int
    missed_exposed_orders: int


@dataclass
class DownstreamSummary:
    incidents: list[DownstreamIncidentMetrics]
    micro_order_f1: float | None
    macro_order_f1: float | None
    micro_customer_f1: float | None
    macro_customer_f1: float | None
    micro_evidence_f1: float | None
    single_source_precision: float | None
    single_source_recall: float | None
    single_source_f1: float | None
    incident_availability: float | None
    query_availability: float | None
    micro_alt_precision: float | None = None
    micro_alt_recall: float | None = None
    micro_alt_f1: float | None = None
    no_known_alt_precision: float | None = None
    no_known_alt_recall: float | None = None
    no_known_alt_f1: float | None = None
    missing_incident_count: int = 0
    partial_incident_count: int = 0
    directly_exposed_item_precision: float | None = None
    directly_exposed_item_recall: float | None = None
    directly_exposed_item_f1: float | None = None


def _set_prf(pred: set, gold: set) -> tuple[float | None, float | None, float | None, int, int]:
    tp = len(pred & gold)
    fp = len(pred - gold)
    fn = len(gold - pred)
    p = _safe_div(tp, tp + fp)
    r = _safe_div(tp, tp + fn)
    return p, r, _f1(p, r), fp, fn


def evaluate_downstream(
    reconstructed: ReconstructionResult,
    ground_truth: EvaluationGroundTruth,
    *,
    max_depth: int = 10,
) -> DownstreamSummary:
    ref = ground_truth.reference_dataset
    pred = reconstructed.dataset
    incomplete = set(reconstructed.incomplete_incidents)
    pred_incident_ids = {i.id for i in pred.incidents}
    ref_incident_ids = [i.id for i in ref.incidents]

    incident_metrics: list[DownstreamIncidentMetrics] = []
    sum_tp_o = sum_fp_o = sum_fn_o = 0
    sum_tp_c = sum_fp_c = sum_fn_c = 0
    sum_tp_e = sum_fp_e = sum_fn_e = 0
    sum_tp_a = sum_fp_a = sum_fn_a = 0
    gold_no_alt: set[str] = set()
    pred_no_alt: set[str] = set()
    gold_direct_items: set[str] = set()
    pred_direct_items: set[str] = set()
    order_f1s: list[float] = []
    customer_f1s: list[float] = []

    for incident_id in ref_incident_ids:
        gold_orders = set(pending_order_exposure(ref, incident_id, max_depth))
        gold_customers, gold_paths = customer_exposure(ref, incident_id, max_depth)
        gold_customers_set = set(gold_customers)
        gold_path_keys = {evidence_path_key(p) for p in gold_paths}
        gold_alts = alternative_sources(ref, incident_id)
        gold_alt_pairs = {
            (item, fac) for item, facs in gold_alts.items() for fac in facs
        }
        gold_direct = set(gold_alts)
        gold_direct_items |= gold_direct
        gold_no_alt |= {item for item, facs in gold_alts.items() if not facs}

        available = incident_id in pred_incident_ids
        partial = incident_id in incomplete

        if not available:
            # Missing incident => all expected exposures are misses
            p_o, r_o, f_o = None, 0.0 if gold_orders else None, 0.0 if gold_orders else None
            p_c, r_c, f_c = None, 0.0 if gold_customers_set else None, 0.0 if gold_customers_set else None
            p_e, r_e, f_e = None, 0.0 if gold_path_keys else None, 0.0 if gold_path_keys else None
            p_a, r_a = None, 0.0 if gold_alt_pairs else None
            false_o, missed_o = 0, len(gold_orders)
            if gold_orders:
                sum_fn_o += len(gold_orders)
            if gold_customers_set:
                sum_fn_c += len(gold_customers_set)
            if gold_path_keys:
                sum_fn_e += len(gold_path_keys)
            sum_fn_a += len(gold_alt_pairs)
            incident_metrics.append(
                DownstreamIncidentMetrics(
                    incident_id=incident_id,
                    available=False,
                    partial_facilities=partial,
                    order_precision=p_o,
                    order_recall=r_o,
                    order_f1=f_o,
                    customer_precision=p_c,
                    customer_recall=r_c,
                    customer_f1=f_c,
                    evidence_precision=p_e,
                    evidence_recall=r_e,
                    evidence_f1=f_e,
                    alt_precision=p_a,
                    alt_recall=r_a,
                    false_exposed_orders=false_o,
                    missed_exposed_orders=missed_o,
                )
            )
            continue

        pred_orders = set(pending_order_exposure(pred, incident_id, max_depth))
        pred_customers, pred_paths = customer_exposure(pred, incident_id, max_depth)
        pred_customers_set = set(pred_customers)
        pred_path_keys = {evidence_path_key(p) for p in pred_paths}
        pred_alts = alternative_sources(pred, incident_id)
        pred_alt_pairs = {
            (item, fac) for item, facs in pred_alts.items() for fac in facs
        }
        pred_direct_items |= set(pred_alts)
        pred_no_alt |= {item for item, facs in pred_alts.items() if not facs}

        p_o, r_o, f_o, fp_o, fn_o = _set_prf(pred_orders, gold_orders)
        p_c, r_c, f_c, fp_c, fn_c = _set_prf(pred_customers_set, gold_customers_set)
        p_e, r_e, f_e, fp_e, fn_e = _set_prf(pred_path_keys, gold_path_keys)
        p_a, r_a, _, fp_a, fn_a = _set_prf(pred_alt_pairs, gold_alt_pairs)

        sum_tp_o += len(pred_orders & gold_orders)
        sum_fp_o += fp_o
        sum_fn_o += fn_o
        sum_tp_c += len(pred_customers_set & gold_customers_set)
        sum_fp_c += fp_c
        sum_fn_c += fn_c
        sum_tp_e += len(pred_path_keys & gold_path_keys)
        sum_fp_e += fp_e
        sum_fn_e += fn_e
        sum_tp_a += len(pred_alt_pairs & gold_alt_pairs)
        sum_fp_a += fp_a
        sum_fn_a += fn_a
        if f_o is not None:
            order_f1s.append(f_o)
        if f_c is not None:
            customer_f1s.append(f_c)

        incident_metrics.append(
            DownstreamIncidentMetrics(
                incident_id=incident_id,
                available=True,
                partial_facilities=partial,
                order_precision=p_o,
                order_recall=r_o,
                order_f1=f_o,
                customer_precision=p_c,
                customer_recall=r_c,
                customer_f1=f_c,
                evidence_precision=p_e,
                evidence_recall=r_e,
                evidence_f1=f_e,
                alt_precision=p_a,
                alt_recall=r_a,
                false_exposed_orders=fp_o,
                missed_exposed_orders=fn_o,
            )
        )

    gold_ss = set(single_source_items(ref))
    pred_ss = set(single_source_items(pred))
    p_ss, r_ss, f_ss, _, _ = _set_prf(pred_ss, gold_ss)
    p_direct, r_direct, f_direct, _, _ = _set_prf(pred_direct_items, gold_direct_items)
    p_no_alt, r_no_alt, f_no_alt, _, _ = _set_prf(pred_no_alt, gold_no_alt)

    def _micro_f1(tp: int, fp: int, fn: int) -> float | None:
        # No gold and no predictions => undefined. Predictions absent but gold
        # present => F1 = 0. Standard precision undefined (no preds) still
        # yields F1 0 when recall is 0 with positive support.
        if tp + fp + fn == 0:
            return None
        precision = _safe_div(tp, tp + fp)
        recall = _safe_div(tp, tp + fn)
        if recall == 0.0 and fn > 0:
            return 0.0
        return _f1(precision, recall)

    micro_order_f1 = _micro_f1(sum_tp_o, sum_fp_o, sum_fn_o)
    micro_customer_f1 = _micro_f1(sum_tp_c, sum_fp_c, sum_fn_c)
    micro_evidence_f1 = _micro_f1(sum_tp_e, sum_fp_e, sum_fn_e)
    micro_alt_p = _safe_div(sum_tp_a, sum_tp_a + sum_fp_a)
    micro_alt_r = _safe_div(sum_tp_a, sum_tp_a + sum_fn_a)
    micro_alt_f1 = _micro_f1(sum_tp_a, sum_fp_a, sum_fn_a)

    available_count = sum(1 for m in incident_metrics if m.available)
    missing_count = sum(1 for m in incident_metrics if not m.available)
    partial_count = sum(1 for m in incident_metrics if m.partial_facilities)
    return DownstreamSummary(
        incidents=incident_metrics,
        micro_order_f1=micro_order_f1,
        macro_order_f1=_safe_div(sum(order_f1s), len(order_f1s)) if order_f1s else None,
        micro_customer_f1=micro_customer_f1,
        macro_customer_f1=_safe_div(sum(customer_f1s), len(customer_f1s)) if customer_f1s else None,
        micro_evidence_f1=micro_evidence_f1,
        single_source_precision=p_ss,
        single_source_recall=r_ss,
        single_source_f1=f_ss,
        incident_availability=_safe_div(available_count, len(ref_incident_ids)),
        query_availability=_safe_div(available_count, len(ref_incident_ids)),
        micro_alt_precision=micro_alt_p,
        micro_alt_recall=micro_alt_r,
        micro_alt_f1=micro_alt_f1,
        no_known_alt_precision=p_no_alt,
        no_known_alt_recall=r_no_alt,
        no_known_alt_f1=f_no_alt,
        missing_incident_count=missing_count,
        partial_incident_count=partial_count,
        directly_exposed_item_precision=p_direct,
        directly_exposed_item_recall=r_direct,
        directly_exposed_item_f1=f_direct,
    )


def metrics_to_dict(obj) -> dict:
    if hasattr(obj, "__dataclass_fields__"):
        return asdict(obj)
    return dict(obj)
