"""hermes-reflex — Hermes plugin entrypoint (register(ctx)).

Autonomy primitives natively integrated into Hermes v1.0.0:
  1. 0-token local Behavior Tree (reactions.json) with ignore/annotate/notify/wake/coalesce/check.
  2. Self-scheduled intentions (one-shot & recurring, time & event, until_event stop condition).
  3. Deterministic anti-loop protection & per-bot configurable pre_tool_call authority boundaries.
  4. Audit-driven rule suggestions (never auto-enabled) + multi-bot JSON-RPC for Desktop UI.
"""

from __future__ import annotations

import atexit
import json
import logging
from pathlib import Path
from typing import Any

from .reflex import (
    AntiLoopLimiter,
    AuthorityGuard,
    EventCoalescer,
    Intention,
    IntentionManager,
    IntentionScheduler,
    ReflexEvent,
    ReflexStore,
    TurnTracker,
    evaluate_tree,
    generate_rule_suggestions,
    run_local_check,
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


def _detect_tool_error(kwargs: dict[str, Any]) -> str:
    """Detect tool failures across all Hermes post_tool_call payload shapes."""
    err = kwargs.get("error")
    if err:
        return str(err)[:300]
    status = str(kwargs.get("status") or "").strip().lower()
    result = kwargs.get("result")
    if status in {"error", "failed", "timeout"}:
        return str(result or status)[:300]
    if isinstance(result, dict):
        if (result.get("ok") is False or str(result.get("status") or "").lower() in {"error", "failed"}) and result.get("error"):
            return str(result.get("error"))[:300]
        if result.get("error") and not result.get("ok", True):
            return str(result.get("error"))[:300]
    if isinstance(result, str):
        stripped = result.strip()
        if stripped.startswith(("Error:", "ERROR:", "Traceback (most recent call last):")):
            return stripped[:300]
        if stripped.startswith("{") and '"error"' in stripped[:160]:
            try:
                parsed = json.loads(stripped)
                if isinstance(parsed, dict) and parsed.get("error") and (
                    parsed.get("ok") is False or str(parsed.get("status") or "").lower() in {"error", "failed"}
                ):
                    return str(parsed["error"])[:300]
            except Exception:
                pass
    return ""


def register(ctx: Any) -> None:
    """Register hermes-reflex hooks, tools, RPC endpoints, prompt section, and daemon."""
    data_dir = _resolve_data_dir(ctx)
    store = ReflexStore(data_dir, default_mode="observe")
    st = store.get_state()

    intentions = IntentionManager(store)
    limiter = AntiLoopLimiter(max_wakeups_per_hour=st["max_wakeups_per_hour"])
    coalescer = EventCoalescer(store)
    tracker = TurnTracker()
    guard = AuthorityGuard(tracker, store=store)

    def _resolve_target_session(explicit: str = "") -> str:
        return str(explicit or "").strip() or _current_session_key() or store.get_last_session_key()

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

        target_key = _resolve_target_session(session_key)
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

        run_info = f" (run {item.run_count + 1}/{item.max_runs})" if item.repeat_every_minutes else ""
        prompt_lines = [
            f"[hermes-reflex proactive intention · {item.id}{run_info}]",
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

    def _flush_coalescer(force: bool = False) -> dict[str, Any]:
        batch = coalescer.flush_if_ready(force=force)
        if not batch:
            return {"ok": True, "flushed": 0}
        res = _dispatch_proactive_wake(
            batch["prompt"],
            session_key=batch["session_key"],
            dedupe_key="coalesce:digest",
            reason=f"coalesce:{batch['count']}",
            force_on=force,
        )
        return {"ok": bool(res.get("ok")), "flushed": batch["count"], "status": res.get("status")}

    def _evaluate_and_react(event: ReflexEvent) -> dict[str, Any] | None:
        if event.session_key and not event.is_self:
            store.set_last_session_key(event.session_key)

        # 0. Check until_event stop conditions on pending recurring intentions
        for done in intentions.check_until_event(event):
            store.append_audit(
                "intention",
                f"Auto-completed intention via until_event: {done.goal[:100]}",
                session_key=done.session_key,
            )

        # 1. Check event-driven intentions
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

        if decision.action == "coalesce":
            cnt = coalescer.push(event, rule_name=decision.rule_name)
            store.append_audit(
                "coalesce",
                f"Buffered event ({cnt}/{coalescer.max_events}): {decision.rule_name}",
                detail=event.text[:220],
                rule_id=decision.rule_id,
                session_key=event.session_key,
            )
            if cnt >= coalescer.max_events:
                _flush_coalescer(False)
            if mode == "on" and event.event_type == "message":
                return {"action": "skip", "reason": f"coalesced by {decision.rule_name}"}
            return None

        if decision.action == "check" and decision.check:
            chk = run_local_check(decision.rule_id, decision.check, store)
            store.append_audit(
                "check",
                f"0-token check ({'wake' if chk.should_wake else 'quiet'}): {chk.summary}",
                detail=chk.detail[:260],
                rule_id=decision.rule_id,
                session_key=event.session_key,
            )
            if chk.should_wake:
                _dispatch_proactive_wake(
                    f"[hermes-reflex 0-token check triggered · {decision.rule_name}]\n{chk.summary}\n{chk.detail}",
                    session_key=event.session_key,
                    dedupe_key=f"check:{decision.rule_id}:{chk.fingerprint}",
                    reason=f"check:{decision.rule_name}",
                )
            return None

        if decision.action == "annotate":
            note = decision.note or decision.rule_name
            store.append_audit("observe", f"Annotated via {decision.rule_name}", rule_id=decision.rule_id, session_key=event.session_key)
            if mode == "on" and event.event_type == "message" and event.text:
                return {"action": "rewrite", "text": f"[reflex: {note}]\n{event.text}"}
            return None

        if decision.action == "notify":
            detail_text = event.text or decision.note
            if decision.note and event.text:
                detail_text = f"{event.text} ({decision.note})"
            store.append_audit(
                "notify",
                f"Reflex alert: {decision.rule_name}",
                detail=detail_text[:300],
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

    def on_pre_approval_request(**kwargs: Any) -> None:
        cmd = str(kwargs.get("command") or "")
        desc = str(kwargs.get("description") or "Action awaiting approval")
        ev = ReflexEvent(
            source="approval",
            event_type="approval",
            text=f"{desc}: {cmd}".strip(": "),
            payload={
                "command": cmd,
                "description": desc,
                "pattern_key": str(kwargs.get("pattern_key") or ""),
            },
            session_key=str(kwargs.get("session_key") or _current_session_key()),
        )
        _evaluate_and_react(ev)

    def on_room_member_activity(**kwargs: Any) -> None:
        kind = str(kwargs.get("kind") or "room_activity")
        payload = kwargs.get("payload") if isinstance(kwargs.get("payload"), dict) else {}
        text = str(payload.get("summary") or payload.get("text") or kind)
        ev = ReflexEvent(
            source="room",
            event_type="room_activity",
            text=text[:300],
            payload={"kind": kind, **payload},
            session_key=str(kwargs.get("session_key") or ""),
            sender=str(kwargs.get("member_id") or kwargs.get("profile_name") or ""),
        )
        _evaluate_and_react(ev)

    def on_post_tool_call(**kwargs: Any) -> None:
        err_msg = _detect_tool_error(kwargs)
        if not err_msg:
            return
        tool_name = str(kwargs.get("tool_name") or kwargs.get("name") or "tool")
        ev = ReflexEvent(
            source="tool",
            event_type="tool_error",
            text=f"{tool_name}: {err_msg}",
            payload={"tool": tool_name, "error": err_msg},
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
            emit = getattr(ctx, "emit_to_session", None)
            if callable(emit) and skey:
                try:
                    emit(skey, "authority_blocked", {"tool": tool_name, "message": verdict.get("message", "")})
                except Exception:
                    pass
        return verdict

    def on_session_open(**kwargs: Any) -> None:
        skey = str(kwargs.get("session_key") or kwargs.get("session_id") or "")
        if skey:
            store.set_last_session_key(skey)

    def on_session_end(**kwargs: Any) -> None:
        skey = str(kwargs.get("session_key") or kwargs.get("session_id") or "")
        if skey:
            tracker.clear(skey)

    ctx.register_hook("pre_gateway_dispatch", on_pre_gateway_dispatch)
    ctx.register_hook("gateway_platform_event", on_gateway_platform_event)
    ctx.register_hook("pre_approval_request", on_pre_approval_request)
    ctx.register_hook("on_room_member_activity", on_room_member_activity)
    ctx.register_hook("post_tool_call", on_post_tool_call)
    ctx.register_hook("pre_tool_call", on_pre_tool_call)
    ctx.register_hook("on_session_open", on_session_open)
    ctx.register_hook("on_session_end", on_session_end)

    # ── System Prompt Section (compact active-intentions context) ───────────
    def render_prompt_section(_session_info: Any) -> str:
        mode = store.get_mode()
        if mode == "off":
            return ""
        summary = intentions.render_prompt_summary()
        header = (
            f"Reflex autonomy mode: {mode}. Use leave_intention for one-shot or recurring follow-ups "
            "(supports repeat_every_minutes, on_event, until_event)."
        )
        return f"{header}\n{summary}" if summary else header

    if hasattr(ctx, "register_system_prompt_section"):
        ctx.register_system_prompt_section(
            "hermes-reflex",
            render_prompt_section,
            position="after_memory",
            max_chars=1200,
        )

    # ── LLM Tools & Desktop RPC ─────────────────────────────────────────────
    register_reflex_tools(ctx, store, intentions, _resolve_target_session)
    if hasattr(ctx, "register_rpc"):
        register_reflex_rpc(ctx, store, intentions, limiter, coalescer, _trigger_intention, _flush_coalescer)

    # ── Idle Housekeeping + Pattern Suggestions ─────────────────────────────
    if hasattr(ctx, "register_idle_task"):
        def _idle_housekeeping(_run: Any) -> str:
            pruned = store.prune()
            sugs = generate_rule_suggestions(store)
            return f"Pruned={pruned}, new_suggestions={len(sugs)}"

        ctx.register_idle_task(
            "prune",
            _idle_housekeeping,
            interval_hours=6.0,
            min_idle_hours=0.25,
        )

    scheduler = IntentionScheduler(
        intentions,
        lambda item: _trigger_intention(item, "due"),
        on_tick=lambda: _flush_coalescer(False),
        poll_interval_s=15.0,
    )
    scheduler.start()
    atexit.register(scheduler.stop)
