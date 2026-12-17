#!/usr/bin/env python3
"""
Claude Code UserPromptSubmit hook for agent-standups v2.
1. Detects non-trivial engineering / UI / multi-step / standup / status prompts
   (skips trivial 1-line factual Q&A so it never adds noise or latency).
2. Queries local SQLite (FTS5 BM25 + 128-dim local n-gram vector recall, 0 API keys, <15ms)
   for relevant past human rejections, unresolved open loops, and saved inspirations.
3. Emits a compact directive guaranteeing reliable skill triggering even on lightweight models (Haiku/Flash)
   and instructing 1-call `ledger.py batch` logging to keep token overhead minimal.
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
    r"\b(fix|build|implement|refactor|redesign|create|add|deploy|migrate|integrate|debug|test|verify|update|component|endpoint|page|dashboard|empty state|modal|button|api|script|bug|workflow)\b",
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
    if WORK_TRIGGER_RX.search(p) and (len(p) >= 45 or "\n" in p or "," in p or " and " in p.lower()):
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

    recalled_lines = []
    try:
        store = StandupStore(default_db_path())
        try:
            hits = store.recall(repo, prompt, limit=4)
            for h in hits:
                tag = f"{h['kind']}:{h['status']}"
                recalled_lines.append(f"- [{tag}] {h['title']}")
        finally:
            store.close()
    except Exception:
        pass

    ledger_py = SCRIPT_DIR / "ledger.py"
    collect_py = SCRIPT_DIR / "collect_standup.py"
    render_py = SCRIPT_DIR / "render_standup_html.py"

    parts = [
        f"[agent-standups active ({mode})]",
        f"Scripts: `{ledger_py}`, `{collect_py}`, `{render_py}`.",
        "Required workflow (keep overhead minimal — use 1 batched JSON call, NOT 10 separate calls):",
        "1. Log goal/scope/tasks/inspirations/proofs/gaps/deferred in 1-2 calls via `python3 <ledger.py> batch --json '{...}'`.",
        "2. Distinguish proof levels honestly (`built` vs `wired` vs `verified-ui`) and log unconfirmed items under `gaps`.",
        "3. NEVER write STANDUP.md/REPORT.md. Generate `.agent-standups/standup.html` via `python3 <collect_py> | python3 <render_py> --state ... --summary ... --decision ...`.",
        "4. Keep your final chat reply to <=5 lines (State, Changed, Git reality, Decision needed, path to `.agent-standups/standup.html`).",
    ]
    if recalled_lines:
        parts.append("Recalled from local SQLite (past rejections / open loops / inspirations — do NOT repeat mistakes):")
        parts.extend(recalled_lines)

    out = {
        "hookSpecificOutput": {
            "hookEventName": "UserPromptSubmit",
            "additionalContext": "\n".join(parts),
        }
    }
    print(json.dumps(out))
    return 0


if __name__ == "__main__":
    sys.exit(main())
