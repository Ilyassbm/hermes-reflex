"""Local 0-token Behavior Tree evaluator (inspired by The Harness's Reflexes.select)."""

from __future__ import annotations

import re
from typing import Any

from .models import ReflexEvent, ReflexRule, TreeDecision, now_ts


def _resolve_path(payload: dict[str, Any], dotted: str) -> Any:
    cur: Any = payload
    for part in dotted.split("."):
        if isinstance(cur, dict) and part in cur:
            cur = cur[part]
        else:
            return None
    return cur


def matches_condition(cond: dict[str, Any], event: ReflexEvent) -> bool:
    """Evaluate a declarative condition dict against a normalized ReflexEvent (0 LLM tokens)."""
    if not cond:
        return True

    # Boolean combinators
    if "all" in cond:
        items = cond["all"]
        if not isinstance(items, list) or not all(
            isinstance(sub, dict) and matches_condition(sub, event) for sub in items
        ):
            return False

    if "any" in cond:
        items = cond["any"]
        if not isinstance(items, list) or not any(
            isinstance(sub, dict) and matches_condition(sub, event) for sub in items
        ):
            return False

    if "not" in cond:
        sub = cond["not"]
        if isinstance(sub, dict) and matches_condition(sub, event):
            return False

    # Scalar event fields
    if "source" in cond:
        want = cond["source"]
        if isinstance(want, list):
            if event.source.lower() not in {str(x).lower() for x in want}:
                return False
        elif event.source.lower() != str(want).lower():
            return False

    if "event_type" in cond:
        want = cond["event_type"]
        if isinstance(want, list):
            if event.event_type.lower() not in {str(x).lower() for x in want}:
                return False
        elif event.event_type.lower() != str(want).lower():
            return False

    if "sender" in cond:
        if event.sender.lower() != str(cond["sender"]).lower():
            return False

    if "mentioned" in cond:
        if bool(event.mentioned) != bool(cond["mentioned"]):
            return False

    if "contains" in cond:
        needle = str(cond["contains"]).lower()
        if needle and needle not in (event.text or "").lower():
            return False

    if "regex" in cond:
        pattern = str(cond["regex"])
        try:
            if not re.search(pattern, event.text or "", re.IGNORECASE):
                return False
        except re.error:
            return False

    if "field" in cond and isinstance(cond["field"], dict):
        f = cond["field"]
        path = str(f.get("path") or "").strip()
        if not path:
            return False
        val = _resolve_path(event.payload, path)
        if "eq" in f and val != f["eq"]:
            return False
        if "in" in f and isinstance(f["in"], list) and val not in f["in"]:
            return False
        if "contains" in f and str(f["contains"]).lower() not in str(val or "").lower():
            return False
        if "exists" in f and (val is not None) != bool(f["exists"]):
            return False

    return True


def evaluate_tree(
    rules: list[ReflexRule],
    event: ReflexEvent,
    *,
    now: float | None = None,
) -> TreeDecision:
    """Walk enabled rules in priority order; first match wins.

    Self-emitted events never trigger rules (prevents echo loops).
    """
    if event.is_self:
        return TreeDecision(matched=False, action="pass", reason="self-event ignored")

    ts = now_ts() if now is None else now
    ordered = sorted(rules, key=lambda r: (r.priority, r.id))

    for rule in ordered:
        if not rule.enabled:
            continue
        if not matches_condition(rule.when, event):
            continue
        if rule.cooldown_s > 0 and rule.last_hit_at > 0 and (ts - rule.last_hit_at) < rule.cooldown_s:
            return TreeDecision(
                matched=True,
                action="cooldown",
                rule_id=rule.id,
                rule_name=rule.name,
                note=rule.note,
                reason=f"rule {rule.id} in cooldown ({rule.cooldown_s}s)",
            )
        return TreeDecision(
            matched=True,
            action=rule.action,
            rule_id=rule.id,
            rule_name=rule.name,
            note=rule.note,
            reason=f"matched rule {rule.name}",
            check=rule.check,
        )

    return TreeDecision(matched=False, action="pass", reason="no rule matched")
