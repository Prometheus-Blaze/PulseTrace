"""PulseQL v1.0 typed query language AST and security validation primitives."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field, model_validator

PULSEQL_VERSION = "1.0"

FilterValue = str | int | float | bool | list[str | int | float]

ALLOWED_OPERATORS = frozenset({"=", "!=", ">", ">=", "<", "<=", "CONTAINS", "IN", "NOT_IN"})
STRING_ONLY_OPERATORS = frozenset({"CONTAINS"})


class PulseQLError(ValueError):
    """Base error for PulseQL parsing, validation, and policy checks."""

    def __init__(self, message: str, *, code: str = "PULSEQL_VALIDATION_ERROR") -> None:
        super().__init__(message)
        self.code = code


class PulseQLSyntaxError(PulseQLError):
    def __init__(self, message: str) -> None:
        super().__init__(message, code="PULSEQL_SYNTAX_ERROR")


class PulseQLSecurityError(PulseQLError):
    def __init__(self, message: str) -> None:
        super().__init__(message, code="PULSEQL_SECURITY_VIOLATION")


class FilterPredicate(BaseModel):
    kind: Literal["predicate"] = "predicate"
    field: str = Field(..., min_length=1, max_length=64)
    op: Literal["=", "!=", ">", ">=", "<", "<=", "CONTAINS", "IN", "NOT_IN"]
    value: FilterValue


class FilterGroup(BaseModel):
    kind: Literal["group"] = "group"
    logic: Literal["AND", "OR", "NOT"] = "AND"
    children: list[FilterPredicate | FilterGroup] = Field(..., min_length=1)

    @model_validator(mode="after")
    def _validate_not_arity(self) -> FilterGroup:
        if self.logic == "NOT" and len(self.children) != 1:
            raise ValueError("NOT filter group must wrap exactly one child expression.")
        return self


FilterNode = FilterPredicate | FilterGroup


class PulseQLAggregation(BaseModel):
    func: Literal["COUNT", "AVG", "MAX", "MIN", "P95"]
    field: str = Field(default="*", min_length=1, max_length=64)
    alias: str | None = Field(default=None, max_length=64)


class PulseQLQuerySpec(BaseModel):
    version: Literal["1.0"] = PULSEQL_VERSION
    entity: str = Field(..., min_length=2, max_length=40)
    select_fields: list[str] = Field(default_factory=list, max_length=12)
    aggregations: list[PulseQLAggregation] = Field(default_factory=list, max_length=6)
    where: FilterNode | None = None
    time_window_minutes: int = Field(default=60, ge=1, le=10080)
    group_by: list[str] = Field(default_factory=list, max_length=4)
    order_by: str | None = Field(default=None, max_length=64)
    order_dir: Literal["ASC", "DESC"] = "DESC"
    limit: int = Field(default=50, ge=1, le=500)


def measure_expression_depth(node: FilterNode | None) -> int:
    """Return nested AST depth where a bare predicate has depth 1."""
    if node is None:
        return 0
    if isinstance(node, FilterPredicate):
        return 1
    return 1 + max(measure_expression_depth(ch) for ch in node.children)


def count_predicates(node: FilterNode | None) -> int:
    if node is None:
        return 0
    if isinstance(node, FilterPredicate):
        return 1
    return sum(count_predicates(ch) for ch in node.children)


def extract_referenced_fields(spec: PulseQLQuerySpec) -> list[str]:
    fields: list[str] = []
    fields.extend(spec.select_fields)
    fields.extend(spec.group_by)
    for agg in spec.aggregations:
        if agg.field != "*":
            fields.append(agg.field)

    def _walk(node: FilterNode | None) -> None:
        if node is None:
            return
        if isinstance(node, FilterPredicate):
            fields.append(node.field)
        else:
            for ch in node.children:
                _walk(ch)

    _walk(spec.where)
    if spec.order_by and spec.order_by not in {agg.alias for agg in spec.aggregations if agg.alias}:
        fields.append(spec.order_by)
    return fields


def validate_spec_complexity(
    spec: PulseQLQuerySpec,
    *,
    max_depth: int = 5,
    max_rows: int = 500,
    max_predicates: int = 20,
) -> dict[str, Any]:
    depth = measure_expression_depth(spec.where)
    if depth > max_depth:
        raise PulseQLSecurityError(
            f"Expression nesting depth {depth} exceeds configured maximum {max_depth}."
        )
    pred_count = count_predicates(spec.where)
    if pred_count > max_predicates:
        raise PulseQLSecurityError(
            f"Query predicate count {pred_count} exceeds complexity limit {max_predicates}."
        )
    if spec.limit > max_rows:
        raise PulseQLSecurityError(f"Requested limit {spec.limit} exceeds row cap {max_rows}.")
    return {"depth": depth, "predicates": pred_count}


FilterGroup.model_rebuild()
