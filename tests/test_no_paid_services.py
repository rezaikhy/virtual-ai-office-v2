"""Penjaga biaya: test ini GAGAL bila proyek mulai memakai API/layanan berbayar tanpa persetujuan Owner.

Aturan ada di cost_guard.py (dipakai juga oleh Zahra di aplikasi). Daftar izin hanya boleh
diubah atas persetujuan Owner, dan persetujuannya disebut di pesan commit.
"""
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import cost_guard  # noqa: E402


class NoPaidServicesTest(unittest.TestCase):
    def assertCheck(self, result):
        self.assertTrue(result["ok"], f"{result['name']}: {result['detail']}")

    def test_no_unapproved_packages_installed(self):
        self.assertCheck(cost_guard.check_packages())

    def test_no_paid_sdk_or_http_client_imports(self):
        self.assertCheck(cost_guard.check_imports())

    def test_no_paid_api_markers(self):
        self.assertCheck(cost_guard.check_markers())

    def test_frontend_only_calls_own_server(self):
        self.assertCheck(cost_guard.check_frontend())

    def test_claude_only_via_subscription_cli(self):
        self.assertCheck(cost_guard.check_claude_guard())
        self.assertEqual(set(cost_guard.agent_runner.MODEL_ALIAS.values()), {"haiku", "sonnet", "opus"})

    def test_login_check_rejects_api_key(self):
        bad = {"loggedIn": True, "authMethod": "apiKey", "apiProvider": "firstParty"}
        good = {"loggedIn": True, "authMethod": "claude.ai", "apiProvider": "firstParty", "subscriptionType": "pro"}
        self.assertFalse(cost_guard.check_claude_login(bad)["ok"])
        self.assertTrue(cost_guard.check_claude_login(good)["ok"])
        self.assertTrue(cost_guard.check_claude_login({"loggedIn": False})["ok"])

    def test_probe_file_is_caught(self):
        probe = ROOT / "zz_cost_probe.py"
        probe.write_text('import anthropic\nURL = "https://api.anthropic.com/v1/messages"\n', encoding="utf-8")
        try:
            self.assertFalse(cost_guard.check_imports()["ok"])
            self.assertFalse(cost_guard.check_markers()["ok"])
        finally:
            probe.unlink()

    def test_run_all_without_login(self):
        with mock.patch.object(cost_guard.agent_runner, "cli_auth_status", return_value=None):
            report = cost_guard.run_all()
        self.assertTrue(report["ok"], report)
        self.assertEqual(len(report["checks"]), 10)


if __name__ == "__main__":
    unittest.main()
