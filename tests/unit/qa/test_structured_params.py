"""Structured operation parameter coercion / allowlist (no Neo4j)."""

from __future__ import annotations

from supply_chain_kg.qa.structured import (
    ProviderOperationSelection,
    ProviderParam,
    _coerce_param_types,
    coerce_provider_selection,
)


def test_coerce_allowlisted_params():
    typed, errors = _coerce_param_types(
        "exposed_pending_orders",
        {"incident_id": "DOCINC-1", "max_bom_depth": "7"},
    )
    assert errors == []
    assert typed["incident_id"] == "DOCINC-1"
    assert typed["max_bom_depth"] == 7


def test_reject_unknown_operation_and_params():
    typed, errors = _coerce_param_types("not_a_real_op", {"x": "1"})
    assert "unknown_operation:not_a_real_op" in errors[0]
    typed, errors = _coerce_param_types(
        "facility_production",
        {"facility_id": "GFAC-1", "extra": "nope"},
    )
    assert any("unsupported_parameter:extra" in e for e in errors)


def test_missing_required_and_bounds():
    _, errors = _coerce_param_types("facility_production", {})
    assert any("missing_required_parameter:facility_id" in e for e in errors)
    _, errors = _coerce_param_types(
        "transitive_dependencies",
        {"item_id": "GITM-1", "max_bom_depth": "999"},
    )
    assert any("int_above_max" in e for e in errors)


def test_provider_selection_schema():
    p = coerce_provider_selection(
        {
            "status": "operation_selected",
            "operation": "exposed_pending_orders",
            "parameters": [{"key": "incident_id", "value": "DOCINC-1"}],
            "selected_entity_ids": ["DOCINC-1"],
            "assumptions": ["recent means last 90 days"],
        }
    )
    assert isinstance(p, ProviderOperationSelection)
    assert p.parameters[0] == ProviderParam(key="incident_id", value="DOCINC-1")
    assert p.assumptions[0].startswith("recent")
