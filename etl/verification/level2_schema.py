"""Level 2: do the tables and columns used by the ETL exist? The catalog is read from the CREATE TABLE/VIEW DDL."""
from __future__ import annotations

from .core import GO, ROOT, Report, child, name_of, nodes, parse, target

SOURCE_DDL = ROOT / "scripts" / "create_schema.sql"  # LibSys, read by the ETL through src.* synonyms
DW_DDL = [ROOT / "dw_sql" / f for f in ("01_create_dw_schema.sql", "03_flat_tables_and_views.sql", "04_partitioning_and_indexes.sql")]


def _key(name: tuple[str, ...]) -> str:
    """Normalizes a table name into its catalog lookup key (schema.table or #temp)."""
    return name[-1] if name[-1].startswith("#") else f"{name[-2] if len(name) > 1 else 'dbo'}.{name[-1]}"


def _first_word(node) -> str:
    """Returns the first executable identifier token of an AST node."""
    return next(s for s in node.segments if s.is_code).raw.strip("[]").lower()


def build_catalog(parts) -> dict[str, set[str] | None]:
    """Builds an offline table-to-columns catalog from source DDL, DW DDL, views, and temp tables."""
    cat: dict[str, set[str] | None] = {}

    def add(tree, source: bool = False) -> None:
        """Registers CREATE TABLE, CREATE VIEW, and SELECT INTO targets from a parsed tree."""
        for t in nodes(tree, "create_table_statement"):
            name = name_of(child(t, "table_reference"))
            cat["src." + name[-1] if source else _key(name)] = {_first_word(c) for c in nodes(t, "column_definition")}
        for v in nodes(tree, "create_view_statement"):
            sel = child(next(nodes(v, "select_statement")), "select_clause")
            cols = {name_of(child(e, "alias_expression") or e)[-1] for e in nodes(sel, "select_clause_element")}
            cat[_key(name_of(next(nodes(v, "table_reference", "object_reference"))))] = cols
        for s in nodes(tree, "select_statement"):
            if (into := child(s, "into_table_clause")) is not None:
                cat.setdefault(_key(name_of(into)), None)

    for path in [SOURCE_DDL, *DW_DDL]:
        for batch in GO.split(path.read_text(encoding="utf-8-sig")):
            add(parse(batch).tree, source=path == SOURCE_DDL)
    for part in parts:
        add(part.parsed.tree)
    for flat in ("dbo.flat_book_borrowing", "dbo.flat_book_borrowing_partitioned"):  # built by SELECT * INTO from the view
        cat[flat] = cat.get(flat) or cat.get("dbo.flat_book_borrowing_view")
    return cat


def check(parts, report: Report, partitioned: bool = False) -> None:
    """Verifies all referenced tables, INSERT/UPDATE target columns, and INSERT column counts against the catalog."""
    cat, before = build_catalog(parts), report.errors
    for part in parts:
        tree = part.parsed.tree
        fail = lambda node, msg: report.fail(f"{part.label}:{node.pos_marker.working_line_no} — {msg}")
        for v in part.parsed.violations:
            report.fail(f"{part.label}:{v.line_no} — unparsable SQL, references cannot be checked.")
        local = {name_of(a)[-1] for a in nodes(tree, "alias_expression")}  # aliases and CTE names are not tables
        local |= {_first_word(c).lower() for c in nodes(tree, "common_table_expression")}

        for ref in nodes(tree, "table_reference"):
            name = name_of(ref)
            skip = (len(name) == 1 and name[0] in local) or name[-2:-1] == ("sys",)
            if not skip and not (not partitioned and name[-1].endswith("_partitioned")) and _key(name) not in cat:
                fail(ref, f"unknown table {ref.raw}.")

        def check_columns(stmt, cols) -> None:
            """Checks that every column written by an INSERT or UPDATE exists on its target table."""
            tbl = target(stmt)
            known = cat.get(_key(tbl)) if tbl else None
            for col in cols:
                if known is not None and name_of(col)[-1] not in known:
                    fail(col, f"unknown column {'.'.join(tbl)}.{name_of(col)[-1]}.")

        for upd in nodes(tree, "update_statement"):
            check_columns(upd, [c for s in nodes(child(upd, "set_clause_list"), "set_clause") if (c := child(s, "column_reference"))])
        for ins in nodes(tree, "insert_statement"):
            cols = list(nodes(child(ins, "bracketed"), "column_reference"))
            check_columns(ins, cols)
            clause = child(child(ins, "select_statement"), "select_clause")
            if cols and clause is not None and not any(nodes(clause, "wildcard_expression")):
                n = sum(e.is_type("select_clause_element") for e in clause.segments)
                if n != len(cols):
                    fail(ins, f"INSERT lists {len(cols)} columns but SELECT returns {n}.")
    if report.errors == before:
        report.ok("All referenced tables, INSERT/UPDATE columns and INSERT column counts match the schema.")
