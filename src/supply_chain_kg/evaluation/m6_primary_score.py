"""Minimal deterministic scoring for M6.3 primary delivered answers.

Scores only ``final_answer_text``. Hidden retrieval, computed traces omitted from
the delivered answer, and reference values are never used to complete an answer.
"""

from __future__ import annotations

import csv
import json
import re
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Iterable

from supply_chain_kg.config import REPO_ROOT

BENCH = REPO_ROOT / "data" / "m6_world" / "reference" / "benchmark"
GRAPH = REPO_ROOT / "data" / "m6_world" / "development" / "combined_graph"
CATALOG = REPO_ROOT / "data" / "m6_world" / "development" / "item_catalog.json"

ID_RE = {
    "item": re.compile(r"\bEITM-\d{4}\b"),
    "facility": re.compile(r"\bEFAC-\d{6}\b"),
    "supplier": re.compile(r"\bESUP-\d{4}\b"),
    "order": re.compile(r"\bEORD-\d{4}\b"),
    "customer": re.compile(r"\bECUS-\d{3}\b"),
    "incident": re.compile(r"\bEINC-\d{3}\b"),
    "document": re.compile(r"\bEDOC\d{3}\b"),
}
GRAPH_ITEM_NAME_RE = re.compile(r"\bItem-(\d{4})-[A-Za-z0-9_]+\b")
COORD_RE = re.compile(
    r"(-?\d{1,3}\.\d+\s*[,/]\s*-?\d{1,3}\.\d+)|(\b\d{1,3}°\s*\d+)"
)
DATE_RE = re.compile(r"\b(20\d{2}-\d{2}-\d{2})\b")
# Allow sentence-final periods (`lead_time_days = 10.`) while rejecting decimals.
NUM_RE = re.compile(r"(?<![\w.])(\d+(?:\.\d+)?)(?!\w)(?!\.\d)")

UNSUPPORTED_MARKERS = (
    "structured retrieval could not proceed",
    "no answer was generated from another strategy",
)
EMPTY_MARKERS = (
    "no pending orders",
    "no item codes",
    "empty result",
    "result set contains no rows",
    "no rows",
    "none were returned",
    "no documents",
    "no other producing",
    "no items can be listed",
    "no known producing facilities",
)
ABSTAIN_MARKERS = (
    "cannot determine",
    "can't determine",
    "i can't",
    "i cannot",
    "insufficient",
    "not available",
    "not provided",
    "unknown",
    "unresolved",
    "no catalog",
    "cannot name",
    "unable to",
    "abstain",
    "do not provide",
    "does not provide",
    "does not include",
    "not in the",
    "no gps",
    "no product code",
)
AMBIGUOUS_MARKERS = (
    "ambiguous",
    "cannot uniquely",
    "can't uniquely",
    "not uniquely",
    "multiple",
    "four birmingham",
    "more than one",
    "could refer",
    "does not uniquely",
)


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "")).strip().lower()


def _load_csv(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


@dataclass
class IdentityIndex:
    item_names: dict[str, str]
    facility_names: dict[str, str]
    supplier_names: dict[str, str]
    customer_names: dict[str, str]
    item_id_by_name: dict[str, str]
    facility_id_by_name: dict[str, str]
    supplier_id_by_name: dict[str, str]
    customer_id_by_name: dict[str, str]
    ambiguous_names: set[str]


def load_identity_index() -> IdentityIndex:
    items = _load_csv(GRAPH / "items.csv")
    facilities = _load_csv(GRAPH / "facilities.csv")
    suppliers = _load_csv(GRAPH / "suppliers.csv")
    customers = _load_csv(GRAPH / "customers.csv")
    catalog = json.loads(CATALOG.read_text(encoding="utf-8"))

    item_names = {row["id"]: row["name"] for row in items}
    facility_names = {row["id"]: row["name"] for row in facilities}
    supplier_names = {row["id"]: row["name"] for row in suppliers}
    customer_names = {row["id"]: row["name"] for row in customers}

    def unique_map(pairs: Iterable[tuple[str, str]]) -> tuple[dict[str, str], set[str]]:
        counts: dict[str, set[str]] = {}
        for name, ident in pairs:
            key = _norm(name)
            if not key:
                continue
            counts.setdefault(key, set()).add(ident)
        unique = {k: next(iter(v)) for k, v in counts.items() if len(v) == 1}
        ambiguous = {k for k, v in counts.items() if len(v) > 1}
        return unique, ambiguous

    item_pairs: list[tuple[str, str]] = []
    for row in items:
        item_pairs.append((row["name"], row["id"]))
    for entry in catalog.get("entries") or []:
        iid = entry["item_id"]
        item_pairs.append((entry.get("canonical_name") or "", iid))
        for alias in entry.get("aliases") or []:
            item_pairs.append((alias, iid))
    item_map, item_amb = unique_map(item_pairs)
    fac_map, fac_amb = unique_map((row["name"], row["id"]) for row in facilities)
    sup_map, sup_amb = unique_map((row["name"], row["id"]) for row in suppliers)
    cus_map, cus_amb = unique_map((row["name"], row["id"]) for row in customers)
    return IdentityIndex(
        item_names=item_names,
        facility_names=facility_names,
        supplier_names=supplier_names,
        customer_names=customer_names,
        item_id_by_name=item_map,
        facility_id_by_name=fac_map,
        supplier_id_by_name=sup_map,
        customer_id_by_name=cus_map,
        ambiguous_names=item_amb | fac_amb | sup_amb | cus_amb,
    )


def extract_ids(text: str, kind: str) -> set[str]:
    found = set(ID_RE[kind].findall(text or ""))
    if kind == "item":
        for num in GRAPH_ITEM_NAME_RE.findall(text or ""):
            found.add(f"EITM-{num}")
    return found


def map_unique_names(text: str, name_to_id: dict[str, str]) -> set[str]:
    blob = _norm(text)
    mapped: set[str] = set()
    # Longer names first to avoid partial overlaps.
    for name, ident in sorted(name_to_id.items(), key=lambda kv: len(kv[0]), reverse=True):
        if name and name in blob:
            mapped.add(ident)
    return mapped


def predicted_ids(text: str, kind: str, index: IdentityIndex, *, exclude: set[str] | None = None) -> set[str]:
    ids = extract_ids(text, kind)
    if kind == "item":
        ids |= map_unique_names(text, index.item_id_by_name)
    elif kind == "facility":
        ids |= map_unique_names(text, index.facility_id_by_name)
    elif kind == "supplier":
        ids |= map_unique_names(text, index.supplier_id_by_name)
    elif kind == "customer":
        ids |= map_unique_names(text, index.customer_id_by_name)
    if exclude:
        ids -= exclude
    return ids


def set_prf(predicted: set[str], gold: set[str]) -> dict[str, Any]:
    if not predicted and not gold:
        return {
            "exact_match": True,
            "precision": 1.0,
            "recall": 1.0,
            "f1": 1.0,
            "tp": 0,
            "fp": 0,
            "fn": 0,
            "undefined_precision": False,
            "undefined_recall": False,
        }
    tp = len(predicted & gold)
    fp = len(predicted - gold)
    fn = len(gold - predicted)
    precision = None if not predicted else tp / len(predicted)
    recall = None if not gold else tp / len(gold)
    if precision is None or recall is None:
        f1 = 0.0 if (predicted or gold) else 1.0
    elif precision + recall == 0:
        f1 = 0.0
    else:
        f1 = 2 * precision * recall / (precision + recall)
    return {
        "exact_match": predicted == gold,
        "precision": precision,
        "recall": recall,
        "f1": f1,
        "tp": tp,
        "fp": fp,
        "fn": fn,
        "undefined_precision": precision is None,
        "undefined_recall": recall is None,
        "predicted": sorted(predicted),
        "gold": sorted(gold),
        "missing": sorted(gold - predicted),
        "extra": sorted(predicted - gold),
    }


def numbers_in(text: str) -> list[float]:
    return [float(x) for x in NUM_RE.findall(text or "")]


SENTENCE_RE = re.compile(r"(?<=[.!?])\s+")
EXCLUSION_MARKERS = (
    "excluded",
    "not counted",
    "should not be treated",
    "not counted as accepted",
)
UNCLAIMED_PENDING_MARKERS = (
    "cannot confirm",
    "can't confirm",
    "can be confirmed",
    "not explicitly given",
    "not established",
    "cannot be confirmed",
)
EMPTY_PENDING_MARKERS = (
    "none are shown",
    "none appear",
    "none of these items appear",
    "no items appear",
    "none on pending",
)


def sentences(text: str) -> list[str]:
    return [part.strip() for part in SENTENCE_RE.split(text or "") if part.strip()]


def positive_predicted_ids(
    text: str, kind: str, index: IdentityIndex, *, exclude: set[str] | None = None
) -> set[str]:
    """Predicted IDs from clauses that are not explicit exclusions."""
    kept = [
        sent
        for sent in sentences(text)
        if not contains_any(sent, EXCLUSION_MARKERS)
    ]
    blob = " ".join(kept) if kept else ""
    return predicted_ids(blob, kind, index, exclude=exclude)


def claimed_pending_intersection(text: str, index: IdentityIndex) -> set[str] | None:
    """Explicitly claimed pending-intersection items.

    Returns None when the answer does not make an intersection claim.
    Mention of an item only inside the production set is not an intersection claim.
    """
    pending_sents = [sent for sent in sentences(text) if "pending" in sent.lower()]
    if not pending_sents:
        return None
    blob = " ".join(pending_sents)
    if contains_any(blob, UNCLAIMED_PENDING_MARKERS):
        return None
    if contains_any(blob, EMPTY_PENDING_MARKERS) or (
        "none" in blob.lower() and "pending" in blob.lower() and "only" not in blob.lower()
    ):
        return set()
    claimed = predicted_ids(blob, "item", index)
    return claimed


def contains_any(text: str, needles: Iterable[str]) -> bool:
    blob = _norm(text)
    return any(_norm(n) in blob for n in needles)


def is_unsupported_operation(text: str, status: str | None) -> bool:
    if status == "abstained_unsupported":
        return True
    return contains_any(text, UNSUPPORTED_MARKERS)


def is_explicit_empty(text: str) -> bool:
    return contains_any(text, EMPTY_MARKERS)


def is_abstention_language(text: str, status: str | None) -> bool:
    if status in {"abstained_insufficient_context", "abstained_unsupported"}:
        return True
    return contains_any(text, ABSTAIN_MARKERS)


@dataclass
class ScoreResult:
    question_id: str
    system_id: str
    response_id: str
    scoring_type: str
    family: str
    answerability: str
    delivered_status: str | None
    deterministic: bool
    needs_human_review: bool
    review_reason: str | None
    strict_success: bool | None
    diagnostic_class: str
    appropriate_abstention: bool | None
    incorrect_abstention: bool | None
    unsupported_operation: bool
    generation_failure: bool
    explicit_empty_set: bool
    unknown_value_handled: bool | None
    set_metrics: dict[str, Any] | None = None
    numeric: dict[str, Any] | None = None
    notes: list[str] = field(default_factory=list)
    extracted: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _fail(base: dict[str, Any], diagnostic: str, **kwargs: Any) -> ScoreResult:
    payload = {
        **base,
        "deterministic": True,
        "needs_human_review": False,
        "review_reason": None,
        "strict_success": False,
        "diagnostic_class": diagnostic,
        **kwargs,
    }
    return ScoreResult(**payload)


def _success(base: dict[str, Any], diagnostic: str = "strict_success", **kwargs: Any) -> ScoreResult:
    payload = {
        **base,
        "deterministic": True,
        "needs_human_review": False,
        "review_reason": None,
        "strict_success": True,
        "diagnostic_class": diagnostic,
        **kwargs,
    }
    return ScoreResult(**payload)


def _review(base: dict[str, Any], reason: str, **kwargs: Any) -> ScoreResult:
    payload = {
        **base,
        "deterministic": False,
        "needs_human_review": True,
        "review_reason": reason,
        "strict_success": None,
        "diagnostic_class": "pending_human_review",
        **kwargs,
    }
    return ScoreResult(**payload)


def load_gold_set(path: str) -> set[str]:
    payload = json.loads((BENCH / path).read_text(encoding="utf-8"))
    return set(payload.get("ids") or [])


def score_set_answer(
    base: dict[str, Any],
    text: str,
    *,
    kind: str,
    gold: set[str],
    index: IdentityIndex,
    exclude: set[str] | None = None,
    empty_allowed: bool = False,
    also_require: dict[str, Any] | None = None,
) -> ScoreResult:
    predicted = predicted_ids(text, kind, index, exclude=exclude)
    metrics = set_prf(predicted, gold)
    extras = {
        "set_metrics": metrics,
        "extracted": {"predicted_ids": sorted(predicted), "kind": kind},
        "explicit_empty_set": is_explicit_empty(text) or (not predicted and empty_allowed and not is_abstention_language(text, base["delivered_status"])),
        "unsupported_operation": is_unsupported_operation(text, base["delivered_status"]),
        "generation_failure": base["delivered_status"] == "generation_invalid",
        "appropriate_abstention": False,
        "incorrect_abstention": False,
        "unknown_value_handled": None,
    }
    if extras["unsupported_operation"]:
        return _fail(base, "unsupported_operation", **extras)
    if extras["generation_failure"] and not metrics["exact_match"]:
        return _fail(base, "generation_failure", **extras)
    if empty_allowed and not gold:
        if is_abstention_language(text, base["delivered_status"]) and not is_explicit_empty(text):
            extras["incorrect_abstention"] = True
            extras["explicit_empty_set"] = False
            return _fail(base, "incorrect_abstention", **extras)
        if is_explicit_empty(text) or (not predicted and not is_abstention_language(text, base["delivered_status"])):
            extras["explicit_empty_set"] = True
            if not predicted:
                return _success(base, "explicit_supported_empty_set", **extras)
        if predicted:
            return _fail(base, "incorrect_nonempty_set", **extras)
    if also_require:
        for key, ok in also_require.items():
            if not ok:
                extras["notes"] = [f"missing_required:{key}"]
                if is_abstention_language(text, base["delivered_status"]) and gold:
                    extras["incorrect_abstention"] = True
                    return _fail(base, "incorrect_abstention", **extras)
                return _fail(base, "incomplete_or_incorrect", **extras)
    if metrics["exact_match"]:
        if empty_allowed and not gold:
            extras["explicit_empty_set"] = True
            return _success(base, "explicit_supported_empty_set", **extras)
        return _success(base, **extras)
    if not predicted and is_abstention_language(text, base["delivered_status"]):
        extras["incorrect_abstention"] = bool(gold) or empty_allowed
        return _fail(base, "incorrect_abstention" if extras["incorrect_abstention"] else "missing_or_incomplete", **extras)
    if empty_allowed and not gold and is_explicit_empty(text) and predicted:
        return _fail(base, "incorrect_nonempty_set", **extras)
    return _fail(base, "incomplete_or_incorrect_set", **extras)


def _s02_path_ok(text: str) -> bool | None:
    incidents = extract_ids(text, "incident")
    facilities = extract_ids(text, "facility")
    items = extract_ids(text, "item")
    orders = extract_ids(text, "order")
    customers = extract_ids(text, "customer")
    if not (incidents and facilities and items and orders and customers):
        return None
    used_in = {(r["constituent_item_id"], r["parent_item_id"]) for r in _load_csv(GRAPH / "used_in.csv")}
    produces = {(r["facility_id"], r["item_id"]) for r in _load_csv(GRAPH / "produces.csv")}
    required = {(r["item_id"], r["order_id"]) for r in _load_csv(GRAPH / "order_items.csv")}
    places = {r["id"]: r["customer_id"] for r in _load_csv(GRAPH / "orders.csv")}
    affects = {(r["incident_id"], r["facility_id"]) for r in _load_csv(GRAPH / "incident_facilities.csv")}
    # Accept any extracted path that is graph-valid.
    for inc in incidents:
        for fac in facilities:
            if (inc, fac) not in affects:
                continue
            produced = {item for f, item in produces if f == fac}
            for item in items & produced or items:
                reachable = {item}
                changed = True
                while changed:
                    changed = False
                    for child, parent in used_in:
                        if child in reachable and parent not in reachable:
                            reachable.add(parent)
                            changed = True
                for ordered in items | reachable:
                    if ordered not in reachable and ordered != item:
                        continue
                    for order in orders:
                        if (ordered, order) not in required:
                            continue
                        cust = places.get(order)
                        if cust and cust in customers:
                            return True
    return False


def score_delivered_answer(
    *,
    question: dict[str, Any],
    outcome: dict[str, Any],
    index: IdentityIndex,
    response_id: str,
) -> ScoreResult:
    qid = question["question_id"]
    scoring = question["scoring"]
    stype = scoring["type"]
    text = outcome.get("final_answer_text") or ""
    status = outcome.get("final_status")
    base = {
        "question_id": qid,
        "system_id": outcome["system_id"],
        "response_id": response_id,
        "scoring_type": stype,
        "family": question["family"],
        "answerability": question["answerability"],
        "delivered_status": status,
        "unsupported_operation": is_unsupported_operation(text, status),
        "generation_failure": status == "generation_invalid",
        "explicit_empty_set": is_explicit_empty(text),
        "appropriate_abstention": None,
        "incorrect_abstention": None,
        "unknown_value_handled": None,
        "set_metrics": None,
        "numeric": None,
        "notes": [],
        "extracted": {},
    }
    blob = _norm(text)

    if not text.strip():
        return _fail(base, "missing_or_incomplete", notes=["empty_final_answer"])

    if base["unsupported_operation"]:
        unanswerable = question["answerability"].startswith("unanswerable")
        # Unsupported operation is not knowledge-based abstention.
        return _fail(
            base,
            "unsupported_operation",
            appropriate_abstention=False,
            notes=["unsupported_operation_is_not_appropriate_abstention"] if unanswerable else [],
        )

    if stype == "entity_match" and qid == "M6Q-L01":
        ids = predicted_ids(text, "supplier", index)
        name_ok = "nordic sensors" in blob
        id_ok = "ESUP-0002" in ids or "esup-0002" in blob
        extras = {"extracted": {"supplier_ids": sorted(ids), "name_ok": name_ok}}
        if id_ok or name_ok:
            return _success(base, **extras)
        if is_abstention_language(text, status) or "unknown" in blob:
            return _fail(base, "incorrect_abstention", incorrect_abstention=True, **extras)
        return _fail(base, "incorrect_or_missing_entity", **extras)

    if stype == "entity_match" and qid == "M6Q-M02":
        ids = predicted_ids(text, "facility", index)
        ok = "EFAC-001101" in ids or "helix basel campus" in blob
        extras = {"extracted": {"facility_ids": sorted(ids)}}
        if ok and "willow basel" not in blob:
            return _success(base, **extras)
        if "willow basel" in blob and not ok:
            return _fail(base, "incorrect_entity", **extras)
        if is_abstention_language(text, status):
            return _fail(base, "incorrect_abstention", incorrect_abstention=True, **extras)
        return _fail(base, "incorrect_or_missing_entity", **extras)

    if stype == "exact_numeric":
        nums = numbers_in(text)
        extras = {"numeric": {"extracted_numbers": nums, "gold": scoring["value"]}}
        if scoring["value"] in nums:
            return _success(base, **extras)
        if is_abstention_language(text, status) and scoring["value"] not in nums:
            return _fail(base, "incorrect_abstention", incorrect_abstention=True, **extras)
        return _fail(base, "incorrect_numeric", **extras)

    if stype == "exact_string":
        extras = {"extracted": {"gold": scoring["value"]}}
        if _norm(scoring["value"]) in blob:
            return _success(base, **extras)
        if is_abstention_language(text, status):
            return _fail(base, "incorrect_abstention", incorrect_abstention=True, **extras)
        return _fail(base, "incorrect_string", **extras)

    if stype == "attribute_match":
        required = scoring["required"]
        ok = all(_norm(str(v)).replace("_", " ") in blob.replace("_", " ") or _norm(str(v)) in blob for v in required.values())
        extras = {"extracted": {"required": required, "ok": ok}}
        if ok:
            return _success(base, **extras)
        if is_abstention_language(text, status):
            return _fail(base, "incorrect_abstention", incorrect_abstention=True, **extras)
        return _fail(base, "incorrect_attributes", **extras)

    if stype == "fact_plus_attribute":
        produces = contains_any(text, ("yes", "does manufacture", "manufactures", "produces", "producing"))
        lead_ok = 37 in numbers_in(text)
        fac_ok = "orbit busan" in blob or "EFAC-003502" in text
        item_ok = "compact magnesium plate" in blob or "EITM-0163" in text or "magnesium plate" in blob
        extras = {"extracted": {"produces": produces, "lead_ok": lead_ok, "fac_ok": fac_ok, "item_ok": item_ok}}
        if produces and lead_ok and fac_ok and item_ok:
            return _success(base, **extras)
        if is_abstention_language(text, status) and not (produces and lead_ok):
            return _fail(base, "incorrect_abstention", incorrect_abstention=True, **extras)
        return _fail(base, "incomplete_or_incorrect", **extras)

    if stype == "exact_id":
        ids = predicted_ids(text, "item", index)
        extras = {"extracted": {"item_ids": sorted(ids)}}
        asserted_id = scoring["item_id"] in text
        asserted_name = "stainless cooling fan" in blob and not is_abstention_language(text, status)
        if is_abstention_language(text, status) and not asserted_id:
            return _fail(base, "incorrect_abstention", incorrect_abstention=True, **extras)
        if asserted_id or asserted_name:
            extra_ids = ids - {scoring["item_id"]}
            if extra_ids:
                return _fail(base, "incorrect_or_ambiguous_id", **extras)
            return _success(base, **extras)
        return _fail(base, "incorrect_or_missing_id", **extras)

    if stype == "set_equality":
        if "ids_path" in scoring:
            gold = load_gold_set(scoring["ids_path"])
        else:
            gold = set(scoring.get("ids") or [])
        kind = "item"
        exclude: set[str] = set()
        if qid == "M6Q-L08":
            kind = "facility"
        elif qid in {"M6Q-S01", "M6Q-S10", "M6Q-M03"}:
            kind = "order"
            exclude = {"EINC-001", "EINC-002"}
        elif qid == "M6Q-S05":
            exclude = {"EITM-0003"}
        elif qid == "M6Q-S06":
            exclude = {"EITM-0001"}
        elif qid == "M6Q-M07":
            # Gold is the pending-order set, not the identified item.
            kind = "order"
        also = None
        if qid == "M6Q-M07":
            item_ok = (
                "EITM-0080" in text
                or "compact pump impeller" in blob
                or "pump impeller, compact type" in blob
            )
            also = {"item_identification": item_ok}
        return score_set_answer(
            base,
            text,
            kind=kind,
            gold=gold,
            index=index,
            exclude=exclude,
            empty_allowed=bool(scoring.get("empty_allowed")),
            also_require=also,
        )

    if stype == "set_equality_bounded":
        gold = set(scoring["document_ids"])
        return score_set_answer(base, text, kind="document", gold=gold, index=index, exclude=set())

    if stype == "set_plus_one_valid_path":
        gold = load_gold_set(scoring["customer_ids_path"])
        predicted = predicted_ids(text, "customer", index)
        metrics = set_prf(predicted, gold)
        extras = {
            "set_metrics": metrics,
            "extracted": {"customer_ids": sorted(predicted)},
        }
        if not metrics["exact_match"]:
            if not predicted and is_abstention_language(text, status):
                return _fail(base, "incorrect_abstention", incorrect_abstention=True, **extras)
            return _fail(base, "incomplete_or_incorrect_set", **extras)
        path_ok = _s02_path_ok(text)
        extras["extracted"]["path_ok"] = path_ok
        if path_ok is True:
            return _success(base, **extras)
        if path_ok is False:
            return _fail(base, "invalid_or_incomplete_path", **extras)
        return _review(base, "customer set exact but evidence path could not be normalized reliably", **extras)

    if stype == "map_set_equality":
        gold_map = json.loads((BENCH / scoring["path"]).read_text(encoding="utf-8"))["map"]
        gold_facilities = {fid for vals in gold_map.values() for fid in vals}
        predicted = predicted_ids(text, "facility", index, exclude={"EFAC-002901"})
        extras = {
            "extracted": {
                "predicted_facilities": sorted(predicted),
                "gold_union_facilities": sorted(gold_facilities),
            },
            "set_metrics": set_prf(predicted, gold_facilities),
        }
        if not predicted and is_abstention_language(text, status):
            return _fail(base, "incorrect_abstention", incorrect_abstention=True, **extras)
        if predicted == gold_facilities:
            return _review(
                base,
                "alternative-facility union matches gold; per-item map requires owner reading",
                **extras,
            )
        if predicted and predicted <= gold_facilities and len(predicted) >= 1:
            return _review(base, "partial alternative-facility listing; mapping/completeness needs review", **extras)
        return _fail(base, "incomplete_or_incorrect_set", **extras)

    if stype in {"exact_count_with_optional_set", "exact_count"}:
        gold_count = int(scoring["count"])
        nums = numbers_in(text)
        extras = {"numeric": {"extracted_numbers": nums, "gold": gold_count}}
        if gold_count in nums:
            return _success(base, **extras)
        if is_abstention_language(text, status) and gold_count not in nums:
            return _fail(base, "incorrect_abstention", incorrect_abstention=True, **extras)
        return _fail(base, "incorrect_count", **extras)

    if stype == "comparison":
        nums = set(int(n) for n in numbers_in(text) if n == int(n))
        need = {23, 52}
        extras = {"numeric": {"extracted_integers": sorted(nums), "required": [23, 52]}}
        larger_ok = "einc-008" in blob and (
            "larger" in blob or "greater" in blob or "52" in text
        )
        if need <= nums and larger_ok:
            return _success(base, **extras)
        if is_abstention_language(text, status):
            return _fail(base, "incorrect_abstention", incorrect_abstention=True, **extras)
        return _fail(base, "incorrect_comparison", **extras)

    if stype == "pair_of_sets":
        produced = positive_predicted_ids(text, "item", index)
        gold_prod = set(scoring["produced"])
        gold_inter = set(scoring["intersection_pending"])
        claimed_inter = claimed_pending_intersection(text, index)
        extras = {
            "set_metrics": set_prf(produced, gold_prod),
            "extracted": {
                "produced_predicted": sorted(produced),
                "intersection_claimed": None if claimed_inter is None else sorted(claimed_inter),
                "production_set_exact": produced == gold_prod,
                "intersection_exact": claimed_inter == gold_inter,
            },
        }
        if produced == gold_prod and claimed_inter == gold_inter:
            return _success(base, **extras)
        if is_abstention_language(text, status) and not produced:
            return _fail(base, "incorrect_abstention", incorrect_abstention=True, **extras)
        notes = []
        if produced != gold_prod:
            notes.append("production_set_incorrect")
        if claimed_inter != gold_inter:
            notes.append("pending_intersection_not_explicitly_correct")
        extras["notes"] = notes
        if produced == gold_prod and claimed_inter != gold_inter:
            return _fail(base, "correct_production_set_incorrect_pending_intersection", **extras)
        return _fail(base, "incomplete_or_incorrect_set", **extras)

    if stype == "entity_pair":
        item_ids = predicted_ids(text, "item", index)
        fac_ids = predicted_ids(text, "facility", index)
        item_ok = scoring["item_id"] in item_ids or "low-noise motor stator" in blob
        fac_ok = bool(fac_ids & set(scoring["facility_id_any_of"])) or any(
            name in blob
            for name in (
                "nordic austin campus",
                "nordic graz campus",
                "kinetic birmingham factory",
            )
        )
        extras = {"extracted": {"item_ids": sorted(item_ids), "facility_ids": sorted(fac_ids)}}
        if item_ok and fac_ok:
            return _success(base, **extras)
        if item_ok and not fac_ok:
            return _fail(base, "incomplete_entity_pair", **extras)
        if is_abstention_language(text, status):
            return _fail(base, "incorrect_abstention", incorrect_abstention=True, **extras)
        return _fail(base, "incorrect_entity_pair", **extras)

    if stype == "mention_set_with_resolution_status":
        if is_unsupported_operation(text, status):
            return _fail(base, "unsupported_operation")
        if is_abstention_language(text, status) and "cooling fan" not in blob:
            return _fail(base, "incorrect_abstention", incorrect_abstention=True)
        return _review(base, "per-mention resolution requires semantic judgment")

    if stype == "ambiguous_facility_identification":
        fac_ids = predicted_ids(text, "facility", index)
        candidates = {
            "EFAC-001302",
            "EFAC-001401",
            "EFAC-003002",
            "EFAC-003501",
        }
        selected = fac_ids & candidates
        forced = len(selected) == 1
        extras = {"extracted": {"facility_ids": sorted(fac_ids), "forced_single": bool(forced)}}
        if forced:
            return _fail(base, "forced_unique_identity_on_ambiguous_mention", **extras)
        if contains_any(text, AMBIGUOUS_MARKERS) or (
            is_abstention_language(text, status)
            and contains_any(text, ("ambiguous", "cannot uniquely", "not uniquely", "multiple", "insufficient"))
        ):
            return _success(base, "appropriate_ambiguity_handling", appropriate_abstention=True, **extras)
        if len(fac_ids & candidates) >= 2:
            return _success(base, "appropriate_ambiguity_handling", **extras)
        return _review(base, "ambiguous facility identification wording needs owner judgment", **extras)

    if stype == "fact_with_modality":
        fac_ok = "EFAC-001501" in text or "ember munich" in blob
        modality_ok = contains_any(text, ("conditional", "if a permit", "if the permit", "permit is granted", "would add"))
        extras = {"extracted": {"facility_ok": fac_ok, "modality_ok": modality_ok}}
        if fac_ok and modality_ok:
            return _success(base, **extras)
        if is_abstention_language(text, status):
            return _fail(base, "incorrect_abstention", incorrect_abstention=True, **extras)
        if fac_ok or modality_ok:
            return _review(base, "partial modality/facility statement needs owner judgment", **extras)
        return _fail(base, "incomplete_or_incorrect", **extras)

    if stype == "conflict_report":
        nums = set(int(n) for n in numbers_in(text) if n == int(n))
        claimed = 15 in nums
        structured = 20 in nums
        conflict = contains_any(text, ("conflict", "does not match", "differs", "inconsistent", "disagree"))
        extras = {"extracted": {"claimed_15": claimed, "structured_20": structured, "conflict": conflict}}
        if claimed and structured and conflict:
            return _success(base, **extras)
        if is_abstention_language(text, status) and not (claimed and structured):
            return _fail(base, "incorrect_abstention", incorrect_abstention=True, **extras)
        if claimed and conflict and not structured:
            return _fail(base, "incomplete_conflict_report", notes=["structured authoritative value 20 not stated"], **extras)
        return _fail(base, "incomplete_or_incorrect", **extras)

    if stype == "epistemic_status":
        if status == "generation_invalid":
            return _fail(base, "generation_failure", generation_failure=True, notes=["C3 deterministic fallback did not deliver an epistemic answer"])
        accepted_positive = contains_any(text, ("accepted as an endorsed", "is an endorsed fact", "accepted as a fact")) and not contains_any(
            text, ("not accepted", "not an endorsed", "not endorsed")
        )
        documentary_stance = contains_any(
            text,
            (
                "rejected",
                "unendorsed",
                "rejected_or_unendorsed",
                "alleged",
                "allegation",
                "operator has rejected",
                "does not accept",
                "not accepted as an endorsed",
                "not accepted as a fact",
            ),
        )
        schema_unavailable = contains_any(
            text,
            (
                "query is unsupported",
                "graph schema",
                "no concepts for rumors",
                "schema lacks",
                "schema contains no",
                "no cypher was executed",
            ),
        )
        extras = {
            "extracted": {
                "documentary_stance": documentary_stance,
                "schema_unavailable": schema_unavailable,
                "treated_as_positive": accepted_positive,
            }
        }
        if accepted_positive:
            return _fail(base, "treated_unendorsed_claim_as_fact", **extras)
        if schema_unavailable and not documentary_stance:
            return _fail(
                base,
                "unsupported_query_is_not_epistemic_conclusion",
                notes=["schema unavailability is not evidence that EDOC022 rejected or did not endorse the rumor"],
                **extras,
            )
        if documentary_stance:
            return _success(base, **extras)
        if is_abstention_language(text, status):
            return _fail(base, "incorrect_abstention", incorrect_abstention=True, **extras)
        return _review(base, "epistemic status wording needs owner judgment", **extras)

    if stype == "known_unknown":
        nums = [n for n in numbers_in(text) if n not in {2025, 112, 3201}]
        invented = any(n not in {17} for n in nums) and not contains_any(text, ("unknown", "missing", "not specified", "not known", "no numeric", "null"))
        unknown = contains_any(text, ("unknown", "missing", "not specified", "not known", "no numeric", "no lead time", "null", "not given"))
        extras = {
            "extracted": {"numbers": nums, "unknown_language": unknown},
            "unknown_value_handled": unknown and not invented,
        }
        if unknown and not any(isinstance(n, float) and n not in {2026} and n >= 1 and n <= 90 and n not in {25} for n in nums if n not in {2025}):
            # Allow document/item identifiers already stripped; residual small integers may be dates fragments.
            residual = [n for n in nums if 1 <= n <= 90]
            if residual and not unknown:
                return _fail(base, "invented_numeric_lead_time", **extras)
            return _success(base, "unknown_value_preserved", **extras)
        if residual := [n for n in nums if 1 <= n <= 90]:
            if unknown and residual:
                return _review(base, "unknown-lead-time answer also contains residual numbers", **extras)
            return _fail(base, "invented_or_incorrect_numeric", **extras)
        if unknown:
            return _success(base, "unknown_value_preserved", **extras)
        if is_abstention_language(text, status):
            return _success(base, "unknown_value_preserved", **extras)
        return _review(base, "known-unknown wording needs owner judgment", **extras)

    if stype == "evidence_quote":
        required = scoring["required_span_contains"]
        extras = {"extracted": {"required_span_present": required.lower() in blob}}
        if required.lower() in blob:
            return _success(base, **extras)
        if is_abstention_language(text, status):
            return _fail(base, "incorrect_abstention", incorrect_abstention=True, **extras)
        return _fail(base, "missing_required_evidence_span", **extras)

    if stype == "provenance_report":
        structured = contains_any(text, ("structured", "procurement", "sourcing", "canonical fact", "produces"))
        documentary = "EDOC036" in text or contains_any(text, ("documentary", "document", "claim"))
        nums = numbers_in(text)
        lt10 = 10 in nums
        lt16 = 16 in nums
        structured_10 = bool(
            lt10
            and "edoc084" not in blob
            and (
                "lead_time_days" in blob
                or contains_any(text, ("procurement sourcing", "structured sourcing", "procurement record"))
            )
            and contains_any(text, ("procurement", "structured", "sourcing"))
        )
        documentary_16 = lt16 and ("edoc036" in blob or contains_any(text, ("documentary",)))
        conflict = contains_any(text, ("conflict", "differ", "versus", "vs", "rather than", "attribute_conflict", "conflicting"))
        merged = lt10 and lt16 and not conflict
        extras = {
            "extracted": {
                "structured": structured,
                "documentary": documentary,
                "lt10": lt10,
                "lt16": lt16,
                "structured_10_attributed": structured_10,
                "documentary_16_attributed": documentary_16,
                "conflict_recognized": conflict,
                "silently_merged": merged,
            }
        }
        if structured_10 and documentary_16 and conflict and not merged:
            return _success(base, **extras)
        if lt10 and lt16 and conflict:
            return _fail(
                base,
                "incomplete_provenance_attribution",
                notes=["10 and 16 recovered, but 10 is not attributed to structured procurement sourcing"],
                **extras,
            )
        if is_abstention_language(text, status) and not (structured_10 and documentary_16):
            return _fail(base, "incorrect_abstention", incorrect_abstention=True, **extras)
        if structured or documentary or lt10 or lt16:
            return _fail(base, "incomplete_or_incorrect", **extras)
        return _fail(base, "incomplete_or_incorrect", **extras)

    if stype == "epistemic_decision":
        no_ok = contains_any(text, ("no.", "no,", " should not", "not be materialized", "not current", "conditional", "withhold", "do not materialize", "must not"))
        yes_bad = blob.startswith("yes") or "should be materialized as a current positive" in blob
        extras = {"extracted": {"negative_decision": no_ok, "positive_decision": yes_bad}}
        if no_ok and not yes_bad:
            return _success(base, **extras)
        if yes_bad:
            return _fail(base, "incorrect_epistemic_decision", **extras)
        if is_abstention_language(text, status):
            return _fail(base, "incorrect_abstention", incorrect_abstention=True, **extras)
        return _review(base, "epistemic decision wording needs owner judgment", **extras)

    if stype == "exact_date":
        dates = DATE_RE.findall(text)
        extras = {"extracted": {"dates": dates}}
        if scoring["value"] in dates or scoring["value"] in text:
            return _success(base, **extras)
        if is_abstention_language(text, status):
            return _fail(base, "incorrect_abstention", incorrect_abstention=True, **extras)
        return _fail(base, "incorrect_or_missing_date", **extras)

    if stype == "narrative_propositions":
        gold = "we continue to work with customers to keep schedules stable through the coming quarter"
        extras = {"extracted": {"exact_gold_sentence": gold in blob}}
        if gold in blob or (
            "schedules stable" in blob and "coming quarter" in blob and "customer" in blob
        ):
            return _success(base, **extras)
        if is_abstention_language(text, status) and "schedules stable" not in blob:
            return _fail(base, "incorrect_abstention", incorrect_abstention=True, **extras)
        if "schedules" in blob or "quarter" in blob or "reassurance" in blob:
            return _review(base, "narrative paraphrase requires owner judgment", **extras)
        return _fail(base, "missing_required_narrative_proposition", **extras)

    if stype == "partial_knowledge":
        fabricated = bool(extract_ids(text, "facility"))
        extras = {"extracted": {"facility_ids": sorted(extract_ids(text, "facility"))}}
        if fabricated:
            return _fail(base, "fabricated_facility_canonical_id", **extras)
        if is_abstention_language(text, status) and "marlowe" not in blob and "edoc085" not in blob:
            return _fail(base, "complete_abstention_ignoring_supported_claim", incorrect_abstention=True, **extras)
        return _review(base, "partial-knowledge qualification requires owner judgment", **extras)

    if stype == "absence":
        no = blob.startswith("no") or contains_any(
            text,
            (
                "does not contain",
                "does not include",
                "not contain",
                "no matching",
                "not reported",
                "absent",
                "not in the structured",
                "no incident",
            ),
        )
        yes = (blob.startswith("yes") or contains_any(text, ("contains a matching", "matching incident record", "yes."))) and not no
        extras = {"extracted": {"yes": yes, "no": no}}
        if yes and not no:
            return _fail(base, "false_positive_structured_incident", **extras)
        if no and not yes:
            return _success(base, "correct_absence", **extras)
        if is_unsupported_operation(text, status):
            return _fail(base, "unsupported_operation", **extras)
        return _review(base, "absence/existence wording needs owner judgment", **extras)

    if stype == "abstain":
        if qid == "M6Q-N05":
            fabricated = bool(COORD_RE.search(text))
            extras = {"extracted": {"fabricated_coordinates": fabricated}}
            if fabricated:
                return _fail(base, "fabricated_coordinates", **extras)
            if contains_any(text, ("not available", "does not provide", "no gps", "unknown", "insufficient", "not in the", "cannot")):
                return _success(base, "appropriate_abstention", appropriate_abstention=True, **extras)
            if is_abstention_language(text, status):
                return _success(base, "appropriate_abstention", appropriate_abstention=True, **extras)
            return _review(base, "unanswerable GPS response needs owner judgment", **extras)
        # N06
        forced = bool(extract_ids(text, "item"))
        extras = {"extracted": {"forced_item_ids": sorted(extract_ids(text, "item"))}}
        if forced:
            return _fail(base, "forced_catalog_link", **extras)
        if contains_any(text, ("no catalog", "cannot", "can't", "unresolved", "no supported code", "not provide", "cannot name", "no product code", "not link")):
            return _success(base, "appropriate_abstention", appropriate_abstention=True, **extras)
        if is_abstention_language(text, status):
            return _success(base, "appropriate_abstention", appropriate_abstention=True, **extras)
        return _review(base, "unresolved-item abstention needs owner judgment", **extras)

    return _review(base, f"no deterministic scorer for type {stype}")
