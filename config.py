"""Configuração somente do processo servidor. Importar o módulo não lê credenciais."""

import ipaddress
import os
from pathlib import Path
import re
import stat
from urllib.parse import urlsplit


NAMES = frozenset("""
    APP_ENV PORT BIND_HOST TRUSTED_PROXY PUBLIC_BASE_URL
    SUPABASE_URL SUPABASE_PUBLISHABLE_KEY PIZZA_DB_SECRET RECEIPT_SIGNING_KEY
    STAFF_USER STAFF_TOKEN PAGBANK_ENV PAGBANK_TOKEN PAGBANK_DEBIT
    MERCADO_PAGO_ENV MERCADO_PAGO_ACCESS_TOKEN MERCADO_PAGO_WEBHOOK_SECRET
""".split())


class ConfigurationError(Exception):
    """A mensagem pode citar campos, nunca o conteúdo deles."""


def environment(environ, path):
    values = {k: environ[k] for k in NAMES if k in environ}
    # Produção precisa ser selecionada pelo processo. Nunca herdar o .env de um checkout.
    if values.get("APP_ENV", "development") != "development":
        return values
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except FileNotFoundError:
        return values
    except OSError:
        raise ConfigurationError("Confira o arquivo local de ambiente.") from None
    try:
        with os.fdopen(fd, encoding="utf-8") as stream:
            info = os.fstat(fd)
            if not stat.S_ISREG(info.st_mode) or info.st_mode & 0o077 or info.st_size > 65536:
                raise ConfigurationError("Use um .env local privado com permissão 600.")
            for line in stream:
                if not line.strip() or line.lstrip().startswith("#"):
                    continue
                name, sep, value = line.partition("=")
                name = name.strip()
                if name == "APP_ENV" and value.strip() != "development":
                    raise ConfigurationError("Defina APP_ENV de produção no serviço de hospedagem.")
                if sep and name in NAMES:
                    values.setdefault(name, value.strip())
    except (OSError, UnicodeError):
        raise ConfigurationError("Confira o formato do .env.") from None
    return values


def origin(value, field, *, local=False):
    try:
        u = urlsplit(value)
        host = u.hostname or ""
        allowed = u.scheme == "https" or (
            local and u.scheme == "http" and host in ("localhost", "127.0.0.1")
        )
        if (allowed and re.fullmatch(r"[a-z0-9.-]+", host) and u.path in ("", "/")
                and u.port != 0 and u.username is None and u.netloc == host + (f":{u.port}" if u.port else "")
                and value == f"{u.scheme}://{u.netloc}{u.path}"):
            return value.rstrip("/")
    except ValueError:
        pass
    raise ConfigurationError("Revise a origem em " + field + ".")


def credential(name, value, minimum):
    if (not re.fullmatch(r"[!-~]{%d,2048}" % minimum, value)
            or len(set(value)) < 8 or value.lower() in ("password", "changeme")):
        raise ConfigurationError("Configure uma credencial forte em " + name + ".")
    return value


class Settings:
    def __init__(self, env):
        mode = env.get("APP_ENV", "development")
        if mode not in ("development", "production"):
            raise ConfigurationError("Confira APP_ENV.")
        self.production = mode == "production"
        self.sandbox = not self.production
        try:
            self.port = int(env.get("PORT", 3000))
            if not 1 <= self.port <= 65535:
                raise ValueError()
            self.host = str(ipaddress.IPv4Address(env.get("BIND_HOST", "127.0.0.1")))
            proxy = env.get("TRUSTED_PROXY")
            self.proxy = ipaddress.IPv4Network(proxy) if proxy else None
            if (self.production and not self.proxy) or (self.proxy and self.proxy.prefixlen < 16):
                raise ValueError()
        except (ValueError, TypeError):
            raise ConfigurationError("Confira BIND_HOST, PORT e TRUSTED_PROXY.") from None

        self.db_url = origin(env.get("SUPABASE_URL", ""), "SUPABASE_URL")
        self.public_key = env.get("SUPABASE_PUBLISHABLE_KEY", "")
        if not re.fullmatch(r"sb_publishable_[A-Za-z0-9_-]{15,200}", self.public_key):
            raise ConfigurationError("Use a chave publicável em SUPABASE_PUBLISHABLE_KEY.")
        self.db_secret = credential("PIZZA_DB_SECRET", env.get("PIZZA_DB_SECRET", ""), 32)
        self.signing_key = credential("RECEIPT_SIGNING_KEY", env.get("RECEIPT_SIGNING_KEY", ""), 32)
        url = env.get("PUBLIC_BASE_URL", "")
        self.base_url = origin(url, "PUBLIC_BASE_URL", local=self.sandbox) if url or self.production else ""
        self.staff_user = env.get("STAFF_USER", "")
        self.staff_token = env.get("STAFF_TOKEN", "")
        if self.staff_token:
            if not re.fullmatch(r"[\w.@+-]{1,80}", self.staff_user):
                raise ConfigurationError("Defina STAFF_USER para habilitar o painel.")
            credential("STAFF_TOKEN", self.staff_token, 24)

        self.pagbank = env.get("PAGBANK_TOKEN", "")
        debit = env.get("PAGBANK_DEBIT", "false")
        if debit not in ("true", "false"):
            raise ConfigurationError("Confira PAGBANK_DEBIT.")
        self.debit = debit == "true"
        self.mp_token = env.get("MERCADO_PAGO_ACCESS_TOKEN", "")
        self.mp_secret = env.get("MERCADO_PAGO_WEBHOOK_SECRET", "")
        if not self.mp_token or not self.mp_secret:
            self.mp_token = self.mp_secret = ""
        expected = "sandbox" if self.sandbox else "production"
        if self.pagbank or self.mp_token:
            if not self.base_url.startswith("https://"):
                raise ConfigurationError("Pagamentos exigem PUBLIC_BASE_URL com HTTPS.")
        if self.pagbank:
            credential("PAGBANK_TOKEN", self.pagbank, 16)
            if env.get("PAGBANK_ENV") != expected or len(self.base_url + "/api/pagbank") > 100:
                raise ConfigurationError("Confira PAGBANK_ENV e PUBLIC_BASE_URL.")
        if self.mp_token:
            credential("MERCADO_PAGO_ACCESS_TOKEN", self.mp_token, 16)
            credential("MERCADO_PAGO_WEBHOOK_SECRET", self.mp_secret, 16)
            if (env.get("MERCADO_PAGO_ENV") != expected
                    or self.production and self.mp_token.startswith("TEST-")):
                raise ConfigurationError("Confira o ambiente do Mercado Pago.")
        values = [self.public_key, self.db_secret, self.signing_key, self.staff_token,
                  self.pagbank, self.mp_token, self.mp_secret]
        used = [v for v in values if v]
        if len(set(used)) != len(used):
            raise ConfigurationError("Use credenciais independentes para cada finalidade.")

    @classmethod
    def load(cls):
        return cls(environment(os.environ, Path(__file__).with_name(".env")))
