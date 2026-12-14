-- 01: Generate/extend calendar DATE dimension and special members (-1, -2, -3)
SET NOCOUNT ON;
SET XACT_ABORT ON;
SET LANGUAGE us_english;
SET DATEFIRST 7;

BEGIN TRY
    BEGIN TRANSACTION;

    IF NOT EXISTS (SELECT 1 FROM dbo.DATE WHERE Id_Date = -1)
        INSERT INTO dbo.DATE (Id_Date, FullDate, Day, MonthNo, Month, Quarter, Year, DayOfWeek, WorkingDay)
        VALUES (-1, NULL, NULL, NULL, 'N/A', NULL, NULL, 'N/A', 'Not Yet Returned');

    IF NOT EXISTS (SELECT 1 FROM dbo.DATE WHERE Id_Date = -2)
        INSERT INTO dbo.DATE (Id_Date, FullDate, Day, MonthNo, Month, Quarter, Year, DayOfWeek, WorkingDay)
        VALUES (-2, NULL, NULL, NULL, 'N/A', NULL, NULL, 'N/A', 'Not Yet Settled');

    IF NOT EXISTS (SELECT 1 FROM dbo.DATE WHERE Id_Date = -3)
        INSERT INTO dbo.DATE (Id_Date, FullDate, Day, MonthNo, Month, Quarter, Year, DayOfWeek, WorkingDay)
        VALUES (-3, NULL, NULL, NULL, 'N/A', NULL, NULL, 'N/A', 'Unknown');

    DECLARE @EtlDate DATE = CAST(CONVERT(NVARCHAR(50), SESSION_CONTEXT(N'ETL_DATE')) AS DATE);
    DECLARE @MinDate DATE;
    DECLARE @MaxDate DATE;

    ;WITH SourceDates AS (
        SELECT CAST(RegistrationDate AS DATE) AS dt FROM src.UserAccount
        UNION ALL
        SELECT CAST(BorrowDate AS DATE) FROM src.Borrowing
        UNION ALL
        SELECT CAST(ExpectedReturnDate AS DATE) FROM src.Borrowing
        UNION ALL
        SELECT CAST(ActualReturnDate AS DATE) FROM src.Borrowing WHERE ActualReturnDate IS NOT NULL
        UNION ALL
        SELECT DATEADD(DAY, 1, CAST(ExpectedReturnDate AS DATE)) FROM src.Borrowing
        UNION ALL
        SELECT CAST(NotificationSendDate AS DATE) FROM src.DebtRecord WHERE NotificationSendDate IS NOT NULL
        UNION ALL
        SELECT CAST(SettlementDate AS DATE) FROM src.DebtRecord WHERE SettlementDate IS NOT NULL
        UNION ALL
        SELECT @EtlDate
    )
    SELECT
        @MinDate = DATEFROMPARTS(YEAR(ISNULL(MIN(dt), '2022-01-01')), 1, 1),
        @MaxDate = DATEFROMPARTS(YEAR(DATEADD(YEAR, 2, ISNULL(MAX(dt), @EtlDate))), 12, 31)
    FROM SourceDates;

    ;WITH CalendarCTE AS (
        SELECT @MinDate AS dt
        UNION ALL
        SELECT DATEADD(DAY, 1, dt)
        FROM CalendarCTE
        WHERE dt < @MaxDate
    )
    INSERT INTO dbo.DATE (Id_Date, FullDate, Day, MonthNo, Month, Quarter, Year, DayOfWeek, WorkingDay)
    SELECT
        CONVERT(INT, CONVERT(CHAR(8), c.dt, 112)) AS Id_Date,
        c.dt                                      AS FullDate,
        DAY(c.dt)                                 AS Day,
        MONTH(c.dt)                               AS MonthNo,
        DATENAME(MONTH, c.dt)                     AS Month,
        DATEPART(QUARTER, c.dt)                   AS Quarter,
        YEAR(c.dt)                                AS Year,
        DATENAME(WEEKDAY, c.dt)                   AS DayOfWeek,
        CASE
            WHEN DATENAME(WEEKDAY, c.dt) IN ('Saturday', 'Sunday') THEN 'Weekend'
            ELSE 'Weekday'
        END                                       AS WorkingDay
    FROM CalendarCTE c
    WHERE NOT EXISTS (
        SELECT 1
        FROM dbo.DATE d
        WHERE d.Id_Date = CONVERT(INT, CONVERT(CHAR(8), c.dt, 112))
    )
    OPTION (MAXRECURSION 0);

    COMMIT TRANSACTION;
END TRY
BEGIN CATCH
    IF @@TRANCOUNT > 0 ROLLBACK TRANSACTION;
    THROW;
END CATCH;
