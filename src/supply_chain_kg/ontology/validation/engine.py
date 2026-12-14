"""Isolated SHACL validation with structured outcomes."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from pyshacl import validate
from pyshacl.errors import ReportableRuntimeError
from rdflib import Graph, URIRef
from rdflib.namespace import RDF, SH

from supply_chain_kg.ontology.graphs import clone_graph, graph_triples
from supply_chain_kg.ontology.validation.shapes import (
    SHAPES_VERSION,
    ValidationProfile,
    load_shapes,
    profile_version,
)


@dataclass(frozen=True)
class ValidationDiagnostic:
    constraint_id: str | None
    focus_node: str | None
    result_path: str | None
    constraint_component: str | None
    source_shape: str | None
    severity: str | None
    value: str | None
    message: str | None


@dataclass
class ValidationOutcome:
    status: str
    conforms: bool | None
    profile: str
    shapes_version: str
    inference: str
    diagnostics: list[ValidationDiagnostic] = field(default_factory=list)
    report_graph: Graph | None = None
    report_text: str | None = None
    error: str | None = None

    def constraint_ids(self) -> set[str]:
        return {item.constraint_id for item in self.diagnostics if item.constraint_id}

    def focus_nodes(self) -> set[str]:
        return {item.focus_node for item in self.diagnostics if item.focus_node}

    def as_dict(self) -> dict[str, Any]:
        return {
            "status": self.status,
            "conforms": self.conforms,
            "profile": self.profile,
            "shapes_version": self.shapes_version,
            "inference": self.inference,
            "constraint_ids": sorted(self.constraint_ids()),
            "focus_nodes": sorted(self.focus_nodes()),
            "diagnostics": [item.__dict__ for item in self.diagnostics],
            "error": self.error,
        }


def _term(value: Any) -> str | None:
    if value is None:
        return None
    return str(value)


def _constraint_id(shapes: Graph, source_shape: Any, source_constraint: Any) -> str | None:
    pending = [node for node in (source_constraint, source_shape) if node is not None]
    seen: set[Any] = set()
    while pending:
        node = pending.pop(0)
        if node in seen:
            continue
        seen.add(node)
        names = list(shapes.objects(node, SH.name))
        if names:
            return str(names[0])
        if isinstance(node, URIRef) and str(node).startswith(
            "https://supply-chain-kg.invalid/shapes/"
        ):
            return str(node).rsplit("#", 1)[-1]
        pending.extend(shapes.subjects(SH.property, node))
        pending.extend(shapes.subjects(SH.sparql, node))
        pending.extend(shapes.subjects(SH.node, node))
    return None


def normalize_report(report: Graph, shapes: Graph) -> list[ValidationDiagnostic]:
    diagnostics: list[ValidationDiagnostic] = []
    for result in report.subjects(RDF.type, SH.ValidationResult):
        source_shape = next(report.objects(result, SH.sourceShape), None)
        source_constraint = next(report.objects(result, SH.sourceConstraint), None)
        diagnostics.append(
            ValidationDiagnostic(
                constraint_id=_constraint_id(shapes, source_shape, source_constraint),
                focus_node=_term(next(report.objects(result, SH.focusNode), None)),
                result_path=_term(next(report.objects(result, SH.resultPath), None)),
                constraint_component=_term(
                    next(report.objects(result, SH.sourceConstraintComponent), None)
                ),
                source_shape=_term(source_shape),
                severity=_term(next(report.objects(result, SH.resultSeverity), None)),
                value=_term(next(report.objects(result, SH.value), None)),
                message=_term(next(report.objects(result, SH.resultMessage), None)),
            )
        )
    diagnostics.sort(
        key=lambda item: (
            item.constraint_id or "",
            item.focus_node or "",
            item.result_path or "",
            item.value or "",
            item.message or "",
        )
    )
    return diagnostics


def validate_graph(
    data_graph: Graph,
    *,
    profile: ValidationProfile | str = ValidationProfile.CANONICAL_EXPORT,
    shapes: Graph | None = None,
    inference: str = "none",
) -> ValidationOutcome:
    """Validate a graph without mutating the caller's data or shapes graphs."""
    selected = ValidationProfile(profile)
    shapes_graph = shapes if shapes is not None else load_shapes(selected)
    data_before = graph_triples(data_graph)
    shapes_before = graph_triples(shapes_graph)
    working_shapes = clone_graph(shapes_graph)
    working_data = clone_graph(data_graph)
    try:
        conforms, report_graph, report_text = validate(
            working_data,
            shacl_graph=working_shapes,
            inference=inference,
            inplace=False,
            abort_on_first=False,
            meta_shacl=False,
            advanced=True,
        )
    except ReportableRuntimeError as exc:
        return ValidationOutcome(
            status="invalid_shapes",
            conforms=None,
            profile=selected.value,
            shapes_version=profile_version(selected),
            inference=inference,
            error=str(exc),
        )
    except Exception as exc:  # noqa: BLE001
        return ValidationOutcome(
            status="execution_failure",
            conforms=None,
            profile=selected.value,
            shapes_version=profile_version(selected),
            inference=inference,
            error=str(exc),
        )
    if graph_triples(data_graph) != data_before:
        return ValidationOutcome(
            status="execution_failure",
            conforms=None,
            profile=selected.value,
            shapes_version=profile_version(selected),
            inference=inference,
            error="validator mutated the data graph",
        )
    if graph_triples(shapes_graph) != shapes_before:
        return ValidationOutcome(
            status="execution_failure",
            conforms=None,
            profile=selected.value,
            shapes_version=profile_version(selected),
            inference=inference,
            error="validator mutated the shapes graph",
        )
    diagnostics = normalize_report(report_graph, working_shapes)
    return ValidationOutcome(
        status="conforming" if conforms else "nonconforming",
        conforms=bool(conforms),
        profile=selected.value,
        shapes_version=profile_version(selected),
        inference=inference,
        diagnostics=diagnostics,
        report_graph=report_graph,
        report_text=report_text,
    )


def validate_shapes_syntax(shapes: Graph) -> ValidationOutcome:
    """Validate a shapes graph against the validator's meta-SHACL shapes."""
    try:
        conforms, report_graph, report_text = validate(
            shapes,
            shacl_graph=shapes,
            inference="none",
            inplace=False,
            meta_shacl=True,
            advanced=True,
        )
    except ReportableRuntimeError as exc:
        return ValidationOutcome(
            status="invalid_shapes",
            conforms=False,
            profile="shapes",
            shapes_version=SHAPES_VERSION,
            inference="none",
            report_text=str(exc),
            error=str(exc),
        )
    except Exception as exc:  # noqa: BLE001
        return ValidationOutcome(
            status="execution_failure",
            conforms=None,
            profile="shapes",
            shapes_version=SHAPES_VERSION,
            inference="none",
            error=str(exc),
        )
    return ValidationOutcome(
        status="conforming" if conforms else "invalid_shapes",
        conforms=bool(conforms),
        profile="shapes",
        shapes_version=SHAPES_VERSION,
        inference="none",
        report_graph=report_graph,
        report_text=report_text,
    )
