"""Level 4: DW data quality rules (idempotent NOT EXISTS guards & SCD2 history immutability)."""
from __future__ import annotations

from .core import Report, SqlPart, child, nodes, norm, obj_name, target

PROTECTED_INSERT_TABLES = {
    "date",
    "time",
    "debt_status",
    "book",
    "library_branch",
    "library_user",
    "book_borrowing",
    "debt",
}
SCD2_TABLES = {"library_user"}
ALLOWED_SCD2_UPDATE_COLS = {"iscurrent", "validto"}


def _has_not_exists(words: tuple[str, ...], tbl: str) -> bool:
    has_pair = any(words[i : i + 2] == ("not", "exists") for i in range(len(words) - 1))
    return has_pair and tbl in words


def _enclosed_in_if_not_exists(tree, ins, tbl: str) -> bool:
    pos = ins.pos_marker.source_slice.start
    for if_node in nodes(tree, "if_then_statement"):
        sl = if_node.pos_marker.source_slice
        if sl.start <= pos <= sl.stop and _has_not_exists(norm(if_node), tbl):
            return True
    return False


def check(parts: list[SqlPart], report: Report) -> None:
    before = report.errors
    seen_scd2_updates: set[str] = set()

    for part in parts:
        tree = part.parsed.tree

        # 1. Duplicate-prevention NOT EXISTS guards on dimension & fact INSERTs
        for ins in nodes(tree, "insert_statement"):
            tgt = target(ins)
            if not tgt or tgt[-1] not in PROTECTED_INSERT_TABLES:
                continue
            tbl = tgt[-1]
            sel = child(ins, "select_statement")
            if sel is not None:
                where = child(sel, "where_clause")
                ok = where is not None and _has_not_exists(norm(where), tbl)
            else:
                ok = _enclosed_in_if_not_exists(tree, ins, tbl)
            if ok:
                report.ok(f"{tbl.upper()}: INSERT in {part.name} has duplicate-preventing NOT EXISTS guard.")
            else:
                line = ins.pos_marker.working_line_no
                report.fail(f"{part.label}:{line} — INSERT into {tbl.upper()} lacks expected NOT EXISTS duplicate filter.")

        # 2. SCD2 history immutability: UPDATE may modify only IsCurrent / ValidTo; never DELETE/TRUNCATE/DROP
        for upd in nodes(tree, "update_statement"):
            tgt = target(upd)
            if not tgt or tgt[-1] not in SCD2_TABLES:
                continue
            tbl = tgt[-1]
            seen_scd2_updates.add(tbl)
            cols = {
                obj_name(col)[-1]
                for clause in nodes(child(upd, "set_clause_list"), "set_clause")
                if (col := child(clause, "column_reference")) is not None
            }
            if cols and cols <= ALLOWED_SCD2_UPDATE_COLS and "iscurrent" in cols:
                report.ok(f"{tbl.upper()}: UPDATE modifies only SCD2 closure metadata ({', '.join(sorted(cols))}).")
            else:
                line = upd.pos_marker.working_line_no
                report.fail(
                    f"{part.label}:{line} — UPDATE of SCD2 table {tbl.upper()} modifies non-metadata columns "
                    f"{sorted(cols)} (allowed: IsCurrent, ValidTo)."
                )

        for stmt in nodes(tree, "delete_statement", "truncate_table", "drop_table_statement"):
            refs = [obj_name(r) for r in nodes(stmt, "table_reference", "object_reference")]
            for rname in refs:
                if rname and rname[-1] in SCD2_TABLES:
                    line = stmt.pos_marker.working_line_no
                    report.fail(f"{part.label}:{line} — {norm(stmt)[0].upper()} destroys SCD2 history of {rname[-1].upper()}.")

    for missing in sorted(SCD2_TABLES - seen_scd2_updates):
        report.fail(f"{missing.upper()}: missing SCD2 closure UPDATE on IsCurrent.")

    if report.errors == before:
        report.ok("All dimension/fact INSERTs and SCD2 history operations satisfy DW data quality rules.")
