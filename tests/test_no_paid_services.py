"""Penjaga biaya: test ini GAGAL bila proyek mulai memakai API/layanan berbayar tanpa persetujuan Owner.

Bila Owner menyetujui sesuatu yang baru, perbarui daftar izin di bawah dalam commit yang sama
dan sebutkan persetujuannya di pesan commit.
"""
import importlib.metadata
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

# Paket Python yang disetujui (semua gratis & lokal).
APPROVED_PACKAGES = {
    "blinker", "click", "deprecated", "flask", "flask-limiter", "flask-wtf", "itsdangerous",
    "jinja2", "limits", "markupsafe", "ordered-set", "packaging", "pip", "python-dotenv",
    "typing_extensions", "typing-extensions", "werkzeug", "wrapt", "wtforms",
}
# Modul yang berarti panggilan jaringan/SDK layanan (berpotensi berbayar).
FORBIDDEN_IMPORTS = re.compile(
    r"^\s*(?:import|from)\s+(anthropic|openai|google\.generativeai|google\.genai|cohere|mistralai|"
    r"boto3|botocore|requests|httpx|httpx2|aiohttp|urllib3|urllib\.request|http\.client|stripe|"
    r"twilio|sendgrid|firebase_admin|supabase|replicate|groq)\b",
    re.MULTILINE,
)
# Penanda pemakaian API berbayar langsung.
FORBIDDEN_TEXT = re.compile(
    r"api\.anthropic\.com|api\.openai\.com|generativelanguage\.googleapis|x-api-key|sk-ant-|sk-proj-|"
    r"--bare\b",
    re.IGNORECASE,
)
SOURCE_DIRS = ["*.py", "migrations/*.sql", "templates/*.html", "static/js/*.js"]


def source_files():
    for pattern in SOURCE_DIRS:
        for path in ROOT.glob(pattern):
            if path.name != Path(__file__).name:
                yield path


class NoPaidServicesTest(unittest.TestCase):
    def test_no_unapproved_packages_installed(self):
        installed = {d.metadata["Name"].lower() for d in importlib.metadata.distributions()}
        extra = installed - APPROVED_PACKAGES
        self.assertFalse(extra, f"Paket baru belum disetujui Owner: {sorted(extra)}")

    def test_no_paid_sdk_or_http_client_imports(self):
        hits = [f"{p.relative_to(ROOT)}: {m.group(0).strip()}"
                for p in source_files() for m in FORBIDDEN_IMPORTS.finditer(p.read_text(encoding="utf-8-sig"))]
        self.assertFalse(hits, f"Import SDK/HTTP keluar terdeteksi: {hits}")

    def test_no_paid_api_markers(self):
        hits = [f"{p.relative_to(ROOT)}: {m.group(0)}"
                for p in source_files() for m in FORBIDDEN_TEXT.finditer(p.read_text(encoding="utf-8-sig"))]
        self.assertFalse(hits, f"Penanda API berbayar terdeteksi: {hits}")

    def test_frontend_only_calls_own_server(self):
        for p in (ROOT / "static" / "js").glob("*.js"):
            text = p.read_text(encoding="utf-8")
            for url in re.findall(r"fetch\(\s*[`'\"]([^`'\"]+)", text):
                self.assertTrue(url.startswith("/"), f"{p.name} memanggil URL luar: {url}")
            self.assertNotRegex(text, r"https?://(?!www\.w3\.org/2000/svg)", f"{p.name} berisi URL eksternal")

    def test_claude_only_via_subscription_cli(self):
        import agent_runner
        for var in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_BASE_URL",
                    "CLAUDE_CODE_USE_BEDROCK", "CLAUDE_CODE_USE_VERTEX", "CLAUDE_CODE_USE_FOUNDRY"):
            self.assertIn(var, agent_runner.BILLED_ENV, f"{var} harus dihapus dari proses Claude CLI")
        # pengerjaan wajib ditolak bila CLI login dengan API key
        self.assertNotIn("apikey", [m.lower() for m in agent_runner.SUBSCRIPTION_AUTH])
        self.assertEqual(set(agent_runner.MODEL_ALIAS.values()), {"haiku", "sonnet", "opus"})

    def test_env_example_has_no_paid_keys(self):
        for name in (".env.example",):
            p = ROOT / name
            if p.exists():
                self.assertNotRegex(p.read_text(encoding="utf-8"), r"ANTHROPIC_API_KEY|OPENAI_API_KEY")


if __name__ == "__main__":
    unittest.main()
