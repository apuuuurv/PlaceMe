"""Small in-process, fixed-window failure counters for login throttling.

Limitations (documented in docs/ENGINEERING_CONTRACTS.md and KI-30): state lives in one
process. Several Uvicorn workers or API instances each count independently, and a
restart clears all counters. Production needs a shared store (e.g. Redis) — deferred.
"""

import hashlib
import math
import time
from collections import OrderedDict
from collections.abc import Callable


class FixedWindowCounter:
    """Counts events per key inside a fixed time window, with bounded memory.

    All methods are synchronous and contain no ``await``, so they are atomic with
    respect to the asyncio event loop.
    """

    def __init__(
        self,
        *,
        limit: int,
        window_seconds: float,
        max_keys: int,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        if limit < 1 or window_seconds <= 0 or max_keys < 1:
            raise ValueError("limit, window_seconds and max_keys must be positive")
        self.limit = limit
        self.window_seconds = window_seconds
        self.max_keys = max_keys
        self._clock = clock
        # key -> (window_start, count); ordered oldest-window-first for eviction.
        self._entries: OrderedDict[str, tuple[float, int]] = OrderedDict()

    def __len__(self) -> int:
        return len(self._entries)

    def _live(self, key: str, now: float) -> tuple[float, int] | None:
        entry = self._entries.get(key)
        if entry is None:
            return None
        if now - entry[0] >= self.window_seconds:
            del self._entries[key]
            return None
        return entry

    def retry_after(self, key: str) -> int | None:
        """Seconds until ``key`` may try again, or None when it is not limited."""
        now = self._clock()
        entry = self._live(key, now)
        if entry is None or entry[1] < self.limit:
            return None
        return max(1, math.ceil(self.window_seconds - (now - entry[0])))

    def hit(self, key: str) -> None:
        """Record one event for ``key``."""
        now = self._clock()
        entry = self._live(key, now)
        if entry is None:
            self._make_room(now)
            self._entries[key] = (now, 1)
        else:
            self._entries[key] = (entry[0], entry[1] + 1)

    def _make_room(self, now: float) -> None:
        if len(self._entries) < self.max_keys:
            return
        # Drop expired windows first (oldest first), then the oldest live window.
        while self._entries:
            key, (start, _count) = next(iter(self._entries.items()))
            if now - start < self.window_seconds:
                break
            del self._entries[key]
        while len(self._entries) >= self.max_keys:
            self._entries.popitem(last=False)


class LoginRateLimiter:
    """Throttle failed sign-in attempts per client IP and per (hashed) email.

    Only *failed credential checks* are counted, and unknown and known emails are
    counted identically, so the limiter never reveals whether an account exists.
    """

    def __init__(
        self,
        *,
        window_seconds: float,
        max_per_ip: int,
        max_per_email: int,
        max_keys: int,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._by_ip = FixedWindowCounter(
            limit=max_per_ip, window_seconds=window_seconds, max_keys=max_keys, clock=clock
        )
        self._by_email = FixedWindowCounter(
            limit=max_per_email, window_seconds=window_seconds, max_keys=max_keys, clock=clock
        )

    @staticmethod
    def _email_key(email: str) -> str:
        # Hash so the limiter never holds plaintext addresses in memory.
        return hashlib.sha256(email.strip().lower().encode("utf-8")).hexdigest()

    def retry_after(self, *, ip: str, email: str) -> int | None:
        waits = [
            w
            for w in (
                self._by_ip.retry_after(ip),
                self._by_email.retry_after(self._email_key(email)),
            )
            if w is not None
        ]
        return max(waits) if waits else None

    def record_failure(self, *, ip: str, email: str) -> None:
        self._by_ip.hit(ip)
        self._by_email.hit(self._email_key(email))
