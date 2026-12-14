-- 08: Validate & load DEBT accumulating snapshot fact (insert new debts + update lifecycle milestones)
SET NOCOUNT ON;
SET XACT_ABORT ON;

DECLARE @RunId UNIQUEIDENTIFIER = CAST(CONVERT(NVARCHAR(50), SESSION_CONTEXT(N'RUN_ID')) AS UNIQUEIDENTIFIER);
DECLARE @MaxRejects INT = CAST(CONVERT(NVARCHAR(50), SESSION_CONTEXT(N'MAX_REJECTS')) AS INT);
DECLARE @EtlDate DATE = CAST(CONVERT(NVARCHAR(50), SESSION_CONTEXT(N'ETL_DATE')) AS DATE);

DROP TABLE IF EXISTS #InvalidDebts;
DROP TABLE IF EXISTS #ResolvedDebts;

-- 1. Validate source DebtRecord rows and record rejects before the fact transaction
SELECT
    dr.IDDebt,
    dr.FKBorrow,
    CASE
        WHEN b.IDBorrow IS NULL
            THEN 'Orphan DebtRecord: missing Borrowing for FKBorrow=' + CAST(dr.FKBorrow AS VARCHAR(20))
        WHEN LTRIM(RTRIM(dr.DebtStatus)) = 'Settled' AND dr.FineAmount IS NULL
            THEN 'Settled DebtRecord has NULL FineAmount'
        WHEN ds.Id_DebtStatus IS NULL
            THEN 'Unknown DebtStatus=' + ISNULL(dr.DebtStatus, 'NULL')
        WHEN bk.Id_Book IS NULL OR br.Id_Branch IS NULL OR usr.Id_User IS NULL
            THEN 'Missing dimension key for DebtRecord FKBorrow=' + CAST(dr.FKBorrow AS VARCHAR(20))
        ELSE NULL
    END AS RejectReason
INTO #InvalidDebts
FROM src.DebtRecord dr
LEFT JOIN src.Borrowing b ON b.IDBorrow = dr.FKBorrow
LEFT JOIN dbo.DEBT_STATUS ds ON ds.DebtStatus = LTRIM(RTRIM(dr.DebtStatus))
LEFT JOIN dbo.BOOK bk ON bk.BookID = b.FKBook
LEFT JOIN src.LibraryBranch slb ON slb.IDBranch = b.FKBranch
LEFT JOIN dbo.LIBRARY_BRANCH br ON br.BranchName = LTRIM(RTRIM(slb.BranchName))
OUTER APPLY (
    SELECT TOP 1 u.Id_User
    FROM dbo.LIBRARY_USER u
    WHERE u.UserCardNumber = UPPER(LTRIM(RTRIM(b.FKUserCard)))
      AND CAST(DATEADD(DAY, 1, b.ExpectedReturnDate) AS DATETIME2(0)) >= u.ValidFrom
      AND CAST(DATEADD(DAY, 1, b.ExpectedReturnDate) AS DATETIME2(0)) <  u.ValidTo
    ORDER BY u.ValidFrom DESC
) usr
WHERE b.IDBorrow IS NULL
   OR (LTRIM(RTRIM(dr.DebtStatus)) = 'Settled' AND dr.FineAmount IS NULL)
   OR ds.Id_DebtStatus IS NULL
   OR bk.Id_Book IS NULL
   OR br.Id_Branch IS NULL
   OR usr.Id_User IS NULL;

INSERT INTO dbo.etl_reject (RunID, EntityName, BusinessKey, Reason)
SELECT
    @RunId,
    'DebtRecord',
    CAST(IDDebt AS VARCHAR(100)),
    RejectReason
FROM #InvalidDebts;

DECLARE @RejectCount INT = (SELECT COUNT(*) FROM dbo.etl_reject WHERE RunID = @RunId);
IF @RejectCount > @MaxRejects
BEGIN
    DROP TABLE IF EXISTS #InvalidDebts;
    THROW 50203, 'Source validation failed: rejected rows in etl_reject exceeded --max-rejects threshold.', 1;
END;

BEGIN TRY
    BEGIN TRANSACTION;

    ;WITH BaseDebt AS (
        SELECT
            b.IDBorrow                                                            AS BorrowID,
            usr.Id_User                                                           AS Id_User,
            br.Id_Branch                                                          AS Id_Branch,
            bk.Id_Book                                                            AS Id_Book,
            CONVERT(INT, CONVERT(CHAR(8), b.ExpectedReturnDate, 112))             AS Id_DueDate,
            CONVERT(INT, CONVERT(CHAR(8), DATEADD(DAY, 1, b.ExpectedReturnDate), 112)) AS Id_DebtStartDate,
            CASE
                WHEN b.ActualReturnDate IS NULL THEN -1
                ELSE CONVERT(INT, CONVERT(CHAR(8), b.ActualReturnDate, 112))
            END                                                                   AS Id_ReturnDate,
            CASE
                WHEN dr.NotificationSendDate IS NULL THEN -3
                ELSE CONVERT(INT, CONVERT(CHAR(8), CAST(dr.NotificationSendDate AS DATE), 112))
            END                                                                   AS Id_NotificationDate,
            CASE
                WHEN dr.SettlementDate IS NULL THEN -2
                ELSE CONVERT(INT, CONVERT(CHAR(8), CAST(dr.SettlementDate AS DATE), 112))
            END                                                                   AS Id_SettlementDate,
            CASE
                WHEN dr.NotificationSendDate IS NULL THEN -1
                ELSE DATEPART(HOUR, dr.NotificationSendDate) * 100 + DATEPART(MINUTE, dr.NotificationSendDate)
            END                                                                   AS Id_NotificationTime,
            CASE
                WHEN dr.SettlementDate IS NULL THEN -1
                ELSE DATEPART(HOUR, dr.SettlementDate) * 100 + DATEPART(MINUTE, dr.SettlementDate)
            END                                                                   AS Id_SettlementTime,
            ds.Id_DebtStatus                                                      AS Id_DebtStatus,
            LTRIM(RTRIM(dr.DebtStatus))                                           AS DebtStatusName,
            dr.FineAmount                                                         AS SourceFineAmount,
            CAST(
                CASE
                    WHEN DATEDIFF(DAY, b.ExpectedReturnDate, COALESCE(b.ActualReturnDate, @EtlDate)) < 0 THEN 0
                    ELSE DATEDIFF(DAY, b.ExpectedReturnDate, COALESCE(b.ActualReturnDate, @EtlDate))
                END
            AS DECIMAL(10,2))                                                     AS OverdueDays,
            CASE
                WHEN dr.NotificationSendDate IS NOT NULL AND dr.SettlementDate IS NOT NULL
                    THEN CAST(DATEDIFF(DAY, CAST(dr.NotificationSendDate AS DATE), CAST(dr.SettlementDate AS DATE)) AS DECIMAL(10,2))
                ELSE NULL
            END                                                                   AS ResolutionDays
        FROM src.DebtRecord dr
        JOIN src.Borrowing b ON b.IDBorrow = dr.FKBorrow
        JOIN dbo.DEBT_STATUS ds ON ds.DebtStatus = LTRIM(RTRIM(dr.DebtStatus))
        JOIN dbo.BOOK bk ON bk.BookID = b.FKBook
        JOIN src.LibraryBranch slb ON slb.IDBranch = b.FKBranch
        JOIN dbo.LIBRARY_BRANCH br ON br.BranchName = LTRIM(RTRIM(slb.BranchName))
        CROSS APPLY (
            SELECT TOP 1 u.Id_User
            FROM dbo.LIBRARY_USER u
            WHERE u.UserCardNumber = UPPER(LTRIM(RTRIM(b.FKUserCard)))
              AND CAST(DATEADD(DAY, 1, b.ExpectedReturnDate) AS DATETIME2(0)) >= u.ValidFrom
              AND CAST(DATEADD(DAY, 1, b.ExpectedReturnDate) AS DATETIME2(0)) <  u.ValidTo
            ORDER BY u.ValidFrom DESC
        ) usr
        WHERE NOT EXISTS (
            SELECT 1 FROM #InvalidDebts inv WHERE inv.IDDebt = dr.IDDebt
        )
          AND NOT EXISTS (
            SELECT 1
            FROM dbo.etl_reject rej
            WHERE rej.RunID = @RunId
              AND rej.EntityName = 'Borrowing'
              AND rej.BusinessKey = CAST(dr.FKBorrow AS VARCHAR(100))
        )
    )
    SELECT
        BorrowID,
        Id_User,
        Id_Branch,
        Id_Book,
        Id_DueDate,
        Id_DebtStartDate,
        Id_ReturnDate,
        Id_NotificationDate,
        Id_SettlementDate,
        Id_NotificationTime,
        Id_SettlementTime,
        Id_DebtStatus,
        OverdueDays,
        CASE
            WHEN DebtStatusName = 'Settled' THEN CAST(SourceFineAmount AS DECIMAL(10,2))
            WHEN DebtStatusName = 'Waived'  THEN CAST(COALESCE(SourceFineAmount, 0.00) AS DECIMAL(10,2))
            ELSE NULL
        END AS SettledFineEUR,
        CASE
            WHEN DebtStatusName = 'Settled' THEN CAST(SourceFineAmount AS DECIMAL(10,2))
            WHEN DebtStatusName = 'Waived'  THEN CAST(0.00 AS DECIMAL(10,2))
            ELSE CAST(ROUND(OverdueDays * 0.30, 2) AS DECIMAL(10,2))
        END AS FineAmountEUR,
        CASE
            WHEN DebtStatusName = 'Unpaid'  THEN CAST(ROUND(OverdueDays * 0.30, 2) AS DECIMAL(10,2))
            ELSE CAST(0.00 AS DECIMAL(10,2))
        END AS OutstandingFineEUR,
        ResolutionDays
    INTO #ResolvedDebts
    FROM BaseDebt;

    -- Verify DATE and TIME coverage before modifying DEBT
    IF EXISTS (
        SELECT 1
        FROM #ResolvedDebts r
        LEFT JOIN dbo.DATE d1 ON r.Id_DueDate          = d1.Id_Date
        LEFT JOIN dbo.DATE d2 ON r.Id_DebtStartDate    = d2.Id_Date
        LEFT JOIN dbo.DATE d3 ON r.Id_ReturnDate       = d3.Id_Date
        LEFT JOIN dbo.DATE d4 ON r.Id_NotificationDate = d4.Id_Date
        LEFT JOIN dbo.DATE d5 ON r.Id_SettlementDate   = d5.Id_Date
        LEFT JOIN dbo.TIME t1 ON r.Id_NotificationTime = t1.Id_Time
        LEFT JOIN dbo.TIME t2 ON r.Id_SettlementTime   = t2.Id_Time
        WHERE d1.Id_Date IS NULL OR d2.Id_Date IS NULL OR d3.Id_Date IS NULL
           OR d4.Id_Date IS NULL OR d5.Id_Date IS NULL
           OR t1.Id_Time IS NULL OR t2.Id_Time IS NULL
    )
        THROW 50204, 'Unresolved DATE or TIME surrogate key in DEBT load.', 1;

    -- Update existing debt rows when milestones or accrued unpaid fines changed
    UPDATE tgt
    SET
        tgt.Id_ReturnDate       = r.Id_ReturnDate,
        tgt.Id_NotificationDate = r.Id_NotificationDate,
        tgt.Id_SettlementDate   = r.Id_SettlementDate,
        tgt.Id_NotificationTime = r.Id_NotificationTime,
        tgt.Id_SettlementTime   = r.Id_SettlementTime,
        tgt.Id_DebtStatus       = r.Id_DebtStatus,
        tgt.OverdueDays         = r.OverdueDays,
        tgt.SettledFineEUR      = r.SettledFineEUR,
        tgt.FineAmountEUR       = r.FineAmountEUR,
        tgt.OutstandingFineEUR  = r.OutstandingFineEUR,
        tgt.ResolutionDays      = r.ResolutionDays
    FROM dbo.DEBT tgt
    JOIN #ResolvedDebts r ON tgt.BorrowID = r.BorrowID
    WHERE tgt.Id_ReturnDate       <> r.Id_ReturnDate
       OR tgt.Id_NotificationDate <> r.Id_NotificationDate
       OR tgt.Id_SettlementDate   <> r.Id_SettlementDate
       OR tgt.Id_NotificationTime <> r.Id_NotificationTime
       OR tgt.Id_SettlementTime   <> r.Id_SettlementTime
       OR tgt.Id_DebtStatus       <> r.Id_DebtStatus
       OR tgt.OverdueDays         <> r.OverdueDays
       OR ISNULL(tgt.SettledFineEUR, -999999) <> ISNULL(r.SettledFineEUR, -999999)
       OR tgt.FineAmountEUR       <> r.FineAmountEUR
       OR tgt.OutstandingFineEUR  <> r.OutstandingFineEUR
       OR ISNULL(tgt.ResolutionDays, -999999) <> ISNULL(r.ResolutionDays, -999999);

    -- Insert new debt rows
    INSERT INTO dbo.DEBT (
        BorrowID, Id_User, Id_Branch, Id_Book,
        Id_DueDate, Id_DebtStartDate, Id_ReturnDate, Id_NotificationDate, Id_SettlementDate,
        Id_NotificationTime, Id_SettlementTime, Id_DebtStatus,
        OverdueDays, SettledFineEUR, FineAmountEUR, OutstandingFineEUR, ResolutionDays
    )
    SELECT
        r.BorrowID, r.Id_User, r.Id_Branch, r.Id_Book,
        r.Id_DueDate, r.Id_DebtStartDate, r.Id_ReturnDate, r.Id_NotificationDate, r.Id_SettlementDate,
        r.Id_NotificationTime, r.Id_SettlementTime, r.Id_DebtStatus,
        r.OverdueDays, r.SettledFineEUR, r.FineAmountEUR, r.OutstandingFineEUR, r.ResolutionDays
    FROM #ResolvedDebts r
    WHERE NOT EXISTS (
        SELECT 1 FROM dbo.DEBT t WHERE t.BorrowID = r.BorrowID
    );

    COMMIT TRANSACTION;
END TRY
BEGIN CATCH
    IF @@TRANCOUNT > 0 ROLLBACK TRANSACTION;
    THROW;
END CATCH;

DROP TABLE IF EXISTS #ResolvedDebts;
DROP TABLE IF EXISTS #InvalidDebts;
