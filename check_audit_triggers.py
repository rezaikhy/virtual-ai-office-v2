import sqlite3
from pathlib import Path

db_path = Path("instance/office_v2.db").resolve()
con = sqlite3.connect(db_path)

try:
    rows = con.execute("""
        SELECT name, sql
        FROM sqlite_master
        WHERE type = 'trigger'
          AND tbl_name = 'audit_log'
        ORDER BY name
    """).fetchall()

    print("Trigger perlindungan audit_log:", len(rows))
    for name, sql in rows:
        print("\nNama:", name)
        print(sql)
finally:
    con.close()
