#!/usr/bin/env python3
"""
Append-only, compaction-proof task, prior-art, proof, open-loop, and timely-wait ledger.
Zero external dependencies (Python 3 stdlib only).
Stores state in <repo-or-cwd>/.agent-standups/ledger.jsonl and auto-excludes it in .git/info/exclude.
"""

import argparse
import json
import os
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional


LEDGER_DIRNAME = ".agent-standups"
LEDGER_FILENAME = "ledger.jsonl"


def utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def find_root(explicit_root: Optional[str] = None) -> Path:
    if explicit_root:
        return Path(explicit_root).resolve()
    try:
        out = subprocess.check_output(
            ["git", "rev-parse", "--show-toplevel"],
            stderr=subprocess.DEVNULL,
            text=True,
        ).strip()
        if out:
            return Path(out)
    except Exception:
        pass
    return Path.cwd().resolve()


def ensure_git_exclude(root: Path) -> None:
    git_dir = root / ".git"
    if git_dir.is_file():
        # Worktree or submodule: resolve gitdir pointer
        try:
            content = git_dir.read_text(encoding="utf-8").strip()
            if content.startswith("gitdir:"):
                git_dir = (root / content.split(":", 1)[1].strip()).resolve()
        except Exception:
            return
    if not git_dir.is_dir():
        return
    exclude = git_dir / "info" / "exclude"
    try:
        exclude.parent.mkdir(parents=True, exist_ok=True)
        existing = exclude.read_text(encoding="utf-8") if exclude.exists() else ""
        entry = f"{LEDGER_DIRNAME}/"
        if entry not in existing.splitlines():
            sep = "" if (not existing or existing.endswith("\n")) else "\n"
            with exclude.open("a", encoding="utf-8") as f:
                f.write(f"{sep}# Local agent-standups session ledger\n{entry}\n")
    except Exception:
        pass


def ledger_path(root: Path) -> Path:
    return root / LEDGER_DIRNAME / LEDGER_FILENAME


def append_event(root: Path, event: Dict[str, Any]) -> None:
    p = ledger_path(root)
    p.parent.mkdir(parents=True, exist_ok=True)
    ensure_git_exclude(root)
    event = {"ts": utc_now(), **event}
    with p.open("a", encoding="utf-8") as f:
        f.write(json.dumps(event, ensure_ascii=False) + "\n")


def read_events(root: Path) -> List[Dict[str, Any]]:
    p = ledger_path(root)
    if not p.exists():
        return []
    events: List[Dict[str, Any]] = []
    with p.open("r", encoding="utf-8", errors="replace") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                events.append(json.loads(line))
            except json.JSONDecodeError:
                continue
    return events


def materialize_state(events: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Fold append-only events from the latest `init` into current session state."""
    if not events:
        return {
            "initialized": False,
            "session_started_at": None,
            "goal": None,
            "scope": None,
            "tasks": [],
            "prior_art": [],
            "proofs": [],
            "open_loops": [],
            "closed_loops": [],
            "deferred": [],
            "active_waits": [],
            "closed_waits": [],
            "event_count": 0,
        }

    # Find the latest init event so multiple runs in one repo stay cleanly scoped
    last_init_idx = 0
    for i, ev in enumerate(events):
        if ev.get("event") == "init":
            last_init_idx = i
    active_events = events[last_init_idx:]

    state: Dict[str, Any] = {
        "initialized": active_events[0].get("event") == "init",
        "session_started_at": active_events[0].get("ts"),
        "goal": None,
        "scope": None,
        "tasks": [],
        "prior_art": [],
        "proofs": [],
        "open_loops": [],
        "closed_loops": [],
        "deferred": [],
        "active_waits": [],
        "closed_waits": [],
        "event_count": len(active_events),
    }

    next_task_id = 1
    next_loop_id = 1
    next_wait_id = 1

    def match_item(items: List[Dict[str, Any]], key: str) -> Optional[Dict[str, Any]]:
        k = key.strip().lower()
        for it in items:
            if str(it.get("id", "")).lower() == k:
                return it
        for it in items:
            if k in str(it.get("title") or it.get("text") or it.get("what") or "").lower():
                return it
        return None

    for ev in active_events:
        etype = ev.get("event")
        ts = ev.get("ts")

        if etype == "init":
            state["goal"] = ev.get("goal")
            state["scope"] = ev.get("scope")
            for title in ev.get("tasks") or []:
                t = title.strip()
                if t:
                    state["tasks"].append({
                        "id": f"T{next_task_id}",
                        "title": t,
                        "status": "pending",
                        "note": "",
                        "created_at": ts,
                        "updated_at": ts,
                    })
                    next_task_id += 1

        elif etype == "task_add":
            state["tasks"].append({
                "id": f"T{next_task_id}",
                "title": ev.get("title", ""),
                "status": "pending",
                "note": "",
                "created_at": ts,
                "updated_at": ts,
            })
            next_task_id += 1

        elif etype in ("task_done", "task_status"):
            target = match_item(state["tasks"], ev.get("ref", ""))
            new_status = "done" if etype == "task_done" else ev.get("status", "done")
            if target:
                target["status"] = new_status
                if ev.get("note"):
                    target["note"] = ev["note"]
                target["updated_at"] = ts
            else:
                # Never silently drop completion evidence
                state["tasks"].append({
                    "id": f"T{next_task_id}",
                    "title": ev.get("ref", ""),
                    "status": new_status,
                    "note": ev.get("note", ""),
                    "created_at": ts,
                    "updated_at": ts,
                })
                next_task_id += 1

        elif etype == "prior_art":
            state["prior_art"].append({
                "ts": ts,
                "kind": ev.get("kind", "external"),
                "source": ev.get("source", ""),
                "takeaway": ev.get("takeaway", ""),
            })

        elif etype == "proof":
            state["proofs"].append({
                "ts": ts,
                "kind": ev.get("kind", "eng"),
                "ref": ev.get("ref", ""),
                "result": ev.get("result", "info"),
                "note": ev.get("note", ""),
            })

        elif etype == "loop_add":
            state["open_loops"].append({
                "id": f"L{next_loop_id}",
                "text": ev.get("text", ""),
                "opened_at": ts,
            })
            next_loop_id += 1

        elif etype == "loop_close":
            target = match_item(state["open_loops"], ev.get("ref", ""))
            if target:
                state["open_loops"].remove(target)
                target["closed_at"] = ts
                target["note"] = ev.get("note", "")
                state["closed_loops"].append(target)

        elif etype == "defer":
            state["deferred"].append({
                "ts": ts,
                "text": ev.get("text", ""),
                "reason": ev.get("reason", "Out of current scope"),
            })

        elif etype == "wait_add":
            state["active_waits"].append({
                "id": f"W{next_wait_id}",
                "what": ev.get("what", ""),
                "check_at": ev.get("check_at", ""),
                "mechanism": ev.get("mechanism", "wakeup"),
                "opened_at": ts,
            })
            next_wait_id += 1

        elif etype == "wait_close":
            target = match_item(state["active_waits"], ev.get("ref", ""))
            if target:
                state["active_waits"].remove(target)
                target["closed_at"] = ts
                target["note"] = ev.get("note", "")
                state["closed_waits"].append(target)

    return state


def print_human_status(state: Dict[str, Any]) -> None:
    if not state["initialized"]:
        print("No active ledger session. Run: ledger.py init --goal '...'")
        return
    print(f"Goal:  {state['goal']}")
    if state["scope"]:
        print(f"Scope: {state['scope']}")
    print(f"Since: {state['session_started_at']} ({state['event_count']} events)")

    tasks = state["tasks"]
    if tasks:
        done = sum(1 for t in tasks if t["status"] == "done")
        print(f"\nTasks ({done}/{len(tasks)} done):")
        for t in tasks:
            mark = "x" if t["status"] == "done" else ("!" if t["status"] == "blocked" else " ")
            note = f" — {t['note']}" if t["note"] else ""
            print(f"  [{mark}] {t['id']}: {t['title']}{note}")

    if state["prior_art"]:
        print(f"\nPrior Art ({len(state['prior_art'])}):")
        for pa in state["prior_art"]:
            print(f"  - [{pa['kind']}] {pa['source']}: {pa['takeaway']}")

    if state["proofs"]:
        print(f"\nProofs ({len(state['proofs'])}):")
        for pr in state["proofs"]:
            note = f" — {pr['note']}" if pr["note"] else ""
            print(f"  - [{pr['kind']}:{pr['result']}] {pr['ref']}{note}")

    if state["open_loops"]:
        print(f"\nOpen Loops ({len(state['open_loops'])}):")
        for lp in state["open_loops"]:
            print(f"  - {lp['id']}: {lp['text']}")

    if state["active_waits"]:
        print(f"\nActive Timely Waits ({len(state['active_waits'])}):")
        for w in state["active_waits"]:
            when = f" (check {w['check_at']})" if w["check_at"] else ""
            print(f"  - {w['id']} [{w['mechanism']}]: {w['what']}{when}")

    if state["deferred"]:
        print(f"\nDeferred Tangents ({len(state['deferred'])}):")
        for d in state["deferred"]:
            print(f"  - {d['text']} ({d['reason']})")


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Append-only compaction-proof ledger for agent-standups.")
    p.add_argument("--root", help="Explicit project root directory (defaults to git root or cwd).")
    sub = p.add_subparsers(dest="cmd", required=True)

    p_init = sub.add_parser("init", help="Start a new ledger session.")
    p_init.add_argument("--goal", required=True, help="One-line user goal.")
    p_init.add_argument("--scope", default="", help="Explicit scope fence (in-scope / do-not-touch).")
    p_init.add_argument("--tasks", default="", help="Pipe-separated initial tasks: 't1|t2|t3'.")

    p_task = sub.add_parser("task", help="Add or update a task.")
    task_sub = p_task.add_subparsers(dest="task_cmd", required=True)
    p_ta = task_sub.add_parser("add", help="Add a task.")
    p_ta.add_argument("title", help="Task title.")
    p_td = task_sub.add_parser("done", help="Mark a task done.")
    p_td.add_argument("ref", help="Task ID (e.g. T1) or title substring.")
    p_td.add_argument("--note", default="", help="Short completion note.")
    p_ts = task_sub.add_parser("status", help="Set task status (pending|in_progress|done|blocked).")
    p_ts.add_argument("ref", help="Task ID or title substring.")
    p_ts.add_argument("status", choices=["pending", "in_progress", "done", "blocked"])
    p_ts.add_argument("--note", default="")

    p_pa = sub.add_parser("prior-art", help="Record an internal or external prior-art check.")
    p_pa.add_argument("--kind", choices=["internal", "external"], required=True)
    p_pa.add_argument("--source", required=True, help="File path, component, or URL/reference.")
    p_pa.add_argument("--takeaway", required=True, help="Concrete takeaway applied.")

    p_pr = sub.add_parser("proof", help="Log visual or engineering verification proof.")
    p_pr.add_argument("--kind", choices=["visual", "eng"], required=True)
    p_pr.add_argument("--ref", required=True, help="Command, screenshot path, URL, or artifact ref.")
    p_pr.add_argument("--result", choices=["pass", "fail", "info"], default="pass")
    p_pr.add_argument("--note", default="", help="Observed metric, exit code, or visual check result.")

    p_loop = sub.add_parser("loop", help="Open or close an open loop.")
    loop_sub = p_loop.add_subparsers(dest="loop_cmd", required=True)
    p_la = loop_sub.add_parser("add", help="Add an open loop.")
    p_la.add_argument("text", help="Description of open loop or blocker.")
    p_lc = loop_sub.add_parser("close", help="Close an open loop.")
    p_lc.add_argument("ref", help="Loop ID (e.g. L1) or text substring.")
    p_lc.add_argument("--note", default="")

    p_def = sub.add_parser("defer", help="Park an out-of-scope tangent without editing unasked files.")
    p_def.add_argument("text", help="Deferred idea/bug/refactor.")
    p_def.add_argument("--reason", default="Out of current scope")

    p_wait = sub.add_parser("wait", help="Track a timely/async wait instead of blocking shell sleep.")
    wait_sub = p_wait.add_subparsers(dest="wait_cmd", required=True)
    p_wa = wait_sub.add_parser("add", help="Add a timely wait.")
    p_wa.add_argument("--what", required=True)
    p_wa.add_argument("--check-at", default="")
    p_wa.add_argument("--mechanism", choices=["wakeup", "monitor", "cron", "manual"], default="wakeup")
    p_wc = wait_sub.add_parser("close", help="Close a timely wait.")
    p_wc.add_argument("ref", help="Wait ID (e.g. W1) or substring.")
    p_wc.add_argument("--note", default="")

    p_st = sub.add_parser("status", help="Show current materialized ledger state.")
    p_st.add_argument("--json", action="store_true", help="Output JSON.")

    return p


def main(argv: Optional[List[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    root = find_root(args.root)

    if args.cmd == "init":
        tasks = [t.strip() for t in args.tasks.split("|") if t.strip()] if args.tasks else []
        append_event(root, {"event": "init", "goal": args.goal, "scope": args.scope, "tasks": tasks})
        print(f"Initialized ledger at {ledger_path(root)} ({len(tasks)} tasks).")
    elif args.cmd == "task":
        if args.task_cmd == "add":
            append_event(root, {"event": "task_add", "title": args.title})
            print(f"Added task: {args.title}")
        elif args.task_cmd == "done":
            append_event(root, {"event": "task_done", "ref": args.ref, "note": args.note})
            print(f"Marked done: {args.ref}")
        elif args.task_cmd == "status":
            append_event(root, {"event": "task_status", "ref": args.ref, "status": args.status, "note": args.note})
            print(f"Updated {args.ref} -> {args.status}")
    elif args.cmd == "prior-art":
        append_event(root, {"event": "prior_art", "kind": args.kind, "source": args.source, "takeaway": args.takeaway})
        print(f"Logged {args.kind} prior art: {args.source}")
    elif args.cmd == "proof":
        append_event(root, {"event": "proof", "kind": args.kind, "ref": args.ref, "result": args.result, "note": args.note})
        print(f"Logged {args.kind} proof ({args.result}): {args.ref}")
    elif args.cmd == "loop":
        if args.loop_cmd == "add":
            append_event(root, {"event": "loop_add", "text": args.text})
            print(f"Opened loop: {args.text}")
        elif args.loop_cmd == "close":
            append_event(root, {"event": "loop_close", "ref": args.ref, "note": args.note})
            print(f"Closed loop: {args.ref}")
    elif args.cmd == "defer":
        append_event(root, {"event": "defer", "text": args.text, "reason": args.reason})
        print(f"Deferred tangent: {args.text}")
    elif args.cmd == "wait":
        if args.wait_cmd == "add":
            append_event(root, {
                "event": "wait_add",
                "what": args.what,
                "check_at": args.check_at,
                "mechanism": args.mechanism,
            })
            print(f"Logged timely wait [{args.mechanism}]: {args.what}")
        elif args.wait_cmd == "close":
            append_event(root, {"event": "wait_close", "ref": args.ref, "note": args.note})
            print(f"Closed timely wait: {args.ref}")
    elif args.cmd == "status":
        state = materialize_state(read_events(root))
        if args.json:
            print(json.dumps(state, indent=2, ensure_ascii=False))
        else:
            print_human_status(state)

    return 0


if __name__ == "__main__":
    sys.exit(main())
