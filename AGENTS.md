# AGENTS.md — hermes-reflex

`hermes-reflex` is a unified **Hermes Agent + Desktop** plugin that adds autonomous reflexes and self-scheduled intentions to Hermes agents:
1. **0-Token Local Behavior Tree** (`reactions.json`) evaluated locally in Python before waking the LLM.
2. **Self-Scheduled Intentions** (`intentions.json`) supporting time-based and event-based wakeups via `ctx.inject_message`.
3. **Hard Authority Boundaries & Anti-Loop Protection** (`pre_tool_call` veto + rolling hourly/cooldown limiter — **no dollar-budget configuration**).
4. **Desktop Companion UI** (`desktop/plugin.js`) connected over `plugin.hermes-reflex.*` JSON-RPC.

## Repository Layout

- `plugin.yaml` — Hermes plugin manifest.
- `__init__.py` — Plugin entrypoint `register(ctx)` wiring hooks (`pre_gateway_dispatch`, `gateway_platform_event`, `pre_approval_request`, `on_room_member_activity`, `post_tool_call`, `pre_tool_call`, `on_session_open`, `on_session_end`), prompt section, idle `prune` task, LLM tools, RPC endpoints, and hot-reload-safe intention scheduler daemon.
- `reflex/models.py` — Dataclasses (`ReflexRule`, `Intention`, `ReflexEvent`, `TreeDecision`, `AuditEntry`, `AuthorityPolicy`, `RuleSuggestion`).
- `reflex/store.py` — Thread-safe, per-profile atomic JSON persistence (`reactions.json`, `intentions.json`, `state.json`, `audit.json`, `authority.json`, `suggestions.json`, `check-state.json`, `coalesce-buffer.json`), optional Git snapshots of `reactions.json`, and built-in default rules.
- `reflex/tree.py` — 0-token Behavior Tree matcher and priority evaluator (`ignore`, `notify`, `annotate`, `coalesce`, `check`, `wake`).
- `reflex/checks.py` — 0-token local probes (`http`, `file`, safe read-only `cmd`) with fingerprint-diff wakeup gating.
- `reflex/coalescer.py` — Event coalescing buffer emitting grouped digests on count or age thresholds.
- `reflex/suggestions.py` — Audit-driven rule suggestion analyzer (never auto-enabled; owner approves/dismisses in Desktop UI).
- `reflex/intentions.py` — One-shot & recurring intention CRUD (`repeat_every_minutes`, `max_runs`, `until_event`, `expires_at`), event matcher, due collector, prompt summary renderer, and hot-reload-safe daemon scheduler.
- `reflex/authority.py` — `TurnTracker` (`owner` / `proactive` / `external`) and fail-closed `AuthorityGuard` with per-bot `AuthorityPolicy` overrides for `pre_tool_call`.
- `reflex/limiter.py` — Deterministic anti-loop guard (per-key dedupe cooldown + rolling wakeups/hour cap).
- `reflex/tools.py` — LLM tools (`leave_intention`, `list_intentions`, `cancel_intention`, `reflex_rule`).
- `reflex/rpc.py` — JSON-RPC handlers (`plugin.hermes-reflex.*` including `tree.simulate`, `authority.get/set`, `suggestions.*`, `coalesce.flush`, `checks.run`).
- `desktop/plugin.js` — SDK-only monochrome React companion workspace (Mire-compatible) with multi-bot selector, `Pause all`, inline rule editor, dry-run simulator, Authority tab, Suggestions banner, and Activity filters.
- `scripts/install.sh` — Local symlink/copy installer and plugin enabler.
- `scripts/deploy-remote.sh` — 1-command local + remote deployment preserving live `state.json`.
- `tests/` — Standard-library `unittest` suite covering tree, intentions, authority, limiter, and end-to-end plugin registration.

## Essential Commands

```bash
# Run Python unit + integration tests
python3 -m unittest discover -s tests -v

# Syntax-check Desktop UI
node --check desktop/plugin.js

# Run Hermes official Desktop static admission lint (must report 0 refusals, 0 warnings)
PYTHONPATH="$HOME/.hermes/hermes-agent" python3 -c '
from pathlib import Path
from hermes_cli.plugin_validate_desktop import desktop_surface_hits, desktop_review_findings
p = Path(".")
assert not desktop_surface_hits(p), desktop_surface_hits(p)
assert not desktop_surface_hits(p, desktop_review_findings), desktop_surface_hits(p, desktop_review_findings)
print("desktop lint OK")
'

# Install locally
./scripts/install.sh
```

## Architecture & Hard Invariants

1. **Zero External Python Dependencies**: Backend code under `reflex/` and `__init__.py` must use the Python standard library only.
2. **No Monetary / Dollar Budget Configuration**: Never add `$` spend caps or token-cost quotas. Protect against runaway behavior solely via deterministic cooldowns, deduplication, hourly anti-loop caps (`limiter.py`), self-event filtering (`is_self`), and source-based authority boundaries (`authority.py`).
3. **Fail-Closed Authority Boundary**: `pre_tool_call` is a policy hook. During `proactive` turns, always block external/irreversible commands (`git push`, `gh pr/issue create|merge`, `rm -rf`, `npm/pypi publish`, outbound `curl -X POST/DELETE`, `send_message`, `send_email`, `payment`, etc.). Authority comes strictly from the turn source, never from prompt text.
4. **Observe Mode Is Pure Dry-Run**: When `mode == "observe"`, log what *would* happen in `audit.json` without calling `ctx.inject_message`, without skipping messages, and without recording rule hits/cooldowns.
5. **Per-Profile Isolation & Atomic Persistence**: Store all state under `ctx.state.data_dir` (which Hermes scopes per bot profile) and write atomically via temp file + `os.replace()`. Built-in rules (`builtin=True`) may be toggled off but never deleted.
6. **SDK-Only Desktop Surface**: `desktop/plugin.js` must import only `@hermes/plugin-sdk`, `react`, and `react/jsx-runtime`. Never query app markup (`[data-slot=...]`), never attach a `MutationObserver` to `document.body`, and never access `window.hermesDesktop`.
7. **Gateway Injection Requirement**: Proactive wakeups via `ctx.inject_message` require `plugins.entries.hermes-reflex.allow_gateway_injection: true` in each profile's `config.yaml`.
