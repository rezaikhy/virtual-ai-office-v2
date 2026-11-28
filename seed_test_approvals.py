import sqlite3
from pathlib import Path

db_path = Path("instance/office_v2.db").resolve()
con = sqlite3.connect(db_path, timeout=10)

try:
    con.execute("PRAGMA foreign_keys = ON")
    con.execute("BEGIN IMMEDIATE")

    owner = con.execute("""
        SELECT id FROM users
        WHERE username = ? AND role = 'owner' AND is_active = 1
    """, ("Riziki",)).fetchone()

    if owner is None:
        raise RuntimeError("Akun Owner aktif tidak ditemukan.")

    owner_id = owner[0]

    test_requests = [
        (
            "UJI - Persetujuan anggaran simulasi",
            "Permintaan uji untuk memeriksa alur persetujuan anggaran. Tidak mewakili transaksi nyata."
        ),
        (
            "UJI - Persetujuan rencana kerja simulasi",
            "Permintaan uji untuk memeriksa keputusan Setujui/Tolak dan audit log. Tidak mewakili tugas nyata."
        )
    ]

    added = 0

    for title, description in test_requests:
        exists = con.execute(
            "SELECT id FROM approvals WHERE title = ?",
            (title,)
        ).fetchone()

        if exists:
            print("Sudah tersedia:", title)
            continue

        cursor = con.execute("""
            INSERT INTO approvals (title, description, status)
            VALUES (?, ?, 'pending')
        """, (title, description))

        approval_id = cursor.lastrowid

        con.execute("""
            INSERT INTO audit_log
                (actor_id, action, entity_type, entity_id, details)
            VALUES (?, ?, ?, ?, ?)
        """, (
            owner_id,
            "approval_test_created",
            "approval",
            str(approval_id),
            '{"test":true,"status":"pending"}'
        ))

        print("Berhasil dibuat:", title, "| ID:", approval_id)
        added += 1

    con.commit()
    print("Jumlah permintaan UJI baru:", added)

except Exception:
    con.rollback()
    raise
finally:
    con.close()
