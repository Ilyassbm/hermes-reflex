"""Self-scheduled intentions (time-based and event-based) + lightweight daemon scheduler."""

from __future__ import annotations

import logging
import threading
from typing import Any, Callable, Optional

from .models import Intention, ReflexEvent, new_id, now_ts
from .store import ReflexStore
from .tree import matches_condition

logger = logging.getLogger("hermes_reflex.intentions")


class IntentionManager:
    """CRUD and trigger matching for a bot's self-scheduled intentions."""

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

        if resolved_due is None and not on_event:
            raise ValueError("Provide either due_in_minutes, due_at, or on_event")

        clean_dedupe = str(dedupe_key or "").strip()
        with self._lock:
            items = self.store.load_intentions()
            if clean_dedupe:
                for existing in items:
                    if existing.status == "pending" and existing.dedupe_key == clean_dedupe:
                        existing.goal = clean_goal
                        existing.due_at = resolved_due
                        existing.on_event = dict(on_event) if isinstance(on_event, dict) else None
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

    def collect_due(self, *, now: Optional[float] = None) -> list[Intention]:
        ts = now_ts() if now is None else now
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
                    item.status = "triggered"
                    item.triggered_at = ts
                    item.trigger_reason = reason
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
            if item.on_event:
                when_parts.append("on_event")
            tag = ", ".join(when_parts) or "scheduled"
            lines.append(f"- [{item.id}] ({tag}) {item.goal[:140]}")
        return "\n".join(lines)


class IntentionScheduler:
    """Lightweight background daemon checking due intentions at 15s intervals (0 LLM cost)."""

    def __init__(
        self,
        manager: IntentionManager,
        on_due: Callable[[Intention], None],
        *,
        poll_interval_s: float = 15.0,
    ) -> None:
        self.manager = manager
        self.on_due = on_due
        self.poll_interval_s = max(2.0, float(poll_interval_s))
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None

    def start(self) -> None:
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

    def tick_once(self) -> int:
        due = self.manager.collect_due()
        for item in due:
            try:
                self.on_due(item)
            except Exception:
                logger.warning("hermes-reflex intention callback failed for %s", item.id, exc_info=True)
        return len(due)

    def _loop(self) -> None:
        while not self._stop.wait(self.poll_interval_s):
            self.tick_once()
