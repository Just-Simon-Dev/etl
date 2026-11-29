# Partitioned vs. Non-Partitioned Performance Benchmark

- **Total `BOOK_BORROWING` rows:** `7`
- **Total `DEBT` rows:** `4`
- **Warmup runs per variant:** `1` | **Measured warm runs:** `5`

## 1. Partition Row Distribution

| Table | Partition # | Lower Boundary (Inclusive) | Rows |
|---|---:|---|---:|
| `BOOK_BORROWING_PARTITIONED` | 1 | `< MIN` | 0 |
| `BOOK_BORROWING_PARTITIONED` | 2 | `20230101` | 0 |
| `BOOK_BORROWING_PARTITIONED` | 3 | `20240101` | 0 |
| `BOOK_BORROWING_PARTITIONED` | 4 | `20250101` | 4 |
| `BOOK_BORROWING_PARTITIONED` | 5 | `20260101` | 3 |
| `DEBT_PARTITIONED` | 1 | `< MIN` | 0 |
| `DEBT_PARTITIONED` | 2 | `20230101` | 0 |
| `DEBT_PARTITIONED` | 3 | `20240101` | 0 |
| `DEBT_PARTITIONED` | 4 | `20250101` | 2 |
| `DEBT_PARTITIONED` | 5 | `20260101` | 2 |
| `FLAT_BOOK_BORROWING_PARTITIONED` | 1 | `< MIN` | 0 |
| `FLAT_BOOK_BORROWING_PARTITIONED` | 2 | `Jan  1 2023` | 0 |
| `FLAT_BOOK_BORROWING_PARTITIONED` | 3 | `Jan  1 2024` | 0 |
| `FLAT_BOOK_BORROWING_PARTITIONED` | 4 | `Jan  1 2025` | 4 |
| `FLAT_BOOK_BORROWING_PARTITIONED` | 5 | `Jan  1 2026` | 3 |

## 2. Query Timing & Logical I/O Comparison

| Query | Variant | Cold (ms) | Warm Median (ms) | Min–Max (ms) | Logical Reads | CPU (ms) | Partitions Scanned | Results Match |
|---|---|---:|---:|---:|---:|---:|---|---|
| `Q1_borrowing_2026_q4` | `non_partitioned` | 2.28 | **0.40** | 0.38–0.56 | 6 | 0 | `N/A (unpartitioned)` | `YES` |
| `Q1_borrowing_2026_q4` | `partitioned` | 2.21 | **0.41** | 0.38–0.56 | 6 | 0 | `5` | `YES` |
| `Q2_unpaid_debt_2026` | `non_partitioned` | 1.63 | **0.35** | 0.34–0.45 | 2 | 0 | `N/A (unpartitioned)` | `YES` |
| `Q2_unpaid_debt_2026` | `partitioned` | 31.55 | **0.34** | 0.33–0.38 | 2 | 0 | `5` | `YES` |
| `Q3_flat_2026_by_genre` | `view` | 18.92 | **0.45** | 0.41–1.13 | 22 | 0 | `N/A (unpartitioned)` | `YES` |
| `Q3_flat_2026_by_genre` | `non_partitioned` | 10.25 | **0.37** | 0.36–0.39 | 2 | 0 | `N/A (unpartitioned)` | `YES` |
| `Q3_flat_2026_by_genre` | `partitioned` | 6.14 | **0.44** | 0.36–0.84 | 2 | 0 | `5` | `YES` |
| `Q4_full_scan_weekday_weekend` | `non_partitioned` | 9.76 | **0.40** | 0.38–0.44 | 16 | 0 | `N/A (unpartitioned)` | `YES` |
| `Q4_full_scan_weekday_weekend` | `partitioned` | 2.29 | **0.41** | 0.39–0.50 | 18 | 0 | `1, 2, 3, 4, 5` | `YES` |
| `Q5_selective_book_lookup` | `non_partitioned` | 1.75 | **0.36** | 0.35–0.43 | 10 | 0 | `N/A (unpartitioned)` | `YES` |
| `Q5_selective_book_lookup` | `partitioned` | 27.96 | **0.38** | 0.36–0.51 | 6 | 0 | `1, 2, 3, 4, 5` | `YES` |

## 3. Key Takeaways

- **Date-range filtered queries (`Q1`, `Q2`, `Q3`):** Yearly `RANGE RIGHT` partitioning restricts SQL Server to scanning only the qualifying yearly partition(s) (`Partition #5` for 2026), reducing scanned pages as historical partitions grow.
- **Materialized flat table vs. live view (`Q3`):** Querying `FLAT_BOOK_BORROWING` / `FLAT_BOOK_BORROWING_PARTITIONED` avoids the runtime 8-table join performed by `FLAT_BOOK_BORROWING_VIEW`.
- **Full-history & non-aligned lookups (`Q4`, `Q5`):** When queries omit a predicate on the partitioning column (`Id_BorrowDate` / `Id_DebtStartDate`), SQL Server must touch all partitions; non-partitioned composite indexes (`IX_BB_Book_BorrowDate`) can require fewer index probes for single-book lookups.
