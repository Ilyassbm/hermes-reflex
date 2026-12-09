"""Plain dataclasses and serialization helpers for hermes-reflex (stdlib only)."""

from __future__ import annotations

import time
import uuid
from dataclasses import asdict, dataclass, field
from typing import Any, Literal, Optional

ReflexMode = Literal["off", "observe", "on"]
RuleAction = Literal["ignore", "annotate", "wake", "notify", "coalesce", "check"]
IntentionStatus = Literal["pending", "triggered", "completed", "cancelled", "expired"]

VALID_MODES: frozenset[str] = frozenset({"off", "observe", "on"})
VALID_ACTIONS: frozenset[str] = frozenset({"ignore", "annotate", "wake", "notify", "coalesce", "check"})


def now_ts() -> float:
    return time.time()


def new_id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:10]}"


@dataclass
class ReflexRule:
    """One priority-ordered node in the local 0-token Behavior Tree."""

    id: str
    name: str
    action: RuleAction = "wake"
    enabled: bool = True
    priority: int = 100
    builtin: bool = False
    when: dict[str, Any] = field(default_factory=dict)
    note: str = ""
    cooldown_s: int = 60
    # Optional 0-token local check config when action == "check":
    # {"kind": "http"|"file"|"cmd", "url": ..., "path": ..., "cmd": ..., "wake_on": "change"|"error"|"always"}
    check: Optional[dict[str, Any]] = None
    hit_count: int = 0
    last_hit_at: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "ReflexRule":
        action = str(raw.get("action") or "wake").lower()
        if action not in VALID_ACTIONS:
            action = "wake"
        chk = raw.get("check")
        return cls(
            id=str(raw.get("id") or new_id("rule")),
            name=str(raw.get("name") or "Untitled rule"),
            action=action,  # type: ignore[arg-type]
            enabled=bool(raw.get("enabled", True)),
            priority=int(raw.get("priority", 100)),
            builtin=bool(raw.get("builtin", False)),
            when=dict(raw.get("when") or {}),
            note=str(raw.get("note") or ""),
            cooldown_s=max(0, int(raw.get("cooldown_s", 60))),
            check=dict(chk) if isinstance(chk, dict) and chk else None,
            hit_count=max(0, int(raw.get("hit_count", 0))),
            last_hit_at=float(raw.get("last_hit_at", 0.0) or 0.0),
        )


@dataclass
class Intention:
    """A self-scheduled follow-up (one-shot or recurring) left by a bot for itself."""

    id: str
    goal: str
    status: IntentionStatus = "pending"
    created_at: float = field(default_factory=now_ts)
    due_at: Optional[float] = None
    on_event: Optional[dict[str, Any]] = None
    # Recurring & termination support
    repeat_every_minutes: Optional[float] = None
    max_runs: int = 1
    run_count: int = 0
    until_event: Optional[dict[str, Any]] = None
    expires_at: Optional[float] = None
    session_key: str = ""
    origin: Optional[dict[str, Any]] = None
    dedupe_key: str = ""
    context: str = ""
    triggered_at: Optional[float] = None
    trigger_reason: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "Intention":
        status = str(raw.get("status") or "pending").lower()
        if status not in {"pending", "triggered", "completed", "cancelled", "expired"}:
            status = "pending"
        due_raw = raw.get("due_at")
        trig_raw = raw.get("triggered_at")
        rep_raw = raw.get("repeat_every_minutes")
        exp_raw = raw.get("expires_at")
        return cls(
            id=str(raw.get("id") or new_id("int")),
            goal=str(raw.get("goal") or "").strip(),
            status=status,  # type: ignore[arg-type]
            created_at=float(raw.get("created_at") or now_ts()),
            due_at=float(due_raw) if due_raw is not None else None,
            on_event=dict(raw["on_event"]) if isinstance(raw.get("on_event"), dict) else None,
            repeat_every_minutes=float(rep_raw) if rep_raw is not None else None,
            max_runs=max(1, int(raw.get("max_runs", 1) or 1)),
            run_count=max(0, int(raw.get("run_count", 0) or 0)),
            until_event=dict(raw["until_event"]) if isinstance(raw.get("until_event"), dict) else None,
            expires_at=float(exp_raw) if exp_raw is not None else None,
            session_key=str(raw.get("session_key") or ""),
            origin=dict(raw["origin"]) if isinstance(raw.get("origin"), dict) else None,
            dedupe_key=str(raw.get("dedupe_key") or ""),
            context=str(raw.get("context") or ""),
            triggered_at=float(trig_raw) if trig_raw is not None else None,
            trigger_reason=str(raw.get("trigger_reason") or ""),
        )


@dataclass(frozen=True)
class ReflexEvent:
    """Normalized incoming event evaluated by the local tree and event intentions."""

    source: str
    event_type: str
    text: str = ""
    payload: dict[str, Any] = field(default_factory=dict)
    session_key: str = ""
    sender: str = ""
    is_self: bool = False
    mentioned: bool = False
    timestamp: float = field(default_factory=now_ts)


@dataclass(frozen=True)
class TreeDecision:
    """Outcome of evaluating an event against the local Behavior Tree."""

    matched: bool
    action: str  # "pass" | "ignore" | "annotate" | "wake" | "notify" | "coalesce" | "check" | "cooldown"
    rule_id: str = ""
    rule_name: str = ""
    note: str = ""
    reason: str = ""
    check: Optional[dict[str, Any]] = None


@dataclass
class AuditEntry:
    """Bounded operational log entry visible in the Desktop companion UI."""

    id: str
    at: float
    kind: str  # "skip" | "wake" | "observe" | "intention" | "blocked" | "notify" | "cooldown" | "check" | "coalesce"
    summary: str
    detail: str = ""
    rule_id: str = ""
    session_key: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "AuditEntry":
        return cls(
            id=str(raw.get("id") or new_id("aud")),
            at=float(raw.get("at") or now_ts()),
            kind=str(raw.get("kind") or "observe"),
            summary=str(raw.get("summary") or ""),
            detail=str(raw.get("detail") or ""),
            rule_id=str(raw.get("rule_id") or ""),
            session_key=str(raw.get("session_key") or ""),
        )


@dataclass
class AuthorityPolicy:
    """Per-bot configurable overrides on top of hard proactive authority defaults."""

    allow_cmd_patterns: list[str] = field(default_factory=list)
    block_cmd_patterns: list[str] = field(default_factory=list)
    allow_tools: list[str] = field(default_factory=list)
    block_tools: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, raw: dict[str, Any] | None) -> "AuthorityPolicy":
        r = raw if isinstance(raw, dict) else {}
        return cls(
            allow_cmd_patterns=[str(x).strip() for x in (r.get("allow_cmd_patterns") or []) if str(x).strip()],
            block_cmd_patterns=[str(x).strip() for x in (r.get("block_cmd_patterns") or []) if str(x).strip()],
            allow_tools=[str(x).strip() for x in (r.get("allow_tools") or []) if str(x).strip()],
            block_tools=[str(x).strip() for x in (r.get("block_tools") or []) if str(x).strip()],
        )


@dataclass
class RuleSuggestion:
    """Auto-proposed 0-token rule derived from recurring audit patterns (never auto-enabled)."""

    id: str
    title: str
    rationale: str
    rule: dict[str, Any]
    status: str = "pending"  # "pending" | "approved" | "dismissed"
    created_at: float = field(default_factory=now_ts)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "RuleSuggestion":
        return cls(
            id=str(raw.get("id") or new_id("sug")),
            title=str(raw.get("title") or "Suggested rule"),
            rationale=str(raw.get("rationale") or ""),
            rule=dict(raw.get("rule") or {}),
            status=str(raw.get("status") or "pending"),
            created_at=float(raw.get("created_at") or now_ts()),
        )
