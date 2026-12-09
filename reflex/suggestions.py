"""Lightweight pattern analyzer that proposes new 0-token reflex rules from audit history."""

from __future__ import annotations

import re
from collections import Counter

from .models import RuleSuggestion, new_id, now_ts
from .store import ReflexStore

_TOKEN_RE = re.compile(r"[a-zA-Z0-9_/-]{4,}")


def generate_rule_suggestions(store: ReflexStore, *, min_occurrences: int = 3) -> list[RuleSuggestion]:
    """Scan recent audit entries and propose 0-token rules for recurring noisy events or tool errors.

    Suggestions are NEVER auto-enabled; the owner approves or dismisses them in Desktop UI.
    """
    audit = store.load_audit(limit=160)
    existing_rules = store.load_rules()
    existing_suggestions = store.load_suggestions(status="all")

    known_titles = {r.name.lower() for r in existing_rules} | {s.title.lower() for s in existing_suggestions}
    new_items: list[RuleSuggestion] = []

    # 1. Recurring cooldown / noisy summaries -> suggest coalesce or ignore rule
    noisy = Counter()
    for entry in audit:
        if entry.kind in {"observe", "cooldown", "notify"} and entry.detail:
            words = _TOKEN_RE.findall(entry.detail.lower())
            if words:
                sig = " ".join(words[:3])
                noisy[sig] += 1

    for sig, count in noisy.most_common(4):
        if count < min_occurrences:
            continue
        title = f"Coalesce recurring '{sig}'"
        if title.lower() in known_titles:
            continue
        known_titles.add(title.lower())
        new_items.append(
            RuleSuggestion(
                id=new_id("sug"),
                title=title,
                rationale=f"Seen {count} times recently in audit log. Coalescing groups them into a single digest.",
                rule={
                    "name": title,
                    "action": "coalesce",
                    "priority": 80,
                    "when": {"contains": sig.split()[0]},
                    "cooldown_s": 30,
                    "note": f"Auto-suggested from {count} recurring events",
                },
                status="pending",
                created_at=now_ts(),
            )
        )

    # 2. Repeated authority blocks -> suggest reviewing authority policy
    blocked = Counter()
    for entry in audit:
        if entry.kind == "blocked":
            blocked[entry.summary] += 1
    for summary, count in blocked.most_common(2):
        if count < min_occurrences:
            continue
        title = f"Notify on '{summary[:42]}'"
        if title.lower() in known_titles:
            continue
        known_titles.add(title.lower())
        new_items.append(
            RuleSuggestion(
                id=new_id("sug"),
                title=title,
                rationale=f"Blocked {count} times in proactive mode. Review Authority tab if this should be allowed.",
                rule={
                    "name": title,
                    "action": "notify",
                    "priority": 40,
                    "when": {"event_type": "tool_error"},
                    "cooldown_s": 120,
                    "note": summary,
                },
                status="pending",
                created_at=now_ts(),
            )
        )

    if new_items:
        merged = existing_suggestions + new_items
        store.save_suggestions(merged)
    return new_items
