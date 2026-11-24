"""Independently defined expected outcomes for the synthetic dataset.

These values were derived by manual inspection of the CSV source files,
not by executing the Cypher or SQL query implementations under test.

Exposure categories are not mutually exclusive: an item may be both
directly produced by an affected facility and reachable via USED_IN from
another directly affected item.
"""

from __future__ import annotations

# --- Dataset counts (source files) ---

NODE_COUNTS = {
    "Supplier": 4,
    "Facility": 5,
    "Item": 15,
    "Customer": 5,
    "Order": 10,
    "Incident": 3,
}

RELATIONSHIP_COUNTS = {
    "OPERATES": 5,  # one per facility
    "PRODUCES": 16,
    "USED_IN": 17,
    "PLACES": 10,  # one per order
    "REQUIRED_BY": 11,  # order line items
    "AFFECTS": 4,
}

# --- INC-001 (outage at FAC-001 Meridian Stuttgart) ---

INC_001_AFFECTED_FACILITIES = ["FAC-001"]

# Items produced by affected facilities
INC_001_DIRECTLY_EXPOSED_ITEMS = ["ITM-001", "ITM-002", "ITM-007", "ITM-009"]

# Items reachable via USED_IN from directly exposed items. Overlap with the
# direct set is intentional (e.g. ITM-009 is produced at FAC-001 and also
# reached via ITM-001 -USED_IN-> ITM-009).
# ITM-001 -> ITM-009 -> ITM-012
# ITM-002 -> ITM-009 -> ITM-012
# ITM-007 -> ITM-013
# ITM-009 -> ITM-012
INC_001_USED_IN_REACHABLE_ITEMS = ["ITM-009", "ITM-012", "ITM-013"]

INC_001_ALL_EXPOSED_ITEMS = sorted(
    set(INC_001_DIRECTLY_EXPOSED_ITEMS) | set(INC_001_USED_IN_REACHABLE_ITEMS)
)

INC_001_EXPOSED_PENDING_ORDERS = ["ORD-001", "ORD-002", "ORD-003", "ORD-008", "ORD-010"]
INC_001_UNAFFECTED_PENDING_ORDERS = ["ORD-005", "ORD-006", "ORD-007"]
INC_001_COMPLETED_ORDERS = ["ORD-004", "ORD-009"]  # must not appear in pending exposure

INC_001_EXPOSED_CUSTOMERS = ["CUS-001", "CUS-002", "CUS-003", "CUS-005"]
INC_001_UNAFFECTED_CUSTOMERS = ["CUS-004"]

# Known alternative producers for directly exposed items (excluding FAC-001)
INC_001_ALTERNATIVES = {
    "ITM-001": [],
    "ITM-002": ["FAC-002"],
    "ITM-007": [],
    "ITM-009": [],
}

# Representative dependency path for ORD-001 / CUS-001 via bearing housing:
# INC-001 -AFFECTS-> FAC-001 -PRODUCES-> ITM-001 -USED_IN-> ITM-009 -USED_IN-> ITM-012
# -REQUIRED_BY-> ORD-001 <-PLACES- CUS-001
INC_001_REPRESENTATIVE_PATH = {
    "incident_id": "INC-001",
    "facility_id": "FAC-001",
    "directly_affected_item_id": "ITM-001",
    "bom_path_item_ids": ["ITM-001", "ITM-009", "ITM-012"],
    "ordered_item_id": "ITM-012",
    "order_id": "ORD-001",
    "customer_id": "CUS-001",
}

# Direct order exposure without BOM hops: ORD-010 contains ITM-007
INC_001_DIRECT_ORDER_PATH = {
    "incident_id": "INC-001",
    "facility_id": "FAC-001",
    "directly_affected_item_id": "ITM-007",
    "bom_path_item_ids": ["ITM-007"],
    "ordered_item_id": "ITM-007",
    "order_id": "ORD-010",
    "customer_id": "CUS-005",
}

# Known 3-edge dependency used for depth truncation tests:
# ITM-004 -> ITM-008 -> ITM-011 -> ITM-012 (depth 3)
ITM_004_DEPTH_3_PATH = ["ITM-004", "ITM-008", "ITM-011", "ITM-012"]

# --- INC-002 (quality issue at FAC-005 Atlas Manchester) ---

INC_002_AFFECTED_FACILITIES = ["FAC-005"]
INC_002_DIRECTLY_EXPOSED_ITEMS = ["ITM-004", "ITM-008", "ITM-011", "ITM-015"]
# All known producers of ITM-004, ITM-008, ITM-011, ITM-015 are FAC-005 only
INC_002_ITEMS_WITH_NO_ALTERNATIVE = ["ITM-004", "ITM-008", "ITM-011", "ITM-015"]

# Manual closure from FAC-005 productions via USED_IN:
# ITM-004 -> ITM-008, ITM-013, ITM-015
# ITM-008 -> ITM-011, ITM-014
# ITM-011 -> ITM-012
# Pending order lines intersecting reachable set:
INC_002_EXPOSED_PENDING_ORDERS = [
    "ORD-001",  # ITM-012 via controller/sensor BOM
    "ORD-002",  # ITM-013 uses ITM-004
    "ORD-003",  # ITM-012 and ITM-011
    "ORD-005",  # ITM-014 uses ITM-008
    "ORD-006",  # ITM-015
    "ORD-008",  # ITM-012
]
INC_002_UNAFFECTED_PENDING_ORDERS = ["ORD-007", "ORD-010"]
INC_002_EXPOSED_CUSTOMERS = ["CUS-001", "CUS-002", "CUS-003", "CUS-004", "CUS-005"]

INC_002_REPRESENTATIVE_PATH = {
    "incident_id": "INC-002",
    "facility_id": "FAC-005",
    "directly_affected_item_id": "ITM-004",
    "bom_path_item_ids": ["ITM-004", "ITM-008", "ITM-011", "ITM-012"],
    "ordered_item_id": "ITM-012",
    "order_id": "ORD-001",
    "customer_id": "CUS-001",
}

# --- INC-003 (labor strike at both Meridian facilities) ---

INC_003_AFFECTED_FACILITIES = ["FAC-001", "FAC-002"]
INC_003_DIRECTLY_EXPOSED_ITEMS = ["ITM-001", "ITM-002", "ITM-007", "ITM-009"]
# Same BOM reachability as INC-001 for order exposure (FAC-002 adds no new items)
INC_003_EXPOSED_PENDING_ORDERS = ["ORD-001", "ORD-002", "ORD-003", "ORD-008", "ORD-010"]
INC_003_EXPOSED_CUSTOMERS = ["CUS-001", "CUS-002", "CUS-003", "CUS-005"]
INC_003_UNAFFECTED_CUSTOMERS = ["CUS-004"]
# Both known producers of ITM-002 are affected; no unaffected alternative remains
INC_003_ALTERNATIVES = {
    "ITM-001": [],
    "ITM-002": [],
    "ITM-007": [],
    "ITM-009": [],
}

# --- Facility production ---

FAC_001_PRODUCED_ITEMS = ["ITM-001", "ITM-002", "ITM-007", "ITM-009"]

# --- Direct / transitive dependencies for Pressure Sensor (ITM-004) ---

ITM_004_DIRECT_PARENTS = ["ITM-008", "ITM-013", "ITM-015"]
ITM_004_TRANSITIVE_DEPENDENTS = [
    "ITM-008",
    "ITM-011",
    "ITM-012",
    "ITM-013",
    "ITM-014",
    "ITM-015",
]

# Temperature sensor (ITM-005) reaches Flow Controller via two paths:
# ITM-005 -> ITM-008 -> ITM-011
# ITM-005 -> ITM-011
ITM_005_PATHS_TO_ITM_011 = [
    ["ITM-005", "ITM-008", "ITM-011"],
    ["ITM-005", "ITM-011"],
]

# --- Single-source items: all items except ITM-002 (produced at FAC-001 and FAC-002) ---

SINGLE_SOURCE_ITEM_IDS = [
    "ITM-001",
    "ITM-003",
    "ITM-004",
    "ITM-005",
    "ITM-006",
    "ITM-007",
    "ITM-008",
    "ITM-009",
    "ITM-010",
    "ITM-011",
    "ITM-012",
    "ITM-013",
    "ITM-014",
    "ITM-015",
]
MULTI_SOURCE_ITEM_IDS = ["ITM-002"]

# Backward-compatible alias used by older comments/docs
INC_001_TRANSITIVELY_EXPOSED_ITEMS = INC_001_USED_IN_REACHABLE_ITEMS
