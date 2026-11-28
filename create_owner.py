
from getpass import getpass
from werkzeug.security import generate_password_hash
import database

username = input("Username Owner baru: ").strip()

if not username:
    raise SystemExit("Username tidak boleh kosong.")

password = getpass("Password Owner baru: ")

if len(password) < 12:
    raise SystemExit("Password minimal 12 karakter.")

confirmation = getpass("Ulangi password: ")

if password != confirmation:
    raise SystemExit("Password tidak cocok.")

with database.get_connection() as connection:
    existing = connection.execute(
        "SELECT id FROM users WHERE username = ?",
        (username,)
    ).fetchone()

    if existing:
        raise SystemExit("Username tersebut sudah terdaftar.")

    cursor = connection.execute(
        """
        INSERT INTO users (username, password_hash, role)
        VALUES (?, ?, 'owner')
        """,
        (username, generate_password_hash(password))
    )

    connection.execute(
        """
        INSERT INTO audit_log
            (actor_id, action, entity_type, entity_id, details)
        VALUES (?, ?, ?, ?, ?)
        """,
        (
            cursor.lastrowid,
            "owner_account_created",
            "user",
            str(cursor.lastrowid),
            '{"method":"local_setup"}'
        )
    )

print("Akun Owner baru berhasil dibuat.")
print("Password disimpan dalam bentuk hash.")
