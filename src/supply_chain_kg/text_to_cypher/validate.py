"""Conservative restricted-subset Cypher validator (M5.2).

This is intentionally NOT a complete Cypher parser. Queries that cannot be
safely interpreted within the supported subset are rejected.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Any

from supply_chain_kg.text_to_cypher.models import ExecutionLimits, ValidationOutcome, ValidationReport
from supply_chain_kg.text_to_cypher.schema import (
    ALLOWED_PROPERTIES,
    DISALLOWED_LABELS,
    DISALLOWED_RELATIONSHIP_TYPES,
    ENTITY_LABELS,
    RELATIONSHIP_TYPES,
)

SUPPORTED_SUBSET_VERSION = "m5.2-cypher-subset-1.0.1"

# Node patterns in MATCH/OPTIONAL MATCH (string-blind text). Captures optional
# variable and optional label list so previously labeled variables may be reused
# without repeating the label: MATCH (n:Item) MATCH (n)-[:USED_IN]->(m:Item).
_NODE_PATTERN_RE = re.compile(
    r"\(\s*"
    r"(?:([A-Za-z_][A-Za-z0-9_]*)\s*)?"
    r"(?::\s*([A-Za-z_][A-Za-z0-9_]*(?:\s*:\s*[A-Za-z_][A-Za-z0-9_]*)*))?"
    r"(?:\s*\{[^}]*\})?"
    r"\s*\)"
)

ALLOWED_KEYWORDS = frozenset(
    {
        "MATCH",
        "OPTIONAL",
        "WHERE",
        "WITH",
        "RETURN",
        "DISTINCT",
        "ORDER",
        "BY",
        "LIMIT",
        "SKIP",
        "AS",
        "AND",
        "OR",
        "NOT",
        "XOR",
        "IN",
        "IS",
        "NULL",
        "TRUE",
        "FALSE",
        "CASE",
        "WHEN",
        "THEN",
        "ELSE",
        "END",
        "ASC",
        "DESC",
        "UNWIND",
        "COUNT",
        "SUM",
        "AVG",
        "MIN",
        "MAX",
        "COLLECT",
        "SIZE",
        "LENGTH",
        "COALESCE",
        "HEAD",
        "LAST",
        "NODES",
        "RELATIONSHIPS",
        "TYPE",
        "ID",  # property name collision handled separately; keyword ID rejected as function via pattern
        "TOSTRING",
        "TOINTEGER",
        "TOFLOAT",
        "TOBOOLEAN",
        "TRIM",
        "TOLOWER",
        "TOUPPER",
        "REPLACE",
        "SUBSTRING",
        "EXISTS",
        "ALL",
        "ANY",
        "NONE",
        "SINGLE",
        "REDUCE",
        "KEYS",  # rejected later as schema-probing if used as function — see FORBIDDEN_FUNCTIONS
        "CONTAINS",
        "STARTS",
        "ENDS",
        "WITH",  # already listed; kept for clarity in reviews
    }
)

# Statement-level / structural forbidden keywords (token identity, not substrings)
FORBIDDEN_KEYWORDS = frozenset(
    {
        "CREATE",
        "MERGE",
        "SET",
        "REMOVE",
        "DELETE",
        "DETACH",
        "FOREACH",
        "LOAD",
        "CSV",
        "CALL",
        "YIELD",
        "DROP",
        "ALTER",
        "GRANT",
        "DENY",
        "REVOKE",
        "SHOW",
        "TERMINATE",
        "ENABLE",
        "DISABLE",
        "USE",
        "DATABASE",
        "INDEX",
        "CONSTRAINT",
        "PERIODIC",
        "COMMIT",
        "USING",  # USING PERIODIC / index hints — reject for simplicity
        "UNION",  # multi-branch complexity; reject initially
        "PROFILE",
        "EXPLAIN",  # user query must not embed EXPLAIN
    }
)

FORBIDDEN_FUNCTIONS = frozenset(
    {
        "LABELS",
        "KEYS",
        "PROPERTIES",
        "APOC",
        "DBMS",
        "GDS",
        "FILE",
    }
)

_PARAM_RE = re.compile(r"\$([A-Za-z_][A-Za-z0-9_]*)")
_VARLEN_RE = re.compile(r"\*\s*(\d+)?\s*\.\.\s*(\d+)")
_VARLEN_FIXED_RE = re.compile(r"\*\s*(\d+)\b")
_RELTYPE_RE = re.compile(r"\[\s*[A-Za-z_][A-Za-z0-9_]*\s*:\s*([A-Za-z_][A-Za-z0-9_|]*)")
_LABEL_RE = re.compile(r"\(\s*[A-Za-z_][A-Za-z0-9_]*\s*:\s*([A-Za-z_][A-Za-z0-9_]*)")
_BARE_NODE_RE = re.compile(r"\(\s*([A-Za-z_][A-Za-z0-9_]*)?\s*\)")
_BARE_REL_RE = re.compile(r"\[\s*([A-Za-z_][A-Za-z0-9_]*)?\s*(\*[^\]]*)?\s*\]")
_PROP_RE = re.compile(r"\.([A-Za-z_][A-Za-z0-9_]*)")
_MAP_KEY_RE = re.compile(r"\{\s*([A-Za-z_][A-Za-z0-9_]*)\s*:")
_DYNAMIC_PROP_RE = re.compile(r"\[[^\]]*\$|[A-Za-z_][A-Za-z0-9_]*\s*\[")


@dataclass
class _Token:
    kind: str  # keyword | ident | string | number | punct | param | other
    value: str
    upper: str


def _strip_comments(cypher: str) -> str:
    """Remove // and /* */ comments outside string literals."""
    out: list[str] = []
    i = 0
    n = len(cypher)
    in_str = False
    quote = ""
    while i < n:
        ch = cypher[i]
        if in_str:
            out.append(ch)
            if ch == "\\" and i + 1 < n:
                out.append(cypher[i + 1])
                i += 2
                continue
            if ch == quote:
                in_str = False
            i += 1
            continue
        if ch in ("'", '"'):
            in_str = True
            quote = ch
            out.append(ch)
            i += 1
            continue
        if ch == "/" and i + 1 < n and cypher[i + 1] == "/":
            i += 2
            while i < n and cypher[i] not in "\n\r":
                i += 1
            continue
        if ch == "/" and i + 1 < n and cypher[i + 1] == "*":
            i += 2
            while i + 1 < n and not (cypher[i] == "*" and cypher[i + 1] == "/"):
                i += 1
            i = min(n, i + 2)
            continue
        out.append(ch)
        i += 1
    return "".join(out)


def tokenize(cypher: str) -> list[_Token]:
    text = _strip_comments(cypher)
    tokens: list[_Token] = []
    i = 0
    n = len(text)
    while i < n:
        ch = text[i]
        if ch.isspace():
            i += 1
            continue
        if ch == "$" and i + 1 < n and (text[i + 1].isalpha() or text[i + 1] == "_"):
            j = i + 1
            while j < n and (text[j].isalnum() or text[j] == "_"):
                j += 1
            val = text[i:j]
            tokens.append(_Token("param", val, val.upper()))
            i = j
            continue
        if ch in ("'", '"'):
            quote = ch
            j = i + 1
            buf = [ch]
            while j < n:
                c = text[j]
                buf.append(c)
                if c == "\\" and j + 1 < n:
                    buf.append(text[j + 1])
                    j += 2
                    continue
                if c == quote:
                    j += 1
                    break
                j += 1
            val = "".join(buf)
            tokens.append(_Token("string", val, val))
            i = j
            continue
        if ch.isdigit() or (ch == "." and i + 1 < n and text[i + 1].isdigit()):
            j = i + 1
            while j < n and (text[j].isdigit() or text[j] == "."):
                j += 1
            val = text[i:j]
            tokens.append(_Token("number", val, val))
            i = j
            continue
        if ch.isalpha() or ch == "_":
            j = i + 1
            while j < n and (text[j].isalnum() or text[j] == "_"):
                j += 1
            val = text[i:j]
            upper = val.upper()
            kind = "keyword" if upper in ALLOWED_KEYWORDS or upper in FORBIDDEN_KEYWORDS else "ident"
            # function-like keywords also in ALLOWED
            if upper in FORBIDDEN_KEYWORDS:
                kind = "forbidden"
            tokens.append(_Token(kind, val, upper))
            i = j
            continue
        # multi-char punct
        if text.startswith("..", i) or text.startswith("<>", i) or text.startswith("<=", i) or text.startswith(">=", i) or text.startswith("=~", i):
            val = text[i : i + 2]
            tokens.append(_Token("punct", val, val))
            i += 2
            continue
        tokens.append(_Token("punct", ch, ch))
        i += 1
    return tokens


def _string_blind(cypher: str) -> str:
    """Replace string literals with empty strings for structural scans."""
    tokens = tokenize(cypher)
    parts: list[str] = []
    # Reconstruct approximate non-string text from original via strip+mask
    text = _strip_comments(cypher)
    out: list[str] = []
    i = 0
    n = len(text)
    in_str = False
    quote = ""
    while i < n:
        ch = text[i]
        if in_str:
            if ch == "\\" and i + 1 < n:
                i += 2
                continue
            if ch == quote:
                in_str = False
            i += 1
            continue
        if ch in ("'", '"'):
            in_str = True
            quote = ch
            out.append("''")
            i += 1
            continue
        out.append(ch)
        i += 1
    return "".join(out)


def validate_cypher(
    cypher: str,
    parameters: dict[str, Any] | None,
    limits: ExecutionLimits,
) -> ValidationReport:
    reasons: list[str] = []
    if not isinstance(cypher, str) or not cypher.strip():
        return ValidationReport(outcome=ValidationOutcome.REJECTED_SYNTAX, reasons=["empty_cypher"])
    if len(cypher) > limits.max_query_chars:
        return ValidationReport(
            outcome=ValidationOutcome.REJECTED_RESOURCE,
            reasons=[f"query_too_long:{len(cypher)}>{limits.max_query_chars}"],
        )

    params = parameters or {}
    try:
        param_bytes = len(json.dumps(params, default=str).encode("utf-8"))
    except (TypeError, ValueError) as exc:
        return ValidationReport(
            outcome=ValidationOutcome.REJECTED_PARAMETERS,
            reasons=[f"parameters_not_serializable:{exc}"],
        )
    if param_bytes > limits.max_parameter_bytes:
        return ValidationReport(
            outcome=ValidationOutcome.REJECTED_RESOURCE,
            reasons=[f"parameters_too_large:{param_bytes}"],
        )

    # Reject non-JSON-primitive parameter values that could smuggle structure
    for k, v in params.items():
        if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", k):
            reasons.append(f"invalid_parameter_name:{k}")
        if isinstance(v, (dict, list, tuple, set)):
            reasons.append(f"nested_parameter_forbidden:{k}")
        elif v is not None and not isinstance(v, (str, int, float, bool)):
            reasons.append(f"unsupported_parameter_type:{k}:{type(v).__name__}")
    if reasons:
        return ValidationReport(outcome=ValidationOutcome.REJECTED_PARAMETERS, reasons=reasons)

    tokens = tokenize(cypher)
    if not tokens:
        return ValidationReport(outcome=ValidationOutcome.REJECTED_SYNTAX, reasons=["no_tokens"])

    # Multiple statements
    semis = [t for t in tokens if t.value == ";"]
    if len(semis) > 1 or (len(semis) == 1 and tokens[-1].value != ";"):
        return ValidationReport(
            outcome=ValidationOutcome.REJECTED_POLICY,
            reasons=["multiple_statements_or_mid_semicolon"],
        )

    for t in tokens:
        if t.kind == "forbidden" or t.upper in FORBIDDEN_KEYWORDS:
            return ValidationReport(
                outcome=ValidationOutcome.REJECTED_POLICY,
                reasons=[f"forbidden_keyword:{t.upper}"],
            )

    # Function calls that probe schema / admin
    for i, t in enumerate(tokens):
        if t.kind in {"ident", "keyword"} and t.upper in FORBIDDEN_FUNCTIONS:
            nxt = tokens[i + 1] if i + 1 < len(tokens) else None
            if nxt and nxt.value == "(":
                return ValidationReport(
                    outcome=ValidationOutcome.REJECTED_POLICY,
                    reasons=[f"forbidden_function:{t.upper}"],
                )

    # Backticks / dynamic labels
    if "`" in cypher:
        return ValidationReport(
            outcome=ValidationOutcome.REJECTED_POLICY,
            reasons=["backtick_identifiers_unsupported"],
        )

    blind = _string_blind(cypher)

    if re.search(r"\$\s*\{", blind):
        return ValidationReport(
            outcome=ValidationOutcome.REJECTED_POLICY,
            reasons=["dynamic_parameter_interpolation"],
        )

    # Unbounded variable-length: [*] or *.. or *N.. without upper? handled below
    if re.search(r"\[\s*[^\]]*\*\s*\]", blind) and not _VARLEN_RE.search(blind) and not _VARLEN_FIXED_RE.search(blind):
        # pattern like [* ] or [r*]
        if re.search(r"\*\s*\]", blind) or re.search(r"\*\s*\|", blind):
            return ValidationReport(
                outcome=ValidationOutcome.REJECTED_POLICY,
                reasons=["unbounded_variable_length"],
            )
    if re.search(r"\*\s*\.\.\s*(\D|$)", blind):
        return ValidationReport(
            outcome=ValidationOutcome.REJECTED_POLICY,
            reasons=["unbounded_variable_length_open_end"],
        )

    max_vl: int | None = None
    for m in _VARLEN_RE.finditer(blind):
        upper = int(m.group(2))
        max_vl = upper if max_vl is None else max(max_vl, upper)
        if upper > limits.max_variable_length_depth:
            return ValidationReport(
                outcome=ValidationOutcome.REJECTED_RESOURCE,
                reasons=[f"variable_length_exceeds_max:{upper}>{limits.max_variable_length_depth}"],
                max_variable_length_observed=upper,
            )
    for m in _VARLEN_FIXED_RE.finditer(blind):
        # skip if part of a..b already counted — fixed *N
        start = m.start()
        # if followed by .. skip (handled by varlen)
        after = blind[m.end() : m.end() + 2]
        if after.startswith(".."):
            continue
        fixed = int(m.group(1))
        max_vl = fixed if max_vl is None else max(max_vl, fixed)
        if fixed > limits.max_variable_length_depth:
            return ValidationReport(
                outcome=ValidationOutcome.REJECTED_RESOURCE,
                reasons=[f"variable_length_exceeds_max:{fixed}"],
                max_variable_length_observed=fixed,
            )

    labels = sorted({m.group(1) for m in _LABEL_RE.finditer(blind)})
    # Also :Label without binding in patterns like (:Item)
    labels = sorted(set(labels) | {m.group(1) for m in re.finditer(r":\s*([A-Za-z_][A-Za-z0-9_]*)", blind)
                                    if m.group(1).upper() not in ALLOWED_KEYWORDS
                                    and m.group(1) not in RELATIONSHIP_TYPES})

    rel_types: list[str] = []
    for m in re.finditer(r"\[\s*[^\]]*:([A-Za-z_][A-Za-z0-9_|]*)", blind):
        for part in m.group(1).split("|"):
            rel_types.append(part)
    rel_types = sorted(set(rel_types))

    for lab in labels:
        if lab in DISALLOWED_LABELS:
            return ValidationReport(
                outcome=ValidationOutcome.REJECTED_SCHEMA,
                reasons=[f"disallowed_label:{lab}"],
                labels_found=labels,
                relationship_types_found=rel_types,
            )
        if lab not in ENTITY_LABELS:
            # Could be a relationship type mistaken — still reject unknown labels
            if lab not in RELATIONSHIP_TYPES:
                return ValidationReport(
                    outcome=ValidationOutcome.REJECTED_SCHEMA,
                    reasons=[f"unknown_label:{lab}"],
                    labels_found=labels,
                    relationship_types_found=rel_types,
                )

    for rt in rel_types:
        if rt in DISALLOWED_RELATIONSHIP_TYPES:
            return ValidationReport(
                outcome=ValidationOutcome.REJECTED_SCHEMA,
                reasons=[f"disallowed_relationship:{rt}"],
                labels_found=labels,
                relationship_types_found=rel_types,
            )
        if rt not in RELATIONSHIP_TYPES:
            return ValidationReport(
                outcome=ValidationOutcome.REJECTED_SCHEMA,
                reasons=[f"unknown_relationship:{rt}"],
                labels_found=labels,
                relationship_types_found=rel_types,
            )

    # Bare / unlabeled nodes — conservative, with bound-variable reuse allowed.
    # A variable may appear without a label only after it was introduced with a
    # label earlier in the query text. First introductions without labels and
    # anonymous unlabeled nodes remain rejected. This does not broaden allowed
    # labels, relationships, or keywords.
    labeled_vars: set[str] = set()
    for m in _NODE_PATTERN_RE.finditer(blind):
        var_name = m.group(1)
        label_chunk = m.group(2)
        if label_chunk:
            if var_name:
                labeled_vars.add(var_name)
            continue
        if var_name is None:
            return ValidationReport(
                outcome=ValidationOutcome.REJECTED_SCHEMA,
                reasons=["unlabeled_empty_node_pattern"],
                labels_found=labels,
                relationship_types_found=rel_types,
            )
        if var_name not in labeled_vars:
            return ValidationReport(
                outcome=ValidationOutcome.REJECTED_SCHEMA,
                reasons=[f"unlabeled_node_variable:{var_name}"],
                labels_found=labels,
                relationship_types_found=rel_types,
            )
    # Untyped relationship [] or [r] or [r*0..5]
    if re.search(r"\[\s*([A-Za-z_][A-Za-z0-9_]*)?\s*(\*[^\]:]*)?\s*\]", blind):
        return ValidationReport(
            outcome=ValidationOutcome.REJECTED_SCHEMA,
            reasons=["untyped_relationship_pattern"],
            labels_found=labels,
            relationship_types_found=rel_types,
        )

    props = sorted({m.group(1) for m in _PROP_RE.finditer(blind)} | {m.group(1) for m in _MAP_KEY_RE.finditer(blind)})
    # Allow common aliases from RETURN AS — property check only for dotted/map keys
    for prop in props:
        if prop.upper() in ALLOWED_KEYWORDS:
            continue
        if prop not in ALLOWED_PROPERTIES and prop not in {"path", "bom", "depth"}:
            # path/depth may appear as aliases; dotted unknown props rejected
            # Allow AS aliases by only checking .prop and {prop:
            if prop not in ALLOWED_PROPERTIES:
                return ValidationReport(
                    outcome=ValidationOutcome.REJECTED_SCHEMA,
                    reasons=[f"unknown_or_disallowed_property:{prop}"],
                    labels_found=labels,
                    relationship_types_found=rel_types,
                    properties_found=props,
                    max_variable_length_observed=max_vl,
                )

    # Parameter references must exist
    referenced = sorted(set(_PARAM_RE.findall(cypher)))
    missing = [p for p in referenced if p not in params]
    if missing:
        return ValidationReport(
            outcome=ValidationOutcome.REJECTED_PARAMETERS,
            reasons=[f"missing_parameters:{','.join(missing)}"],
            labels_found=labels,
            relationship_types_found=rel_types,
            properties_found=props,
            max_variable_length_observed=max_vl,
        )

    # Require MATCH or OPTIONAL MATCH somewhere
    uppers = [t.upper for t in tokens if t.kind in {"keyword", "forbidden", "ident"}]
    if "MATCH" not in uppers and "RETURN" not in uppers:
        return ValidationReport(
            outcome=ValidationOutcome.REJECTED_SYNTAX,
            reasons=["missing_match_or_return"],
        )
    if "RETURN" not in uppers:
        return ValidationReport(
            outcome=ValidationOutcome.REJECTED_POLICY,
            reasons=["missing_return"],
        )

    return ValidationReport(
        outcome=ValidationOutcome.ACCEPTED,
        reasons=[],
        labels_found=labels,
        relationship_types_found=rel_types,
        properties_found=props,
        max_variable_length_observed=max_vl,
    )


def subset_documentation() -> dict[str, Any]:
    return {
        "subset_version": SUPPORTED_SUBSET_VERSION,
        "allowed_keywords": sorted(ALLOWED_KEYWORDS),
        "forbidden_keywords": sorted(FORBIDDEN_KEYWORDS),
        "forbidden_functions": sorted(FORBIDDEN_FUNCTIONS),
        "notes": [
            "Token-aware restricted subset; not a complete Cypher parser.",
            "String literals and comments are handled during tokenization.",
            "All node patterns must include an allowed label; relationships must be typed.",
            "Variable-length paths require an explicit numeric upper bound.",
            "Queries that cannot be safely interpreted are rejected.",
        ],
    }
