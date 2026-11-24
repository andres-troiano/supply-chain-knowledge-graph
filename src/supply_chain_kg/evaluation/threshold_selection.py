"""Development-only threshold / margin selection for approximate matchers.

Objective: maximize accepted-link F1 subject to a minimum precision target
when feasible. Uses development partition only; never the held-out test set.
"""

from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass

from supply_chain_kg.entity_resolution.models import MatchingConfiguration, MatchingMethod
from supply_chain_kg.entity_resolution.resolver import resolve_entities
from supply_chain_kg.evaluation.ground_truth import EvaluationGroundTruth
from supply_chain_kg.evaluation.metrics import evaluate_entity_resolution
from supply_chain_kg.entity_resolution.models import MatchingRecord, MasterCandidate


@dataclass
class SelectionResult:
    configuration: MatchingConfiguration
    precision: float | None
    recall: float | None
    f1: float | None
    met_precision_target: bool
    sweep: list[dict]


def select_thresholds(
    records: list[MatchingRecord],
    catalog: list[MasterCandidate],
    ground_truth: EvaluationGroundTruth,
    base: MatchingConfiguration,
    *,
    precision_target: float = 0.90,
    score_grid: list[float] | None = None,
    margin_grid: list[float] | None = None,
) -> SelectionResult:
    if base.method in {MatchingMethod.EXACT, MatchingMethod.ORACLE}:
        metrics = evaluate_entity_resolution(
            resolve_entities(records, catalog, base), ground_truth
        )
        overall = metrics[0]
        return SelectionResult(
            configuration=base,
            precision=overall.accepted_precision,
            recall=overall.accepted_recall,
            f1=overall.accepted_f1,
            met_precision_target=True,
            sweep=[],
        )

    # Compact risk-coverage sweep (development only). Dense enough to expose
    # precision/coverage trade-offs without multi-hour exhaustive search.
    score_grid = score_grid or [0.70, 0.75, 0.80, 0.85, 0.88, 0.90, 0.92, 0.95]
    margin_grid = margin_grid or [0.02, 0.03, 0.04, 0.05, 0.08]

    sweep: list[dict] = []
    best: SelectionResult | None = None
    best_feasible: SelectionResult | None = None

    for min_score in score_grid:
        for min_margin in margin_grid:
            cfg = deepcopy(base)
            cfg.min_score = min_score
            cfg.min_margin = min_margin
            cfg.configuration_id = (
                f"{base.configuration_id}__s{min_score:.2f}_m{min_margin:.2f}"
            )
            bundle = resolve_entities(records, catalog, cfg)
            overall = evaluate_entity_resolution(bundle, ground_truth)[0]
            row = {
                "min_score": min_score,
                "min_margin": min_margin,
                "precision": overall.accepted_precision,
                "recall": overall.accepted_recall,
                "f1": overall.accepted_f1,
                "coverage": overall.acceptance_coverage,
            }
            sweep.append(row)
            candidate = SelectionResult(
                configuration=cfg,
                precision=overall.accepted_precision,
                recall=overall.accepted_recall,
                f1=overall.accepted_f1,
                met_precision_target=(
                    overall.accepted_precision is not None
                    and overall.accepted_precision >= precision_target
                ),
                sweep=[],
            )
            if best is None or (candidate.f1 or -1) > (best.f1 or -1):
                best = candidate
            if candidate.met_precision_target:
                if best_feasible is None or (candidate.f1 or -1) > (best_feasible.f1 or -1):
                    best_feasible = candidate

    chosen = best_feasible or best
    assert chosen is not None
    chosen.sweep = sweep
    # Freeze a stable configuration id for the selected operating point
    frozen = deepcopy(chosen.configuration)
    frozen.configuration_id = f"{base.method.value}_frozen_dev"
    frozen.notes = (
        f"Selected on development data; precision_target={precision_target}; "
        f"met_target={chosen.met_precision_target}"
    )
    chosen.configuration = frozen
    return chosen
