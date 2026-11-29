-- ============================================================================
-- Public Library Network Data Warehouse (LibraryDW)
-- 06: Partitioned vs Non-Partitioned Inspection & Comparison Queries
-- ============================================================================

USE LibraryDW;
GO

-- ----------------------------------------------------------------------------
-- P1: Inspect Partition Functions, Boundary Values, and Partition Schemes
-- ----------------------------------------------------------------------------
SELECT
    pf.name              AS PartitionFunction,
    ps.name              AS PartitionScheme,
    pf.type_desc         AS PartitionType,
    pf.boundary_value_on_right AS IsRangeRight,
    prv.boundary_id      AS BoundaryID,
    prv.value            AS BoundaryValue
FROM sys.partition_functions pf
JOIN sys.partition_schemes ps           ON pf.function_id = ps.function_id
LEFT JOIN sys.partition_range_values prv ON pf.function_id = prv.function_id
ORDER BY pf.name, prv.boundary_id;
GO

-- ----------------------------------------------------------------------------
-- P2: Row Distribution Across Partitions (Partitioned Fact & Flat Tables)
-- ----------------------------------------------------------------------------
SELECT
    OBJECT_NAME(p.object_id) AS TableName,
    p.partition_number       AS PartitionNumber,
    prv.value                AS LowerBoundaryInclusive,
    p.rows                   AS RowCountInPartition
FROM sys.partitions p
JOIN sys.indexes i ON p.object_id = i.object_id AND p.index_id = i.index_id
JOIN sys.partition_schemes ps ON i.data_space_id = ps.data_space_id
LEFT JOIN sys.partition_range_values prv
    ON ps.function_id = prv.function_id
   AND p.partition_number = prv.boundary_id + 1
WHERE i.index_id IN (0, 1)
ORDER BY TableName, p.partition_number;
GO

-- ----------------------------------------------------------------------------
-- P3: Compare Indexes on Non-Partitioned vs Partitioned Tables
-- ----------------------------------------------------------------------------
SELECT
    OBJECT_NAME(i.object_id) AS TableName,
    i.name                   AS IndexName,
    i.type_desc              AS IndexType,
    ds.type_desc             AS StorageType,
    ds.name                  AS StorageLocation
FROM sys.indexes i
JOIN sys.tables t       ON i.object_id = t.object_id
JOIN sys.data_spaces ds ON i.data_space_id = ds.data_space_id
WHERE t.name IN (
    'BOOK_BORROWING', 'BOOK_BORROWING_PARTITIONED',
    'DEBT', 'DEBT_PARTITIONED',
    'FLAT_BOOK_BORROWING', 'FLAT_BOOK_BORROWING_PARTITIONED'
)
  AND i.name IS NOT NULL
ORDER BY TableName, i.index_id;
GO

-- ----------------------------------------------------------------------------
-- P4: Query Comparison (STATISTICS IO & TIME) — BOOK_BORROWING vs Partitioned
--     Filters to 2026 Q4 (triggers Partition Elimination on Partition #5)
-- ----------------------------------------------------------------------------
SET STATISTICS IO ON;
SET STATISTICS TIME ON;

-- 4a) Non-partitioned BOOK_BORROWING
SELECT
    br.BranchName,
    COUNT(1) AS BorrowedBooks_NonPartitioned
FROM dbo.BOOK_BORROWING bb
JOIN dbo.LIBRARY_BRANCH br ON bb.Id_Branch = br.Id_Branch
WHERE bb.Id_BorrowDate BETWEEN 20261001 AND 20261231
GROUP BY br.BranchName
ORDER BY BorrowedBooks_NonPartitioned DESC;

-- 4b) Partitioned BOOK_BORROWING_PARTITIONED (Partition Elimination -> Partition 5)
SELECT
    br.BranchName,
    COUNT(1) AS BorrowedBooks_Partitioned,
    $PARTITION.PF_DateKey_Year(MIN(bb.Id_BorrowDate)) AS ScannedPartitionNo
FROM dbo.BOOK_BORROWING_PARTITIONED bb
JOIN dbo.LIBRARY_BRANCH br ON bb.Id_Branch = br.Id_Branch
WHERE bb.Id_BorrowDate BETWEEN 20261001 AND 20261231
GROUP BY br.BranchName
ORDER BY BorrowedBooks_Partitioned DESC;

SET STATISTICS IO OFF;
SET STATISTICS TIME OFF;
GO

-- ----------------------------------------------------------------------------
-- P5: Query Comparison — DEBT vs DEBT_PARTITIONED (2026 Active Unpaid Debts)
-- ----------------------------------------------------------------------------
SET STATISTICS IO ON;

-- 5a) Non-partitioned DEBT
SELECT
    Id_Branch,
    COUNT(1) AS UnpaidCount_NonPartitioned,
    SUM(OutstandingFineEUR) AS TotalUnpaidEUR
FROM dbo.DEBT
WHERE Id_DebtStatus = 1
  AND Id_DebtStartDate >= 20260101
GROUP BY Id_Branch;

-- 5b) Partitioned DEBT_PARTITIONED (scans only Partition #5 for >= 20260101)
SELECT
    Id_Branch,
    COUNT(1) AS UnpaidCount_Partitioned,
    SUM(OutstandingFineEUR) AS TotalUnpaidEUR,
    $PARTITION.PF_DateKey_Year(MIN(Id_DebtStartDate)) AS ScannedPartitionNo
FROM dbo.DEBT_PARTITIONED
WHERE Id_DebtStatus = 1
  AND Id_DebtStartDate >= 20260101
GROUP BY Id_Branch;

SET STATISTICS IO OFF;
GO

-- ----------------------------------------------------------------------------
-- P6: Query Comparison — FLAT_BOOK_BORROWING (Table vs View vs Partitioned)
-- ----------------------------------------------------------------------------
-- 6a) Nonmaterialized View
SELECT Genre, COUNT(1) AS Cnt FROM dbo.FLAT_BOOK_BORROWING_VIEW WHERE BorrowDate >= '2026-01-01' GROUP BY Genre ORDER BY Cnt DESC;

-- 6b) Normal Physical Flat Table
SELECT Genre, COUNT(1) AS Cnt FROM dbo.FLAT_BOOK_BORROWING WHERE BorrowDate >= '2026-01-01' GROUP BY Genre ORDER BY Cnt DESC;

-- 6c) Partitioned Physical Flat Table (with $PARTITION proof)
SELECT
    Genre,
    COUNT(1) AS Cnt,
    $PARTITION.PF_FlatDate_Year(MIN(BorrowDate)) AS ScannedPartitionNo
FROM dbo.FLAT_BOOK_BORROWING_PARTITIONED
WHERE BorrowDate >= '2026-01-01'
GROUP BY Genre
ORDER BY Cnt DESC;
GO
