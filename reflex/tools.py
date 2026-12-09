"""LLM tools registered into Hermes via ctx.register_tool()."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any, Callable

from .intentions import IntentionManager
from .models import ReflexRule, new_id
from .store import ReflexStore


def _parse_due_at(raw: Any) -> float | None:
    if raw is None or raw == "":
        return None
    if isinstance(raw, (int, float)):
        val = float(raw)
        return val / 1000.0 if val > 1e12 else val
    text = str(raw).strip()
    if not text:
        return None
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    dt = datetime.fromisoformat(text)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.timestamp()


def register_reflex_tools(
    ctx: Any,
    store: ReflexStore,
    intentions: IntentionManager,
    resolve_session_key: Callable[[], str],
) -> None:
    """Register self-scheduling and reflex-tree tools on PluginContext."""

    def handle_leave_intention(args: dict[str, Any], **kwargs: Any) -> str:
        try:
            goal = str(args.get("goal") or "").strip()
            due_in = args.get("due_in_minutes")
            due_at = _parse_due_at(args.get("due_at"))
            rep = args.get("repeat_every_minutes")
            max_runs = args.get("max_runs")
            expires_in = args.get("expires_in_minutes")
            on_event = args.get("on_event")
            until_event = args.get("until_event")
            if isinstance(on_event, str) and on_event.strip():
                on_event = json.loads(on_event)
            if isinstance(until_event, str) and until_event.strip():
                until_event = json.loads(until_event)
            skey = str(args.get("session_key") or "").strip() or resolve_session_key()
            item = intentions.leave(
                goal,
                due_in_minutes=float(due_in) if due_in is not None else None,
                due_at=due_at,
                on_event=on_event if isinstance(on_event, dict) else None,
                repeat_every_minutes=float(rep) if rep is not None else None,
                max_runs=int(max_runs) if max_runs is not None else (6 if rep is not None else 1),
                until_event=until_event if isinstance(until_event, dict) else None,
                expires_in_minutes=float(expires_in) if expires_in is not None else None,
                session_key=skey,
                dedupe_key=str(args.get("dedupe_key") or ""),
                context=str(args.get("context") or ""),
            )
            store.append_audit(
                "intention",
                f"Scheduled intention: {item.goal[:120]}",
                detail=f"id={item.id} due_at={item.due_at} repeat={item.repeat_every_minutes} on_event={bool(item.on_event)}",
                session_key=item.session_key,
            )
            return json.dumps({"ok": True, "intention": item.to_dict()}, ensure_ascii=False)
        except Exception as exc:
            return json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False)

    def handle_list_intentions(args: dict[str, Any], **kwargs: Any) -> str:
        status = str(args.get("status") or "pending")
        items = [i.to_dict() for i in intentions.list(status=status)]
        return json.dumps({"ok": True, "mode": store.get_mode(), "count": len(items), "intentions": items}, ensure_ascii=False)

    def handle_cancel_intention(args: dict[str, Any], **kwargs: Any) -> str:
        iid = str(args.get("intention_id") or "").strip()
        if not iid:
            return json.dumps({"ok": False, "error": "intention_id is required"})
        cancelled = intentions.cancel(iid)
        if cancelled:
            store.append_audit("intention", f"Cancelled intention {iid}")
        return json.dumps({"ok": cancelled, "intention_id": iid})

    def handle_reflex_rule(args: dict[str, Any], **kwargs: Any) -> str:
        op = str(args.get("op") or "list").strip().lower()
        try:
            if op == "list":
                rules = [r.to_dict() for r in store.load_rules()]
                return json.dumps({"ok": True, "mode": store.get_mode(), "rules": rules}, ensure_ascii=False)
            if op == "upsert":
                when = args.get("when")
                check = args.get("check")
                if isinstance(when, str) and when.strip():
                    when = json.loads(when)
                if isinstance(check, str) and check.strip():
                    check = json.loads(check)
                rule = ReflexRule.from_dict(
                    {
                        "id": args.get("id") or new_id("rule"),
                        "name": args.get("name") or "Custom reflex rule",
                        "action": args.get("action") or "wake",
                        "enabled": args.get("enabled", True),
                        "priority": args.get("priority", 100),
                        "when": when if isinstance(when, dict) else {},
                        "check": check if isinstance(check, dict) else None,
                        "note": args.get("note") or "",
                        "cooldown_s": args.get("cooldown_s", 60),
                    }
                )
                saved = store.upsert_rule(rule)
                store.append_audit("observe", f"Upserted reflex rule: {saved.name}", rule_id=saved.id)
                return json.dumps({"ok": True, "rule": saved.to_dict()}, ensure_ascii=False)
            if op == "toggle":
                rid = str(args.get("id") or "").strip()
                updated = store.toggle_rule(rid, bool(args.get("enabled", True)))
                if updated is None:
                    return json.dumps({"ok": False, "error": f"Rule {rid!r} not found"})
                return json.dumps({"ok": True, "rule": updated.to_dict()}, ensure_ascii=False)
            if op == "delete":
                rid = str(args.get("id") or "").strip()
                removed = store.delete_rule(rid)
                return json.dumps({"ok": removed, "id": rid})
            return json.dumps({"ok": False, "error": f"Unknown op {op!r}; use list|upsert|toggle|delete"})
        except Exception as exc:
            return json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False)

    ctx.register_tool(
        name="leave_intention",
        toolset="reflex",
        description=(
            "Schedule a proactive one-shot or recurring follow-up for yourself by time "
            "(due_in_minutes / due_at / repeat_every_minutes) or by incoming event (on_event / until_event)."
        ),
        schema={
            "type": "object",
            "properties": {
                "goal": {"type": "string", "description": "Clear instruction for what to check or do when woken."},
                "due_in_minutes": {"type": "number", "description": "Minutes from now until first wakeup (e.g. 15, 60)."},
                "due_at": {"type": "string", "description": "ISO-8601 timestamp or Unix seconds for wakeup."},
                "repeat_every_minutes": {"type": "number", "description": "Optional recurring cadence in minutes."},
                "max_runs": {"type": "integer", "description": "Maximum number of recurring wakeups (default 6 when repeating)."},
                "expires_in_minutes": {"type": "number", "description": "Optional expiration horizon in minutes."},
                "on_event": {"type": "object", "description": "Optional event matcher to wake on incoming event."},
                "until_event": {"type": "object", "description": "Optional stop condition that auto-completes a recurring intention."},
                "dedupe_key": {"type": "string", "description": "Optional key to update an existing pending intention instead of duplicating."},
                "context": {"type": "string", "description": "Brief extra state to carry into the future wakeup."},
                "session_key": {"type": "string", "description": "Optional target session key (defaults to current chat)."},
            },
            "required": ["goal"],
        },
        handler=handle_leave_intention,
    )

    ctx.register_tool(
        name="list_intentions",
        toolset="reflex",
        description="List your self-scheduled intentions (pending, triggered, completed, cancelled, or all).",
        schema={
            "type": "object",
            "properties": {
                "status": {
                    "type": "string",
                    "enum": ["pending", "triggered", "completed", "cancelled", "all"],
                    "default": "pending",
                }
            },
        },
        handler=handle_list_intentions,
    )

    ctx.register_tool(
        name="cancel_intention",
        toolset="reflex",
        description="Cancel a pending self-scheduled intention by its intention_id.",
        schema={
            "type": "object",
            "properties": {
                "intention_id": {"type": "string", "description": "ID returned by leave_intention / list_intentions."}
            },
            "required": ["intention_id"],
        },
        handler=handle_cancel_intention,
    )

    ctx.register_tool(
        name="reflex_rule",
        toolset="reflex",
        description=(
            "Inspect or manage 0-token local Behavior Tree reflex rules (list, upsert, toggle, delete). "
            "Supports ignore, annotate, notify, wake, coalesce, and 0-token local check actions."
        ),
        schema={
            "type": "object",
            "properties": {
                "op": {"type": "string", "enum": ["list", "upsert", "toggle", "delete"], "default": "list"},
                "id": {"type": "string"},
                "name": {"type": "string"},
                "action": {"type": "string", "enum": ["ignore", "annotate", "wake", "notify", "coalesce", "check"]},
                "enabled": {"type": "boolean"},
                "priority": {"type": "integer"},
                "when": {"type": "object"},
                "check": {"type": "object", "description": "0-token probe spec for action='check' (kind: http|file|cmd)."},
                "note": {"type": "string"},
                "cooldown_s": {"type": "integer"},
            },
            "required": ["op"],
        },
        handler=handle_reflex_rule,
    )
