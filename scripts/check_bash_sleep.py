#!/usr/bin/env python3
"""
Claude Code PreToolUse (Bash) hook helper for agent-standups.
Detects blocking shell `sleep N` polling commands where N > 5 (ignoring heredocs)
and nudges the agent toward native ScheduleWakeup / Monitor + ledger.py wait.
Always exits 0 (advisory nudge via stderr/additionalContext, never hard-blocks valid scripts).
"""

import json
import re
import sys


HEREDOC_RX = re.compile(r"<<-?\s*['\"]?(\w+)['\"]?.*?\n\1\b", re.S)
SLEEP_RX = re.compile(r"(?:^|&&|\|\||;|\bthen\b|\bdo\b)\s*sleep\s+(\d+(?:\.\d+)?)")


def find_long_sleeps(cmd: str):
    stripped = HEREDOC_RX.sub("", cmd)
    found = []
    for line in stripped.splitlines():
        l = line.strip()
        if not l or l.startswith("#"):
            continue
        for m in SLEEP_RX.finditer(l):
            secs = float(m.group(1))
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
                    f"[agent-standups] Detected blocking shell `sleep {max_s}`. "
                    "Avoid blocking shell sleep loops for deploys/CI/builds—use native "
                    "ScheduleWakeup or Monitor and record it with `ledger.py wait add`."
                ),
            }
        }
        print(json.dumps(out))
    return 0


if __name__ == "__main__":
    sys.exit(main())
