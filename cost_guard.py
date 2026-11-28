"""Penjaga biaya: dijalankan Zahra (AI Manager) saat aplikasi start, atas permintaan Owner, dan oleh test.

Semua pemeriksaan bersifat lokal (membaca kode, paket terpasang, dan status login CLI);
tidak memanggil Claude dan tidak memakai kuota. Daftar izin hanya boleh diubah atas persetujuan Owner.
"""
import importlib.metadata
import os
import re
from datetime import datetime
from pathlib import Path

import agent_runner

ROOT = Path(__file__).resolve().parent

APPROVED_PACKAGES = {
    "blinker", "click", "deprecated", "flask", "flask-limiter", "flask-wtf", "itsdangerous",
    "jinja2", "limits", "markupsafe", "ordered-set", "packaging", "pip", "python-dotenv",
    "typing_extensions", "typing-extensions", "werkzeug", "wrapt", "wtforms",
}
FORBIDDEN_IMPORTS = re.compile(
    r"^\s*(?:import|from)\s+(anthropic|openai|google\.generativeai|google\.genai|cohere|mistralai|"
    r"boto3|botocore|requests|httpx|httpx2|aiohttp|urllib3|urllib\.request|http\.client|stripe|"
    r"twilio|sendgrid|firebase_admin|supabase|replicate|groq)\b",
    re.MULTILINE,
)
FORBIDDEN_TEXT = re.compile(
    r"api\.anthropic\.com|api\.openai\.com|generativelanguage\.googleapis|x-api-key|sk-ant-|sk-proj-|"
    r"--bare\b",
    re.IGNORECASE,
)
SOURCE_GLOBS = ["*.py", "migrations/*.sql", "templates/*.html", "static/js/*.js", "agent_skills/*/*.md"]
# Berkas yang memang memuat pola terlarang sebagai daftar periksa, bukan pemakaian.
SELF_FILES = {"cost_guard.py"}
REQUIRED_STRIPPED_ENV = ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_BASE_URL",
                         "CLAUDE_CODE_USE_BEDROCK", "CLAUDE_CODE_USE_VERTEX", "CLAUDE_CODE_USE_FOUNDRY")


def _sources():
    for pattern in SOURCE_GLOBS:
        for path in ROOT.glob(pattern):
            if path.name not in SELF_FILES:
                yield path


def _result(name, ok, detail):
    return {"name": name, "ok": ok, "detail": detail}


def check_packages():
    installed = {d.metadata["Name"].lower() for d in importlib.metadata.distributions()}
    extra = sorted(installed - APPROVED_PACKAGES)
    return _result("Paket terpasang", not extra,
                   "Hanya paket yang disetujui." if not extra else f"Paket baru belum disetujui: {', '.join(extra)}")


def check_imports():
    hits = [f"{p.name}: {m.group(1)}" for p in _sources()
            for m in FORBIDDEN_IMPORTS.finditer(p.read_text(encoding="utf-8-sig"))]
    return _result("SDK/HTTP layanan luar", not hits,
                   "Tidak ada import SDK berbayar atau HTTP client." if not hits else "; ".join(hits))


def check_markers():
    hits = [f"{p.name}: {m.group(0)}" for p in _sources()
            for m in FORBIDDEN_TEXT.finditer(p.read_text(encoding="utf-8-sig"))]
    return _result("Penanda API berbayar", not hits,
                   "Tidak ada alamat/kunci API berbayar di kode." if not hits else "; ".join(hits))


def check_frontend():
    bad = []
    for p in (ROOT / "static" / "js").glob("*.js"):
        text = p.read_text(encoding="utf-8")
        bad += [f"{p.name}: {u}" for u in re.findall(r"fetch\(\s*[`'\"]([^`'\"]+)", text) if not u.startswith("/")]
        bad += [f"{p.name}: {u}" for u in re.findall(r"https?://[^\s'\"`)]+", text)
                if not u.startswith("http://www.w3.org/2000/svg")]
    return _result("Frontend", not bad,
                   "Hanya memanggil server aplikasi sendiri." if not bad else "; ".join(bad))


def check_claude_guard():
    missing = [v for v in REQUIRED_STRIPPED_ENV if v not in agent_runner.BILLED_ENV]
    ok = not missing and "apikey" not in [m.lower() for m in agent_runner.SUBSCRIPTION_AUTH]
    return _result("Pengaman Claude", ok,
                   "API key & penyedia berbayar diblokir dari proses Claude." if ok
                   else f"Pengaman melemah: {', '.join(missing) or 'login API key diterima'}")


def check_claude_login(info=None):
    info = agent_runner.cli_auth_status() if info is None else info
    if info is None:
        return _result("Login Claude Code", True, "CLI tidak terpasang; Claude tidak dipakai.")
    if not info.get("loggedIn"):
        return _result("Login Claude Code", True, "CLI belum login; Claude tidak dipakai.")
    if agent_runner.is_subscription(info):
        plan = info.get("subscriptionType") or "langganan"
        return _result("Login Claude Code", True, f"Akun langganan ({plan}); tanpa tagihan API.")
    return _result("Login Claude Code", False,
                   f"CLI login dengan '{info.get('authMethod')}', bukan akun langganan. Pengerjaan Claude diblokir.")


def check_environment():
    present = [v for v in REQUIRED_STRIPPED_ENV if os.environ.get(v)]
    # Tetap aman (variabel ini dihapus sebelum CLI dipanggil), tapi Owner perlu tahu.
    return _result("Variabel lingkungan", True,
                   "Tidak ada API key berbayar di lingkungan." if not present
                   else f"Ditemukan {', '.join(present)} — diabaikan, tidak dipakai aplikasi.")


def run_all(include_login=True):
    checks = [check_packages(), check_imports(), check_markers(), check_frontend(),
              check_claude_guard(), check_environment()]
    if include_login:
        checks.append(check_claude_login())
    return {"ok": all(c["ok"] for c in checks), "checks": checks,
            "at": datetime.now().strftime("%d/%m/%Y %H:%M")}
