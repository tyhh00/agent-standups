#!/usr/bin/env python3
"""
Claude Code PreToolUse (Bash) hook helper for agent-standups v2.4.
Detects blocking shell `sleep N` polling commands where N > 5s (including `1m`/`2m`/`1h` suffixes),
ignoring heredocs, quoted strings, and huge (>64KB) payloads.
Always exits 0 (advisory nudge only, never blocks valid commands).
"""

import json
import re
import sys


HEREDOC_RX = re.compile(r"<<-?\s*['\"]?(\w+)['\"]?.*?\n\1\b", re.S)
QUOTED_RX = re.compile(r"'[^']*'|\"(?:\\.|[^\"\\])*\"")
SLEEP_RX = re.compile(r"(?:^|&&|\|\||;|\bthen\b|\bdo\b)\s*sleep\s+(\d+(?:\.\d+)?)([smhd]?)\b")
UNIT_MULT = {"": 1.0, "s": 1.0, "m": 60.0, "h": 3600.0, "d": 86400.0}


def find_long_sleeps(cmd: str):
    if len(cmd) > 65536:
        return []
    stripped = HEREDOC_RX.sub("", cmd)
    found = []
    for line in stripped.splitlines():
        l = line.strip()
        if not l or l.startswith("#"):
            continue
        unquoted = QUOTED_RX.sub('""', l)
        for m in SLEEP_RX.finditer(unquoted):
            secs = float(m.group(1)) * UNIT_MULT.get(m.group(2), 1.0)
            if secs > 5:
                found.append(secs)
    return found


def main() -> int:
    raw = sys.stdin.read().strip()
    if not raw:
        return 0
    try:
        payload = json.loads(raw)
    except Exception:
        return 0

    tool_input = payload.get("tool_input") or {}
    cmd = str(tool_input.get("command") or "")
    if not cmd:
        return 0

    long_sleeps = find_long_sleeps(cmd)
    if long_sleeps:
        max_s = int(max(long_sleeps))
        out = {
            "hookSpecificOutput": {
                "hookEventName": "PreToolUse",
                "additionalContext": (
                    f"[agent-standups] Detected blocking shell `sleep {max_s}s`. "
                    "Avoid blocking shell sleep loops for deploys/CI/builds—use native "
                    "ScheduleWakeup or Monitor and record it with `ledger.py wait add`."
                ),
            }
        }
        print(json.dumps(out))
    return 0


if __name__ == "__main__":
    sys.exit(main())
