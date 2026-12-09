"""hermes-reflex core package: 0-token Behavior Tree, self-scheduled intentions,
0-token local checks, event coalescing, and hard authority boundaries."""

from .authority import AuthorityGuard, AuthorityLevel, TurnTracker
from .checks import CheckResult, run_local_check
from .coalescer import EventCoalescer
from .intentions import IntentionManager, IntentionScheduler
from .limiter import AntiLoopLimiter
from .models import (
    AuditEntry,
    AuthorityPolicy,
    Intention,
    ReflexEvent,
    ReflexMode,
    ReflexRule,
    RuleSuggestion,
    TreeDecision,
)
from .store import ReflexStore
from .suggestions import generate_rule_suggestions
from .tree import evaluate_tree

__all__ = [
    "AntiLoopLimiter",
    "AuditEntry",
    "AuthorityGuard",
    "AuthorityLevel",
    "AuthorityPolicy",
    "CheckResult",
    "EventCoalescer",
    "Intention",
    "IntentionManager",
    "IntentionScheduler",
    "ReflexEvent",
    "ReflexMode",
    "ReflexRule",
    "ReflexStore",
    "RuleSuggestion",
    "TreeDecision",
    "TurnTracker",
    "evaluate_tree",
    "generate_rule_suggestions",
    "run_local_check",
]
