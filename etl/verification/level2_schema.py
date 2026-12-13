"""Level 2: Offline schema catalog & table/column/INSERT-arity reference checks."""
from __future__ import annotations

import re
from pathlib import Path

from .core import ROOT, Report, SqlPart, aliases, child, ident, in_scope, nodes, obj_name, parse, target


def _qual_key(name: tuple[str, ...]) -> tuple[str, str]:
    if len(name) == 1:
        return ("temp", name[0]) if name[0].startswith("#") else ("dbo", name[0])
    return ("temp", name[-1]) if name[-1].startswith("#") else (name[-2], name[-1])


def _select_col_name(elem) -> str | None:
    alias_node = child(elem, "alias_expression")
    label = next(nodes(alias_node, "naked_identifier", "quoted_identifier"), None)
    if label:
        return ident(label.raw)
    col = child(elem, "column_reference")
    return obj_name(col)[-1] if col else None


def _parse_batches(path: Path):
    raw = path.read_text(encoding="utf-8-sig")
    for batch in re.split(r"(?im)^[ \t]*GO[ \t]*$", raw):
        if batch.strip():
            yield parse(batch).tree


def build_catalog(etl_parts: list[SqlPart], partitioned: bool) -> dict[tuple[str, str], dict[str, str]]:
    catalog: dict[tuple[str, str], dict[str, str]] = {}

    def add_creates(tree, default_schema: str = "dbo", mirror_src: bool = False) -> None:
        for tbl in nodes(tree, "create_table_statement"):
            tname = obj_name(child(tbl, "table_reference"))
            cols: dict[str, str] = {}
            for col in nodes(tbl, "column_definition"):
                dtype = child(col, "data_type")
                if dtype:
                    first_tok = next(s for s in col.segments if s.is_code)
                    cols[ident(first_tok.raw)] = dtype.raw.lower()
            key = (default_schema, tname[-1]) if len(tname) == 1 else _qual_key(tname)
            catalog[key] = cols
            if mirror_src:
                catalog[("src", tname[-1])] = dict(cols)

    for tree in _parse_batches(ROOT / "scripts" / "create_schema.sql"):
        add_creates(tree, default_schema="libsys", mirror_src=True)
    for tree in _parse_batches(ROOT / "dw_sql" / "01_create_dw_schema.sql"):
        add_creates(tree)
    for tree in _parse_batches(ROOT / "dw_sql" / "03_flat_tables_and_views.sql"):
        add_creates(tree)
        for view in nodes(tree, "create_view_statement"):
            sel = next(nodes(view, "select_statement"), None)
            vcols = {
                cname: ""
                for elem in nodes(child(sel, "select_clause"), "select_clause_element")
                if (cname := _select_col_name(elem))
            }
            catalog[("dbo", "flat_book_borrowing_view")] = vcols
            catalog.setdefault(("dbo", "flat_book_borrowing"), dict(vcols))

    if partitioned or (ROOT / "dw_sql" / "04_partitioning_and_indexes.sql").exists():
        for tree in _parse_batches(ROOT / "dw_sql" / "04_partitioning_and_indexes.sql"):
            add_creates(tree)
        if ("dbo", "flat_book_borrowing") in catalog:
            catalog.setdefault(("dbo", "flat_book_borrowing_partitioned"), dict(catalog[("dbo", "flat_book_borrowing")]))

    for part in etl_parts:
        add_creates(part.parsed.tree)
        for sel in nodes(part.parsed.tree, "select_statement"):
            into = child(sel, "into_table_clause")
            if into is None:
                continue
            into_ref = child(into, "object_reference") or child(into, "table_reference")
            if into_ref is None:
                continue
            key = _qual_key(obj_name(into_ref))
            clause = child(sel, "select_clause")
            if any(nodes(clause, "wildcard_expression")):
                src_aliases = list(aliases(sel).values())
                if src_aliases and _qual_key(src_aliases[0]) in catalog:
                    catalog[key] = dict(catalog[_qual_key(src_aliases[0])])
            else:
                catalog[key] = {
                    cname: ""
                    for elem in nodes(clause, "select_clause_element")
                    if (cname := _select_col_name(elem))
                }
    return catalog


def check(parts: list[SqlPart], report: Report, partitioned: bool = False) -> None:
    catalog = build_catalog(parts, partitioned)
    before = report.errors

    for part in parts:
        for err in part.parsed.violations:
            report.fail(f"{part.label}:{err.line_no} — cannot resolve schema/INSERT mapping due to unparsable SQL.")
        tree = part.parsed.tree
        ctes = {ident(next(s.raw for s in cte.segments if s.is_code)) for cte in nodes(tree, "common_table_expression")}
        updates = list(nodes(tree, "update_statement"))
        upd_alias_ids = {
            id(child(u, "table_reference"))
            for u in updates
            if child(u, "table_reference") and obj_name(child(u, "table_reference")) != target(u)
        }

        def check_col(tbl_name: tuple[str, ...], col_node) -> None:
            cols = catalog.get(_qual_key(tbl_name))
            cname = obj_name(col_node)[-1]
            if cols is not None and cname not in cols:
                line = col_node.pos_marker.working_line_no
                report.fail(f"{part.label}:{line} — unknown column {'.'.join(tbl_name)}.{cname}.")

        for tbl in nodes(tree, "table_reference"):
            if child(tbl, "datatype_method"):
                continue
            name = obj_name(tbl)
            qkey = _qual_key(name)
            if id(tbl) in upd_alias_ids or (len(name) == 1 and name[0] in ctes) or qkey[0] == "sys":
                continue
            if qkey not in catalog:
                report.fail(f"{part.label}:{tbl.pos_marker.working_line_no} — unknown table {tbl.raw}.")

        for query in nodes(tree, "select_statement", "update_statement"):
            binds = aliases(query)
            for col in in_scope(query, "column_reference"):
                cname = obj_name(col)
                if len(cname) == 2 and cname[0] in binds:
                    check_col(binds[cname[0]], col)

        for upd in updates:
            tgt = target(upd)
            for assign in nodes(child(upd, "set_clause_list"), "set_clause"):
                col = child(assign, "column_reference")
                if col is not None and tgt:
                    check_col(tgt, col)

        for ins in nodes(tree, "insert_statement"):
            tgt = target(ins)
            cols = list(nodes(child(ins, "bracketed"), "column_reference"))
            for col in cols:
                check_col(tgt, col)
            sel = child(ins, "select_statement")
            clause = child(sel, "select_clause")
            if cols and clause is not None and not any(nodes(clause, "wildcard_expression")):
                vals = [e for e in clause.segments if e.is_type("select_clause_element")]
                if len(cols) != len(vals):
                    line = ins.pos_marker.working_line_no
                    report.fail(f"{part.label}:{line} — INSERT ({len(cols)}) and SELECT ({len(vals)}) column count mismatch.")

    if report.errors == before:
        report.ok("All referenced tables, columns, and INSERT column lists match the schema catalog.")
