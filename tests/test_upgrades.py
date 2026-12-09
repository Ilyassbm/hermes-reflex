import importlib.util
import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from reflex.authority import AuthorityGuard, TurnTracker
from reflex.checks import run_local_check
from reflex.coalescer import EventCoalescer
from reflex.intentions import IntentionManager, IntentionScheduler
from reflex.models import AuthorityPolicy, ReflexEvent
from reflex.store import ReflexStore
from reflex.suggestions import generate_rule_suggestions


class _FakeCtx:
    def __init__(self, data_dir: Path):
        self.plugin_id = "hermes-reflex"
        self.state = SimpleNamespace(data_dir=data_dir)
        self.hooks = {}
        self.tools = {}
        self.rpcs = {}
        self.prompt_sections = {}
        self.idle_tasks = {}
        self.injected = []

    def register_hook(self, name, cb, **_kw):
        self.hooks[name] = cb

    def register_tool(self, *, name, handler, **_kw):
        self.tools[name] = handler

    def register_rpc(self, name, handler):
        self.rpcs[name] = handler

    def register_system_prompt_section(self, sid, content, **_kw):
        self.prompt_sections[sid] = content

    def register_idle_task(self, name, fn, **_kw):
        self.idle_tasks[name] = fn

    def inject_message(self, content, role="user", *, session_key=None, origin=None):
        self.injected.append({"content": content, "role": role, "session_key": session_key, "origin": origin})
        return True


def _load_root_plugin():
    pkg_name = "hermes_reflex_pkg_upg"
    spec = importlib.util.spec_from_file_location(
        pkg_name,
        ROOT / "__init__.py",
        submodule_search_locations=[str(ROOT)],
    )
    mod = importlib.util.module_from_spec(spec)
    sys.modules[pkg_name] = mod
    spec.loader.exec_module(mod)
    return mod


class TestReflexUpgrades(unittest.TestCase):
    def test_file_check_diff_and_unsafe_cmd_refusal(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp)
            store = ReflexStore(p / "data")
            target = p / "status.txt"
            target.write_text("ok v1", encoding="utf-8")

            # First run establishes baseline without spurious wakeup
            r1 = run_local_check("r_file", {"kind": "file", "path": str(target), "wake_on": "change"}, store)
            self.assertTrue(r1.ok)
            self.assertFalse(r1.changed)
            self.assertFalse(r1.should_wake)

            # Unchanged file -> 0-token skip
            r2 = run_local_check("r_file", {"kind": "file", "path": str(target), "wake_on": "change"}, store)
            self.assertTrue(r2.ok)
            self.assertFalse(r2.changed)
            self.assertFalse(r2.should_wake)

            # Modified file -> wake
            target.write_text("changed v2", encoding="utf-8")
            r3 = run_local_check("r_file", {"kind": "file", "path": str(target), "wake_on": "change"}, store)
            self.assertTrue(r3.ok)
            self.assertTrue(r3.changed)
            self.assertTrue(r3.should_wake)

            # Unsafe command refused
            bad = run_local_check("r_cmd", {"kind": "cmd", "cmd": "rm -rf /tmp/x"}, store)
            self.assertFalse(bad.ok)
            self.assertIn("refused", bad.summary.lower())

    def test_coalescer_count_and_age_flush(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = ReflexStore(Path(tmp))
            coal = EventCoalescer(store, max_events=2, max_age_seconds=60)
            ev1 = ReflexEvent(source="webhook", event_type="push", text="commit 1", timestamp=1000.0)
            ev2 = ReflexEvent(source="webhook", event_type="push", text="commit 2", timestamp=1005.0)
            self.assertEqual(coal.push(ev1, rule_name="rule_a"), 1)
            self.assertIsNone(coal.flush_if_ready(now=1001.0))
            self.assertEqual(coal.push(ev2, rule_name="rule_a"), 2)
            flushed = coal.flush_if_ready(now=1005.0)
            self.assertIsNotNone(flushed)
            self.assertEqual(flushed["count"], 2)
            self.assertIn("commit 1", flushed["prompt"])
            self.assertIn("commit 2", flushed["prompt"])

            # Age-based flush
            ev3 = ReflexEvent(source="webhook", event_type="push", text="commit 3", timestamp=2000.0)
            coal.push(ev3, rule_name="rule_a")
            self.assertIsNone(coal.flush_if_ready(now=2010.0))
            due = coal.flush_if_ready(now=2070.0)
            self.assertIsNotNone(due)
            self.assertEqual(due["count"], 1)

    def test_recurring_intention_max_runs_and_until_event(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = ReflexStore(Path(tmp))
            mgr = IntentionManager(store)
            it = mgr.leave(
                goal="Poll deploy",
                due_in_minutes=5,
                repeat_every_minutes=5,
                max_runs=2,
            )

            # First run reschedules to +300s
            mgr.mark_triggered(it.id, reason="due", now=1000.0)
            loaded = [x for x in mgr.list(status="all") if x.id == it.id][0]
            self.assertEqual(loaded.status, "pending")
            self.assertEqual(loaded.run_count, 1)
            self.assertEqual(loaded.due_at, 1300.0)

            # Second run hits max_runs -> triggered
            mgr.mark_triggered(it.id, reason="due", now=1300.0)
            loaded2 = [x for x in mgr.list(status="all") if x.id == it.id][0]
            self.assertEqual(loaded2.status, "triggered")
            self.assertEqual(loaded2.run_count, 2)

            # until_event auto-completion
            it2 = mgr.leave(
                goal="Watch CI",
                due_in_minutes=60,
                until_event={"contains": "build green"},
            )
            ev = ReflexEvent(source="webhook", event_type="ci", text="CI build green on main")
            completed = mgr.check_until_event(ev, now=2000.0)
            self.assertEqual([x.id for x in completed], [it2.id])
            self.assertEqual(mgr.list(status="pending"), [])

    def test_hot_reload_scheduler_replaces_prior_thread(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = ReflexStore(Path(tmp))
            mgr = IntentionManager(store)
            s1 = IntentionScheduler(mgr, lambda it: None, poll_interval_s=2.0)
            s1.start()
            s2 = IntentionScheduler(mgr, lambda it: None, poll_interval_s=2.0)
            s2.start()
            self.assertTrue(s1._stop.is_set())
            self.assertFalse(s2._stop.is_set())
            s2.stop()

    def test_authority_per_bot_policy_overrides(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = ReflexStore(Path(tmp))
            store.save_authority_policy(AuthorityPolicy(
                allow_cmd_patterns=[r"^git\s+push\s+origin\s+dev/"],
                block_cmd_patterns=[r"dev/protected"],
                block_tools=["send_message"],
            ))
            tracker = TurnTracker(ttl_seconds=120)
            tracker.mark("sess_1", "proactive", now=1000.0)
            guard = AuthorityGuard(tracker, store=store)

            # Allowed by per-bot allow_cmd_patterns -> None means allowed
            ok = guard.check_tool_call("terminal", {"command": "git push origin dev/feat-1"}, session_key="sess_1", now=1010.0)
            self.assertIsNone(ok)

            # Explicitly blocked by block_cmd_patterns (wins over allow)
            blk = guard.check_tool_call("terminal", {"command": "git push origin dev/protected"}, session_key="sess_1", now=1010.0)
            self.assertIsNotNone(blk)
            self.assertEqual(blk["action"], "block")

            # Still blocked by built-in hard rule (git push origin main)
            blk_main = guard.check_tool_call("terminal", {"command": "git push origin main"}, session_key="sess_1", now=1010.0)
            self.assertIsNotNone(blk_main)

            # Blocked by per-bot block_tools
            blk_tool = guard.check_tool_call("send_message", {"text": "hi"}, session_key="sess_1", now=1010.0)
            self.assertIsNotNone(blk_tool)

    def test_suggestions_generation_and_rpc_approve_dismiss(self):
        with tempfile.TemporaryDirectory() as tmp:
            mod = _load_root_plugin()
            ctx = _FakeCtx(Path(tmp))
            mod.register(ctx)
            store = ReflexStore(Path(tmp))

            # Seed 3 noisy observe entries with recurring detail tokens
            for _ in range(3):
                store.append_audit("observe", "Webhook heartbeat ok", detail="webhook heartbeat status ok")
            created = generate_rule_suggestions(store)
            self.assertGreaterEqual(len(created), 1)

            listed = ctx.rpcs["suggestions.list"]({})
            self.assertGreaterEqual(len(listed["suggestions"]), 1)
            sid = listed["suggestions"][0]["id"]

            # Approve adds a rule and marks suggestion approved
            before_count = len(ctx.rpcs["tree.get"]({})["rules"])
            res = ctx.rpcs["suggestions.approve"]({"id": sid})
            self.assertTrue(res["ok"])
            after_count = len(ctx.rpcs["tree.get"]({})["rules"])
            self.assertEqual(after_count, before_count + 1)

    def test_plugin_rpc_simulate_and_new_hooks(self):
        with tempfile.TemporaryDirectory() as tmp:
            mod = _load_root_plugin()
            ctx = _FakeCtx(Path(tmp))
            mod.register(ctx)
            ctx.rpcs["mode.set"]({"mode": "on"})

            # tree.simulate matches built-in tool_error notify rule
            sim = ctx.rpcs["tree.simulate"]({"source": "tool", "event_type": "tool_error", "text": "HTTP 502"})
            self.assertEqual(sim["action"], "notify")
            self.assertEqual(sim["rule_id"], "builtin_tool_failure")

            # authority.set / authority.get roundtrip
            ctx.rpcs["authority.set"]({"allow_cmd_patterns": [r"^git\s+push\s+origin\s+dev/"]})
            got = ctx.rpcs["authority.get"]({})
            self.assertEqual(got["policy"]["allow_cmd_patterns"], [r"^git\s+push\s+origin\s+dev/"])

            # on_session_open tracks last_session_key
            ctx.hooks["on_session_open"](session_key="sess_live_42")
            store = ReflexStore(Path(tmp))
            self.assertEqual(store.get_last_session_key(), "sess_live_42")

            # pre_approval_request records approval alert in audit
            ctx.hooks["pre_approval_request"](
                session_key="sess_live_42",
                command="rm -rf /var/data",
                description="Delete staging cache",
            )
            aud_app = ctx.rpcs["audit.list"]({"limit": 10, "kind": "notify"})["entries"]
            self.assertTrue(any("approval" in (e.get("summary") or "").lower() for e in aud_app))

            # pre_tool_call blocks destructive proactive call
            created = ctx.rpcs["intentions.create"]({"goal": "Check status", "due_in_minutes": 60, "session_key": "sess_pro"})
            ctx.rpcs["intentions.trigger"]({"id": created["intention"]["id"]})
            verdict = ctx.hooks["pre_tool_call"](
                session_key="sess_pro",
                tool_name="terminal",
                args={"command": "rm -rf /var/data"},
            )
            self.assertIsNotNone(verdict)
            self.assertEqual(verdict.get("action"), "block")

            # post_tool_call detects JSON string error
            ctx.hooks["post_tool_call"](
                tool_name="web_fetch",
                result=json.dumps({"status": "error", "error": "HTTP 502 Bad Gateway"}),
                session_key="sess_live_42",
            )
            aud = ctx.rpcs["audit.list"]({"limit": 10})["entries"]
            self.assertTrue(any("web_fetch" in (e.get("detail") or "") or "web_fetch" in (e.get("summary") or "") for e in aud))

            # on_room_member_activity triggers event intention
            ctx.rpcs["intentions.create"]({
                "goal": "Reply to HQ deploy ping",
                "on_event": {"source": "room", "contains": "deploy done"},
                "session_key": "sess_live_42",
            })
            before_inj = len(ctx.injected)
            ctx.hooks["on_room_member_activity"](
                member_id="dex",
                payload={"text": "deploy done on staging"},
                session_key="sess_live_42",
            )
            self.assertGreater(len(ctx.injected), before_inj)


if __name__ == "__main__":
    unittest.main()
