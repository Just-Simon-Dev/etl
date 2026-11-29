-- 04: Load BOOK dimension (Book joined with primary Author, SCD1 upsert)
SET NOCOUNT ON;
SET XACT_ABORT ON;

BEGIN TRY
    BEGIN TRANSACTION;

    ;WITH PrimaryAuthor AS (
        SELECT
            ba.FKBook,
            LTRIM(RTRIM(a.FirstName)) AS AuthorFirstName,
            LTRIM(RTRIM(a.LastName))  AS AuthorLastName,
            ROW_NUMBER() OVER (PARTITION BY ba.FKBook ORDER BY ba.FKAuthor) AS rn
        FROM src.BookAuthor ba
        JOIN src.Author a ON ba.FKAuthor = a.IDAuthor
    ),
    BookSource AS (
        SELECT
            b.IDBook                                          AS BookID,
            LTRIM(RTRIM(b.ISBN))                              AS ISBN,
            LTRIM(RTRIM(b.Title))                             AS Title,
            LTRIM(RTRIM(b.Genre))                             AS Genre,
            CAST(b.PublishingYear AS VARCHAR(4))              AS PublishingYear,
            pa.AuthorFirstName                                AS AuthorFirstName,
            pa.AuthorLastName                                 AS AuthorLastName,
            pa.AuthorFirstName + ' ' + pa.AuthorLastName      AS AuthorFullName
        FROM src.Book b
        JOIN PrimaryAuthor pa ON b.IDBook = pa.FKBook AND pa.rn = 1
    )
    UPDATE tgt
    SET
        tgt.ISBN            = src.ISBN,
        tgt.Title           = src.Title,
        tgt.Genre           = src.Genre,
        tgt.PublishingYear  = src.PublishingYear,
        tgt.AuthorFirstName = src.AuthorFirstName,
        tgt.AuthorLastName  = src.AuthorLastName,
        tgt.AuthorFullName  = src.AuthorFullName
    FROM dbo.BOOK tgt
    JOIN BookSource src ON tgt.BookID = src.BookID
    WHERE tgt.ISBN            <> src.ISBN
       OR tgt.Title           <> src.Title
       OR tgt.Genre           <> src.Genre
       OR tgt.PublishingYear  <> src.PublishingYear
       OR tgt.AuthorFirstName <> src.AuthorFirstName
       OR tgt.AuthorLastName  <> src.AuthorLastName
       OR tgt.AuthorFullName  <> src.AuthorFullName;

    ;WITH PrimaryAuthor AS (
        SELECT
            ba.FKBook,
            LTRIM(RTRIM(a.FirstName)) AS AuthorFirstName,
            LTRIM(RTRIM(a.LastName))  AS AuthorLastName,
            ROW_NUMBER() OVER (PARTITION BY ba.FKBook ORDER BY ba.FKAuthor) AS rn
        FROM src.BookAuthor ba
        JOIN src.Author a ON ba.FKAuthor = a.IDAuthor
    ),
    BookSource AS (
        SELECT
            b.IDBook                                          AS BookID,
            LTRIM(RTRIM(b.ISBN))                              AS ISBN,
            LTRIM(RTRIM(b.Title))                             AS Title,
            LTRIM(RTRIM(b.Genre))                             AS Genre,
            CAST(b.PublishingYear AS VARCHAR(4))              AS PublishingYear,
            pa.AuthorFirstName                                AS AuthorFirstName,
            pa.AuthorLastName                                 AS AuthorLastName,
            pa.AuthorFirstName + ' ' + pa.AuthorLastName      AS AuthorFullName
        FROM src.Book b
        JOIN PrimaryAuthor pa ON b.IDBook = pa.FKBook AND pa.rn = 1
    )
    INSERT INTO dbo.BOOK (
        Id_Book, BookID, ISBN, Title, Genre, PublishingYear,
        AuthorFirstName, AuthorLastName, AuthorFullName
    )
    SELECT
        NEXT VALUE FOR dbo.seq_book,
        s.BookID,
        s.ISBN,
        s.Title,
        s.Genre,
        s.PublishingYear,
        s.AuthorFirstName,
        s.AuthorLastName,
        s.AuthorFullName
    FROM BookSource s
    WHERE NOT EXISTS (
        SELECT 1 FROM dbo.BOOK b WHERE b.BookID = s.BookID
    );

    COMMIT TRANSACTION;
END TRY
BEGIN CATCH
    IF @@TRANCOUNT > 0 ROLLBACK TRANSACTION;
    THROW;
END CATCH;
