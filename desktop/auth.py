"""인증 유틸리티 — 외부 라이브러리 없이 표준 라이브러리만 사용한다.

* 비밀번호/PIN: PBKDF2-HMAC-SHA256 (솔트별 저장, 평문 저장 안 함)
* 세션 토큰: HMAC-SHA256 서명 토큰 (만료 시간 포함)
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import secrets
import threading
import time

PBKDF2_ROUNDS = 120_000


def hash_secret(secret: str, salt_hex: str | None = None) -> tuple[str, str]:
    """(hash_hex, salt_hex) 를 돌려준다."""
    salt_hex = salt_hex or secrets.token_hex(16)
    dk = hashlib.pbkdf2_hmac("sha256", secret.encode("utf-8"), bytes.fromhex(salt_hex), PBKDF2_ROUNDS)
    return dk.hex(), salt_hex


def verify_secret(secret: str, hash_hex: str, salt_hex: str) -> bool:
    if not hash_hex or not salt_hex:
        return False
    dk = hashlib.pbkdf2_hmac("sha256", secret.encode("utf-8"), bytes.fromhex(salt_hex), PBKDF2_ROUNDS)
    return hmac.compare_digest(dk.hex(), hash_hex)


def _b64e(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def _b64d(txt: str) -> bytes:
    pad = "=" * (-len(txt) % 4)
    return base64.urlsafe_b64decode(txt + pad)


def make_token(secret_key: str, payload: dict, ttl_sec: int = 12 * 3600) -> str:
    body = dict(payload)
    body["exp"] = int(time.time()) + ttl_sec
    raw = json.dumps(body, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    sig = hmac.new(secret_key.encode("utf-8"), raw, hashlib.sha256).digest()
    return _b64e(raw) + "." + _b64e(sig)


def verify_token(secret_key: str, token: str) -> dict | None:
    try:
        a, b = token.split(".", 1)
        raw = _b64d(a)
        sig = _b64d(b)
    except Exception:
        return None
    want = hmac.new(secret_key.encode("utf-8"), raw, hashlib.sha256).digest()
    if not hmac.compare_digest(sig, want):
        return None
    try:
        body = json.loads(raw.decode("utf-8"))
    except Exception:
        return None
    if int(body.get("exp", 0)) < time.time():
        return None
    return body


class LoginThrottle:
    """같은 IP에서 연속 실패하면 잠시 막는다(사내망 무차별 대입 방지)."""

    def __init__(self, max_fails: int = 6, lock_sec: int = 60):
        self.max_fails = max_fails
        self.lock_sec = lock_sec
        self._state: dict[str, list] = {}
        self._lock = threading.Lock()

    def check(self, key: str) -> int:
        """막혀 있으면 남은 초를, 아니면 0을 돌려준다."""
        with self._lock:
            fails, until = self._state.get(key, [0, 0.0])
            if until and until > time.time():
                return int(until - time.time()) + 1
            return 0

    def fail(self, key: str) -> None:
        with self._lock:
            fails, _ = self._state.get(key, [0, 0.0])
            fails += 1
            until = time.time() + self.lock_sec if fails >= self.max_fails else 0.0
            self._state[key] = [0 if until else fails, until]

    def reset(self, key: str) -> None:
        with self._lock:
            self._state.pop(key, None)


def new_server_key() -> str:
    return os.urandom(32).hex()
