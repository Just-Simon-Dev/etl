"""Level 5: does the SQL implement the documented business rules (rules.json)?"""
from __future__ import annotations

import json
from pathlib import Path

from .core import ROOT, Report, child, name_of, nodes, norm, read_part, target

VIEW_DDL = ROOT / "dw_sql" / "03_flat_tables_and_views.sql"


def _occurrences(hay: tuple[str, ...], needle: tuple[str, ...]) -> int:
    """Counts how many times an expected token sequence appears in a script."""
    return sum(hay[i : i + len(needle)] == needle for i in range(len(hay) - len(needle) + 1))


def _insert_values(part, table: tuple[str, ...], column: str):
    """Yields the SELECT expression mapped into a target column for each matching INSERT."""
    for ins in nodes(part.parsed.tree, "insert_statement"):
        if target(ins) == table:
            cols = [name_of(c)[-1] for c in nodes(child(ins, "bracketed"), "column_reference")]
            sel = child(child(ins, "select_statement"), "select_clause")
            vals = [norm(e) for e in sel.segments if e.is_type("select_clause_element")] if sel else []
            yield dict(zip(cols, vals)).get(column) if cols and len(cols) == len(vals) else None


def check(parts, report: Report) -> None:
    """Checks all declarative business rules from rules.json against the ETL scripts and semantic view."""
    files: dict[str, list] = {}
    for p in [*parts, read_part(VIEW_DDL)]:
        files.setdefault(p.name, []).append(p)
    for rule in json.loads(Path(__file__).with_name("rules.json").read_text(encoding="utf-8")):
        expected, selected, minimum = norm(rule["fragment"]), files.get(rule["file"], []), rule.get("min_matches", 1)
        if "insert_column" in rule:
            found = [v for p in selected for v in _insert_values(p, name_of(rule["insert_table"]), rule["insert_column"].lower())]
            minimum, matches = max(minimum, len(found)), sum(v == expected for v in found)
        else:
            matches = sum(_occurrences(norm(p.sql), expected) for p in selected)
        label = f"{rule['id']} — {rule['description']}"
        if matches >= minimum:
            report.ok(label)
        else:
            report.fail(f"{label}. Matches: {matches}/{minimum}. Expected: {rule['fragment']}")
