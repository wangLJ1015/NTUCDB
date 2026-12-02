"""密碼雜湊、登入 token 與登入失敗次數限制（api_spec.md 1.2；藍圖 3.0.12 P5-3、P5-4、P5-6）。

- 密碼以 bcrypt 雜湊（R-08），cost 由設定決定（預設 12）。bcrypt 只使用前 72 bytes，所以
  密碼長度上限以 UTF-8 的 72 bytes 計；超過的密碼一律視為比對失敗。
- 登入 token 是 HS256 的 JWT，內容只有 sub（user_id）、iat、exp。
- 失敗次數依「login 正規化後＋來源 IP」計數，放在後端行程的記憶體（已知限制：重新啟動
  歸零、多個後端行程不共用）。
"""

from __future__ import annotations

import math
import re
import secrets
import threading
import time
from collections import deque
from collections.abc import Callable
from datetime import UTC, datetime, timedelta

import bcrypt
import jwt

MAX_PASSWORD_BYTES = 72
_COST_RE = re.compile(r"^\$2[aby]\$(\d{2})\$")


def password_bytes_ok(password: str) -> bool:
    return len(password.encode("utf-8")) <= MAX_PASSWORD_BYTES


def hash_password(password: str, cost: int) -> str:
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt(rounds=cost)).decode("ascii")


def verify_password(password: str, password_hash: str) -> bool:
    """比對密碼；雜湊格式不對（例如種子帳號的 `!`）或密碼過長時回 False。"""
    if not password_bytes_ok(password):
        return False
    try:
        return bcrypt.checkpw(password.encode("utf-8"), password_hash.encode("ascii"))
    except (ValueError, UnicodeEncodeError):
        return False


def hash_cost(password_hash: str) -> int | None:
    match = _COST_RE.match(password_hash)
    return int(match.group(1)) if match else None


def needs_rehash(password_hash: str, cost: int) -> bool:
    """W-31：雜湊記錄的 cost 低於目前設定時，登入成功後重新雜湊。"""
    current = hash_cost(password_hash)
    return current is not None and current < cost


class TokenError(Exception):
    pass


class TokenCodec:
    algorithm = "HS256"

    def __init__(self, secret: str, ttl_seconds: int) -> None:
        self._secret = secret
        self.ttl_seconds = ttl_seconds

    @classmethod
    def ephemeral(cls, ttl_seconds: int) -> TokenCodec:
        """開發環境沒有設定 JWT_SECRET 時使用；後端重新啟動後舊 token 失效。"""
        return cls(secrets.token_urlsafe(48), ttl_seconds)

    def encode(self, user_id: int, now: datetime | None = None) -> str:
        issued = now or datetime.now(UTC)
        payload = {
            "sub": str(user_id),
            "iat": issued,
            "exp": issued + timedelta(seconds=self.ttl_seconds),
        }
        return jwt.encode(payload, self._secret, algorithm=self.algorithm)

    def decode(self, token: str) -> int:
        try:
            payload = jwt.decode(
                token,
                self._secret,
                algorithms=[self.algorithm],
                options={"require": ["sub", "iat", "exp"]},
            )
            return int(payload["sub"])
        except (jwt.PyJWTError, ValueError, TypeError) as exc:
            raise TokenError(str(exc)) from None


def normalize_login(login: str) -> str:
    return login.strip().lower()


class LoginLimiter:
    """15 分鐘內失敗 5 次後，該組合在剩餘時間內的登入一律回 429（P5-4）。"""

    def __init__(
        self,
        max_failures: int,
        window_seconds: int,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.max_failures = max_failures
        self.window_seconds = window_seconds
        self._clock = clock
        self._failures: dict[tuple[str, str], deque[float]] = {}
        self._lock = threading.Lock()

    def _recent(self, key: tuple[str, str], now: float) -> deque[float]:
        times = self._failures.get(key)
        if times is None:
            return deque()
        while times and times[0] <= now - self.window_seconds:
            times.popleft()
        if not times:
            del self._failures[key]
        return times

    def retry_after(self, login: str, ip: str) -> int | None:
        """被擋下時回傳還要等幾秒；沒有被擋時回傳 None。"""
        key = (normalize_login(login), ip)
        with self._lock:
            now = self._clock()
            times = self._recent(key, now)
            if len(times) < self.max_failures:
                return None
            # 視窗內第 max_failures 新的一次失敗滿 15 分鐘後，就不再達到上限。
            unblock_at = times[-self.max_failures] + self.window_seconds
            return max(1, math.ceil(unblock_at - now))

    def record_failure(self, login: str, ip: str) -> None:
        key = (normalize_login(login), ip)
        with self._lock:
            now = self._clock()
            self._recent(key, now)
            self._failures.setdefault(key, deque()).append(now)

    def clear(self, login: str, ip: str) -> None:
        with self._lock:
            self._failures.pop((normalize_login(login), ip), None)
