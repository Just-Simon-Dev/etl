-- 05: Load LIBRARY_BRANCH dimension (LibSys + stg_Branches_Info, SCD Type 1 overwrite)
SET NOCOUNT ON;
SET XACT_ABORT ON;

BEGIN TRY
    BEGIN TRANSACTION;

    ;WITH BranchSource AS (
        SELECT
            lb.IDBranch                                       AS BranchID,
            LTRIM(RTRIM(lb.BranchName))                       AS BranchName,
            LTRIM(RTRIM(lb.District))                         AS District,
            LTRIM(RTRIM(stg.Address))                         AS Address,
            LTRIM(RTRIM(stg.PostalCode))                      AS PostalCode,
            CASE
                WHEN stg.UsableArea < 150 THEN 'Small'
                WHEN stg.UsableArea < 300 THEN 'Medium'
                ELSE 'Large'
            END                                               AS SizeCategory,
            CASE
                WHEN stg.WeeklyOpeningHours >= 40 THEN 'Workingday (8-20)'
                ELSE 'Weekend (9-14)'
            END                                               AS OpeningHoursCategory
        FROM src.LibraryBranch lb
        JOIN dbo.stg_Branches_Info stg ON lb.IDBranch = stg.BranchID
    )
    UPDATE tgt
    SET
        tgt.District             = s.District,
        tgt.Address              = s.Address,
        tgt.PostalCode           = s.PostalCode,
        tgt.SizeCategory         = s.SizeCategory,
        tgt.OpeningHoursCategory = s.OpeningHoursCategory
    FROM dbo.LIBRARY_BRANCH tgt
    JOIN BranchSource s ON tgt.BranchName = s.BranchName
    WHERE tgt.District             <> s.District
       OR tgt.Address              <> s.Address
       OR tgt.PostalCode           <> s.PostalCode
       OR tgt.SizeCategory         <> s.SizeCategory
       OR tgt.OpeningHoursCategory <> s.OpeningHoursCategory;

    ;WITH BranchSource AS (
        SELECT
            lb.IDBranch                                       AS BranchID,
            LTRIM(RTRIM(lb.BranchName))                       AS BranchName,
            LTRIM(RTRIM(lb.District))                         AS District,
            LTRIM(RTRIM(stg.Address))                         AS Address,
            LTRIM(RTRIM(stg.PostalCode))                      AS PostalCode,
            CASE
                WHEN stg.UsableArea < 150 THEN 'Small'
                WHEN stg.UsableArea < 300 THEN 'Medium'
                ELSE 'Large'
            END                                               AS SizeCategory,
            CASE
                WHEN stg.WeeklyOpeningHours >= 40 THEN 'Workingday (8-20)'
                ELSE 'Weekend (9-14)'
            END                                               AS OpeningHoursCategory
        FROM src.LibraryBranch lb
        JOIN dbo.stg_Branches_Info stg ON lb.IDBranch = stg.BranchID
    )
    INSERT INTO dbo.LIBRARY_BRANCH (
        Id_Branch, BranchName, District, Address, PostalCode,
        SizeCategory, OpeningHoursCategory
    )
    SELECT
        NEXT VALUE FOR dbo.seq_branch,
        s.BranchName,
        s.District,
        s.Address,
        s.PostalCode,
        s.SizeCategory,
        s.OpeningHoursCategory
    FROM BranchSource s
    WHERE NOT EXISTS (
        SELECT 1 FROM dbo.LIBRARY_BRANCH br WHERE br.BranchName = s.BranchName
    );

    COMMIT TRANSACTION;
END TRY
BEGIN CATCH
    IF @@TRANCOUNT > 0 ROLLBACK TRANSACTION;
    THROW;
END CATCH;
