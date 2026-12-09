"""Plugin JSON-RPC methods exposed to the Desktop companion via ctx.register_rpc()."""

from __future__ import annotations

from typing import Any, Callable

from .intentions import IntentionManager
from .limiter import AntiLoopLimiter
from .models import Intention, ReflexRule, new_id
from .store import ReflexStore


def register_reflex_rpc(
    ctx: Any,
    store: ReflexStore,
    intentions: IntentionManager,
    limiter: AntiLoopLimiter,
    trigger_intention: Callable[[Intention, str], dict[str, Any]],
) -> None:
    """Serve plugin.hermes-reflex.* RPC methods over the Hermes gateway socket."""

    def rpc_status(params: dict[str, Any] | None = None, **kwargs: Any) -> dict[str, Any]:
        st = store.get_state()
        rules = store.load_rules()
        pending = intentions.list(status="pending")
        lim = limiter.stats()
        return {
            "mode": st["mode"],
            "max_wakeups_per_hour": st["max_wakeups_per_hour"],
            "wakeups_last_hour": lim["wakeups_last_hour"],
            "rules_total": len(rules),
            "rules_enabled": sum(1 for r in rules if r.enabled),
            "intentions_pending": len(pending),
        }

    def rpc_mode_set(params: dict[str, Any] | None = None, **kwargs: Any) -> dict[str, Any]:
        p = params or {}
        mode = store.set_mode(str(p.get("mode") or "observe"))
        if "max_wakeups_per_hour" in p and p["max_wakeups_per_hour"] is not None:
            val = store.set_max_wakeups_per_hour(int(p["max_wakeups_per_hour"]))
            limiter.set_max_wakeups_per_hour(val)
        store.append_audit("observe", f"Mode set to {mode}")
        return {"ok": True, "mode": mode, **rpc_status()}

    def rpc_tree_get(params: dict[str, Any] | None = None, **kwargs: Any) -> dict[str, Any]:
        return {"rules": [r.to_dict() for r in store.load_rules()]}

    def rpc_tree_upsert(params: dict[str, Any] | None = None, **kwargs: Any) -> dict[str, Any]:
        p = params or {}
        rule = ReflexRule.from_dict(
            {
                "id": p.get("id") or new_id("rule"),
                "name": p.get("name") or "New rule",
                "action": p.get("action") or "wake",
                "enabled": p.get("enabled", True),
                "priority": p.get("priority", 100),
                "when": p.get("when") if isinstance(p.get("when"), dict) else {},
                "note": p.get("note") or "",
                "cooldown_s": p.get("cooldown_s", 60),
            }
        )
        saved = store.upsert_rule(rule)
        store.append_audit("observe", f"Saved reflex rule: {saved.name}", rule_id=saved.id)
        return {"ok": True, "rule": saved.to_dict()}

    def rpc_tree_toggle(params: dict[str, Any] | None = None, **kwargs: Any) -> dict[str, Any]:
        p = params or {}
        rid = str(p.get("id") or "").strip()
        updated = store.toggle_rule(rid, bool(p.get("enabled", True)))
        if updated is None:
            return {"ok": False, "error": f"Rule {rid!r} not found"}
        return {"ok": True, "rule": updated.to_dict()}

    def rpc_tree_delete(params: dict[str, Any] | None = None, **kwargs: Any) -> dict[str, Any]:
        p = params or {}
        rid = str(p.get("id") or "").strip()
        removed = store.delete_rule(rid)
        return {"ok": removed, "id": rid}

    def rpc_intentions_list(params: dict[str, Any] | None = None, **kwargs: Any) -> dict[str, Any]:
        p = params or {}
        status = str(p.get("status") or "all")
        return {"intentions": [i.to_dict() for i in intentions.list(status=status)]}

    def rpc_intentions_create(params: dict[str, Any] | None = None, **kwargs: Any) -> dict[str, Any]:
        p = params or {}
        item = intentions.leave(
            str(p.get("goal") or ""),
            due_in_minutes=float(p["due_in_minutes"]) if p.get("due_in_minutes") is not None else None,
            on_event=p.get("on_event") if isinstance(p.get("on_event"), dict) else None,
            session_key=str(p.get("session_key") or ""),
            dedupe_key=str(p.get("dedupe_key") or ""),
            context=str(p.get("context") or ""),
        )
        store.append_audit("intention", f"Created intention: {item.goal[:120]}")
        return {"ok": True, "intention": item.to_dict()}

    def rpc_intentions_cancel(params: dict[str, Any] | None = None, **kwargs: Any) -> dict[str, Any]:
        p = params or {}
        iid = str(p.get("id") or p.get("intention_id") or "").strip()
        ok = intentions.cancel(iid)
        if ok:
            store.append_audit("intention", f"Cancelled intention {iid}")
        return {"ok": ok, "id": iid}

    def rpc_intentions_trigger(params: dict[str, Any] | None = None, **kwargs: Any) -> dict[str, Any]:
        p = params or {}
        iid = str(p.get("id") or p.get("intention_id") or "").strip()
        item = intentions.get(iid)
        if item is None:
            return {"ok": False, "error": f"Intention {iid!r} not found"}
        return trigger_intention(item, "manual")

    def rpc_audit_list(params: dict[str, Any] | None = None, **kwargs: Any) -> dict[str, Any]:
        p = params or {}
        limit = int(p.get("limit", 60))
        return {"entries": [e.to_dict() for e in store.load_audit(limit=limit)]}

    ctx.register_rpc("status", rpc_status)
    ctx.register_rpc("mode.set", rpc_mode_set)
    ctx.register_rpc("tree.get", rpc_tree_get)
    ctx.register_rpc("tree.upsert", rpc_tree_upsert)
    ctx.register_rpc("tree.toggle", rpc_tree_toggle)
    ctx.register_rpc("tree.delete", rpc_tree_delete)
    ctx.register_rpc("intentions.list", rpc_intentions_list)
    ctx.register_rpc("intentions.create", rpc_intentions_create)
    ctx.register_rpc("intentions.cancel", rpc_intentions_cancel)
    ctx.register_rpc("intentions.trigger", rpc_intentions_trigger)
    ctx.register_rpc("audit.list", rpc_audit_list)
