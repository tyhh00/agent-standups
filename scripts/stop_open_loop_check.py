#!/usr/bin/env python3
"""
Claude Code Stop hook helper for agent-standups v2.5.
Hardened:
- Resolves git toplevel cleanly via find_root(cwd) (works inside monorepo subdirectories)
- Read-only SQLite open (zero write locks, <10ms)
- Skips subagents (agent_id / agent_type / subagents transcript path)
- Skips stale/abandoned sessions (>24h since last update) and never nags on bare unpushed commits alone
- Respects stop_hook_active to guarantee zero infinite loops
- Always exits 0 (fail-open).
"""

import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_DIR))
from collect_standup import build_bundle  # noqa: E402
from ledger import find_root  # noqa: E402


def is_recent(iso_ts: str, max_hours: int = 24) -> bool:
    if not iso_ts:
        return False
    try:
        dt = datetime.strptime(iso_ts, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
        return (datetime.now(timezone.utc) - dt) <= timedelta(hours=max_hours)
    except Exception:
        return True


def main() -> int:
    raw = sys.stdin.read().strip()
    payload = {}
    if raw:
        try:
            payload = json.loads(raw)
        except Exception:
            return 0

    if payload.get("stop_hook_active"):
        return 0

    if payload.get("agent_id") or payload.get("agent_type"):
        return 0
    tpath = str(payload.get("transcript_path") or "")
    if "/subagents/" in tpath or "\\subagents\\" in tpath:
        return 0

    try:
        cwd = payload.get("cwd")
        root = find_root(cwd)
        bundle = build_bundle(root, readonly=True)
    except Exception:
        return 0

    flags = bundle["flags"]
    ledger = bundle["ledger"]

    if flags["ledger_missing"]:
        return 0
    if not is_recent(ledger.get("session_updated_at") or ledger.get("session_started_at") or "", max_hours=24):
        return 0

    alerts = []
    if flags["has_failing_proofs"]:
        alerts.append("failing verification proofs logged")
    if flags["has_pending_tasks"]:
        alerts.append(f"{len(ledger['tasks_remaining'])} tracked task(s) still pending")
    if flags["has_open_loops"]:
        alerts.append(f"{len(ledger['open_loops'])} open loop(s) unclosed")
    if flags["has_active_waits"]:
        alerts.append(f"{len(ledger['active_waits'])} active timely wait(s)")

    if not alerts:
        return 0

    if flags["has_unpushed_commits"]:
        alerts.append(f"{bundle['git'].get('unpushed_commits', 0)} unpushed commit(s)")

    summary = "; ".join(alerts)
    print(
        json.dumps({
            "systemMessage": (
                f"[agent-standups] Open ledger state before handoff: {summary}. "
                "Surface these explicitly or close them via ledger.py."
            )
        })
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
