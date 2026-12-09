"""Plugin JSON-RPC methods exposed to the Desktop companion via ctx.register_rpc()."""

from __future__ import annotations

from typing import Any, Callable

from .checks import run_local_check
from .coalescer import EventCoalescer
from .intentions import IntentionManager
from .limiter import AntiLoopLimiter
from .models import AuthorityPolicy, Intention, ReflexEvent, ReflexRule, new_id
from .store import ReflexStore
from .suggestions import generate_rule_suggestions
from .tree import evaluate_tree


def register_reflex_rpc(
    ctx: Any,
    store: ReflexStore,
    intentions: IntentionManager,
    limiter: AntiLoopLimiter,
    coalescer: EventCoalescer,
    trigger_intention: Callable[[Intention, str], dict[str, Any]],
    flush_coalescer: Callable[[bool], dict[str, Any]],
) -> None:
    """Serve plugin.hermes-reflex.* RPC methods over the Hermes gateway socket."""

    def rpc_status(params: dict[str, Any] | None = None, **kwargs: Any) -> dict[str, Any]:
        st = store.get_state()
        rules = store.load_rules()
        pending = intentions.list(status="pending")
        sugs = store.load_suggestions(status="pending")
        lim = limiter.stats()
        return {
            "mode": st["mode"],
            "max_wakeups_per_hour": st["max_wakeups_per_hour"],
            "wakeups_last_hour": lim["wakeups_last_hour"],
            "rules_total": len(rules),
            "rules_enabled": sum(1 for r in rules if r.enabled),
            "intentions_pending": len(pending),
            "suggestions_pending": len(sugs),
            "buffered_events": coalescer.count(),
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
                "check": p.get("check") if isinstance(p.get("check"), dict) else None,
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

    def rpc_tree_simulate(params: dict[str, Any] | None = None, **kwargs: Any) -> dict[str, Any]:
        p = params or {}
        ev = ReflexEvent(
            source=str(p.get("source") or "gateway"),
            event_type=str(p.get("event_type") or "message"),
            text=str(p.get("text") or ""),
            payload=dict(p["payload"]) if isinstance(p.get("payload"), dict) else {},
            sender=str(p.get("sender") or ""),
            mentioned=bool(p.get("mentioned", False)),
            is_self=bool(p.get("is_self", False)),
        )
        dec = evaluate_tree(store.load_rules(), ev)
        matched_ints = [i.to_dict() for i in intentions.match_event(ev)]
        return {
            "matched": dec.matched,
            "action": dec.action,
            "rule_id": dec.rule_id,
            "rule_name": dec.rule_name,
            "reason": dec.reason,
            "note": dec.note,
            "matched_intentions": matched_ints,
        }

    def rpc_intentions_list(params: dict[str, Any] | None = None, **kwargs: Any) -> dict[str, Any]:
        p = params or {}
        status = str(p.get("status") or "all")
        return {"intentions": [i.to_dict() for i in intentions.list(status=status)]}

    def rpc_intentions_create(params: dict[str, Any] | None = None, **kwargs: Any) -> dict[str, Any]:
        p = params or {}
        item = intentions.leave(
            str(p.get("goal") or ""),
            due_in_minutes=float(p["due_in_minutes"]) if p.get("due_in_minutes") is not None else None,
            repeat_every_minutes=float(p["repeat_every_minutes"]) if p.get("repeat_every_minutes") is not None else None,
            max_runs=int(p["max_runs"]) if p.get("max_runs") is not None else (6 if p.get("repeat_every_minutes") else 1),
            on_event=p.get("on_event") if isinstance(p.get("on_event"), dict) else None,
            until_event=p.get("until_event") if isinstance(p.get("until_event"), dict) else None,
            session_key=str(p.get("session_key") or store.get_last_session_key()),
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

    def rpc_authority_get(params: dict[str, Any] | None = None, **kwargs: Any) -> dict[str, Any]:
        return {"policy": store.load_authority_policy().to_dict()}

    def rpc_authority_set(params: dict[str, Any] | None = None, **kwargs: Any) -> dict[str, Any]:
        p = params or {}
        raw = p.get("policy") if isinstance(p.get("policy"), dict) else p
        saved = store.save_authority_policy(AuthorityPolicy.from_dict(raw))
        store.append_audit("observe", "Updated per-bot authority policy")
        return {"ok": True, "policy": saved.to_dict()}

    def rpc_suggestions_list(params: dict[str, Any] | None = None, **kwargs: Any) -> dict[str, Any]:
        p = params or {}
        status = str(p.get("status") or "pending")
        return {"suggestions": [s.to_dict() for s in store.load_suggestions(status=status)]}

    def rpc_suggestions_generate(params: dict[str, Any] | None = None, **kwargs: Any) -> dict[str, Any]:
        created = generate_rule_suggestions(store)
        return {"ok": True, "created": len(created), "suggestions": [s.to_dict() for s in store.load_suggestions(status="pending")]}

    def rpc_suggestions_approve(params: dict[str, Any] | None = None, **kwargs: Any) -> dict[str, Any]:
        p = params or {}
        sid = str(p.get("id") or "").strip()
        items = store.load_suggestions(status="all")
        for s in items:
            if s.id == sid and s.status == "pending":
                s.status = "approved"
                rule = ReflexRule.from_dict(s.rule)
                store.upsert_rule(rule)
                store.save_suggestions(items)
                store.append_audit("observe", f"Approved suggested rule: {rule.name}", rule_id=rule.id)
                return {"ok": True, "rule": rule.to_dict()}
        return {"ok": False, "error": f"Pending suggestion {sid!r} not found"}

    def rpc_suggestions_dismiss(params: dict[str, Any] | None = None, **kwargs: Any) -> dict[str, Any]:
        p = params or {}
        sid = str(p.get("id") or "").strip()
        items = store.load_suggestions(status="all")
        for s in items:
            if s.id == sid and s.status == "pending":
                s.status = "dismissed"
                store.save_suggestions(items)
                return {"ok": True, "id": sid}
        return {"ok": False, "error": f"Pending suggestion {sid!r} not found"}

    def rpc_coalesce_flush(params: dict[str, Any] | None = None, **kwargs: Any) -> dict[str, Any]:
        return flush_coalescer(True)

    def rpc_checks_run(params: dict[str, Any] | None = None, **kwargs: Any) -> dict[str, Any]:
        p = params or {}
        rid = str(p.get("id") or "").strip()
        for r in store.load_rules():
            if r.id == rid and r.check:
                res = run_local_check(r.id, r.check, store)
                return {
                    "ok": res.ok,
                    "changed": res.changed,
                    "should_wake": res.should_wake,
                    "summary": res.summary,
                    "detail": res.detail,
                }
        return {"ok": False, "error": f"Check rule {rid!r} not found"}

    def rpc_audit_list(params: dict[str, Any] | None = None, **kwargs: Any) -> dict[str, Any]:
        p = params or {}
        limit = int(p.get("limit", 60))
        kind = str(p.get("kind") or "all")
        return {"entries": [e.to_dict() for e in store.load_audit(limit=limit, kind=kind)]}

    ctx.register_rpc("status", rpc_status)
    ctx.register_rpc("mode.set", rpc_mode_set)
    ctx.register_rpc("tree.get", rpc_tree_get)
    ctx.register_rpc("tree.upsert", rpc_tree_upsert)
    ctx.register_rpc("tree.toggle", rpc_tree_toggle)
    ctx.register_rpc("tree.delete", rpc_tree_delete)
    ctx.register_rpc("tree.simulate", rpc_tree_simulate)
    ctx.register_rpc("intentions.list", rpc_intentions_list)
    ctx.register_rpc("intentions.create", rpc_intentions_create)
    ctx.register_rpc("intentions.cancel", rpc_intentions_cancel)
    ctx.register_rpc("intentions.trigger", rpc_intentions_trigger)
    ctx.register_rpc("authority.get", rpc_authority_get)
    ctx.register_rpc("authority.set", rpc_authority_set)
    ctx.register_rpc("suggestions.list", rpc_suggestions_list)
    ctx.register_rpc("suggestions.generate", rpc_suggestions_generate)
    ctx.register_rpc("suggestions.approve", rpc_suggestions_approve)
    ctx.register_rpc("suggestions.dismiss", rpc_suggestions_dismiss)
    ctx.register_rpc("coalesce.flush", rpc_coalesce_flush)
    ctx.register_rpc("checks.run", rpc_checks_run)
    ctx.register_rpc("audit.list", rpc_audit_list)
