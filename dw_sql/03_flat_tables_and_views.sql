-- ============================================================================
-- Public Library Network Data Warehouse (LibraryDW)
-- 03: Flat Table Design (Nonmaterialized View + Materialized Normal Table)
-- ============================================================================

USE LibraryDW;
GO

IF OBJECT_ID('dbo.FLAT_BOOK_BORROWING_VIEW', 'V') IS NOT NULL
    DROP VIEW dbo.FLAT_BOOK_BORROWING_VIEW;
GO

CREATE VIEW dbo.FLAT_BOOK_BORROWING_VIEW AS
SELECT
    -- Keys
    bb.BorrowID,
    b.BookID,
    u.UserCardNumber,
    bb.Id_Branch,

    -- Book attributes
    b.ISBN,
    b.Title,
    b.Genre,
    b.PublishingYear,
    b.AuthorFullName,

    -- Branch attributes
    br.BranchName,
    br.District,
    br.SizeCategory,
    br.OpeningHoursCategory,

    -- User (SCD2) attributes
    u.RegistrationDate,
    u.YearOfBirth,
    u.Gender,
    u.EducationLevel,
    u.EmploymentStatus,

    -- Date roles
    borrow_dt.FullDate      AS BorrowDate,
    borrow_dt.Year          AS BorrowYear,
    borrow_dt.Quarter       AS BorrowQuarter,
    borrow_dt.MonthNo       AS BorrowMonthNo,
    borrow_dt.Month         AS BorrowMonth,
    borrow_dt.DayOfWeek     AS BorrowDayOfWeek,
    borrow_dt.WorkingDay    AS BorrowWorkingDay,
    due_dt.FullDate         AS DueDate,
    return_dt.FullDate      AS ReturnDate,

    -- Debt lifecycle (left-joined)
    debt_start_dt.FullDate  AS DebtStartDate,
    notif_dt.FullDate       AS NotificationDate,
    settle_dt.FullDate      AS SettlementDate,
    ds.DebtStatus,

    -- Measures
    bb.LoanDurationDays,
    COALESCE(d.OverdueDays, bb.OverdueDays, 0) AS OverdueDays,
    d.FineAmountEUR,
    COALESCE(d.OutstandingFineEUR, 0.00)       AS OutstandingFineEUR,
    d.ResolutionDays,

    -- Semantic fields: Age Group
    CASE
        WHEN u.YearOfBirth IS NULL OR borrow_dt.Year IS NULL THEN NULL
        ELSE borrow_dt.Year - u.YearOfBirth
    END AS AgeAtBorrowing,
    CASE
        WHEN u.YearOfBirth IS NULL OR borrow_dt.Year IS NULL THEN 'UNKNOWN'
        WHEN (borrow_dt.Year - u.YearOfBirth) < 18           THEN 'YOUTH_UNDER_18'
        WHEN (borrow_dt.Year - u.YearOfBirth) BETWEEN 18 AND 25 THEN 'YOUNG_ADULT_18_25'
        WHEN (borrow_dt.Year - u.YearOfBirth) BETWEEN 26 AND 64 THEN 'ADULT_26_64'
        ELSE 'SENIOR_65_PLUS'
    END AS BorrowingAgeGroupCode,
    CASE
        WHEN u.YearOfBirth IS NULL OR borrow_dt.Year IS NULL THEN 'Unknown'
        WHEN (borrow_dt.Year - u.YearOfBirth) < 18           THEN 'Youth <18'
        WHEN (borrow_dt.Year - u.YearOfBirth) BETWEEN 18 AND 25 THEN 'Young Adult 18-25'
        WHEN (borrow_dt.Year - u.YearOfBirth) BETWEEN 26 AND 64 THEN 'Adult 26-64'
        ELSE 'Senior 65+'
    END AS BorrowingAgeGroup,

    -- Semantic fields: User Tenure Group
    DATEDIFF(DAY, u.RegistrationDate, borrow_dt.FullDate) AS MembershipTenureDays,
    CASE
        WHEN DATEDIFF(DAY, u.RegistrationDate, borrow_dt.FullDate) < 365 THEN 'NEW'
        ELSE 'LONG_TERM'
    END AS UserTenureGroupCode,
    CASE
        WHEN DATEDIFF(DAY, u.RegistrationDate, borrow_dt.FullDate) < 365 THEN 'Newly registered user'
        ELSE 'Long-term active user'
    END AS UserTenureGroup,

    -- Semantic fields: Weekend flag
    CASE
        WHEN borrow_dt.WorkingDay = 'Weekend' THEN 1
        ELSE 0
    END AS IsWeekend
FROM dbo.BOOK_BORROWING bb
JOIN dbo.BOOK b               ON bb.Id_Book       = b.Id_Book
JOIN dbo.LIBRARY_BRANCH br    ON bb.Id_Branch     = br.Id_Branch
JOIN dbo.LIBRARY_USER u       ON bb.Id_User       = u.Id_User
JOIN dbo.DATE borrow_dt       ON bb.Id_BorrowDate = borrow_dt.Id_Date
JOIN dbo.DATE due_dt          ON bb.Id_DueDate    = due_dt.Id_Date
JOIN dbo.DATE return_dt       ON bb.Id_ReturnDate = return_dt.Id_Date
LEFT JOIN dbo.DEBT d          ON bb.BorrowID      = d.BorrowID
LEFT JOIN dbo.DEBT_STATUS ds  ON d.Id_DebtStatus  = ds.Id_DebtStatus
LEFT JOIN dbo.DATE debt_start_dt ON d.Id_DebtStartDate    = debt_start_dt.Id_Date
LEFT JOIN dbo.DATE notif_dt      ON d.Id_NotificationDate = notif_dt.Id_Date
LEFT JOIN dbo.DATE settle_dt     ON d.Id_SettlementDate   = settle_dt.Id_Date;
GO

-- Physical ("normal") flat table materialized from the semantic view
IF OBJECT_ID('dbo.FLAT_BOOK_BORROWING', 'U') IS NOT NULL
    DROP TABLE dbo.FLAT_BOOK_BORROWING;
GO

SELECT *
INTO dbo.FLAT_BOOK_BORROWING
FROM dbo.FLAT_BOOK_BORROWING_VIEW;
GO

ALTER TABLE dbo.FLAT_BOOK_BORROWING
    ALTER COLUMN BorrowID INT NOT NULL;
GO

ALTER TABLE dbo.FLAT_BOOK_BORROWING
    ADD CONSTRAINT PK_FLAT_BOOK_BORROWING PRIMARY KEY CLUSTERED (BorrowID);
GO

CREATE NONCLUSTERED INDEX IX_FLAT_BorrowDate
    ON dbo.FLAT_BOOK_BORROWING (BorrowDate, Id_Branch)
    INCLUDE (Genre, AuthorFullName, UserCardNumber, UserTenureGroupCode);

CREATE NONCLUSTERED INDEX IX_FLAT_DebtStatus
    ON dbo.FLAT_BOOK_BORROWING (DebtStatus, DebtStartDate)
    INCLUDE (UserCardNumber, Id_Branch, OutstandingFineEUR, ResolutionDays);
GO
