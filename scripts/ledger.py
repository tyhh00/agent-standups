#!/usr/bin/env python3
"""
CLI interface for the local SQLite + FTS5 + n-gram vector work ledger (v2.5).
Hardened:
- `find_root()` always resolves git toplevel even when invoked from a monorepo subdirectory
- `ensure_git_exclude()` & `doctor` use `--git-common-dir` so git worktrees & submodules work cleanly
- `batch` executes inside ONE atomic SQLite transaction and tolerates string/dict shorthands
Zero external dependencies (Python 3 stdlib only).
"""

import argparse
import json
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

SCRIPT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_DIR))
from store import StandupStore, default_db_path  # noqa: E402

LEDGER_DIRNAME = ".agent-standups"


def run_git_ro(args: List[str], cwd: Optional[Path] = None) -> str:
    try:
        return subprocess.check_output(
            ["git", "--no-optional-locks", *args],
            cwd=str(cwd) if cwd else None,
            stderr=subprocess.DEVNULL,
            text=True,
            timeout=3,
        ).strip()
    except Exception:
        return ""


def find_root(start_dir: Optional[str] = None) -> Path:
    """Resolve git repo toplevel from start_dir (or cwd), falling back to resolved path if not in git."""
    base = Path(start_dir).expanduser().resolve() if start_dir else Path.cwd().resolve()
    if base.is_file():
        base = base.parent
    probe = base if base.exists() else Path.cwd().resolve()
    out = run_git_ro(["rev-parse", "--show-toplevel"], cwd=probe)
    if out:
        return Path(out).resolve()
    return base


def resolve_git_exclude_path(root: Path) -> Optional[Path]:
    """Return the active git info/exclude path (works for normal repos, worktrees, and submodules)."""
    common = run_git_ro(["rev-parse", "--git-common-dir"], cwd=root)
    if common:
        cpath = Path(common)
        if not cpath.is_absolute():
            cpath = (root / cpath).resolve()
        if cpath.is_dir():
            return cpath / "info" / "exclude"
    git_dir = root / ".git"
    if git_dir.is_dir():
        return git_dir / "info" / "exclude"
    return None


def ensure_git_exclude(root: Path) -> None:
    exclude = resolve_git_exclude_path(root)
    if not exclude:
        return
    try:
        exclude.parent.mkdir(parents=True, exist_ok=True)
        existing = exclude.read_text(encoding="utf-8") if exclude.exists() else ""
        entry = f"{LEDGER_DIRNAME}/"
        if entry not in existing.splitlines():
            sep = "" if (not existing or existing.endswith("\n")) else "\n"
            with exclude.open("a", encoding="utf-8") as f:
                f.write(f"{sep}# Local agent-standups artifacts\n{entry}\n")
    except Exception:
        pass


def print_human_status(state: Dict[str, Any]) -> None:
    if not state["initialized"]:
        print("No active session in SQLite store. Run: ledger.py init --goal '...'")
        return
    print(f"Session #{state['session_id']} | Goal: {state['goal']}")
    if state["scope"]:
        print(f"Scope: {state['scope']}")
    print(f"Since: {state['session_started_at']} ({state['event_count']} items)")

    if state["tasks"]:
        done = sum(1 for t in state["tasks"] if t["status"] == "done")
        print(f"\nTasks ({done}/{len(state['tasks'])} done):")
        for t in state["tasks"]:
            mark = "x" if t["status"] == "done" else ("!" if t["status"] == "blocked" else " ")
            note = f" — {t['note']}" if t["note"] else ""
            print(f"  [{mark}] {t['id']}: {t['title']}{note}")
    if state["steps"]:
        print(f"\nJourney Steps ({len(state['steps'])}):")
        for s in state["steps"]:
            print(f"  - {s['id']} [{s['status']}] {s['title']}: {s['saw'] or s['did']}")
    if state["inspirations"]:
        print(f"\nInspirations & Patterns ({len(state['inspirations'])}):")
        for i in state["inspirations"]:
            print(f"  - [{i['kind']}] {i['source']}: {i['takeaway']}")
    if state["proofs"]:
        print(f"\nProofs ({len(state['proofs'])}):")
        for pr in state["proofs"]:
            note = f" — {pr['note']}" if pr["note"] else ""
            print(f"  - [{pr['kind']}:{pr['result']}|{pr['level']}] {pr['ref']}{note}")
    if state["gaps"]:
        print(f"\nHonest Gaps ({len(state['gaps'])}):")
        for g in state["gaps"]:
            print(f"  - {g['id']} [{g['kind']}]: {g['text']}")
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


def current_branch(root: Path) -> str:
    return run_git_ro(["rev-parse", "--abbrev-ref", "HEAD"], cwd=root)


def apply_batch(store: StandupStore, repo: str, payload: Dict[str, Any], branch: str = "") -> Dict[str, int]:
    """Apply a structured batch of events atomically inside one SQLite transaction."""
    if not isinstance(payload, dict):
        raise ValueError("Batch payload must be a JSON object.")
    counts = {"init": 0, "tasks": 0, "inspire": 0, "steps": 0, "proofs": 0, "gaps": 0, "loops": 0, "deferred": 0, "waits": 0}
    with store.transaction():
        if isinstance(payload.get("init"), dict):
            ini = payload["init"]
            tasks = ini.get("tasks") or []
            if isinstance(tasks, str):
                tasks = [x.strip() for x in tasks.split("|") if x.strip()]
            store.start_session(repo, str(ini.get("goal") or "Session"), str(ini.get("scope") or ""), tasks, branch=branch)
            counts["init"] += 1
        for t in payload.get("tasks_done") or []:
            if isinstance(t, str):
                store.update_task(repo, t, "done", branch=branch)
            elif isinstance(t, dict):
                store.update_task(repo, str(t.get("ref") or t.get("title") or ""), str(t.get("status") or "done"), str(t.get("note") or ""), branch=branch)
            else:
                continue
            counts["tasks"] += 1
        for ins in payload.get("inspire") or []:
            if isinstance(ins, str):
                store.add_inspire(repo, "internal", ins, ins, branch=branch)
            elif isinstance(ins, dict):
                store.add_inspire(repo, str(ins.get("kind") or "internal"), str(ins.get("source") or ""), str(ins.get("takeaway") or ""), branch=branch)
            else:
                continue
            counts["inspire"] += 1
        for st in payload.get("steps") or []:
            if isinstance(st, str):
                store.upsert_step(repo, title=st, branch=branch)
            elif isinstance(st, dict):
                w_ms = st.get("wait_ms")
                try:
                    w_ms = int(w_ms) if w_ms is not None else None
                except (ValueError, TypeError):
                    w_ms = None
                store.upsert_step(
                    repo,
                    title=str(st.get("title") or "Step"),
                    did=str(st.get("did") or ""),
                    saw=str(st.get("saw") or ""),
                    media=str(st.get("media") or ""),
                    underneath=str(st.get("underneath") or ""),
                    choice=str(st.get("choice") or ""),
                    wait_ms=w_ms,
                    status=str(st.get("status") or "pass"),
                    branch=branch,
                )
            else:
                continue
            counts["steps"] += 1
        for pr in payload.get("proofs") or []:
            if isinstance(pr, str):
                store.add_proof(repo, kind="eng", ref=pr, branch=branch)
            elif isinstance(pr, dict):
                store.add_proof(
                    repo,
                    kind=str(pr.get("kind") or "eng"),
                    ref=str(pr.get("ref") or ""),
                    result=str(pr.get("result") or "pass"),
                    level=str(pr.get("level") or ""),
                    note=str(pr.get("note") or ""),
                    branch=branch,
                )
            else:
                continue
            counts["proofs"] += 1
        for g in payload.get("gaps") or []:
            if isinstance(g, str):
                store.add_gap(repo, "untested", g, branch=branch)
            elif isinstance(g, dict):
                store.add_gap(repo, str(g.get("kind") or "untested"), str(g.get("text") or ""), branch=branch)
            else:
                continue
            counts["gaps"] += 1
        for lp in payload.get("loops") or []:
            if isinstance(lp, str):
                store.add_loop(repo, lp, branch=branch)
            elif isinstance(lp, dict):
                if lp.get("close"):
                    store.close_loop(repo, str(lp["close"]), str(lp.get("note") or ""))
                else:
                    store.add_loop(repo, str(lp.get("text") or ""), branch=branch)
            else:
                continue
            counts["loops"] += 1
        for d in payload.get("deferred") or []:
            if isinstance(d, str):
                store.add_defer(repo, d, branch=branch)
            elif isinstance(d, dict):
                store.add_defer(repo, str(d.get("text") or ""), str(d.get("reason") or "Out of current scope"), branch=branch)
            else:
                continue
            counts["deferred"] += 1
        for w in payload.get("waits") or []:
            if isinstance(w, str):
                store.add_wait(repo, w, branch=branch)
            elif isinstance(w, dict):
                if w.get("close"):
                    store.close_wait(repo, str(w["close"]), str(w.get("note") or ""))
                else:
                    store.add_wait(repo, str(w.get("what") or ""), str(w.get("check_at") or ""), str(w.get("mechanism") or "wakeup"), branch=branch)
            else:
                continue
            counts["waits"] += 1
    return counts


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Local SQLite + FTS5 work ledger for agent-standups.")
    p.add_argument("--root", help="Explicit project root directory.")
    p.add_argument("--db", help="Explicit SQLite DB path (default ~/.agent-standups/standups.db).")
    sub = p.add_subparsers(dest="cmd", required=True)

    p_init = sub.add_parser("init", help="Start a new session (previous session moves to History).")
    p_init.add_argument("--goal", required=True)
    p_init.add_argument("--scope", default="")
    p_init.add_argument("--tasks", default="", help="Pipe-separated tasks: 't1|t2|t3'.")

    p_batch = sub.add_parser("batch", help="Log multiple ledger entries atomically in 1 call from JSON arg or stdin.")
    p_batch.add_argument("--json", dest="json_str", default="", help="JSON batch payload (or pipe via stdin).")

    p_task = sub.add_parser("task", help="Add or update a task.")
    tsub = p_task.add_subparsers(dest="task_cmd", required=True)
    tsub.add_parser("add").add_argument("title")
    p_td = tsub.add_parser("done")
    p_td.add_argument("ref")
    p_td.add_argument("--note", default="")
    p_ts = tsub.add_parser("status")
    p_ts.add_argument("ref")
    p_ts.add_argument("status", choices=["pending", "in_progress", "done", "blocked"])
    p_ts.add_argument("--note", default="")

    p_ins = sub.add_parser("inspire", help="Log an existing codebase pattern or external inspiration.")
    p_ins.add_argument("--kind", choices=["internal", "external"], required=True)
    p_ins.add_argument("--source", required=True)
    p_ins.add_argument("--takeaway", required=True)

    p_st = sub.add_parser("step", help="Capture a real user-journey step.")
    p_st.add_argument("--title", required=True)
    p_st.add_argument("--did", default="")
    p_st.add_argument("--saw", default="")
    p_st.add_argument("--media", default="")
    p_st.add_argument("--underneath", default="")
    p_st.add_argument("--choice", default="")
    p_st.add_argument("--wait-ms", type=int, default=None)
    p_st.add_argument("--status", choices=["pass", "rough", "fail", "untested"], default="pass")

    p_pr = sub.add_parser("proof", help="Log verification proof (built / wired / verified-ui).")
    p_pr.add_argument("--kind", choices=["visual", "eng"], required=True)
    p_pr.add_argument("--level", choices=["built", "wired", "verified-ui"], default="")
    p_pr.add_argument("--ref", required=True)
    p_pr.add_argument("--result", choices=["pass", "fail", "info"], default="pass")
    p_pr.add_argument("--note", default="")

    p_gap = sub.add_parser("gap", help="Log an honest verification gap.")
    p_gap.add_argument("--kind", choices=["human-only", "untested"], default="untested")
    p_gap.add_argument("text")

    p_lp = sub.add_parser("loop", help="Open or close an open loop.")
    lsub = p_lp.add_subparsers(dest="loop_cmd", required=True)
    lsub.add_parser("add").add_argument("text")
    p_lc = lsub.add_parser("close")
    p_lc.add_argument("ref")
    p_lc.add_argument("--note", default="")
    p_lcl = lsub.add_parser("clear", help="Close all open loops/waits (or only those older than --days N).")
    p_lcl.add_argument("--days", type=int, default=0)

    p_df = sub.add_parser("defer", help="Park an out-of-scope tangent.")
    p_df.add_argument("text")
    p_df.add_argument("--reason", default="Out of current scope")

    p_wt = sub.add_parser("wait", help="Track a timely/async wait.")
    wsub = p_wt.add_subparsers(dest="wait_cmd", required=True)
    p_wa = wsub.add_parser("add")
    p_wa.add_argument("--what", required=True)
    p_wa.add_argument("--check-at", default="")
    p_wa.add_argument("--mechanism", choices=["wakeup", "monitor", "cron", "manual"], default="wakeup")
    p_wc = wsub.add_parser("close")
    p_wc.add_argument("ref")
    p_wc.add_argument("--note", default="")

    p_fb = sub.add_parser("feedback", help="Record human standup verdict (approved|rejected) so future runs learn.")
    p_fb.add_argument("--verdict", choices=["approved", "rejected"], required=True)
    p_fb.add_argument("--note", required=True, help="Why it was approved or rejected.")

    p_rc = sub.add_parser("recall", help="Hybrid FTS5 + local vector recall of past rejections, open loops, and inspirations.")
    p_rc.add_argument("query")
    p_rc.add_argument("--limit", type=int, default=5)
    p_rc.add_argument("--global", dest="include_global", action="store_true", help="Also search feedback/inspirations from other repos.")
    p_rc.add_argument("--json", action="store_true")

    p_status = sub.add_parser("status", help="Show current session state.")
    p_status.add_argument("--json", action="store_true")

    sub.add_parser("stats", help="Show local self-audit telemetry from SQLite.")
    sub.add_parser("doctor", help="Verify SQLite DB, FTS5, git exclude, and Claude Code hook setup (read-only check).")
    return p


def main(argv: Optional[List[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    root = find_root(args.root)
    repo = str(root)
    branch = current_branch(root)
    is_readonly = args.cmd in ("status", "stats", "doctor", "recall")
    if not is_readonly:
        ensure_git_exclude(root)

    store = StandupStore(default_db_path(args.db), readonly=is_readonly)
    try:
        if args.cmd == "init":
            tasks = [t.strip() for t in args.tasks.split("|") if t.strip()] if args.tasks else []
            sid = store.start_session(repo, args.goal, args.scope, tasks, branch=branch)
            print(f"Initialized session #{sid} ({len(tasks)} tasks, branch={branch or 'none'}) in {store.db_path}")
        elif args.cmd == "batch":
            raw = args.json_str.strip() if args.json_str else sys.stdin.read().strip()
            if not raw:
                print("Error: empty batch JSON payload.", file=sys.stderr)
                return 1
            try:
                payload = json.loads(raw)
                counts = apply_batch(store, repo, payload, branch=branch)
            except (json.JSONDecodeError, ValueError) as exc:
                print(f"Error: invalid batch JSON ({exc}).", file=sys.stderr)
                return 1
            print(f"Batch applied: {json.dumps(counts)}")
        elif args.cmd == "task":
            if args.task_cmd == "add":
                ref = store.add_task(repo, args.title, branch=branch)
                print(f"Added {ref}: {args.title}")
            elif args.task_cmd == "done":
                ref = store.update_task(repo, args.ref, "done", args.note, branch=branch)
                print(f"Marked done: {ref}")
            elif args.task_cmd == "status":
                ref = store.update_task(repo, args.ref, args.status, args.note, branch=branch)
                print(f"Updated {ref} -> {args.status}")
        elif args.cmd == "inspire":
            store.add_inspire(repo, args.kind, args.source, args.takeaway, branch=branch)
            print(f"Logged {args.kind} inspiration: {args.source}")
        elif args.cmd == "step":
            ref = store.upsert_step(repo, args.title, args.did, args.saw, args.media, args.underneath, args.choice, args.wait_ms, args.status, branch=branch)
            print(f"Logged step {ref} [{args.status}]: {args.title}")
        elif args.cmd == "proof":
            store.add_proof(repo, args.kind, args.ref, args.result, args.level, args.note, branch=branch)
            print(f"Logged {args.kind} proof ({args.result}): {args.ref}")
        elif args.cmd == "gap":
            ref = store.add_gap(repo, args.kind, args.text, branch=branch)
            print(f"Logged gap {ref} [{args.kind}]: {args.text}")
        elif args.cmd == "loop":
            if args.loop_cmd == "add":
                ref = store.add_loop(repo, args.text, branch=branch)
                print(f"Opened loop {ref}: {args.text}")
            elif args.loop_cmd == "close":
                ref = store.close_loop(repo, args.ref, args.note)
                print(f"Closed loop: {ref or 'not found'}")
            elif args.loop_cmd == "clear":
                n = store.clear_stale_loops(repo, older_than_days=args.days)
                print(f"Cleared {n} open loop(s)/wait(s).")
        elif args.cmd == "defer":
            store.add_defer(repo, args.text, args.reason, branch=branch)
            print(f"Deferred tangent: {args.text}")
        elif args.cmd == "wait":
            if args.wait_cmd == "add":
                ref = store.add_wait(repo, args.what, args.check_at, args.mechanism, branch=branch)
                print(f"Logged wait {ref} [{args.mechanism}]: {args.what}")
            elif args.wait_cmd == "close":
                ref = store.close_wait(repo, args.ref, args.note)
                print(f"Closed wait: {ref or 'not found'}")
        elif args.cmd == "feedback":
            store.add_feedback(repo, args.verdict, args.note, branch=branch)
            print(f"Saved human feedback [{args.verdict}]: {args.note}")
        elif args.cmd == "recall":
            hits = store.recall(repo, args.query, limit=args.limit, include_global=args.include_global)
            if args.json:
                print(json.dumps(hits, indent=2, ensure_ascii=False))
            elif not hits:
                print("No matching past items.")
            else:
                for h in hits:
                    print(f"[{h['kind']}:{h['status']} score={h['score']}] {h['title']} {('(' + h['source'] + ')') if h['source'] else ''}")
        elif args.cmd == "status":
            state = store.materialize_state(repo, branch=branch)
            if args.json:
                print(json.dumps(state, indent=2, ensure_ascii=False))
            else:
                print_human_status(state)
        elif args.cmd == "stats":
            print(json.dumps(store.telemetry(repo), indent=2))
        elif args.cmd == "doctor":
            telem = store.telemetry(repo)
            proj_hooks = root / ".claude" / "settings.local.json"
            user_hooks = Path.home() / ".claude" / "settings.json"
            excl = resolve_git_exclude_path(root)
            def check_hooks(p: Path) -> List[str]:
                if not p.exists():
                    return []
                try:
                    h = json.loads(p.read_text(encoding="utf-8")).get("hooks") or {}
                    return [k for k, v in h.items() if "agent-standups" in json.dumps(v) and any(s in json.dumps(v) for s in ("prompt_hook.py", "collect_standup.py", "check_bash_sleep.py", "stop_open_loop_check.py"))]
                except Exception:
                    return []
            report = {
                "repo_root": repo,
                "branch": branch or "none",
                "db_path": telem["db_path"],
                "db_exists": Path(telem["db_path"]).exists(),
                "fts5_enabled": telem["fts5_enabled"],
                "git_exclude_configured": bool(excl and excl.exists() and f"{LEDGER_DIRNAME}/" in excl.read_text(errors="replace")),
                "project_hooks_active": check_hooks(proj_hooks),
                "user_hooks_active": check_hooks(user_hooks),
                "sessions_in_repo": telem["total_sessions"],
                "rejections_learned": telem["rejections"],
                "open_loops_total": telem["open_loops_total"],
            }
            print(json.dumps(report, indent=2))
    finally:
        store.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
