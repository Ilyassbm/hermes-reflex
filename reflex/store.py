"""Atomic JSON persistence per bot profile for reactions, intentions, authority, suggestions, and audit."""

from __future__ import annotations

import json
import os
import subprocess
import threading
from pathlib import Path
from typing import Any

from .models import (
    AuditEntry,
    AuthorityPolicy,
    Intention,
    ReflexMode,
    ReflexRule,
    RuleSuggestion,
    VALID_MODES,
    new_id,
    now_ts,
)

MAX_AUDIT_ENTRIES = 250
MAX_INTENTIONS = 150


def default_builtin_rules() -> list[ReflexRule]:
    """Built-in reflex rules (toggleable, never deleted) modeled after The Harness."""
    return [
        ReflexRule(
            id="builtin_mentioned",
            name="Mentioned or addressed directly",
            action="wake",
            enabled=True,
            priority=10,
            builtin=True,
            when={"mentioned": True},
            note="Wake when directly mentioned or addressed.",
            cooldown_s=5,
        ),
        ReflexRule(
            id="builtin_tool_failure",
            name="Repeated or critical tool error",
            action="notify",
            enabled=True,
            priority=20,
            builtin=True,
            when={"event_type": "tool_error"},
            note="Surface tool errors for review or follow-up.",
            cooldown_s=60,
        ),
        ReflexRule(
            id="builtin_needs_approval",
            name="Action waiting on owner approval",
            action="notify",
            enabled=True,
            priority=30,
            builtin=True,
            when={"event_type": "approval"},
            note="Remind owner when an action waits for approval.",
            cooldown_s=30,
        ),
    ]


class ReflexStore:
    """Thread-safe, profile-scoped JSON store with atomic writes and optional Git history."""

    def __init__(self, data_dir: Path, *, default_mode: ReflexMode = "observe") -> None:
        self.data_dir = Path(data_dir)
        self.default_mode: ReflexMode = default_mode if default_mode in VALID_MODES else "observe"
        self._lock = threading.RLock()
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self._ensure_seeded()

    @property
    def reactions_path(self) -> Path:
        return self.data_dir / "reactions.json"

    @property
    def intentions_path(self) -> Path:
        return self.data_dir / "intentions.json"

    @property
    def state_path(self) -> Path:
        return self.data_dir / "state.json"

    @property
    def audit_path(self) -> Path:
        return self.data_dir / "audit.json"

    @property
    def authority_path(self) -> Path:
        return self.data_dir / "authority.json"

    @property
    def suggestions_path(self) -> Path:
        return self.data_dir / "suggestions.json"

    @property
    def check_state_path(self) -> Path:
        return self.data_dir / "check-state.json"

    @property
    def buffer_path(self) -> Path:
        return self.data_dir / "coalesce-buffer.json"

    def _read_json(self, path: Path, fallback: Any) -> Any:
        try:
            if not path.exists():
                return fallback
            return json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError, TypeError):
            return fallback

    def _write_json(self, path: Path, payload: Any) -> None:
        self.data_dir.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(f"{path.name}.{os.getpid()}.{threading.get_ident()}.tmp")
        tmp.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        os.replace(tmp, path)

    def _ensure_seeded(self) -> None:
        with self._lock:
            if not self.reactions_path.exists():
                self._write_json(self.reactions_path, [r.to_dict() for r in default_builtin_rules()])
            if not self.intentions_path.exists():
                self._write_json(self.intentions_path, [])
            if not self.state_path.exists():
                self._write_json(
                    self.state_path,
                    {
                        "mode": self.default_mode,
                        "max_wakeups_per_hour": 12,
                        "last_session_key": "",
                        "updated_at": now_ts(),
                    },
                )
            if not self.audit_path.exists():
                self._write_json(self.audit_path, [])
            if not self.authority_path.exists():
                self._write_json(self.authority_path, AuthorityPolicy().to_dict())
            if not self.suggestions_path.exists():
                self._write_json(self.suggestions_path, [])

    def _git_snapshot_reactions(self, message: str) -> None:
        """If data_dir is a git repository, commit reactions.json for auditability (best-effort)."""
        if not (self.data_dir / ".git").exists():
            return
        try:
            subprocess.run(
                ["git", "add", "reactions.json"],
                cwd=str(self.data_dir),
                check=False,
                capture_output=True,
                timeout=3,
            )
            subprocess.run(
                ["git", "commit", "-m", message, "--quiet"],
                cwd=str(self.data_dir),
                check=False,
                capture_output=True,
                timeout=3,
            )
        except Exception:
            pass

    # ── State / Mode / Last Active Session ──────────────────────────────────
    def get_state(self) -> dict[str, Any]:
        with self._lock:
            raw = self._read_json(self.state_path, {})
            mode = str(raw.get("mode") or self.default_mode).lower()
            if mode not in VALID_MODES:
                mode = self.default_mode
            max_wph = raw.get("max_wakeups_per_hour", 12)
            try:
                max_wph = max(1, int(max_wph))
            except (TypeError, ValueError):
                max_wph = 12
            return {
                "mode": mode,
                "max_wakeups_per_hour": max_wph,
                "last_session_key": str(raw.get("last_session_key") or ""),
                "updated_at": float(raw.get("updated_at") or 0.0),
            }

    def get_mode(self) -> ReflexMode:
        return self.get_state()["mode"]  # type: ignore[return-value]

    def set_mode(self, mode: str) -> ReflexMode:
        m = str(mode or "").strip().lower()
        if m not in VALID_MODES:
            raise ValueError(f"Invalid mode {mode!r}; expected one of {sorted(VALID_MODES)}")
        with self._lock:
            st = self.get_state()
            st["mode"] = m
            st["updated_at"] = now_ts()
            self._write_json(self.state_path, st)
            return m  # type: ignore[return-value]

    def set_max_wakeups_per_hour(self, limit: int) -> int:
        val = max(1, int(limit))
        with self._lock:
            st = self.get_state()
            st["max_wakeups_per_hour"] = val
            st["updated_at"] = now_ts()
            self._write_json(self.state_path, st)
            return val

    def set_last_session_key(self, session_key: str) -> None:
        clean = str(session_key or "").strip()
        if not clean:
            return
        with self._lock:
            st = self.get_state()
            if st.get("last_session_key") == clean:
                return
            st["last_session_key"] = clean
            st["updated_at"] = now_ts()
            self._write_json(self.state_path, st)

    def get_last_session_key(self) -> str:
        return str(self.get_state().get("last_session_key") or "")

    # ── Behavior Tree Rules ─────────────────────────────────────────────────
    def load_rules(self) -> list[ReflexRule]:
        with self._lock:
            raw = self._read_json(self.reactions_path, [])
            rules = [ReflexRule.from_dict(r) for r in raw if isinstance(r, dict)]
            existing_ids = {r.id for r in rules}
            missing = [b for b in default_builtin_rules() if b.id not in existing_ids]
            if missing:
                rules.extend(missing)
                self._write_json(self.reactions_path, [r.to_dict() for r in rules])
            rules.sort(key=lambda r: (r.priority, r.id))
            return rules

    def save_rules(self, rules: list[ReflexRule], *, commit_msg: str = "") -> list[ReflexRule]:
        with self._lock:
            ordered = sorted(rules, key=lambda r: (r.priority, r.id))
            self._write_json(self.reactions_path, [r.to_dict() for r in ordered])
            if commit_msg:
                self._git_snapshot_reactions(commit_msg)
            return ordered

    def upsert_rule(self, rule: ReflexRule) -> ReflexRule:
        with self._lock:
            rules = self.load_rules()
            replaced = False
            for idx, existing in enumerate(rules):
                if existing.id == rule.id:
                    rule.builtin = existing.builtin
                    if rule.hit_count == 0:
                        rule.hit_count = existing.hit_count
                    if rule.last_hit_at == 0.0:
                        rule.last_hit_at = existing.last_hit_at
                    rules[idx] = rule
                    replaced = True
                    break
            if not replaced:
                rules.append(rule)
            self.save_rules(rules, commit_msg=f"reflex: upsert {rule.name}")
            return rule

    def toggle_rule(self, rule_id: str, enabled: bool) -> ReflexRule | None:
        with self._lock:
            rules = self.load_rules()
            for r in rules:
                if r.id == rule_id:
                    r.enabled = bool(enabled)
                    self.save_rules(rules, commit_msg=f"reflex: {'enable' if enabled else 'disable'} {r.name}")
                    return r
            return None

    def delete_rule(self, rule_id: str) -> bool:
        with self._lock:
            rules = self.load_rules()
            kept: list[ReflexRule] = []
            removed = False
            for r in rules:
                if r.id == rule_id:
                    if r.builtin:
                        raise ValueError(f"Built-in rule {rule_id!r} can be disabled, not deleted")
                    removed = True
                    continue
                kept.append(r)
            if removed:
                self.save_rules(kept, commit_msg=f"reflex: delete {rule_id}")
            return removed

    def record_rule_hit(self, rule_id: str, at: float | None = None) -> None:
        ts = now_ts() if at is None else at
        with self._lock:
            rules = self.load_rules()
            for r in rules:
                if r.id == rule_id:
                    r.hit_count += 1
                    r.last_hit_at = ts
                    self.save_rules(rules)
                    return

    # ── Intentions ──────────────────────────────────────────────────────────
    def load_intentions(self) -> list[Intention]:
        with self._lock:
            raw = self._read_json(self.intentions_path, [])
            return [Intention.from_dict(i) for i in raw if isinstance(i, dict)]

    def save_intentions(self, items: list[Intention]) -> list[Intention]:
        with self._lock:
            trimmed = items[-MAX_INTENTIONS:]
            self._write_json(self.intentions_path, [i.to_dict() for i in trimmed])
            return trimmed

    # ── Per-Bot Authority Policy ────────────────────────────────────────────
    def load_authority_policy(self) -> AuthorityPolicy:
        with self._lock:
            raw = self._read_json(self.authority_path, {})
            return AuthorityPolicy.from_dict(raw)

    def save_authority_policy(self, policy: AuthorityPolicy) -> AuthorityPolicy:
        with self._lock:
            self._write_json(self.authority_path, policy.to_dict())
            return policy

    # ── Rule Suggestions (V2 Auto-Learning) ─────────────────────────────────
    def load_suggestions(self, *, status: str = "all") -> list[RuleSuggestion]:
        with self._lock:
            raw = self._read_json(self.suggestions_path, [])
            items = [RuleSuggestion.from_dict(x) for x in raw if isinstance(x, dict)]
        if status != "all":
            items = [s for s in items if s.status == status]
        items.sort(key=lambda s: s.created_at, reverse=True)
        return items

    def save_suggestions(self, items: list[RuleSuggestion]) -> list[RuleSuggestion]:
        with self._lock:
            trimmed = items[-40:]
            self._write_json(self.suggestions_path, [s.to_dict() for s in trimmed])
            return trimmed

    # ── 0-Token Check State & Coalesce Buffer ───────────────────────────────
    def load_check_state(self) -> dict[str, Any]:
        with self._lock:
            raw = self._read_json(self.check_state_path, {})
            return raw if isinstance(raw, dict) else {}

    def save_check_state(self, data: dict[str, Any]) -> None:
        with self._lock:
            self._write_json(self.check_state_path, data)

    def load_buffer(self) -> list[dict[str, Any]]:
        with self._lock:
            raw = self._read_json(self.buffer_path, [])
            return raw if isinstance(raw, list) else []

    def save_buffer(self, items: list[dict[str, Any]]) -> None:
        with self._lock:
            self._write_json(self.buffer_path, items[-100:])

    # ── Audit Log ───────────────────────────────────────────────────────────
    def append_audit(
        self,
        kind: str,
        summary: str,
        *,
        detail: str = "",
        rule_id: str = "",
        session_key: str = "",
        at: float | None = None,
    ) -> AuditEntry:
        entry = AuditEntry(
            id=new_id("aud"),
            at=now_ts() if at is None else at,
            kind=kind,
            summary=summary[:240],
            detail=detail[:600],
            rule_id=rule_id,
            session_key=session_key,
        )
        with self._lock:
            raw = self._read_json(self.audit_path, [])
            entries = [AuditEntry.from_dict(x) for x in raw if isinstance(x, dict)]
            entries.append(entry)
            entries = entries[-MAX_AUDIT_ENTRIES:]
            self._write_json(self.audit_path, [e.to_dict() for e in entries])
        return entry

    def load_audit(self, limit: int = 60, *, kind: str = "all") -> list[AuditEntry]:
        with self._lock:
            raw = self._read_json(self.audit_path, [])
            entries = [AuditEntry.from_dict(x) for x in raw if isinstance(x, dict)]
        if kind and kind != "all":
            entries = [e for e in entries if e.kind == kind]
        entries.sort(key=lambda e: e.at, reverse=True)
        return entries[: max(1, int(limit))]

    def prune(self, *, max_age_seconds: float = 7 * 86400) -> dict[str, int]:
        cutoff = now_ts() - max_age_seconds
        with self._lock:
            intentions = self.load_intentions()
            kept_int = [
                i for i in intentions
                if i.status == "pending" or (i.triggered_at or i.created_at) >= cutoff
            ]
            dropped_int = len(intentions) - len(kept_int)
            if dropped_int:
                self.save_intentions(kept_int)

            raw_aud = self._read_json(self.audit_path, [])
            aud = [AuditEntry.from_dict(x) for x in raw_aud if isinstance(x, dict)]
            kept_aud = [e for e in aud if e.at >= cutoff][-MAX_AUDIT_ENTRIES:]
            dropped_aud = len(aud) - len(kept_aud)
            if dropped_aud:
                self._write_json(self.audit_path, [e.to_dict() for e in kept_aud])
            return {"intentions_pruned": dropped_int, "audit_pruned": dropped_aud}
