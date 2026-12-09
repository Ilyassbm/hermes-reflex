"""Event coalescing buffer: accumulates minor events and wakes the bot once with a digest."""

from __future__ import annotations

import threading
from typing import Any

from .models import ReflexEvent, now_ts
from .store import ReflexStore


class EventCoalescer:
    """Buffers low-priority events until count or age threshold triggers a single summary wake."""

    def __init__(
        self,
        store: ReflexStore,
        *,
        max_events: int = 10,
        max_age_seconds: float = 1800.0,
    ) -> None:
        self.store = store
        self.max_events = max(2, int(max_events))
        self.max_age_seconds = max(30.0, float(max_age_seconds))
        self._lock = threading.Lock()

    def push(self, event: ReflexEvent, *, rule_name: str = "") -> int:
        with self._lock:
            buf = self.store.load_buffer()
            buf.append(
                {
                    "at": event.timestamp or now_ts(),
                    "source": event.source,
                    "event_type": event.event_type,
                    "sender": event.sender,
                    "session_key": event.session_key,
                    "rule": rule_name,
                    "text": (event.text or "")[:240],
                }
            )
            self.store.save_buffer(buf)
            return len(buf)

    def count(self) -> int:
        with self._lock:
            return len(self.store.load_buffer())

    def flush_if_ready(self, *, force: bool = False, now: float | None = None) -> dict[str, Any] | None:
        ts = now_ts() if now is None else now
        with self._lock:
            buf = self.store.load_buffer()
            if not buf:
                return None
            oldest = float(buf[0].get("at") or ts)
            ready = force or len(buf) >= self.max_events or (ts - oldest) >= self.max_age_seconds
            if not ready:
                return None
            self.store.save_buffer([])

        lines = [f"[hermes-reflex coalesced digest · {len(buf)} events]"]
        for item in buf[:25]:
            src = item.get("source") or "event"
            et = item.get("event_type") or ""
            tx = item.get("text") or ""
            lines.append(f"- ({src}/{et}) {tx}")
        if len(buf) > 25:
            lines.append(f"… and {len(buf) - 25} more events")

        # Prefer the most recent non-empty session_key in the batch
        skey = ""
        for item in reversed(buf):
            if item.get("session_key"):
                skey = str(item["session_key"])
                break

        return {
            "count": len(buf),
            "session_key": skey,
            "prompt": "\n".join(lines),
        }
