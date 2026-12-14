-- 00: Staging tables, audit/reject tables, src schema, and surrogate-key sequences
SET NOCOUNT ON;
SET XACT_ABORT ON;

IF SCHEMA_ID('src') IS NULL
    EXEC('CREATE SCHEMA src');

IF OBJECT_ID('dbo.seq_book', 'SO') IS NULL
    CREATE SEQUENCE dbo.seq_book AS INT START WITH 1 INCREMENT BY 1;

IF OBJECT_ID('dbo.seq_branch', 'SO') IS NULL
    CREATE SEQUENCE dbo.seq_branch AS INT START WITH 1 INCREMENT BY 1;

IF OBJECT_ID('dbo.seq_user', 'SO') IS NULL
    CREATE SEQUENCE dbo.seq_user AS INT START WITH 1 INCREMENT BY 1;

IF OBJECT_ID('dbo.seq_debt_status', 'SO') IS NULL
    CREATE SEQUENCE dbo.seq_debt_status AS INT START WITH 4 INCREMENT BY 1;

DECLARE @max_id INT;

DECLARE @restart_sql NVARCHAR(200);

SELECT @max_id = ISNULL(MAX(Id_Book), 0) FROM dbo.BOOK;
IF @max_id >= CAST((SELECT current_value FROM sys.sequences WHERE name = 'seq_book' AND schema_id = SCHEMA_ID('dbo')) AS INT)
BEGIN
    SET @restart_sql = N'ALTER SEQUENCE dbo.seq_book RESTART WITH ' + CAST(@max_id + 1 AS NVARCHAR(20));
    EXEC sp_executesql @restart_sql;
END;

SELECT @max_id = ISNULL(MAX(Id_Branch), 0) FROM dbo.LIBRARY_BRANCH;
IF @max_id >= CAST((SELECT current_value FROM sys.sequences WHERE name = 'seq_branch' AND schema_id = SCHEMA_ID('dbo')) AS INT)
BEGIN
    SET @restart_sql = N'ALTER SEQUENCE dbo.seq_branch RESTART WITH ' + CAST(@max_id + 1 AS NVARCHAR(20));
    EXEC sp_executesql @restart_sql;
END;

SELECT @max_id = ISNULL(MAX(Id_User), 0) FROM dbo.LIBRARY_USER;
IF @max_id >= CAST((SELECT current_value FROM sys.sequences WHERE name = 'seq_user' AND schema_id = SCHEMA_ID('dbo')) AS INT)
BEGIN
    SET @restart_sql = N'ALTER SEQUENCE dbo.seq_user RESTART WITH ' + CAST(@max_id + 1 AS NVARCHAR(20));
    EXEC sp_executesql @restart_sql;
END;

SELECT @max_id = ISNULL(MAX(Id_DebtStatus), 0) FROM dbo.DEBT_STATUS;
IF @max_id >= CAST((SELECT current_value FROM sys.sequences WHERE name = 'seq_debt_status' AND schema_id = SCHEMA_ID('dbo')) AS INT)
BEGIN
    SET @restart_sql = N'ALTER SEQUENCE dbo.seq_debt_status RESTART WITH ' + CAST(@max_id + 1 AS NVARCHAR(20));
    EXEC sp_executesql @restart_sql;
END;

IF OBJECT_ID('dbo.stg_Branches_Info', 'U') IS NULL
BEGIN
    CREATE TABLE dbo.stg_Branches_Info (
        BranchID            INT            NOT NULL PRIMARY KEY,
        BranchName          VARCHAR(50)    NOT NULL,
        Address             VARCHAR(150)   NOT NULL,
        PostalCode          VARCHAR(15)    NOT NULL,
        UsableArea          DECIMAL(10,2)  NOT NULL,
        WeeklyOpeningHours  DECIMAL(10,2)  NOT NULL
    );
END
ELSE
    TRUNCATE TABLE dbo.stg_Branches_Info;

IF OBJECT_ID('dbo.stg_User_Demographics', 'U') IS NULL
BEGIN
    CREATE TABLE dbo.stg_User_Demographics (
        UserCardNumber    VARCHAR(15)   NOT NULL PRIMARY KEY,
        YearOfBirth       INT           NULL,
        Gender            VARCHAR(10)   NULL,
        EducationLevel    VARCHAR(30)   NULL,
        EmploymentStatus  VARCHAR(30)   NULL
    );
END
ELSE
    TRUNCATE TABLE dbo.stg_User_Demographics;

IF OBJECT_ID('dbo.etl_reject', 'U') IS NULL
BEGIN
    CREATE TABLE dbo.etl_reject (
        RejectID     INT              IDENTITY(1,1) PRIMARY KEY,
        RunID        UNIQUEIDENTIFIER NOT NULL,
        RejectedAt   DATETIME2(0)     NOT NULL DEFAULT SYSUTCDATETIME(),
        EntityName   VARCHAR(50)      NOT NULL,
        BusinessKey  VARCHAR(100)     NOT NULL,
        Reason       VARCHAR(400)     NOT NULL
    );
END;

IF OBJECT_ID('dbo.etl_log', 'U') IS NULL
BEGIN
    CREATE TABLE dbo.etl_log (
        LogID         INT              IDENTITY(1,1) PRIMARY KEY,
        RunID         UNIQUEIDENTIFIER NOT NULL,
        StepName      VARCHAR(80)      NOT NULL,
        StartedAt     DATETIME2(3)     NOT NULL,
        FinishedAt    DATETIME2(3)     NOT NULL,
        RowsAffected  INT              NULL,
        Status        VARCHAR(20)      NOT NULL,
        Message       VARCHAR(500)     NULL
    );
END;
