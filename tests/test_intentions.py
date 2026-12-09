import tempfile
import unittest
from pathlib import Path

from reflex.intentions import IntentionManager
from reflex.models import ReflexEvent
from reflex.store import ReflexStore


class TestIntentions(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.store = ReflexStore(Path(self._tmp.name), default_mode="observe")
        self.mgr = IntentionManager(self.store)

    def tearDown(self):
        self._tmp.cleanup()

    def test_time_intention_due_and_trigger(self):
        it = self.mgr.leave("Check deployment logs", due_in_minutes=10, session_key="s1", now=1000.0)
        self.assertEqual(it.status, "pending")
        self.assertEqual(self.mgr.collect_due(now=1500.0), [])
        due = self.mgr.collect_due(now=1601.0)
        self.assertEqual(len(due), 1)
        self.assertEqual(due[0].id, it.id)

        self.mgr.mark_triggered(it.id, reason="due:woken", now=1602.0)
        self.assertEqual(self.mgr.collect_due(now=2000.0), [])
        self.assertEqual(self.mgr.list(status="triggered")[0].trigger_reason, "due:woken")

    def test_event_intention_and_dedupe_update(self):
        first = self.mgr.leave(
            "Wait for CI",
            on_event={"source": "webhook", "contains": "deploy-ok"},
            dedupe_key="ci:main",
            now=1000.0,
        )
        updated = self.mgr.leave(
            "Wait for CI v2",
            on_event={"source": "webhook", "contains": "deploy-ok"},
            dedupe_key="ci:main",
            now=1010.0,
        )
        self.assertEqual(first.id, updated.id)
        self.assertEqual(len(self.mgr.list(status="pending")), 1)
        self.assertEqual(self.mgr.list(status="pending")[0].goal, "Wait for CI v2")

        ev = ReflexEvent(source="webhook", event_type="message", text="deploy-ok on prod")
        matched = self.mgr.match_event(ev)
        self.assertEqual([m.id for m in matched], [first.id])

    def test_cancel_and_prompt_summary(self):
        it = self.mgr.leave("Follow up on PR", due_in_minutes=30, now=1000.0)
        summary = self.mgr.render_prompt_summary()
        self.assertIn("Follow up on PR", summary)
        self.assertTrue(self.mgr.cancel(it.id))
        self.assertEqual(self.mgr.list(status="pending"), [])
        self.assertEqual(self.mgr.render_prompt_summary(), "")


if __name__ == "__main__":
    unittest.main()
