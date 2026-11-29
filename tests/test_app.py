"""Pengujian end-to-end memakai SALINAN database (database utama tidak disentuh).

Jalankan:  .venv\\Scripts\\python -m unittest discover -s tests -v
"""
import json
import os
import shutil
import sqlite3
import sys
import tempfile
import time
import unittest
from contextlib import closing
from datetime import datetime
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

TMP = Path(tempfile.mkdtemp(prefix="office_test_"))
DB = TMP / "test.db"
shutil.copy(ROOT / "instance" / "office_v2.db", DB)
os.environ["OFFICE_DB_PATH"] = str(DB)
os.environ["OFFICE_SKIP_STARTUP_CHECK"] = "1"

import migrate  # noqa: E402
migrate.BACKUP_DIR = TMP / "backups"
migrate.apply_migrations(DB, make_backup=False)

from werkzeug.security import generate_password_hash  # noqa: E402
import app as office  # noqa: E402

office.BACKUP_DIR = migrate.BACKUP_DIR
REAL_AUTH_CHECK = office.agent_runner.auth_check
REAL_CALL_CLAUDE = office.agent_runner.call_claude
PASSWORD = "uji-password-panjang-123"

con = sqlite3.connect(DB)
con.execute("PRAGMA foreign_keys = ON")
OWNER = con.execute("INSERT INTO users (username, password_hash, role) VALUES ('t_owner', ?, 'owner')",
                    (generate_password_hash(PASSWORD),)).lastrowid
AGENT_USER = con.execute("INSERT INTO users (username, password_hash, role) VALUES ('t_agent', ?, 'agent')",
                         (generate_password_hash(PASSWORD),)).lastrowid
DATA_DEPT = con.execute("SELECT id FROM departments WHERE slug = 'data'").fetchone()[0]
FIN_DEPT = con.execute("SELECT id FROM departments WHERE slug = 'finance'").fetchone()[0]
AGENT = con.execute("SELECT id FROM agents WHERE name = 'Raka'").fetchone()[0]
con.execute("UPDATE agents SET user_id = ? WHERE id = ?", (AGENT_USER, AGENT))
con.commit()
con.close()


def db():
    c = sqlite3.connect(DB)
    c.row_factory = sqlite3.Row
    return c


class Base(unittest.TestCase):
    def setUp(self):
        office.app.config["WTF_CSRF_ENABLED"] = False
        office.limiter.enabled = False
        self.c = office.app.test_client()
        # Jangan pernah memanggil Claude Code CLI sungguhan di test (kuota pengguna).
        p = mock.patch.object(office.agent_runner, "auth_check", return_value=(False, "CLI belum login (test)"))
        self.auth = p.start()
        self.addCleanup(p.stop)
        q = mock.patch.object(office.agent_runner, "call_claude", side_effect=AssertionError("CLI dipanggil"))
        self.call = q.start()
        self.addCleanup(q.stop)
        r = mock.patch.object(office.agent_runner, "cli_auth_status", return_value=None)
        r.start()
        self.addCleanup(r.stop)

    def login_as(self, user_id):
        with self.c.session_transaction() as sess:
            sess["user_id"] = user_id

    def new_task(self, **kw):
        data = {"title": "Analisis data campaign", "description": "uji", "department_id": DATA_DEPT,
                "agent_id": AGENT, "priority": "high", "deadline": "2026-12-01T15:00"}
        data.update(kw)
        self.login_as(OWNER)
        r = self.c.post("/tasks/new", data=data)
        self.assertEqual(r.status_code, 302, r.data[:300])
        return int(r.headers["Location"].rstrip("/").split("/")[-1])


class AuthTests(Base):
    def test_requires_login(self):
        self.assertIn("/login", self.c.get("/").headers["Location"])
        self.assertIn("/login", self.c.get("/tasks").headers["Location"])
        self.assertEqual(self.c.get("/api/office").status_code, 401)
        self.assertEqual(self.c.post("/tasks/new", data={}).status_code, 401)
        self.assertEqual(self.c.get("/api/health").status_code, 200)

    def test_login_logout_and_audit(self):
        r = self.c.post("/login", data={"username": "t_owner", "password": "salah"})
        self.assertEqual(r.status_code, 401)
        r = self.c.post("/login", data={"username": "t_owner", "password": PASSWORD})
        self.assertEqual(r.status_code, 302)
        self.assertEqual(self.c.get("/").status_code, 200)
        self.assertEqual(self.c.post("/logout").status_code, 302)
        self.assertIn("/login", self.c.get("/").headers["Location"])
        actions = [r["action"] for r in db().execute(
            "SELECT action FROM audit_log WHERE actor_id = ? ORDER BY id", (OWNER,))]
        self.assertIn("login_success", actions)
        self.assertIn("logout", actions)

    def test_rate_limit(self):
        office.limiter.enabled = True
        office.limiter.reset()
        codes = [self.c.post("/login", data={"username": "x", "password": "y"}).status_code for _ in range(6)]
        self.assertEqual(codes[-1], 429)
        office.limiter.reset()

    def test_csrf(self):
        office.app.config["WTF_CSRF_ENABLED"] = True
        self.login_as(OWNER)
        self.assertEqual(self.c.post("/settings/preferences", data={"theme": "dark", "refresh_seconds": 0}).status_code, 400)

    def test_inactive_user_session_dropped(self):
        c = db()
        uid = c.execute("INSERT INTO users (username, password_hash, role, is_active) VALUES ('t_off', 'x', 'owner', 0)").lastrowid
        c.commit()
        self.login_as(uid)
        self.assertIn("/login", self.c.get("/").headers["Location"])

    def test_security_headers(self):
        h = self.c.get("/login").headers
        self.assertEqual(h["X-Frame-Options"], "DENY")
        self.assertIn("script-src 'self'", h["Content-Security-Policy"])
        self.assertEqual(h["X-Content-Type-Options"], "nosniff")


class OwnerPages(Base):
    def test_all_pages_render(self):
        tid = self.new_task()
        self.login_as(OWNER)
        for url in ["/", "/office", "/agents", f"/agents/{AGENT}", "/agents/new", f"/agents/{AGENT}/edit",
                    f"/departments/{DATA_DEPT}", "/departments/new", f"/departments/{DATA_DEPT}/edit",
                    "/tasks", "/tasks?tab=failed&q=50%25_x", "/tasks/new", f"/tasks/{tid}", f"/tasks/{tid}/edit",
                    "/approvals", "/approvals?tab=decided", "/approvals/1", "/reports",
                    "/reports?from=2026-01-01&to=2026-12-31", "/reports?from=bad", "/notifications", "/settings"]:
            r = self.c.get(url)
            self.assertEqual(r.status_code, 200, url)
        data = self.c.get("/api/office").get_json()
        self.assertLessEqual({"data", "content", "research", "finance", "software", "freelance",
                              "meeting", "opportunity", "manager", "lounge"}, {r["slug"] for r in data["rooms"]})
        data_room = next(r for r in data["rooms"] if r["slug"] == "data")
        self.assertTrue(any(t["id"] == tid for t in data_room["tasks"]))
        self.assertEqual(self.c.get("/tasks/999999").status_code, 404)


class AgentCrud(Base):
    def test_agent_lifecycle(self):
        self.login_as(OWNER)
        r = self.c.post("/agents/new", data={"name": "Rani", "title": "Agen Data", "department_id": DATA_DEPT})
        self.assertEqual(r.status_code, 302)
        aid = int(r.headers["Location"].split("/")[-1])
        r = self.c.post(f"/agents/{aid}/edit", data={"name": "Rani S", "title": "Agen Data", "department_id": FIN_DEPT})
        self.assertEqual(r.status_code, 302)
        self.assertEqual(db().execute("SELECT department_id FROM agents WHERE id = ?", (aid,)).fetchone()[0], FIN_DEPT)
        self.c.post(f"/agents/{aid}/toggle")
        self.assertEqual(db().execute("SELECT is_active FROM agents WHERE id = ?", (aid,)).fetchone()[0], 0)
        self.c.post(f"/agents/{aid}/toggle")
        # invalid: departemen fasilitas, akun owner
        lounge = db().execute("SELECT id FROM departments WHERE slug = 'lounge'").fetchone()[0]
        self.c.post("/agents/new", data={"name": "X", "department_id": lounge})
        self.c.post("/agents/new", data={"name": "Y", "department_id": DATA_DEPT, "user_id": OWNER})
        self.assertIsNone(db().execute("SELECT id FROM agents WHERE name IN ('X', 'Y')").fetchone())
        # hapus ditolak jika punya tugas
        tid = self.new_task(agent_id=aid, department_id=FIN_DEPT)
        self.c.post(f"/agents/{aid}/delete")
        self.assertIsNotNone(db().execute("SELECT id FROM agents WHERE id = ?", (aid,)).fetchone())
        r = self.c.post("/agents/new", data={"name": "Sementara", "department_id": DATA_DEPT})
        tmp = int(r.headers["Location"].split("/")[-1])
        self.c.post(f"/agents/{tmp}/delete")
        self.assertIsNone(db().execute("SELECT id FROM agents WHERE id = ?", (tmp,)).fetchone())
        self.assertTrue(tid)

    def test_department_crud(self):
        self.login_as(OWNER)
        r = self.c.post("/departments/new", data={"name": "Legal", "color": "indigo", "kind": "department"})
        self.assertEqual(r.status_code, 302)
        did = int(r.headers["Location"].split("/")[-1])
        self.c.post(f"/departments/{did}/edit", data={"name": "Legal & Compliance", "color": "pink", "kind": "department"})
        row = db().execute("SELECT name, color, slug FROM departments WHERE id = ?", (did,)).fetchone()
        self.assertEqual((row["name"], row["color"], row["slug"]), ("Legal & Compliance", "pink", "legal"))
        self.c.post(f"/departments/{did}/edit", data={"name": "Z", "color": "evil;color", "kind": "department"})
        self.assertEqual(db().execute("SELECT color FROM departments WHERE id = ?", (did,)).fetchone()[0], "pink")
        self.assertIn("legal", {r["slug"] for r in self.c.get("/api/office").get_json()["rooms"]})


class TaskFlow(Base):
    def test_validation_and_xss(self):
        self.login_as(OWNER)
        fin_agent = db().execute("SELECT id FROM agents WHERE department_id != ? LIMIT 1", (DATA_DEPT,)).fetchone()[0]
        before = db().execute("SELECT COUNT(*) FROM tasks").fetchone()[0]
        self.c.post("/tasks/new", data={"title": "x", "department_id": DATA_DEPT, "agent_id": fin_agent, "priority": "high"})
        self.c.post("/tasks/new", data={"title": "", "department_id": DATA_DEPT, "priority": "high"})
        self.c.post("/tasks/new", data={"title": "x", "department_id": DATA_DEPT, "priority": "nope"})
        self.c.post("/tasks/new", data={"title": "x", "department_id": DATA_DEPT, "priority": "high", "difficulty": "extreme"})
        self.assertEqual(db().execute("SELECT COUNT(*) FROM tasks").fetchone()[0], before)

    def test_difficulty_sets_claude_level(self):
        expected = {"low": "Claude Haiku", "medium": "Claude Sonnet", "high": "Claude Opus"}
        for level, model in expected.items():
            tid = self.new_task(title=f"Kesulitan {level}", difficulty=level)
            self.assertEqual(db().execute("SELECT difficulty FROM tasks WHERE id = ?", (tid,)).fetchone()[0], level)
            self.assertIn(model, self.c.get(f"/tasks/{tid}").get_data(as_text=True))
            room = next(r for r in self.c.get("/api/office").get_json()["rooms"] if r["slug"] == "data")
            self.assertEqual(next(t for t in room["tasks"] if t["id"] == tid)["model"], model)
        # agen yang bekerja memakai level dari tugas tersulitnya
        self.login_as(AGENT_USER)
        hard = db().execute("SELECT id FROM tasks WHERE title = 'Kesulitan high'").fetchone()[0]
        self.c.post(f"/tasks/{hard}/status", data={"status": "in_progress"})
        self.login_as(OWNER)
        agents = [a for r in self.c.get("/api/office").get_json()["rooms"] if r["slug"] == "data" for a in r["agents"]]
        self.assertEqual(next(a for a in agents if a["id"] == AGENT)["model"], "Claude Opus")
        tid = self.new_task(title="<script>alert(1)</script>")
        html = self.c.get(f"/tasks/{tid}").get_data(as_text=True)
        self.assertNotIn("<script>alert(1)</script>", html)
        self.assertIn("&lt;script&gt;", html)

    def test_agent_permissions_and_approval(self):
        tid = self.new_task()
        other = self.new_task(agent_id="", title="Tugas lain")
        # notifikasi ke akun agen
        self.assertTrue(db().execute("SELECT 1 FROM notifications WHERE user_id = ? AND link = ?",
                                     (AGENT_USER, f"/tasks/{tid}")).fetchone())
        self.login_as(AGENT_USER)
        for url in ["/reports", "/agents/new", f"/tasks/{tid}/edit", f"/departments/{DATA_DEPT}/edit"]:
            self.assertEqual(self.c.get(url).status_code, 403, url)
        self.assertEqual(self.c.post("/tasks/new", data={"title": "x"}).status_code, 403)
        self.assertEqual(self.c.post(f"/agents/{AGENT}/delete").status_code, 403)
        self.assertEqual(self.c.post("/settings/backup").status_code, 403)
        self.assertEqual(self.c.get(f"/tasks/{other}").status_code, 404)  # IDOR
        self.assertEqual(self.c.post(f"/tasks/{other}/status", data={"status": "done"}).status_code, 404)
        self.assertNotIn("Tugas lain", self.c.get("/tasks").get_data(as_text=True))
        self.assertEqual(self.c.get(f"/tasks/{tid}").status_code, 200)
        # transisi tidak sah
        self.assertEqual(self.c.post(f"/tasks/{tid}/status", data={"status": "done"}).status_code, 403)
        self.c.post(f"/tasks/{tid}/status", data={"status": "in_progress", "progress": 40})
        row = db().execute("SELECT status, progress, started_at FROM tasks WHERE id = ?", (tid,)).fetchone()
        self.assertEqual((row["status"], row["progress"]), ("in_progress", 40))
        self.assertIsNotNone(row["started_at"])
        # ajukan persetujuan
        self.c.post(f"/tasks/{tid}/request-approval", data={"reason": "Butuh akses data pelanggan"})
        appr = db().execute("SELECT id, status FROM approvals WHERE task_id = ?", (tid,)).fetchone()
        self.assertEqual(appr["status"], "pending")
        self.assertTrue(db().execute("SELECT 1 FROM notifications WHERE user_id = ? AND kind = 'approval'", (OWNER,)).fetchone())
        self.assertEqual(self.c.post(f"/approvals/{appr['id']}/decision", data={"decision": "approved"}).status_code, 403)
        # owner memutuskan
        self.login_as(OWNER)
        self.assertEqual(self.c.post(f"/approvals/{appr['id']}/decision", data={"decision": "maybe"}).status_code, 400)
        self.c.post(f"/approvals/{appr['id']}/decision", data={"decision": "approved", "note": "Lanjutkan"})
        a = db().execute("SELECT status, decision_note, decided_by FROM approvals WHERE id = ?", (appr["id"],)).fetchone()
        self.assertEqual((a["status"], a["decision_note"], a["decided_by"]), ("approved", "Lanjutkan", OWNER))
        self.assertEqual(db().execute("SELECT status FROM tasks WHERE id = ?", (tid,)).fetchone()[0], "in_progress")
        # keputusan ulang ditolak
        self.c.post(f"/approvals/{appr['id']}/decision", data={"decision": "rejected"})
        self.assertEqual(db().execute("SELECT status FROM approvals WHERE id = ?", (appr["id"],)).fetchone()[0], "approved")
        n_decisions = db().execute("SELECT COUNT(*) FROM audit_log WHERE action = 'approval_decision' AND entity_id = ?",
                                   (str(appr["id"]),)).fetchone()[0]
        self.assertEqual(n_decisions, 1)
        # agen menyelesaikan
        self.login_as(AGENT_USER)
        self.c.post(f"/tasks/{tid}/status", data={"status": "done"})
        row = db().execute("SELECT status, progress, finished_at FROM tasks WHERE id = ?", (tid,)).fetchone()
        self.assertEqual((row["status"], row["progress"]), ("done", 100))
        self.assertIsNotNone(row["finished_at"])
        self.assertEqual(self.c.get("/").status_code, 200)
        history = self.c.get(f"/tasks/{tid}").get_data(as_text=True)
        self.assertIn("Selesai", history)

    def test_rejection_fails_task(self):
        tid = self.new_task(title="Riset kompetitor")
        self.c.post(f"/tasks/{tid}/request-approval", data={"reason": "Anggaran riset"})
        aid = db().execute("SELECT id FROM approvals WHERE task_id = ?", (tid,)).fetchone()[0]
        self.c.post(f"/approvals/{aid}/decision", data={"decision": "rejected", "note": "Tidak sekarang", "back": "detail"})
        self.assertEqual(db().execute("SELECT status FROM tasks WHERE id = ?", (tid,)).fetchone()[0], "failed")
        self.assertIn("Tidak sekarang", self.c.get(f"/approvals/{aid}").get_data(as_text=True))


class ClaudeRunTests(Base):
    def wait_run(self, task_id):
        for _ in range(50):
            row = db().execute("SELECT * FROM task_runs WHERE task_id = ? ORDER BY id DESC", (task_id,)).fetchone()
            if row and row["status"] != "running":
                return row
            time.sleep(0.1)
        self.fail("pengerjaan tidak selesai")

    def test_blocked_when_cli_not_ready(self):
        tid = self.new_task(title="Run blocked")
        self.c.post(f"/tasks/{tid}/run")
        self.assertIsNone(db().execute("SELECT 1 FROM task_runs WHERE task_id = ?", (tid,)).fetchone())
        self.assertIn("CLI belum login", self.c.get(f"/tasks/{tid}").get_data(as_text=True))

    def test_run_uses_model_by_difficulty(self):
        self.auth.return_value = (True, "ok")
        self.call.side_effect = None
        self.call.return_value = (True, "## Hasil\n<b>aman</b>")
        tid = self.new_task(title="Run opus", difficulty="high")
        self.login_as(AGENT_USER)
        self.c.post(f"/tasks/{tid}/run")
        run = self.wait_run(tid)
        self.assertEqual((run["status"], run["model"], run["difficulty"]), ("done", "Claude Opus", "high"))
        self.assertEqual(self.call.call_args.args[1], "high")
        self.assertEqual(db().execute("SELECT status FROM tasks WHERE id = ?", (tid,)).fetchone()[0], "in_progress")
        html = self.c.get(f"/tasks/{tid}").get_data(as_text=True)
        self.assertIn("&lt;b&gt;aman&lt;/b&gt;", html)  # keluaran Claude di-escape
        # agen lain/tugas lain: tidak boleh
        other = self.new_task(agent_id="", title="Bukan milik agen")
        self.login_as(AGENT_USER)
        self.assertEqual(self.c.post(f"/tasks/{other}/run").status_code, 404)

    def test_failed_run_recorded_and_done_task_refused(self):
        self.auth.return_value = (True, "ok")
        self.call.side_effect = None
        self.call.return_value = (False, "API Error: 500")
        tid = self.new_task(title="Run gagal", difficulty="low")
        self.c.post(f"/tasks/{tid}/run")
        run = self.wait_run(tid)
        self.assertEqual((run["status"], run["error"], run["model"]), ("failed", "API Error: 500", "Claude Haiku"))
        self.c.post(f"/tasks/{tid}/status", data={"status": "done"})
        self.c.post(f"/tasks/{tid}/run")
        self.assertEqual(db().execute("SELECT COUNT(*) FROM task_runs WHERE task_id = ?", (tid,)).fetchone()[0], 1)

    def test_billing_guards(self):
        runner = office.agent_runner
        with mock.patch.dict(os.environ, {"ANTHROPIC_API_KEY": "x", "CLAUDE_CODE_USE_BEDROCK": "1", "PATH": os.environ.get("PATH", "")}):
            env = runner._env()
        self.assertNotIn("ANTHROPIC_API_KEY", env)
        self.assertNotIn("CLAUDE_CODE_USE_BEDROCK", env)
        cases = [
            ({"loggedIn": True, "authMethod": "apiKey", "apiProvider": "firstParty"}, False),
            ({"loggedIn": False, "authMethod": "none", "apiProvider": "firstParty"}, False),
            ({"loggedIn": True, "authMethod": "claude.ai", "apiProvider": "bedrock"}, False),
            ({"loggedIn": True, "authMethod": "claude.ai", "apiProvider": "firstParty"}, True),
        ]
        for info, expected in cases:
            with mock.patch.object(runner, "cli_auth_status", return_value=info):
                ok, msg = REAL_AUTH_CHECK(force=True)
            self.assertEqual(ok, expected, info)
            if info["authMethod"] == "apiKey":
                self.assertIn("bukan akun langganan", msg)


class RosterAndProfileTests(Base):
    def test_roster_migration(self):
        rows = {r["name"]: r for r in db().execute(
            "SELECT a.name, a.title, a.is_active, d.slug FROM agents a JOIN departments d ON d.id = a.department_id")}
        for name in ["Zahra", "Deny", "Raka", "Dina", "Zul", "Naya", "Maya", "Sonya", "Fatma", "Tom", "Reza",
                     "Rina", "Fara", "Arya", "Luna", "Vino", "Reno", "Dara", "Sena", "Rio", "Niko", "Denis",
                     "Kira", "Anton", "Research Analyst"]:
            self.assertIn(name, rows)
            self.assertEqual(rows[name]["is_active"], 1, name)
        self.assertEqual(rows["Anton"]["slug"], "qa")
        self.assertEqual(rows["Tom"]["slug"], "investment")
        self.assertEqual(rows["Zahra"]["title"], "AI Manager / Chief of Staff")
        self.assertEqual(rows["Virtual Assistant"]["is_active"], 0)   # digabung ke Zahra (007)
        self.assertNotIn("Data Analyst", rows)  # diganti nama menjadi Raka (riwayat tetap)

    def test_agent_profile_api(self):
        tid = self.new_task(title="Profil aktif", difficulty="high")
        self.login_as(OWNER)
        a = self.c.get(f"/api/agents/{AGENT}").get_json()
        self.assertEqual((a["name"], a["dept"]["name"], a["can_manage"]), ("Raka", "Data", True))
        task = next(t for t in a["tasks"] if t["id"] == tid)
        self.assertEqual((task["stage"], task["model"]), (0, "Claude Opus"))
        self.assertEqual(a["stages"][0], "Menunggu")
        # agen lain hanya melihat identitas, bukan tugas/riwayat
        other = db().execute("SELECT id FROM agents WHERE name = 'Tom'").fetchone()[0]
        self.login_as(AGENT_USER)
        b = self.c.get(f"/api/agents/{other}").get_json()
        self.assertEqual((b["can_see_tasks"], b["tasks"], b["history"], b["can_manage"]), (False, [], [], False))
        self.assertTrue(self.c.get(f"/api/agents/{AGENT}").get_json()["can_see_tasks"])
        self.assertEqual(self.c.get("/api/agents/999999").status_code, 404)
        for page in ["/", "/office"]:
            self.assertIn('id="agent-modal"', self.c.get(page).get_data(as_text=True))

    def test_chat(self):
        tom = db().execute("SELECT id FROM agents WHERE name = 'Tom'").fetchone()[0]
        self.login_as(AGENT_USER)
        self.assertEqual(self.c.get(f"/api/agents/{tom}/chat").status_code, 403)
        self.assertEqual(self.c.post(f"/api/agents/{tom}/chat", data={"message": "hai"}).status_code, 403)
        self.login_as(OWNER)
        self.assertEqual(self.c.post(f"/api/agents/{tom}/chat", data={"message": "hai"}).status_code, 409)  # CLI belum siap
        self.auth.return_value = (True, "ok")
        self.assertEqual(self.c.post(f"/api/agents/{tom}/chat", data={"message": ""}).status_code, 400)
        self.call.side_effect = None
        self.call.return_value = (True, "Halo Owner, saya Tom.")
        self.assertEqual(self.c.post(f"/api/agents/{tom}/chat", data={"message": "Apa kabar?"}).status_code, 200)
        for _ in range(50):
            data = self.c.get(f"/api/agents/{tom}/chat").get_json()
            if not data["pending"]:
                break
            time.sleep(0.1)
        self.assertEqual([m["role"] for m in data["messages"]][-2:], ["user", "agent"])
        self.assertEqual(data["messages"][-1]["content"], "Halo Owner, saya Tom.")
        prompt, level = self.call.call_args.args
        self.assertEqual(level, "low")
        self.assertIn("Tom", prompt)
        self.assertIn("Tidak berwenang mengeksekusi transaksi", prompt)
        va = db().execute("SELECT id FROM agents WHERE name = 'Document Specialist'").fetchone()[0]
        self.assertEqual(self.c.post(f"/api/agents/{va}/chat", data={"message": "hai"}).status_code, 409)


class CostGuardTests(Base):
    def zahra(self):
        return db().execute("SELECT id FROM agents WHERE name = 'Zahra'").fetchone()[0]

    def test_owner_runs_check_and_sees_result(self):
        self.login_as(AGENT_USER)
        self.assertEqual(self.c.post("/cost-check").status_code, 403)
        self.login_as(OWNER)
        r = self.c.post("/cost-check", data={"next": "/office"})
        self.assertEqual(r.headers["Location"], "/office")
        row = db().execute("SELECT actor_id, details FROM audit_log WHERE action = 'cost_check' ORDER BY id DESC").fetchone()
        details = json.loads(row["details"])
        self.assertEqual((row["actor_id"], details["ok"], details["guard_by"]), (OWNER, True, "Zahra"))
        html = self.c.get("/").get_data(as_text=True)
        self.assertIn("Penjaga Biaya", html)
        self.assertIn("Zahra memeriksa biaya", html)
        a = self.c.get(f"/api/agents/{self.zahra()}").get_json()
        self.assertTrue(a["is_guard"])
        self.assertTrue(a["guard"]["ok"])
        self.assertFalse(self.c.get(f"/api/agents/{AGENT}").get_json()["is_guard"])
        # open redirect ditolak
        self.assertEqual(self.c.post("/cost-check", data={"next": "//evil.example"}).headers["Location"], "/")

    def test_failing_check_notifies_owner(self):
        bad = {"ok": False, "at": "x", "checks": [{"name": "Paket terpasang", "ok": False, "detail": "Paket baru: openai"}]}
        with mock.patch.object(office.cost_guard, "run_all", return_value=bad):
            self.login_as(OWNER)
            self.c.post("/cost-check")
        note = db().execute("SELECT title FROM notifications WHERE user_id = ? ORDER BY id DESC", (OWNER,)).fetchone()
        self.assertIn("Paket terpasang", note["title"])
        self.assertIn("PERLU TINDAKAN", self.c.get("/").get_data(as_text=True))
        office.record_cost_check(office.cost_guard.run_all(), None, "startup")  # pulihkan status aman

    def test_zahra_chat_knows_guard(self):
        self.login_as(OWNER)
        self.c.post("/cost-check")
        self.auth.return_value = (True, "ok")
        self.call.side_effect = None
        self.call.return_value = (True, "Semua aman.")
        self.c.post(f"/api/agents/{self.zahra()}/chat", data={"message": "Ada tagihan baru?"})
        for _ in range(50):
            if not self.c.get(f"/api/agents/{self.zahra()}/chat").get_json()["pending"]:
                break
            time.sleep(0.1)
        prompt = self.call.call_args.args[0]
        self.assertIn("Penjaga Biaya", prompt)
        self.assertIn("Paket terpasang", prompt)


class RoutineTests(Base):
    def make(self, **kw):
        data = {"title": "Laporan harian", "description": "rekap", "department_id": DATA_DEPT, "agent_id": AGENT,
                "priority": "medium", "difficulty": "low", "start_time": "09:00", "days": ["0", "2", "4"],
                "mode": "manual"}
        data.update(kw)
        self.login_as(OWNER)
        r = self.c.post("/routines/new", data=data)
        self.assertEqual(r.status_code, 302, r.get_data(as_text=True)[:300])
        return db().execute("SELECT * FROM routines ORDER BY id DESC").fetchone()

    def test_owner_only_and_validation(self):
        self.login_as(AGENT_USER)
        self.assertEqual(self.c.get("/routines").status_code, 403)
        self.assertEqual(self.c.post("/routines/new", data={}).status_code, 403)
        self.login_as(OWNER)
        before = db().execute("SELECT COUNT(*) FROM routines").fetchone()[0]
        base = {"title": "x", "department_id": DATA_DEPT, "priority": "medium", "difficulty": "low", "mode": "manual"}
        self.c.post("/routines/new", data=dict(base, start_time="09:00"))                       # tanpa hari
        self.c.post("/routines/new", data=dict(base, start_time="25:00", days=["1"]))           # jam salah
        self.c.post("/routines/new", data=dict(base, start_time="09:00", days=["1"], mode="x"))  # mode salah
        self.assertEqual(db().execute("SELECT COUNT(*) FROM routines").fetchone()[0], before)
        for url in ["/routines", "/routines/new", "/tasks"]:
            self.assertEqual(self.c.get(url).status_code, 200, url)

    def test_scheduler_creates_once_on_selected_days(self):
        r = self.make(title="Rutin Rabu", days=["2"], start_time="09:00")
        wed_early = datetime(2026, 12, 2, 8, 59)     # Rabu, sebelum jam mulai
        wed = datetime(2026, 12, 2, 9, 0)
        thu = datetime(2026, 12, 3, 9, 30)           # Kamis, tidak dipilih
        sch = office.scheduler
        self.assertNotIn(r["id"], self.created(sch.run_due(DB, wed_early)))
        made = sch.run_due(DB, wed)
        mine = [t for t in made if db().execute("SELECT routine_id FROM tasks WHERE id = ?", (t,)).fetchone()[0] == r["id"]]
        self.assertEqual(len(mine), 1)
        self.assertEqual(self.created(sch.run_due(DB, datetime(2026, 12, 2, 18, 0))), set())   # tidak dobel
        self.assertNotIn(r["id"], self.created(sch.run_due(DB, thu)))
        task = db().execute("SELECT * FROM tasks WHERE id = ?", (mine[0],)).fetchone()
        self.assertEqual((task["status"], task["agent_id"], task["difficulty"]), ("queued", AGENT, "low"))
        note = db().execute("SELECT title FROM notifications WHERE user_id = ? AND link = ?",
                            (AGENT_USER, f"/tasks/{mine[0]}")).fetchone()
        self.assertIn("Rutin Rabu", note["title"])
        fresh = db().execute("SELECT * FROM routines WHERE id = ?", (r["id"],)).fetchone()
        nxt = sch.next_run(fresh, datetime(2026, 12, 2, 10, 0))
        self.assertEqual(nxt, datetime(2026, 12, 9, 9, 0))

    def created(self, task_ids):
        return {db().execute("SELECT routine_id FROM tasks WHERE id = ?", (t,)).fetchone()[0] for t in task_ids}

    def test_auto_mode_runs_claude_or_reports_why_not(self):
        r = self.make(title="Rutin otomatis", mode="auto", days=["0", "1", "2", "3", "4", "5", "6"], start_time="00:00")
        # CLI belum siap -> tugas tetap di antrean, Owner diberi tahu
        task_id = office.scheduler.trigger(DB, db(), r, datetime.now(), None, forced=True)
        self.assertEqual(db().execute("SELECT status FROM tasks WHERE id = ?", (task_id,)).fetchone()[0], "queued")
        note = db().execute("SELECT title FROM notifications WHERE user_id = ? ORDER BY id DESC", (OWNER,)).fetchone()
        self.assertIn("belum bisa dikerjakan", note["title"])
        # CLI siap -> agen langsung mengerjakan dengan level sesuai kesulitan
        self.auth.return_value = (True, "ok")
        self.call.side_effect = None
        self.call.return_value = (True, "selesai")
        self.login_as(OWNER)
        r2 = self.c.post(f"/routines/{r['id']}/run")
        tid = int(r2.headers["Location"].split("/")[-1])
        for _ in range(50):
            run = db().execute("SELECT status, model FROM task_runs WHERE task_id = ?", (tid,)).fetchone()
            if run and run["status"] != "running":
                break
            time.sleep(0.1)
        self.assertEqual((run["status"], run["model"]), ("done", "Claude Haiku"))

    def test_toggle_delete_keeps_tasks(self):
        r = self.make(title="Rutin hapus")
        self.c.post(f"/routines/{r['id']}/toggle")
        self.assertEqual(db().execute("SELECT is_active FROM routines WHERE id = ?", (r["id"],)).fetchone()[0], 0)
        tid = int(self.c.post(f"/routines/{r['id']}/run").headers["Location"].split("/")[-1])
        self.c.post(f"/routines/{r['id']}/delete")
        self.assertIsNone(db().execute("SELECT 1 FROM routines WHERE id = ?", (r["id"],)).fetchone())
        self.assertIsNotNone(db().execute("SELECT 1 FROM tasks WHERE id = ?", (tid,)).fetchone())

    def test_popup_poll_and_service_worker(self):
        self.make(title="Rutin notif")
        self.login_as(AGENT_USER)
        last = db().execute("SELECT MAX(id) FROM notifications WHERE user_id = ?", (AGENT_USER,)).fetchone()[0] or 0
        self.assertIn(f'data-last-notif="{last}"', self.c.get("/").get_data(as_text=True))
        self.login_as(OWNER)
        r = db().execute("SELECT * FROM routines WHERE title = 'Rutin notif'").fetchone()
        self.c.post(f"/routines/{r['id']}/run")
        self.login_as(AGENT_USER)
        items = self.c.get(f"/api/notifications/poll?after={last}").get_json()["items"]
        self.assertTrue(any("Rutin notif" in i["title"] for i in items))
        owner_only = db().execute("SELECT MAX(id) FROM notifications WHERE user_id = ?", (OWNER,)).fetchone()[0]
        self.assertNotIn(owner_only, [i["id"] for i in items])   # hanya milik sendiri
        sw = self.c.get("/sw.js")
        self.assertEqual(sw.status_code, 200)
        self.assertIn("javascript", sw.headers["Content-Type"])


class SkillTests(Base):
    def test_load_skills_safely(self):
        runner = office.agent_runner
        self.assertEqual([s["name"] for s in runner.load_skills("software")], ["Ponytail"])
        self.assertEqual(runner.load_skills("data"), [])
        self.assertEqual(runner.load_skills("../software"), [])   # tidak bisa keluar folder skill
        self.assertEqual(runner.load_skills(None), [])

    def test_software_tasks_and_chat_use_skill(self):
        self.auth.return_value = (True, "ok")
        self.call.side_effect = None
        self.call.return_value = (True, "ok")
        soft = db().execute("SELECT id FROM departments WHERE slug = 'software'").fetchone()[0]
        reno = db().execute("SELECT id FROM agents WHERE name = 'Reno'").fetchone()[0]
        prompts = {}
        for name, dept, agent in [("Skill software", soft, reno), ("Skill data", DATA_DEPT, AGENT)]:
            tid = self.new_task(title=name, department_id=dept, agent_id=agent)
            self.c.post(f"/tasks/{tid}/run")
            for _ in range(50):
                if db().execute("SELECT 1 FROM task_runs WHERE task_id = ? AND status != 'running'", (tid,)).fetchone():
                    break
                time.sleep(0.1)
            prompts[name] = self.call.call_args.args[0]
        self.assertIn("Skill: Ponytail", prompts["Skill software"])
        self.assertNotIn("Skill: Ponytail", prompts["Skill data"])
        self.c.post(f"/api/agents/{reno}/chat", data={"message": "Bagaimana pendekatanmu?"})
        for _ in range(50):
            if not self.c.get(f"/api/agents/{reno}/chat").get_json()["pending"]:
                break
            time.sleep(0.1)
        self.assertIn("Skill divisi Anda: Ponytail", self.call.call_args.args[0])   # chat: nama skill saja (hemat kuota)
        self.assertEqual([s["name"] for s in self.c.get(f"/api/agents/{reno}").get_json()["skills"]], ["Ponytail"])
        self.assertEqual(self.c.get(f"/api/agents/{AGENT}").get_json()["skills"], [])
        self.assertIn("Ponytail", self.c.get(f"/agents/{reno}").get_data(as_text=True))
        soft = db().execute("SELECT id FROM departments WHERE slug = 'software'").fetchone()[0]
        self.assertIn("Ponytail", self.c.get(f"/departments/{soft}").get_data(as_text=True))
        self.login_as(AGENT_USER)   # semua akun boleh melihat daftar skill
        page = self.c.get("/skills").get_data(as_text=True)
        self.assertIn("Ponytail", page)
        self.assertIn("Reno", page)


class CreateRunDeleteTests(Base):
    def test_task_run_now_option(self):
        self.auth.return_value = (True, "ok")
        self.call.side_effect = None
        self.call.return_value = (True, "selesai")
        tid = self.new_task(title="Langsung kerjakan", run_now="1")
        for _ in range(50):
            run = db().execute("SELECT status FROM task_runs WHERE task_id = ?", (tid,)).fetchone()
            if run and run["status"] != "running":
                break
            time.sleep(0.1)
        self.assertEqual(run["status"], "done")
        tid2 = self.new_task(title="Masuk antrean", run_now="0")
        self.assertIsNone(db().execute("SELECT 1 FROM task_runs WHERE task_id = ?", (tid2,)).fetchone())
        self.assertEqual(db().execute("SELECT status FROM tasks WHERE id = ?", (tid2,)).fetchone()[0], "queued")

    def test_task_form_schedule_kind(self):
        self.login_as(OWNER)
        page = self.c.get("/tasks/new").get_data(as_text=True)
        self.assertIn('name="start_time"', page)
        self.assertIn('name="days"', page)
        base = {"department_id": DATA_DEPT, "priority": "medium", "difficulty": "low",
                "start_time": "07:30", "days": ["0", "2"], "mode": "manual", "kind": "routine"}
        r = self.c.post("/tasks/new", data={**base, "title": "Rutin dari form tugas", "run_now": "0"})
        self.assertIn("/routines", r.headers["Location"])
        row = db().execute("SELECT * FROM routines WHERE title = 'Rutin dari form tugas'").fetchone()
        self.assertEqual((row["start_time"], row["days"]), ("07:30", "0,2"))
        self.assertEqual(db().execute("SELECT COUNT(*) FROM tasks WHERE routine_id = ?", (row["id"],)).fetchone()[0], 0)
        r = self.c.post("/tasks/new", data={**base, "title": "Rutin mulai sekarang", "run_now": "1"})
        tid = int(r.headers["Location"].split("/")[-1])
        rid = db().execute("SELECT id FROM routines WHERE title = 'Rutin mulai sekarang'").fetchone()[0]
        self.assertEqual(db().execute("SELECT routine_id FROM tasks WHERE id = ?", (tid,)).fetchone()[0], rid)

    def test_routine_first_run_now(self):
        self.login_as(OWNER)
        today = datetime.now().weekday()
        r = self.c.post("/routines/new", data={
            "title": "Rutin langsung", "department_id": DATA_DEPT, "agent_id": AGENT, "priority": "medium",
            "difficulty": "low", "start_time": "23:59", "days": [str(today)], "mode": "manual", "first_run": "now"})
        tid = int(r.headers["Location"].split("/")[-1])
        routine = db().execute("SELECT * FROM routines WHERE title = 'Rutin langsung'").fetchone()
        self.assertEqual(db().execute("SELECT routine_id FROM tasks WHERE id = ?", (tid,)).fetchone()[0], routine["id"])
        self.assertEqual(routine["last_run_on"], datetime.now().date().isoformat())   # tidak dobel hari ini
        self.c.post("/routines/new", data={
            "title": "Rutin jadwal", "department_id": DATA_DEPT, "priority": "medium", "difficulty": "low",
            "start_time": "23:59", "days": [str(today)], "mode": "manual", "first_run": "schedule"})
        sched = db().execute("SELECT * FROM routines WHERE title = 'Rutin jadwal'").fetchone()
        self.assertEqual(db().execute("SELECT COUNT(*) FROM tasks WHERE routine_id = ?", (sched["id"],)).fetchone()[0], 0)

    def test_delete_task_keeps_approval_history(self):
        tid = self.new_task(title="Akan dihapus")
        self.c.post(f"/tasks/{tid}/request-approval", data={"reason": "uji hapus"})
        appr = db().execute("SELECT id FROM approvals WHERE task_id = ?", (tid,)).fetchone()[0]
        self.login_as(AGENT_USER)
        self.assertEqual(self.c.post(f"/tasks/{tid}/delete").status_code, 403)
        self.login_as(OWNER)
        r = self.c.post(f"/tasks/{tid}/delete")
        self.assertEqual(r.headers["Location"], "/tasks")
        self.assertIsNone(db().execute("SELECT 1 FROM tasks WHERE id = ?", (tid,)).fetchone())
        self.assertIsNone(db().execute("SELECT task_id FROM approvals WHERE id = ?", (appr,)).fetchone()[0])
        self.assertTrue(db().execute("SELECT 1 FROM audit_log WHERE action = 'task_deleted' AND entity_id = ?", (str(tid),)).fetchone())
        self.assertEqual(self.c.post(f"/tasks/{tid}/delete").status_code, 404)

    def test_cannot_delete_while_claude_running(self):
        tid = self.new_task(title="Sedang jalan")
        c = db()
        c.execute("INSERT INTO task_runs (task_id, difficulty, model, status) VALUES (?, 'low', 'Claude Haiku', 'running')", (tid,))
        c.commit()
        c.close()
        self.c.post(f"/tasks/{tid}/delete")
        self.assertIsNotNone(db().execute("SELECT 1 FROM tasks WHERE id = ?", (tid,)).fetchone())


class RemoteModeTests(unittest.TestCase):
    """Mode jarak jauh dijalankan di proses terpisah karena konfigurasi dibaca saat import."""

    def run_app(self, env_extra, code):
        import subprocess
        env = {k: v for k, v in os.environ.items() if k not in ("OFFICE_REMOTE", "OFFICE_DEBUG")}
        env.update(OFFICE_DB_PATH=str(DB), OFFICE_SKIP_STARTUP_CHECK="1", **env_extra)
        out = subprocess.run([sys.executable, "-c", code], cwd=ROOT, env=env, capture_output=True,
                             text=True, timeout=60)
        self.assertEqual(out.returncode, 0, out.stderr[-800:])
        return out.stdout.strip().splitlines()[-1]

    def test_local_default_unchanged(self):
        line = self.run_app({}, "import app; print(app.DEBUG_MODE, app.app.config['SESSION_COOKIE_SECURE'])")
        self.assertEqual(line, "True False")

    def test_remote_mode_is_hardened(self):
        code = (
            "import re, app\n"
            "c = app.app.test_client()\n"
            "base = 'https://kantor.tailnet.ts.net'\n"
            "hdr = {'X-Forwarded-Proto': 'https', 'X-Forwarded-Host': 'kantor.tailnet.ts.net', 'X-Forwarded-For': '100.64.0.7'}\n"
            "r = c.get('/login', base_url='http://127.0.0.1:5000', headers=hdr)\n"
            "tok = re.search(r'name=\"csrf_token\" value=\"([^\"]+)\"', r.get_data(as_text=True)).group(1)\n"
            "p = c.post('/login', base_url='http://127.0.0.1:5000', headers=dict(hdr, Referer=base + '/login'),\n"
            "           data={'csrf_token': tok, 'username': 't_owner', 'password': 'uji-password-panjang-123'})\n"
            "cookie = p.headers.get('Set-Cookie', '')\n"
            "print(app.DEBUG_MODE, app.app.config['SESSION_COOKIE_SECURE'], bool(r.headers.get('Strict-Transport-Security')),\n"
            "      p.status_code, 'Secure' in cookie)\n"
        )
        line = self.run_app({"OFFICE_REMOTE": "1"}, code)
        self.assertEqual(line, "False True True 302 True")


class MiscTests(Base):
    def test_audit_append_only(self):
        c = db()
        try:
            with self.assertRaises(sqlite3.DatabaseError):
                c.execute("UPDATE audit_log SET action = 'x' WHERE id = 1")
            with self.assertRaises(sqlite3.DatabaseError):
                c.execute("DELETE FROM audit_log WHERE id = 1")
        finally:
            c.rollback()
            c.close()

    def test_notifications_scoped(self):
        self.new_task(title="Notif")
        nid = db().execute("SELECT id FROM notifications WHERE user_id = ? ORDER BY id DESC", (AGENT_USER,)).fetchone()[0]
        self.login_as(OWNER)
        self.assertEqual(self.c.post(f"/notifications/{nid}/read").status_code, 404)
        self.login_as(AGENT_USER)
        r = self.c.post(f"/notifications/{nid}/read", data={"open": "1"})
        self.assertTrue(r.headers["Location"].startswith("/tasks/"))
        self.assertEqual(db().execute("SELECT is_read FROM notifications WHERE id = ?", (nid,)).fetchone()[0], 1)
        self.c.post("/notifications/read-all")
        self.assertEqual(db().execute("SELECT COUNT(*) FROM notifications WHERE user_id = ? AND is_read = 0", (AGENT_USER,)).fetchone()[0], 0)

    def test_settings(self):
        self.login_as(AGENT_USER)
        self.c.post("/settings/preferences", data={"theme": "dark", "refresh_seconds": 30})
        self.assertIn('data-theme="dark"', self.c.get("/settings").get_data(as_text=True))
        self.assertEqual(self.c.post("/settings/preferences", data={"theme": "neon", "refresh_seconds": 1}).status_code, 400)
        self.c.post("/settings/password", data={"current_password": "salah", "new_password": "x" * 12, "confirm_password": "x" * 12})
        self.c.post("/settings/password", data={"current_password": PASSWORD, "new_password": "short", "confirm_password": "short"})
        self.assertFalse(db().execute("SELECT 1 FROM audit_log WHERE action = 'password_changed' AND actor_id = ?", (AGENT_USER,)).fetchone())
        self.login_as(OWNER)
        self.c.post("/settings/backup")
        self.assertTrue(list(migrate.BACKUP_DIR.glob("*_manual_*.db")))


if __name__ == "__main__":
    unittest.main()


class SupervisorTests(Base):
    """Pengawasan Zahra & Virtual Assistant: aturan lokal, tanpa memanggil Claude."""

    def test_findings_reported_once_and_forwarded(self):
        self.call.reset_mock()
        tid = self.new_task(title="Telat sekali", deadline="2020-01-01T08:00")
        with db() as con:
            con.execute("INSERT INTO task_runs (task_id, model, difficulty, status, output, finished_at)"
                        " VALUES (?, 'Claude Haiku', 'low', 'done', 'Pakai api.openai.com saja', CURRENT_TIMESTAMP)",
                        (tid,))
        keys = {f["key"] for f in office.supervisor.findings(db())}
        self.assertIn(f"overdue:{tid}", keys)
        self.assertTrue(any(k.startswith("paid:") for k in keys))
        n = office.supervisor.review(str(DB))
        self.assertGreaterEqual(n, 2)
        self.assertEqual(office.supervisor.review(str(DB)) , 0)      # tidak dobel
        note = db().execute("SELECT title FROM notifications WHERE user_id = ? AND title LIKE '%Telat sekali%'"
                            " ORDER BY id DESC", (OWNER,)).fetchone()
        self.assertTrue(note["title"].startswith("Zahra:"))
        self.call.assert_not_called()                                 # tanpa kuota Claude

    def test_zahra_sole_supervisor_and_dashboard_card(self):
        ids = dict(db().execute("SELECT name, id FROM agents WHERE name IN ('Zahra', 'Virtual Assistant')").fetchall())
        self.login_as(OWNER)
        self.assertTrue(self.c.get(f"/api/agents/{ids['Zahra']}").get_json()["is_guard"])
        self.assertEqual([r["name"] for r in office.supervisor.supervisors(db())], ["Zahra"])
        self.assertIn("Pengawasan Agen", self.c.get("/").get_data(as_text=True))

    def test_no_false_alarm_on_common_words(self):
        tid = self.new_task(title="Rekap billing pelanggan")
        with db() as con:
            con.execute("INSERT INTO task_runs (task_id, model, difficulty, status, output, finished_at)"
                        " VALUES (?, 'Claude Haiku', 'low', 'done',"
                        " 'Rekap billing, tagihan, kartu kredit, dan API key pelanggan sudah dibuat.', CURRENT_TIMESTAMP)",
                        (tid,))
        self.assertFalse([f for f in office.supervisor.findings(db()) if f["link"] == f"/tasks/{tid}"])

    def test_strict_cost_checks(self):
        cg = office.cost_guard
        tmp = TMP / "guard"
        tmp.mkdir(exist_ok=True)
        s1 = tmp / "settings.json"
        s1.write_text(json.dumps({"apiKeyHelper": "x", "env": {"ANTHROPIC_API_KEY": "rahasia", "ANTHROPIC_MODEL": "y"}}))
        s2 = tmp / "ok.json"
        s2.write_text(json.dumps({"theme": "dark", "env": {"ANTHROPIC_MODEL": "y"}}))
        bad = cg.check_claude_settings([s1])
        self.assertFalse(bad["ok"])
        self.assertIn("apiKeyHelper", bad["detail"])
        self.assertNotIn("rahasia", bad["detail"])                   # nilai tidak pernah ditampilkan
        self.assertTrue(cg.check_claude_settings([s2, tmp / "tidak-ada.json"])["ok"])
        env = tmp / ".env"
        env.write_text("SECRET_KEY=abc\nOFFICE_REMOTE=1\nOPENAI_API_KEY=sk-rahasia\n")
        r = cg.check_dotenv(env)
        self.assertFalse(r["ok"])
        self.assertIn("OPENAI_API_KEY", r["detail"])
        self.assertNotIn("sk-rahasia", r["detail"])
        env.write_text("SECRET_KEY=abc\nOFFICE_REMOTE=1\n")
        self.assertTrue(cg.check_dotenv(env)["ok"])
        self.assertTrue(cg.check_hosting()["ok"])


class PauseAndMemoryTests(Base):
    """Batas sesi habis -> ditunda (bukan gagal), dilanjutkan otomatis dengan peta memori ringkas."""

    def wait_run(self, tid, cond):
        for _ in range(50):
            if cond():
                return
            time.sleep(0.1)
        self.fail("pengerjaan tidak selesai")

    def test_limit_parsing(self):
        ar = office.agent_runner
        now = datetime(2026, 11, 28, 23, 0)
        self.assertEqual(ar.limit_resume_at("5-hour limit reached ∙ resets 3am", now), datetime(2026, 11, 29, 3, 1))
        self.assertEqual(ar.limit_resume_at("You've hit your limit · resets 3:10pm", now), datetime(2026, 11, 29, 15, 11))
        self.assertEqual(ar.limit_resume_at("Session limit reached", now), datetime(2026, 11, 28, 23, 30))
        self.assertIsNone(ar.limit_resume_at("API Error: 500", now))
        self.assertIsNone(ar.limit_resume_at("Melebihi batas waktu 15 menit.", now))

    def test_pause_then_resume_with_memory(self):
        self.auth.return_value = (True, "ok")
        self.call.side_effect = None
        self.call.return_value = (False, "5-hour limit reached ∙ resets 3am")
        tid = self.new_task(title="Tugas panjang", run_now="1")
        mem = lambda: db().execute("SELECT * FROM task_memory WHERE task_id = ?", (tid,)).fetchone()
        self.wait_run(tid, lambda: mem() is not None)
        self.assertIsNone(db().execute("SELECT 1 FROM task_runs WHERE task_id = ?", (tid,)).fetchone())  # bukan gagal
        self.assertEqual(db().execute("SELECT status FROM tasks WHERE id = ?", (tid,)).fetchone()[0], "in_progress")
        self.assertTrue(db().execute("SELECT 1 FROM notifications WHERE title LIKE '%Tugas panjang ditunda%'").fetchone())
        self.assertFalse([f for f in office.supervisor.findings(db()) if f["key"].startswith("runfail:")
                          and f["link"] == f"/tasks/{tid}"])
        # belum waktunya -> tidak dilanjutkan
        self.assertEqual(office.supervisor.resume_paused(str(DB), datetime(2026, 1, 1)), 0)
        # sesi pulih -> Zahra melanjutkan; hasil diringkas jadi peta memori
        self.call.return_value = (True, "# Hasil\n- bagian satu selesai\n- bagian dua selesai\nparagraf panjang")
        self.assertEqual(office.supervisor.resume_paused(str(DB), datetime(2099, 1, 1)), 1)
        self.wait_run(tid, lambda: mem()["resume_after"] is None)
        self.assertEqual(mem()["notes"], "# Hasil\n- bagian satu selesai\n- bagian dua selesai")
        # pengerjaan berikutnya membaca peta memori, bukan hasil lengkap
        self.call.return_value = (True, "## Revisi\n- ok")
        self.c.post(f"/tasks/{tid}/run")
        self.wait_run(tid, lambda: "Revisi" in (mem()["notes"] or ""))
        prompt = self.call.call_args[0][0]
        self.assertIn("Peta memori tugas ini", prompt)
        self.assertIn("- bagian dua selesai", prompt)
        self.assertNotIn("paragraf panjang", prompt)
        self.assertIn("Peta Memori Tugas", self.c.get(f"/tasks/{tid}").get_data(as_text=True))


class PipelineTests(Base):
    """Tugas untuk Zahra: dicek, didelegasikan, briefing, lalu alur Riset -> Produksi -> Posting -> Analisa."""
    wait_run = ClaudeRunTests.wait_run

    @staticmethod
    def one(sql, args=()):
        c = db()
        try:
            return c.execute(sql, args).fetchone()
        finally:
            c.close()

    def test_pick_department_by_keywords(self):
        sv = office.supervisor
        self.con = db()
        self.addCleanup(self.con.close)
        self.assertEqual(sv.pick_department(self.con, "Cari dan Analisa Trend video YouTube terbaik")["slug"], "content")
        self.assertEqual(sv.pick_department(self.con, "Susun anggaran bulan depan")["slug"], "finance")
        self.assertIsNone(sv.pick_department(self.con, "halo semua"))

    def test_skill_sent_only_when_task_mentions_it(self):
        r = office.agent_runner
        self.assertIn("Skill: YouTube", r.skills_block("content", "Naskah video YouTube"))
        self.assertNotIn("Skill: YouTube", r.skills_block("content", "Tulis siaran pers produk baru"))
        self.assertIn("Skill: Humanizer", r.skills_block("content", "Tulis siaran pers produk baru"))

    def test_cli_gets_web_tools_only_when_allowed(self):
        runner = office.agent_runner
        out = mock.Mock(stdout=json.dumps({"result": "ok"}), stderr="")
        with mock.patch.object(runner, "cli_path", return_value="claude"),                 mock.patch.object(runner.subprocess, "run", return_value=out) as run:
            REAL_CALL_CLAUDE("p", "low")
            plain = run.call_args.args[0]
            REAL_CALL_CLAUDE("p", "low", True)
            web = run.call_args.args[0]
        self.assertEqual(plain[plain.index("--tools") + 1], "")
        self.assertEqual(web[web.index("--tools") + 1], "WebSearch,WebFetch")
        self.assertNotIn("Bash", " ".join(web))

    def test_zahra_dispatch_and_stages(self):
        self.auth.return_value = (True, "ok")
        self.call.side_effect = None
        self.call.return_value = (True, "## Hasil tahap\n3 video")
        zahra = self.one("SELECT id, department_id FROM agents WHERE name = 'Zahra'")
        content = self.one("SELECT id FROM departments WHERE slug = 'content'")[0]
        tid = self.new_task(title="Cari dan Analisa Trend video YouTube", department_id=zahra["department_id"],
                            agent_id=zahra["id"], web_research="1", pipeline="1", run_now="1", deadline="")
        row = lambda: self.one("SELECT * FROM tasks WHERE id = ?", (tid,))  # noqa: E731
        self.assertEqual((row()["stage"], row()["web_research"], row()["status"]), ("riset", 1, "queued"))
        self.assertIsNone(self.one("SELECT 1 FROM task_runs WHERE task_id = ?", (tid,)))
        mark = lambda: [d for d in self.c.get("/api/office").get_json()["dispatch"] if d["task_id"] == tid]  # noqa: E731
        self.assertEqual(mark()[0]["state"], "new")

        office.supervisor.dispatch(str(DB))                       # belum 20 detik: belum dicek
        self.assertIsNone(row()["checked_at"])
        with closing(db()) as c, c:
            c.execute("UPDATE tasks SET created_at = datetime('now', '-1 minute') WHERE id = ?", (tid,))
        self.assertEqual(office.supervisor.dispatch(str(DB)), 0)  # dicek + didelegasikan, briefing dulu
        t = row()
        self.assertEqual((t["department_id"], t["coordinator_id"]), (content, zahra["id"]))
        self.assertNotEqual(t["agent_id"], zahra["id"])
        roles = {r["id"]: r["title"] for r in [self.one("SELECT id, title FROM agents WHERE id = ?", (i,))
                                                 for i in (t["agent_id"], t["lead_id"])]}
        self.assertIn("Lead", roles[t["lead_id"]])                 # Lead hanya mengawasi
        self.assertIn("Strategist", roles[t["agent_id"]])          # riset -> jabatan yang cocok
        workers = [t["agent_id"]]
        self.assertEqual((mark()[0]["state"], mark()[0]["phase"], mark()[0]["delegate_id"]),
                         ("checked", "briefing", t["agent_id"]))
        with closing(db()) as c:
            team = {r[0] for r in c.execute(
                "SELECT id FROM agents WHERE department_id = ? AND is_active = 1", (content,))}
        self.assertEqual(set(mark()[0]["team_ids"]), team)          # seluruh tim divisi ikut briefing

        with closing(db()) as c, c:
            c.execute("UPDATE tasks SET checked_at = datetime('now', '-1 minute') WHERE id = ?", (tid,))
        self.assertEqual(office.supervisor.dispatch(str(DB)), 1)  # briefing selesai: agen divisi mulai
        self.wait_run(tid)
        prompt, _, web = self.call.call_args.args
        self.assertTrue(web)
        self.assertIn("Tahap saat ini: Riset & Rencana", prompt)
        self.assertIn("Skill: YouTube", prompt)
        self.assertIn("Skill: Humanizer", prompt)
        self.assertIn("diawasi", prompt)
        for stage, nxt in (("riset", "produksi"), ("produksi", "posting"), ("posting", "analisa")):
            self.assertEqual((row()["stage"], row()["status"]), (stage, "waiting_approval"))
            ap = self.one("SELECT id FROM approvals WHERE task_id = ? AND status = 'pending'", (tid,))
            self.assertEqual((mark()[0]["phase"], mark()[0]["lead_id"]), ("waiting", t["lead_id"]))
            page = self.c.get(f"/approvals/{ap[0]}").get_data(as_text=True)
            self.assertIn("(Lead) ke Zahra", page)
            self.assertIn("Hasil kerja yang diajukan", page)
            self.assertIn("3 video", page)
            self.c.post(f"/approvals/{ap[0]}/decision", data={"decision": "approved", "note": f"catatan {nxt}"})
            self.wait_run(tid)
            self.assertEqual(row()["stage"], nxt)
            workers.append(row()["agent_id"])
            self.assertEqual(self.call.call_args.args[1], "low" if nxt == "posting" else "medium")  # hemat kuota
            prompt = self.call.call_args.args[0]
            self.assertIn(f"catatan {nxt}", prompt)
            self.assertIn("Hasil tahap sebelumnya", prompt)
        self.assertEqual((row()["status"], row()["progress"]), ("done", 100))
        self.assertNotIn(t["lead_id"], workers)
        self.assertGreaterEqual(len(set(workers)), 3)              # tiap anggota kebagian tahap
        self.assertEqual(mark(), [])
