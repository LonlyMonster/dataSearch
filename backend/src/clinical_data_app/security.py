import hashlib
import hmac
import os
import secrets
from dataclasses import dataclass
from threading import Lock
from time import monotonic

CAPTCHA_SECONDS = 60
SESSION_SECONDS = 1800
ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"


def password_digest(password: str, salt: bytes) -> bytes:
    return hashlib.scrypt(password.encode(), salt=salt, n=2**15, r=8, p=1, maxmem=64 * 1024**2)


def encode_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    return f"{salt.hex()}:{password_digest(password, salt).hex()}"


@dataclass(frozen=True)
class AdminCredentials:
    username: str
    salt: bytes
    digest: bytes

    @classmethod
    def from_environment(cls) -> "AdminCredentials":
        return cls.from_hash(os.environ["CLINICAL_ADMIN_USERNAME"], os.environ["CLINICAL_ADMIN_PASSWORD_HASH"])

    @classmethod
    def from_hash(cls, username: str, encoded: str) -> "AdminCredentials":
        salt, digest = map(bytes.fromhex, encoded.split(":"))
        if not username or len(salt) < 16 or len(digest) != 64:
            raise ValueError("管理员账号或密码哈希配置无效")
        return cls(username, salt, digest)

    def verify(self, username: str, password: str) -> bool:
        correct_password = hmac.compare_digest(password_digest(password, self.salt), self.digest)
        return hmac.compare_digest(username.encode(), self.username.encode()) and correct_password


@dataclass
class Session:
    csrf_token: str
    expires_at: float
    user_id: int
    generation: int


class CapacityExceeded(Exception):
    pass


class AuthStore:
    def __init__(self, clock=monotonic):
        self.clock = clock
        self._lock = Lock()
        self._challenges: dict[str, tuple[str, float]] = {}
        self._sessions: dict[str, Session] = {}

    def issue_challenge(self, previous: str) -> tuple[str, str]:
        with self._lock:
            self._challenges.pop(previous, None)
            now = self.clock()
            self._challenges = {
                key: value for key, value in self._challenges.items() if value[1] > now
            }
            if len(self._challenges) >= 1024:
                raise CapacityExceeded
            token = secrets.token_urlsafe(32)
            code = "".join(secrets.choice(ALPHABET) for _ in range(4))
            self._challenges[token] = code, now + CAPTCHA_SECONDS
            return token, code

    def consume_challenge(self, token: str, code: str) -> bool:
        with self._lock:
            challenge = self._challenges.pop(token, None)
            return bool(
                challenge
                and challenge[1] > self.clock()
                and hmac.compare_digest(challenge[0].encode(), code.strip().upper().encode())
            )

    def start_session(self, previous: str, user_id: int = 0, generation: int = 0) -> str:
        with self._lock:
            now = self.clock()
            self._sessions = {
                key: value for key, value in self._sessions.items()
                if key != previous and value.expires_at > now
            }
            if len(self._sessions) >= 128:
                raise CapacityExceeded
            token = secrets.token_urlsafe(32)
            self._sessions[token] = Session(secrets.token_urlsafe(32), now + SESSION_SECONDS, user_id, generation)
            return token

    def get_session(self, token: str, *, active: bool = False) -> tuple[str, int, int, int] | None:
        with self._lock:
            session = self._sessions.get(token)
            now = self.clock()
            if session is None or session.expires_at <= now:
                self._sessions.pop(token, None)
                return None
            if active:
                session.expires_at = now + SESSION_SECONDS
            return (session.csrf_token, int((session.expires_at - now) * 1000),
                    session.user_id, session.generation)

    def end_session(self, token: str) -> None:
        with self._lock:
            self._sessions.pop(token, None)

    def end_all_sessions(self) -> None:
        with self._lock:
            self._sessions.clear()
