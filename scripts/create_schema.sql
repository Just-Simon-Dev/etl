-- ============================================================================
-- Relational Database Schema for Public Library Network (LibSys)
-- Product: Schemas.rar
-- ============================================================================

IF DB_ID('LibSys') IS NULL
    CREATE DATABASE LibSys;
GO

USE LibSys;
GO

IF OBJECT_ID('DebtRecord', 'U') IS NOT NULL DROP TABLE DebtRecord;
IF OBJECT_ID('Borrowing', 'U') IS NOT NULL DROP TABLE Borrowing;
IF OBJECT_ID('BookAuthor', 'U') IS NOT NULL DROP TABLE BookAuthor;
IF OBJECT_ID('UserAccount', 'U') IS NOT NULL DROP TABLE UserAccount;
IF OBJECT_ID('LibraryBranch', 'U') IS NOT NULL DROP TABLE LibraryBranch;
IF OBJECT_ID('Author', 'U') IS NOT NULL DROP TABLE Author;
IF OBJECT_ID('Book', 'U') IS NOT NULL DROP TABLE Book;
GO

CREATE TABLE Book (
    IDBook INT PRIMARY KEY,
    ISBN VARCHAR(20) NOT NULL,
    Title VARCHAR(100) NOT NULL,
    Genre VARCHAR(30) NOT NULL,
    PublishingYear INT NOT NULL
);

CREATE TABLE Author (
    IDAuthor INT PRIMARY KEY,
    FirstName VARCHAR(30) NOT NULL,
    LastName VARCHAR(40) NOT NULL
);

CREATE TABLE BookAuthor (
    FKBook INT NOT NULL,
    FKAuthor INT NOT NULL,
    CONSTRAINT PK_BookAuthor PRIMARY KEY (FKBook, FKAuthor),
    CONSTRAINT FK_BookAuthor_Book FOREIGN KEY (FKBook) REFERENCES Book(IDBook),
    CONSTRAINT FK_BookAuthor_Author FOREIGN KEY (FKAuthor) REFERENCES Author(IDAuthor)
);

CREATE TABLE LibraryBranch (
    IDBranch INT PRIMARY KEY,
    BranchName VARCHAR(50) NOT NULL,
    District VARCHAR(40) NOT NULL
);

CREATE TABLE UserAccount (
    UserCardNumber VARCHAR(15) PRIMARY KEY,
    FirstName VARCHAR(30) NOT NULL,
    LastName VARCHAR(40) NOT NULL,
    RegistrationDate DATE NOT NULL,
    UserStatus VARCHAR(15) NOT NULL CHECK (UserStatus IN ('Active', 'Debtor', 'Suspended'))
);

CREATE TABLE Borrowing (
    IDBorrow INT PRIMARY KEY,
    FKUserCard VARCHAR(15) NOT NULL,
    FKBook INT NOT NULL,
    FKBranch INT NOT NULL,
    BorrowDate DATE NOT NULL,
    ExpectedReturnDate DATE NOT NULL,
    ActualReturnDate DATE NULL,
    FKLibrarianID VARCHAR(11) NOT NULL,
    CONSTRAINT FK_Borrowing_User FOREIGN KEY (FKUserCard) REFERENCES UserAccount(UserCardNumber),
    CONSTRAINT FK_Borrowing_Book FOREIGN KEY (FKBook) REFERENCES Book(IDBook),
    CONSTRAINT FK_Borrowing_Branch FOREIGN KEY (FKBranch) REFERENCES LibraryBranch(IDBranch)
);

CREATE TABLE DebtRecord (
    IDDebt INT PRIMARY KEY,
    FKBorrow INT NOT NULL UNIQUE,
    FineAmount DECIMAL(10, 2) NULL,
    DebtStatus VARCHAR(15) NOT NULL CHECK (DebtStatus IN ('Unpaid', 'Settled', 'Waived')),
    NotificationSendDate DATETIME NOT NULL,
    SettlementDate DATETIME NULL,
    CONSTRAINT FK_DebtRecord_Borrowing FOREIGN KEY (FKBorrow) REFERENCES Borrowing(IDBorrow)
);
GO
