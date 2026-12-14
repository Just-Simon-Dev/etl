-- 07: Validate & load BOOK_BORROWING fact (insert new borrowings + update returned borrowings)
SET NOCOUNT ON;
SET XACT_ABORT ON;

DECLARE @RunId UNIQUEIDENTIFIER = CAST(CONVERT(NVARCHAR(50), SESSION_CONTEXT(N'RUN_ID')) AS UNIQUEIDENTIFIER);
DECLARE @MaxRejects INT = CAST(CONVERT(NVARCHAR(50), SESSION_CONTEXT(N'MAX_REJECTS')) AS INT);

DROP TABLE IF EXISTS #InvalidBorrowings;
DROP TABLE IF EXISTS #ResolvedBorrowings;

-- 1. Identify invalid source borrowings and persist rejects before the fact transaction
SELECT
    b.IDBorrow,
    CASE
        WHEN b.ActualReturnDate IS NOT NULL AND b.ActualReturnDate < b.BorrowDate
            THEN 'ActualReturnDate is earlier than BorrowDate'
        WHEN b.ExpectedReturnDate < b.BorrowDate
            THEN 'ExpectedReturnDate is earlier than BorrowDate'
        WHEN bk.Id_Book IS NULL
            THEN 'Missing BOOK dimension member for FKBook=' + CAST(b.FKBook AS VARCHAR(20))
        WHEN br.Id_Branch IS NULL
            THEN 'Missing LIBRARY_BRANCH dimension member for FKBranch=' + CAST(b.FKBranch AS VARCHAR(20))
        WHEN usr.Id_User IS NULL
            THEN 'Missing point-in-time LIBRARY_USER version for card=' + UPPER(LTRIM(RTRIM(b.FKUserCard)))
        ELSE NULL
    END AS RejectReason
INTO #InvalidBorrowings
FROM src.Borrowing b
LEFT JOIN dbo.BOOK bk ON bk.BookID = b.FKBook
LEFT JOIN src.LibraryBranch slb ON slb.IDBranch = b.FKBranch
LEFT JOIN dbo.LIBRARY_BRANCH br ON br.BranchName = LTRIM(RTRIM(slb.BranchName))
OUTER APPLY (
    SELECT TOP 1 u.Id_User
    FROM dbo.LIBRARY_USER u
    WHERE u.UserCardNumber = UPPER(LTRIM(RTRIM(b.FKUserCard)))
      AND CAST(b.BorrowDate AS DATETIME2(0)) >= u.ValidFrom
      AND CAST(b.BorrowDate AS DATETIME2(0)) <  u.ValidTo
    ORDER BY u.ValidFrom DESC
) usr
WHERE (b.ActualReturnDate IS NOT NULL AND b.ActualReturnDate < b.BorrowDate)
   OR (b.ExpectedReturnDate < b.BorrowDate)
   OR bk.Id_Book IS NULL
   OR br.Id_Branch IS NULL
   OR usr.Id_User IS NULL;

INSERT INTO dbo.etl_reject (RunID, EntityName, BusinessKey, Reason)
SELECT
    @RunId,
    'Borrowing',
    CAST(IDBorrow AS VARCHAR(100)),
    RejectReason
FROM #InvalidBorrowings;

DECLARE @RejectCount INT = (SELECT COUNT(*) FROM dbo.etl_reject WHERE RunID = @RunId);
IF @RejectCount > @MaxRejects
BEGIN
    DROP TABLE IF EXISTS #InvalidBorrowings;
    THROW 50201, 'Source validation failed: rejected rows in etl_reject exceeded --max-rejects threshold.', 1;
END;

BEGIN TRY
    BEGIN TRANSACTION;

    SELECT
        b.IDBorrow AS BorrowID,
        bk.Id_Book,
        br.Id_Branch,
        usr.Id_User,
        CONVERT(INT, CONVERT(CHAR(8), b.BorrowDate, 112))         AS Id_BorrowDate,
        CONVERT(INT, CONVERT(CHAR(8), b.ExpectedReturnDate, 112)) AS Id_DueDate,
        CASE
            WHEN b.ActualReturnDate IS NULL THEN -1
            ELSE CONVERT(INT, CONVERT(CHAR(8), b.ActualReturnDate, 112))
        END                                                       AS Id_ReturnDate,
        CASE
            WHEN b.ActualReturnDate IS NULL THEN NULL
            ELSE CAST(DATEDIFF(DAY, b.BorrowDate, b.ActualReturnDate) AS DECIMAL(10,2))
        END                                                       AS LoanDurationDays,
        CASE
            WHEN b.ActualReturnDate IS NULL THEN NULL
            WHEN b.ActualReturnDate > b.ExpectedReturnDate
                THEN CAST(DATEDIFF(DAY, b.ExpectedReturnDate, b.ActualReturnDate) AS DECIMAL(10,2))
            ELSE CAST(0 AS DECIMAL(10,2))
        END                                                       AS OverdueDays
    INTO #ResolvedBorrowings
    FROM src.Borrowing b
    JOIN dbo.BOOK bk ON bk.BookID = b.FKBook
    JOIN src.LibraryBranch slb ON slb.IDBranch = b.FKBranch
    JOIN dbo.LIBRARY_BRANCH br ON br.BranchName = LTRIM(RTRIM(slb.BranchName))
    CROSS APPLY (
        SELECT TOP 1 u.Id_User
        FROM dbo.LIBRARY_USER u
        WHERE u.UserCardNumber = UPPER(LTRIM(RTRIM(b.FKUserCard)))
          AND CAST(b.BorrowDate AS DATETIME2(0)) >= u.ValidFrom
          AND CAST(b.BorrowDate AS DATETIME2(0)) <  u.ValidTo
        ORDER BY u.ValidFrom DESC
    ) usr
    WHERE NOT EXISTS (
        SELECT 1 FROM #InvalidBorrowings inv WHERE inv.IDBorrow = b.IDBorrow
    );

    -- Verify date dimension coverage for all resolved date keys
    IF EXISTS (
        SELECT 1
        FROM #ResolvedBorrowings r
        LEFT JOIN dbo.DATE d1 ON r.Id_BorrowDate = d1.Id_Date
        LEFT JOIN dbo.DATE d2 ON r.Id_DueDate    = d2.Id_Date
        LEFT JOIN dbo.DATE d3 ON r.Id_ReturnDate = d3.Id_Date
        WHERE d1.Id_Date IS NULL OR d2.Id_Date IS NULL OR d3.Id_Date IS NULL
    )
        THROW 50202, 'Unresolved DATE surrogate key in BOOK_BORROWING load.', 1;

    -- Update previously open borrowings that have since been returned
    UPDATE tgt
    SET
        tgt.Id_ReturnDate    = r.Id_ReturnDate,
        tgt.LoanDurationDays = r.LoanDurationDays,
        tgt.OverdueDays      = r.OverdueDays
    FROM dbo.BOOK_BORROWING tgt
    JOIN #ResolvedBorrowings r ON tgt.BorrowID = r.BorrowID
    WHERE tgt.Id_ReturnDate <> r.Id_ReturnDate
       OR ISNULL(tgt.LoanDurationDays, -999999) <> ISNULL(r.LoanDurationDays, -999999)
       OR ISNULL(tgt.OverdueDays, -999999)      <> ISNULL(r.OverdueDays, -999999);

    -- Insert new borrowings
    INSERT INTO dbo.BOOK_BORROWING (
        BorrowID, Id_Book, Id_Branch, Id_User,
        Id_BorrowDate, Id_DueDate, Id_ReturnDate,
        LoanDurationDays, OverdueDays
    )
    SELECT
        r.BorrowID, r.Id_Book, r.Id_Branch, r.Id_User,
        r.Id_BorrowDate, r.Id_DueDate, r.Id_ReturnDate,
        r.LoanDurationDays, r.OverdueDays
    FROM #ResolvedBorrowings r
    WHERE NOT EXISTS (
        SELECT 1 FROM dbo.BOOK_BORROWING t WHERE t.BorrowID = r.BorrowID
    );

    COMMIT TRANSACTION;
END TRY
BEGIN CATCH
    IF @@TRANCOUNT > 0 ROLLBACK TRANSACTION;
    THROW;
END CATCH;

DROP TABLE IF EXISTS #ResolvedBorrowings;
DROP TABLE IF EXISTS #InvalidBorrowings;
