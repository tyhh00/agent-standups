#!/usr/bin/env python3
"""
Deterministic standup ground-truth collector for agent-standups.
Combines .agent-standups/ledger.jsonl with live git state (branch, push delta, diffstat, commits)
into a compact JSON bundle (<4 KB) for a fresh lightweight standup subagent.
Zero external dependencies (Python 3 stdlib + git).
"""

import argparse
import json
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

SCRIPT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_DIR))
from ledger import find_root, materialize_state, read_events, utc_now  # noqa: E402


def run_git(root: Path, args: List[str]) -> Optional[str]:
    try:
        out = subprocess.check_output(
            ["git", *args],
            cwd=str(root),
            stderr=subprocess.DEVNULL,
            text=True,
        )
        return out.strip()
    except Exception:
        return None


def collect_git_state(root: Path, since_iso: Optional[str]) -> Dict[str, Any]:
    inside = run_git(root, ["rev-parse", "--is-inside-work-tree"])
    if inside != "true":
        return {"is_git_repo": False}

    branch = run_git(root, ["rev-parse", "--abbrev-ref", "HEAD"]) or "detached"
    head_sha = run_git(root, ["rev-parse", "--short", "HEAD"]) or "none"
    upstream = run_git(root, ["rev-parse", "--abbrev-ref", "--symbolic-full-name", "@{u}"])

    ahead = 0
    behind = 0
    if upstream:
        ab = run_git(root, ["rev-list", "--left-right", "--count", f"HEAD...{upstream}"])
        if ab and len(ab.split()) == 2:
            ahead, behind = int(ab.split()[0]), int(ab.split()[1])

    porcelain = run_git(root, ["status", "--porcelain"]) or ""
    staged = 0
    unstaged = 0
    untracked = 0
    dirty_files: List[str] = []
    for line in porcelain.splitlines():
        if not line:
            continue
        code = line[:2]
        fp = line[3:].strip()
        if code == "??":
            untracked += 1
        else:
            if code[0] != " ":
                staged += 1
            if code[1] != " ":
                unstaged += 1
        if len(dirty_files) < 25:
            dirty_files.append(f"{code.strip()} {fp}")

    diff_stat = run_git(root, ["diff", "--stat", "HEAD"]) or ""
    if not diff_stat:
        diff_stat = run_git(root, ["diff", "--cached", "--stat"]) or ""
    diff_lines = diff_stat.splitlines()
    if len(diff_lines) > 20:
        diff_stat = "\n".join(diff_lines[:18] + [f"... (+{len(diff_lines) - 19} more files)", diff_lines[-1]])

    log_args = ["log", "-n", "8", "--pretty=format:%h %s (%cr)"]
    if since_iso:
        log_args.insert(1, f"--since={since_iso}")
    recent_commits_raw = run_git(root, log_args) or ""
    recent_commits = [c for c in recent_commits_raw.splitlines() if c]

    return {
        "is_git_repo": True,
        "branch": branch,
        "head": head_sha,
        "upstream": upstream,
        "unpushed_commits": ahead,
        "behind_upstream": behind,
        "staged_count": staged,
        "unstaged_count": unstaged,
        "untracked_count": untracked,
        "dirty_files": dirty_files,
        "diff_stat": diff_stat,
        "recent_commits": recent_commits,
    }


def build_bundle(root: Path) -> Dict[str, Any]:
    events = read_events(root)
    state = materialize_state(events)
    git = collect_git_state(root, state.get("session_started_at"))

    tasks = state["tasks"]
    pending_tasks = [t for t in tasks if t["status"] != "done"]
    done_tasks = [t for t in tasks if t["status"] == "done"]

    visual_proofs = [p for p in state["proofs"] if p["kind"] == "visual"]
    eng_proofs = [p for p in state["proofs"] if p["kind"] == "eng"]
    failing_proofs = [p for p in state["proofs"] if p["result"] == "fail"]

    prior_internal = [p for p in state["prior_art"] if p["kind"] == "internal"]
    prior_external = [p for p in state["prior_art"] if p["kind"] == "external"]

    flags = {
        "ledger_missing": not state["initialized"],
        "has_pending_tasks": len(pending_tasks) > 0,
        "has_open_loops": len(state["open_loops"]) > 0,
        "has_active_waits": len(state["active_waits"]) > 0,
        "has_failing_proofs": len(failing_proofs) > 0,
        "visually_verified": len(visual_proofs) > 0,
        "eng_verified": len(eng_proofs) > 0,
        "prior_art_checked": (len(prior_internal) + len(prior_external)) > 0,
        "has_unpushed_commits": bool(git.get("unpushed_commits", 0) > 0),
        "has_uncommitted_changes": bool(
            git.get("staged_count", 0) + git.get("unstaged_count", 0) + git.get("untracked_count", 0) > 0
        ),
    }

    return {
        "collected_at": utc_now(),
        "root": str(root),
        "flags": flags,
        "ledger": {
            "goal": state["goal"],
            "scope": state["scope"],
            "session_started_at": state["session_started_at"],
            "tasks_done": done_tasks,
            "tasks_remaining": pending_tasks,
            "prior_art": state["prior_art"][-10:],
            "visual_proofs": visual_proofs[-10:],
            "eng_proofs": eng_proofs[-15:],
            "open_loops": state["open_loops"],
            "active_waits": state["active_waits"],
            "deferred_tangents": state["deferred"][-15:],
        },
        "git": git,
    }


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Collect deterministic standup ground-truth bundle.")
    parser.add_argument("--root", help="Explicit project root directory.")
    parser.add_argument("--compact-note", action="store_true", help="Emit a brief plain-text checkpoint for PreCompact hooks.")
    args = parser.parse_args(argv)

    root = find_root(args.root)
    bundle = build_bundle(root)

    if args.compact_note:
        l = bundle["ledger"]
        f = bundle["flags"]
        g = bundle["git"]
        if f["ledger_missing"]:
            print("[agent-standups PreCompact] No active ledger found. If mid-task, run ledger.py init before continuing.")
            return 0
        print(
            f"[agent-standups PreCompact Checkpoint] Goal: {l['goal']} | "
            f"Tasks: {len(l['tasks_done'])} done / {len(l['tasks_remaining'])} remaining | "
            f"Open loops: {len(l['open_loops'])} | Active waits: {len(l['active_waits'])} | "
            f"Branch: {g.get('branch', 'n/a')} (unpushed={g.get('unpushed_commits', 0)}, dirty={f['has_uncommitted_changes']}). "
            f"Resume from .agent-standups/ledger.jsonl after compaction."
        )
        return 0

    print(json.dumps(bundle, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
