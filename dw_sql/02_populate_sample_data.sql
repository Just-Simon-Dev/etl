-- ============================================================================
-- Public Library Network Data Warehouse (LibraryDW)
-- 02: Populate Calendar, Clock, Status & Sample Validation Data
-- ============================================================================

USE LibraryDW;
GO

-- Clear existing data in dependency order
DELETE FROM dbo.DEBT;
DELETE FROM dbo.BOOK_BORROWING;
DELETE FROM dbo.DEBT_STATUS;
DELETE FROM dbo.TIME;
DELETE FROM dbo.DATE;
DELETE FROM dbo.LIBRARY_USER;
DELETE FROM dbo.LIBRARY_BRANCH;
DELETE FROM dbo.BOOK;
GO

-- ============================================================================
-- 1. Special Dimension Members + Calendar DATE (2022-01-01 to 2026-12-31)
-- ============================================================================

INSERT INTO dbo.DATE (Id_Date, FullDate, Day, MonthNo, Month, Quarter, Year, DayOfWeek, WorkingDay)
VALUES
    (-1, NULL, NULL, NULL, 'N/A', NULL, NULL, 'N/A', 'Not Yet Returned'),
    (-2, NULL, NULL, NULL, 'N/A', NULL, NULL, 'N/A', 'Not Yet Settled'),
    (-3, NULL, NULL, NULL, 'N/A', NULL, NULL, 'N/A', 'Unknown');

;WITH Dates AS (
    SELECT CAST('2022-01-01' AS DATE) AS dt
    UNION ALL
    SELECT DATEADD(DAY, 1, dt)
    FROM Dates
    WHERE dt < '2026-12-31'
)
INSERT INTO dbo.DATE (Id_Date, FullDate, Day, MonthNo, Month, Quarter, Year, DayOfWeek, WorkingDay)
SELECT
    CONVERT(INT, CONVERT(CHAR(8), dt, 112)) AS Id_Date,
    dt                                      AS FullDate,
    DAY(dt)                                 AS Day,
    MONTH(dt)                               AS MonthNo,
    DATENAME(MONTH, dt)                     AS Month,
    DATEPART(QUARTER, dt)                   AS Quarter,
    YEAR(dt)                                AS Year,
    DATENAME(WEEKDAY, dt)                   AS DayOfWeek,
    CASE WHEN DATENAME(WEEKDAY, dt) IN ('Saturday', 'Sunday') THEN 'Weekend' ELSE 'Weekday' END AS WorkingDay
FROM Dates
OPTION (MAXRECURSION 0);
GO

-- ============================================================================
-- 2. Clock TIME (00:00 to 23:59 + Unknown -1)
-- ============================================================================

INSERT INTO dbo.TIME (Id_Time, Hour, Minute, TimeOfDay)
VALUES (-1, NULL, NULL, 'Unknown');

;WITH Mins AS (
    SELECT 0 AS m
    UNION ALL
    SELECT m + 1 FROM Mins WHERE m < 1439
)
INSERT INTO dbo.TIME (Id_Time, Hour, Minute, TimeOfDay)
SELECT
    (m / 60) * 100 + (m % 60) AS Id_Time,
    m / 60                    AS Hour,
    m % 60                    AS Minute,
    CASE
        WHEN m / 60 BETWEEN 0  AND 5  THEN 'Night'
        WHEN m / 60 BETWEEN 6  AND 11 THEN 'Morning'
        WHEN m / 60 BETWEEN 12 AND 17 THEN 'Afternoon'
        ELSE 'Evening'
    END AS TimeOfDay
FROM Mins
OPTION (MAXRECURSION 0);
GO

-- ============================================================================
-- 3. DEBT_STATUS
-- ============================================================================

INSERT INTO dbo.DEBT_STATUS (Id_DebtStatus, DebtStatus)
VALUES
    (1, 'Unpaid'),
    (2, 'Settled'),
    (3, 'Waived');
GO

-- ============================================================================
-- 4. BOOK (Sample Validation Catalogue)
-- ============================================================================

INSERT INTO dbo.BOOK (Id_Book, BookID, ISBN, Title, Genre, PublishingYear, AuthorFirstName, AuthorLastName, AuthorFullName)
VALUES
    (1,  101, '978-83-000101', 'The Baltic Chronicle',       'History',   '2018', 'Jan',       'Kowalski',   'Jan Kowalski'),
    (2,  102, '978-83-000102', 'Clean Data Warehousing',     'Science',   '2022', 'Anna',      'Nowak',      'Anna Nowak'),
    (3,  103, '978-83-000103', 'Shadows over Gdansk',        'Crime',     '2021', 'Piotr',     'Wisniewski', 'Piotr Wisniewski'),
    (4,  104, '978-83-000104', 'Starlight Kingdom',          'Fantasy',   '2020', 'Maria',     'Wojcik',     'Maria Wojcik'),
    (5,  105, '978-83-000105', 'The Silent Harbor',          'Fiction',   '2019', 'Tomasz',    'Kaminski',   'Tomasz Kaminski'),
    (6,  106, '978-83-000106', 'Life of Copernicus',         'Biography', '2017', 'Ewa',       'Zielinska',  'Ewa Zielinska'),
    (7,  107, '978-83-000107', 'SQL Patterns in Practice',   'Science',   '2023', 'Anna',      'Nowak',      'Anna Nowak'),
    (8,  108, '978-83-000108', 'Midnight in Wrzeszcz',       'Crime',     '2024', 'Piotr',     'Wisniewski', 'Piotr Wisniewski'),
    (9,  109, '978-83-000109', 'The Amber Crown',            'Fantasy',   '2021', 'Maria',     'Wojcik',     'Maria Wojcik'),
    (10, 110, '978-83-000110', 'Modern Analytics',           'Science',   '2024', 'Michal',    'Lewandowski','Michal Lewandowski');
GO

-- ============================================================================
-- 5. LIBRARY_BRANCH
-- ============================================================================

INSERT INTO dbo.LIBRARY_BRANCH (Id_Branch, BranchName, District, Address, PostalCode, SizeCategory, OpeningHoursCategory)
VALUES
    (1, 'Central Library',    'Centrum',   'ul. Targ Weglowy 1', '80-001', 'Large',  'Workingday(8-20)'),
    (2, 'Wrzeszcz Branch',    'Wrzeszcz',  'ul. Grunwaldzka 45', '80-241', 'Medium', 'Workingday(8-20)'),
    (3, 'Oliwa Reading Room', 'Oliwa',     'ul. Opacka 12',      '80-338', 'Small',  'Weekend (9-14)'),
    (4, 'Przymorze Hub',      'Przymorze', 'ul. Obroncow 8',     '80-398', 'Large',  'Workingday(8-20)'),
    (5, 'Morena Point',       'Morena',    'ul. Piecewska 22',   '80-288', 'Small',  'Weekend (9-14)');
GO

-- ============================================================================
-- 6. LIBRARY_USER (SCD Type 2)
-- ============================================================================

INSERT INTO dbo.LIBRARY_USER (Id_User, UserCardNumber, RegistrationDate, YearOfBirth, Gender, EducationLevel, EmploymentStatus, ValidFrom, ValidTo, IsCurrent)
VALUES
    -- CARD0000001: Youth -> Young Adult, registered 2022 (Long-term)
    (1,  'CARD0000001', '2022-03-10', 2009, 'F', 'Secondary', 'Student',    '2022-03-10', '9999-12-31', 1),
    -- CARD0000002: Young Adult, SCD2 change in 2026 (Student -> Employed)
    (2,  'CARD0000002', '2023-05-15', 2002, 'M', 'Higher',    'Student',    '2023-05-15', '2026-01-01', 0),
    (3,  'CARD0000002', '2023-05-15', 2002, 'M', 'Higher',    'Employed',   '2026-01-01', '9999-12-31', 1),
    -- CARD0000003: Adult, registered 2021 (Long-term)
    (4,  'CARD0000003', '2021-01-20', 1985, 'F', 'Higher',    'Employed',   '2021-01-20', '9999-12-31', 1),
    -- CARD0000004: Senior, registered 2020 (Long-term)
    (5,  'CARD0000004', '2020-09-01', 1955, 'M', 'Secondary', 'Retired',    '2020-09-01', '9999-12-31', 1),
    -- CARD0000005: Newly registered in 2026 (NEW tenure group)
    (6,  'CARD0000005', '2026-06-01', 1994, 'F', 'Higher',    'Employed',   '2026-06-01', '9999-12-31', 1),
    -- CARD0000006: Newly registered in 2026 (NEW tenure group)
    (7,  'CARD0000006', '2026-08-15', 2004, 'M', 'Higher',    'Student',    '2026-08-15', '9999-12-31', 1),
    -- CARD0000007: Adult, registered 2024 (Long-term by 2026)
    (8,  'CARD0000007', '2024-02-11', 1978, 'F', 'Higher',    'Employed',   '2024-02-11', '9999-12-31', 1),
    -- CARD0000008: Adult, registered 2023
    (9,  'CARD0000008', '2023-11-05', 1990, 'M', 'Secondary', 'Unemployed', '2023-11-05', '9999-12-31', 1),
    -- CARD0000009: Senior, registered 2025
    (10, 'CARD0000009', '2025-04-12', 1958, 'F', 'Higher',    'Retired',    '2025-04-12', '9999-12-31', 1);
GO

-- ============================================================================
-- 7. BOOK_BORROWING (Sample facts across 2025-2026, weekdays/weekends, branches)
-- ============================================================================

INSERT INTO dbo.BOOK_BORROWING (BorrowID, Id_Book, Id_Branch, Id_User, Id_BorrowDate, Id_DueDate, Id_ReturnDate, LoanDurationDays, OverdueDays)
VALUES
    -- 2025 Borrowings (including year-end active debts for D5 comparison)
    (1001, 1, 1, 2, 20251010, 20251109, 20251120, 41, 11), -- Overdue, settled
    (1002, 2, 2, 4, 20251015, 20251114, -1,       NULL, NULL), -- Active debt on 2025-12-31
    (1003, 3, 1, 5, 20251101, 20251201, -1,       NULL, NULL), -- Active debt on 2025-12-31
    (1004, 4, 3, 8, 20251105, 20251205, 20260110, 66, 36), -- Active on 2025-12-31, settled in 2026
    (1005, 5, 4, 9, 20251110, 20251210, 20260105, 56, 26), -- Active on 2025-12-31, settled in 2026

    -- 2026 Q3 & Q4 Borrowings (Month-over-Month growth for B1, Weekend vs Weekday for B3)
    (1006, 2, 1, 1, 20260905, 20261005, 20260920, 15, 0),  -- Saturday (Weekend)
    (1007, 7, 1, 3, 20260912, 20261012, 20260925, 13, 0),  -- Saturday (Weekend)
    (1008, 3, 2, 4, 20260914, 20261014, 20261025, 41, 11), -- Overdue, settled
    (1009, 8, 1, 6, 20261003, 20261102, 20261018, 15, 0),  -- Saturday, NEW user
    (1010, 10,1, 3, 20261005, 20261104, 20261015, 10, 0),  -- Weekday
    (1011, 2, 1, 4, 20261007, 20261106, -1,       NULL, NULL), -- Active debt in Q4
    (1012, 7, 2, 6, 20261010, 20261109, 20261020, 10, 0),  -- Saturday, NEW user
    (1013, 9, 2, 7, 20261012, 20261111, -1,       NULL, NULL), -- Active debt in Q4
    (1014, 1, 3, 5, 20261017, 20261116, 20261030, 13, 0),  -- Saturday
    (1015, 6, 4, 10,20261019, 20261118, 20261101, 13, 0),  -- Weekday
    (1016, 2, 1, 3, 20261102, 20261202, 20261112, 10, 0),  -- Weekday
    (1017, 7, 1, 6, 20261105, 20261205, 20261115, 10, 0),  -- Weekday, NEW user
    (1018, 8, 1, 7, 20261107, 20261207, 20261118, 11, 0),  -- Saturday, NEW user
    (1019, 10,1, 1, 20261110, 20261210, 20261120, 10, 0),  -- Weekday
    (1020, 4, 5, 8, 20261114, 20261214, 20261122, 8,  0);  -- Saturday
GO

-- ============================================================================
-- 8. DEBT (Accumulating Snapshot Fact)
-- ============================================================================

INSERT INTO dbo.DEBT (
    BorrowID, Id_User, Id_Branch, Id_Book,
    Id_DueDate, Id_DebtStartDate, Id_ReturnDate, Id_NotificationDate, Id_SettlementDate,
    Id_NotificationTime, Id_SettlementTime, Id_DebtStatus,
    OverdueDays, SettledFineEUR, FineAmountEUR, OutstandingFineEUR, ResolutionDays
)
VALUES
    -- 1001: Settled in 2025
    (1001, 2, 1, 1, 20251109, 20251110, 20251120, 20251110, 20251122, 900, 1430, 2, 11, 3.30,  3.30,  0.00, 12),
    -- 1002: Unpaid across 2025-12-31 and still unpaid (Branch 2, User 4)
    (1002, 4, 2, 2, 20251114, 20251115, -1,       20251115, -2,       900, -1,   1, 40, NULL,  12.00, 12.00, NULL),
    -- 1003: Unpaid in 2025 (User 5, Branch 1), Waived later? Keep Unpaid for active debtor at 2025-12-31, or Settled in 2026
    (1003, 5, 1, 3, 20251201, 20251202, 20260201, 20251202, 20260205, 900, 1115, 2, 62, 18.60, 18.60, 0.00, 65),
    -- 1004: Active on 2025-12-31, Settled in 2026
    (1004, 8, 3, 4, 20251205, 20251206, 20260110, 20251206, 20260112, 900, 1600, 2, 36, 10.80, 10.80, 0.00, 37),
    -- 1005: Active on 2025-12-31, Settled in 2026
    (1005, 9, 4, 5, 20251210, 20251211, 20260105, 20251211, 20260108, 900, 1045, 2, 26, 7.80,  7.80,  0.00, 28),
    -- 1008: Settled in 2026 Q4
    (1008, 4, 2, 3, 20261014, 20261015, 20261025, 20261015, 20261027, 900, 1520, 2, 11, 3.30,  3.30,  0.00, 12),
    -- 1011: Active Unpaid in 2026 Q4 (User 4, Branch 1 -> User 4 has unpaid debt at Branch 1 and Branch 2!)
    (1011, 4, 1, 2, 20261106, 20261107, -1,       20261107, -2,       900, -1,   1, 17, NULL,  5.10,  5.10, NULL),
    -- 1013: Active Unpaid in 2026 Q4 (User 7, Branch 2)
    (1013, 7, 2, 9, 20261111, 20261112, -1,       20261112, -2,       900, -1,   1, 12, NULL,  3.60,  3.60, NULL);
GO
