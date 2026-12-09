import unittest

from reflex.authority import AuthorityGuard, TurnTracker


class TestAuthorityGuard(unittest.TestCase):
    def setUp(self):
        self.tracker = TurnTracker(ttl_seconds=300.0)
        self.guard = AuthorityGuard(self.tracker)

    def test_owner_turn_is_never_blocked(self):
        self.assertIsNone(self.guard.check_tool_call("terminal", {"command": "git push origin main"}, session_key="s1"))
        self.assertIsNone(self.guard.check_tool_call("send_email", {"to": "a@b.com"}, session_key="s1"))

    def test_proactive_turn_allows_read_and_tests_but_blocks_external_and_destructive(self):
        self.tracker.mark("s1", "proactive", now=1000.0)
        # Safe work allowed
        self.assertIsNone(self.guard.check_tool_call("read_file", {"path": "README.md"}, session_key="s1", now=1010.0))
        self.assertIsNone(self.guard.check_tool_call("terminal", {"command": "git status && pytest"}, session_key="s1", now=1010.0))

        # Irreversible / outbound blocked
        for cmd in [
            "git push origin main",
            "gh pr create --title test",
            "rm -rf /tmp/project",
            "curl -X POST https://api.example.com/hook -d '{}'",
            "npm publish",
        ]:
            verdict = self.guard.check_tool_call("terminal", {"command": cmd}, session_key="s1", now=1010.0)
            self.assertIsNotNone(verdict, f"Expected block for: {cmd}")
            self.assertEqual(verdict["action"], "block")

        send_verdict = self.guard.check_tool_call("send_message", {"text": "hi"}, session_key="s1", now=1010.0)
        self.assertIsNotNone(send_verdict)
        self.assertEqual(send_verdict["action"], "block")

    def test_external_turn_blocks_shell_and_writes(self):
        self.tracker.mark("s2", "external", now=1000.0)
        self.assertIsNotNone(self.guard.check_tool_call("terminal", {"command": "ls"}, session_key="s2", now=1010.0))
        self.assertIsNotNone(self.guard.check_tool_call("write_file", {"path": "x"}, session_key="s2", now=1010.0))
        self.assertIsNone(self.guard.check_tool_call("search_web", {"query": "weather"}, session_key="s2", now=1010.0))

    def test_tracker_expires_back_to_owner(self):
        self.tracker.mark("s3", "proactive", now=1000.0)
        self.assertEqual(self.tracker.level_for("s3", now=1200.0), "proactive")
        self.assertEqual(self.tracker.level_for("s3", now=1400.0), "owner")


if __name__ == "__main__":
    unittest.main()
