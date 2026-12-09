import importlib.util
import json
import sys
import tempfile
import types
import unittest
from pathlib import Path
from types import SimpleNamespace

from reflex.limiter import AntiLoopLimiter


class FakePluginContext:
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


def load_plugin_module():
    root = Path(__file__).resolve().parents[1]
    pkg_name = "hermes_reflex_pkg"
    spec = importlib.util.spec_from_file_location(
        pkg_name,
        root / "__init__.py",
        submodule_search_locations=[str(root)],
    )
    mod = importlib.util.module_from_spec(spec)
    sys.modules[pkg_name] = mod
    spec.loader.exec_module(mod)
    return mod


class TestLimiterAndPluginIntegration(unittest.TestCase):
    def test_anti_loop_cooldown_and_hourly_ceiling(self):
        lim = AntiLoopLimiter(max_wakeups_per_hour=2, default_cooldown_s=60)
        self.assertEqual(lim.allow_wakeup("k1", now=1000.0)[0], True)
        self.assertEqual(lim.allow_wakeup("k1", now=1020.0)[0], False)
        self.assertEqual(lim.allow_wakeup("k2", now=1025.0)[0], True)
        # 3rd wakeup inside 1 hour blocked
        self.assertEqual(lim.allow_wakeup("k3", now=1030.0)[0], False)
        # After 1 hour window passes, allowed again
        self.assertEqual(lim.allow_wakeup("k3", now=4700.0)[0], True)

    def test_end_to_end_observe_vs_on_skip_and_proactive_guard(self):
        with tempfile.TemporaryDirectory() as tmp:
            ctx = FakePluginContext(Path(tmp))
            plugin = load_plugin_module()
            plugin.register(ctx)

            # Starts safely in observe mode
            st = ctx.rpcs["status"]()
            self.assertEqual(st["mode"], "observe")
            self.assertGreaterEqual(st["rules_total"], 3)

            # Add a 0-token ignore rule via RPC
            ctx.rpcs["tree.upsert"]({"name": "Ignore ping", "action": "ignore", "priority": 5, "when": {"contains": "ping-ok"}})

            ev = SimpleNamespace(platform="webhook", text="ping-ok heartbeat", session_key="sess-1", is_self=False, mentioned=False)
            # In observe mode, does NOT drop the message yet
            self.assertIsNone(ctx.hooks["pre_gateway_dispatch"](event=ev))

            # Switch to ON -> 0-token skip fires
            ctx.rpcs["mode.set"]({"mode": "on"})
            res = ctx.hooks["pre_gateway_dispatch"](event=ev)
            self.assertEqual(res["action"], "skip")

            # Bot leaves an intention via LLM tool and triggers it manually via RPC
            raw = ctx.tools["leave_intention"]({"goal": "Audit build logs", "due_in_minutes": 15, "session_key": "sess-1"})
            parsed = json.loads(raw)
            self.assertTrue(parsed["ok"])
            iid = parsed["intention"]["id"]

            trig = ctx.rpcs["intentions.trigger"]({"id": iid})
            self.assertTrue(trig["ok"])
            self.assertEqual(len(ctx.injected), 1)
            self.assertIn("Audit build logs", ctx.injected[0]["content"])

            # During this proactive turn on sess-1, git push MUST be blocked by pre_tool_call
            veto = ctx.hooks["pre_tool_call"](tool_name="terminal", args={"command": "git push origin main"}, session_key="sess-1")
            self.assertIsNotNone(veto)
            self.assertEqual(veto["action"], "block")

            # Safe read_file is allowed
            self.assertIsNone(ctx.hooks["pre_tool_call"](tool_name="read_file", args={"path": "README.md"}, session_key="sess-1"))


if __name__ == "__main__":
    unittest.main()
