"""Level 1: T-SQL syntax correctness via SQLFluff parser."""
from __future__ import annotations

from .core import Report, SqlPart


def check(parts: list[SqlPart], report: Report) -> None:
    """Checks every ETL script and static EXEC fragment for T-SQL syntax errors."""
    errors = 0
    for part in parts:
        for err in part.parsed.violations:
            errors += 1
            report.fail(f"{part.label}:{err.line_no}:{err.line_pos} — {err.desc()}")
    if errors == 0:
        report.ok("All T-SQL scripts and static dynamic-SQL fragments parsed without syntax errors.")
