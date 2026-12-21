#!/usr/bin/env python3
"""
Claude Code UserPromptSubmit hook for agent-standups v2.5.
Hardened:
- Always resolves git toplevel via find_root(cwd) (no monorepo subdirectory split-brain)
- Strictly single-repo recall (zero cross-repo leakage between unrelated projects)
- Strict branch-isolated session lookup (zero branch bleed)
- Single-line sanitization + length caps so SQLite notes can never bloat or inject prompts
- True read-only SQLite access (<10ms, zero write locks, always exits 0).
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
    r"\b(fix|build|implement|refactor|redesign|create|deploy|migrate|integrate|debug|verify|add|update|ship|wire|component|endpoint|dashboard|empty state|modal|api|workflow|wave|branch)\b",
    re.I,
)
PURE_QUESTION_RX = re.compile(
    r"^(what is|what does|what http|why does|why is|how do i|how does|define |explain |describe |tell me |can you explain |translate |hi|hello|thanks|ok|yes|no|push it|commit it|run tests?|check status)\b",
    re.I,
)


def clean_line(text: str, max_len: int = 160) -> str:
    s = re.sub(r"[\r\n\t]+", " ", str(text or "")).strip()
    s = re.sub(r"\s{2,}", " ", s)
    return (s[: max_len - 1] + "…") if len(s) > max_len else s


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
    if len(p) < 200 and PURE_QUESTION_RX.search(p) and not re.search(r"\b(fix|build|implement|refactor|create|update|add|edit|change|write)\b", p, re.I):
        return ""
    if WORK_TRIGGER_RX.search(p) and (len(p) >= 28 or "\n" in p):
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
    root = find_root(cwd)
    repo = str(root)
    branch = current_branch(root)

    ctx = {"has_session": False, "tasks": [], "session_open_loops": [], "open_loops": [], "active_waits": [], "repo_rejections": []}
    extra_recall = []
    try:
        store = StandupStore(default_db_path(), readonly=True)
        try:
            ctx = store.active_context(repo, branch=branch)
            hits = store.recall(repo, prompt, limit=2, kinds=["feedback", "inspire"], include_global=False)
            seen = set(ctx["repo_rejections"])
            for h in hits:
                if h["title"] not in seen:
                    extra_recall.append(f"- [{h['kind']}:{h['status']}] {clean_line(h['title'])}")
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
        for rej in ctx["repo_rejections"][:4]:
            parts.append(f"- {clean_line(rej)}")

    if extra_recall:
        parts.extend(extra_recall[:2])

    loops_to_show = ctx["open_loops"] if mode == "standup" else ctx["session_open_loops"]
    if loops_to_show:
        parts.append("Open loops from SQLite (do NOT drop):")
        for lp in loops_to_show[:6]:
            parts.append(f"- [{lp['ref']}] {clean_line(lp['text'])}")

    if ctx["active_waits"]:
        parts.append("Active waits:")
        for w in ctx["active_waits"][:4]:
            parts.append(f"- [{w['ref']}] {clean_line(w['what'])} ({clean_line(w['check_at'], 60)})")

    if mode == "work":
        init_hint = "do NOT pass `init`" if ctx["has_session"] else "include `\"init\":{...}`"
        parts.append(
            f"Finish ALL parts of the request first. If you render UI in a browser, save PNG to `.agent-standups/<name>.png` (`media`). "
            f"Log tasks/proofs/open loops in ONE call: `python3 \"{ledger_py}\" batch --json '{{...}}'` ({init_hint}; skip standup.html until asked)."
        )
    else:
        if ctx["has_session"] and ctx["tasks"]:
            t_summary = ", ".join(f"{t['ref']}:{t['status']}={clean_line(t['title'], 50)}" for t in ctx["tasks"][:8])
            parts.append(f"Tracked tasks (session #{ctx['session_id']}): {t_summary}")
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
