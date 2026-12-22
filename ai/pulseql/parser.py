"""Deterministic recursive-descent parser for the PulseQL DSL text grammar."""

from __future__ import annotations

import re
from typing import Any

from pydantic import ValidationError

from ai.pulseql.ast import (
    FilterGroup,
    FilterNode,
    FilterPredicate,
    PulseQLAggregation,
    PulseQLQuerySpec,
    PulseQLSecurityError,
    PulseQLSyntaxError,
)

# Forbidden SQL injection / bypass tokens rejected before AST building
_FORBIDDEN_SQL_PATTERNS = [
    r";",
    r"--",
    r"/\*",
    r"\*/",
    r"\bUNION\b",
    r"\bDROP\b",
    r"\bDELETE\b",
    r"\bUPDATE\b",
    r"\bINSERT\b",
    r"\bALTER\b",
    r"\bTRUNCATE\b",
    r"\bATTACH\b",
    r"\bPRAGMA\b",
    r"\bEXEC\b",
    r"\bXP_",
    r"\bINTO\s+OUTFILE\b",
    r"\bBENCHMARK\s*\(",
    r"\bSLEEP\s*\(",
]

_ENTITY_ALIASES: dict[str, str] = {
    "service": "services",
    "services": "services",
    "incident": "incidents",
    "incidents": "incidents",
    "alert": "alerts",
    "alerts": "alerts",
    "trace": "traces",
    "traces": "traces",
    "span": "traces",
    "spans": "traces",
    "metric": "metrics",
    "metrics": "metrics",
    "latency_anomalies": "metrics",
    "log": "logs",
    "logs": "logs",
    "process": "processes",
    "processes": "processes",
    "transaction": "transactions",
    "transactions": "transactions",
    "change": "changes",
    "changes": "changes",
    "deployment": "changes",
    "deployments": "changes",
    "job": "jobs",
    "jobs": "jobs",
    "integration": "integrations",
    "integrations": "integrations",
    "problem": "problems",
    "problems": "problems",
    "runbook": "runbooks",
    "runbooks": "runbooks",
    "otlp_metric": "otlp_metrics",
    "otlp_metrics": "otlp_metrics",
    "otlp_log": "otlp_logs",
    "otlp_logs": "otlp_logs",
}

_TOKEN_SPEC = [
    ("SKIP", r"[ \t\r\n]+"),
    ("STRING", r"'([^'\\]|\\.)*'|\"([^\"\\]|\\.)*\""),
    ("OP", r"!=|>=|<=|=|>|<"),
    ("LPAREN", r"\("),
    ("RPAREN", r"\)"),
    ("COMMA", r","),
    ("NUMBER", r"-?\d+(?:\.\d+)?"),
    ("IDENT", r"[A-Za-z_*][A-Za-z0-9_.*-]*"),
]
_TOKEN_RE = re.compile("|".join(f"(?P<{name}>{pat})" for name, pat in _TOKEN_SPEC))


def _tokenize(text: str) -> list[tuple[str, str]]:
    for pat in _FORBIDDEN_SQL_PATTERNS:
        if re.search(pat, text, flags=re.IGNORECASE):
            raise PulseQLSecurityError(
                f"Disallowed SQL/comment sequence detected matching rule '{pat}'."
            )

    tokens: list[tuple[str, str]] = []
    pos = 0
    while pos < len(text):
        m = _TOKEN_RE.match(text, pos)
        if not m:
            raise PulseQLSyntaxError(f"Unexpected character '{text[pos]}' at position {pos}.")
        kind = m.lastgroup or "IDENT"
        val = m.group()
        pos = m.end()
        if kind == "SKIP":
            continue
        if kind == "STRING":
            val = val[1:-1]
        tokens.append((kind, val))
    return tokens


class _TokenCursor:
    def __init__(self, tokens: list[tuple[str, str]]) -> None:
        self.tokens = tokens
        self.pos = 0

    def peek(self, offset: int = 0) -> tuple[str, str] | None:
        idx = self.pos + offset
        return self.tokens[idx] if 0 <= idx < len(self.tokens) else None

    def peek_upper(self, offset: int = 0) -> str:
        tok = self.peek(offset)
        return tok[1].upper() if tok else ""

    def next(self) -> tuple[str, str]:
        tok = self.peek()
        if tok is None:
            raise PulseQLSyntaxError("Unexpected end of PulseQL query.")
        self.pos += 1
        return tok

    def match_kw(self, *kws: str) -> bool:
        tok = self.peek()
        if tok and tok[0] == "IDENT" and tok[1].upper() in kws:
            self.pos += 1
            return True
        return False


def _parse_scalar(tok: tuple[str, str]) -> str | int | float | bool:
    kind, val = tok
    if kind == "NUMBER":
        return float(val) if "." in val else int(val)
    if kind == "IDENT":
        low = val.lower()
        if low == "true":
            return True
        if low == "false":
            return False
    return val


class _WhereParser:
    def __init__(self, tokens: list[tuple[str, str]]) -> None:
        self.cur = _TokenCursor(tokens)

    def parse(self) -> FilterNode:
        node = self._parse_or()
        if self.cur.peek() is not None:
            raise PulseQLSyntaxError(f"Unexpected trailing token '{self.cur.peek()[1]}' in WHERE.")
        return node

    def _parse_or(self) -> FilterNode:
        items = [self._parse_and()]
        while self.cur.match_kw("OR"):
            items.append(self._parse_and())
        return items[0] if len(items) == 1 else FilterGroup(logic="OR", children=items)

    def _parse_and(self) -> FilterNode:
        items = [self._parse_not()]
        while self.cur.match_kw("AND"):
            items.append(self._parse_not())
        return items[0] if len(items) == 1 else FilterGroup(logic="AND", children=items)

    def _parse_not(self) -> FilterNode:
        if self.cur.match_kw("NOT"):
            child = self._parse_not()
            return FilterGroup(logic="NOT", children=[child])
        return self._parse_primary()

    def _parse_primary(self) -> FilterNode:
        tok = self.cur.peek()
        if tok is None:
            raise PulseQLSyntaxError("Expected condition inside WHERE clause.")
        if tok[0] == "LPAREN":
            self.cur.next()
            inner = self._parse_or()
            closing = self.cur.next()
            if closing[0] != "RPAREN":
                raise PulseQLSyntaxError("Expected closing ')' in WHERE expression.")
            # Preserve explicit grouping in AST depth accounting if already FilterGroup
            if isinstance(inner, FilterGroup):
                return inner
            return FilterGroup(logic="AND", children=[inner])

        field_tok = self.cur.next()
        if field_tok[0] != "IDENT":
            raise PulseQLSyntaxError(f"Expected field name, got '{field_tok[1]}'.")
        field = field_tok[1]

        op_tok = self.cur.next()
        op_upper = op_tok[1].upper()
        if op_upper == "NOT" and self.cur.match_kw("IN"):
            op_upper = "NOT_IN"
        elif op_upper in {"CONTAINS", "IN"} or op_tok[0] == "OP":
            pass
        else:
            raise PulseQLSyntaxError(f"Unsupported operator '{op_tok[1]}' after '{field}'.")

        if op_upper in {"IN", "NOT_IN"}:
            if self.cur.next()[0] != "LPAREN":
                raise PulseQLSyntaxError(f"Expected '(' list after {op_upper}.")
            if self.cur.peek() and self.cur.peek()[0] == "RPAREN":
                raise PulseQLSyntaxError(f"Empty {op_upper} value list is not allowed.")
            vals: list[str | int | float] = []
            while True:
                v_tok = self.cur.next()
                if v_tok[0] in {"LPAREN", "RPAREN", "COMMA", "OP"}:
                    raise PulseQLSyntaxError(
                        f"Invalid element '{v_tok[1]}' inside {op_upper} list."
                    )
                sc = _parse_scalar(v_tok)
                if isinstance(sc, bool):
                    sc = str(sc)
                vals.append(sc)
                nxt = self.cur.peek()
                if nxt and nxt[0] == "COMMA":
                    self.cur.next()
                    continue
                break
            if self.cur.next()[0] != "RPAREN":
                raise PulseQLSyntaxError(f"Expected ')' closing {op_upper} list.")
            return FilterPredicate(field=field, op=op_upper, value=vals)  # type: ignore[arg-type]

        val_tok = self.cur.next()
        if val_tok[0] in {"LPAREN", "RPAREN", "COMMA", "OP"}:
            raise PulseQLSyntaxError(
                f"Expected scalar literal value after '{field} {op_upper}', got '{val_tok[1]}'."
            )
        return FilterPredicate(field=field, op=op_upper, value=_parse_scalar(val_tok))  # type: ignore[arg-type]


def parse_pulseql(query_text: str) -> PulseQLQuerySpec:
    """Parse a textual PulseQL statement into a validated PulseQLQuerySpec."""
    clean = query_text.strip()
    if not clean:
        raise PulseQLSyntaxError("Empty PulseQL query.")

    tokens = _tokenize(clean)
    if not tokens:
        raise PulseQLSyntaxError("Empty PulseQL query.")

    if tokens[0][1].upper() in {"SELECT", "INSERT", "UPDATE", "DELETE", "DROP", "WITH", "SHOW"}:
        raise PulseQLSecurityError("Arbitrary raw SQL statements are forbidden; start with FIND.")

    cur = _TokenCursor(tokens)
    if not cur.match_kw("FIND"):
        raise PulseQLSyntaxError("PulseQL query must begin with 'FIND <entity>'.")

    ent_raw = cur.next()[1].lower()
    if ent_raw == "latency" and cur.peek_upper() == "ANOMALIES":
        cur.next()
        entity = "metrics"
    else:
        entity = _ENTITY_ALIASES.get(ent_raw, ent_raw)

    select_fields: list[str] = []
    aggregations: list[PulseQLAggregation] = []
    if cur.match_kw("SELECT"):
        before_sel = len(select_fields) + len(aggregations)
        while cur.peek() is not None and cur.peek_upper() not in {
            "WHERE",
            "DURING",
            "GROUP",
            "ORDER",
            "LIMIT",
        }:
            tok = cur.next()
            if (
                tok[1].upper() in {"COUNT", "AVG", "MAX", "MIN", "P95"}
                and cur.peek()
                and cur.peek()[0] == "LPAREN"
            ):
                func = tok[1].upper()
                cur.next()
                arg = cur.next()[1]
                if cur.next()[0] != "RPAREN":
                    raise PulseQLSyntaxError(f"Expected ')' after {func}({arg}).")
                alias = None
                if cur.match_kw("AS"):
                    alias = cur.next()[1]
                aggregations.append(
                    PulseQLAggregation(func=func, field=arg, alias=alias)  # type: ignore[arg-type]
                )
            elif tok[1] != "*":
                select_fields.append(tok[1])
            if cur.peek() and cur.peek()[0] == "COMMA":
                cur.next()
        if len(select_fields) + len(aggregations) == before_sel:
            raise PulseQLSyntaxError("SELECT clause must name at least one field or aggregation.")

    where_node: FilterNode | None = None
    if cur.match_kw("WHERE"):
        where_tokens: list[tuple[str, str]] = []
        while cur.peek() is not None and cur.peek_upper() not in {
            "DURING",
            "GROUP",
            "ORDER",
            "LIMIT",
        }:
            where_tokens.append(cur.next())
        if not where_tokens:
            raise PulseQLSyntaxError("WHERE clause cannot be empty.")
        where_node = _WhereParser(where_tokens).parse()

    time_window_minutes = 60
    if cur.match_kw("DURING"):
        if not cur.match_kw("LAST"):
            raise PulseQLSyntaxError("Expected 'DURING LAST <N> <minutes|hours|days>'.")
        num_tok = cur.next()
        try:
            qty = int(float(num_tok[1]))
        except ValueError as exc:
            raise PulseQLSyntaxError(f"Invalid DURING duration value '{num_tok[1]}'.") from exc
        unit = cur.next()[1].lower()
        if unit.startswith("min"):
            time_window_minutes = qty
        elif unit.startswith("hour"):
            time_window_minutes = qty * 60
        elif unit.startswith("day"):
            time_window_minutes = qty * 1440
        else:
            raise PulseQLSyntaxError(f"Unsupported DURING unit '{unit}'.")

    group_by: list[str] = []
    if cur.match_kw("GROUP"):
        if not cur.match_kw("BY"):
            raise PulseQLSyntaxError("Expected 'GROUP BY'.")
        while cur.peek() is not None and cur.peek_upper() not in {"ORDER", "LIMIT"}:
            tok = cur.next()
            if tok[0] == "COMMA":
                continue
            group_by.append(tok[1])

    order_by: str | None = None
    order_dir: Any = "DESC"
    if cur.match_kw("ORDER"):
        if not cur.match_kw("BY"):
            raise PulseQLSyntaxError("Expected 'ORDER BY'.")
        order_by = cur.next()[1]
        if cur.match_kw("ASC"):
            order_dir = "ASC"
        elif cur.match_kw("DESC"):
            order_dir = "DESC"

    limit = 50
    if cur.match_kw("LIMIT"):
        lim_tok = cur.next()
        try:
            limit = int(float(lim_tok[1]))
        except ValueError as exc:
            raise PulseQLSyntaxError(f"Invalid LIMIT '{lim_tok[1]}'.") from exc

    if cur.peek() is not None:
        raise PulseQLSyntaxError(f"Unexpected trailing token '{cur.peek()[1]}'.")

    try:
        return PulseQLQuerySpec(
            entity=entity,
            select_fields=select_fields,
            aggregations=aggregations,
            where=where_node,
            time_window_minutes=time_window_minutes,
            group_by=group_by,
            order_by=order_by,
            order_dir=order_dir,
            limit=limit,
        )
    except ValidationError as exc:
        raise PulseQLSecurityError(f"PulseQL policy/schema bounds exceeded: {exc}") from exc
