import sqlite3
from pathlib import Path

db_path = Path("instance/office_v2.db").resolve()
con = sqlite3.connect(db_path)

try:
    rows = con.execute("""
        SELECT id, title, status, created_at
        FROM approvals
        ORDER BY id
    """).fetchall()

    print("Jumlah permintaan persetujuan:", len(rows))
    for row in rows:
        print(row)
finally:
    con.close()
