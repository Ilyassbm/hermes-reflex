"""Self-scheduled intentions (one-shot & recurring, time & event) + hot-reload-safe scheduler."""

from __future__ import annotations

import logging
import threading
from typing import Any, Callable, Optional

from .models import Intention, ReflexEvent, new_id, now_ts
from .store import ReflexStore
from .tree import matches_condition

logger = logging.getLogger("hermes_reflex.intentions")

# Global registry keyed by resolved data_dir so hot-reloads cleanly stop prior daemon threads.
_ACTIVE_SCHEDULERS: dict[str, "IntentionScheduler"] = {}
_SCHED_LOCK = threading.Lock()


class IntentionManager:
    """CRUD, recurring schedule advancement, and trigger matching for bot intentions."""

    def __init__(self, store: ReflexStore) -> None:
        self.store = store
        self._lock = threading.RLock()

    def leave(
        self,
        goal: str,
        *,
        due_in_minutes: Optional[float] = None,
        due_at: Optional[float] = None,
        on_event: Optional[dict[str, Any]] = None,
        repeat_every_minutes: Optional[float] = None,
        max_runs: int = 1,
        until_event: Optional[dict[str, Any]] = None,
        expires_in_minutes: Optional[float] = None,
        session_key: str = "",
        origin: Optional[dict[str, Any]] = None,
        dedupe_key: str = "",
        context: str = "",
        now: Optional[float] = None,
    ) -> Intention:
        clean_goal = str(goal or "").strip()
        if not clean_goal:
            raise ValueError("goal must be non-empty")

        ts = now_ts() if now is None else now
        resolved_due: Optional[float] = due_at
        if resolved_due is None and due_in_minutes is not None:
            mins = float(due_in_minutes)
            if mins <= 0:
                raise ValueError("due_in_minutes must be positive")
            resolved_due = ts + mins * 60.0

        rep_mins: Optional[float] = None
        if repeat_every_minutes is not None:
            rep_mins = float(repeat_every_minutes)
            if rep_mins <= 0:
                raise ValueError("repeat_every_minutes must be positive")
            if resolved_due is None:
                resolved_due = ts + rep_mins * 60.0

        if resolved_due is None and not on_event:
            raise ValueError("Provide due_in_minutes, due_at, repeat_every_minutes, or on_event")

        runs_cap = max(1, int(max_runs or (6 if rep_mins else 1)))
        expires_at = (ts + float(expires_in_minutes) * 60.0) if expires_in_minutes and float(expires_in_minutes) > 0 else None
        clean_dedupe = str(dedupe_key or "").strip()

        with self._lock:
            items = self.store.load_intentions()
            if clean_dedupe:
                for existing in items:
                    if existing.status == "pending" and existing.dedupe_key == clean_dedupe:
                        existing.goal = clean_goal
                        existing.due_at = resolved_due
                        existing.on_event = dict(on_event) if isinstance(on_event, dict) else None
                        existing.repeat_every_minutes = rep_mins
                        existing.max_runs = runs_cap
                        existing.until_event = dict(until_event) if isinstance(until_event, dict) else None
                        existing.expires_at = expires_at
                        existing.session_key = session_key or existing.session_key
                        existing.origin = dict(origin) if isinstance(origin, dict) else existing.origin
                        existing.context = context or existing.context
                        self.store.save_intentions(items)
                        return existing

            item = Intention(
                id=new_id("int"),
                goal=clean_goal,
                status="pending",
                created_at=ts,
                due_at=resolved_due,
                on_event=dict(on_event) if isinstance(on_event, dict) else None,
                repeat_every_minutes=rep_mins,
                max_runs=runs_cap,
                run_count=0,
                until_event=dict(until_event) if isinstance(until_event, dict) else None,
                expires_at=expires_at,
                session_key=session_key,
                origin=dict(origin) if isinstance(origin, dict) else None,
                dedupe_key=clean_dedupe,
                context=context,
            )
            items.append(item)
            self.store.save_intentions(items)
            return item

    def list(self, *, status: str = "all") -> list[Intention]:
        want = str(status or "all").lower()
        with self._lock:
            items = self.store.load_intentions()
        if want != "all":
            items = [i for i in items if i.status == want]
        items.sort(key=lambda i: (0 if i.status == "pending" else 1, i.due_at or float("inf"), -i.created_at))
        return items

    def get(self, intention_id: str) -> Intention | None:
        with self._lock:
            for item in self.store.load_intentions():
                if item.id == intention_id:
                    return item
        return None

    def cancel(self, intention_id: str) -> bool:
        with self._lock:
            items = self.store.load_intentions()
            changed = False
            for item in items:
                if item.id == intention_id and item.status == "pending":
                    item.status = "cancelled"
                    changed = True
                    break
            if changed:
                self.store.save_intentions(items)
            return changed

    def expire_stale(self, *, now: Optional[float] = None) -> list[Intention]:
        ts = now_ts() if now is None else now
        expired: list[Intention] = []
        with self._lock:
            items = self.store.load_intentions()
            changed = False
            for item in items:
                if item.status == "pending" and item.expires_at is not None and item.expires_at <= ts:
                    item.status = "expired"
                    item.trigger_reason = "expired"
                    expired.append(item)
                    changed = True
            if changed:
                self.store.save_intentions(items)
        return expired

    def check_until_event(self, event: ReflexEvent, *, now: Optional[float] = None) -> list[Intention]:
        """Auto-complete pending intentions whose until_event stop condition matches."""
        if event.is_self:
            return []
        ts = now_ts() if now is None else now
        completed: list[Intention] = []
        with self._lock:
            items = self.store.load_intentions()
            changed = False
            for item in items:
                if item.status != "pending" or not item.until_event:
                    continue
                if matches_condition(item.until_event, event):
                    item.status = "completed"
                    item.triggered_at = ts
                    item.trigger_reason = f"until_event:{event.source}:{event.event_type}"
                    completed.append(item)
                    changed = True
            if changed:
                self.store.save_intentions(items)
        return completed

    def collect_due(self, *, now: Optional[float] = None) -> list[Intention]:
        ts = now_ts() if now is None else now
        self.expire_stale(now=ts)
        with self._lock:
            return [
                i for i in self.store.load_intentions()
                if i.status == "pending" and i.due_at is not None and i.due_at <= ts
            ]

    def match_event(self, event: ReflexEvent) -> list[Intention]:
        if event.is_self:
            return []
        with self._lock:
            matched: list[Intention] = []
            for item in self.store.load_intentions():
                if item.status != "pending" or not item.on_event:
                    continue
                if matches_condition(item.on_event, event):
                    matched.append(item)
            return matched

    def mark_triggered(self, intention_id: str, *, reason: str = "", now: Optional[float] = None) -> Intention | None:
        ts = now_ts() if now is None else now
        with self._lock:
            items = self.store.load_intentions()
            for item in items:
                if item.id == intention_id and item.status == "pending":
                    item.run_count += 1
                    item.triggered_at = ts
                    item.trigger_reason = reason
                    can_repeat = (
                        item.repeat_every_minutes is not None
                        and item.repeat_every_minutes > 0
                        and item.run_count < item.max_runs
                        and (item.expires_at is None or ts + item.repeat_every_minutes * 60.0 < item.expires_at)
                    )
                    if can_repeat:
                        item.due_at = ts + float(item.repeat_every_minutes) * 60.0
                        item.status = "pending"
                    else:
                        item.status = "triggered"
                    self.store.save_intentions(items)
                    return item
        return None

    def render_prompt_summary(self, *, max_items: int = 8) -> str:
        pending = self.list(status="pending")[:max_items]
        if not pending:
            return ""
        now = now_ts()
        lines = ["Pending self-scheduled intentions (manage with leave_intention / cancel_intention):"]
        for item in pending:
            when_parts: list[str] = []
            if item.due_at is not None:
                mins = max(0, int(round((item.due_at - now) / 60.0)))
                when_parts.append(f"in ~{mins}m" if mins > 0 else "due now")
            if item.repeat_every_minutes:
                when_parts.append(f"every {int(item.repeat_every_minutes)}m ({item.run_count}/{item.max_runs})")
            if item.on_event:
                when_parts.append("on_event")
            tag = ", ".join(when_parts) or "scheduled"
            lines.append(f"- [{item.id}] ({tag}) {item.goal[:140]}")
        return "\n".join(lines)


class IntentionScheduler:
    """Lightweight hot-reload-safe daemon checking due intentions, coalesced digests, and 0-token checks."""

    def __init__(
        self,
        manager: IntentionManager,
        on_due: Callable[[Intention], None],
        *,
        on_tick: Optional[Callable[[], None]] = None,
        poll_interval_s: float = 15.0,
    ) -> None:
        self.manager = manager
        self.on_due = on_due
        self.on_tick = on_tick
        self.poll_interval_s = max(2.0, float(poll_interval_s))
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._key = str(manager.store.data_dir.resolve())

    def start(self) -> None:
        with _SCHED_LOCK:
            prev = _ACTIVE_SCHEDULERS.get(self._key)
            _ACTIVE_SCHEDULERS[self._key] = self
        if prev is not None and prev is not self:
            prev.stop()

        if self._thread is not None and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(
            target=self._loop,
            name="hermes-reflex-intentions",
            daemon=True,
        )
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread is not None and self._thread.is_alive():
            self._thread.join(timeout=2.0)
        self._thread = None
        with _SCHED_LOCK:
            if _ACTIVE_SCHEDULERS.get(self._key) is self:
                _ACTIVE_SCHEDULERS.pop(self._key, None)

    def tick_once(self) -> int:
        due = self.manager.collect_due()
        for item in due:
            try:
                self.on_due(item)
            except Exception:
                logger.warning("hermes-reflex intention callback failed for %s", item.id, exc_info=True)
        if self.on_tick is not None:
            try:
                self.on_tick()
            except Exception:
                logger.warning("hermes-reflex scheduler on_tick failed", exc_info=True)
        return len(due)

    def _loop(self) -> None:
        while not self._stop.wait(self.poll_interval_s):
            self.tick_once()
