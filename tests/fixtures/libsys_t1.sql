-- T1 Source Snapshot for LibSys (run after scripts/create_schema.sql)
USE LibSys;
GO

DELETE FROM dbo.DebtRecord;
DELETE FROM dbo.Borrowing;
DELETE FROM dbo.BookAuthor;
DELETE FROM dbo.UserAccount;
DELETE FROM dbo.LibraryBranch;
DELETE FROM dbo.Author;
DELETE FROM dbo.Book;
GO

INSERT INTO dbo.Author (IDAuthor, FirstName, LastName) VALUES
    (1, 'Jan',   'Kowalski'),
    (2, 'Anna',  'Nowak'),
    (3, 'Piotr', 'Wisniewski');

INSERT INTO dbo.Book (IDBook, ISBN, Title, Genre, PublishingYear) VALUES
    (1, '978-83-000001', 'Baltic Tales',       'History', 2020),
    (2, '978-83-000002', 'Warehouse Patterns', 'Science', 2023),
    (3, '978-83-000003', 'Gdansk Mystery',     'Crime',   2024);

INSERT INTO dbo.BookAuthor (FKBook, FKAuthor) VALUES
    (1, 1),
    (2, 2),
    (3, 3);

INSERT INTO dbo.LibraryBranch (IDBranch, BranchName, District) VALUES
    (1, 'Branch 1', 'Wrzeszcz'),
    (2, 'Branch 2', 'Oliwa');

INSERT INTO dbo.UserAccount (UserCardNumber, FirstName, LastName, RegistrationDate, UserStatus) VALUES
    ('CARD0000001', 'Ewa',    'Zielinska', '2023-01-10', 'Active'),
    ('CARD0000002', 'Marek',  'Kaminski',  '2023-05-15', 'Active'),
    ('CARD0000003', 'Klara',  'Wojcik',    '2024-02-01', 'Debtor'),
    ('CARD0000004', 'Tomasz', 'Lewandowski','2025-09-01','Active');

INSERT INTO dbo.Borrowing (IDBorrow, FKUserCard, FKBook, FKBranch, BorrowDate, ExpectedReturnDate, ActualReturnDate, FKLibrarianID) VALUES
    (101, 'CARD0000001', 1, 1, '2025-10-04', '2025-11-03', '2025-10-20', 'LIB001'),
    (102, 'CARD0000002', 2, 1, '2025-10-15', '2025-11-14', '2025-11-24', 'LIB002'),
    (103, 'CARD0000003', 1, 2, '2025-11-01', '2025-12-01', NULL,         'LIB001'),
    (104, 'CARD0000004', 3, 2, '2025-11-10', '2025-12-10', '2025-12-10', 'LIB003');

INSERT INTO dbo.DebtRecord (IDDebt, FKBorrow, FineAmount, DebtStatus, NotificationSendDate, SettlementDate) VALUES
    (1, 102, 3.00, 'Settled', '2025-11-15 09:30:00', '2025-11-25 14:15:00'),
    (2, 103, NULL, 'Unpaid',  '2025-12-02 08:05:00', NULL);
GO
