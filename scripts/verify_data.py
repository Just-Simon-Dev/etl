import pandas as pd
from sqlalchemy import create_engine, text
from pathlib import Path
DATA_DIR = Path(__file__).resolve().parent.parent / "data"

SERVER = "localhost"
DATABASE = "LibSys"
DRIVER = "ODBC+Driver+18+for+SQL+Server"

engine = create_engine(
    f"mssql+pyodbc://@{SERVER}/{DATABASE}?driver={DRIVER}&trusted_connection=yes&TrustServerCertificate=yes"
)


def main():
    print("=== 1. SQL SERVER TABLE ROW COUNTS ===")
    tables = ["Author", "Book", "BookAuthor", "LibraryBranch", "UserAccount", "Borrowing", "DebtRecord"]
    with engine.connect() as conn:
        for t in tables:
            cnt = conn.execute(text(f"SELECT COUNT(*) FROM {t}")).scalar()
            print(f"  {t:<15}: {cnt:,} rows")

        print("\n=== 2. BUSINESS RULE CHECKS ===")
        unpaid_with_fine = conn.execute(text(
            "SELECT COUNT(*) FROM DebtRecord WHERE DebtStatus = 'Unpaid' AND FineAmount IS NOT NULL"
        )).scalar()
        settled_null_fine = conn.execute(text(
            "SELECT COUNT(*) FROM DebtRecord WHERE DebtStatus = 'Settled' AND FineAmount IS NULL"
        )).scalar()
        on_time_with_debt = conn.execute(text(
            "SELECT COUNT(*) FROM DebtRecord d JOIN Borrowing b ON d.FKBorrow = b.IDBorrow WHERE b.ActualReturnDate IS NOT NULL AND b.ActualReturnDate <= b.ExpectedReturnDate"
        )).scalar()
        active_debtors = conn.execute(text(
            "SELECT COUNT(*) FROM UserAccount WHERE UserStatus = 'Debtor'"
        )).scalar()
        distinct_unpaid_users = conn.execute(text(
            "SELECT COUNT(DISTINCT b.FKUserCard) FROM Borrowing b JOIN DebtRecord d ON b.IDBorrow = d.FKBorrow WHERE d.DebtStatus = 'Unpaid'"
        )).scalar()

        print(f"  Unpaid debts with non-NULL FineAmount (should be 0) : {unpaid_with_fine}")
        print(f"  Settled debts with NULL FineAmount (should be 0)    : {settled_null_fine}")
        print(f"  Debts for books returned on time (should be 0)      : {on_time_with_debt}")
        print(f"  Users with UserStatus = 'Debtor' in UserAccount     : {active_debtors:,}")
        print(f"  Distinct users with Unpaid DebtRecord               : {distinct_unpaid_users:,}")

    print("\n=== 3. EXCEL SNAPSHOTS & SCD CHECK (T1 vs T2) ===")
    b_t1 = pd.read_excel(str(DATA_DIR / "HQ_Library_T1.xlsx"), sheet_name="Branches_Info")
    b_t2 = pd.read_excel(str(DATA_DIR / "HQ_Library_T2.xlsx"), sheet_name="Branches_Info")
    u_t1 = pd.read_excel(str(DATA_DIR / "HQ_Library_T1.xlsx"), sheet_name="User_Demographics")
    u_t2 = pd.read_excel(str(DATA_DIR / "HQ_Library_T2.xlsx"), sheet_name="User_Demographics")

    print(f"  HQ_Library_T1 Users: {len(u_t1):,} | HQ_Library_T2 Users: {len(u_t2):,}")
    print(f"  Branch 1 UsableArea: T1 = {b_t1.loc[0, 'UsableArea']} m2 -> T2 = {b_t2.loc[0, 'UsableArea']} m2")
    changed_edu = (u_t1["EducationLevel"] != u_t2.iloc[:len(u_t1)]["EducationLevel"]).sum()
    print(f"  Users who changed EducationLevel between T1 and T2  : {changed_edu}")


if __name__ == "__main__":
    main()
