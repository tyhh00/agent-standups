#!/usr/bin/env python3
"""
Claude Code UserPromptSubmit hook for agent-standups v2.1.
Splits cleanly into two modes so work turns stay fast & focused while standup turns
are always grounded, visual, and <=5 lines in chat:
  - mode="work": unconditionally injects active repo rejections/open loops + 1-line
    reminder to append to the active SQLite session via `ledger.py batch` (never re-init
    mid-sprint, never prematurely render standup.html).
  - mode="standup": unconditionally injects ALL active open loops, active waits, tracked
    tasks, and past rejections (never dropped by keyword mismatch after compaction!),
    and enforces `.agent-standups/standup.html` + <=5-line chat reply.
"""

import json
import re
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
    r"\b(fix|build|implement|refactor|redesign|create|add|deploy|migrate|integrate|debug|test|verify|update|component|endpoint|page|dashboard|empty state|modal|button|api|script|bug|workflow|wave|branch|commit|document)\b",
    re.I,
)
TRIVIAL_QA_RX = re.compile(
    r"^(what is|what does|what http|how do i spell|define |explain |translate |convert |hi|hello|thanks|ok|yes|no)\b",
    re.I,
)


def should_activate(prompt: str) -> str:
    p = (prompt or "").strip()
    if not p or len(p) < 12:
        return ""
    if STANDUP_TRIGGER_RX.search(p):
        return "standup"
    if len(p) < 90 and TRIVIAL_QA_RX.search(p) and not WORK_TRIGGER_RX.search(p):
        return ""
    if WORK_TRIGGER_RX.search(p) and (len(p) >= 35 or "\n" in p or "," in p or " and " in p.lower()):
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

    ctx = {"has_session": False, "tasks": [], "open_loops": [], "active_waits": [], "repo_rejections": []}
    extra_recall = []
    try:
        store = StandupStore(default_db_path())
        try:
            ctx = store.active_context(repo)
            hits = store.recall(repo, prompt, limit=3, kinds=["feedback", "inspire"])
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

    # Always inject repo-scoped past rejections unconditionally (never missed on wording!)
    if ctx["repo_rejections"]:
        parts.append("MANDATORY rules learned from past rejected standups in this repo:")
        for rej in ctx["repo_rejections"]:
            parts.append(f"- [rejected-rule] {rej}")

    if extra_recall:
        parts.append("Relevant past inspirations / rejections:")
        parts.extend(extra_recall)

    # Always inject active open loops & waits unconditionally (survives hard compaction!)
    if ctx["open_loops"]:
        parts.append("UNCLOSED OPEN LOOPS from SQLite (carry forward — do NOT drop):")
        for lp in ctx["open_loops"]:
            parts.append(f"- [{lp['ref']}] {lp['text']}")

    if ctx["active_waits"]:
        parts.append("ACTIVE TIMELY WAITS from SQLite:")
        for w in ctx["active_waits"]:
            parts.append(f"- [{w['ref']}] {w['what']} ({w['check_at']})")

    if mode == "work":
        if ctx["has_session"]:
            parts.append(
                f"Active SQLite session #{ctx['session_id']} exists (goal: {ctx['goal']}). "
                f"Finish ALL parts of the user's request first. If you render UI in a browser/Playwright, save a PNG screenshot to `.agent-standups/<name>.png` and pass `\"media\": \".agent-standups/<name>.png\"` in `steps`. "
                f"Then log what you did + any new open loops/proofs/deferred items in ONE call via `python3 \"{ledger_py}\" batch --json '{{...}}'` (do NOT pass `init`; do NOT render standup.html yet)."
            )
        else:
            parts.append(
                f"Finish ALL parts of the user's request first. If you render UI in a browser/Playwright, save a PNG screenshot to `.agent-standups/<name>.png` and pass `\"media\": \".agent-standups/<name>.png\"` in `steps`. "
                f"Then log goal/tasks/proofs/open loops/deferred items in ONE call via `python3 \"{ledger_py}\" batch --json '{{\"init\":{{...}}, ...}}'` (do NOT render standup.html unless asked)."
            )
    else:
        if ctx["has_session"] and ctx["tasks"]:
            parts.append(f"Tracked tasks in SQLite session #{ctx['session_id']}:")
            for t in ctx["tasks"]:
                parts.append(f"- [{t['ref']}:{t['status']}] {t['title']}")
        parts.extend([
            f"1. If you tested UI in a browser/Playwright, save a PNG screenshot to `.agent-standups/<name>.png` and include `\"media\": \".agent-standups/<name>.png\"` in `steps` (or `visual` proof).",
            f"2. Log remaining tasks/steps/proofs/gaps/loops via `python3 \"{ledger_py}\" batch --json '{{...}}'` (do NOT pass `init` if session exists).",
            f"3. Generate Visual HTML standup (NEVER write STANDUP.md/REPORT.md): `python3 \"{collect_py}\" | python3 \"{render_py}\" --state ... --summary ... --decision ...`.",
            "4. HARD CHAT LIMIT: Put ALL tables, diffs, and details inside `.agent-standups/standup.html`. Reply in chat with AT MOST 5 short lines (State, Changed, Git/push reality, Decision/open loops, path `.agent-standups/standup.html`).",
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
