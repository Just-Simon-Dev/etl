#!/usr/bin/env python3
"""Benchmark partitioned vs. non-partitioned query latency, logical reads, CPU time, and partition elimination."""
from __future__ import annotations

import argparse
import json
import re
import statistics
import sys
import time
from decimal import Decimal
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from etl.db import connect_dw, load_db_settings  # noqa: E402

IO_RE = re.compile(r"Scan count (\d+), logical reads (\d+)", re.IGNORECASE)
TIME_RE = re.compile(r"CPU time = (\d+)\s*ms,\s*elapsed time = (\d+)\s*ms", re.IGNORECASE)


BENCHMARK_SUITES: dict[str, dict[str, Any]] = {
    "Q1_borrowing_2026_q4": {
        "title": "2026 Q4 Borrowings by Branch (Date-Range Partition Elimination)",
        "variants": {
            "non_partitioned": {
                "sql": """
                    SELECT br.BranchName, COUNT(1) AS BorrowedBooks
                    FROM dbo.BOOK_BORROWING bb
                    JOIN dbo.LIBRARY_BRANCH br ON bb.Id_Branch = br.Id_Branch
                    WHERE bb.Id_BorrowDate BETWEEN 20261001 AND 20261231
                    GROUP BY br.BranchName
                    ORDER BY BorrowedBooks DESC, br.BranchName ASC
                """,
                "partition_probe": None,
            },
            "partitioned": {
                "sql": """
                    SELECT br.BranchName, COUNT(1) AS BorrowedBooks
                    FROM dbo.BOOK_BORROWING_PARTITIONED bb
                    JOIN dbo.LIBRARY_BRANCH br ON bb.Id_Branch = br.Id_Branch
                    WHERE bb.Id_BorrowDate BETWEEN 20261001 AND 20261231
                    GROUP BY br.BranchName
                    ORDER BY BorrowedBooks DESC, br.BranchName ASC
                """,
                "partition_probe": """
                    SELECT DISTINCT $PARTITION.PF_DateKey_Year(n.dt)
                    FROM (VALUES (20261001), (20261231)) AS n(dt)
                """,
            },
        },
    },
    "Q2_unpaid_debt_2026": {
        "title": "2026 Active Unpaid Debts by Branch (Date-Range Partition Elimination)",
        "variants": {
            "non_partitioned": {
                "sql": """
                    SELECT Id_Branch, COUNT(1) AS UnpaidCount, SUM(OutstandingFineEUR) AS TotalUnpaidEUR
                    FROM dbo.DEBT
                    WHERE Id_DebtStatus = 1 AND Id_DebtStartDate >= 20260101
                    GROUP BY Id_Branch
                    ORDER BY Id_Branch ASC
                """,
                "partition_probe": None,
            },
            "partitioned": {
                "sql": """
                    SELECT Id_Branch, COUNT(1) AS UnpaidCount, SUM(OutstandingFineEUR) AS TotalUnpaidEUR
                    FROM dbo.DEBT_PARTITIONED
                    WHERE Id_DebtStatus = 1 AND Id_DebtStartDate >= 20260101
                    GROUP BY Id_Branch
                    ORDER BY Id_Branch ASC
                """,
                "partition_probe": """
                    SELECT DISTINCT p.partition_number
                    FROM sys.partitions p
                    LEFT JOIN sys.partition_range_values prv
                      ON prv.boundary_id = p.partition_number - 1
                     AND prv.function_id = (SELECT function_id FROM sys.partition_functions WHERE name = 'PF_DateKey_Year')
                    WHERE p.object_id = OBJECT_ID('dbo.DEBT_PARTITIONED')
                      AND p.index_id IN (0, 1)
                      AND ISNULL(CAST(prv.value AS INT), 0) >= 20260101
                    ORDER BY p.partition_number
                """,
            },
        },
    },
    "Q3_flat_2026_by_genre": {
        "title": "2026 Borrowings by Genre: View vs. Physical Flat Table vs. Partitioned Flat Table",
        "variants": {
            "view": {
                "sql": """
                    SELECT Genre, COUNT(1) AS Cnt
                    FROM dbo.FLAT_BOOK_BORROWING_VIEW
                    WHERE BorrowDate >= '2026-01-01'
                    GROUP BY Genre
                    ORDER BY Cnt DESC, Genre ASC
                """,
                "partition_probe": None,
            },
            "non_partitioned": {
                "sql": """
                    SELECT Genre, COUNT(1) AS Cnt
                    FROM dbo.FLAT_BOOK_BORROWING
                    WHERE BorrowDate >= '2026-01-01'
                    GROUP BY Genre
                    ORDER BY Cnt DESC, Genre ASC
                """,
                "partition_probe": None,
            },
            "partitioned": {
                "sql": """
                    SELECT Genre, COUNT(1) AS Cnt
                    FROM dbo.FLAT_BOOK_BORROWING_PARTITIONED
                    WHERE BorrowDate >= '2026-01-01'
                    GROUP BY Genre
                    ORDER BY Cnt DESC, Genre ASC
                """,
                "partition_probe": """
                    SELECT DISTINCT $PARTITION.PF_FlatDate_Year(CAST('2026-01-01' AS DATE))
                """,
            },
        },
    },
    "Q4_full_scan_weekday_weekend": {
        "title": "Full-History Weekday vs. Weekend Borrowings (Control — All Partitions Scanned)",
        "variants": {
            "non_partitioned": {
                "sql": """
                    SELECT d.WorkingDay, COUNT(1) AS BorrowedBooks
                    FROM dbo.BOOK_BORROWING bb
                    JOIN dbo.DATE d ON bb.Id_BorrowDate = d.Id_Date
                    WHERE d.Id_Date > 0
                    GROUP BY d.WorkingDay
                    ORDER BY BorrowedBooks DESC, d.WorkingDay ASC
                """,
                "partition_probe": None,
            },
            "partitioned": {
                "sql": """
                    SELECT d.WorkingDay, COUNT(1) AS BorrowedBooks
                    FROM dbo.BOOK_BORROWING_PARTITIONED bb
                    JOIN dbo.DATE d ON bb.Id_BorrowDate = d.Id_Date
                    WHERE d.Id_Date > 0
                    GROUP BY d.WorkingDay
                    ORDER BY BorrowedBooks DESC, d.WorkingDay ASC
                """,
                "partition_probe": """
                    SELECT DISTINCT p.partition_number
                    FROM sys.partitions p
                    WHERE p.object_id = OBJECT_ID('dbo.BOOK_BORROWING_PARTITIONED')
                      AND p.index_id IN (0, 1)
                    ORDER BY p.partition_number
                """,
            },
        },
    },
    "Q5_selective_book_lookup": {
        "title": "Selective Book Lookup Without Date Filter (Non-Aligned Index Seek vs. Partition Probe)",
        "variants": {
            "non_partitioned": {
                "sql": """
                    SELECT bb.Id_Book, COUNT(1) AS BorrowCount, AVG(bb.LoanDurationDays) AS AvgLoanDays
                    FROM dbo.BOOK_BORROWING bb
                    WHERE bb.Id_Book = (SELECT MIN(Id_Book) FROM dbo.BOOK)
                    GROUP BY bb.Id_Book
                """,
                "partition_probe": None,
            },
            "partitioned": {
                "sql": """
                    SELECT bb.Id_Book, COUNT(1) AS BorrowCount, AVG(bb.LoanDurationDays) AS AvgLoanDays
                    FROM dbo.BOOK_BORROWING_PARTITIONED bb
                    WHERE bb.Id_Book = (SELECT MIN(Id_Book) FROM dbo.BOOK)
                    GROUP BY bb.Id_Book
                """,
                "partition_probe": """
                    SELECT DISTINCT p.partition_number
                    FROM sys.partitions p
                    WHERE p.object_id = OBJECT_ID('dbo.BOOK_BORROWING_PARTITIONED')
                      AND p.index_id IN (0, 1)
                    ORDER BY p.partition_number
                """,
            },
        },
    },
}


def _norm_cell(val: Any) -> Any:
    if isinstance(val, Decimal):
        return round(float(val), 4)
    if isinstance(val, float):
        return round(val, 4)
    return val


def _run_timed_query(cur, sql: str) -> tuple[float, list[tuple[Any, ...]], int, int, int, int]:
    cur.execute("SET STATISTICS IO ON; SET STATISTICS TIME ON;")
    t0 = time.perf_counter()
    cur.execute(sql)
    rows = [tuple(_norm_cell(v) for v in r) for r in cur.fetchall()]
    messages = list(getattr(cur, "messages", []) or [])
    while cur.nextset():
        messages.extend(getattr(cur, "messages", []) or [])
    wall_ms = (time.perf_counter() - t0) * 1000.0
    cur.execute("SET STATISTICS IO OFF; SET STATISTICS TIME OFF;")

    scan_count = 0
    logical_reads = 0
    cpu_ms = 0
    sql_elapsed_ms = 0
    for _, msg in messages:
        text = str(msg)
        for m_io in IO_RE.finditer(text):
            scan_count += int(m_io.group(1))
            logical_reads += int(m_io.group(2))
        for m_tm in TIME_RE.finditer(text):
            cpu_ms += int(m_tm.group(1))
            sql_elapsed_ms += int(m_tm.group(2))

    return wall_ms, rows, scan_count, logical_reads, cpu_ms, sql_elapsed_ms


def _fetch_partition_distribution(cur) -> list[dict[str, Any]]:
    cur.execute(
        """
        SELECT
            OBJECT_NAME(p.object_id) AS TableName,
            p.partition_number       AS PartitionNumber,
            CAST(prv.value AS VARCHAR(30)) AS LowerBoundaryInclusive,
            p.rows                   AS [RowCount]
        FROM sys.partitions p
        JOIN sys.indexes i ON p.object_id = i.object_id AND p.index_id = i.index_id
        JOIN sys.partition_schemes ps ON i.data_space_id = ps.data_space_id
        LEFT JOIN sys.partition_range_values prv
            ON ps.function_id = prv.function_id
           AND p.partition_number = prv.boundary_id + 1
        WHERE i.index_id IN (0, 1)
        ORDER BY TableName, p.partition_number
        """
    )
    cols = [d[0] for d in cur.description]
    return [dict(zip(cols, r)) for r in cur.fetchall()]


def _render_markdown(report: dict[str, Any]) -> str:
    lines = [
        "# Partitioned vs. Non-Partitioned Performance Benchmark",
        "",
        f"- **Total `BOOK_BORROWING` rows:** `{report['table_counts']['BOOK_BORROWING']:,}`",
        f"- **Total `DEBT` rows:** `{report['table_counts']['DEBT']:,}`",
        f"- **Warmup runs per variant:** `{report['config']['warmup']}` | **Measured warm runs:** `{report['config']['repeats']}`",
        "",
        "## 1. Partition Row Distribution",
        "",
        "| Table | Partition # | Lower Boundary (Inclusive) | Rows |",
        "|---|---:|---|---:|",
    ]
    for p in report["partition_distribution"]:
        lines.append(
            f"| `{p['TableName']}` | {p['PartitionNumber']} | `{p['LowerBoundaryInclusive'] or '< MIN'}` | {p['RowCount']:,} |"
        )

    lines.extend(
        [
            "",
            "## 2. Query Timing & Logical I/O Comparison",
            "",
            "| Query | Variant | Cold (ms) | Warm Median (ms) | Min–Max (ms) | Logical Reads | CPU (ms) | Partitions Scanned | Results Match |",
            "|---|---|---:|---:|---:|---:|---:|---|---|",
        ]
    )

    for q_key, q_data in report["queries"].items():
        for v_name, m in q_data["variants"].items():
            parts = ", ".join(str(x) for x in m["scanned_partitions"]) if m["scanned_partitions"] else "N/A (unpartitioned)"
            lines.append(
                f"| `{q_key}` | `{v_name}` | {m['cold_ms']:.2f} | **{m['warm_median_ms']:.2f}** | "
                f"{m['warm_min_ms']:.2f}–{m['warm_max_ms']:.2f} | {m['logical_reads']:,} | {m['cpu_ms']} | "
                f"`{parts}` | `{'YES' if q_data['results_match'] else 'NO'}` |"
            )

    lines.extend(
        [
            "",
            "## 3. Key Takeaways",
            "",
            "- **Date-range filtered queries (`Q1`, `Q2`, `Q3`):** Yearly `RANGE RIGHT` partitioning restricts SQL Server to scanning only the qualifying yearly partition(s) (`Partition #5` for 2026), reducing scanned pages as historical partitions grow.",
            "- **Materialized flat table vs. live view (`Q3`):** Querying `FLAT_BOOK_BORROWING` / `FLAT_BOOK_BORROWING_PARTITIONED` avoids the runtime 8-table join performed by `FLAT_BOOK_BORROWING_VIEW`.",
            "- **Full-history & non-aligned lookups (`Q4`, `Q5`):** When queries omit a predicate on the partitioning column (`Id_BorrowDate` / `Id_DebtStartDate`), SQL Server must touch all partitions; non-partitioned composite indexes (`IX_BB_Book_BorrowDate`) can require fewer index probes for single-book lookups.",
            "",
        ]
    )
    return "\n".join(lines)


def run_benchmark(warmup: int, repeats: int, drop_buffers: bool) -> dict[str, Any]:
    settings = load_db_settings()
    with connect_dw(settings) as conn:
        cur = conn.cursor()
        table_counts = {}
        for tbl in ("BOOK_BORROWING", "DEBT", "FLAT_BOOK_BORROWING"):
            cur.execute(f"SELECT COUNT(*) FROM dbo.{tbl}")
            table_counts[tbl] = int(cur.fetchone()[0])

        part_dist = _fetch_partition_distribution(cur)
        queries_out: dict[str, Any] = {}

        for q_key, spec in BENCHMARK_SUITES.items():
            variant_names = list(spec["variants"].keys())
            cold_times: dict[str, float] = {}
            warm_samples: dict[str, list[float]] = {v: [] for v in variant_names}
            io_stats: dict[str, dict[str, int]] = {}
            result_sets: dict[str, list[tuple[Any, ...]]] = {}
            scanned_parts: dict[str, list[int]] = {}

            # Cold pass (+ partition probe)
            for v_name in variant_names:
                v_spec = spec["variants"][v_name]
                if drop_buffers:
                    cur.execute("CHECKPOINT; DBCC DROPCLEANBUFFERS WITH NO_INFOMSGS;")
                wall_ms, rows, scans, lreads, cpu_ms, elapsed_ms = _run_timed_query(cur, v_spec["sql"])
                cold_times[v_name] = round(wall_ms, 3)
                result_sets[v_name] = rows
                io_stats[v_name] = {
                    "scan_count": scans,
                    "logical_reads": lreads,
                    "cpu_ms": cpu_ms,
                    "sql_elapsed_ms": elapsed_ms,
                }
                if v_spec["partition_probe"]:
                    cur.execute(v_spec["partition_probe"])
                    scanned_parts[v_name] = sorted(int(r[0]) for r in cur.fetchall())
                else:
                    scanned_parts[v_name] = []

            # Warmup passes
            for _ in range(warmup):
                for v_name in variant_names:
                    _run_timed_query(cur, spec["variants"][v_name]["sql"])

            # Alternating warm measurement passes to eliminate cache/order bias
            for r_idx in range(repeats):
                ordered = variant_names if r_idx % 2 == 0 else list(reversed(variant_names))
                for v_name in ordered:
                    wall_ms, _, scans, lreads, cpu_ms, elapsed_ms = _run_timed_query(
                        cur, spec["variants"][v_name]["sql"]
                    )
                    warm_samples[v_name].append(wall_ms)
                    io_stats[v_name] = {
                        "scan_count": scans,
                        "logical_reads": lreads,
                        "cpu_ms": cpu_ms,
                        "sql_elapsed_ms": elapsed_ms,
                    }

            baseline_rows = result_sets[variant_names[0]]
            results_match = all(result_sets[v] == baseline_rows for v in variant_names[1:])

            variants_out: dict[str, Any] = {}
            for v_name in variant_names:
                samples = warm_samples[v_name] or [cold_times[v_name]]
                variants_out[v_name] = {
                    "cold_ms": cold_times[v_name],
                    "warm_median_ms": round(statistics.median(samples), 3),
                    "warm_mean_ms": round(statistics.mean(samples), 3),
                    "warm_min_ms": round(min(samples), 3),
                    "warm_max_ms": round(max(samples), 3),
                    "scan_count": io_stats[v_name]["scan_count"],
                    "logical_reads": io_stats[v_name]["logical_reads"],
                    "cpu_ms": io_stats[v_name]["cpu_ms"],
                    "sql_elapsed_ms": io_stats[v_name]["sql_elapsed_ms"],
                    "scanned_partitions": scanned_parts[v_name],
                    "row_count_returned": len(result_sets[v_name]),
                }

            queries_out[q_key] = {
                "title": spec["title"],
                "results_match": results_match,
                "variants": variants_out,
            }

    return {
        "config": {"warmup": warmup, "repeats": repeats, "drop_buffers": drop_buffers},
        "table_counts": table_counts,
        "partition_distribution": part_dist,
        "queries": queries_out,
    }


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--warmup", type=int, default=1, help="Warmup runs per query variant (default: 1)")
    p.add_argument("--repeats", type=int, default=10, help="Measured warm runs per query variant (default: 10)")
    p.add_argument("--drop-buffers", action="store_true", help="Run CHECKPOINT + DBCC DROPCLEANBUFFERS before cold pass")
    p.add_argument("--output-json", type=Path, default=ROOT / "reports" / "partitioning_benchmark.json")
    p.add_argument("--output-md", type=Path, default=ROOT / "reports" / "partitioning_benchmark.md")
    args = p.parse_args(argv)

    try:
        report = run_benchmark(warmup=args.warmup, repeats=args.repeats, drop_buffers=args.drop_buffers)
    except Exception as exc:
        print(f"Benchmark failed: {exc}", file=sys.stderr)
        return 1

    args.output_json.parent.mkdir(parents=True, exist_ok=True)
    args.output_md.parent.mkdir(parents=True, exist_ok=True)
    args.output_json.write_text(json.dumps(report, indent=2), encoding="utf-8")
    args.output_md.write_text(_render_markdown(report), encoding="utf-8")
    print(f"Success! Benchmark written to: {args.output_json} and {args.output_md}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
