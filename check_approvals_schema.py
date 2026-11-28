import sqlite3
from pathlib import Path

db_path = Path("instance/office_v2.db").resolve()
con = sqlite3.connect(db_path)

try:
    rows = con.execute("PRAGMA table_info(approvals)").fetchall()

    print("Struktur tabel approvals:")
    for row in rows:
        print(f"{row[1]} | tipe={row[2]} | wajib={row[3]} | default={row[4]}")
finally:
    con.close()
