"""Somente ambientes efêmeros e segredos aleatórios criados pelo próprio teste."""

from pathlib import Path
import secrets
import subprocess
import tempfile
import unittest

from config import ConfigurationError, NAMES, Settings, environment
from scripts.check_secrets import inspect_blob, private_path
from storage import Supabase


ROOT = Path(__file__).resolve().parents[1]


class ConfigurationTests(unittest.TestCase):
    def setUp(self):
        self.env = dict(
            SUPABASE_URL="https://projeto.example", SUPABASE_PUBLISHABLE_KEY="sb_publishable_" + secrets.token_hex(20),
            PIZZA_DB_SECRET=secrets.token_hex(32), RECEIPT_SIGNING_KEY=secrets.token_hex(32),
        )
        self.prod = dict(self.env, APP_ENV="production", PUBLIC_BASE_URL="https://loja.example",
                         TRUSTED_PROXY="127.0.0.1/32")

    def test_template_and_mandatory_values(self):
        example = (ROOT / ".env.example").read_text().splitlines()
        self.assertEqual(NAMES, {line.split("=")[0] for line in example if line})
        for line in example:
            if any(field in line for field in ("TOKEN", "SECRET", "KEY", "STAFF_USER")):
                self.assertTrue(line.endswith("="))
        for field in self.env:
            with self.assertRaises(ConfigurationError):
                Settings({**self.env, field: ""})
        private = secrets.token_hex(32)
        for changes in ({"APP_ENV": private}, {"SUPABASE_PUBLISHABLE_KEY": "sb_secret_" + private},
                        {"PIZZA_DB_SECRET": private[:8]}, {"SUPABASE_URL": "https://" + private + "@example.org"},
                        {"PUBLIC_BASE_URL": "https://loja.example/?" + private}, {"TRUSTED_PROXY": "0.0.0.0/0"},
                        {"PUBLIC_BASE_URL": "http://loja.example"}, {"PORT": "65536"}, {"TRUSTED_PROXY": ""},
                        {"RECEIPT_SIGNING_KEY": self.prod["PIZZA_DB_SECRET"]},
                        {"STAFF_USER": "caixa", "STAFF_TOKEN": "1234"}, {"STAFF_TOKEN": private}):
            with self.assertRaises(ConfigurationError) as failure:
                Settings({**self.prod, **changes})
            self.assertNotIn(private, str(failure.exception))

    def test_environment_isolation(self):
        with tempfile.TemporaryDirectory() as base:
            path = Path(base) / ".env"
            path.write_text("STAFF_USER=local\nPORT=3030\nPYTHONHOME=nao\n")
            path.chmod(0o600)
            self.assertEqual(environment({"PORT": "3001"}, path), {"STAFF_USER": "local", "PORT": "3001"})
            self.assertEqual(environment(self.prod, path), self.prod)
            link = path.with_suffix(".link")
            link.symlink_to(path)
            with self.assertRaises(ConfigurationError):
                environment({}, link)
            path.chmod(0o644)
            with self.assertRaises(ConfigurationError):
                environment({}, path)
            path.chmod(0o600)
            path.write_text("APP_ENV=production")
            with self.assertRaises(ConfigurationError):
                environment({}, path)

    def test_optional_services_and_modes(self):
        local = Settings(self.env)
        self.assertFalse(local.staff_token or local.mp_token or local.pagbank)
        self.assertEqual(Supabase(local).headers["X-Emilio-Mode"], "sandbox")
        self.assertEqual(Supabase(Settings(self.prod)).headers["X-Emilio-Mode"], "live")
        token = secrets.token_hex(24)
        self.assertFalse(Settings(dict(self.env, MERCADO_PAGO_ACCESS_TOKEN=token)).mp_token)
        for changes in ({"PAGBANK_TOKEN": token, "PAGBANK_ENV": "sandbox"},
                        {"PAGBANK_DEBIT": "sim"},
                        {"MERCADO_PAGO_ACCESS_TOKEN": token, "MERCADO_PAGO_WEBHOOK_SECRET": secrets.token_hex(24),
                         "MERCADO_PAGO_ENV": "sandbox"}):
            with self.assertRaises(ConfigurationError):
                Settings({**self.prod, **changes})
        self.assertTrue(Settings(dict(self.prod, PAGBANK_TOKEN=token, PAGBANK_ENV="production")).pagbank)
        self.assertNotIn(token, repr(Settings(dict(self.prod, STAFF_USER="caixa", STAFF_TOKEN=token))))


class GitTests(unittest.TestCase):
    def test_check_files_and_patterns(self):
        for name in (".env", "sub/.env.backup", "data/pedidos.csv", "exports/data.txt", "supabase/.temp/log",
                     ".vercel/project.json", "service-account-local.json", "id_rsa", "prod.pem", "dump1.sql",
                     "p.sql.gz", "cli.sqlite-shm", "auth.log", "log.old", "backup1.zip", "credentials.json"):
            self.assertTrue(private_path(name), name)
        for name in (".env.example", "supabase/migrations/001.sql", "public/menu.json", "tests/test_security.py"):
            self.assertFalse(private_path(name), name)
        for prefix in ("gh" + "p_", "sb_" + "secret_", "STAFF_" + "TOKEN=", "postgres" + "://user:key@"):
            self.assertTrue(inspect_blob((prefix + secrets.token_hex(20)).encode()))
        self.assertTrue(inspect_blob(("-----BEGIN " + "PRIVATE KEY-----").encode()))
        self.assertFalse(inspect_blob((ROOT / ".env.example").read_bytes()))

    def test_hook_reads_index_and_never_prints_value(self):
        with tempfile.TemporaryDirectory() as base:
            def git(*args):
                subprocess.run(["git", *args], cwd=base, check=True, capture_output=True)
            git("init", "-q")
            value = secrets.token_hex(32)
            path = Path(base) / "settings.txt"
            path.write_text("PIZZA_DB_SECRET=" + value)
            git("add", "settings.txt")
            path.write_text("")
            result = subprocess.run(["python3", ROOT / "scripts/check_secrets.py", "--staged"],
                                    cwd=base, capture_output=True)
            self.assertEqual(result.returncode, 1)
            self.assertIn(b"settings.txt", result.stderr)
            self.assertNotIn(value.encode(), result.stdout + result.stderr)
