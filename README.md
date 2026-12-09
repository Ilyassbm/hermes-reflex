# hermes-reflex

Autonomous reflexes and self-scheduled intentions for **Hermes Agent**, inspired by *The Harness* — built natively on Hermes v1.0.0's plugin SDK with **zero dollar-budget configuration**.

## What it adds to Hermes

1. **0-Token Local Behavior Tree (`reactions.json`)** — Evaluates incoming messages, platform events, and tool failures locally in Python before waking the LLM (`ignore` at 0 tokens, `annotate`, `notify`, or `wake`).
2. **Self-Scheduled Intentions (`intentions.json`)** — Bots can schedule their own follow-ups via `leave_intention` (by timer or by incoming event condition) instead of relying solely on human-configured cron jobs.
3. **Hard Authority Boundaries (`pre_tool_call`) + Anti-Loop Guard** — No `$` budget to manage. Proactive turns can read, inspect, and draft freely while destructive/external actions (`git push`, `gh pr create`, `rm -rf`, outbound sends/payments) are deterministically blocked until owner approval.
4. **Desktop Companion (`desktop/plugin.js`)** — Monochrome Mire-compatible workspace showing **Intentions**, **Reflex Tree**, **Activity Log**, and a per-bot `Off | Observe | On` mode switch.

## Install

```bash
chmod +x scripts/install.sh
./scripts/install.sh
```

Enable proactive wakeups in `~/.hermes/config.yaml`:

```yaml
plugins:
  entries:
    hermes-reflex:
      enabled: true
      allow_gateway_injection: true
```

## Run Tests

```bash
python3 -m unittest discover -s tests -v
node --check desktop/plugin.js
```
