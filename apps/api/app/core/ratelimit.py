"""In-process sliding-window rate limiter.

Limits are per API process. Behind several instances use a shared limiter (e.g. at the proxy);
this is documented as a V1 limitation.
"""
from __future__ import annotations

import threading
import time
from collections import defaultdict, deque

from app.core.errors import AppError


class RateLimiter:
    def __init__(self, limit: int, window: float = 60.0):
        self.limit = limit
        self.window = window
        self._hits: dict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def check(self, key: str) -> None:
        now = time.monotonic()
        with self._lock:
            q = self._hits[key]
            while q and now - q[0] > self.window:
                q.popleft()
            if len(q) >= self.limit:
                retry = max(1, int(self.window - (now - q[0])))
                err = AppError("RATE_LIMITED", "Too many requests. Please slow down.", 429, True)
                err.headers = {"Retry-After": str(retry)}  # type: ignore[attr-defined]
                raise err
            q.append(now)
            if len(self._hits) > 10_000:  # bound memory
                for k in [k for k, v in self._hits.items() if not v][:1000]:
                    self._hits.pop(k, None)

    def reset(self) -> None:
        with self._lock:
            self._hits.clear()


ip_limiter = RateLimiter(limit=300)
user_limiter = RateLimiter(limit=120)


def configure(per_minute: int) -> None:
    user_limiter.limit = per_minute
    ip_limiter.limit = per_minute * 3
