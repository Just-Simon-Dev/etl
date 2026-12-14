"""CLI entry point: python -m etl.verification [all|static|technical|syntax|schema|security|data-quality|business|output]."""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from . import CHECKS, run_verification


def main(argv: list[str] | None = None) -> int:
    """Parses CLI flags, runs the requested verification levels, and returns exit code 0/1/2."""
    parser = argparse.ArgumentParser(description="Levels 1-6 ETL verification guardrails for LibraryDW.")
    parser.add_argument("check", nargs="?", choices=CHECKS, help="Check group to run (default: all, or static with --etl-dir/--partitioned).")
    parser.add_argument("--partitioned", action="store_true", help="Include partitioned warehouse DDL in static checks.")
    parser.add_argument("--etl-dir", type=Path, help="Optional directory containing a copy of ETL .sql scripts.")
    args = parser.parse_args(argv)

    custom_static = args.partitioned or args.etl_dir is not None
    selected = CHECKS[args.check or ("static" if custom_static else "all")]
    if "output" in selected and args.etl_dir is not None:
        parser.error("Level 6 runs the repository ETL in Docker; combine --etl-dir with static levels (Levels 1-5).")

    report = run_verification(checks=selected, etl_dir=args.etl_dir, partitioned=args.partitioned)
    return report.finish()


if __name__ == "__main__":
    sys.stdout.reconfigure(errors="backslashreplace")
    sys.stderr.reconfigure(errors="backslashreplace")
    raise SystemExit(main())
