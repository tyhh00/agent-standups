---
name: agent-standups
description: Local SQLite memory of past standup rejections/open loops, pre-flight inspiration and codebase-pattern lookup, timely async wait tracking, and visual HTML standups (never markdown files). Use when starting any multi-step engineering, UI/UX, product, or architecture task; tracking open loops, side-tasks, or deploy/CI waits; or reporting progress, recaps, or work ready for human sign-off. Do not use for trivial one-line factual Q&A.
license: MIT
metadata:
  author: tyhh00
  version: "2.4.0"
  repository: https://github.com/tyhh00/agent-standups
---

# Agent Standups

**Core Rule:** First-pass agent output has gaps about a third of the time, and in-context memory dies when chat compacts. Never report from memory, never guess UI/architecture without checking existing repo patterns + external inspirations, never burn blocking shell `sleep` loops, and **never write `.md` report files that nobody reads**—deliver standups as an **interactive visual HTML artifact** (or native in-product artifact) plus a **≤5-line chat verdict**.

Locate this skill's directory as `$SKILL_DIR` (the directory containing this `SKILL.md`). Zero external dependencies (`python3` stdlib `sqlite3` + `git`, zero API keys).

---

## Fast-Path Execution (Low Token Overhead)

Do **NOT** make 10 tiny shell calls to log items one by one. Use `ledger.py batch` to log state in **1–2 calls total**:

### 1. Start & Recall Past Rejections / Open Loops
Check what's carried over or previously rejected in this repo, then initialize the session:
```bash
python3 "$SKILL_DIR/scripts/ledger.py" recall "<short task keywords>"
python3 "$SKILL_DIR/scripts/ledger.py" init \
  --goal "<one-line user goal>" \
  --scope "<what is in scope; what NOT to touch>" \
  --tasks "task 1|task 2|task 3"
```
- State lives in local SQLite (`~/.agent-standups/standups.db`, zero API keys, FTS5 + local vector recall), never dirtying `git status`.
- **UI, Copy, Product, or Architecture tasks:** Check existing sibling files in the repo AND run 2 targeted external searches for inspirations before editing line 1 (see `references/preflight-inspiration.md`). Skip external search for purely mechanical bugfixes.

### 2. Work Cleanly (Scope Fence + No Blocking `sleep`)
- **Anti-sidetrack:** Never edit out-of-scope files unasked. Park unrelated bugs/cleanups in `deferred`.
- **Timely waits:** Never run blocking `sleep > 5` shell loops for deploys/CI/builds—use native wakeup/monitor tools and record the wait.
- **Built ≠ Wired ≠ Verified-UI:** If you only compiled or ran `curl`/unit tests, mark proof level `built` or `wired`—never claim `verified-ui` unless you watched it render.
- **Save what you see as you go:** Whenever you render UI in Chrome/Playwright, save a PNG screenshot into `.agent-standups/<name>.png` and pass `"media": ".agent-standups/<name>.png"` (or `"before.png|after.png"` for a side-by-side Before/After comparison) in `steps` (the renderer also auto-embeds any `.png`/`.jpg`/`.webp` inside `.agent-standups/`), and log everything in one batch call:
```bash
python3 "$SKILL_DIR/scripts/ledger.py" batch --json '{
  "inspire": [{"kind":"internal","source":"src/tokens.css","takeaway":"Monochrome dark tokens only"}],
  "tasks_done": [{"ref":"T1","note":"Fixed bug and added tests"}],
  "steps": [{"title":"Render empty state","did":"Opened page","saw":"Matches tokens","media":"shot.png","underneath":"200 OK (120ms)","status":"pass"}],
  "proofs": [{"kind":"eng","level":"wired","ref":"pytest","result":"pass","note":"14/14 passed"}],
  "gaps": [{"kind":"human-only","text":"External billing dashboard check"}],
  "loops": [{"text":"Not pushed to remote yet"}],
  "deferred": [{"text":"Legacy auth MD5 cleanup","reason":"Out of current scope"}]
}'
```

### 3. Deliver Visual HTML Standup + ≤5-Line Chat Verdict
**HARD BAN:** Never create `STANDUP.md`, `REPORT.md`, or `SUMMARY.md`.
Always collect live git + SQLite truth and render `.agent-standups/standup.html` (embeds screenshots inline, Current vs. History tabs, Approve/Reject buttons that save human feedback back to SQLite for future sessions):
```bash
python3 "$SKILL_DIR/scripts/collect_standup.py" | python3 "$SKILL_DIR/scripts/render_standup_html.py" \
  --state "READY FOR REVIEW" \
  --summary "<1-2 crisp plain-English sentences>" \
  --decision "<exact human sign-off or decision needed>"
```
*(If your harness supports native interactive HTML artifacts, you may also publish the rendered HTML there.)*

**Keep your final chat reply to ≤5 lines:**
```text
State: READY FOR REVIEW
Changed: <1 crisp sentence>
Git: <branch>, <N> unpushed, <clean | N dirty>
Decision needed: <exact hand-waive ask, or None>
Visual standup: .agent-standups/standup.html
```

---

## Automatic Enforcement via Claude Code Hooks (Recommended)

Relying on prompt descriptions alone misses triggers on fast models (our Haiku 5.5 A/B test measured 33% natural trigger rate without hooks vs. 100% with hooks). Bind all four lightweight hooks with one command:
```bash
bash "$SKILL_DIR/scripts/install_claude_hooks.sh" --scope project
```
Installs `UserPromptSubmit` (guaranteed trigger + automatic SQLite recall of past rejections & open loops), `PreCompact` (checkpoint before compaction), `PreToolUse` (`bash sleep` guard), and `Stop` (open-loop check). Supports `--scope user`, `--dry-run`, and `--uninstall`.
