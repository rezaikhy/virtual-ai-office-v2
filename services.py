"""Helper database, audit, notifikasi, dan label yang dipakai seluruh route."""
import json
import re
import sqlite3
from datetime import datetime, timezone

STATUS_LABELS = {
    "queued": "Menunggu",
    "in_progress": "Sedang Diproses",
    "waiting_approval": "Menunggu Persetujuan",
    "done": "Selesai",
    "failed": "Gagal",
}
ACTIVE_STATUSES = ("queued", "in_progress", "waiting_approval")
PRIORITY_LABELS = {"low": "Rendah", "medium": "Sedang", "high": "Tinggi", "urgent": "Mendesak"}
AGENT_STATUS_LABELS = {
    "working": "Sedang Bekerja",
    "waiting": "Menunggu Persetujuan",
    "idle": "Santai di Lounge",
    "offline": "Nonaktif",
}
# Kesulitan tugas menentukan level Claude yang dipakai agen.
# Belum ada panggilan API (tanpa biaya); ini penetapan level untuk integrasi nanti.
DIFFICULTY = {
    "low": {"label": "Rendah", "model": "Claude Haiku", "model_id": "claude-haiku-5-5"},
    "medium": {"label": "Sedang", "model": "Claude Sonnet", "model_id": "claude-sonnet-5-5"},
    "high": {"label": "Profesional / Berat", "model": "Claude Opus", "model_id": "claude-opus-5-5"},
}
APPROVAL_LABELS = {"pending": "Menunggu Persetujuan", "approved": "Disetujui", "rejected": "Ditolak"}
# Alur bertahap (tasks.stage): tiap tahap selesai -> minta persetujuan Owner -> tahap berikutnya.
PIPELINE = {"riset": "Riset & Rencana", "produksi": "Produksi", "posting": "Posting", "analisa": "Analisa Hasil"}
NEXT_STAGE = {"riset": "produksi", "produksi": "posting", "posting": "analisa"}
COLORS = ("blue", "violet", "orange", "green", "rose", "cyan", "indigo", "purple", "pink", "amber",
          "teal", "slate")
# Urutan tahapan pekerjaan untuk ditampilkan di profil agen.
STAGES = [("queued", "Menunggu"), ("in_progress", "Diproses"),
          ("waiting_approval", "Persetujuan"), ("done", "Selesai")]

# Transisi status yang boleh dilakukan akun Agent pada tugasnya sendiri.
AGENT_TRANSITIONS = {
    ("queued", "in_progress"),
    ("in_progress", "in_progress"),  # perbarui progres saja
    ("in_progress", "done"),
    ("in_progress", "failed"),
}

MONTHS = ("Januari", "Februari", "Maret", "April", "Mei", "Juni", "Juli",
          "Agustus", "September", "Oktober", "November", "Desember")
DAYS = ("Senin", "Selasa", "Rabu", "Kamis", "Jumat", "Sabtu", "Minggu")


def connect(path):
    con = sqlite3.connect(path, timeout=10)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys = ON")
    return con


def audit(con, actor_id, action, entity_type, entity_id, details=None):
    con.execute(
        "INSERT INTO audit_log (actor_id, action, entity_type, entity_id, details)"
        " VALUES (?, ?, ?, ?, ?)",
        (actor_id, action, entity_type, str(entity_id),
         json.dumps(details or {}, separators=(",", ":"), ensure_ascii=False)),
    )


def notify(con, user_ids, kind, title, link, skip=None):
    for uid in set(user_ids) - {skip, None}:
        con.execute(
            "INSERT INTO notifications (user_id, kind, title, link) VALUES (?, ?, ?, ?)",
            (uid, kind, title[:200], link),
        )


def owner_ids(con):
    return [r[0] for r in con.execute(
        "SELECT id FROM users WHERE role = 'owner' AND is_active = 1")]


def slugify(text):
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:40] or "ruang"


# ---------- waktu ----------
def utc_to_local(value):
    """SQLite CURRENT_TIMESTAMP (UTC, tanpa zona) -> datetime lokal."""
    if not value:
        return None
    try:
        dt = datetime.fromisoformat(str(value).replace("T", " "))
    except ValueError:
        return None
    return dt.replace(tzinfo=timezone.utc).astimezone().replace(tzinfo=None)


def fmt_dt(value, utc=True):
    dt = utc_to_local(value) if utc else _parse_local(value)
    if dt is None:
        return "-"
    return f"{dt.day:02d} {MONTHS[dt.month - 1][:3]} {dt.year} {dt:%H:%M}"


def fmt_time(value):
    dt = utc_to_local(value)
    return dt.strftime("%H:%M") if dt else "-"


def long_date(dt):
    return f"{DAYS[dt.weekday()]}, {dt.day:02d} {MONTHS[dt.month - 1]} {dt.year}"


def _parse_local(value):
    try:
        return datetime.fromisoformat(value) if value else None
    except ValueError:
        return None


def greeting(hour):
    if hour < 11:
        return "Selamat Pagi"
    if hour < 15:
        return "Selamat Siang"
    if hour < 18:
        return "Selamat Sore"
    return "Selamat Malam"


# ---------- agen ----------
AGENT_SELECT = """
    SELECT a.*, d.name AS dept_name, d.slug AS dept_slug, d.color AS dept_color,
           u.username AS username,
           EXISTS (SELECT 1 FROM tasks t WHERE t.agent_id = a.id AND t.status = 'in_progress') AS working,
           EXISTS (SELECT 1 FROM tasks t WHERE t.agent_id = a.id AND t.status = 'waiting_approval') AS waiting,
           (SELECT t.difficulty FROM tasks t WHERE t.agent_id = a.id AND t.status = 'in_progress'
              ORDER BY CASE t.difficulty WHEN 'high' THEN 0 WHEN 'medium' THEN 1 ELSE 2 END LIMIT 1) AS cur_difficulty
    FROM agents a
    JOIN departments d ON d.id = a.department_id
    LEFT JOIN users u ON u.id = a.user_id
"""


def agent_status(row):
    if not row["is_active"]:
        return "offline"
    if row["working"]:
        return "working"
    if row["waiting"]:
        return "waiting"
    return "idle"


def initials(name):
    parts = name.split()
    return "".join(p[0] for p in parts[:2]).upper() or "?"


# ---------- aktivitas ----------
ACTIVITY_TEXT = {
    "task_created": ("Tugas baru dibuat: {title}", "task"),
    "task_updated": ("Tugas diperbarui: {title}", "task"),
    "task_deleted": ("Tugas dihapus: {title}", "failed"),
    "task_status": ("{title}: {old_label} → {new_label}", "status"),
    "approval_requested": ("Persetujuan diajukan: {title}", "approval"),
    "task_delegated": ("Zahra mendelegasikan {title} ke {agent}", "task"),
    "approval_decision": ("Keputusan persetujuan: {decision_label}", "decision"),
    "agent_created": ("Agen baru ditambahkan: {name}", "agent"),
    "agent_updated": ("Data agen diperbarui: {name}", "agent"),
    "agent_toggled": ("Agen {name} {state}", "agent"),
    "agent_deleted": ("Agen dihapus: {name}", "agent"),
    "department_created": ("Departemen baru: {name}", "agent"),
    "department_updated": ("Departemen diperbarui: {name}", "agent"),
    "agent_run_started": ("{title}: mulai dikerjakan {model}", "status"),
    "agent_run_finished": ("{title}: {model} {run_state}", "decision"),
    "agent_run_paused": ("{title}: ditunda (batas sesi Claude), lanjut otomatis {resume}", "status"),
    "routine_triggered": ("Tugas rutin dijalankan ({mode}): {title}", "task"),
    "routine_created": ("Tugas rutin baru: {title}", "task"),
    "routine_updated": ("Tugas rutin diperbarui: {title}", "task"),
    "routine_toggled": ("Tugas rutin {state}: {title}", "task"),
    "routine_deleted": ("Tugas rutin dihapus: {title}", "task"),
    "cost_check": ("{guard_by} memeriksa biaya: {summary}", "security"),
    "supervisor_flag": ("{by}: {text}", "security"),
    "backup_created": ("Backup database berhasil", "backup"),
    "password_changed": ("Password akun diubah", "security"),
}


def describe_activity(row):
    try:
        d = json.loads(row["details"] or "{}")
    except (TypeError, ValueError):
        d = {}
    d.setdefault("title", f"#{row['entity_id']}")
    d.setdefault("name", f"#{row['entity_id']}")
    d["old_label"] = STATUS_LABELS.get(d.get("old"), d.get("old", ""))
    d["new_label"] = STATUS_LABELS.get(d.get("new"), d.get("new", ""))
    d["decision_label"] = APPROVAL_LABELS.get(d.get("decision"), "-")
    if "title" in d and row["action"] == "approval_decision":
        d["decision_label"] += f" — {d['title']}"
    d["state"] = "diaktifkan" if d.get("active") else "dinonaktifkan"
    d.setdefault("model", "Claude")
    d["run_state"] = "selesai mengerjakan" if d.get("ok") else "gagal mengerjakan"
    template, kind = ACTIVITY_TEXT.get(row["action"], (row["action"].replace("_", " "), "other"))
    if row["action"] == "task_status" and d.get("new") == "failed":
        kind = "failed"
    if row["action"] == "approval_decision" and d.get("decision") == "rejected":
        kind = "failed"
    if row["action"] == "agent_run_finished" and not d.get("ok"):
        kind = "failed"
    if row["action"] == "cost_check":
        d.setdefault("guard_by", "Zahra")
        d.setdefault("summary", "aman" if d.get("ok") else "ada temuan")
        if not d.get("ok"):
            kind = "failed"
    try:
        text = template.format(**d)
    except (KeyError, IndexError):
        text = template
    return {"text": text, "kind": kind, "time": fmt_time(row["created_at"]),
            "when": fmt_dt(row["created_at"]), "actor": row["actor"] if "actor" in row.keys() else None}


ACTIVITY_SQL = """
    SELECT l.*, u.username AS actor FROM audit_log l
    LEFT JOIN users u ON u.id = l.actor_id
    WHERE l.action NOT IN ('login_success', 'login_failed', 'logout')
"""
