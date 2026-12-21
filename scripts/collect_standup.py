#!/usr/bin/env python3
"""
Deterministic standup ground-truth collector for agent-standups v2.4.
- Uses `git --no-optional-locks` with 4s timeouts so read-only hooks NEVER race `.git/index.lock`
  during concurrent git add/commit operations.
- Runs git state collection ONCE (no duplicate subprocess forks).
- `--compact-note` (PreCompact hook) reads `cwd` from Claude Code stdin JSON, opens SQLite
  read-only, and always fails open (`exit 0`).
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
from ledger import find_root  # noqa: E402
from store import StandupStore, default_db_path, utc_now  # noqa: E402


def run_git(root: Path, args: List[str], timeout: float = 4.0) -> Optional[str]:
    try:
        out = subprocess.check_output(
            ["git", "--no-optional-locks", *args],
            cwd=str(root),
            stderr=subprocess.DEVNULL,
            text=True,
            timeout=timeout,
        )
        return out.strip()
    except Exception:
        return None


def collect_git_state(root: Path, since_iso: Optional[str]) -> Dict[str, Any]:
    if run_git(root, ["rev-parse", "--is-inside-work-tree"]) != "true":
        return {"is_git_repo": False}

    branch = run_git(root, ["rev-parse", "--abbrev-ref", "HEAD"]) or "detached"
    head_sha = run_git(root, ["rev-parse", "--short", "HEAD"]) or "none"
    upstream = run_git(root, ["rev-parse", "--abbrev-ref", "--symbolic-full-name", "@{u}"])

    ahead, behind = 0, 0
    if upstream and not upstream.startswith("-"):
        ab = run_git(root, ["rev-list", "--left-right", "--count", f"HEAD...{upstream}", "--"])
        if ab and len(ab.split()) == 2:
            ahead, behind = int(ab.split()[0]), int(ab.split()[1])

    porcelain = run_git(root, ["status", "--porcelain"]) or ""
    staged = unstaged = untracked = 0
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

    diff_stat = run_git(root, ["diff", "--stat", "HEAD"]) or run_git(root, ["diff", "--cached", "--stat"]) or ""
    diff_lines = diff_stat.splitlines()
    if len(diff_lines) > 20:
        diff_stat = "\n".join(diff_lines[:18] + [f"... (+{len(diff_lines) - 19} more files)", diff_lines[-1]])

    log_args = ["log", "-n", "8", "--pretty=format:%h %s (%cr)"]
    if since_iso:
        log_args.insert(1, f"--since={since_iso}")
    recent_commits = [c for c in (run_git(root, log_args) or "").splitlines() if c]
    if not recent_commits:
        if upstream and not upstream.startswith("-") and ahead > 0:
            recent_commits = [c for c in (run_git(root, ["log", "-n", "8", "--pretty=format:%h %s (%cr)", f"{upstream}..HEAD"]) or "").splitlines() if c]
        if not recent_commits:
            recent_commits = [c for c in (run_git(root, ["log", "-n", "3", "--pretty=format:%h %s (%cr)"]) or "").splitlines() if c]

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


def build_bundle(root: Path, db_path: Optional[Path] = None, readonly: bool = False) -> Dict[str, Any]:
    branch = run_git(root, ["rev-parse", "--abbrev-ref", "HEAD"]) or ""
    store = StandupStore(db_path or default_db_path(), readonly=readonly)
    try:
        state = store.materialize_state(str(root), branch=branch)
    finally:
        store.close()

    git = collect_git_state(root, state.get("session_started_at"))
    tasks = state["tasks"]
    pending_tasks = [t for t in tasks if t["status"] != "done"]
    done_tasks = [t for t in tasks if t["status"] == "done"]

    visual_proofs = [p for p in state["proofs"] if p["kind"] == "visual"]
    eng_proofs = [p for p in state["proofs"] if p["kind"] == "eng"]
    steps = state.get("steps") or []
    failing_proofs = [p for p in state["proofs"] if p["result"] == "fail"] + [s for s in steps if s.get("status") == "fail"]

    flags = {
        "ledger_missing": not state["initialized"],
        "has_pending_tasks": len(pending_tasks) > 0,
        "has_open_loops": len(state["open_loops"]) > 0,
        "has_active_waits": len(state["active_waits"]) > 0,
        "has_failing_proofs": len(failing_proofs) > 0,
        "visually_verified": len(visual_proofs) > 0 or any(s.get("media") for s in steps),
        "eng_verified": len(eng_proofs) > 0,
        "inspirations_checked": len(state["inspirations"]) > 0,
        "has_unpushed_commits": bool(git.get("unpushed_commits", 0) > 0),
        "has_uncommitted_changes": bool(
            git.get("staged_count", 0) + git.get("unstaged_count", 0) + git.get("untracked_count", 0) > 0
        ),
    }

    return {
        "collected_at": utc_now(),
        "root": str(root),
        "flags": flags,
        "telemetry": state.get("telemetry", {}),
        "ledger": {
            "session_id": state.get("session_id"),
            "goal": state["goal"],
            "scope": state["scope"],
            "session_started_at": state["session_started_at"],
            "session_updated_at": state.get("session_updated_at"),
            "tasks_done": done_tasks,
            "tasks_remaining": pending_tasks,
            "steps": steps[-15:],
            "inspirations": state["inspirations"][-10:],
            "visual_proofs": visual_proofs[-10:],
            "eng_proofs": eng_proofs[-15:],
            "gaps": state.get("gaps", [])[-15:],
            "open_loops": state["open_loops"],
            "active_waits": state["active_waits"],
            "deferred_tangents": state["deferred"][-15:],
            "history": state.get("history", [])[:10],
        },
        "git": git,
    }


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Collect deterministic standup ground-truth bundle.")
    parser.add_argument("--root", help="Explicit project root directory.")
    parser.add_argument("--db", help="Explicit SQLite DB path.")
    parser.add_argument("--compact-note", action="store_true", help="Emit a brief plain-text checkpoint for PreCompact hooks.")
    args = parser.parse_args(argv)

    if args.compact_note:
        try:
            cwd_hint = args.root
            if not cwd_hint and not sys.stdin.isatty():
                raw = sys.stdin.read().strip()
                if raw:
                    try:
                        cwd_hint = json.loads(raw).get("cwd")
                    except Exception:
                        cwd_hint = None
            root = find_root(cwd_hint)
            bundle = build_bundle(root, default_db_path(args.db) if args.db else None, readonly=True)
            l = bundle["ledger"]
            f = bundle["flags"]
            g = bundle["git"]
            if f["ledger_missing"]:
                return 0
            print(
                f"[agent-standups PreCompact] Session #{l['session_id']} ({l['goal']}) | "
                f"Tasks {len(l['tasks_done'])}/{len(l['tasks_done']) + len(l['tasks_remaining'])} | "
                f"Open loops: {len(l['open_loops'])} | Waits: {len(l['active_waits'])} | "
                f"Branch: {g.get('branch', 'n/a')} (unpushed={g.get('unpushed_commits', 0)}, dirty={f['has_uncommitted_changes']})."
            )
        except Exception:
            pass
        return 0

    root = find_root(args.root)
    bundle = build_bundle(root, default_db_path(args.db) if args.db else None, readonly=True)
    print(json.dumps(bundle, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
