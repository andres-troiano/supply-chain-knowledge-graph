from supply_chain_kg.ontology.export.extract import (
    NODE_QUERY,
    PROVENANCE_PRESENCE_QUERY,
    REL_QUERY,
    WRITE_TOKENS,
    _require_read_query,
)


def test_extraction_queries_are_allowlisted_and_read_only() -> None:
    for query in (NODE_QUERY, REL_QUERY, PROVENANCE_PRESENCE_QUERY):
        _require_read_query(query)
        upper = query.upper()
        for token in WRITE_TOKENS:
            assert token not in upper
        assert "MATCH" in upper
        assert "APOC" not in upper
