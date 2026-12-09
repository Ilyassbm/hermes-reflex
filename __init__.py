"""hermes-reflex — Hermes plugin entrypoint (register(ctx)).

Brings three core autonomy primitives from The Harness natively to Hermes:
  1. 0-token local Behavior Tree (reactions.json) evaluated before waking the LLM.
  2. Self-scheduled intentions (intentions.json) with time & event wakeups.
  3. Deterministic anti-loop protection & hard pre_tool_call authority boundaries
     (zero dollar-budget configuration).
"""

from __future__ import annotations

import atexit
import logging
from pathlib import Path
from typing import Any

from .reflex import (
    AntiLoopLimiter,
    AuthorityGuard,
    Intention,
    IntentionManager,
    IntentionScheduler,
    ReflexEvent,
    ReflexStore,
    TurnTracker,
    evaluate_tree,
)
from .reflex.rpc import register_reflex_rpc
from .reflex.tools import register_reflex_tools

logger = logging.getLogger("hermes_reflex")


def _resolve_data_dir(ctx: Any) -> Path:
    state = getattr(ctx, "state", None)
    data_dir = getattr(state, "data_dir", None)
    if data_dir:
        return Path(data_dir)
    manager = getattr(ctx, "_manager", None)
    home = getattr(manager, "home_path", None) or Path.home() / ".hermes"
    return Path(home) / "plugin-data" / "hermes-reflex"


def _current_session_key() -> str:
    try:
        from gateway.session_context import bound_session_key  # type: ignore

        return str(bound_session_key() or "")
    except Exception:
        return ""


def _extract_event_from_dispatch(kwargs: dict[str, Any]) -> ReflexEvent:
    event = kwargs.get("event")
    source = str(getattr(event, "platform", None) or getattr(event, "source", None) or "gateway")
    text = str(getattr(event, "text", None) or "")
    sender = str(getattr(event, "sender_id", None) or getattr(event, "user_id", None) or getattr(event, "sender", None) or "")
    session_key = str(getattr(event, "session_key", None) or kwargs.get("session_key") or "")
    is_self = bool(getattr(event, "is_self", False) or getattr(event, "from_self", False))
    mentioned = bool(getattr(event, "mentioned", False) or getattr(event, "is_mention", False))
    payload = getattr(event, "metadata", None)
    return ReflexEvent(
        source=source,
        event_type="message",
        text=text,
        payload=dict(payload) if isinstance(payload, dict) else {},
        session_key=session_key,
        sender=sender,
        is_self=is_self,
        mentioned=mentioned,
    )


def register(ctx: Any) -> None:
    """Register hermes-reflex hooks, tools, RPC endpoints, prompt section, and daemon."""
    data_dir = _resolve_data_dir(ctx)
    store = ReflexStore(data_dir, default_mode="observe")
    st = store.get_state()

    intentions = IntentionManager(store)
    limiter = AntiLoopLimiter(max_wakeups_per_hour=st["max_wakeups_per_hour"])
    tracker = TurnTracker()
    guard = AuthorityGuard(tracker)

    def _dispatch_proactive_wake(
        prompt: str,
        *,
        session_key: str = "",
        origin: dict[str, Any] | None = None,
        dedupe_key: str = "",
        reason: str = "proactive",
        force_on: bool = False,
    ) -> dict[str, Any]:
        mode = store.get_mode()
        if not force_on and mode == "off":
            store.append_audit("observe", f"Skipped wakeup (mode=off): {reason}", detail=prompt[:240], session_key=session_key)
            return {"ok": False, "status": "off", "reason": "Proactive mode is off"}

        if not force_on and mode == "observe":
            store.append_audit("observe", f"[Observe] Would wake ({reason})", detail=prompt[:300], session_key=session_key)
            return {"ok": True, "status": "observed", "reason": "Observed only (mode=observe)"}

        allowed, lim_reason = limiter.allow_wakeup(dedupe_key or reason)
        if not allowed:
            store.append_audit("cooldown", f"Suppressed wakeup: {lim_reason}", detail=prompt[:240], session_key=session_key)
            return {"ok": False, "status": "cooldown", "reason": lim_reason}

        target_key = session_key or _current_session_key()
        if target_key:
            tracker.mark(target_key, "proactive")

        inject_fn = getattr(ctx, "inject_message", None)
        if not callable(inject_fn):
            store.append_audit("observe", f"inject_message unavailable ({reason})", detail=prompt[:240], session_key=target_key)
            return {"ok": False, "status": "unavailable", "reason": "Host does not expose ctx.inject_message"}

        ok = bool(
            inject_fn(
                prompt,
                role="user",
                session_key=target_key or None,
                origin=origin if not target_key else None,
            )
        )
        store.append_audit(
            "wake" if ok else "observe",
            f"Proactive wake ({reason})" if ok else f"Proactive wake refused by gateway ({reason})",
            detail=prompt[:300],
            session_key=target_key,
        )
        return {"ok": ok, "status": "woken" if ok else "refused"}

    def _trigger_intention(item: Intention, trigger_reason: str = "due") -> dict[str, Any]:
        force = trigger_reason == "manual"
        mode = store.get_mode()
        if not force and mode == "off":
            return {"ok": False, "status": "off"}

        prompt_lines = [
            f"[hermes-reflex proactive intention · {item.id}]",
            f"Goal: {item.goal}",
        ]
        if item.context:
            prompt_lines.append(f"Context: {item.context}")
        prompt_lines.append(
            "Authority: proactive (read/analyze/draft freely; external sends, pushes, or destructive actions require owner approval)."
        )
        prompt = "\n".join(prompt_lines)

        res = _dispatch_proactive_wake(
            prompt,
            session_key=item.session_key,
            origin=item.origin,
            dedupe_key=item.dedupe_key or item.id,
            reason=f"intention:{trigger_reason}",
            force_on=force,
        )
        if res.get("status") in {"woken", "observed"}:
            intentions.mark_triggered(item.id, reason=f"{trigger_reason}:{res.get('status')}")
        return res

    def _evaluate_and_react(event: ReflexEvent) -> dict[str, Any] | None:
        # 1. Check event-driven intentions first
        for item in intentions.match_event(event):
            _trigger_intention(item, trigger_reason=f"event:{event.source}:{event.event_type}")

        # 2. Evaluate local 0-token Behavior Tree
        rules = store.load_rules()
        decision = evaluate_tree(rules, event)
        if not decision.matched:
            return None

        if decision.action == "cooldown":
            store.append_audit("cooldown", decision.reason, rule_id=decision.rule_id, session_key=event.session_key)
            return None

        mode = store.get_mode()
        if mode == "on":
            store.record_rule_hit(decision.rule_id)

        if decision.action == "ignore":
            if mode == "observe":
                store.append_audit(
                    "observe",
                    f"[Observe] Would skip 0-token ({decision.rule_name})",
                    detail=event.text[:240],
                    rule_id=decision.rule_id,
                    session_key=event.session_key,
                )
                return None
            if mode == "on":
                store.append_audit(
                    "skip",
                    f"0-token skip: {decision.rule_name}",
                    detail=event.text[:240],
                    rule_id=decision.rule_id,
                    session_key=event.session_key,
                )
                return {"action": "skip", "reason": decision.note or decision.rule_name}
            return None

        if decision.action == "annotate":
            note = decision.note or decision.rule_name
            store.append_audit("observe", f"Annotated via {decision.rule_name}", rule_id=decision.rule_id, session_key=event.session_key)
            if mode == "on" and event.event_type == "message" and event.text:
                return {"action": "rewrite", "text": f"[reflex: {note}]\n{event.text}"}
            return None

        if decision.action == "notify":
            store.append_audit(
                "notify",
                f"Reflex alert: {decision.rule_name}",
                detail=(decision.note or event.text)[:300],
                rule_id=decision.rule_id,
                session_key=event.session_key,
            )
            emit = getattr(ctx, "emit_to_session", None)
            if callable(emit) and event.session_key:
                try:
                    emit(event.session_key, "alert", {"rule": decision.rule_name, "note": decision.note, "text": event.text[:240]})
                except Exception:
                    pass
            return None

        if decision.action == "wake" and event.event_type != "message":
            prompt = (
                f"[hermes-reflex event wake · {decision.rule_name}]\n"
                f"Source: {event.source} ({event.event_type})\n"
                f"Details: {event.text or str(event.payload)[:400]}"
            )
            _dispatch_proactive_wake(
                prompt,
                session_key=event.session_key,
                dedupe_key=f"rule:{decision.rule_id}",
                reason=f"rule:{decision.rule_name}",
            )
            return None

        return None

    # ── Lifecycle Hooks ─────────────────────────────────────────────────────
    def on_pre_gateway_dispatch(**kwargs: Any) -> dict[str, Any] | None:
        ev = _extract_event_from_dispatch(kwargs)
        # Direct owner messages reset proactive authority back to owner
        if ev.session_key and not ev.is_self:
            tracker.clear(ev.session_key)
        return _evaluate_and_react(ev)

    def on_gateway_platform_event(**kwargs: Any) -> None:
        ev = ReflexEvent(
            source=str(kwargs.get("platform") or "platform"),
            event_type=str(kwargs.get("event_type") or "platform_event"),
            text=str(kwargs.get("text") or ""),
            payload=dict(kwargs.get("payload") or {}) if isinstance(kwargs.get("payload"), dict) else {},
            session_key=str(kwargs.get("session_key") or ""),
        )
        _evaluate_and_react(ev)

    def on_post_tool_call(**kwargs: Any) -> None:
        err = kwargs.get("error")
        result = kwargs.get("result")
        failed = bool(err) or (isinstance(result, dict) and result.get("ok") is False and result.get("error"))
        if not failed:
            return
        tool_name = str(kwargs.get("tool_name") or kwargs.get("name") or "tool")
        msg = str(err or (result.get("error") if isinstance(result, dict) else ""))
        ev = ReflexEvent(
            source="tool",
            event_type="tool_error",
            text=f"{tool_name}: {msg[:300]}",
            payload={"tool": tool_name, "error": msg[:300]},
            session_key=str(kwargs.get("session_key") or _current_session_key()),
        )
        _evaluate_and_react(ev)

    def on_pre_tool_call(**kwargs: Any) -> dict[str, str] | None:
        tool_name = str(kwargs.get("tool_name") or kwargs.get("name") or "")
        args = kwargs.get("args") or kwargs.get("arguments") or {}
        skey = str(kwargs.get("session_key") or _current_session_key())
        verdict = guard.check_tool_call(tool_name, args if isinstance(args, dict) else {}, session_key=skey)
        if verdict is not None:
            store.append_audit(
                "blocked",
                f"Authority guard blocked {tool_name}",
                detail=verdict.get("message", ""),
                session_key=skey,
            )
        return verdict

    def on_session_end(**kwargs: Any) -> None:
        skey = str(kwargs.get("session_key") or kwargs.get("session_id") or "")
        if skey:
            tracker.clear(skey)

    ctx.register_hook("pre_gateway_dispatch", on_pre_gateway_dispatch)
    ctx.register_hook("gateway_platform_event", on_gateway_platform_event)
    ctx.register_hook("post_tool_call", on_post_tool_call)
    ctx.register_hook("pre_tool_call", on_pre_tool_call)
    ctx.register_hook("on_session_end", on_session_end)

    # ── System Prompt Section (compact active-intentions context) ───────────
    def render_prompt_section(_session_info: Any) -> str:
        mode = store.get_mode()
        if mode == "off":
            return ""
        summary = intentions.render_prompt_summary()
        header = f"Reflex autonomy mode: {mode}. Use leave_intention to schedule follow-ups instead of asking the user to remind you."
        return f"{header}\n{summary}" if summary else header

    if hasattr(ctx, "register_system_prompt_section"):
        ctx.register_system_prompt_section(
            "hermes-reflex",
            render_prompt_section,
            position="after_memory",
            max_chars=1200,
        )

    # ── LLM Tools & Desktop RPC ─────────────────────────────────────────────
    register_reflex_tools(ctx, store, intentions, _current_session_key)
    if hasattr(ctx, "register_rpc"):
        register_reflex_rpc(ctx, store, intentions, limiter, _trigger_intention)

    # ── Idle Housekeeping Task + Lightweight Intention Scheduler ────────────
    if hasattr(ctx, "register_idle_task"):
        ctx.register_idle_task(
            "prune",
            lambda _run: f"Pruned: {store.prune()}",
            interval_hours=6.0,
            min_idle_hours=0.25,
        )

    scheduler = IntentionScheduler(intentions, lambda item: _trigger_intention(item, "due"), poll_interval_s=15.0)
    scheduler.start()
    atexit.register(scheduler.stop)
