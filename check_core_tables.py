import sqlite3
from pathlib import Path

db_path = Path("instance/office_v2.db").resolve()
con = sqlite3.connect(db_path)

try:
    rows = con.execute("""
        SELECT name
        FROM sqlite_master
        WHERE type = 'table'
          AND name IN ('users', 'approvals', 'audit_log')
        ORDER BY name
    """).fetchall()

    print("Tabel fondasi yang ditemukan:")
    for (name,) in rows:
        print("-", name)

    expected = {"users", "approvals", "audit_log"}
    found = {name for (name,) in rows}
    print("Status:", "LENGKAP" if expected == found else "BELUM LENGKAP")
finally:
    con.close()
