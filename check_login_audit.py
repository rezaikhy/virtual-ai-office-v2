import sqlite3
from pathlib import Path

db_path = Path("instance/office_v2.db").resolve()
con = sqlite3.connect(db_path)

try:
    rows = con.execute("""
        SELECT action, entity_type, created_at
        FROM audit_log
        WHERE action IN ('login_success', 'login_failed', 'logout')
        ORDER BY id DESC
        LIMIT 10
    """).fetchall()

    print("Database:", db_path)
    print("Jumlah aktivitas login/logout:", len(rows))

    for row in rows:
        print(row)
finally:
    con.close()
