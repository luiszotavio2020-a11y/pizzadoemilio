"""Controles de segurança da aplicação para uma instância do servidor."""

import hashlib
import math
import secrets
import threading
import time
from collections import OrderedDict, deque
from dataclasses import dataclass
from urllib.request import HTTPRedirectHandler, build_opener


class NoRedirect(HTTPRedirectHandler):
    # Não encaminhar as credenciais de uma API a outro endereço.
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


api_open = build_opener(NoRedirect()).open


class RateLimit:
    """Janela móvel, com limite de memória e sem confiar no IP enviado pelo cliente."""

    def __init__(self, limit, seconds=60):
        self.limit = limit
        self.seconds = seconds
        self._lock = threading.Lock()
        self._events = OrderedDict()

    def check(self, source, *, success=False):
        """Retorna o tempo de espera em segundos. Um login válido zera as falhas."""
        with self._lock:
            now = time.monotonic()
            events = self._events.pop(source, deque())
            while events and events[0] <= now - self.seconds:
                events.popleft()
            if len(events) >= self.limit:
                self._events[source] = events
                return math.ceil(events[0] + self.seconds - now)
            if not success:
                events.append(now)
                self._events[source] = events
                if len(self._events) > 4096:
                    self._events.popitem(last=False)
            return 0


@dataclass
class Session:
    csrf: str
    created: float
    last_use: float


class StaffSessions:
    IDLE = 15 * 60
    LIFETIME = 8 * 60 * 60

    def __init__(self):
        self._sessions = OrderedDict()
        self._lock = threading.Lock()

    @staticmethod
    def _key(token):
        return hashlib.sha256(token.encode()).digest()

    def start(self, previous):
        token = secrets.token_urlsafe(32)
        csrf = secrets.token_urlsafe(32)
        with self._lock:
            now = time.monotonic()
            self._sessions.pop(self._key(previous), None)
            self._sessions[self._key(token)] = Session(csrf, now, now)
            if len(self._sessions) > 256:
                self._sessions.popitem(last=False)
        return token, csrf

    def authorize(self, token, csrf, *, poll=False, logout=False):
        with self._lock:
            now = time.monotonic()
            key = self._key(token)
            session = self._sessions.get(key)
            if session is None:
                return False
            if now - session.created >= self.LIFETIME or now - session.last_use >= self.IDLE:
                del self._sessions[key]
                return False
            if not secrets.compare_digest(session.csrf.encode(), csrf.encode()):
                return False
            if logout:
                del self._sessions[key]
            elif not poll:
                session.last_use = now
            return True


def unique_fields(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Campo JSON repetido.")
        result[key] = value
    return result


def invalid_number(value):
    raise ValueError("Número JSON inválido.")


def valid_text(value, limit):
    if not isinstance(value, str) or len(value.strip()) > limit:
        return False
    return all(c in "\n\r\t" or c.isprintable() or c.isspace() for c in value)
