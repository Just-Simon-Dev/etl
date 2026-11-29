-- 03: Populate DEBT_STATUS dimension idempotently
SET NOCOUNT ON;
SET XACT_ABORT ON;

BEGIN TRY
    BEGIN TRANSACTION;

    IF NOT EXISTS (SELECT 1 FROM dbo.DEBT_STATUS WHERE DebtStatus = 'Unpaid')
        INSERT INTO dbo.DEBT_STATUS (Id_DebtStatus, DebtStatus) VALUES (1, 'Unpaid');

    IF NOT EXISTS (SELECT 1 FROM dbo.DEBT_STATUS WHERE DebtStatus = 'Settled')
        INSERT INTO dbo.DEBT_STATUS (Id_DebtStatus, DebtStatus) VALUES (2, 'Settled');

    IF NOT EXISTS (SELECT 1 FROM dbo.DEBT_STATUS WHERE DebtStatus = 'Waived')
        INSERT INTO dbo.DEBT_STATUS (Id_DebtStatus, DebtStatus) VALUES (3, 'Waived');

    DECLARE @max_ds INT = ISNULL((SELECT MAX(Id_DebtStatus) FROM dbo.DEBT_STATUS), 0);
    IF @max_ds >= CAST((SELECT current_value FROM sys.sequences WHERE name = 'seq_debt_status' AND schema_id = SCHEMA_ID('dbo')) AS INT)
    BEGIN
        DECLARE @restart_sql NVARCHAR(200) = N'ALTER SEQUENCE dbo.seq_debt_status RESTART WITH ' + CAST(@max_ds + 1 AS NVARCHAR(20));
        EXEC sp_executesql @restart_sql;
    END;

    INSERT INTO dbo.DEBT_STATUS (Id_DebtStatus, DebtStatus)
    SELECT
        NEXT VALUE FOR dbo.seq_debt_status,
        s.DebtStatus
    FROM (
        SELECT DISTINCT LTRIM(RTRIM(DebtStatus)) AS DebtStatus
        FROM src.DebtRecord
        WHERE DebtStatus IS NOT NULL
    ) s
    WHERE NOT EXISTS (
        SELECT 1 FROM dbo.DEBT_STATUS d WHERE d.DebtStatus = s.DebtStatus
    );

    COMMIT TRANSACTION;
END TRY
BEGIN CATCH
    IF @@TRANCOUNT > 0 ROLLBACK TRANSACTION;
    THROW;
END CATCH;
