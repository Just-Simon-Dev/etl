"""Level 3: does each script write only where it should, avoid dangerous statements and SQL injection?"""
from __future__ import annotations

from .core import PLACEHOLDER, Report, child, name_of, nodes, norm, target

# Script -> permanent tables it may write. Working tables (#temp, stg_*, etl_*) are always allowed.
TARGETS = {
    "01_dim_date.sql": {"date"},
    "02_dim_time.sql": {"time"},
    "03_dim_debt_status.sql": {"debt_status"},
    "04_dim_book.sql": {"book"},
    "05_dim_branch.sql": {"library_branch"},
    "06_dim_user_scd2.sql": {"library_user"},
    "07_fact_borrowing.sql": {"book_borrowing"},
    "08_fact_debt.sql": {"debt"},
    "09_flat_and_partitioned.sql": {"flat_book_borrowing", "book_borrowing_partitioned", "debt_partitioned", "flat_book_borrowing_partitioned"},
}
TRUNCATE_OK = {"00_staging_and_sequences.sql": lambda t: t.startswith("stg_"), "09_flat_and_partitioned.sql": TARGETS["09_flat_and_partitioned.sql"].__contains__}
ALTER_OK = {"00_staging_and_sequences.sql": {"sequence"}, "10_constraints_indexes.sql": {"table", "index"}}
EXEC_OK = {"00_staging_and_sequences.sql", "10_constraints_indexes.sql"}


def check(parts, report: Report) -> None:
    """Enforces per-script write targets, DDL/DML bans, and raw placeholder SQL-injection rules."""
    before = report.errors
    for part in parts:
        f, tree = part.name, part.parsed.tree
        fail = lambda node, msg: report.fail(f"{part.label}:{node.pos_marker.working_line_no} — {msg}")

        for wrapper in nodes(tree, "statement"):
            stmt = next((s for s in wrapper.segments if s.is_code), None)
            words = norm(stmt) if stmt is not None else ()
            tables = [name_of(r)[-1] for r in nodes(stmt, "table_reference", "object_reference")] if words else []
            if not words:
                continue
            if words[0] in ("grant", "revoke", "deny"):
                fail(stmt, f"forbidden statement {words[0].upper()}.")
            elif words[0] == "drop" and not all(t.startswith("#") for t in tables or ["?"]):
                fail(stmt, "forbidden DROP: only #temp working tables may be dropped.")
            elif words[0] == "truncate" and not (f in TRUNCATE_OK and tables and TRUNCATE_OK[f](tables[0])):
                fail(stmt, f"forbidden TRUNCATE of {tables[0] if tables else '?'} in {f}.")
            elif words[0] == "alter" and words[1] not in ALTER_OK.get(f, ()):
                fail(stmt, f"forbidden ALTER {words[1].upper()} in {f}.")

        for s in nodes(tree, "delete_statement", "merge_statement"):
            fail(s, f"forbidden statement {norm(s)[0].upper()}.")
        for s in nodes(tree, "insert_statement", "update_statement"):
            t = target(s)
            if not t or t[:-1] == ("src",) or not (t[-1].startswith(("#", "stg_", "etl_")) or t[-1] in TARGETS.get(f, ())):
                fail(s, f"forbidden write to {'.'.join(t) or '?'} in {f}.")
        for s in nodes(tree, "select_statement"):
            into = child(s, "into_table_clause")
            if into is not None and not name_of(into)[-1].startswith("#"):
                fail(s, f"forbidden SELECT INTO permanent table {'.'.join(name_of(into)[1:])}.")
        if f not in EXEC_OK:
            for s in nodes(tree, "execute_script_statement"):
                fail(s, f"forbidden dynamic EXEC in {f}.")
        for m in PLACEHOLDER.finditer(part.raw):
            line = part.raw.count("\n", 0, m.start()) + 1
            report.fail(f"SQL injection: {f}:{line} — placeholder {m[0]} is pasted into the SQL text; pass it as a bound parameter.")
    if report.errors == before:
        report.ok("All statements follow the write-target, DDL/DML and SQL-injection rules.")
