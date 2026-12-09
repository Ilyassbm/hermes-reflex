"""Deterministic anti-loop limiter (zero dollar-budget configuration)."""

from __future__ import annotations

import threading
from collections import deque

from .models import now_ts


class AntiLoopLimiter:
    """Prevents runaway proactive wakeups using cooldowns and a rolling hourly ceiling."""

    def __init__(self, *, max_wakeups_per_hour: int = 12, default_cooldown_s: int = 60) -> None:
        self.max_wakeups_per_hour = max(1, int(max_wakeups_per_hour))
        self.default_cooldown_s = max(0, int(default_cooldown_s))
        self._lock = threading.Lock()
        self._wake_timestamps: deque[float] = deque()
        self._key_last_seen: dict[str, float] = {}

    def set_max_wakeups_per_hour(self, limit: int) -> None:
        with self._lock:
            self.max_wakeups_per_hour = max(1, int(limit))

    def _prune(self, ts: float) -> None:
        cutoff = ts - 3600.0
        while self._wake_timestamps and self._wake_timestamps[0] < cutoff:
            self._wake_timestamps.popleft()
        # Keep dedupe map bounded
        if len(self._key_last_seen) > 512:
            stale = [k for k, v in self._key_last_seen.items() if ts - v > 3600.0]
            for k in stale:
                del self._key_last_seen[k]

    def allow_wakeup(
        self,
        key: str = "",
        *,
        cooldown_s: int | None = None,
        now: float | None = None,
    ) -> tuple[bool, str]:
        """Check and record a proactive wakeup. Returns (allowed, reason)."""
        ts = now_ts() if now is None else now
        cd = self.default_cooldown_s if cooldown_s is None else max(0, int(cooldown_s))
        with self._lock:
            self._prune(ts)
            if key:
                last = self._key_last_seen.get(key)
                if last is not None and cd > 0 and (ts - last) < cd:
                    wait = int(cd - (ts - last)) + 1
                    return False, f"dedupe cooldown active for {key!r} ({wait}s left)"
            if len(self._wake_timestamps) >= self.max_wakeups_per_hour:
                return False, f"anti-loop ceiling reached ({self.max_wakeups_per_hour} wakeups/hour)"
            self._wake_timestamps.append(ts)
            if key:
                self._key_last_seen[key] = ts
            return True, "ok"

    def stats(self, *, now: float | None = None) -> dict[str, int]:
        ts = now_ts() if now is None else now
        with self._lock:
            self._prune(ts)
            return {
                "wakeups_last_hour": len(self._wake_timestamps),
                "max_wakeups_per_hour": self.max_wakeups_per_hour,
            }
