"""Terapkan migrasi SQL di folder migrations/ secara berurutan dan tercatat.

Pemakaian:
    python migrate.py                 # database utama (backup otomatis dulu)
    python migrate.py path/ke/db.db   # database lain, mis. salinan uji
"""
import sqlite3
import sys
from datetime import datetime
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
MIGRATIONS_DIR = BASE_DIR / "migrations"
DEFAULT_DB = BASE_DIR / "instance" / "office_v2.db"
BACKUP_DIR = BASE_DIR / "backups"


def backup_database(db_path, label="backup"):
    BACKUP_DIR.mkdir(exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    target = BACKUP_DIR / f"{Path(db_path).stem}_{label}_{stamp}.db"
    src = sqlite3.connect(db_path)
    dst = sqlite3.connect(target)
    try:
        src.backup(dst)
    finally:
        dst.close()
        src.close()
    return target


def pending_migrations(con):
    con.execute(
        "CREATE TABLE IF NOT EXISTS schema_migrations ("
        " version TEXT PRIMARY KEY,"
        " applied_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)"
    )
    done = {r[0] for r in con.execute("SELECT version FROM schema_migrations")}
    return [p for p in sorted(MIGRATIONS_DIR.glob("*.sql")) if p.stem not in done]


def apply_migrations(db_path=DEFAULT_DB, make_backup=True):
    con = sqlite3.connect(db_path)
    try:
        todo = pending_migrations(con)
        if not todo:
            return []
        if make_backup:
            print("Backup:", backup_database(db_path, "pre_migration"))
        for path in todo:
            sql = path.read_text(encoding="utf-8")
            try:
                # Satu transaksi per migrasi: gagal di tengah = tidak ada yang berubah.
                con.executescript(
                    "BEGIN IMMEDIATE;\n" + sql
                    + f"\nINSERT INTO schema_migrations (version) VALUES ('{path.stem}');\nCOMMIT;"
                )
            except sqlite3.Error:
                if con.in_transaction:
                    con.execute("ROLLBACK")
                raise
            print("Diterapkan:", path.stem)
        con.execute("PRAGMA foreign_keys = ON")
        problems = con.execute("PRAGMA foreign_key_check").fetchall()
        if problems:
            raise RuntimeError(f"Pemeriksaan foreign key gagal: {problems}")
        return [p.stem for p in todo]
    finally:
        con.close()


if __name__ == "__main__":
    target = Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_DB
    if not target.exists():
        raise SystemExit(f"Database tidak ditemukan: {target}")
    applied = apply_migrations(target)
    print("Tidak ada migrasi baru." if not applied else f"Selesai: {applied}")
