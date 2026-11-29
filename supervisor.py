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


CHECK_AFTER_SECONDS = 20     # Zahra berjalan ke mejanya dulu, lalu mengecek tugas masuk
BRIEFING_SECONDS = 45        # rapat singkat di Ruang Meeting sebelum agen divisi mulai
# Pemilihan divisi oleh Zahra: aturan kata kunci lokal (tanpa Claude/kuota). Skor tertinggi menang.
DEPT_KEYWORDS = {
    "content": ("youtube", "video", "konten", "content", "sosial media", "media sosial", "instagram", "tiktok",
                "artikel", "caption", "naskah", "thumbnail", "shorts", "posting"),
    "research": ("riset", "research", "kompetitor", "pasar", "survei"),
    "data": ("data", "dataset", "statistik", "dashboard"),
    "finance": ("anggaran", "keuangan", "budget", "invoice", "pengeluaran", "tagihan"),
    "software": ("aplikasi", "kode", "bug", "website", "software", "fitur"),
    "freelance": ("freelance", "lowongan", "karier", "cv", "proyek lepas"),
    "opportunity": ("peluang", "kemitraan", "tender"),
    "investment": ("investasi", "saham", "aset", "kripto", "reksa dana"),
    "qa": ("review", "qa", "periksa kualitas"),
}


def pick_department(con, text):
    text = (text or "").lower()
    scores = {slug: sum(1 for k in kws if re.search(rf"\b{re.escape(k)}\b", text))
              for slug, kws in DEPT_KEYWORDS.items()}
    slug = max(scores, key=scores.get)   # seri: urutan DEPT_KEYWORDS
    if not scores[slug]:
        return None
    return con.execute("SELECT id, slug, name FROM departments WHERE slug = ? AND kind = 'department'",
                       (slug,)).fetchone()


# Jabatan yang cocok untuk tiap tahap (dicocokkan ke judul jabatan agen, huruf kecil).
STAGE_ROLES = {
    "riset": ("strategist", "research", "analyst", "riset"),
    "produksi": ("producer", "creative", "writer", "editor", "designer", "developer"),
    "posting": ("specialist", "producer", "social", "publish", "creative"),
    "analisa": ("analyst", "strategist", "data", "research"),
}


def pick_lead(con, dept_id):
    """Team Lead divisi (jabatan memuat 'Lead'): pengawas tugas dari Zahra, tidak mengerjakan sendiri."""
    return con.execute("SELECT id, name, title FROM agents WHERE department_id = ? AND is_active = 1"
                       " AND title LIKE '%Lead%' ORDER BY id LIMIT 1", (dept_id,)).fetchone()


def pick_worker(con, dept_id, stage=None, exclude=None):
    """Anggota (bukan Lead) yang jabatannya paling cocok dengan tahap; seri: bukan pekerja tahap sebelumnya,
    lalu tugas aktif paling sedikit. Divisi tanpa anggota lain: Lead sendiri."""
    rows = con.execute(
        "SELECT a.id, a.name, a.title, (SELECT COUNT(*) FROM tasks t WHERE t.agent_id = a.id"
        "   AND t.status IN ('queued', 'in_progress', 'waiting_approval')) AS load"
        " FROM agents a WHERE a.department_id = ? AND a.is_active = 1", (dept_id,)).fetchall()
    staff = [r for r in rows if "lead" not in (r["title"] or "").lower()] or rows
    if not staff:
        return None
    roles = STAGE_ROLES.get(stage, ())
    fit = lambda r: sum(k in (r["title"] or "").lower() for k in roles)  # noqa: E731
    return min(staff, key=lambda r: (-fit(r), r["id"] == exclude, r["load"], r["id"]))


def dispatch(db_path):
    """Tugas untuk Zahra: dicek -> didelegasikan ke agen divisi terkait -> dimulai setelah briefing."""
    import agent_runner  # lokal: hindari import melingkar
    con = s.connect(db_path)
    try:
        boss = supervisors(con)
        if not boss:
            return 0
        boss = boss[0]
        with con:
            for t in con.execute(
                    "SELECT id, title, description, department_id, stage FROM tasks WHERE agent_id = ? AND status = 'queued'"
                    " AND checked_at IS NULL AND created_at <= datetime('now', ?)",
                    (boss["id"], f"-{CHECK_AFTER_SECONDS} seconds")).fetchall():
                dept = pick_department(con, f"{t['title']} {t['description']}")
                agent = pick_worker(con, dept["id"], t["stage"]) if dept else None
                if agent:
                    lead = pick_lead(con, dept["id"])
                    con.execute("UPDATE tasks SET department_id = ?, agent_id = ?, coordinator_id = ?, lead_id = ?,"
                                " checked_at = CURRENT_TIMESTAMP, updated_at = CURRENT_TIMESTAMP WHERE id = ?",
                                (dept["id"], agent["id"], boss["id"], lead["id"] if lead else None, t["id"]))
                    via = f"{lead['name']} (Lead {dept['name']}), dikerjakan " if lead and lead["id"] != agent["id"] else ""
                    text = (f"mengecek tugas {t['title']} dan meneruskan ke {via}{agent['name']}"
                            f" ({agent['title'] or dept['name']})")
                else:   # tidak ada divisi yang cocok: Zahra mengerjakan sendiri
                    con.execute("UPDATE tasks SET coordinator_id = ?, checked_at = CURRENT_TIMESTAMP,"
                                " updated_at = CURRENT_TIMESTAMP WHERE id = ?", (boss["id"], t["id"]))
                    text = f"mengecek tugas {t['title']} dan mengerjakannya sendiri"
                s.audit(con, None, "task_delegated", "task", t["id"],
                        {"title": t["title"], "agent": agent["name"] if agent else boss["name"]})
                s.notify(con, s.owner_ids(con), "task", f"{boss['name']} {text}", f"/tasks/{t['id']}")
        due = [r[0] for r in con.execute(
            "SELECT id FROM tasks WHERE coordinator_id = ? AND status = 'queued' AND started_at IS NULL"
            " AND checked_at <= datetime('now', ?)", (boss["id"], f"-{BRIEFING_SECONDS} seconds"))]
        return sum(agent_runner.begin_task_run(db_path, con, tid, None)[0] for tid in due)
    finally:
        con.close()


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
