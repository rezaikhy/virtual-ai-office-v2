import json
import os
import re
import sqlite3
import threading
from datetime import date, datetime, timedelta
from functools import wraps
from pathlib import Path

from dotenv import load_dotenv
from flask import (
    Flask, abort, flash, g, jsonify, redirect, render_template, request,
    session, url_for,
)
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address
from flask_wtf.csrf import CSRFProtect
from werkzeug.security import check_password_hash, generate_password_hash

import agent_runner
import cost_guard
import scheduler
import services as s
import supervisor
from migrate import BACKUP_DIR, backup_database

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")

secret_key = os.getenv("SECRET_KEY")
if not secret_key or len(secret_key) < 32:
    raise RuntimeError("SECRET_KEY belum tersedia atau tidak valid.")

DATABASE_PATH = Path(os.getenv("OFFICE_DB_PATH") or BASE_DIR / "instance" / "office_v2.db")
# Mode akses jarak jauh (di belakang Tailscale Serve/HTTPS): debug mati, cookie hanya via HTTPS.
PUBLIC_MODE = os.getenv("OFFICE_REMOTE") == "1"
DEBUG_MODE = not PUBLIC_MODE and os.getenv("OFFICE_DEBUG", "1") == "1"

app = Flask(__name__)
app.config.update(
    SECRET_KEY=secret_key,
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    SESSION_COOKIE_SECURE=PUBLIC_MODE,  # lokal: HTTP; jarak jauh: hanya HTTPS
    PREFERRED_URL_SCHEME="https" if PUBLIC_MODE else "http",
    PERMANENT_SESSION_LIFETIME=timedelta(minutes=30),
    WTF_CSRF_ENABLED=True,
    MAX_CONTENT_LENGTH=1 * 1024 * 1024,
)

csrf = CSRFProtect(app)
limiter = Limiter(
    get_remote_address,
    app=app,
    default_limits=[],
    storage_uri="memory://",
)

if PUBLIC_MODE:
    # Aplikasi tetap hanya mendengar di 127.0.0.1; satu-satunya proxy di depannya adalah Tailscale Serve,
    # jadi header X-Forwarded-* darinya bisa dipercaya (IP asli untuk pembatas login, skema https).
    from werkzeug.middleware.proxy_fix import ProxyFix
    app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)

PUBLIC_ENDPOINTS = {"login", "login_post", "static", "health", "favicon", "service_worker"}


def get_db():
    con = s.connect(DATABASE_PATH)
    g.setdefault("_dbs", []).append(con)  # ditutup otomatis di akhir request
    return con


@app.teardown_appcontext
def close_dbs(_exc):
    for con in g.pop("_dbs", []):
        con.close()


@app.after_request
def add_security_headers(response):
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["Cache-Control"] = "no-store"
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; img-src 'self' data:; style-src 'self'; "
        "script-src 'self'; object-src 'none'; base-uri 'self'; "
        "form-action 'self'; frame-ancestors 'none'"
    )
    if PUBLIC_MODE:
        response.headers["Strict-Transport-Security"] = "max-age=31536000"
    return response


# ---------------------------------------------------------------- auth
def get_user_by_username(username):
    try:
        with get_db() as con:
            return con.execute(
                "SELECT id, username, password_hash, role, is_active FROM users WHERE username = ?",
                (username,),
            ).fetchone()
    except sqlite3.Error:
        app.logger.exception("Kesalahan saat mengakses database pengguna.")
        return None


def record_login_audit(user_id, action, details):
    try:
        with get_db() as con:
            con.execute(
                "INSERT INTO audit_log (actor_id, action, entity_type, entity_id, details)"
                " VALUES (?, ?, 'user', ?, ?)",
                (user_id, action, str(user_id), details),
            )
    except sqlite3.Error:
        app.logger.exception("Gagal mencatat audit login.")


def get_current_active_user():
    user_id = session.get("user_id")
    if user_id is None:
        return None
    try:
        with get_db() as con:
            return con.execute(
                """
                SELECT u.id, u.username, u.role, u.is_active, a.id AS agent_id
                FROM users u LEFT JOIN agents a ON a.user_id = u.id
                WHERE u.id = ?
                """,
                (user_id,),
            ).fetchone()
    except sqlite3.Error:
        app.logger.exception("Gagal memvalidasi sesi pengguna.")
        return None


@app.before_request
def require_login():
    g.user = None
    if request.endpoint in PUBLIC_ENDPOINTS or request.endpoint is None:
        return None
    user = get_current_active_user()
    if user is None or not user["is_active"]:
        session.clear()
        if request.path.startswith("/api/") or request.method != "GET":
            abort(401)
        return redirect(url_for("login"))
    g.user = user
    g.is_owner = user["role"] == "owner"
    return None


def owner_required(view):
    @wraps(view)
    def wrapper(*args, **kwargs):
        if not g.is_owner:
            abort(403)
        return view(*args, **kwargs)
    return wrapper


@app.context_processor
def inject_globals():
    if not g.get("user"):
        return {"prefs": {"theme": "light", "refresh_seconds": 0}}
    with get_db() as con:
        unread, last_notif = con.execute(
            "SELECT COUNT(*) FILTER (WHERE is_read = 0), COALESCE(MAX(id), 0) FROM notifications WHERE user_id = ?",
            (g.user["id"],),
        ).fetchone()
        prefs = con.execute(
            "SELECT theme, refresh_seconds FROM user_settings WHERE user_id = ?",
            (g.user["id"],),
        ).fetchone()
    return {
        "current_user": g.user,
        "is_owner": g.is_owner,
        "unread_count": unread,
        "last_notif_id": last_notif,
        "prefs": prefs or {"theme": "light", "refresh_seconds": 60},
        "today_long": s.long_date(datetime.now()),
        "S": s,
    }


app.jinja_env.filters["dt"] = s.fmt_dt
app.jinja_env.filters["local_dt"] = lambda v: s.fmt_dt(v, utc=False)


@app.errorhandler(400)
@app.errorhandler(401)
@app.errorhandler(403)
@app.errorhandler(404)
@app.errorhandler(500)
def handle_error(err):
    code = getattr(err, "code", 500)
    if request.path.startswith("/api/"):
        return jsonify({"error": code}), code
    messages = {
        400: "Permintaan tidak valid.",
        401: "Sesi berakhir. Silakan masuk kembali.",
        403: "Anda tidak memiliki akses ke halaman ini.",
        404: "Halaman atau data tidak ditemukan.",
        500: "Terjadi kesalahan pada server.",
    }
    return render_template("error.html", code=code, message=messages.get(code, "Kesalahan.")), code


@app.get("/login")
def login():
    if get_current_active_user():
        return redirect(url_for("index"))
    return render_template("login.html", error=None)


@app.post("/login")
@limiter.limit("5 per minute")
def login_post():
    username = request.form.get("username", "").strip()
    password = request.form.get("password", "")

    if not username or not password or len(username) > 80:
        return render_template("login.html", error="Username atau password tidak valid."), 400

    user = get_user_by_username(username)
    password_ok = False
    if user is not None:
        try:
            password_ok = check_password_hash(user["password_hash"], password)
        except (ValueError, TypeError):
            password_ok = False

    if user is None or not password_ok or not user["is_active"]:
        record_login_audit(
            user["id"] if user is not None else None,
            "login_failed",
            '{"reason":"invalid_credentials"}',
        )
        return render_template("login.html", error="Username atau password salah."), 401

    session.clear()
    session["user_id"] = user["id"]
    session["username"] = user["username"]
    session["role"] = user["role"]
    session.permanent = True

    record_login_audit(user["id"], "login_success", '{"method":"password"}')
    return redirect(url_for("index"))


@app.post("/logout")
def logout():
    record_login_audit(g.user["id"], "logout", '{"method":"user_action"}')
    session.clear()
    return redirect(url_for("login"))


# ---------------------------------------------------------------- helpers
def form_value(name, max_len, required=False, label=None):
    value = request.form.get(name, "").strip()
    if required and not value:
        raise ValueError(f"{label or name} wajib diisi.")
    if len(value) > max_len:
        raise ValueError(f"{label or name} maksimal {max_len} karakter.")
    return value


def form_int(name):
    try:
        return int(request.form.get(name, ""))
    except ValueError:
        return None


def task_scope_sql():
    """Agent hanya boleh melihat tugas yang ditugaskan ke profil agennya."""
    if g.is_owner:
        return "1 = 1", ()
    return "t.agent_id = ?", (g.user["agent_id"] or -1,)


def load_task(con, task_id):
    scope, params = task_scope_sql()
    task = con.execute(
        f"""
        SELECT t.*, d.name AS dept_name, d.color AS dept_color, a.name AS agent_name, a.title AS agent_title,
               a.user_id AS agent_user_id, u.username AS creator, l.name AS lead_name, z.name AS coordinator_name
        FROM tasks t JOIN departments d ON d.id = t.department_id
        LEFT JOIN agents a ON a.id = t.agent_id
        LEFT JOIN agents l ON l.id = t.lead_id
        LEFT JOIN agents z ON z.id = t.coordinator_id
        LEFT JOIN users u ON u.id = t.created_by
        WHERE t.id = ? AND {scope}
        """,
        (task_id, *params),
    ).fetchone()
    if task is None:
        abort(404)
    return task


def agents_with_status(con, where="1 = 1", params=()):
    rows = con.execute(f"{s.AGENT_SELECT} WHERE {where} ORDER BY d.id, a.name", params).fetchall()
    return [dict(r, status=s.agent_status(r), initials=s.initials(r["name"])) for r in rows]


def recent_activity(con, limit=8, where="1 = 1", params=()):
    rows = con.execute(
        f"{s.ACTIVITY_SQL} AND {where} ORDER BY l.id DESC LIMIT ?", (*params, limit)
    ).fetchall()
    return [s.describe_activity(r) for r in rows]


def last_backup():
    files = sorted(BACKUP_DIR.glob("*.db"), key=lambda p: p.stat().st_mtime, reverse=True)
    return files[0] if files else None


# ---------------------------------------------------------------- dashboard
def dashboard_kpi(con):
    scope, params = task_scope_sql()
    counts = dict(con.execute(
        f"SELECT status, COUNT(*) FROM tasks t WHERE {scope} GROUP BY status", params
    ).fetchall())
    backup = last_backup()
    return {
        "active": sum(counts.get(k, 0) for k in s.ACTIVE_STATUSES),
        "total": sum(counts.values()),
        "pending_approvals": con.execute(
            "SELECT COUNT(*) FROM approvals WHERE status = 'pending'").fetchone()[0],
        "failed": counts.get("failed", 0),
        "active_agents": con.execute(
            "SELECT COUNT(*) FROM agents WHERE is_active = 1").fetchone()[0],
        "backup_time": datetime.fromtimestamp(backup.stat().st_mtime) if backup else None,
    }


@app.get("/")
def index():
    with get_db() as con:
        kpi = dashboard_kpi(con)
        agents = agents_with_status(con)
        scope, params = task_scope_sql()
        queue = con.execute(
            f"""
            SELECT t.*, d.name AS dept_name, d.color AS dept_color, a.name AS agent_name
            FROM tasks t JOIN departments d ON d.id = t.department_id
            LEFT JOIN agents a ON a.id = t.agent_id
            WHERE {scope}
            ORDER BY CASE t.status WHEN 'in_progress' THEN 0 WHEN 'waiting_approval' THEN 1
                     WHEN 'queued' THEN 2 WHEN 'failed' THEN 3 ELSE 4 END, t.id DESC
            LIMIT 8
            """,
            params,
        ).fetchall()
        activities = recent_activity(con, 6) if g.is_owner else recent_activity(
            con, 6, "l.entity_type = 'task' AND l.entity_id IN (SELECT CAST(id AS TEXT) FROM tasks WHERE agent_id = ?)",
            (g.user["agent_id"] or -1,))

        # Agen untuk kartu "Detail Agen": profil sendiri (Agent) atau agen yang paling sibuk.
        focus = None
        if not g.is_owner:
            focus = next((a for a in agents if a["id"] == g.user["agent_id"]), None)
        else:
            order = {"working": 0, "waiting": 1, "idle": 2, "offline": 3}
            focus = min(agents, key=lambda a: order[a["status"]], default=None)
        focus_detail = agent_summary(con, focus) if focus else None
        guard = last_cost_check(con) if g.is_owner else None
        guard_by = guard_agent(con) if g.is_owner else None
        watch = {"team": supervisor.team_label(con), "findings": supervisor.findings(con),
                 "progress": supervisor.progress(con)} if g.is_owner else None

    dept_rank = {}
    for a in agents:
        if a["is_active"]:
            dept_rank.setdefault((a["dept_name"], a["dept_color"]), []).append(a)
    dept_rank = sorted(dept_rank.items(), key=lambda kv: -len(kv[1]))[:5]

    now = datetime.now()
    return render_template(
        "dashboard.html", kpi=kpi, queue=queue, activities=activities,
        dept_rank=dept_rank, focus=focus, focus_detail=focus_detail,
        greeting=s.greeting(now.hour), guard=guard, guard_by=guard_by, watch=watch,
    )


def agent_summary(con, agent):
    current = con.execute(
        "SELECT * FROM tasks WHERE agent_id = ? AND status IN ('in_progress', 'waiting_approval')"
        " ORDER BY status = 'in_progress' DESC, updated_at DESC LIMIT 1",
        (agent["id"],),
    ).fetchone()
    queued = con.execute(
        "SELECT COUNT(*) FROM tasks WHERE agent_id = ? AND status = 'queued'", (agent["id"],)
    ).fetchone()[0]
    done_today = con.execute(
        "SELECT COUNT(*) FROM tasks WHERE agent_id = ? AND status = 'done'"
        " AND date(finished_at, 'localtime') = date('now', 'localtime')",
        (agent["id"],),
    ).fetchone()[0]
    return {"current": current, "queued": queued, "done_today": done_today}


@app.get("/api/office")
def api_office():
    """Data peta kantor: ruangan, agen (dengan status), dan tugas aktif per ruangan."""
    with get_db() as con:
        depts = con.execute("SELECT * FROM departments ORDER BY id").fetchall()
        agents = agents_with_status(con)
        scope, params = task_scope_sql()
        tasks = con.execute(
            f"""
            SELECT t.id, t.title, t.status, t.department_id, t.progress, t.difficulty, a.name AS agent_name
            FROM tasks t LEFT JOIN agents a ON a.id = t.agent_id
            WHERE t.status IN ('queued', 'in_progress', 'waiting_approval') AND {scope}
            ORDER BY t.id DESC
            """,
            params,
        ).fetchall()
        pending = con.execute(
            "SELECT id, title FROM approvals WHERE status = 'pending' ORDER BY id DESC LIMIT 5"
        ).fetchall()
        kpi = dashboard_kpi(con)
        boss_ids = [r["id"] for r in supervisor.supervisors(con)]
        # Tugas dari Zahra, hanya untuk animasi: masuk (penanda di meja) -> briefing bersama tim divisi
        # di Ruang Meeting -> semua kembali ke meja masing-masing selama Claude mengerjakan.
        marks = ",".join("?" * len(boss_ids))
        dispatch = con.execute(
            "SELECT t.id, t.status, t.agent_id, t.coordinator_id, t.lead_id, t.checked_at,"
            " EXISTS (SELECT 1 FROM task_runs r WHERE r.task_id = t.id AND r.status = 'running') AS running,"
            " (SELECT group_concat(a.id) FROM agents a WHERE a.department_id = t.department_id"
            "   AND a.is_active = 1) AS team"
            f" FROM tasks t WHERE t.status IN ('queued', 'in_progress', 'waiting_approval') AND ((t.checked_at IS NULL"
            f" AND t.agent_id IN ({marks})) OR t.coordinator_id IN ({marks}))",
            boss_ids * 2).fetchall() if boss_ids else []

    rooms = []
    for d in depts:
        members = [a for a in agents if a["department_id"] == d["id"]]
        room_tasks = [t for t in tasks if t["department_id"] == d["id"]]
        if d["slug"] == "lounge":
            members = [a for a in agents if a["status"] == "idle"]
        elif d["slug"] == "meeting":
            members = []   # agen yang menunggu persetujuan tetap di mejanya; ruangan ini untuk briefing
            room_tasks = [t for t in tasks if t["status"] == "waiting_approval"]
        rooms.append({
            "id": d["id"], "slug": d["slug"], "name": d["name"], "kind": d["kind"],
            "color": d["color"], "description": d["description"],
            "url": url_for("department_detail", dept_id=d["id"]),
            "active_count": sum(1 for a in members if a["is_active"]),
            "agents": [{
                "id": a["id"], "name": a["name"], "title": a["title"], "initials": a["initials"],
                "status": a["status"], "status_label": s.AGENT_STATUS_LABELS[a["status"]],
                "home": a["dept_slug"], "url": url_for("agent_detail", agent_id=a["id"]),
                "model": s.DIFFICULTY[a["cur_difficulty"]]["model"] if a["cur_difficulty"] else None,
                "is_active": bool(a["is_active"]),
            } for a in members],
            "tasks": [{
                "id": t["id"], "title": t["title"], "status": t["status"],
                "status_label": s.STATUS_LABELS[t["status"]], "agent": t["agent_name"],
                "progress": t["progress"], "url": url_for("task_detail", task_id=t["id"]),
                "model": s.DIFFICULTY[t["difficulty"]]["model"],
            } for t in room_tasks[:6]],
            "task_count": len(room_tasks),
        })
    return jsonify({
        "rooms": rooms,
        "pending_approvals": [dict(p) for p in pending] if g.is_owner else [],
        "dispatch": [{
            "task_id": t["id"], "manager_id": t["coordinator_id"] or t["agent_id"],
            "state": "checked" if t["checked_at"] else "new",
            "phase": ("new" if not t["checked_at"] else "briefing" if t["status"] == "queued"
                      else "waiting" if t["status"] == "waiting_approval" else "working"),
            "lead_id": t["lead_id"],
            "delegate_id": t["agent_id"] if t["checked_at"] and t["agent_id"] != t["coordinator_id"] else None,
            "team_ids": [int(i) for i in (t["team"] or "").split(",")
                         if i and int(i) not in boss_ids] if t["checked_at"] else [],
        } for t in dispatch if not t["checked_at"] or t["status"] == "queued" or t["running"]
            or (t["status"] == "waiting_approval" and t["lead_id"])],   # Lead tetap mengawasi dari mejanya
        "kpi": {k: v for k, v in kpi.items() if k != "backup_time"},
        "generated_at": datetime.now().strftime("%H:%M:%S"),
    })


@app.get("/office")
def office():
    with get_db() as con:
        depts = con.execute(
            "SELECT d.*, (SELECT COUNT(*) FROM agents a WHERE a.department_id = d.id AND a.is_active = 1) AS n_agents"
            " FROM departments d ORDER BY d.id"
        ).fetchall()
    return render_template("office.html", depts=depts)


# ---------------------------------------------------------------- agents & departments
@app.get("/agents")
def agents_page():
    dept_filter = request.args.get("dept", type=int)
    with get_db() as con:
        where, params = ("a.department_id = ?", (dept_filter,)) if dept_filter else ("1 = 1", ())
        agents = agents_with_status(con, where, params)
        depts = con.execute(
            """
            SELECT d.*,
              (SELECT COUNT(*) FROM agents a WHERE a.department_id = d.id) AS n_agents,
              (SELECT COUNT(*) FROM tasks t WHERE t.department_id = d.id
                 AND t.status IN ('queued', 'in_progress', 'waiting_approval')) AS n_active
            FROM departments d ORDER BY d.id
            """
        ).fetchall()
    return render_template("agents.html", agents=agents, depts=depts, dept_filter=dept_filter)


def agent_form_data(con, agent_id=None):
    data = {
        "name": form_value("name", 80, True, "Nama agen"),
        "title": form_value("title", 80, label="Jabatan"),
        "description": form_value("description", 500, label="Deskripsi"),
        "department_id": form_int("department_id"),
        "user_id": form_int("user_id"),
    }
    if not con.execute(
        "SELECT 1 FROM departments WHERE id = ? AND kind = 'department'", (data["department_id"],)
    ).fetchone():
        raise ValueError("Pilih departemen yang valid.")
    if data["user_id"]:
        user = con.execute("SELECT role FROM users WHERE id = ?", (data["user_id"],)).fetchone()
        if user is None or user["role"] != "agent":
            raise ValueError("Akun login harus akun dengan role Agent.")
        taken = con.execute(
            "SELECT 1 FROM agents WHERE user_id = ? AND id != ?", (data["user_id"], agent_id or -1)
        ).fetchone()
        if taken:
            raise ValueError("Akun login tersebut sudah terhubung ke agen lain.")
    else:
        data["user_id"] = None
    return data


def agent_form_choices(con, agent_id=None):
    depts = con.execute("SELECT id, name FROM departments WHERE kind = 'department' ORDER BY id").fetchall()
    users = con.execute(
        "SELECT u.id, u.username FROM users u WHERE u.role = 'agent' AND u.is_active = 1"
        " AND NOT EXISTS (SELECT 1 FROM agents a WHERE a.user_id = u.id AND a.id != ?)",
        (agent_id or -1,),
    ).fetchall()
    return depts, users


@app.route("/agents/new", methods=["GET", "POST"])
@owner_required
def agent_new():
    con = get_db()
    try:
        form = {}
        if request.method == "POST":
            form = request.form
            try:
                data = agent_form_data(con)
                with con:
                    cur = con.execute(
                        "INSERT INTO agents (name, title, description, department_id, user_id)"
                        " VALUES (:name, :title, :description, :department_id, :user_id)", data)
                    s.audit(con, g.user["id"], "agent_created", "agent", cur.lastrowid,
                            {"name": data["name"], "department_id": data["department_id"]})
                flash("Agen berhasil ditambahkan.", "success")
                return redirect(url_for("agent_detail", agent_id=cur.lastrowid))
            except ValueError as exc:
                flash(str(exc), "error")
        depts, users = agent_form_choices(con)
        preset = request.args.get("dept", type=int)
        return render_template("agent_form.html", agent=None, form=form, depts=depts,
                               users=users, preset_dept=preset)
    finally:
        con.close()


@app.get("/agents/<int:agent_id>")
def agent_detail(agent_id):
    with get_db() as con:
        rows = agents_with_status(con, "a.id = ?", (agent_id,))
        if not rows:
            abort(404)
        agent = rows[0]
        own = g.is_owner or g.user["agent_id"] == agent_id
        tasks = con.execute(
            "SELECT t.* FROM tasks t WHERE t.agent_id = ? ORDER BY t.id DESC LIMIT 50", (agent_id,)
        ).fetchall() if own else []
        history = recent_activity(con, 20, AGENT_HISTORY_WHERE, (str(agent_id), agent_id)) if own else []
        summary = agent_summary(con, agent)
    return render_template("agent_detail.html", agent=agent, tasks=tasks, history=history,
                           summary=summary, can_see_tasks=own, skills=agent_runner.load_skills(agent["dept_slug"]))


@app.route("/agents/<int:agent_id>/edit", methods=["GET", "POST"])
@owner_required
def agent_edit(agent_id):
    con = get_db()
    try:
        agent = con.execute("SELECT * FROM agents WHERE id = ?", (agent_id,)).fetchone()
        if agent is None:
            abort(404)
        form = agent
        if request.method == "POST":
            form = request.form
            try:
                data = agent_form_data(con, agent_id)
                with con:
                    con.execute(
                        "UPDATE agents SET name = :name, title = :title, description = :description,"
                        " department_id = :department_id, user_id = :user_id,"
                        " updated_at = CURRENT_TIMESTAMP WHERE id = :id", {**data, "id": agent_id})
                    s.audit(con, g.user["id"], "agent_updated", "agent", agent_id,
                            {"name": data["name"], "department_id": data["department_id"]})
                flash("Data agen disimpan.", "success")
                return redirect(url_for("agent_detail", agent_id=agent_id))
            except ValueError as exc:
                flash(str(exc), "error")
        depts, users = agent_form_choices(con, agent_id)
        return render_template("agent_form.html", agent=agent, form=form, depts=depts,
                               users=users, preset_dept=None)
    finally:
        con.close()


@app.post("/agents/<int:agent_id>/toggle")
@owner_required
def agent_toggle(agent_id):
    with get_db() as con:
        agent = con.execute("SELECT name, is_active FROM agents WHERE id = ?", (agent_id,)).fetchone()
        if agent is None:
            abort(404)
        new_state = 0 if agent["is_active"] else 1
        con.execute("UPDATE agents SET is_active = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?",
                    (new_state, agent_id))
        s.audit(con, g.user["id"], "agent_toggled", "agent", agent_id,
                {"name": agent["name"], "active": bool(new_state)})
    flash("Agen diaktifkan." if new_state else "Agen dinonaktifkan.", "success")
    return redirect(url_for("agent_detail", agent_id=agent_id))


@app.post("/agents/<int:agent_id>/delete")
@owner_required
def agent_delete(agent_id):
    with get_db() as con:
        agent = con.execute("SELECT name FROM agents WHERE id = ?", (agent_id,)).fetchone()
        if agent is None:
            abort(404)
        n_tasks = con.execute("SELECT COUNT(*) FROM tasks WHERE agent_id = ?", (agent_id,)).fetchone()[0]
        if n_tasks:
            flash(f"Agen tidak dapat dihapus karena memiliki {n_tasks} tugas. "
                  "Nonaktifkan agen sebagai gantinya agar riwayat tetap utuh.", "error")
            return redirect(url_for("agent_detail", agent_id=agent_id))
        con.execute("DELETE FROM agents WHERE id = ?", (agent_id,))
        s.audit(con, g.user["id"], "agent_deleted", "agent", agent_id, {"name": agent["name"]})
    flash("Agen dihapus.", "success")
    return redirect(url_for("agents_page"))


STAGE_INDEX = {key: i for i, (key, _) in enumerate(s.STAGES)}
AGENT_HISTORY_WHERE = (
    "((l.entity_type = 'agent' AND l.entity_id = ?) OR (l.entity_type = 'task' AND l.entity_id IN"
    " (SELECT CAST(id AS TEXT) FROM tasks WHERE agent_id = ?)))"
)


@app.get("/api/agents/<int:agent_id>")
def api_agent(agent_id):
    """Profil agen untuk popup di Beranda dan Kantor Virtual (data aktual dari database)."""
    with get_db() as con:
        rows = agents_with_status(con, "a.id = ?", (agent_id,))
        if not rows:
            abort(404)
        a = rows[0]
        own = g.is_owner or g.user["agent_id"] == agent_id
        tasks, history = [], []
        if own:
            tasks = con.execute(
                "SELECT * FROM tasks WHERE agent_id = ? AND status IN ('queued', 'in_progress', 'waiting_approval')"
                " ORDER BY CASE status WHEN 'in_progress' THEN 0 WHEN 'waiting_approval' THEN 1 ELSE 2 END, id DESC"
                " LIMIT 10",
                (agent_id,),
            ).fetchall()
            history = recent_activity(con, 8, AGENT_HISTORY_WHERE, (str(agent_id), agent_id))
        summary = agent_summary(con, a)
        is_guard = agent_id in {r["id"] for r in supervisor.supervisors(con)}
        guard = last_cost_check(con) if is_guard and g.is_owner else None
    return jsonify({
        "id": a["id"], "name": a["name"], "title": a["title"], "description": a["description"],
        "initials": a["initials"], "status": a["status"], "status_label": s.AGENT_STATUS_LABELS[a["status"]],
        "is_active": bool(a["is_active"]),
        "model": s.DIFFICULTY[a["cur_difficulty"]]["model"] if a["cur_difficulty"] else None,
        "dept": {"id": a["department_id"], "name": a["dept_name"], "color": a["dept_color"],
                 "url": url_for("department_detail", dept_id=a["department_id"])},
        "url": url_for("agent_detail", agent_id=a["id"]),
        "can_see_tasks": own, "can_manage": g.is_owner,
        "queued": summary["queued"], "done_today": summary["done_today"],
        "stages": [label for _, label in s.STAGES],
        "tasks": [{
            "id": t["id"], "title": t["title"], "status": t["status"],
            "status_label": s.STATUS_LABELS[t["status"]], "progress": t["progress"],
            "priority": s.PRIORITY_LABELS[t["priority"]], "model": s.DIFFICULTY[t["difficulty"]]["model"],
            "deadline": s.fmt_dt(t["deadline"], utc=False) if t["deadline"] else "-",
            "stage": STAGE_INDEX.get(t["status"], -1), "url": url_for("task_detail", task_id=t["id"]),
        } for t in tasks],
        "history": [{"text": h["text"], "when": h["when"], "kind": h["kind"]} for h in history],
        "skills": [{"name": sk["name"], "description": sk["description"]}
                   for sk in agent_runner.load_skills(a["dept_slug"])],
        "is_guard": is_guard,
        "guard": {"ok": guard["ok"], "summary": guard["summary"], "when": guard["when"],
                  "checks": guard["checks"]} if guard else None,
    })


@app.get("/api/agents/<int:agent_id>/chat")
@owner_required
def api_agent_chat(agent_id):
    with get_db() as con:
        if not con.execute("SELECT 1 FROM agents WHERE id = ?", (agent_id,)).fetchone():
            abort(404)
        agent_runner.expire_stale(con)
        rows = con.execute(
            "SELECT id, role, content, status, created_at FROM agent_messages WHERE agent_id = ?"
            " ORDER BY id DESC LIMIT 30",
            (agent_id,),
        ).fetchall()[::-1]
    ready = agent_runner.auth_check()
    return jsonify({
        "messages": [{"id": m["id"], "role": m["role"], "content": m["content"], "status": m["status"],
                      "time": s.fmt_time(m["created_at"])} for m in rows],
        "pending": any(m["status"] == "pending" for m in rows),
        "ready": ready[0], "ready_message": ready[1],
    })


@app.post("/api/agents/<int:agent_id>/chat")
@owner_required
def api_agent_chat_send(agent_id):
    """Owner chat dengan agen; balasan via Claude Code CLI akun langganan (tanpa API berbayar)."""
    text = request.form.get("message", "").strip()
    if not text or len(text) > 2000:
        return jsonify({"error": "Pesan wajib diisi (maksimal 2000 karakter)."}), 400
    ok, msg = agent_runner.auth_check(force=True)
    if not ok:
        return jsonify({"error": msg}), 409
    con = get_db()
    agent = con.execute(
        "SELECT a.*, d.name AS dept_name, d.slug AS dept_slug FROM agents a JOIN departments d ON d.id = a.department_id"
        " WHERE a.id = ?",
        (agent_id,),
    ).fetchone()
    if agent is None:
        abort(404)
    if not agent["is_active"]:
        return jsonify({"error": "Agen sedang nonaktif."}), 409
    agent_runner.expire_stale(con)
    if con.execute("SELECT 1 FROM agent_messages WHERE agent_id = ? AND status = 'pending'", (agent_id,)).fetchone():
        return jsonify({"error": "Agen masih membalas pesan sebelumnya."}), 409
    with con:
        con.execute("INSERT INTO agent_messages (agent_id, user_id, role, content) VALUES (?, ?, 'user', ?)",
                    (agent_id, g.user["id"], text))
        reply_id = con.execute(
            "INSERT INTO agent_messages (agent_id, role, status) VALUES (?, 'agent', 'pending')", (agent_id,)
        ).lastrowid
    history = con.execute(
        "SELECT role, content FROM agent_messages WHERE agent_id = ? AND status = 'done'"
        " ORDER BY id DESC LIMIT 12",
        (agent_id,),
    ).fetchall()[::-1]
    tasks = con.execute(
        "SELECT title, status, progress, deadline FROM tasks WHERE agent_id = ?"
        " AND status IN ('queued', 'in_progress', 'waiting_approval') ORDER BY id DESC LIMIT 10",
        (agent_id,),
    ).fetchall()
    extra = []
    if agent_id in {r["id"] for r in supervisor.supervisors(con)}:
        report = last_cost_check(con)
        extra.append("Anda pengawas tunggal semua agen (gabungan peran Virtual Assistant): mengawal proses dan hasil semua "
                     "agen, meneruskan progres ke Owner, dan menjadi Penjaga Biaya: memastikan tidak ada "
                     "API berbayar, paket baru, atau tagihan tambahan tanpa persetujuan Owner.")
        p = supervisor.progress(con)
        extra.append("Progres saat ini: " + ", ".join(f"{s.STATUS_LABELS[k]} {v}" for k, v in p.items()) + ".")
        extra += [f"- Temuan pengawasan: {f['text']}" for f in supervisor.findings(con)[:10]]
        if report:
            extra.append(f"Hasil pemeriksaan biaya terakhir ({report['when']}): {report['summary']}.")
            extra += [f"- {c['name']}: {'aman' if c['ok'] else 'MASALAH'} — {c['detail']}" for c in report["checks"]]
    agent_runner.start_chat(DATABASE_PATH, reply_id,
                            agent_runner.chat_prompt(agent, agent["dept_name"], history, tasks, extra,
                                                     agent["dept_slug"]))
    return jsonify({"ok": True})


def department_form_data():
    data = {
        "name": form_value("name", 60, True, "Nama departemen"),
        "description": form_value("description", 500, label="Deskripsi"),
        "color": request.form.get("color", ""),
        "kind": request.form.get("kind", "department"),
    }
    if data["color"] not in s.COLORS:
        raise ValueError("Pilih warna yang tersedia.")
    if data["kind"] not in ("department", "facility"):
        raise ValueError("Jenis ruangan tidak valid.")
    return data


@app.route("/departments/new", methods=["GET", "POST"])
@owner_required
def department_new():
    form = {}
    if request.method == "POST":
        form = request.form
        try:
            data = department_form_data()
            with get_db() as con:
                slug, base, n = s.slugify(data["name"]), s.slugify(data["name"]), 2
                while con.execute("SELECT 1 FROM departments WHERE slug = ?", (slug,)).fetchone():
                    slug, n = f"{base}-{n}", n + 1
                cur = con.execute(
                    "INSERT INTO departments (slug, name, description, color, kind)"
                    " VALUES (?, ?, ?, ?, ?)",
                    (slug, data["name"], data["description"], data["color"], data["kind"]))
                s.audit(con, g.user["id"], "department_created", "department", cur.lastrowid,
                        {"name": data["name"]})
            flash("Departemen berhasil ditambahkan.", "success")
            return redirect(url_for("department_detail", dept_id=cur.lastrowid))
        except ValueError as exc:
            flash(str(exc), "error")
    return render_template("department_form.html", dept=None, form=form)


@app.route("/departments/<int:dept_id>/edit", methods=["GET", "POST"])
@owner_required
def department_edit(dept_id):
    with get_db() as con:
        dept = con.execute("SELECT * FROM departments WHERE id = ?", (dept_id,)).fetchone()
    if dept is None:
        abort(404)
    form = dept
    if request.method == "POST":
        form = request.form
        try:
            data = department_form_data()
            with get_db() as con:
                if data["kind"] == "facility" and con.execute(
                        "SELECT 1 FROM agents WHERE department_id = ?", (dept_id,)).fetchone():
                    raise ValueError("Ruangan yang masih memiliki agen tidak dapat diubah menjadi fasilitas.")
                con.execute(
                    "UPDATE departments SET name = ?, description = ?, color = ?, kind = ?,"
                    " updated_at = CURRENT_TIMESTAMP WHERE id = ?",
                    (data["name"], data["description"], data["color"], data["kind"], dept_id))
                s.audit(con, g.user["id"], "department_updated", "department", dept_id,
                        {"name": data["name"]})
            flash("Departemen disimpan.", "success")
            return redirect(url_for("department_detail", dept_id=dept_id))
        except ValueError as exc:
            flash(str(exc), "error")
    return render_template("department_form.html", dept=dept, form=form)


@app.get("/departments/<int:dept_id>")
def department_detail(dept_id):
    with get_db() as con:
        dept = con.execute("SELECT * FROM departments WHERE id = ?", (dept_id,)).fetchone()
        if dept is None:
            abort(404)
        agents = agents_with_status(con, "a.department_id = ?", (dept_id,))
        scope, params = task_scope_sql()
        tasks = con.execute(
            f"""
            SELECT t.*, a.name AS agent_name FROM tasks t LEFT JOIN agents a ON a.id = t.agent_id
            WHERE t.department_id = ? AND {scope} ORDER BY t.id DESC LIMIT 50
            """,
            (dept_id, *params),
        ).fetchall()
        counts = dict(con.execute(
            "SELECT status, COUNT(*) FROM tasks WHERE department_id = ? GROUP BY status", (dept_id,)
        ).fetchall())
        history = recent_activity(
            con, 15,
            "((l.entity_type = 'department' AND l.entity_id = ?) OR (l.entity_type = 'task' AND l.entity_id IN"
            " (SELECT CAST(id AS TEXT) FROM tasks t WHERE t.department_id = ? AND " + scope + ")))",
            (str(dept_id), dept_id, *params),
        )
    return render_template("department_detail.html", dept=dept, agents=agents, tasks=tasks,
                           counts=counts, history=history, skills=agent_runner.load_skills(dept["slug"]))


@app.get("/skills")
def skills_page():
    """Skill per divisi: detail skill dan agen yang memakainya."""
    with get_db() as con:
        depts = con.execute("SELECT * FROM departments WHERE kind = 'department' ORDER BY id").fetchall()
        agents = agents_with_status(con)
    rows = []
    for d in depts:
        rows.append({
            "dept": d,
            "skills": agent_runner.load_skills(d["slug"]),
            "agents": [a for a in agents if a["department_id"] == d["id"]],
        })
    return render_template("skills.html", rows=rows)


# ---------------------------------------------------------------- tasks
TASK_TABS = {
    "all": None,
    "active": ("queued", "in_progress"),
    "waiting": ("waiting_approval",),
    "done": ("done",),
    "failed": ("failed",),
}


@app.get("/tasks")
def tasks_page():
    tab = request.args.get("tab", "all")
    if tab not in TASK_TABS:
        tab = "all"
    q = request.args.get("q", "").strip()[:100]
    dept = request.args.get("dept", type=int)
    agent = request.args.get("agent", type=int)

    scope, params = task_scope_sql()
    where, args = [scope], list(params)
    if q:
        where.append("(t.title LIKE ? ESCAPE '\\' OR t.description LIKE ? ESCAPE '\\')")
        like = "%" + q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        args += [like, like]
    if dept:
        where.append("t.department_id = ?")
        args.append(dept)
    if agent:
        where.append("t.agent_id = ?")
        args.append(agent)
    base_where = " AND ".join(where)
    status_where = ""
    if TASK_TABS[tab]:
        status_where = " AND t.status IN (%s)" % ",".join("?" * len(TASK_TABS[tab]))

    with get_db() as con:
        tasks = con.execute(
            f"""
            SELECT t.*, d.name AS dept_name, d.color AS dept_color, a.name AS agent_name
            FROM tasks t JOIN departments d ON d.id = t.department_id
            LEFT JOIN agents a ON a.id = t.agent_id
            WHERE {base_where}{status_where}
            ORDER BY CASE t.priority WHEN 'urgent' THEN 0 WHEN 'high' THEN 1 WHEN 'medium' THEN 2 ELSE 3 END,
                     t.id DESC
            LIMIT 300
            """,
            (*args, *(TASK_TABS[tab] or ())),
        ).fetchall()
        by_status = dict(con.execute(
            f"SELECT t.status, COUNT(*) FROM tasks t WHERE {base_where} GROUP BY t.status", args
        ).fetchall())
        depts = con.execute("SELECT id, name FROM departments WHERE kind = 'department' ORDER BY id").fetchall()
        agents = con.execute("SELECT id, name, title FROM agents ORDER BY name").fetchall() if g.is_owner else []

    tab_counts = {k: (sum(by_status.values()) if v is None else sum(by_status.get(x, 0) for x in v))
                  for k, v in TASK_TABS.items()}
    return render_template("tasks.html", tasks=tasks, tab=tab, tab_counts=tab_counts, q=q,
                           dept=dept, agent=agent, depts=depts, agents=agents)


def task_form_data(con):
    data = {
        "title": form_value("title", 150, True, "Judul tugas"),
        "description": form_value("description", 2000, label="Deskripsi"),
        "department_id": form_int("department_id"),
        "agent_id": form_int("agent_id"),
        "priority": request.form.get("priority", "medium"),
        "difficulty": request.form.get("difficulty", "medium"),
        "deadline": request.form.get("deadline", "").strip() or None,
        "web_research": 1 if request.form.get("web_research") else 0,
    }
    if data["priority"] not in s.PRIORITY_LABELS:
        raise ValueError("Prioritas tidak valid.")
    if data["difficulty"] not in s.DIFFICULTY:
        raise ValueError("Tingkat kesulitan tidak valid.")
    if not con.execute("SELECT 1 FROM departments WHERE id = ? AND kind = 'department'",
                       (data["department_id"],)).fetchone():
        raise ValueError("Pilih departemen yang valid.")
    if data["agent_id"]:
        agent = con.execute("SELECT department_id, is_active FROM agents WHERE id = ?",
                            (data["agent_id"],)).fetchone()
        if agent is None or not agent["is_active"]:
            raise ValueError("Agen tidak ditemukan atau sedang nonaktif.")
        if agent["department_id"] != data["department_id"]:
            raise ValueError("Agen yang dipilih bukan anggota departemen tersebut.")
    else:
        data["agent_id"] = None
    if data["deadline"]:
        try:
            data["deadline"] = datetime.fromisoformat(data["deadline"]).strftime("%Y-%m-%dT%H:%M")
        except ValueError:
            raise ValueError("Format deadline tidak valid.") from None
    return data


def task_form_choices(con):
    depts = con.execute("SELECT id, name FROM departments WHERE kind = 'department' ORDER BY id").fetchall()
    agents = con.execute(
        "SELECT a.id, a.name, a.title, a.department_id, d.name AS dept_name FROM agents a"
        " JOIN departments d ON d.id = a.department_id WHERE a.is_active = 1 ORDER BY d.id, a.name"
    ).fetchall()
    return depts, agents


def agent_user_id(con, agent_id):
    if not agent_id:
        return None
    row = con.execute("SELECT user_id FROM agents WHERE id = ?", (agent_id,)).fetchone()
    return row["user_id"] if row else None


@app.route("/tasks/new", methods=["GET", "POST"])
@owner_required
def task_new():
    con = get_db()
    try:
        form = {"department_id": request.args.get("dept", type=int),
                "agent_id": request.args.get("agent", type=int)}
        if request.method == "POST" and request.form.get("kind") == "routine":
            return routine_form()       # tugas rutin dari form Tugas Baru
        if request.method == "POST":
            form = request.form
            try:
                data = task_form_data(con)
                with con:
                    cur = con.execute(
                        "INSERT INTO tasks (title, description, department_id, agent_id, priority, difficulty, deadline,"
                        " web_research, stage, created_by) VALUES (:title, :description, :department_id, :agent_id,"
                        " :priority, :difficulty, :deadline, :web_research, :stage, :uid)",
                        {**data, "stage": "riset" if request.form.get("pipeline") else None, "uid": g.user["id"]})
                    tid = cur.lastrowid
                    s.audit(con, g.user["id"], "task_created", "task", tid,
                            {"title": data["title"], "department_id": data["department_id"],
                             "agent_id": data["agent_id"], "priority": data["priority"],
                             "difficulty": data["difficulty"],
                             "model": s.DIFFICULTY[data["difficulty"]]["model"]})
                    s.notify(con, [agent_user_id(con, data["agent_id"])], "task",
                             f"Tugas baru untuk Anda: {data['title']}",
                             url_for("task_detail", task_id=tid), skip=g.user["id"])
                flash("Tugas berhasil dibuat.", "success")
                if data["agent_id"] and data["agent_id"] in {r["id"] for r in supervisor.supervisors(con)}:
                    flash("Zahra akan mengecek tugas ini, memilih divisi terkait, lalu memulai setelah briefing.",
                          "success")   # Zahra yang memulai (lihat supervisor.dispatch)
                elif request.form.get("run_now") == "1":
                    ok, msg = agent_runner.begin_task_run(DATABASE_PATH, con, tid, g.user["id"])
                    flash(msg, "success" if ok else "error")
                return redirect(url_for("task_detail", task_id=tid))
            except ValueError as exc:
                flash(str(exc), "error")
        depts, agents = task_form_choices(con)
        return render_template("task_form.html", task=None, form=form, depts=depts, agents=agents,
                               selected_days={0, 1, 2, 3, 4})
    finally:
        con.close()


@app.route("/tasks/<int:task_id>/edit", methods=["GET", "POST"])
@owner_required
def task_edit(task_id):
    con = get_db()
    try:
        task = load_task(con, task_id)
        form = task
        if request.method == "POST":
            form = request.form
            try:
                data = task_form_data(con)
                with con:
                    con.execute(
                        "UPDATE tasks SET title = :title, description = :description,"
                        " department_id = :department_id, agent_id = :agent_id, priority = :priority,"
                        " difficulty = :difficulty, web_research = :web_research,"
                        " deadline = :deadline, updated_at = CURRENT_TIMESTAMP WHERE id = :id",
                        {**data, "id": task_id})
                    changed = {k: [task[k], v] for k, v in data.items() if task[k] != v}
                    s.audit(con, g.user["id"], "task_updated", "task", task_id,
                            {"title": data["title"], "changes": changed})
                    if data["agent_id"] != task["agent_id"]:
                        s.notify(con, [agent_user_id(con, data["agent_id"])], "task",
                                 f"Tugas ditugaskan ke Anda: {data['title']}",
                                 url_for("task_detail", task_id=task_id), skip=g.user["id"])
                flash("Tugas disimpan.", "success")
                return redirect(url_for("task_detail", task_id=task_id))
            except ValueError as exc:
                flash(str(exc), "error")
        depts, agents = task_form_choices(con)
        return render_template("task_form.html", task=task, form=form, depts=depts, agents=agents)
    finally:
        con.close()


def can_work_on(task):
    return g.is_owner or (g.user["agent_id"] is not None and task["agent_id"] == g.user["agent_id"])


@app.get("/tasks/<int:task_id>")
def task_detail(task_id):
    with get_db() as con:
        task = load_task(con, task_id)
        history = recent_activity(con, 50, "l.entity_type = 'task' AND l.entity_id = ?", (str(task_id),))
        approvals = con.execute(
            "SELECT a.*, u.username AS decided_by_username FROM approvals a"
            " LEFT JOIN users u ON u.id = a.decided_by WHERE a.task_id = ? ORDER BY a.id DESC",
            (task_id,),
        ).fetchall()
        agent_runner.expire_stale(con)
        runs = con.execute(
            "SELECT r.*, u.username AS starter FROM task_runs r LEFT JOIN users u ON u.id = r.started_by"
            " WHERE r.task_id = ? ORDER BY r.id DESC LIMIT 10",
            (task_id,),
        ).fetchall()
        memory = con.execute("SELECT * FROM task_memory WHERE task_id = ?", (task_id,)).fetchone()
    if g.is_owner:
        allowed = [k for k in s.STATUS_LABELS if k != "waiting_approval"]
    else:
        allowed = [new for old, new in s.AGENT_TRANSITIONS if old == task["status"]]
    can_work = can_work_on(task)
    claude_ready = agent_runner.auth_check() if can_work else (False, "")
    return render_template("task_detail.html", task=task, history=history, approvals=approvals,
                           allowed=allowed, can_work=can_work, runs=runs, claude_ready=claude_ready,
                           running=any(r["status"] == "running" for r in runs), memory=memory)


@app.post("/tasks/<int:task_id>/run")
def task_run(task_id):
    """Agen mengerjakan tugas dengan Claude (CLI + akun langganan, tanpa biaya tambahan)."""
    con = get_db()
    task = load_task(con, task_id)
    if not can_work_on(task):
        abort(403)
    ok, msg = agent_runner.begin_task_run(DATABASE_PATH, con, task_id, g.user["id"])
    flash(msg + (" Halaman diperbarui otomatis." if ok else ""), "success" if ok else "error")
    return redirect(url_for("task_detail", task_id=task_id))


# ---------------------------------------------------------------- tugas rutin
TIME_RE = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")


def routine_form_data(con):
    data = task_form_data(con)          # judul, deskripsi, departemen, agen, prioritas, kesulitan
    data.pop("deadline", None)
    data["start_time"] = request.form.get("start_time", "").strip()
    if not TIME_RE.match(data["start_time"]):
        raise ValueError("Jam mulai tidak valid (format JJ:MM).")
    days = sorted({int(d) for d in request.form.getlist("days") if d.isdigit() and 0 <= int(d) <= 6})
    if not days:
        raise ValueError("Pilih minimal satu hari.")
    data["days"] = ",".join(map(str, days))
    data["mode"] = request.form.get("mode", "manual")
    if data["mode"] not in scheduler.MODE_LABELS:
        raise ValueError("Mode aksi tidak valid.")
    return data


def load_routine(con, routine_id):
    row = con.execute("SELECT * FROM routines WHERE id = ?", (routine_id,)).fetchone()
    if row is None:
        abort(404)
    return row


@app.get("/routines")
@owner_required
def routines_page():
    now = datetime.now()
    with get_db() as con:
        rows = con.execute(
            "SELECT r.*, d.name AS dept_name, d.color AS dept_color, a.name AS agent_name,"
            " (SELECT COUNT(*) FROM tasks t WHERE t.routine_id = r.id) AS n_tasks"
            " FROM routines r JOIN departments d ON d.id = r.department_id"
            " LEFT JOIN agents a ON a.id = r.agent_id ORDER BY r.is_active DESC, r.start_time"
        ).fetchall()
    items = [dict(r, days_label=scheduler.days_label(r["days"]), next=scheduler.next_run(r, now)) for r in rows]
    return render_template("routines.html", routines=items)


@app.route("/routines/new", methods=["GET", "POST"])
@app.route("/routines/<int:routine_id>/edit", methods=["GET", "POST"])
@owner_required
def routine_form(routine_id=None):
    con = get_db()
    routine = load_routine(con, routine_id) if routine_id else None
    form = routine or {"department_id": request.args.get("dept", type=int), "agent_id": request.args.get("agent", type=int)}
    if request.method == "POST":
        form = request.form
        try:
            data = routine_form_data(con)
            with con:
                if routine:
                    con.execute(
                        "UPDATE routines SET title = :title, description = :description, department_id = :department_id,"
                        " agent_id = :agent_id, priority = :priority, difficulty = :difficulty, start_time = :start_time,"
                        " days = :days, mode = :mode, updated_at = CURRENT_TIMESTAMP WHERE id = :id",
                        {**data, "id": routine_id})
                    rid = routine_id
                else:
                    rid = con.execute(
                        "INSERT INTO routines (title, description, department_id, agent_id, priority, difficulty,"
                        " start_time, days, mode, created_by) VALUES (:title, :description, :department_id, :agent_id,"
                        " :priority, :difficulty, :start_time, :days, :mode, :uid)",
                        {**data, "uid": g.user["id"]}).lastrowid
                s.audit(con, g.user["id"], "routine_updated" if routine else "routine_created", "routine", rid,
                        {"title": data["title"], "days": data["days"], "time": data["start_time"], "mode": data["mode"]})
            flash("Tugas rutin disimpan.", "success")
            if not routine and (request.form.get("first_run") == "now" or request.form.get("run_now") == "1"):
                now = datetime.now()
                created = load_routine(con, rid)
                task_id = scheduler.trigger(DATABASE_PATH, con, created, now, g.user["id"], forced=True)
                if now.weekday() in scheduler.parse_days(created["days"]):
                    # sudah dijalankan hari ini -> jadwal hari ini tidak menjalankannya lagi
                    with con:
                        con.execute("UPDATE routines SET last_run_on = ? WHERE id = ?", (now.date().isoformat(), rid))
                flash("Jalan pertama sudah dibuat sekarang; berikutnya mengikuti jadwal.", "success")
                return redirect(url_for("task_detail", task_id=task_id))
            return redirect(url_for("routines_page"))
        except ValueError as exc:
            flash(str(exc), "error")
    depts, agents = task_form_choices(con)
    if request.method == "POST":
        selected_days = {int(d) for d in request.form.getlist("days") if d.isdigit()}
    else:
        selected_days = set(scheduler.parse_days(routine["days"])) if routine else {0, 1, 2, 3, 4}
    return render_template("routine_form.html", routine=routine, form=form, depts=depts, agents=agents,
                           selected_days=selected_days)


@app.post("/routines/<int:routine_id>/toggle")
@owner_required
def routine_toggle(routine_id):
    with get_db() as con:
        routine = load_routine(con, routine_id)
        new_state = 0 if routine["is_active"] else 1
        con.execute("UPDATE routines SET is_active = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?",
                    (new_state, routine_id))
        s.audit(con, g.user["id"], "routine_toggled", "routine", routine_id,
                {"title": routine["title"], "active": bool(new_state)})
    flash("Tugas rutin diaktifkan." if new_state else "Tugas rutin dijeda.", "success")
    return redirect(url_for("routines_page"))


@app.post("/routines/<int:routine_id>/delete")
@owner_required
def routine_delete(routine_id):
    with get_db() as con:
        routine = load_routine(con, routine_id)
        # Tugas yang pernah dibuat tetap ada; hanya tautannya ke jadwal yang dilepas.
        con.execute("UPDATE tasks SET routine_id = NULL WHERE routine_id = ?", (routine_id,))
        con.execute("DELETE FROM routines WHERE id = ?", (routine_id,))
        s.audit(con, g.user["id"], "routine_deleted", "routine", routine_id, {"title": routine["title"]})
    flash("Tugas rutin dihapus. Tugas yang sudah dibuat tetap tersimpan.", "success")
    return redirect(url_for("routines_page"))


@app.post("/routines/<int:routine_id>/run")
@owner_required
def routine_run_now(routine_id):
    con = get_db()
    routine = load_routine(con, routine_id)
    task_id = scheduler.trigger(DATABASE_PATH, con, routine, datetime.now(), g.user["id"], forced=True)
    flash("Tugas rutin dijalankan sekarang.", "success")
    return redirect(url_for("task_detail", task_id=task_id))


# ---------------------------------------------------------------- notifikasi pop-up
@app.get("/api/notifications/poll")
def api_notifications_poll():
    after = request.args.get("after", 0, type=int)
    with get_db() as con:
        rows = con.execute(
            "SELECT id, title, link FROM notifications WHERE user_id = ? AND is_read = 0 AND id > ?"
            " ORDER BY id LIMIT 10",
            (g.user["id"], after),
        ).fetchall()
        unread = con.execute("SELECT COUNT(*) FROM notifications WHERE user_id = ? AND is_read = 0",
                             (g.user["id"],)).fetchone()[0]
    return jsonify({"items": [dict(r) for r in rows], "unread": unread})


@app.get("/sw.js")
def service_worker():
    """Service worker (dari asal yang sama) agar pop-up notifikasi juga tampil di Android."""
    resp = app.send_static_file("js/sw.js")
    resp.headers["Content-Type"] = "application/javascript"
    resp.headers["Service-Worker-Allowed"] = "/"
    return resp


@app.post("/tasks/<int:task_id>/delete")
@owner_required
def task_delete(task_id):
    con = get_db()
    task = load_task(con, task_id)
    agent_runner.expire_stale(con)
    if con.execute("SELECT 1 FROM task_runs WHERE task_id = ? AND status = 'running'", (task_id,)).fetchone():
        flash("Tugas sedang dikerjakan Claude; tunggu sampai selesai sebelum menghapus.", "error")
        return redirect(url_for("task_detail", task_id=task_id))
    with con:
        # Riwayat persetujuan tetap disimpan (tautan ke tugas dilepas); hasil kerja Claude ikut dihapus.
        con.execute("UPDATE approvals SET task_id = NULL WHERE task_id = ?", (task_id,))
        con.execute("DELETE FROM task_runs WHERE task_id = ?", (task_id,))
        con.execute("DELETE FROM task_memory WHERE task_id = ?", (task_id,))
        con.execute("DELETE FROM tasks WHERE id = ?", (task_id,))
        s.audit(con, g.user["id"], "task_deleted", "task", task_id,
                {"title": task["title"], "status": task["status"]})
    flash(f"Tugas \"{task['title']}\" dihapus. Catatan audit tetap tersimpan.", "success")
    return redirect(url_for("tasks_page"))


@app.post("/tasks/<int:task_id>/status")
def task_status(task_id):
    new = request.form.get("status", "")
    note = request.form.get("note", "").strip()[:500]
    progress = form_int("progress")
    con = get_db()
    try:
        task = load_task(con, task_id)
        if not can_work_on(task):
            abort(403)
        old = task["status"]
        if new not in s.STATUS_LABELS or new == "waiting_approval":
            abort(400)
        if not g.is_owner and (old, new) not in s.AGENT_TRANSITIONS:
            abort(403)
        if old == "waiting_approval" and new != old:
            flash("Tugas sedang menunggu keputusan Owner di halaman Persetujuan.", "error")
            return redirect(url_for("task_detail", task_id=task_id))
        if progress is None or not 0 <= progress <= 100:
            progress = task["progress"]
        if new == "done":
            progress = 100
        with con:
            cur = con.execute(
                """
                UPDATE tasks SET status = ?, progress = ?, updated_at = CURRENT_TIMESTAMP,
                  started_at = CASE WHEN ? = 'in_progress' THEN COALESCE(started_at, CURRENT_TIMESTAMP) ELSE started_at END,
                  finished_at = CASE WHEN ? IN ('done', 'failed') THEN CURRENT_TIMESTAMP ELSE NULL END
                WHERE id = ? AND status = ?
                """,
                (new, progress, new, new, task_id, old),
            )
            if cur.rowcount != 1:
                flash("Status tugas berubah di tempat lain. Muat ulang dan coba lagi.", "error")
                return redirect(url_for("task_detail", task_id=task_id))
            s.audit(con, g.user["id"], "task_status", "task", task_id,
                    {"title": task["title"], "old": old, "new": new, "progress": progress, "note": note})
            link = url_for("task_detail", task_id=task_id)
            if new != old:
                if new in ("done", "failed"):
                    s.notify(con, s.owner_ids(con), "task",
                             f"Tugas {s.STATUS_LABELS[new].lower()}: {task['title']}", link,
                             skip=g.user["id"])
                s.notify(con, [task["agent_user_id"]], "task",
                         f"Status tugas diubah ke {s.STATUS_LABELS[new]}: {task['title']}", link,
                         skip=g.user["id"])
    finally:
        con.close()
    flash("Status tugas diperbarui.", "success")
    return redirect(url_for("task_detail", task_id=task_id))


@app.post("/tasks/<int:task_id>/request-approval")
def task_request_approval(task_id):
    con = get_db()
    try:
        task = load_task(con, task_id)
        if not can_work_on(task):
            abort(403)
        try:
            reason = form_value("reason", 1000, True, "Alasan permintaan")
        except ValueError as exc:
            flash(str(exc), "error")
            return redirect(url_for("task_detail", task_id=task_id))
        if task["status"] not in ("queued", "in_progress"):
            flash("Persetujuan hanya dapat diajukan untuk tugas yang menunggu atau sedang diproses.", "error")
            return redirect(url_for("task_detail", task_id=task_id))
        title = f"{task['dept_name']}: {task['title']}"[:150]
        with con:
            cur = con.execute(
                "INSERT INTO approvals (title, description, task_id, requested_by) VALUES (?, ?, ?, ?)",
                (title, reason, task_id, g.user["id"]))
            con.execute("UPDATE tasks SET status = 'waiting_approval', updated_at = CURRENT_TIMESTAMP"
                        " WHERE id = ?", (task_id,))
            s.audit(con, g.user["id"], "approval_requested", "approval", cur.lastrowid,
                    {"title": title, "task_id": task_id})
            s.audit(con, g.user["id"], "task_status", "task", task_id,
                    {"title": task["title"], "old": task["status"], "new": "waiting_approval"})
            s.notify(con, s.owner_ids(con), "approval", f"Butuh persetujuan: {title}",
                     url_for("approval_detail", approval_id=cur.lastrowid), skip=g.user["id"])
    finally:
        con.close()
    flash("Permintaan persetujuan dikirim ke Owner.", "success")
    return redirect(url_for("task_detail", task_id=task_id))


# ---------------------------------------------------------------- approvals
APPROVAL_SELECT = """
    SELECT a.*, u.username AS decided_by_username, r.username AS requested_by_username,
           t.title AS task_title
    FROM approvals a
    LEFT JOIN users u ON u.id = a.decided_by
    LEFT JOIN users r ON r.id = a.requested_by
    LEFT JOIN tasks t ON t.id = a.task_id
"""


@app.get("/approvals")
def approvals():
    tab = request.args.get("tab", "pending")
    where = {"pending": "a.status = 'pending'", "decided": "a.status != 'pending'"}.get(tab, "1 = 1")
    with get_db() as con:
        rows = con.execute(
            f"{APPROVAL_SELECT} WHERE {where}"
            " ORDER BY CASE a.status WHEN 'pending' THEN 0 ELSE 1 END, a.id DESC"
        ).fetchall()
        counts = dict(con.execute("SELECT status = 'pending', COUNT(*) FROM approvals GROUP BY 1").fetchall())
    return render_template("approvals.html", approvals=rows, tab=tab,
                           n_pending=counts.get(1, 0), n_decided=counts.get(0, 0))


@app.get("/approvals/<int:approval_id>")
def approval_detail(approval_id):
    with get_db() as con:
        item = con.execute(f"{APPROVAL_SELECT} WHERE a.id = ?", (approval_id,)).fetchone()
        if item is None:
            abort(404)
        trail = con.execute(
            "SELECT l.*, u.username AS actor FROM audit_log l LEFT JOIN users u ON u.id = l.actor_id"
            " WHERE l.entity_type = 'approval' AND l.entity_id = ? ORDER BY l.id",
            (str(approval_id),),
        ).fetchall()
        # Hasil kerja agen yang sedang diminta persetujuannya: pengerjaan terakhir sebelum permintaan dibuat.
        run = con.execute(
            "SELECT model, finished_at, output FROM task_runs WHERE task_id = ? AND status = 'done'"
            " AND finished_at <= ? ORDER BY id DESC LIMIT 1", (item["task_id"], item["created_at"]),
        ).fetchone() if item["task_id"] else None
    return render_template("approval_detail.html", item=item, run=run,
                           trail=[s.describe_activity(r) for r in trail])


@app.post("/approvals/<int:approval_id>/decision")
@owner_required
def approval_decision(approval_id):
    user = g.user
    decision = request.form.get("decision", "").strip().lower()
    note = request.form.get("note", "").strip()

    if decision not in {"approved", "rejected"}:
        abort(400, description="Keputusan tidak valid.")
    if len(note) > 2000:
        abort(400, description="Catatan terlalu panjang.")
    back = request.form.get("back") == "detail"
    target = url_for("approval_detail", approval_id=approval_id) if back else url_for("approvals")

    next_stage = None
    con = get_db()
    try:
        con.execute("BEGIN IMMEDIATE")
        approval = con.execute(
            "SELECT id, title, status, task_id, requested_by FROM approvals WHERE id = ?",
            (approval_id,),
        ).fetchone()

        if approval is None:
            con.rollback()
            abort(404, description="Permintaan persetujuan tidak ditemukan.")

        if approval["status"] != "pending":
            con.rollback()
            flash("Permintaan ini sudah diputuskan dan tidak dapat diproses ulang.", "error")
            return redirect(target)

        cursor = con.execute(
            """
            UPDATE approvals
            SET status = ?, decided_at = CURRENT_TIMESTAMP, decided_by = ?, decision_note = ?
            WHERE id = ? AND status = 'pending'
            """,
            (decision, user["id"], note or None, approval_id),
        )
        if cursor.rowcount != 1:
            con.rollback()
            flash("Status berubah atau keputusan sudah diproses.", "error")
            return redirect(target)

        s.audit(con, user["id"], "approval_decision", "approval", approval_id, {
            "decision": decision, "previous_status": "pending", "new_status": decision,
            "title": approval["title"], "note": note,
        })

        if approval["task_id"]:
            # Disetujui: tugas lanjut diproses. Ditolak: tugas ditandai gagal.
            new_task_status = "in_progress" if decision == "approved" else "failed"
            task = con.execute("SELECT title, status, agent_id, stage, department_id, lead_id FROM tasks WHERE id = ?",
                               (approval["task_id"],)).fetchone()
            if task and task["status"] == "waiting_approval" and decision == "approved" and task["stage"]:
                next_stage = s.NEXT_STAGE.get(task["stage"])   # alur bertahap: naik ke tahap berikutnya
                if next_stage:
                    worker = task["agent_id"]
                    if task["lead_id"]:   # Lead membagi tahap berikutnya ke anggota yang jabatannya cocok
                        pick = supervisor.pick_worker(con, task["department_id"], next_stage, task["agent_id"])
                        worker = pick["id"] if pick else worker
                    con.execute("UPDATE tasks SET stage = ?, agent_id = ? WHERE id = ?",
                                (next_stage, worker, approval["task_id"]))
                    s.audit(con, user["id"], "task_updated", "task", approval["task_id"],
                            {"title": task["title"], "changes": {"stage": [task["stage"], next_stage],
                                                                 "agent_id": [task["agent_id"], worker]}})
            if task and task["status"] == "waiting_approval":
                con.execute(
                    """
                    UPDATE tasks SET status = ?, updated_at = CURRENT_TIMESTAMP,
                      started_at = COALESCE(started_at, CURRENT_TIMESTAMP),
                      finished_at = CASE WHEN ? = 'failed' THEN CURRENT_TIMESTAMP ELSE NULL END
                    WHERE id = ?
                    """,
                    (new_task_status, new_task_status, approval["task_id"]),
                )
                s.audit(con, user["id"], "task_status", "task", approval["task_id"], {
                    "title": task["title"], "old": "waiting_approval", "new": new_task_status,
                    "note": f"Keputusan persetujuan #{approval_id}",
                })
                s.notify(con, [agent_user_id(con, next_stage and worker or task["agent_id"])], "approval",
                         f"Persetujuan {s.APPROVAL_LABELS[decision].lower()}: {approval['title']}",
                         url_for("task_detail", task_id=approval["task_id"]), skip=user["id"])
        s.notify(con, [approval["requested_by"]], "approval",
                 f"Persetujuan {s.APPROVAL_LABELS[decision].lower()}: {approval['title']}",
                 url_for("approval_detail", approval_id=approval_id), skip=user["id"])
        con.commit()

    except sqlite3.Error:
        con.rollback()
        app.logger.exception("Transaksi keputusan persetujuan gagal.")
        abort(500, description="Keputusan gagal disimpan.")
    finally:
        con.close()

    flash("Keputusan berhasil dicatat: "
          + ("Disetujui." if decision == "approved" else "Ditolak."), "success")
    if decision == "approved" and next_stage:
        con = get_db()
        try:
            ok, msg = agent_runner.begin_task_run(DATABASE_PATH, con, approval["task_id"], user["id"])
        finally:
            con.close()
        flash(f"Lanjut ke tahap {s.PIPELINE[next_stage]}: {msg}", "success" if ok else "error")
    return redirect(target)


# ---------------------------------------------------------------- reports
@app.get("/reports")
@owner_required
def reports():
    today = date.today()
    try:
        start = date.fromisoformat(request.args.get("from") or str(today - timedelta(days=29)))
        end = date.fromisoformat(request.args.get("to") or str(today))
    except ValueError:
        flash("Format tanggal tidak valid.", "error")
        start, end = today - timedelta(days=29), today
    if start > end:
        start, end = end, start
    rng = (start.isoformat(), end.isoformat())
    created = "date(t.created_at, 'localtime') BETWEEN ? AND ?"
    finished = "date(t.finished_at, 'localtime') BETWEEN ? AND ?"

    with get_db() as con:
        totals = con.execute(
            f"""
            SELECT
              (SELECT COUNT(*) FROM tasks t WHERE {created}) AS created,
              (SELECT COUNT(*) FROM tasks t WHERE t.status = 'done' AND {finished}) AS done,
              (SELECT COUNT(*) FROM tasks t WHERE t.status = 'failed' AND {finished}) AS failed,
              (SELECT COUNT(*) FROM tasks t WHERE t.status IN ('queued','in_progress','waiting_approval')) AS active,
              (SELECT COUNT(*) FROM approvals a WHERE a.decided_at IS NOT NULL
                 AND date(a.decided_at, 'localtime') BETWEEN ? AND ?) AS decisions
            """,
            rng * 4,
        ).fetchone()
        by_dept = con.execute(
            f"""
            SELECT d.id, d.name, d.color,
              SUM({created}) AS created,
              SUM(t.status = 'done' AND {finished}) AS done,
              SUM(t.status = 'failed' AND {finished}) AS failed,
              SUM(t.status IN ('queued','in_progress','waiting_approval')) AS active
            FROM departments d LEFT JOIN tasks t ON t.department_id = d.id
            WHERE d.kind = 'department'
            GROUP BY d.id ORDER BY done DESC, d.id
            """,
            rng * 3,
        ).fetchall()
        by_agent = con.execute(
            f"""
            SELECT a.id, a.name, d.name AS dept_name,
              SUM(t.status = 'done' AND {finished}) AS done,
              SUM(t.status = 'failed' AND {finished}) AS failed,
              SUM(t.status IN ('queued','in_progress','waiting_approval')) AS active
            FROM agents a JOIN departments d ON d.id = a.department_id
            LEFT JOIN tasks t ON t.agent_id = a.id
            GROUP BY a.id ORDER BY done DESC, a.name
            """,
            rng * 2,
        ).fetchall()
        daily = con.execute(
            f"""
            SELECT date(t.finished_at, 'localtime') AS day,
                   SUM(t.status = 'done') AS done, SUM(t.status = 'failed') AS failed
            FROM tasks t WHERE t.finished_at IS NOT NULL AND {finished}
            GROUP BY day ORDER BY day
            """,
            rng,
        ).fetchall()
        log = recent_activity(con, 100, "date(l.created_at, 'localtime') BETWEEN ? AND ?", rng)

    finished_total = (totals["done"] or 0) + (totals["failed"] or 0)
    rate = round(100 * totals["done"] / finished_total) if finished_total else None
    max_dept = max([r["done"] or 0 for r in by_dept] + [1])
    max_daily = max([(r["done"] or 0) + (r["failed"] or 0) for r in daily] + [1])
    return render_template("reports.html", start=start, end=end, totals=totals, rate=rate,
                           by_dept=by_dept, by_agent=by_agent, daily=daily, log=log,
                           max_dept=max_dept, max_daily=max_daily)


# ---------------------------------------------------------------- notifications
@app.get("/notifications")
def notifications():
    with get_db() as con:
        rows = con.execute(
            "SELECT * FROM notifications WHERE user_id = ? ORDER BY id DESC LIMIT 100",
            (g.user["id"],),
        ).fetchall()
    return render_template("notifications.html", items=rows)


@app.post("/notifications/<int:notif_id>/read")
def notification_read(notif_id):
    with get_db() as con:
        row = con.execute("SELECT link FROM notifications WHERE id = ? AND user_id = ?",
                          (notif_id, g.user["id"])).fetchone()
        if row is None:
            abort(404)
        con.execute("UPDATE notifications SET is_read = 1 WHERE id = ?", (notif_id,))
    link = row["link"]
    # Hanya tautan internal (dibuat aplikasi sendiri) yang diikuti.
    if request.form.get("open") and link.startswith("/") and not link.startswith("//"):
        return redirect(link)
    return redirect(url_for("notifications"))


@app.post("/notifications/read-all")
def notifications_read_all():
    with get_db() as con:
        con.execute("UPDATE notifications SET is_read = 1 WHERE user_id = ? AND is_read = 0",
                    (g.user["id"],))
    flash("Semua notifikasi ditandai sudah dibaca.", "success")
    return redirect(url_for("notifications"))


# ---------------------------------------------------------------- settings
@app.get("/settings")
def settings():
    backups = []
    if g.is_owner:
        files = sorted(BACKUP_DIR.glob("*.db"), key=lambda p: p.stat().st_mtime, reverse=True)[:8]
        backups = [{"name": p.name, "size": round(p.stat().st_size / 1024, 1),
                    "time": datetime.fromtimestamp(p.stat().st_mtime)} for p in files]
    with get_db() as con:
        agent = con.execute("SELECT a.id, a.name, d.name AS dept FROM agents a JOIN departments d"
                            " ON d.id = a.department_id WHERE a.user_id = ?", (g.user["id"],)).fetchone()
    return render_template("settings.html", backups=backups, agent=agent)


@app.post("/settings/preferences")
def settings_preferences():
    theme = request.form.get("theme")
    refresh = form_int("refresh_seconds")
    if theme not in ("light", "dark") or refresh not in (0, 30, 60, 300):
        abort(400)
    with get_db() as con:
        con.execute(
            "INSERT INTO user_settings (user_id, theme, refresh_seconds) VALUES (?, ?, ?)"
            " ON CONFLICT(user_id) DO UPDATE SET theme = excluded.theme,"
            " refresh_seconds = excluded.refresh_seconds",
            (g.user["id"], theme, refresh),
        )
    flash("Preferensi tampilan disimpan.", "success")
    return redirect(url_for("settings"))


@app.post("/settings/password")
@limiter.limit("5 per minute")
def settings_password():
    current = request.form.get("current_password", "")
    new = request.form.get("new_password", "")
    confirm = request.form.get("confirm_password", "")
    with get_db() as con:
        row = con.execute("SELECT password_hash FROM users WHERE id = ?", (g.user["id"],)).fetchone()
        try:
            ok = check_password_hash(row["password_hash"], current)
        except (ValueError, TypeError):
            ok = False
        if not ok:
            flash("Password saat ini salah.", "error")
        elif len(new) < 12 or len(new) > 128:
            flash("Password baru harus 12–128 karakter.", "error")
        elif new != confirm:
            flash("Konfirmasi password tidak cocok.", "error")
        else:
            con.execute("UPDATE users SET password_hash = ? WHERE id = ?",
                        (generate_password_hash(new), g.user["id"]))
            s.audit(con, g.user["id"], "password_changed", "user", g.user["id"])
            flash("Password berhasil diubah.", "success")
    return redirect(url_for("settings"))


@app.post("/settings/backup")
@owner_required
def settings_backup():
    try:
        path = backup_database(DATABASE_PATH, "manual")
    except (sqlite3.Error, OSError):
        app.logger.exception("Backup gagal.")
        flash("Backup gagal dibuat.", "error")
        return redirect(url_for("settings"))
    with get_db() as con:
        s.audit(con, g.user["id"], "backup_created", "system", "database", {"file": path.name})
    flash(f"Backup dibuat: {path.name}", "success")
    return redirect(url_for("settings"))


# ---------------------------------------------------------------- penjaga biaya (tugas tetap Zahra)
def guard_agent(con):
    """Agen manajer yang bertugas menjaga biaya: Zahra, atau agen pertama di ruang Manager."""
    return con.execute(
        "SELECT a.id, a.name FROM agents a JOIN departments d ON d.id = a.department_id"
        " WHERE d.slug = 'manager' AND a.is_active = 1 ORDER BY a.name != 'Zahra', a.id LIMIT 1"
    ).fetchone()


def record_cost_check(report, actor_id=None, trigger="manual"):
    failed = [c["name"] for c in report["checks"] if not c["ok"]]
    con = s.connect(DATABASE_PATH)
    try:
        with con:
            guard = guard_agent(con)
            name = guard["name"] if guard else "Sistem"
            summary = "aman, tidak ada API berbayar atau tagihan baru" if report["ok"] \
                else "PERLU TINDAKAN — " + ", ".join(failed)
            s.audit(con, actor_id, "cost_check", "system", "cost_guard", {
                "ok": report["ok"], "summary": summary, "guard_by": name, "trigger": trigger,
                "at": report["at"], "checks": report["checks"],
            })
            if not report["ok"]:
                s.notify(con, s.owner_ids(con), "activity",
                         f"{name}: pemeriksaan biaya menemukan masalah ({', '.join(failed)})", "/")
    finally:
        con.close()


def last_cost_check(con):
    row = con.execute(
        "SELECT details, created_at FROM audit_log WHERE action = 'cost_check' ORDER BY id DESC LIMIT 1"
    ).fetchone()
    if row is None:
        return None
    try:
        data = json.loads(row["details"])
    except ValueError:
        return None
    data["when"] = s.fmt_dt(row["created_at"])
    return data


@app.post("/cost-check")
@owner_required
def cost_check():
    report = cost_guard.run_all()
    record_cost_check(report, g.user["id"])
    flash("Pemeriksaan biaya selesai: " + ("aman." if report["ok"] else "ADA TEMUAN, lihat detail."),
          "success" if report["ok"] else "error")
    target = request.form.get("next", "/")
    return redirect(target if target.startswith("/") and not target.startswith("//") else "/")


def startup_cost_check():
    """Zahra memeriksa biaya setiap kali aplikasi dijalankan (mis. setelah update)."""
    def work():
        try:
            record_cost_check(cost_guard.run_all(), None, "startup")
        except Exception:  # pemeriksaan tidak boleh menghentikan aplikasi
            app.logger.exception("Pemeriksaan biaya saat start gagal.")
    threading.Thread(target=work, daemon=True, name="startup-cost-check").start()


def supervise():
    """Putaran pengawasan Zahra: aturan lokal, tanpa Claude/kuota."""
    supervisor.review(DATABASE_PATH)
    supervisor.dispatch(DATABASE_PATH)
    supervisor.resume_paused(DATABASE_PATH)
    con = s.connect(DATABASE_PATH)
    try:
        recent = con.execute("SELECT 1 FROM audit_log WHERE action = 'cost_check'"
                             " AND created_at > datetime('now', ?)", (f"-{COST_CHECK_HOURS} hours",)).fetchone()
    finally:
        con.close()
    if not recent:
        record_cost_check(cost_guard.run_all(), None, "periodic")


COST_CHECK_HOURS = 6

if not os.getenv("OFFICE_SKIP_STARTUP_CHECK"):
    startup_cost_check()
    scheduler.start_loop(DATABASE_PATH, extra=supervise)   # tugas rutin + pengawasan


@app.get("/favicon.ico")
def favicon():
    return redirect(url_for("static", filename="img/logo.svg"))


@app.get("/api/health")
@limiter.exempt
def health():
    return jsonify({
        "status": "ok",
        "application": "Virtual AI Office V2",
        "mode": "local-development",
    })


if __name__ == "__main__":
    # Selalu 127.0.0.1: akses dari perangkat lain hanya lewat Tailscale Serve, bukan port terbuka.
    if PUBLIC_MODE:
        print(" * Mode akses jarak jauh: debug MATI, cookie hanya HTTPS. Buka lewat alamat Tailscale Anda.")
    app.run(debug=DEBUG_MODE, host="127.0.0.1", port=5000, threaded=True)
