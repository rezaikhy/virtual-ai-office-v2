"""Penjadwal tugas rutin: berjalan di latar aplikasi, memeriksa setiap 30 detik.

Saat waktunya tiba (hari terpilih & jam mulai sudah lewat, belum jalan hari ini):
- membuat tugas baru di Tugas & Antrean dari tugas rutin;
- mode manual: Owner/agen diberi notifikasi untuk memulai;
- mode otomatis: agen langsung mengerjakan lewat Claude Code CLI akun langganan (tanpa API berbayar).
Jika server mati saat jam mulai, tugas dijalankan sekali begitu server menyala lagi pada hari yang sama.
"""
import logging
import threading
import time
from datetime import datetime, timedelta

import agent_runner
import services as s

MODE_LABELS = {"auto": "Otomatis", "manual": "Manual"}
log = logging.getLogger(__name__)


def parse_days(text):
    return sorted({int(x) for x in (text or "").split(",") if x.strip().isdigit() and 0 <= int(x) <= 6})


def days_label(text):
    days = parse_days(text)
    if len(days) == 7:
        return "Setiap hari"
    if days == [0, 1, 2, 3, 4]:
        return "Senin–Jumat"
    return ", ".join(s.DAYS[d][:3] for d in days)


def is_due(routine, now):
    return (bool(routine["is_active"]) and now.weekday() in parse_days(routine["days"])
            and now.strftime("%H:%M") >= routine["start_time"]
            and routine["last_run_on"] != now.date().isoformat())


def next_run(routine, now):
    """Waktu jalan berikutnya (datetime lokal) atau None bila nonaktif."""
    if not routine["is_active"]:
        return None
    hh, mm = map(int, routine["start_time"].split(":"))
    days = parse_days(routine["days"])
    for offset in range(8):
        day = now.date() + timedelta(days=offset)
        at = datetime(day.year, day.month, day.day, hh, mm)
        if day.weekday() in days and (at > now or (offset == 0 and is_due(routine, now))):
            return at
    return None


def trigger(db_path, con, routine, now, actor_id=None, forced=False):
    """Buat tugas dari tugas rutin. forced=True untuk 'Jalankan sekarang' (tanpa klaim harian)."""
    today = now.date().isoformat()
    with con:
        if not forced:
            # Klaim atomik: hanya satu proses/thread yang menjalankan tugas rutin ini hari ini.
            claimed = con.execute(
                "UPDATE routines SET last_run_on = ? WHERE id = ? AND is_active = 1"
                " AND (last_run_on IS NULL OR last_run_on != ?)",
                (today, routine["id"], today),
            ).rowcount
            if claimed != 1:
                return None
        task_id = con.execute(
            "INSERT INTO tasks (title, description, department_id, agent_id, priority, difficulty, created_by, routine_id)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (routine["title"], routine["description"], routine["department_id"], routine["agent_id"],
             routine["priority"], routine["difficulty"], actor_id or routine["created_by"], routine["id"]),
        ).lastrowid
        mode = MODE_LABELS[routine["mode"]]
        s.audit(con, actor_id, "routine_triggered", "task", task_id,
                {"title": routine["title"], "routine_id": routine["id"], "mode": mode, "forced": forced})
        agent_user = con.execute("SELECT user_id FROM agents WHERE id = ?", (routine["agent_id"] or -1,)).fetchone()
        text = ("dijalankan otomatis oleh agen" if routine["mode"] == "auto" else "waktunya dimulai")
        s.notify(con, set(s.owner_ids(con)) | {agent_user["user_id"] if agent_user else None}, "task",
                 f"⏰ Tugas rutin {text}: {routine['title']}", f"/tasks/{task_id}")
    if routine["mode"] == "auto":
        ok, msg = agent_runner.begin_task_run(db_path, con, task_id, actor_id)
        if not ok:
            with con:
                s.notify(con, s.owner_ids(con), "task",
                         f"Tugas rutin otomatis belum bisa dikerjakan: {routine['title']} — {msg}", f"/tasks/{task_id}")
    return task_id


def run_due(db_path, now=None):
    now = now or datetime.now()
    con = s.connect(db_path)
    try:
        created = []
        for routine in con.execute("SELECT * FROM routines WHERE is_active = 1").fetchall():
            if is_due(routine, now):
                task_id = trigger(db_path, con, routine, now)
                if task_id:
                    created.append(task_id)
        return created
    finally:
        con.close()


def start_loop(db_path, interval=30, extra=None):
    def loop():
        while True:
            for job in (lambda: run_due(db_path), extra):
                if job is None:
                    continue
                try:
                    job()
                except Exception:  # penjadwal tidak boleh mati karena satu kesalahan
                    log.exception("Putaran penjadwal gagal.")
            time.sleep(interval)

    threading.Thread(target=loop, daemon=True, name="routine-scheduler").start()
