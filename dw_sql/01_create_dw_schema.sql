-- ============================================================================
-- Public Library Network Data Warehouse (LibraryDW)
-- 01: Relational Fact Constellation (Galaxy) Schema
-- Target DBMS: Microsoft SQL Server 2022
-- ============================================================================

IF DB_ID('LibraryDW') IS NULL
    CREATE DATABASE LibraryDW;
GO

USE LibraryDW;
GO

-- Drop tables in dependency order if re-running
IF OBJECT_ID('dbo.FLAT_BOOK_BORROWING_PARTITIONED', 'U') IS NOT NULL DROP TABLE dbo.FLAT_BOOK_BORROWING_PARTITIONED;
IF OBJECT_ID('dbo.FLAT_BOOK_BORROWING', 'U') IS NOT NULL DROP TABLE dbo.FLAT_BOOK_BORROWING;
IF OBJECT_ID('dbo.FLAT_BOOK_BORROWING_VIEW', 'V') IS NOT NULL DROP VIEW dbo.FLAT_BOOK_BORROWING_VIEW;
IF OBJECT_ID('dbo.DEBT_PARTITIONED', 'U') IS NOT NULL DROP TABLE dbo.DEBT_PARTITIONED;
IF OBJECT_ID('dbo.BOOK_BORROWING_PARTITIONED', 'U') IS NOT NULL DROP TABLE dbo.BOOK_BORROWING_PARTITIONED;
IF OBJECT_ID('dbo.DEBT', 'U') IS NOT NULL DROP TABLE dbo.DEBT;
IF OBJECT_ID('dbo.BOOK_BORROWING', 'U') IS NOT NULL DROP TABLE dbo.BOOK_BORROWING;
IF OBJECT_ID('dbo.DEBT_STATUS', 'U') IS NOT NULL DROP TABLE dbo.DEBT_STATUS;
IF OBJECT_ID('dbo.TIME', 'U') IS NOT NULL DROP TABLE dbo.TIME;
IF OBJECT_ID('dbo.DATE', 'U') IS NOT NULL DROP TABLE dbo.DATE;
IF OBJECT_ID('dbo.LIBRARY_USER', 'U') IS NOT NULL DROP TABLE dbo.LIBRARY_USER;
IF OBJECT_ID('dbo.LIBRARY_BRANCH', 'U') IS NOT NULL DROP TABLE dbo.LIBRARY_BRANCH;
IF OBJECT_ID('dbo.BOOK', 'U') IS NOT NULL DROP TABLE dbo.BOOK;
GO

-- ============================================================================
-- 1. Dimension Tables
-- ============================================================================

CREATE TABLE dbo.BOOK (
    Id_Book          INT           NOT NULL PRIMARY KEY,
    BookID           INT           NOT NULL,
    ISBN             VARCHAR(20)   NOT NULL,
    Title            VARCHAR(100)  NOT NULL,
    Genre            VARCHAR(30)   NOT NULL,
    PublishingYear   VARCHAR(4)    NOT NULL,
    AuthorFirstName  VARCHAR(30)   NOT NULL,
    AuthorLastName   VARCHAR(40)   NOT NULL,
    AuthorFullName   VARCHAR(75)   NOT NULL
);

CREATE TABLE dbo.LIBRARY_BRANCH (
    Id_Branch             INT           NOT NULL PRIMARY KEY,
    BranchName            VARCHAR(50)   NOT NULL,
    District              VARCHAR(40)   NOT NULL,
    Address               VARCHAR(150)  NOT NULL,
    PostalCode            VARCHAR(15)   NOT NULL,
    SizeCategory          VARCHAR(20)   NOT NULL CHECK (SizeCategory IN ('Small', 'Medium', 'Large')),
    OpeningHoursCategory  VARCHAR(25)   NOT NULL
);

CREATE TABLE dbo.LIBRARY_USER (
    Id_User           INT           NOT NULL PRIMARY KEY,
    UserCardNumber    VARCHAR(15)   NOT NULL,
    RegistrationDate  DATE          NOT NULL,
    YearOfBirth       INT           NULL,
    Gender            VARCHAR(10)   NULL,
    EducationLevel    VARCHAR(30)   NULL,
    EmploymentStatus  VARCHAR(30)   NULL,
    ValidFrom         DATETIME2(0)  NOT NULL,
    ValidTo           DATETIME2(0)  NOT NULL,
    IsCurrent         BIT           NOT NULL
);

CREATE TABLE dbo.DATE (
    Id_Date     INT          NOT NULL PRIMARY KEY, -- YYYYMMDD, or -1/-2/-3 for special members
    FullDate    DATE         NULL,
    Day         INT          NULL,
    MonthNo     INT          NULL,
    Month       VARCHAR(12)  NOT NULL,
    Quarter     INT          NULL,
    Year        INT          NULL,
    DayOfWeek   VARCHAR(20)  NOT NULL,
    WorkingDay  VARCHAR(20)  NOT NULL
);

CREATE TABLE dbo.TIME (
    Id_Time    INT          NOT NULL PRIMARY KEY, -- HHMM, or -1 for Unknown
    Hour       INT          NULL,
    Minute     INT          NULL,
    TimeOfDay  VARCHAR(20)  NOT NULL
);

CREATE TABLE dbo.DEBT_STATUS (
    Id_DebtStatus  INT          NOT NULL PRIMARY KEY,
    DebtStatus     VARCHAR(15)  NOT NULL UNIQUE CHECK (DebtStatus IN ('Unpaid', 'Settled', 'Waived'))
);
GO

-- ============================================================================
-- 2. Fact Tables
-- ============================================================================

CREATE TABLE dbo.BOOK_BORROWING (
    BorrowID          INT            NOT NULL PRIMARY KEY,
    Id_Book           INT            NOT NULL,
    Id_Branch         INT            NOT NULL,
    Id_User           INT            NOT NULL,
    Id_BorrowDate     INT            NOT NULL,
    Id_DueDate        INT            NOT NULL,
    Id_ReturnDate     INT            NOT NULL, -- -1 = Not Yet Returned
    LoanDurationDays  DECIMAL(10,2)  NULL,
    OverdueDays       DECIMAL(10,2)  NULL,
    CONSTRAINT FK_BB_Book       FOREIGN KEY (Id_Book)       REFERENCES dbo.BOOK(Id_Book),
    CONSTRAINT FK_BB_Branch     FOREIGN KEY (Id_Branch)     REFERENCES dbo.LIBRARY_BRANCH(Id_Branch),
    CONSTRAINT FK_BB_User       FOREIGN KEY (Id_User)       REFERENCES dbo.LIBRARY_USER(Id_User),
    CONSTRAINT FK_BB_BorrowDate FOREIGN KEY (Id_BorrowDate) REFERENCES dbo.DATE(Id_Date),
    CONSTRAINT FK_BB_DueDate    FOREIGN KEY (Id_DueDate)    REFERENCES dbo.DATE(Id_Date),
    CONSTRAINT FK_BB_ReturnDate FOREIGN KEY (Id_ReturnDate) REFERENCES dbo.DATE(Id_Date)
);

CREATE TABLE dbo.DEBT (
    BorrowID             INT             NOT NULL PRIMARY KEY,
    Id_User              INT             NOT NULL,
    Id_Branch            INT             NOT NULL,
    Id_Book              INT             NOT NULL,
    Id_DueDate           INT             NOT NULL,
    Id_DebtStartDate     INT             NOT NULL,
    Id_ReturnDate        INT             NOT NULL, -- -1 = Not Yet Returned
    Id_NotificationDate  INT             NOT NULL, -- -3 = Unknown
    Id_SettlementDate    INT             NOT NULL, -- -2 = Not Yet Settled
    Id_NotificationTime  INT             NOT NULL, -- -1 = Unknown
    Id_SettlementTime    INT             NOT NULL, -- -1 = Unknown
    Id_DebtStatus        INT             NOT NULL,
    OverdueDays          DECIMAL(10,2)   NOT NULL,
    SettledFineEUR       DECIMAL(10,2)   NULL,
    FineAmountEUR        DECIMAL(10,2)   NOT NULL,
    OutstandingFineEUR   DECIMAL(10,2)   NOT NULL,
    ResolutionDays       DECIMAL(10,2)   NULL,
    CONSTRAINT FK_Debt_Book       FOREIGN KEY (Id_Book)             REFERENCES dbo.BOOK(Id_Book),
    CONSTRAINT FK_Debt_Branch     FOREIGN KEY (Id_Branch)           REFERENCES dbo.LIBRARY_BRANCH(Id_Branch),
    CONSTRAINT FK_Debt_User       FOREIGN KEY (Id_User)             REFERENCES dbo.LIBRARY_USER(Id_User),
    CONSTRAINT FK_Debt_DueDate    FOREIGN KEY (Id_DueDate)          REFERENCES dbo.DATE(Id_Date),
    CONSTRAINT FK_Debt_StartDate  FOREIGN KEY (Id_DebtStartDate)    REFERENCES dbo.DATE(Id_Date),
    CONSTRAINT FK_Debt_ReturnDate FOREIGN KEY (Id_ReturnDate)       REFERENCES dbo.DATE(Id_Date),
    CONSTRAINT FK_Debt_NotifDate  FOREIGN KEY (Id_NotificationDate) REFERENCES dbo.DATE(Id_Date),
    CONSTRAINT FK_Debt_SettleDate FOREIGN KEY (Id_SettlementDate)   REFERENCES dbo.DATE(Id_Date),
    CONSTRAINT FK_Debt_NotifTime  FOREIGN KEY (Id_NotificationTime) REFERENCES dbo.TIME(Id_Time),
    CONSTRAINT FK_Debt_SettleTime FOREIGN KEY (Id_SettlementTime)   REFERENCES dbo.TIME(Id_Time),
    CONSTRAINT FK_Debt_Status     FOREIGN KEY (Id_DebtStatus)       REFERENCES dbo.DEBT_STATUS(Id_DebtStatus)
);
GO
