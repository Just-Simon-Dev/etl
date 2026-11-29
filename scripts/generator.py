import random
import threading
from datetime import date, timedelta
import pandas as pd
from sqlalchemy import create_engine, text
from pathlib import Path
DATA_DIR = Path(__file__).resolve().parent.parent / "data"

# 1. Database Connection (SSMS)
SERVER = "localhost"
DATABASE = "LibSys"
engine = create_engine(
    f"mssql+pyodbc://@{SERVER}/{DATABASE}?driver=ODBC+Driver+18+for+SQL+Server&trusted_connection=yes&TrustServerCertificate=yes",
    fast_executemany=True,
)

# 2. Scale Settings
N_THREADS = 8
N_BRANCHES, N_AUTHORS, N_BOOKS = 20, 500, 2000
N_USERS_T1, N_USERS_T2 = 10_000, 12_000
N_BORROWS_T1, N_BORROWS_T2 = 600_000, 400_000  # Total = 1,000,000

NAMES = ["Anna", "Jan", "Piotr", "Maria", "Katarzyna", "Tomasz", "Michal", "Ewa"]
SURNAMES = ["Nowak", "Kowalski", "Wisniewski", "Wojcik", "Kaminski", "Zielinski"]
GENRES = ["Fiction", "Biography", "Science", "Crime", "Fantasy", "History"]
DISTRICTS = ["Centrum", "Wrzeszcz", "Oliwa", "Przymorze", "Morena"]
EDU = ["Primary", "Secondary", "Higher", "Student"]
EMP = ["Employed", "Unemployed", "Student", "Retired"]


# 3. Clean One-Liner Data Generators
def make_authors():
    return pd.DataFrame([{"IDAuthor": i, "FirstName": random.choice(NAMES), "LastName": random.choice(SURNAMES)} for i in range(1, N_AUTHORS + 1)])


def make_books():
    return pd.DataFrame([{"IDBook": i, "ISBN": f"978-83-{i:06d}", "Title": f"Book {i}", "Genre": random.choice(GENRES), "PublishingYear": random.randint(1980, 2024)} for i in range(1, N_BOOKS + 1)])


def make_book_authors():
    return pd.DataFrame([{"FKBook": i, "FKAuthor": random.randint(1, N_AUTHORS)} for i in range(1, N_BOOKS + 1)])


def make_branches():
    return pd.DataFrame([{"IDBranch": i, "BranchName": f"Branch {i}", "District": random.choice(DISTRICTS)} for i in range(1, N_BRANCHES + 1)])


def make_branches_excel():
    return pd.DataFrame([{"BranchID": i, "BranchName": f"Branch {i}", "Address": f"Street {i}", "PostalCode": f"80-{i:03d}", "UsableArea": 200, "WeeklyOpeningHours": 40} for i in range(1, N_BRANCHES + 1)])


def make_users(start_id: int, end_id: int, reg_date: date):
    return pd.DataFrame([{"UserCardNumber": f"CARD{i:07d}", "FirstName": random.choice(NAMES), "LastName": random.choice(SURNAMES), "RegistrationDate": reg_date, "UserStatus": "Active"} for i in range(start_id, end_id + 1)])


def make_demographics_excel(start_id: int, end_id: int):
    return pd.DataFrame([{"UserCardNumber": f"CARD{i:07d}", "YearOfBirth": random.randint(1960, 2008), "Gender": random.choice(["F", "M"]), "EducationLevel": random.choice(EDU), "EmploymentStatus": random.choice(EMP)} for i in range(start_id, end_id + 1)])


# 4. Multithreaded Fact Generation & SQL Insertion
def worker_generate_and_insert(start_id: int, end_id: int, max_users: int, start_date: date):
    borrows, debts = [], []
    for bid in range(start_id, end_id):
        b_date = start_date + timedelta(days=random.randint(0, 365))
        exp_date = b_date + timedelta(days=30)
        is_overdue = random.random() < 0.05  # 5% overdue (~1,000 unpaid debtors overall)

        if not is_overdue:
            act_date = b_date + timedelta(days=random.randint(1, 30))
        else:
            settled = random.random() < 0.95
            days_overdue = random.randint(1, 30)
            act_date = exp_date + timedelta(days=days_overdue) if settled else None

        borrows.append({
            "IDBorrow": bid,
            "FKUserCard": f"CARD{random.randint(1, max_users):07d}",
            "FKBook": random.randint(1, N_BOOKS),
            "FKBranch": random.randint(1, N_BRANCHES),
            "BorrowDate": b_date,
            "ExpectedReturnDate": exp_date,
            "ActualReturnDate": act_date,
            "FKLibrarianID": f"LIB{random.randint(1, 50):03d}",
        })

        if is_overdue:
            debts.append({
                "IDDebt": bid,
                "FKBorrow": bid,
                "FineAmount": round((act_date - exp_date).days * 0.30, 2) if settled else None,
                "DebtStatus": "Settled" if settled else "Unpaid",
                "NotificationSendDate": exp_date + timedelta(days=1),
                "SettlementDate": act_date if settled else None,
            })

    borrows_df = pd.DataFrame(borrows)
    borrows_df.to_sql("Borrowing", engine, if_exists="append", index=False)

    if debts:
        debts_df = pd.DataFrame(debts)
        debts_df.to_sql("DebtRecord", engine, if_exists="append", index=False)


def run_multithreaded(start_id: int, total_rows: int, max_users: int, start_date: date):
    threads = []
    chunk_size = total_rows // N_THREADS

    for i in range(N_THREADS):
        s_id = start_id + i * chunk_size
        e_id = start_id + total_rows if i == N_THREADS - 1 else s_id + chunk_size
        t = threading.Thread(target=worker_generate_and_insert, args=(s_id, e_id, max_users, start_date))
        threads.append(t)
        t.start()

    for t in threads:
        t.join()


def sync_debtors():
    """Sets UserStatus = 'Debtor' for every user who actually has an Unpaid debt in DebtRecord."""
    with engine.begin() as conn:
        conn.execute(text("""
            UPDATE UserAccount
            SET UserStatus = 'Debtor'
            WHERE UserCardNumber IN (
                SELECT b.FKUserCard
                FROM Borrowing b
                JOIN DebtRecord d ON b.IDBorrow = d.FKBorrow
                WHERE d.DebtStatus = 'Unpaid'
            )
        """))


def init_schema():
    """Creates the LibSys database and schema from create_schema.sql if not already present."""
    master_engine = create_engine(
        f"mssql+pyodbc://@{SERVER}/master?driver=ODBC+Driver+18+for+SQL+Server&trusted_connection=yes&TrustServerCertificate=yes",
        isolation_level="AUTOCOMMIT",
    )
    with open(str(Path(__file__).parent / "create_schema.sql"), encoding="utf-8") as f:
        batches = [b.strip() for b in f.read().split("GO") if b.strip()]
    with master_engine.connect() as conn:
        for batch in batches:
            conn.execute(text(batch))


def main():
    init_schema()
    # --- SNAPSHOT T1 ---
    with engine.begin() as conn:
        for table in ["DebtRecord", "Borrowing", "BookAuthor", "UserAccount", "LibraryBranch", "Author", "Book"]:
            conn.execute(text(f"DELETE FROM {table}"))

    authors_df = make_authors()
    books_df = make_books()
    book_authors_df = make_book_authors()
    branches_df = make_branches()
    users_t1_df = make_users(1, N_USERS_T1, date(2023, 1, 1))

    authors_df.to_sql("Author", engine, if_exists="append", index=False)
    books_df.to_sql("Book", engine, if_exists="append", index=False)
    book_authors_df.to_sql("BookAuthor", engine, if_exists="append", index=False)
    branches_df.to_sql("LibraryBranch", engine, if_exists="append", index=False)
    users_t1_df.to_sql("UserAccount", engine, if_exists="append", index=False)

    run_multithreaded(1, N_BORROWS_T1, N_USERS_T1, date(2024, 1, 1))
    sync_debtors()

    branches_excel = make_branches_excel()
    demo_t1_excel = make_demographics_excel(1, N_USERS_T1)

    with pd.ExcelWriter(str(DATA_DIR / "HQ_Library_T1.xlsx")) as writer:
        branches_excel.to_excel(writer, sheet_name="Branches_Info", index=False)
        demo_t1_excel.to_excel(writer, sheet_name="User_Demographics", index=False)

    # --- SNAPSHOT T2 ---
    branches_excel.loc[:4, "UsableArea"] = 300
    demo_t1_excel.loc[:100, "EducationLevel"] = "Higher"

    users_t2_new_df = make_users(N_USERS_T1 + 1, N_USERS_T2, date(2025, 1, 1))
    demo_t2_new_excel = make_demographics_excel(N_USERS_T1 + 1, N_USERS_T2)

    users_t2_new_df.to_sql("UserAccount", engine, if_exists="append", index=False)
    run_multithreaded(N_BORROWS_T1 + 1, N_BORROWS_T2, N_USERS_T2, date(2025, 1, 1))
    sync_debtors()

    demo_t2_excel = pd.concat([demo_t1_excel, demo_t2_new_excel], ignore_index=True)
    with pd.ExcelWriter(str(DATA_DIR / "HQ_Library_T2.xlsx")) as writer:
        branches_excel.to_excel(writer, sheet_name="Branches_Info", index=False)
        demo_t2_excel.to_excel(writer, sheet_name="User_Demographics", index=False)

    print("Done! T1 and T2 generated using 8 threads.")


if __name__ == "__main__":
    main()
