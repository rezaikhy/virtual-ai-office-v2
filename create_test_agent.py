import sqlite3
import secrets
from werkzeug.security import generate_password_hash

DB_PATH = "instance/office_v2.db"
USERNAME = "agent_uji"

con = sqlite3.connect(DB_PATH)
con.execute("PRAGMA foreign_keys = ON")

try:
    con.execute("BEGIN IMMEDIATE")

    existing = con.execute(
        "SELECT id, role, is_active FROM users WHERE username = ?",
        (USERNAME,)
    ).fetchone()

    if existing:
        print("Akun agent_uji sudah tersedia.")
        print("ID:", existing[0])
        print("Role:", existing[1])
        print("Aktif:", existing[2])
        con.rollback()
    else:
        password = secrets.token_urlsafe(18)
        password_hash = generate_password_hash(password)

        cursor = con.execute(
            """
            INSERT INTO users (username, password_hash, role, is_active)
            VALUES (?, ?, 'agent', 1)
            """,
            (USERNAME, password_hash)
        )

        user_id = cursor.lastrowid

        con.execute(
            """
            INSERT INTO audit_log
                (actor_id, action, entity_type, entity_id, details)
            VALUES (?, ?, 'user', ?, ?)
            """,
            (
                1,
                "test_agent_created",
                str(user_id),
                '{"test":true,"role":"agent"}'
            )
        )

        con.commit()

        print("Akun pengujian berhasil dibuat.")
        print("Username:", USERNAME)
        print("Password sementara:", password)
        print("Role: agent")
        print("ID:", user_id)
        print()
        print("Simpan password ini secara lokal.")
        print("Jangan kirim password ke chat.")
except Exception:
    con.rollback()
    raise
finally:
    con.close()
