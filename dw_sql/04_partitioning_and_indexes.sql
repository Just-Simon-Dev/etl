-- ============================================================================
-- Public Library Network Data Warehouse (LibraryDW)
-- 04: Partitioned vs Non-Partitioned Versions & Indexes
-- ============================================================================

USE LibraryDW;
GO

-- ============================================================================
-- 1. Non-Partitioned Indexes on BOOK_BORROWING and DEBT
-- ============================================================================

IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = 'IX_BB_BorrowDate_Branch' AND object_id = OBJECT_ID('dbo.BOOK_BORROWING'))
CREATE NONCLUSTERED INDEX IX_BB_BorrowDate_Branch
    ON dbo.BOOK_BORROWING (Id_BorrowDate, Id_Branch)
    INCLUDE (Id_Book, Id_User, LoanDurationDays);

IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = 'IX_BB_Book_BorrowDate' AND object_id = OBJECT_ID('dbo.BOOK_BORROWING'))
CREATE NONCLUSTERED INDEX IX_BB_Book_BorrowDate
    ON dbo.BOOK_BORROWING (Id_Book, Id_BorrowDate);

IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = 'IX_Debt_Status_StartDate' AND object_id = OBJECT_ID('dbo.DEBT'))
CREATE NONCLUSTERED INDEX IX_Debt_Status_StartDate
    ON dbo.DEBT (Id_DebtStatus, Id_DebtStartDate)
    INCLUDE (Id_User, Id_Branch, OutstandingFineEUR, ResolutionDays);

IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = 'IX_User_Card_Valid' AND object_id = OBJECT_ID('dbo.LIBRARY_USER'))
CREATE NONCLUSTERED INDEX IX_User_Card_Valid
    ON dbo.LIBRARY_USER (UserCardNumber, ValidFrom, ValidTo)
    INCLUDE (IsCurrent, YearOfBirth, RegistrationDate);
GO

-- ============================================================================
-- 2. Partitioned Versions (Yearly Range Right on YYYYMMDD integer date key)
-- ============================================================================

IF OBJECT_ID('dbo.DEBT_PARTITIONED', 'U') IS NOT NULL DROP TABLE dbo.DEBT_PARTITIONED;
IF OBJECT_ID('dbo.BOOK_BORROWING_PARTITIONED', 'U') IS NOT NULL DROP TABLE dbo.BOOK_BORROWING_PARTITIONED;
IF EXISTS (SELECT 1 FROM sys.partition_schemes WHERE name = 'PS_DateKey_Year') DROP PARTITION SCHEME PS_DateKey_Year;
IF EXISTS (SELECT 1 FROM sys.partition_functions WHERE name = 'PF_DateKey_Year') DROP PARTITION FUNCTION PF_DateKey_Year;
GO

CREATE PARTITION FUNCTION PF_DateKey_Year (INT)
AS RANGE RIGHT FOR VALUES (20230101, 20240101, 20250101, 20260101);
GO

CREATE PARTITION SCHEME PS_DateKey_Year
AS PARTITION PF_DateKey_Year ALL TO ([PRIMARY]);
GO

CREATE TABLE dbo.BOOK_BORROWING_PARTITIONED (
    BorrowID          INT            NOT NULL,
    Id_Book           INT            NOT NULL,
    Id_Branch         INT            NOT NULL,
    Id_User           INT            NOT NULL,
    Id_BorrowDate     INT            NOT NULL,
    Id_DueDate        INT            NOT NULL,
    Id_ReturnDate     INT            NOT NULL,
    LoanDurationDays  DECIMAL(10,2)  NULL,
    OverdueDays       DECIMAL(10,2)  NULL,
    CONSTRAINT PK_BB_Part PRIMARY KEY CLUSTERED (Id_BorrowDate, BorrowID)
) ON PS_DateKey_Year (Id_BorrowDate);
GO

CREATE NONCLUSTERED INDEX IX_BB_Part_Branch_Book
    ON dbo.BOOK_BORROWING_PARTITIONED (Id_Branch, Id_Book)
    INCLUDE (Id_User, LoanDurationDays)
    ON PS_DateKey_Year (Id_BorrowDate);
GO

CREATE TABLE dbo.DEBT_PARTITIONED (
    BorrowID             INT             NOT NULL,
    Id_User              INT             NOT NULL,
    Id_Branch            INT             NOT NULL,
    Id_Book              INT             NOT NULL,
    Id_DueDate           INT             NOT NULL,
    Id_DebtStartDate     INT             NOT NULL,
    Id_ReturnDate        INT             NOT NULL,
    Id_NotificationDate  INT             NOT NULL,
    Id_SettlementDate    INT             NOT NULL,
    Id_NotificationTime  INT             NOT NULL,
    Id_SettlementTime    INT             NOT NULL,
    Id_DebtStatus        INT             NOT NULL,
    OverdueDays          DECIMAL(10,2)   NOT NULL,
    SettledFineEUR       DECIMAL(10,2)   NULL,
    FineAmountEUR        DECIMAL(10,2)   NOT NULL,
    OutstandingFineEUR   DECIMAL(10,2)   NOT NULL,
    ResolutionDays       DECIMAL(10,2)   NULL,
    CONSTRAINT PK_Debt_Part PRIMARY KEY CLUSTERED (Id_DebtStartDate, BorrowID)
) ON PS_DateKey_Year (Id_DebtStartDate);
GO

CREATE NONCLUSTERED INDEX IX_Debt_Part_Status_Branch
    ON dbo.DEBT_PARTITIONED (Id_DebtStatus, Id_Branch)
    INCLUDE (Id_User, OutstandingFineEUR, ResolutionDays)
    ON PS_DateKey_Year (Id_DebtStartDate);
GO

-- Populate partitioned tables from non-partitioned fact tables
INSERT INTO dbo.BOOK_BORROWING_PARTITIONED
SELECT * FROM dbo.BOOK_BORROWING;

INSERT INTO dbo.DEBT_PARTITIONED
SELECT * FROM dbo.DEBT;
GO

-- Partitioned version of FLAT_BOOK_BORROWING (by BorrowDate year)
IF OBJECT_ID('dbo.FLAT_BOOK_BORROWING_PARTITIONED', 'U') IS NOT NULL DROP TABLE dbo.FLAT_BOOK_BORROWING_PARTITIONED;
IF EXISTS (SELECT 1 FROM sys.partition_schemes WHERE name = 'PS_FlatDate_Year') DROP PARTITION SCHEME PS_FlatDate_Year;
IF EXISTS (SELECT 1 FROM sys.partition_functions WHERE name = 'PF_FlatDate_Year') DROP PARTITION FUNCTION PF_FlatDate_Year;
GO

CREATE PARTITION FUNCTION PF_FlatDate_Year (DATE)
AS RANGE RIGHT FOR VALUES ('2023-01-01', '2024-01-01', '2025-01-01', '2026-01-01');
GO

CREATE PARTITION SCHEME PS_FlatDate_Year
AS PARTITION PF_FlatDate_Year ALL TO ([PRIMARY]);
GO

SELECT *
INTO dbo.FLAT_BOOK_BORROWING_PARTITIONED
FROM dbo.FLAT_BOOK_BORROWING
WHERE 1 = 0;
GO

ALTER TABLE dbo.FLAT_BOOK_BORROWING_PARTITIONED
    ALTER COLUMN BorrowDate DATE NOT NULL;
ALTER TABLE dbo.FLAT_BOOK_BORROWING_PARTITIONED
    ALTER COLUMN BorrowID INT NOT NULL;
GO

ALTER TABLE dbo.FLAT_BOOK_BORROWING_PARTITIONED
    ADD CONSTRAINT PK_FLAT_BB_Part PRIMARY KEY CLUSTERED (BorrowDate, BorrowID)
    ON PS_FlatDate_Year (BorrowDate);
GO

CREATE NONCLUSTERED INDEX IX_FLAT_Part_Genre_Branch
    ON dbo.FLAT_BOOK_BORROWING_PARTITIONED (Id_Branch, Genre)
    INCLUDE (AuthorFullName, UserCardNumber, UserTenureGroup)
    ON PS_FlatDate_Year (BorrowDate);
GO

INSERT INTO dbo.FLAT_BOOK_BORROWING_PARTITIONED
SELECT * FROM dbo.FLAT_BOOK_BORROWING;
GO
