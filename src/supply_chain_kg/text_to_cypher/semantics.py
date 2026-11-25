"""Concise domain semantics for Text-to-Cypher prompts (M5.2)."""

from __future__ import annotations

DOMAIN_SEMANTICS_VERSION = "m5.2-domain-semantics-1.0.0"

DOMAIN_SEMANTICS_TEXT = """
Domain semantics (established; do not invent others):

1. USED_IN points from a constituent/component Item toward a downstream parent Item.
2. Structural exposure (Incident-AFFECTS-Facility-PRODUCES-Item-USED_IN*-REQUIRED_BY-Order)
   is not proof of actual operational disruption.
3. Pending-order questions MUST filter Order.status = 'pending'.
4. Incident.status is NOT an automatic filter for historical structural exposure.
5. Resolved incidents retain historical AFFECTS relationships.
6. Multiple dependency paths may reach the same Order or Customer; use count(DISTINCT ...)
   when counting entities, never raw path counts.
7. Alternative sourcing means known PRODUCES producers not affected by the same incident —
   not guaranteed available production capacity.
8. Single-sourcing means exactly one known PRODUCES producer in the graph —
   not complete real-world supplier coverage.
9. Unknown optional attributes (null lead_time_days, null incident type/status/date)
   must not be treated as zero, false, or negative evidence.
10. Missing relationships do not establish real-world falsity.
11. Variable-length USED_IN traversals MUST have an explicit upper bound
    (e.g. *0..10 or *1..10). Prefer a bound appropriate to the question; do not invent
    unbounded patterns.
12. Prefer DISTINCT entity identities in aggregations over path multiplicity.
13. Do not filter exposure by Incident.status unless the question explicitly asks about
    current operational status of the incident itself.
14. Zero USED_IN hops are valid when a produced item is itself ordered
    (USED_IN*0..N includes the produced item).
""".strip()


def domain_semantics_prompt_text() -> str:
    return f"{DOMAIN_SEMANTICS_TEXT}\n\n(semantics_version={DOMAIN_SEMANTICS_VERSION})"
