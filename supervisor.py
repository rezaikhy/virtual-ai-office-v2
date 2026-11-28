"""Pengawasan Zahra (AI Manager, gabungan peran Virtual Assistant) atas semua agen.

Murni aturan lokal di database: tidak memanggil Claude, tidak memakai kuota, tanpa jaringan.
Temuan baru dicatat di audit log dan diteruskan ke Owner sebagai notifikasi (sekali per temuan).
"""
import re
from datetime import datetime, timedelta

import services as s

DIGEST_HOUR = 17          # laporan progres harian dikirim setelah jam ini
# Hanya penanda konkret (alamat API berbayar atau pola kunci asli) agar tidak ada peringatan palsu
# dari kata umum seperti "billing" atau "tagihan" di tugas keuangan.
PAID_HINT = re.compile(
    r"(?i:api\.anthropic\.com|api\.openai\.com|generativelanguage\.googleapis\.com|api\.stripe\.com)"
    r"|\bsk-(?:ant-|proj-)?[A-Za-z0-9_-]{20,}|\bAKIA[0-9A-Z]{16}\b|\bAIza[0-9A-Za-z_-]{35}\b")


def supervisors(con):
    """Pengawas tunggal: Zahra (gabungan peran Virtual Assistant)."""
    return con.execute(
        "SELECT a.id, a.name, a.title FROM agents a JOIN departments d ON d.id = a.department_id"
        " WHERE d.slug = 'manager' AND a.is_active = 1 AND a.name = 'Zahra'"
    ).fetchall()


def team_label(con):
    names = [r["name"] for r in supervisors(con)]
    return " & ".join(names) if names else "Sistem"


def findings(con, now=None):
    """Daftar temuan saat ini: [{key, level, text, link}]; level 'bad' atau 'warn'."""
    now = now or datetime.now()
    out = []
    for t in con.execute(
            "SELECT t.id, t.title, a.name AS agent FROM tasks t LEFT JOIN agents a ON a.id = t.agent_id"
            " WHERE t.status IN ('queued', 'in_progress', 'waiting_approval')"
            " AND t.deadline IS NOT NULL AND t.deadline < ?", (now.strftime("%Y-%m-%dT%H:%M"),)):
        out.append({"key": f"overdue:{t['id']}", "level": "warn", "link": f"/tasks/{t['id']}",
                    "text": f"Lewat deadline: {t['title']} ({t['agent'] or 'tanpa PIC'})"})
    for t in con.execute(
            "SELECT t.id, t.title, a.name AS agent FROM tasks t LEFT JOIN agents a ON a.id = t.agent_id"
            " WHERE t.status = 'in_progress' AND t.started_at < datetime('now', '-24 hours')"
            " AND NOT EXISTS (SELECT 1 FROM task_runs r WHERE r.task_id = t.id AND r.status = 'running')"):
        out.append({"key": f"stuck:{t['id']}", "level": "warn", "link": f"/tasks/{t['id']}",
                    "text": f"Diproses lebih dari 24 jam tanpa kabar: {t['title']} ({t['agent'] or 'tanpa PIC'})"})
    for ap in con.execute(
            "SELECT id, title FROM approvals WHERE status = 'pending' AND created_at < datetime('now', '-24 hours')"):
        out.append({"key": f"approval:{ap['id']}", "level": "warn", "link": f"/approvals/{ap['id']}",
                    "text": f"Persetujuan menunggu lebih dari 24 jam: {ap['title']}"})
    for r in con.execute(
            "SELECT r.id, r.task_id, r.status, r.output, t.title, t.status AS task_status FROM task_runs r"
            " JOIN tasks t ON t.id = r.task_id WHERE r.finished_at > datetime('now', '-7 days')"
            " AND r.id = (SELECT MAX(id) FROM task_runs x WHERE x.task_id = r.task_id)"):
        if r["status"] == "failed" and r["task_status"] != "done":
            out.append({"key": f"runfail:{r['id']}", "level": "warn", "link": f"/tasks/{r['task_id']}",
                        "text": f"Pengerjaan Claude gagal: {r['title']}"})
        if r["status"] == "done" and PAID_HINT.search(r["output"] or ""):
            out.append({"key": f"paid:{r['id']}", "level": "bad", "link": f"/tasks/{r['task_id']}",
                        "text": f"Hasil kerja memuat alamat/kunci API berbayar (tidak dijalankan; jangan dipakai tanpa persetujuan Anda): {r['title']}"})
    last = con.execute("SELECT id, details FROM audit_log WHERE action = 'cost_check' ORDER BY id DESC LIMIT 1").fetchone()
    if last and '"ok":false' in last["details"]:
        out.append({"key": f"cost:{last['id']}", "level": "bad", "link": "/",
                    "text": "Pemeriksaan biaya terakhir menemukan masalah (API berbayar/tagihan)"})
    # Tugas tertunda karena batas sesi: informasi saja (sudah dilaporkan saat ditunda), bukan kegagalan.
    for m in con.execute(
            "SELECT m.task_id, m.resume_after, t.title FROM task_memory m JOIN tasks t ON t.id = m.task_id"
            " WHERE m.resume_after IS NOT NULL AND t.status IN ('queued', 'in_progress')"):
        out.append({"key": f"paused:{m['task_id']}", "level": "info", "link": f"/tasks/{m['task_id']}",
                    "text": f"Ditunda (batas sesi Claude): {m['title']} — lanjut otomatis "
                            f"{s.fmt_dt(m['resume_after'], utc=False)}"})
    return out


def due_resumes(con, now):
    """Tugas tertunda yang jam reset-nya sudah lewat dan tidak sedang dikerjakan."""
    return [r[0] for r in con.execute(
        "SELECT m.task_id FROM task_memory m JOIN tasks t ON t.id = m.task_id"
        " WHERE m.resume_after IS NOT NULL AND m.resume_after <= ? AND t.status IN ('queued', 'in_progress')"
        " AND NOT EXISTS (SELECT 1 FROM task_runs r WHERE r.task_id = m.task_id AND r.status = 'running')",
        (now.strftime("%Y-%m-%dT%H:%M"),))]


def resume_paused(db_path, now=None):
    """Lanjutkan tugas tertunda. Bila batas masih habis, CLI menolak cepat (tanpa kuota) dan tugas ditunda lagi."""
    import agent_runner  # lokal: hindari import melingkar
    now = now or datetime.now()
    con = s.connect(db_path)
    try:
        resumed = 0
        for task_id in due_resumes(con, now):
            retry = (now + timedelta(minutes=agent_runner.RETRY_MINUTES)).strftime("%Y-%m-%dT%H:%M")
            with con:   # cegah dobel bila percobaan ini tidak berjalan
                con.execute("UPDATE task_memory SET resume_after = ? WHERE task_id = ?", (retry, task_id))
            ok, _ = agent_runner.begin_task_run(db_path, con, task_id, None)
            resumed += ok
        return resumed
    finally:
        con.close()


def progress(con):
    rows = dict(con.execute(
        "SELECT status, COUNT(*) FROM tasks WHERE status IN ('queued', 'in_progress', 'waiting_approval')"
        " OR date(finished_at, 'localtime') = date('now', 'localtime') GROUP BY status").fetchall())
    return {k: rows.get(k, 0) for k in s.STATUS_LABELS}


def _flagged(con, key):
    return con.execute("SELECT 1 FROM audit_log WHERE action = 'supervisor_flag' AND entity_id = ?",
                       (key,)).fetchone() is not None


def _report(con, key, text, link, by):
    s.audit(con, None, "supervisor_flag", "supervisor", key, {"text": text, "by": by})
    s.notify(con, s.owner_ids(con), "activity", f"{by}: {text}", link)


def review(db_path, now=None):
    """Satu putaran pengawasan; dipanggil penjadwal tiap 30 detik. Mengembalikan jumlah laporan baru."""
    now = now or datetime.now()
    con = s.connect(db_path)
    try:
        with con:
            by = team_label(con)
            new = [f for f in findings(con, now) if f["level"] != "info" and not _flagged(con, f["key"])]
            for f in new:
                _report(con, f["key"], f["text"], f["link"], by)
            digest = f"digest:{now.date().isoformat()}"
            if now.hour >= DIGEST_HOUR and not _flagged(con, digest):
                p = progress(con)
                _report(con, digest, (
                    f"Laporan progres hari ini — selesai {p['done']}, diproses {p['in_progress']}, "
                    f"menunggu {p['queued']}, perlu persetujuan {p['waiting_approval']}, gagal {p['failed']}"),
                    "/reports", by)
                new.append(digest)
            return len(new)
    finally:
        con.close()
