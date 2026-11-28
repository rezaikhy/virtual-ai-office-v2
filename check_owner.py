from getpass import getpass
from werkzeug.security import check_password_hash
import database

username = input("Masukkan username Owner: ").strip()
password = getpass("Masukkan password Owner: ")

with database.get_connection() as connection:
    users = connection.execute(
        """
        SELECT id, username, password_hash, role, is_active
        FROM users
        WHERE username = ?
        """,
        (username,)
    ).fetchone()

    total = connection.execute(
        "SELECT COUNT(*) FROM users"
    ).fetchone()[0]

print("\n--- HASIL PEMERIKSAAN ---")
print("Jumlah akun di database:", total)
print("Akun ditemukan:", users is not None)

if users is not None:
    print("Role Owner:", users["role"] == "owner")
    print("Akun aktif:", users["is_active"] == 1)
    print(
        "Password cocok:",
        check_password_hash(users["password_hash"], password)
    )
