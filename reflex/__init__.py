"""hermes-reflex core package: 0-token Behavior Tree, self-scheduled intentions,
and hard authority boundaries for autonomous Hermes agents."""

from .authority import AuthorityGuard, AuthorityLevel, TurnTracker
from .intentions import IntentionManager, IntentionScheduler
from .limiter import AntiLoopLimiter
from .models import AuditEntry, Intention, ReflexEvent, ReflexMode, ReflexRule, TreeDecision
from .store import ReflexStore
from .tree import evaluate_tree

__all__ = [
    "AntiLoopLimiter",
    "AuditEntry",
    "AuthorityGuard",
    "AuthorityLevel",
    "Intention",
    "IntentionManager",
    "IntentionScheduler",
    "ReflexEvent",
    "ReflexMode",
    "ReflexRule",
    "ReflexStore",
    "TreeDecision",
    "TurnTracker",
    "evaluate_tree",
]
