"""0-token local probes (HTTP, file, read-only command) with state-diff wakeup gating."""

from __future__ import annotations

import hashlib
import re
import subprocess
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .models import now_ts
from .store import ReflexStore

# Never allow destructive shell commands inside a 0-token local check.
_UNSAFE_CHECK_CMD_RE = re.compile(
    r"\b(?:rm|mv|chmod|chown|sudo|kill|pkill|shutdown|reboot|git\s+push|curl\b[^\n]*-X\s*(?:POST|PUT|DELETE))\b",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class CheckResult:
    ok: bool
    changed: bool
    should_wake: bool
    fingerprint: str
    summary: str
    detail: str = ""


def _digest(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8", errors="replace")).hexdigest()[:16]


def run_local_check(
    rule_id: str,
    spec: dict[str, Any],
    store: ReflexStore,
    *,
    timeout_s: float = 6.0,
) -> CheckResult:
    """Execute a 0-token local probe and compare against the previous fingerprint."""
    kind = str(spec.get("kind") or "http").strip().lower()
    wake_on = str(spec.get("wake_on") or "change").strip().lower()  # "change" | "error" | "always"

    ok = True
    summary = ""
    detail = ""
    raw_value = ""

    if kind == "http":
        url = str(spec.get("url") or "").strip()
        if not url.startswith(("http://", "https://")):
            return CheckResult(False, True, True, "invalid-url", "Invalid HTTP check URL", url)
        expect = int(spec.get("expect_status", 200))
        try:
            req = urllib.request.Request(url, method="GET", headers={"User-Agent": "hermes-reflex/0.2"})
            with urllib.request.urlopen(req, timeout=timeout_s) as resp:
                code = int(getattr(resp, "status", 200))
                body = resp.read(2048).decode("utf-8", errors="replace")
                ok = code == expect
                raw_value = f"{code}:{_digest(body)}"
                summary = f"HTTP {code} {url}"
                detail = body[:240]
        except urllib.error.HTTPError as exc:
            ok = False
            raw_value = f"http-err:{exc.code}"
            summary = f"HTTP {exc.code} {url}"
            detail = str(exc)
        except Exception as exc:
            ok = False
            raw_value = f"exc:{type(exc).__name__}"
            summary = f"HTTP check failed: {url}"
            detail = str(exc)[:240]

    elif kind == "file":
        path_str = str(spec.get("path") or "").strip()
        p = Path(path_str).expanduser()
        if not p.exists():
            ok = False
            raw_value = "missing"
            summary = f"File missing: {p}"
        else:
            try:
                st = p.stat()
                if p.is_file() and st.st_size <= 256 * 1024:
                    raw_value = f"file:{_digest(p.read_text(encoding='utf-8', errors='replace'))}"
                else:
                    raw_value = f"stat:{int(st.st_mtime)}:{st.st_size}"
                summary = f"File ok: {p.name} ({st.st_size}B)"
            except Exception as exc:
                ok = False
                raw_value = f"err:{type(exc).__name__}"
                summary = f"File check error: {p}"
                detail = str(exc)[:240]

    elif kind == "cmd":
        cmd = str(spec.get("cmd") or "").strip()
        if not cmd or _UNSAFE_CHECK_CMD_RE.search(cmd):
            return CheckResult(False, False, False, "blocked-cmd", "Refused unsafe check command", cmd[:120])
        try:
            proc = subprocess.run(
                cmd,
                shell=True,
                capture_output=True,
                text=True,
                timeout=timeout_s,
            )
            ok = proc.returncode == 0
            out = (proc.stdout or proc.stderr or "").strip()
            raw_value = f"rc={proc.returncode}:{_digest(out)}"
            summary = f"cmd rc={proc.returncode}: {cmd[:60]}"
            detail = out[:300]
        except Exception as exc:
            ok = False
            raw_value = f"exc:{type(exc).__name__}"
            summary = f"cmd check failed: {cmd[:60]}"
            detail = str(exc)[:240]
    else:
        return CheckResult(False, False, False, "unknown-kind", f"Unknown check kind {kind!r}")

    fp = _digest(raw_value)
    state = store.load_check_state()
    prev = state.get(rule_id, {})
    prev_fp = str(prev.get("fingerprint") or "")
    changed = bool(prev_fp and prev_fp != fp)

    state[rule_id] = {
        "fingerprint": fp,
        "ok": ok,
        "summary": summary,
        "checked_at": now_ts(),
    }
    store.save_check_state(state)

    if wake_on == "always":
        should_wake = True
    elif wake_on == "error":
        should_wake = not ok
    else:  # "change" (default: wake on state change OR error)
        should_wake = changed or (not ok)

    return CheckResult(
        ok=ok,
        changed=changed,
        should_wake=should_wake,
        fingerprint=fp,
        summary=summary,
        detail=detail,
    )
