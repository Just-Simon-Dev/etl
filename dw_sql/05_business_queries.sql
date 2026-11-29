-- ============================================================================
-- Public Library Network Data Warehouse (LibraryDW)
-- 05: Ready-to-Use Business Queries (B1-B5 and D1-D5) in T-SQL
-- ============================================================================

USE LibraryDW;
GO

-- ----------------------------------------------------------------------------
-- B1: Which branches reached +0.5% monthly borrowing growth?
-- ----------------------------------------------------------------------------
WITH MonthlyBranch AS (
    SELECT
        br.BranchName,
        d.[Year],
        d.MonthNo,
        d.[Month],
        COUNT(1) AS BorrowedBooks,
        LAG(COUNT(1)) OVER (
            PARTITION BY br.Id_Branch
            ORDER BY d.[Year], d.MonthNo
        ) AS PrevMonthBorrowedBooks
    FROM dbo.BOOK_BORROWING bb
    JOIN dbo.LIBRARY_BRANCH br ON bb.Id_Branch = br.Id_Branch
    JOIN dbo.[DATE] d          ON bb.Id_BorrowDate = d.Id_Date
    GROUP BY br.Id_Branch, br.BranchName, d.[Year], d.MonthNo, d.[Month]
)
SELECT
    BranchName,
    [Year],
    MonthNo,
    [Month],
    BorrowedBooks,
    PrevMonthBorrowedBooks,
    CAST((BorrowedBooks - PrevMonthBorrowedBooks) * 100.0 / NULLIF(PrevMonthBorrowedBooks, 0) AS DECIMAL(10,2)) AS MoMGrowthPct
FROM MonthlyBranch
WHERE PrevMonthBorrowedBooks IS NOT NULL
  AND (BorrowedBooks - PrevMonthBorrowedBooks) * 1.0 / NULLIF(PrevMonthBorrowedBooks, 0) >= 0.005
ORDER BY [Year], MonthNo, MoMGrowthPct DESC;
GO

-- ----------------------------------------------------------------------------
-- B2: Most frequently borrowed genres and authors this quarter (2026 Q4)
-- ----------------------------------------------------------------------------
SELECT
    b.Genre,
    b.AuthorFullName,
    COUNT(1) AS BorrowedBooks
FROM dbo.BOOK_BORROWING bb
JOIN dbo.BOOK b   ON bb.Id_Book = b.Id_Book
JOIN dbo.[DATE] d ON bb.Id_BorrowDate = d.Id_Date
WHERE d.[Year] = 2026
  AND d.Quarter = 4
GROUP BY b.Genre, b.AuthorFullName
ORDER BY BorrowedBooks DESC, b.Genre, b.AuthorFullName;
GO

-- ----------------------------------------------------------------------------
-- B3: Compare borrowed books on weekends vs. weekdays
-- ----------------------------------------------------------------------------
SELECT
    d.WorkingDay,
    COUNT(1) AS BorrowedBooks
FROM dbo.BOOK_BORROWING bb
JOIN dbo.[DATE] d ON bb.Id_BorrowDate = d.Id_Date
WHERE d.Id_Date > 0
GROUP BY d.WorkingDay
ORDER BY BorrowedBooks DESC;
GO

-- ----------------------------------------------------------------------------
-- B4: Books borrowed by newly registered vs. long-term active users
-- ----------------------------------------------------------------------------
SELECT
    CASE
        WHEN DATEDIFF(DAY, u.RegistrationDate, d.FullDate) < 365 THEN 'Newly registered user'
        ELSE 'Long-term active user'
    END AS UserTenureGroup,
    COUNT(1) AS BorrowedBooks
FROM dbo.BOOK_BORROWING bb
JOIN dbo.LIBRARY_USER u ON bb.Id_User = u.Id_User
JOIN dbo.[DATE] d       ON bb.Id_BorrowDate = d.Id_Date
GROUP BY
    CASE
        WHEN DATEDIFF(DAY, u.RegistrationDate, d.FullDate) < 365 THEN 'Newly registered user'
        ELSE 'Long-term active user'
    END
ORDER BY BorrowedBooks DESC;
GO

-- ----------------------------------------------------------------------------
-- B5: Average number of books borrowed per active user in the analyzed period (2026)
-- ----------------------------------------------------------------------------
SELECT
    COUNT(1) AS TotalBorrowedBooks,
    COUNT(DISTINCT u.UserCardNumber) AS ActiveBorrowingUsers,
    CAST(COUNT(1) * 1.0 / NULLIF(COUNT(DISTINCT u.UserCardNumber), 0) AS DECIMAL(10,3)) AS AvgBooksBorrowedPerUser
FROM dbo.BOOK_BORROWING bb
JOIN dbo.LIBRARY_USER u ON bb.Id_User = u.Id_User
JOIN dbo.[DATE] d       ON bb.Id_BorrowDate = d.Id_Date
WHERE d.[Year] = 2026;
GO

-- ----------------------------------------------------------------------------
-- D1: Total overall debt amount of all users at the end of the current year (2026-12-31)
-- ----------------------------------------------------------------------------
SELECT
    SUM(de.OutstandingFineEUR) AS TotalOutstandingDebtEUR
FROM dbo.DEBT de
JOIN dbo.DEBT_STATUS ds ON de.Id_DebtStatus = ds.Id_DebtStatus
JOIN dbo.[DATE] sd      ON de.Id_DebtStartDate = sd.Id_Date
WHERE ds.DebtStatus = 'Unpaid'
  AND sd.FullDate <= '2026-12-31';
GO

-- ----------------------------------------------------------------------------
-- D2: In how many different library branches does each debtor have unpaid fines,
--     and what is the average number of branches across all active debtors?
-- ----------------------------------------------------------------------------
WITH DebtorBranches AS (
    SELECT
        u.UserCardNumber,
        COUNT(DISTINCT de.Id_Branch) AS NumberOfBranches
    FROM dbo.DEBT de
    JOIN dbo.LIBRARY_USER u ON de.Id_User = u.Id_User
    JOIN dbo.DEBT_STATUS ds ON de.Id_DebtStatus = ds.Id_DebtStatus
    WHERE ds.DebtStatus = 'Unpaid'
    GROUP BY u.UserCardNumber
)
SELECT
    UserCardNumber,
    NumberOfBranches,
    AVG(CAST(NumberOfBranches AS DECIMAL(10,2))) OVER () AS AvgBranchesAcrossActiveDebtors
FROM DebtorBranches
ORDER BY NumberOfBranches DESC, UserCardNumber;
GO

-- ----------------------------------------------------------------------------
-- D3: Average time to return the book, pay the fine, and restore normal user status
-- ----------------------------------------------------------------------------
SELECT
    AVG(CASE WHEN rd.Id_Date > 0 THEN CAST(DATEDIFF(DAY, sd.FullDate, rd.FullDate) AS FLOAT) END) AS AvgDaysToReturnBook,
    AVG(CASE WHEN st.Id_Date > 0 THEN CAST(DATEDIFF(DAY, sd.FullDate, st.FullDate) AS FLOAT) END) AS AvgDaysToPayFine,
    AVG(CASE
            WHEN rd.Id_Date > 0 AND st.Id_Date > 0 THEN
                CAST(DATEDIFF(DAY, sd.FullDate, CASE WHEN rd.FullDate >= st.FullDate THEN rd.FullDate ELSE st.FullDate END) AS FLOAT)
        END) AS AvgDaysToRestoreNormalStatus,
    AVG(CAST(de.ResolutionDays AS FLOAT)) AS AvgNotificationToSettlementDays
FROM dbo.DEBT de
JOIN dbo.[DATE] sd ON de.Id_DebtStartDate = sd.Id_Date
JOIN dbo.[DATE] rd ON de.Id_ReturnDate    = rd.Id_Date
JOIN dbo.[DATE] st ON de.Id_SettlementDate = st.Id_Date;
GO

-- ----------------------------------------------------------------------------
-- D4: Which branch generated the highest number of new debtors in the last quarter (2026 Q4)?
-- ----------------------------------------------------------------------------
SELECT
    br.BranchName,
    COUNT(DISTINCT u.UserCardNumber) AS NewDebtors
FROM dbo.DEBT de
JOIN dbo.LIBRARY_BRANCH br ON de.Id_Branch = br.Id_Branch
JOIN dbo.LIBRARY_USER u    ON de.Id_User = u.Id_User
JOIN dbo.[DATE] sd         ON de.Id_DebtStartDate = sd.Id_Date
WHERE sd.[Year] = 2026
  AND sd.Quarter = 4
GROUP BY br.BranchName
ORDER BY NewDebtors DESC, br.BranchName;
GO

-- ----------------------------------------------------------------------------
-- D5: Compare active debtors between current (2026) and previous (2025) year-end
--     for the 10% reduction goal
-- ----------------------------------------------------------------------------
WITH YearEndDebtors AS (
    SELECT
        2025 AS ReportingYear,
        COUNT(DISTINCT u.UserCardNumber) AS ActiveDebtors
    FROM dbo.DEBT de
    JOIN dbo.LIBRARY_USER u ON de.Id_User = u.Id_User
    JOIN dbo.[DATE] sd      ON de.Id_DebtStartDate = sd.Id_Date
    LEFT JOIN dbo.[DATE] st ON de.Id_SettlementDate = st.Id_Date
    WHERE sd.FullDate <= '2025-12-31'
      AND (de.Id_SettlementDate < 0 OR st.FullDate > '2025-12-31')

    UNION ALL

    SELECT
        2026 AS ReportingYear,
        COUNT(DISTINCT u.UserCardNumber) AS ActiveDebtors
    FROM dbo.DEBT de
    JOIN dbo.LIBRARY_USER u ON de.Id_User = u.Id_User
    JOIN dbo.[DATE] sd      ON de.Id_DebtStartDate = sd.Id_Date
    LEFT JOIN dbo.[DATE] st ON de.Id_SettlementDate = st.Id_Date
    WHERE sd.FullDate <= '2026-12-31'
      AND (de.Id_SettlementDate < 0 OR st.FullDate > '2026-12-31')
)
SELECT
    ReportingYear,
    ActiveDebtors,
    LAG(ActiveDebtors) OVER (ORDER BY ReportingYear) AS PrevYearDebtors,
    CAST(
        (LAG(ActiveDebtors) OVER (ORDER BY ReportingYear) - ActiveDebtors) * 100.0
        / NULLIF(LAG(ActiveDebtors) OVER (ORDER BY ReportingYear), 0)
    AS DECIMAL(10,2)) AS ReductionPct
FROM YearEndDebtors
ORDER BY ReportingYear;
GO
