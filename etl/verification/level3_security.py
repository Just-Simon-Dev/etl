"""Level 3: Security & operational guardrails (write-target isolation, DDL/DML bans, SQL injection)."""
from __future__ import annotations

import re

from .core import Report, SqlPart, child, nodes, norm, obj_name, target

ALLOWED_TARGETS: dict[str, set[str]] = {
    "00_staging_and_sequences.sql": set(),
    "01_dim_date.sql": {"date"},
    "02_dim_time.sql": {"time"},
    "03_dim_debt_status.sql": {"debt_status"},
    "04_dim_book.sql": {"book"},
    "05_dim_branch.sql": {"library_branch"},
    "06_dim_user_scd2.sql": {"library_user"},
    "07_fact_borrowing.sql": {"book_borrowing"},
    "08_fact_debt.sql": {"debt"},
    "09_flat_and_partitioned.sql": {
        "flat_book_borrowing",
        "book_borrowing_partitioned",
        "debt_partitioned",
        "flat_book_borrowing_partitioned",
    },
    "10_constraints_indexes.sql": set(),
}

TEMPLATE_INJECTION_RE = re.compile(r"\{\{\s*(\w+)\s*\}\}|\$\((\w+)\)")


def _is_working(name: tuple[str, ...]) -> bool:
    if not name:
        return False
    if len(name) == 1 and name[0].startswith("#"):
        return True
    schema = name[-2] if len(name) >= 2 else "dbo"
    return schema == "dbo" and (name[-1].startswith(("#", "stg_")) or name[-1] in {"etl_reject", "etl_log"})


def _is_local_dbo(name: tuple[str, ...]) -> bool:
    return bool(name) and name[:-1] in ((), ("dbo",), ("librarydw", "dbo"))


def check(parts: list[SqlPart], report: Report) -> None:
    before = report.errors

    for part in parts:
        tree = part.parsed.tree
        fname = part.name

        def fail(node, msg: str) -> None:
            report.fail(f"{part.label}:{node.pos_marker.working_line_no} — {msg}")

        # 1. Statement-level DDL & privilege restrictions
        for wrapper in nodes(tree, "statement"):
            stmt = next((s for s in wrapper.segments if s.is_code), None)
            if stmt is None:
                continue
            words = norm(stmt)
            if not words:
                continue
            first = words[0]

            if first in {"grant", "revoke", "deny"}:
                fail(stmt, f"forbidden privilege statement {first.upper()}.")
            elif first == "drop":
                objs = [obj_name(o) for o in nodes(stmt, "table_reference", "object_reference")]
                if words[1:2] != ("table",) or not objs or any(not n[-1].startswith("#") for n in objs):
                    fail(stmt, "forbidden DROP: only temporary (#) working tables may be dropped.")
            elif first == "truncate":
                refs = [obj_name(o) for o in nodes(stmt, "table_reference", "object_reference")]
                tname = refs[0][-1] if refs else ""
                ok_stg = fname == "00_staging_and_sequences.sql" and tname.startswith("stg_")
                ok_flat = fname == "09_flat_and_partitioned.sql" and tname in ALLOWED_TARGETS[fname]
                if not (ok_stg or ok_flat):
                    fail(stmt, f"forbidden TRUNCATE on {tname or 'object'} in {fname}.")
            elif first == "alter":
                ok_00 = fname == "00_staging_and_sequences.sql" and words[1:2] == ("sequence",)
                ok_10 = fname == "10_constraints_indexes.sql" and words[1:2] in (("table",), ("index",))
                if not (ok_00 or ok_10):
                    fail(stmt, f"forbidden ALTER operation in {fname}.")

        # 2. Forbidden DELETE / MERGE anywhere
        for stmt in nodes(tree, "delete_statement", "merge_statement"):
            fail(stmt, f"forbidden statement {norm(stmt)[0].upper()}.")

        # 3. Per-script write-target whitelist & read-only src.* protection
        for stmt in nodes(tree, "insert_statement", "update_statement"):
            tgt = target(stmt)
            if not tgt or (len(tgt) >= 2 and tgt[-2] == "src"):
                fail(stmt, f"forbidden write to source/unknown object {'.'.join(tgt)}.")
            elif not (_is_working(tgt) or (_is_local_dbo(tgt) and tgt[-1] in ALLOWED_TARGETS.get(fname, set()))):
                fail(stmt, f"forbidden write target {'.'.join(tgt)} in {fname}.")

        # 4. SELECT ... INTO allowed only for temporary (#) tables
        for sel in nodes(tree, "select_statement"):
            into = child(sel, "into_table_clause")
            if into is not None:
                ref = child(into, "object_reference") or child(into, "table_reference")
                name = obj_name(ref) if ref is not None else ()
                if not name or not name[-1].startswith("#"):
                    fail(sel, f"forbidden SELECT INTO permanent table {'.'.join(name)}.")

        # 5. EXEC whitelist (allowed only in 00 and 10)
        for exe in nodes(tree, "execute_script_statement"):
            if fname not in {"00_staging_and_sequences.sql", "10_constraints_indexes.sql"}:
                fail(exe, f"forbidden dynamic EXEC in {fname}.")

        # 6. SQL injection check on raw unreplaced SQL text & dynamic EXEC variables
        if not part.origin and part.raw_sql:
            for match in TEMPLATE_INJECTION_RE.finditer(part.raw_sql):
                var = match.group(1) or match.group(2)
                line = part.raw_sql.count("\n", 0, match.start()) + 1
                report.fail(
                    f"SQL injection: {part.name}:{line} — raw placeholder {match.group(0)} ({var}) "
                    "is pasted directly into SQL text; pass via bound parameter / SESSION_CONTEXT."
                )

    if report.errors == before:
        report.ok("All SQL statements comply with write-target, DDL/DML, and SQL-injection security rules.")
