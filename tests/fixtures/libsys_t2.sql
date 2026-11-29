-- T2 Incremental Delta on top of T1 in LibSys
USE LibSys;
GO

-- 1. New registered users in 2026
INSERT INTO dbo.UserAccount (UserCardNumber, FirstName, LastName, RegistrationDate, UserStatus) VALUES
    ('CARD0000005', 'Zofia',  'Mazur',    '2026-06-01', 'Debtor'),
    ('CARD0000006', 'Henryk', 'Dabrowski','2026-08-15', 'Active');

-- 2. Borrowing 103 (previously open in T1) is returned and its Debt #2 is settled
UPDATE dbo.Borrowing
SET ActualReturnDate = '2026-01-10'
WHERE IDBorrow = 103;

UPDATE dbo.DebtRecord
SET DebtStatus     = 'Settled',
    FineAmount     = 12.00,
    SettlementDate = '2026-01-12 11:20:00'
WHERE IDDebt = 2;

UPDATE dbo.UserAccount
SET UserStatus = 'Active'
WHERE UserCardNumber = 'CARD0000003';

-- 3. New 2026 Q4 borrowings (Partition 5)
INSERT INTO dbo.Borrowing (IDBorrow, FKUserCard, FKBook, FKBranch, BorrowDate, ExpectedReturnDate, ActualReturnDate, FKLibrarianID) VALUES
    (105, 'CARD0000002', 2, 1, '2026-10-10', '2026-11-09', '2026-10-25', 'LIB001'),
    (106, 'CARD0000005', 3, 1, '2026-10-05', '2026-11-04', NULL,         'LIB002'),
    (107, 'CARD0000006', 1, 2, '2026-10-01', '2026-10-31', '2026-11-05', 'LIB003');

INSERT INTO dbo.DebtRecord (IDDebt, FKBorrow, FineAmount, DebtStatus, NotificationSendDate, SettlementDate) VALUES
    (3, 106, NULL, 'Unpaid', '2026-11-05 09:00:00', NULL),
    (4, 107, 0.00, 'Waived', '2026-11-01 10:00:00', '2026-11-06 12:00:00');
GO
