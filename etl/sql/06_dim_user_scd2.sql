-- 06: Load LIBRARY_USER dimension (SCD Type 2 on demographic attributes)
SET NOCOUNT ON;
SET XACT_ABORT ON;

DECLARE @ScdDate DATETIME2(0) = CAST(CONVERT(NVARCHAR(50), SESSION_CONTEXT(N'SCD_DATE')) AS DATETIME2(0));
DECLARE @OpenEnd DATETIME2(0) = CAST('9999-12-31' AS DATETIME2(0));

DROP TABLE IF EXISTS #UserSource;
DROP TABLE IF EXISTS #ChangedUsers;

BEGIN TRY
    BEGIN TRANSACTION;

    SELECT
        UPPER(LTRIM(RTRIM(ua.UserCardNumber))) AS UserCardNumber,
        CAST(ua.RegistrationDate AS DATE)      AS RegistrationDate,
        stg.YearOfBirth                        AS YearOfBirth,
        stg.Gender                             AS Gender,
        stg.EducationLevel                     AS EducationLevel,
        stg.EmploymentStatus                   AS EmploymentStatus
    INTO #UserSource
    FROM src.UserAccount ua
    LEFT JOIN dbo.stg_User_Demographics stg
        ON UPPER(LTRIM(RTRIM(ua.UserCardNumber))) = stg.UserCardNumber;

    -- 1. Insert brand-new users (ValidFrom = RegistrationDate, ValidTo = 9999-12-31, IsCurrent = 1)
    INSERT INTO dbo.LIBRARY_USER (
        Id_User, UserCardNumber, RegistrationDate,
        YearOfBirth, Gender, EducationLevel, EmploymentStatus,
        ValidFrom, ValidTo, IsCurrent
    )
    SELECT
        NEXT VALUE FOR dbo.seq_user,
        s.UserCardNumber,
        s.RegistrationDate,
        s.YearOfBirth,
        s.Gender,
        s.EducationLevel,
        s.EmploymentStatus,
        CAST(s.RegistrationDate AS DATETIME2(0)),
        @OpenEnd,
        1
    FROM #UserSource s
    WHERE NOT EXISTS (
        SELECT 1 FROM dbo.LIBRARY_USER u WHERE u.UserCardNumber = s.UserCardNumber
    );

    -- 2. Identify existing current users whose demographic attributes changed
    SELECT
        cur.Id_User          AS OldIdUser,
        cur.ValidFrom        AS OldValidFrom,
        s.UserCardNumber     AS UserCardNumber,
        s.RegistrationDate   AS RegistrationDate,
        s.YearOfBirth        AS YearOfBirth,
        s.Gender             AS Gender,
        s.EducationLevel     AS EducationLevel,
        s.EmploymentStatus   AS EmploymentStatus
    INTO #ChangedUsers
    FROM #UserSource s
    JOIN dbo.LIBRARY_USER cur
        ON cur.UserCardNumber = s.UserCardNumber
       AND cur.IsCurrent = 1
    WHERE cur.YearOfBirth      IS DISTINCT FROM s.YearOfBirth
       OR cur.Gender           IS DISTINCT FROM s.Gender
       OR cur.EducationLevel   IS DISTINCT FROM s.EducationLevel
       OR cur.EmploymentStatus IS DISTINCT FROM s.EmploymentStatus;

    -- 2a. If SCD effective date is strictly after OldValidFrom, close old version and open new version
    UPDATE cur
    SET
        cur.ValidTo   = @ScdDate,
        cur.IsCurrent = 0
    FROM dbo.LIBRARY_USER cur
    JOIN #ChangedUsers ch ON cur.Id_User = ch.OldIdUser
    WHERE @ScdDate > ch.OldValidFrom;

    INSERT INTO dbo.LIBRARY_USER (
        Id_User, UserCardNumber, RegistrationDate,
        YearOfBirth, Gender, EducationLevel, EmploymentStatus,
        ValidFrom, ValidTo, IsCurrent
    )
    SELECT
        NEXT VALUE FOR dbo.seq_user,
        ch.UserCardNumber,
        ch.RegistrationDate,
        ch.YearOfBirth,
        ch.Gender,
        ch.EducationLevel,
        ch.EmploymentStatus,
        @ScdDate,
        @OpenEnd,
        1
    FROM #ChangedUsers ch
    WHERE @ScdDate > ch.OldValidFrom
      AND NOT EXISTS (
          SELECT 1
          FROM dbo.LIBRARY_USER u
          WHERE u.UserCardNumber = ch.UserCardNumber
            AND u.ValidFrom = @ScdDate
      );

    -- 2b. Chronological guard: never overwrite historical SCD2 attributes in place
    IF EXISTS (SELECT 1 FROM #ChangedUsers ch WHERE @ScdDate <= ch.OldValidFrom)
        THROW 50206, 'SCD2 effective date must be strictly after current ValidFrom.', 1;

    COMMIT TRANSACTION;
END TRY
BEGIN CATCH
    IF @@TRANCOUNT > 0 ROLLBACK TRANSACTION;
    THROW;
END CATCH;

DROP TABLE IF EXISTS #ChangedUsers;
DROP TABLE IF EXISTS #UserSource;
