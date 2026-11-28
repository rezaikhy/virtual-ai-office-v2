"""Agen mengerjakan tugas lewat Claude Code CLI yang login dengan akun langganan (Pro) pengguna.

Tidak ada API key dan tidak ada tagihan tambahan: pemakaian masuk ke kuota langganan.
Pengaman biaya:
- variabel lingkungan yang bisa mengalihkan ke API berbayar dihapus dari proses CLI;
- pengerjaan ditolak bila CLI tidak login dengan akun langganan (mis. login API key);
- CLI dijalankan tanpa tool apa pun, di folder kosong, tanpa MCP/plugin proyek.
"""
import json
import os
import re
import shutil
import subprocess
import threading
import time
from pathlib import Path

import services as s

BASE_DIR = Path(__file__).resolve().parent
WORKDIR = BASE_DIR / "instance" / "agent_workspace"
MODEL_ALIAS = {"low": "haiku", "medium": "sonnet", "high": "opus"}
TIMEOUT_SECONDS = 900
# Variabel yang membuat CLI memakai API key/penyedia berbayar, bukan akun langganan.
BILLED_ENV = (
    "ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_BASE_URL",
    "CLAUDE_CODE_USE_BEDROCK", "CLAUDE_CODE_USE_VERTEX", "CLAUDE_CODE_USE_FOUNDRY",
)
SUBSCRIPTION_AUTH = ("claude.ai", "claudeai", "oauth", "subscription")

_lock = threading.Lock()
_auth_cache = {"at": 0.0, "value": None}


def _env():
    return {k: v for k, v in os.environ.items() if k not in BILLED_ENV}


def cli_path():
    return shutil.which("claude")


def cli_auth_status():
    """Isi `claude auth status` (dict), atau None bila CLI tidak ada. Lokal, tidak memakai kuota."""
    exe = cli_path()
    if not exe:
        return None
    try:
        out = subprocess.run([exe, "auth", "status"], capture_output=True, text=True,
                             encoding="utf-8", timeout=30, env=_env())
        return json.loads(out.stdout or "{}")
    except (subprocess.SubprocessError, ValueError, OSError):
        return {}


def is_subscription(info):
    method = str((info or {}).get("authMethod", "")).lower()
    return (info or {}).get("apiProvider") == "firstParty" and any(k in method for k in SUBSCRIPTION_AUTH)


def auth_check(force=False):
    """(boleh_jalan, pesan). Hasil disimpan 60 detik agar halaman tidak lambat."""
    if not force and _auth_cache["value"] and time.time() - _auth_cache["at"] < 60:
        return _auth_cache["value"]
    info = cli_auth_status()
    if info is None:
        result = (False, "Claude Code CLI tidak ditemukan di komputer ini.")
    else:
        method = str(info.get("authMethod", "")).lower()
        if not info.get("loggedIn"):
            result = (False, "Claude Code CLI belum login. Jalankan `claude auth login` dan pilih akun Claude (Pro).")
        elif not is_subscription(info):
            result = (False, f"Claude Code CLI login dengan metode '{method or '?'}', bukan akun langganan. "
                             "Pengerjaan diblokir agar tidak ada tagihan API.")
        else:
            result = (True, "Siap: memakai akun langganan Claude Anda (tanpa biaya tambahan).")
    _auth_cache.update(at=time.time(), value=result)
    return result


SKILLS_DIR = BASE_DIR / "agent_skills"
SLUG_RE = re.compile(r"^[a-z0-9-]+$")


def load_skills(dept_slug):
    """Skill divisi = file instruksi agent_skills/<slug>/*.md (tanpa tool/akses file tambahan)."""
    if not dept_slug or not SLUG_RE.match(dept_slug):
        return []
    skills = []
    for path in sorted((SKILLS_DIR / dept_slug).glob("*.md")):
        text = path.read_text(encoding="utf-8")
        name, desc, body = path.stem, "", text
        meta = re.match(r"^---\n(.*?)\n---\n?(.*)$", text, re.S)
        if meta:
            body = meta.group(2)
            for line in meta.group(1).splitlines():
                key, _, value = line.partition(":")
                if key.strip() == "name":
                    name = value.strip()
                elif key.strip() == "description":
                    desc = value.strip()
        skills.append({"name": name, "description": desc, "body": body.strip()})
    return skills


def skills_block(dept_slug):
    skills = load_skills(dept_slug)
    if not skills:
        return ""
    parts = ["\nSkill yang wajib Anda terapkan (dari divisi Anda):"]
    parts += [f"\n### Skill: {sk['name']}\n{sk['body']}" for sk in skills]
    return "\n".join(parts) + "\n"


def build_prompt(task, agent_name, agent_title, dept_name, dept_slug=None):
    return (
        f"Anda adalah {agent_name or 'agen'}"
        f"{', ' + agent_title if agent_title else ''} di departemen {dept_name} "
        "pada sebuah kantor virtual. Kerjakan tugas berikut sampai tuntas dan berikan hasil akhirnya "
        "langsung (bukan rencana), dalam Bahasa Indonesia, rapi dengan Markdown singkat. "
        "Anda tidak punya akses file, internet, atau tool; jika butuh data yang tidak tersedia, "
        "tulis asumsi Anda dengan jelas.\n"
        f"{skills_block(dept_slug)}\n"
        f"Judul tugas: {task['title']}\n"
        f"Prioritas: {s.PRIORITY_LABELS.get(task['priority'], task['priority'])}\n"
        f"Deskripsi:\n{task['description'] or '-'}\n"
    )


def call_claude(prompt, difficulty):
    """Jalankan CLI satu kali. Mengembalikan (berhasil, teks)."""
    exe = cli_path()
    if not exe:
        return False, "Claude Code CLI tidak ditemukan."
    WORKDIR.mkdir(parents=True, exist_ok=True)
    cmd = [exe, "-p", "--model", MODEL_ALIAS[difficulty], "--tools", "", "--strict-mcp-config",
           "--setting-sources", "project", "--no-session-persistence", "--output-format", "json"]
    try:
        proc = subprocess.run(cmd, input=prompt, capture_output=True, text=True, encoding="utf-8",
                              timeout=TIMEOUT_SECONDS, cwd=WORKDIR, env=_env())
    except subprocess.TimeoutExpired:
        return False, f"Melebihi batas waktu {TIMEOUT_SECONDS // 60} menit."
    except OSError as exc:
        return False, f"Gagal menjalankan Claude Code CLI: {exc}"
    try:
        data = json.loads(proc.stdout)
    except ValueError:
        return False, (proc.stderr or proc.stdout or "Keluaran CLI tidak dikenali.")[:800]
    text = str(data.get("result") or "")
    if data.get("is_error") or not text.strip():
        return False, (text or "Claude tidak mengembalikan hasil.")[:800]
    return True, text


TASK_RUN_SQL = """
    SELECT t.*, d.name AS dept_name, d.slug AS dept_slug, a.name AS agent_name, a.title AS agent_title, a.user_id AS agent_user_id
    FROM tasks t JOIN departments d ON d.id = t.department_id
    LEFT JOIN agents a ON a.id = t.agent_id
    WHERE t.id = ?
"""


def begin_task_run(db_path, con, task_id, actor_id):
    """Mulai pengerjaan tugas oleh Claude (dipakai tombol manual & tugas rutin otomatis).

    Pemanggil sudah memeriksa hak akses. Mengembalikan (berhasil, pesan).
    """
    task = con.execute(TASK_RUN_SQL, (task_id,)).fetchone()
    if task is None:
        return False, "Tugas tidak ditemukan."
    if task["status"] not in ("queued", "in_progress"):
        return False, "Hanya tugas yang menunggu atau sedang diproses yang bisa dikerjakan Claude."
    ok, msg = auth_check(force=True)
    if not ok:
        return False, msg
    expire_stale(con)
    if con.execute("SELECT 1 FROM task_runs WHERE task_id = ? AND status = 'running'", (task_id,)).fetchone():
        return False, "Tugas ini sedang dikerjakan Claude. Tunggu sampai selesai."
    model = s.DIFFICULTY[task["difficulty"]]["model"]
    with con:
        run_id = con.execute(
            "INSERT INTO task_runs (task_id, difficulty, model, started_by) VALUES (?, ?, ?, ?)",
            (task_id, task["difficulty"], model, actor_id),
        ).lastrowid
        if task["status"] == "queued":
            con.execute("UPDATE tasks SET status = 'in_progress', started_at = COALESCE(started_at, CURRENT_TIMESTAMP),"
                        " updated_at = CURRENT_TIMESTAMP WHERE id = ?", (task_id,))
            s.audit(con, actor_id, "task_status", "task", task_id,
                    {"title": task["title"], "old": "queued", "new": "in_progress"})
        s.audit(con, actor_id, "agent_run_started", "task", task_id,
                {"title": task["title"], "run_id": run_id, "model": model})
        notify_ids = set(s.owner_ids(con)) | {task["agent_user_id"], actor_id}
    prompt = build_prompt(task, task["agent_name"], task["agent_title"] or "", task["dept_name"], task["dept_slug"])
    start(db_path, run_id, task_id, prompt, task["difficulty"], actor_id, notify_ids - {None}, f"/tasks/{task_id}")
    return True, f"{task['agent_name'] or 'Agen'} mulai mengerjakan dengan {model}."


def expire_stale(con):
    """Tandai gagal pengerjaan/chat yang macet (mis. server dimatikan saat berjalan)."""
    con.execute(
        "UPDATE agent_messages SET status = 'failed', content = 'Terhenti (server dimatikan atau macet).'"
        " WHERE status = 'pending' AND created_at < datetime('now', ?)",
        (f"-{TIMEOUT_SECONDS + 120} seconds",),
    )
    con.execute(
        "UPDATE task_runs SET status = 'failed', error = 'Terhenti (server dimatikan atau macet).',"
        " finished_at = CURRENT_TIMESTAMP WHERE status = 'running'"
        " AND started_at < datetime('now', ?)",
        (f"-{TIMEOUT_SECONDS + 120} seconds",),
    )


def chat_prompt(agent, dept_name, history, tasks=(), extra=(), dept_slug=None):
    task_lines = [
        f"- {t['title']}: {s.STATUS_LABELS[t['status']]}, progres {t['progress']}%"
        f"{', deadline ' + s.fmt_dt(t['deadline'], utc=False) if t['deadline'] else ''}"
        for t in tasks
    ] or ["- (tidak ada tugas aktif)"]
    lines = [
        f"Anda adalah {agent['name']}, {agent['title'] or 'agen'} di departemen {dept_name} "
        "pada kantor virtual milik Owner.",
        f"Tanggung jawab Anda: {agent['description'] or '-'}",
        "Tugas aktif Anda menurut sistem (data nyata, jangan mengarang angka lain):",
        *task_lines,
        *extra,
        skills_block(dept_slug),
        "Balas pesan terakhir Owner secara singkat, ramah, dan profesional dalam Bahasa Indonesia, "
        "sesuai peran Anda. Anda tidak bisa menjalankan tindakan di sistem atau mengakses file/internet; "
        "jika Owner ingin pekerjaan dikerjakan, sarankan memakai tombol 'Berikan Tugas'.",
        "", "Percakapan:",
    ]
    for m in history:
        lines.append(f"{'Owner' if m['role'] == 'user' else agent['name']}: {m['content']}")
    lines.append(f"{agent['name']}:")
    return "\n".join(lines)


def start_chat(db_path, reply_id, prompt):
    """Balasan chat agen dengan Claude Haiku (paling hemat kuota), di thread latar."""
    def work():
        with _lock:
            ok, text = call_claude(prompt, "low")
        con = s.connect(db_path)
        try:
            with con:
                con.execute("UPDATE agent_messages SET content = ?, status = ? WHERE id = ?",
                            (text, "done" if ok else "failed", reply_id))
        finally:
            con.close()

    threading.Thread(target=work, daemon=True, name=f"agent-chat-{reply_id}").start()


def start(db_path, run_id, task_id, prompt, difficulty, actor_id, notify_ids, link):
    """Jalankan di thread latar agar halaman tidak menunggu."""
    def work():
        with _lock:  # satu pengerjaan sekaligus, menjaga kuota langganan
            ok, text = call_claude(prompt, difficulty)
        con = s.connect(db_path)
        try:
            with con:
                con.execute(
                    "UPDATE task_runs SET status = ?, output = ?, error = ?, finished_at = CURRENT_TIMESTAMP"
                    " WHERE id = ?",
                    ("done" if ok else "failed", text if ok else "", "" if ok else text, run_id),
                )
                title = con.execute("SELECT title FROM tasks WHERE id = ?", (task_id,)).fetchone()["title"]
                s.audit(con, actor_id, "agent_run_finished", "task", task_id, {
                    "title": title, "run_id": run_id, "ok": ok,
                    "model": s.DIFFICULTY[difficulty]["model"],
                })
                import supervisor  # lokal: hindari import melingkar (supervisor -> cost_guard -> agent_runner)
                s.notify(con, notify_ids, "task",
                         f"{supervisor.team_label(con)} meneruskan {'hasil' if ok else 'kegagalan'} "
                         f"{s.DIFFICULTY[difficulty]['model']}: {title}", link)
        finally:
            con.close()

    threading.Thread(target=work, daemon=True, name=f"task-run-{run_id}").start()
