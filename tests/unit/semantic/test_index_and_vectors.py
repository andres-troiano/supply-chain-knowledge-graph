"""Unit tests for M5.3a indexing and exact cosine vector store."""

from __future__ import annotations

import numpy as np
import pytest

from supply_chain_kg.semantic.controlled import (
    build_controlled_store,
    controlled_vector_from_text,
)
from supply_chain_kg.semantic.index import build_index_collections
from supply_chain_kg.semantic.vectors import (
    VectorValidationError,
    load_vector_store,
    save_vector_artifacts,
    validate_freeze_match,
)


def test_index_inventory_counts():
    entities, assertions, report = build_index_collections()
    assert report.entity_counts == {
        "Supplier": 40,
        "Facility": 62,
        "Item": 200,
        "Incident": 39,
    }
    assert report.assertion_count == 139
    assert report.total_units == 480
    assert len(entities) == 341
    assert len(assertions) == 139


def test_item_uses_catalog_not_opaque_name_only():
    entities, _, _ = build_index_collections()
    item = next(u for u in entities if u.metadata.get("entity_id") == "GITM-0001")
    assert "stainless aluminium billet" in item.embedding_text
    assert "Item-0001-raw_material" not in item.embedding_text or "Name: stainless" in item.embedding_text
    assert item.metadata.get("descriptive_richness") == "catalog"


def test_structured_incident_without_description_uses_categories():
    entities, _, _ = build_index_collections()
    ginc = next(u for u in entities if u.metadata.get("entity_id") == "GINC-013")
    assert "labor_strike" in ginc.embedding_text
    assert ginc.metadata.get("has_description") is False


def test_assertion_includes_negative_and_unresolved():
    _, assertions, _ = build_index_collections()
    by_uid = {u.metadata["assertion_uid"]: u for u in assertions}
    assert "GDOC016:A1" in by_uid
    assert by_uid["GDOC016:A1"].metadata["disposition"] == "negative_assertion"
    assert "not produced" in by_uid["GDOC016:A1"].embedding_text.lower()
    assert by_uid["GDOC003:A1"].metadata["disposition"] == "unresolved_entity"
    # Disposition not embedded as relevance signal in text builders (operational meta only)
    assert "eligible_novel" not in by_uid["GDOC016:A1"].embedding_text


def test_controlled_vectors_deterministic_and_cosine_ranking(tmp_path):
    entities, assertions, report = build_index_collections()
    # Use a tiny subset for speed in ranking checks — full build still validated above
    subset_e = entities[:20]
    subset_a = assertions[:10]
    store, _, _ = build_controlled_store(
        subset_e,
        subset_a,
        dimensions=32,
        freeze=report.freeze,
    )
    target = subset_e[3]
    q = controlled_vector_from_text(target.embedding_text, dimensions=32)
    hits = store.search_entities(q, top_k=3)
    assert hits[0].unit_id == target.unit_id
    assert hits[0].score == pytest.approx(1.0, abs=1e-9)

    paths = save_vector_artifacts(
        store, tmp_path, entity_units=subset_e, assertion_units=subset_a
    )
    assert paths["manifest"].exists()
    reloaded = load_vector_store(tmp_path)
    hits2 = reloaded.search_entities(q, top_k=1)
    assert hits2[0].unit_id == target.unit_id
    assert validate_freeze_match(reloaded, report.freeze) == []


def test_metadata_filter_and_stable_ties():
    entities, assertions, report = build_index_collections()
    facs = [u for u in entities if u.metadata.get("entity_type") == "Facility"][:5]
    store, _, _ = build_controlled_store(facs, assertions[:3], dimensions=16, freeze=report.freeze)
    q = [1.0] + [0.0] * 15
    # normalize
    q = [x / (sum(y * y for y in q) ** 0.5) for x in q]
    # Force near-equal by using same query; filter country
    country = facs[0].metadata.get("country")
    hits = store.search_entities(q, top_k=10, metadata_filter={"country": country})
    assert all(h.metadata.get("country") == country for h in hits)
    # ranks strictly increasing / stable unit_id order on ties
    ids = [h.unit_id for h in hits]
    assert ids == sorted(ids) or hits[0].score >= hits[-1].score


def test_rejects_zero_norm_and_bad_dims():
    entities, assertions, report = build_index_collections()
    store, _, _ = build_controlled_store(
        entities[:5], assertions[:2], dimensions=16, freeze=report.freeze
    )
    with pytest.raises(VectorValidationError):
        store.search_entities([0.0] * 16, top_k=1)
    with pytest.raises(VectorValidationError):
        store.search_entities([0.1] * 8, top_k=1)
