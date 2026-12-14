"""Level 4: can a rerun create duplicates, and is the SCD2 history of LIBRARY_USER protected?"""
from __future__ import annotations

from .core import Report, child, name_of, nodes, norm, target

GUARDED = {"date", "time", "debt_status", "book", "library_branch", "library_user", "book_borrowing", "debt"}
SCD2 = {"library_user"}
SCD2_UPDATABLE = {"iscurrent", "validto"}


def _has_guard(words: tuple[str, ...], table: str) -> bool:
    """Returns True if a filter contains a NOT EXISTS check referencing the target table."""
    return table in words and any(words[i : i + 2] == ("not", "exists") for i in range(len(words) - 1))


def check(parts, report: Report) -> None:
    """Verifies NOT EXISTS duplicate guards on INSERTs and SCD2 history immutability on LIBRARY_USER."""
    before, closed = report.errors, set()
    for part in parts:
        tree = part.parsed.tree
        where = lambda n: f"{part.label}:{n.pos_marker.working_line_no}"
        ifs = list(nodes(tree, "if_then_statement"))

        for ins in nodes(tree, "insert_statement"):
            t = target(ins)
            if not t or t[-1] not in GUARDED:
                continue
            sel = child(ins, "select_statement")
            if sel is not None:  # INSERT ... SELECT needs WHERE NOT EXISTS (... target ...)
                filt = child(sel, "where_clause")
                ok = filt is not None and _has_guard(norm(filt), t[-1])
            else:  # INSERT ... VALUES must sit inside IF NOT EXISTS (... target ...)
                pos = ins.pos_marker.source_slice.start
                ok = any(i.pos_marker.source_slice.start <= pos < i.pos_marker.source_slice.stop and _has_guard(norm(i), t[-1]) for i in ifs)
            if not ok:
                report.fail(f"{where(ins)} — INSERT into {t[-1].upper()} has no NOT EXISTS duplicate filter.")

        for upd in nodes(tree, "update_statement"):
            t = target(upd)
            if t and t[-1] in SCD2:
                cols = {name_of(c)[-1] for s in nodes(child(upd, "set_clause_list"), "set_clause") if (c := child(s, "column_reference"))}
                if "iscurrent" in cols and cols <= SCD2_UPDATABLE:
                    closed.add(t[-1])
                else:
                    report.fail(f"{where(upd)} — UPDATE of SCD2 table {t[-1].upper()} changes {sorted(cols - SCD2_UPDATABLE)}; only IsCurrent/ValidTo may change.")
        for s in nodes(tree, "delete_statement", "truncate_table", "drop_table_statement"):
            for n in map(name_of, nodes(s, "table_reference", "object_reference")):
                if n and n[-1] in SCD2:
                    report.fail(f"{where(s)} — {norm(s)[0].upper()} removes the SCD2 history of {n[-1].upper()}.")

    for t in sorted(SCD2 - closed):
        report.fail(f"{t.upper()}: no UPDATE closes old versions (IsCurrent = 0).")
    if report.errors == before:
        report.ok("All dimension/fact INSERTs skip existing rows and SCD2 history is only closed, never overwritten.")
