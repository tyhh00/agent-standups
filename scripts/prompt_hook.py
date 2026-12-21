#!/usr/bin/env python3
"""
Claude Code UserPromptSubmit hook for agent-standups v2.3.
- Ultra-fast read-only SQLite access (<10ms, zero write locks under parallel subagents)
- Tight activation threshold so trivial 1-step prompts get ZERO extra tokens
- Compact `work` mode (~45 tokens) vs full `standup` mode
- Unconditionally injects repo rejections and recent (7-day TTL) open loops so
  context compaction never drops non-git state and stale loops never haunt forever.
"""

import json
import re
import subprocess
import sys
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_DIR))
from ledger import find_root  # noqa: E402
from store import StandupStore, default_db_path  # noqa: E402

STANDUP_TRIGGER_RX = re.compile(
    r"\b(standup|stand-up|status update|status report|recap|summary|summarize|sign[- ]?off|hand[- ]?off|hand[- ]?waive|what did you|where are we|show me proof|visual proof|artifact|walkthrough|report back)\b",
    re.I,
)
WORK_TRIGGER_RX = re.compile(
    r"\b(fix|build|implement|refactor|redesign|create|deploy|migrate|integrate|debug|verify|component|endpoint|dashboard|empty state|modal|api|workflow|wave|branch|document)\b",
    re.I,
)
TRIVIAL_RX = re.compile(
    r"^(what is|what does|what http|how do i|define |explain |translate |hi|hello|thanks|ok|yes|no|push it|commit it|run tests?|check status)\b",
    re.I,
)


def current_branch(root: Path) -> str:
    try:
        return subprocess.check_output(
            ["git", "--no-optional-locks", "rev-parse", "--abbrev-ref", "HEAD"],
            cwd=str(root), stderr=subprocess.DEVNULL, text=True, timeout=3,
        ).strip()
    except Exception:
        return ""


def should_activate(prompt: str) -> str:
    p = (prompt or "").strip()
    if not p or len(p) < 12:
        return ""
    if STANDUP_TRIGGER_RX.search(p):
        return "standup"
    if len(p) < 90 and TRIVIAL_RX.search(p):
        return ""
    # Only activate work mode on genuinely multi-part / substantive tasks (skip quick 1-liners)
    if WORK_TRIGGER_RX.search(p) and (len(p) >= 65 or "\n" in p):
        return "work"
    return ""


def main() -> int:
    raw = sys.stdin.read().strip()
    if not raw:
        return 0
    try:
        payload = json.loads(raw)
    except Exception:
        return 0

    prompt = str(payload.get("prompt") or "")
    mode = should_activate(prompt)
    if not mode:
        return 0

    cwd = payload.get("cwd")
    root = find_root(cwd) if cwd else find_root()
    repo = str(root)
    branch = current_branch(root)

    ctx = {"has_session": False, "tasks": [], "session_open_loops": [], "open_loops": [], "active_waits": [], "repo_rejections": []}
    extra_recall = []
    try:
        store = StandupStore(default_db_path(), readonly=True)
        try:
            ctx = store.active_context(repo, branch=branch)
            hits = store.recall(repo, prompt, limit=2, kinds=["feedback", "inspire"])
            seen = set(ctx["repo_rejections"])
            for h in hits:
                if h["title"] not in seen:
                    extra_recall.append(f"- [{h['kind']}:{h['status']}] {h['title']}")
                    seen.add(h["title"])
        finally:
            store.close()
    except Exception:
        pass

    ledger_py = SCRIPT_DIR / "ledger.py"
    collect_py = SCRIPT_DIR / "collect_standup.py"
    render_py = SCRIPT_DIR / "render_standup_html.py"

    parts = [f"[agent-standups ({mode})]"]

    if ctx["repo_rejections"]:
        parts.append("Past rejected rules (must follow):")
        for rej in ctx["repo_rejections"]:
            parts.append(f"- {rej}")

    if extra_recall:
        parts.extend(extra_recall)

    # Work mode: only surface current-session open loops to stay compact; Standup mode: all 7-day open loops
    loops_to_show = ctx["open_loops"] if mode == "standup" else ctx["session_open_loops"]
    if loops_to_show:
        parts.append("Open loops from SQLite (do NOT drop):")
        for lp in loops_to_show:
            parts.append(f"- [{lp['ref']}] {lp['text']}")

    if ctx["active_waits"]:
        parts.append("Active waits:")
        for w in ctx["active_waits"]:
            parts.append(f"- [{w['ref']}] {w['what']} ({w['check_at']})")

    if mode == "work":
        init_hint = "do NOT pass `init`" if ctx["has_session"] else "include `\"init\":{...}`"
        parts.append(
            f"Finish ALL parts of the request first. If you render UI in a browser, save PNG to `.agent-standups/<name>.png` (`media`). "
            f"Log tasks/proofs/open loops in ONE call: `python3 \"{ledger_py}\" batch --json '{{...}}'` ({init_hint}; skip standup.html until asked)."
        )
    else:
        if ctx["has_session"] and ctx["tasks"]:
            parts.append(f"Tracked tasks (session #{ctx['session_id']}): " + ", ".join(f"{t['ref']}:{t['status']}={t['title']}" for t in ctx["tasks"][:8]))
        parts.extend([
            f"1. Save any UI screenshot to `.agent-standups/<name>.png` (`media`) and log remaining items via `python3 \"{ledger_py}\" batch --json '{{...}}'`.",
            f"2. Render Visual HTML (NEVER write STANDUP.md): `python3 \"{collect_py}\" | python3 \"{render_py}\" --state ... --summary ... --decision ...`.",
            "3. HARD CHAT LIMIT: Put ALL tables/diffs in `.agent-standups/standup.html`. Reply in <=5 short lines (State, Changed, Git/push reality, Decision/open loops, path).",
        ])

    print(json.dumps({
        "hookSpecificOutput": {
            "hookEventName": "UserPromptSubmit",
            "additionalContext": "\n".join(parts),
        }
    }))
    return 0


if __name__ == "__main__":
    sys.exit(main())
