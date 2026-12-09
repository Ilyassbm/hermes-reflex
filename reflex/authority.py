"""Hard authority boundary enforced in pre_tool_call with per-bot configurable policy overrides."""

from __future__ import annotations

import re
import threading
from typing import Any, Literal, Optional

from .models import AuthorityPolicy, now_ts
from .store import ReflexStore

AuthorityLevel = Literal["owner", "proactive", "external"]

_PROACTIVE_BLOCKED_CMD_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("git push", re.compile(r"\bgit\s+push\b", re.IGNORECASE)),
    ("gh pr/issue create or merge", re.compile(r"\bgh\s+(?:pr|issue|release)\s+(?:create|merge|close|delete|comment)\b", re.IGNORECASE)),
    ("npm/pypi publish", re.compile(r"\b(?:npm|pnpm|yarn)\s+publish\b|\btwine\s+upload\b", re.IGNORECASE)),
    ("recursive destructive rm", re.compile(r"\brm\s+-[^\s]*[rf][^\s]*\b", re.IGNORECASE)),
    ("database drop/truncate", re.compile(r"\b(?:DROP\s+(?:TABLE|DATABASE)|TRUNCATE\s+TABLE)\b", re.IGNORECASE)),
    ("docker/system prune or shutdown", re.compile(r"\b(?:shutdown|reboot|halt|mkfs|dd\s+if=)\b", re.IGNORECASE)),
    ("outbound curl POST/DELETE", re.compile(r"\bcurl\b[^\n]*(?:-X\s*(?:POST|PUT|PATCH|DELETE)|--data|-d\s)", re.IGNORECASE)),
)

_PROACTIVE_BLOCKED_TOOL_RE = re.compile(
    r"(?:^|_)(?:send_message|send_email|post_tweet|publish|deploy|payment|charge|transfer|delete_account|broadcast)(?:$|_)",
    re.IGNORECASE,
)

_EXTERNAL_BLOCKED_TOOL_RE = re.compile(
    r"(?:terminal|bash|shell|exec|write_file|edit_file|patch|delete|send_|publish|deploy|payment|cron)",
    re.IGNORECASE,
)


def _matches_any(patterns: list[str], text: str) -> str | None:
    for pat in patterns:
        try:
            if re.search(pat, text, re.IGNORECASE):
                return pat
        except re.error:
            if pat.lower() in text.lower():
                return pat
    return None


class TurnTracker:
    """Tracks which session keys are currently executing a proactive or external turn."""

    def __init__(self, *, ttl_seconds: float = 900.0) -> None:
        self.ttl_seconds = ttl_seconds
        self._lock = threading.Lock()
        self._turns: dict[str, tuple[AuthorityLevel, float]] = {}

    def mark(self, session_key: str, level: AuthorityLevel, *, now: float | None = None) -> None:
        if not session_key:
            return
        ts = now_ts() if now is None else now
        with self._lock:
            self._turns[session_key] = (level, ts)

    def clear(self, session_key: str) -> None:
        if not session_key:
            return
        with self._lock:
            self._turns.pop(session_key, None)

    def level_for(self, session_key: str, *, now: float | None = None) -> AuthorityLevel:
        if not session_key:
            return "owner"
        ts = now_ts() if now is None else now
        with self._lock:
            rec = self._turns.get(session_key)
            if rec is None:
                return "owner"
            level, marked_at = rec
            if ts - marked_at > self.ttl_seconds:
                self._turns.pop(session_key, None)
                return "owner"
            return level


class AuthorityGuard:
    """Evaluates pre_tool_call under hard defaults + per-bot AuthorityPolicy overrides."""

    def __init__(self, tracker: TurnTracker, store: Optional[ReflexStore] = None) -> None:
        self.tracker = tracker
        self.store = store

    @staticmethod
    def _extract_command_text(args: dict[str, Any]) -> str:
        parts: list[str] = []
        for key in ("command", "cmd", "script", "code", "input", "args"):
            val = args.get(key)
            if isinstance(val, str) and val.strip():
                parts.append(val)
        return "\n".join(parts)

    def _policy(self, override: AuthorityPolicy | None = None) -> AuthorityPolicy:
        if override is not None:
            return override
        if self.store is not None:
            return self.store.load_authority_policy()
        return AuthorityPolicy()

    def check_tool_call(
        self,
        tool_name: str,
        args: dict[str, Any] | None = None,
        *,
        session_key: str = "",
        authority: AuthorityLevel | None = None,
        policy: AuthorityPolicy | None = None,
        now: float | None = None,
    ) -> dict[str, str] | None:
        """Return a Hermes pre_tool_call block directive or None to allow."""
        level = authority or self.tracker.level_for(session_key, now=now)
        if level == "owner":
            return None

        name = str(tool_name or "").strip()
        tool_args = args if isinstance(args, dict) else {}

        if level == "external":
            if _EXTERNAL_BLOCKED_TOOL_RE.search(name):
                return {
                    "action": "block",
                    "message": (
                        f"hermes-reflex authority guard: tool '{name}' is blocked during an external turn. "
                        "External sources are confined to the current conversation."
                    ),
                }
            return None

        # level == "proactive"
        pol = self._policy(policy)
        cmd_text = self._extract_command_text(tool_args)

        # 1. Explicit per-bot block overrides run first (highest priority)
        if name.lower() in {t.lower() for t in pol.block_tools}:
            return {
                "action": "block",
                "message": f"hermes-reflex authority policy: tool '{name}' is blocked for this bot in proactive mode.",
            }
        if cmd_text:
            hit_block = _matches_any(pol.block_cmd_patterns, cmd_text)
            if hit_block:
                return {
                    "action": "block",
                    "message": f"hermes-reflex authority policy: command matched blocked pattern '{hit_block}' in proactive mode.",
                }

        # 2. Explicit per-bot allow overrides (e.g. allow pushing to dev/*)
        tool_explicitly_allowed = name.lower() in {t.lower() for t in pol.allow_tools}
        cmd_explicitly_allowed = bool(cmd_text and _matches_any(pol.allow_cmd_patterns, cmd_text))

        if not tool_explicitly_allowed and _PROACTIVE_BLOCKED_TOOL_RE.search(name):
            return {
                "action": "block",
                "message": (
                    f"hermes-reflex authority guard: '{name}' requires owner authority (blocked in proactive mode). "
                    "Prepare a draft or summarize what you want to send and wait for the owner."
                ),
            }

        if cmd_text and not cmd_explicitly_allowed:
            for label, pattern in _PROACTIVE_BLOCKED_CMD_PATTERNS:
                if pattern.search(cmd_text):
                    return {
                        "action": "block",
                        "message": (
                            f"hermes-reflex authority guard: '{label}' is blocked during a proactive turn. "
                            "Ask the owner to approve or run this action directly."
                        ),
                    }

        return None
