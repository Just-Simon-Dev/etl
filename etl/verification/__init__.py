"""Levels 1-6 ETL verification for LibraryDW. Use run_verification() or `python -m etl.verification`."""
from __future__ import annotations

from functools import partial
from pathlib import Path
from typing import Sequence

from . import level1_syntax, level2_schema, level3_security, level4_quality, level5_business, level6_output
from .core import DEFAULT_ETL_DIR, Report, load_parts

STATIC = ("syntax", "schema", "security", "data-quality", "business")
CHECKS = {**{c: (c,) for c in (*STATIC, "output")}, "technical": STATIC[:4], "static": STATIC, "all": (*STATIC, "output")}
LEVELS = {
    "syntax": ("Level 1: SQL syntax", level1_syntax.check),
    "schema": ("Level 2: schema", level2_schema.check),
    "security": ("Level 3: security", level3_security.check),
    "data-quality": ("Level 4: data quality rules", level4_quality.check),
    "business": ("Level 5: business rules", level5_business.check),
}


def run_verification(checks: Sequence[str] = CHECKS["all"], etl_dir: Path | None = None, partitioned: bool = False, report: Report | None = None) -> Report:
    """Runs the selected static (1-5) and/or sandbox (6) checks and returns the combined report."""
    report = report or Report()
    static = [c for c in STATIC if c in checks]
    if static:
        parts = load_parts(etl_dir or DEFAULT_ETL_DIR, report)
        if not parts:
            report.fail(f"No .sql files found in {etl_dir or DEFAULT_ETL_DIR}.")
            return report
        for name in static:
            title, check = LEVELS[name]
            print(f"\n--- {title} ---")
            (partial(check, partitioned=partitioned) if name == "schema" else check)(parts, report)
    if "output" in checks:
        print("\n--- Level 6: output correctness ---", flush=True)
        level6_output.run(report)
    return report
