"""Barreira local heurística. Inspeciona somente objetos Git, nunca o .env de trabalho."""

import argparse
from fnmatch import fnmatchcase
from pathlib import PurePosixPath
import re
import subprocess
import sys


PRIVATE_DIRS = {
    ".git", "secrets", "data", "exports", "backup", "backups", "logs", ".vercel",
    ".branches", ".temp", ".aws", "node_modules", ".venv", "venv", "__pycache__",
}
PRIVATE_FILES = """
    .env .env.* credentials.json service-account*.json secrets.json .npmrc .netrc .pgpass
    *.pem *.key *.p12 *.pfx id_rsa id_ed25519 *.db *.sqlite* *.dump backup*.sql dump*.sql
    *.bak *.backup *.old *.zip *.gz *.tar *.log *.tmp *.temp *.csv *.xlsx *.ndjson *.pyc
    *customers*.json *clientes*.json *pedidos*.json *orders*.json
""".split()
SENSITIVE = {
    "chave privada": rb"-----BEGIN (?:[A-Z0-9 ]+ )?PRIVATE KEY-----",
    "token de acesso": rb"(?:gh[pousr]_|github_pat_|sb_secret_|sbp_|sk_live_|APP_USR-|xox[baprs]-)[\w-]{16,}",
    "chave de nuvem": rb"(?:AKIA|ASIA)[A-Z0-9]{16}\b",
    "credencial em URL": rb"(?:postgres(?:ql)?|mysql|https?|redis)://[^\s/'\"@]+:[^\s/'\"@]+@",
    "token assinado": rb"eyJ[\w-]{10,}\.eyJ[\w-]{10,}\.[\w-]{16,}",
    "segredo literal": (
        rb"(?i)\b(?:STAFF_TOKEN|PIZZA_DB_SECRET|RECEIPT_SIGNING_KEY|PAGBANK_TOKEN|"
        rb"MERCADO_PAGO_(?:ACCESS_TOKEN|WEBHOOK_SECRET)|SUPABASE_(?:SECRET_KEY|SERVICE_ROLE_KEY)|"
        rb"access_token|api_key|client_secret|password|webhook_secret|private_key)"
        rb"""['"]?[ \t]*[:=][ \t]*(?:['"][^'"\r\n]{12,}['"]|"""
        # Diferenciar uma referência de atributo sem aspas de uma senha literal.
        rb"""(?![a-z_]\w*\.[a-z_]\w*\s*(?:[,;}]|$))[A-Za-z0-9_+=./!@#$%-]{12,}(?=[\s,;}]|$))"""
    ),
}
PATTERNS = {name: re.compile(pattern, re.MULTILINE) for name, pattern in SENSITIVE.items()}


def private_path(path):
    parts = PurePosixPath(path.lower()).parts
    return bool(PRIVATE_DIRS.intersection(parts[:-1])) or (
        path != ".env.example" and any(fnmatchcase(parts[-1], p) for p in PRIVATE_FILES)
    )


def inspect_blob(content):
    return [kind for kind, test in PATTERNS.items() if test.search(content)]


def git(*args):
    return subprocess.check_output(["git", *args], stderr=subprocess.DEVNULL)


def files(commit=None):
    output = git("ls-tree", "-rz", commit) if commit else git("ls-files", "--stage", "-z")
    for record in output.split(b"\0"):
        if not record:
            continue
        metadata, path = record.split(b"\t", 1)
        mode, second, third = metadata.split()
        if mode != b"160000":  # O submódulo de documentação tem repositório próprio.
            yield (path.decode(errors="replace"), third if commit else second, mode)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--history", action="store_true", help="Inclui todos os commits locais alcançáveis.")
    mode.add_argument("--staged", action="store_true", help="Verifica o índice completo do próximo commit.")
    args = parser.parse_args()
    commits = git("rev-list", "--all").splitlines() if args.history else []
    findings = set()
    known = {}
    for commit in [None, *commits]:
        for name, oid, mode in files(commit):
            if private_path(name) or mode == b"120000":
                findings.add((name, "caminho restrito ou link simbólico"))
            if oid not in known:
                known[oid] = inspect_blob(git("cat-file", "blob", oid))
            findings.update((name, kind) for kind in known[oid])
        if commit:
            findings.update(("mensagem de commit", kind) for kind in inspect_blob(git("log", "-1", "--format=%B", commit)))
    for name, kind in sorted(findings):
        print(f"Revisar {name!r} ({kind})", file=sys.stderr)
    print(f"Objetos de arquivo verificados {len(known)} | Commits {len(commits)} | Alertas {len(findings)}")
    return bool(findings)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, subprocess.CalledProcessError):
        sys.exit("Não foi possível verificar os arquivos do Git.")
