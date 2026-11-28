import database

with database.get_connection() as connection:
    rows = connection.execute(
        "SELECT id, username, role, is_active FROM users"
    ).fetchall()

print("--- AKUN TERDAFTAR ---")
for row in rows:
    print(
        "ID:", row["id"],
        "| Username:", repr(row["username"]),
        "| Role:", row["role"],
        "| Aktif:", row["is_active"]
    )
