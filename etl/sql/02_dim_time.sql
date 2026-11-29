-- 02: Generate clock TIME dimension (00:00..23:59 + special Unknown member -1)
SET NOCOUNT ON;
SET XACT_ABORT ON;

BEGIN TRY
    BEGIN TRANSACTION;

    IF NOT EXISTS (SELECT 1 FROM dbo.TIME WHERE Id_Time = -1)
        INSERT INTO dbo.TIME (Id_Time, Hour, Minute, TimeOfDay)
        VALUES (-1, NULL, NULL, 'Unknown');

    ;WITH MinutesCTE AS (
        SELECT 0 AS m
        UNION ALL
        SELECT m + 1
        FROM MinutesCTE
        WHERE m < 1439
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
        END                       AS TimeOfDay
    FROM MinutesCTE
    WHERE NOT EXISTS (
        SELECT 1
        FROM dbo.TIME t
        WHERE t.Id_Time = (m / 60) * 100 + (m % 60)
    )
    OPTION (MAXRECURSION 0);

    COMMIT TRANSACTION;
END TRY
BEGIN CATCH
    IF @@TRANCOUNT > 0 ROLLBACK TRANSACTION;
    THROW;
END CATCH;
