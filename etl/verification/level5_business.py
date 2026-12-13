"""Level 5: Declarative business requirements & assumptions verification via AST token/column matching."""
from __future__ import annotations

import json
from pathlib import Path

from .core import ROOT, Report, SqlPart, child, nodes, norm, obj_name, read_sql_part, target


def _count_subseq(haystack: tuple[str, ...], needle: tuple[str, ...]) -> int:
    if not needle or len(needle) > len(haystack):
        return 0
    n = len(needle)
    return sum(1 for i in range(len(haystack) - n + 1) if haystack[i : i + n] == needle)


def _insert_exprs(part: SqlPart, tbl: tuple[str, ...], col_name: str) -> list[tuple[str, ...] | None]:
    out: list[tuple[str, ...] | None] = []
    for ins in nodes(part.parsed.tree, "insert_statement"):
        if target(ins) != tbl:
            continue
        cols = [obj_name(c)[-1] for c in nodes(child(ins, "bracketed"), "column_reference")]
        sel_clause = child(child(ins, "select_statement"), "select_clause")
        exprs = [e for e in sel_clause.segments if e.is_type("select_clause_element")] if sel_clause else []
        if not cols or len(cols) != len(exprs):
            out.append(None)
        else:
            out.append(dict(zip(cols, map(norm, exprs))).get(col_name))
    return out


def check(parts: list[SqlPart], report: Report) -> None:
    rules = json.loads(Path(__file__).with_name("rules.json").read_text(encoding="utf-8"))
    by_name: dict[str, list[SqlPart]] = {}
    for p in parts:
        by_name.setdefault(p.name, []).append(p)

    view_path = ROOT / "dw_sql" / "03_flat_tables_and_views.sql"
    if view_path.exists():
        by_name[view_path.name] = [read_sql_part(view_path)]

    for rule in rules:
        label = f"{rule['id']} — {rule['description']}"
        expected = norm(rule["fragment"])
        selected = by_name.get(rule["file"], [])
        minimum = rule.get("min_matches", 1)

        if "insert_table" in rule and "insert_column" in rule:
            tbl = obj_name(rule["insert_table"])
            col = obj_name(rule["insert_column"])[-1]
            cands = [expr for p in selected for expr in _insert_exprs(p, tbl, col)]
            minimum = max(minimum, len(cands))
            matches = sum(1 for c in cands if c == expected)
        else:
            matches = sum(_count_subseq(norm(p.sql), expected) for p in selected)

        if matches >= minimum:
            report.ok(label)
        else:
            report.fail(f"{label}. Matches: {matches}/{minimum}. Expected: {rule['fragment']}")
