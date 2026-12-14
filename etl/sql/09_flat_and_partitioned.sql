-- 09: Rebuild FLAT_BOOK_BORROWING from FLAT_BOOK_BORROWING_VIEW and sync partitioned tables
SET NOCOUNT ON;
SET XACT_ABORT ON;

BEGIN TRY
    BEGIN TRANSACTION;

    IF OBJECT_ID('dbo.FLAT_BOOK_BORROWING_VIEW', 'V') IS NULL
        THROW 50205, 'Missing dbo.FLAT_BOOK_BORROWING_VIEW (run dw_sql/03_flat_tables_and_views.sql first).', 1;

    IF OBJECT_ID('dbo.FLAT_BOOK_BORROWING', 'U') IS NULL
        THROW 50207, 'Missing dbo.FLAT_BOOK_BORROWING (run dw_sql/03_flat_tables_and_views.sql first).', 1;

    TRUNCATE TABLE dbo.FLAT_BOOK_BORROWING;
    INSERT INTO dbo.FLAT_BOOK_BORROWING (
        BorrowID, BookID, UserCardNumber, Id_Branch,
        ISBN, Title, Genre, PublishingYear, AuthorFullName,
        BranchName, District, SizeCategory, OpeningHoursCategory,
        RegistrationDate, YearOfBirth, Gender, EducationLevel, EmploymentStatus,
        BorrowDate, BorrowYear, BorrowQuarter, BorrowMonthNo, BorrowMonth, BorrowDayOfWeek, BorrowWorkingDay,
        DueDate, ReturnDate, DebtStartDate, NotificationDate, SettlementDate, DebtStatus,
        LoanDurationDays, OverdueDays, FineAmountEUR, OutstandingFineEUR, ResolutionDays,
        AgeAtBorrowing, BorrowingAgeGroupCode, BorrowingAgeGroup,
        MembershipTenureDays, UserTenureGroupCode, UserTenureGroup, IsWeekend
    )
    SELECT
        BorrowID, BookID, UserCardNumber, Id_Branch,
        ISBN, Title, Genre, PublishingYear, AuthorFullName,
        BranchName, District, SizeCategory, OpeningHoursCategory,
        RegistrationDate, YearOfBirth, Gender, EducationLevel, EmploymentStatus,
        BorrowDate, BorrowYear, BorrowQuarter, BorrowMonthNo, BorrowMonth, BorrowDayOfWeek, BorrowWorkingDay,
        DueDate, ReturnDate, DebtStartDate, NotificationDate, SettlementDate, DebtStatus,
        LoanDurationDays, OverdueDays, FineAmountEUR, OutstandingFineEUR, ResolutionDays,
        AgeAtBorrowing, BorrowingAgeGroupCode, BorrowingAgeGroup,
        MembershipTenureDays, UserTenureGroupCode, UserTenureGroup, IsWeekend
    FROM dbo.FLAT_BOOK_BORROWING_VIEW;

    IF OBJECT_ID('dbo.BOOK_BORROWING_PARTITIONED', 'U') IS NOT NULL
    BEGIN
        TRUNCATE TABLE dbo.BOOK_BORROWING_PARTITIONED;
        INSERT INTO dbo.BOOK_BORROWING_PARTITIONED (
            BorrowID, Id_Book, Id_Branch, Id_User,
            Id_BorrowDate, Id_DueDate, Id_ReturnDate,
            LoanDurationDays, OverdueDays
        )
        SELECT
            BorrowID, Id_Book, Id_Branch, Id_User,
            Id_BorrowDate, Id_DueDate, Id_ReturnDate,
            LoanDurationDays, OverdueDays
        FROM dbo.BOOK_BORROWING;
    END;

    IF OBJECT_ID('dbo.DEBT_PARTITIONED', 'U') IS NOT NULL
    BEGIN
        TRUNCATE TABLE dbo.DEBT_PARTITIONED;
        INSERT INTO dbo.DEBT_PARTITIONED (
            BorrowID, Id_User, Id_Branch, Id_Book,
            Id_DueDate, Id_DebtStartDate, Id_ReturnDate, Id_NotificationDate, Id_SettlementDate,
            Id_NotificationTime, Id_SettlementTime, Id_DebtStatus,
            OverdueDays, SettledFineEUR, FineAmountEUR, OutstandingFineEUR, ResolutionDays
        )
        SELECT
            BorrowID, Id_User, Id_Branch, Id_Book,
            Id_DueDate, Id_DebtStartDate, Id_ReturnDate, Id_NotificationDate, Id_SettlementDate,
            Id_NotificationTime, Id_SettlementTime, Id_DebtStatus,
            OverdueDays, SettledFineEUR, FineAmountEUR, OutstandingFineEUR, ResolutionDays
        FROM dbo.DEBT;
    END;

    IF OBJECT_ID('dbo.FLAT_BOOK_BORROWING_PARTITIONED', 'U') IS NOT NULL
    BEGIN
        TRUNCATE TABLE dbo.FLAT_BOOK_BORROWING_PARTITIONED;
        INSERT INTO dbo.FLAT_BOOK_BORROWING_PARTITIONED (
            BorrowID, BookID, UserCardNumber, Id_Branch,
            ISBN, Title, Genre, PublishingYear, AuthorFullName,
            BranchName, District, SizeCategory, OpeningHoursCategory,
            RegistrationDate, YearOfBirth, Gender, EducationLevel, EmploymentStatus,
            BorrowDate, BorrowYear, BorrowQuarter, BorrowMonthNo, BorrowMonth, BorrowDayOfWeek, BorrowWorkingDay,
            DueDate, ReturnDate, DebtStartDate, NotificationDate, SettlementDate, DebtStatus,
            LoanDurationDays, OverdueDays, FineAmountEUR, OutstandingFineEUR, ResolutionDays,
            AgeAtBorrowing, BorrowingAgeGroupCode, BorrowingAgeGroup,
            MembershipTenureDays, UserTenureGroupCode, UserTenureGroup, IsWeekend
        )
        SELECT
            BorrowID, BookID, UserCardNumber, Id_Branch,
            ISBN, Title, Genre, PublishingYear, AuthorFullName,
            BranchName, District, SizeCategory, OpeningHoursCategory,
            RegistrationDate, YearOfBirth, Gender, EducationLevel, EmploymentStatus,
            BorrowDate, BorrowYear, BorrowQuarter, BorrowMonthNo, BorrowMonth, BorrowDayOfWeek, BorrowWorkingDay,
            DueDate, ReturnDate, DebtStartDate, NotificationDate, SettlementDate, DebtStatus,
            LoanDurationDays, OverdueDays, FineAmountEUR, OutstandingFineEUR, ResolutionDays,
            AgeAtBorrowing, BorrowingAgeGroupCode, BorrowingAgeGroup,
            MembershipTenureDays, UserTenureGroupCode, UserTenureGroup, IsWeekend
        FROM dbo.FLAT_BOOK_BORROWING;
    END;

    COMMIT TRANSACTION;
END TRY
BEGIN CATCH
    IF @@TRANCOUNT > 0 ROLLBACK TRANSACTION;
    THROW;
END CATCH;
