import unittest

from reflex.models import ReflexEvent, ReflexRule
from reflex.tree import evaluate_tree, matches_condition


class TestBehaviorTree(unittest.TestCase):
    def test_priority_order_first_match_wins(self):
        rules = [
            ReflexRule(id="r_low", name="Low", action="wake", priority=50, when={"contains": "ci"}),
            ReflexRule(id="r_high", name="High", action="ignore", priority=10, when={"contains": "ci"}),
        ]
        ev = ReflexEvent(source="webhook", event_type="message", text="CI heartbeat OK")
        dec = evaluate_tree(rules, ev, now=1000.0)
        self.assertTrue(dec.matched)
        self.assertEqual(dec.action, "ignore")
        self.assertEqual(dec.rule_id, "r_high")

    def test_self_events_never_trigger_rules(self):
        rules = [ReflexRule(id="r1", name="Any", action="wake", priority=1, when={})]
        ev = ReflexEvent(source="telegram", event_type="message", text="hello", is_self=True)
        dec = evaluate_tree(rules, ev, now=1000.0)
        self.assertFalse(dec.matched)
        self.assertEqual(dec.action, "pass")

    def test_cooldown_prevents_repeated_firing(self):
        rules = [
            ReflexRule(
                id="r1",
                name="Alerts",
                action="notify",
                priority=10,
                when={"event_type": "tool_error"},
                cooldown_s=60,
                last_hit_at=980.0,
            )
        ]
        ev = ReflexEvent(source="tool", event_type="tool_error", text="timeout")
        dec_cool = evaluate_tree(rules, ev, now=1000.0)
        self.assertEqual(dec_cool.action, "cooldown")
        dec_ready = evaluate_tree(rules, ev, now=1045.0)
        self.assertEqual(dec_ready.action, "notify")

    def test_compound_conditions_and_payload_fields(self):
        cond = {
            "all": [
                {"source": ["webhook", "github"]},
                {"field": {"path": "check.status", "eq": "failed"}},
                {"not": {"contains": "flaky"}},
            ]
        }
        ev_match = ReflexEvent(
            source="github",
            event_type="platform_event",
            text="Build failed on main",
            payload={"check": {"status": "failed"}},
        )
        ev_flaky = ReflexEvent(
            source="github",
            event_type="platform_event",
            text="Flaky test failed",
            payload={"check": {"status": "failed"}},
        )
        self.assertTrue(matches_condition(cond, ev_match))
        self.assertFalse(matches_condition(cond, ev_flaky))

    def test_regex_condition(self):
        ev = ReflexEvent(source="telegram", event_type="message", text="Invoice #INV-2042 ready")
        self.assertTrue(matches_condition({"regex": r"INV-\d{4}"}, ev))
        self.assertFalse(matches_condition({"regex": r"ORD-\d{4}"}, ev))


if __name__ == "__main__":
    unittest.main()
