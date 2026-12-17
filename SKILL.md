---
name: agent-standups
description: Proactive task ledger, pre-flight prior-art research, timely async wait tracking, and dedicated lightweight subagent standups (succinct verdict + visual proof + engineering proof). Use when starting any multi-step engineering, UI/UX, product, or architecture task; when tracking open loops, side-tasks, or deploy/CI waits; or whenever reporting progress, writing a recap/summary/artifact, or handing off work for human sign-off. Do not use for trivial one-line factual Q&A.
license: MIT
metadata:
  author: tyhh00
  version: "1.0.0"
  repository: https://github.com/tyhh00/agent-standups
---

# Agent Standups

**Operating Principle:** First-pass agent output is inadequate roughly one-third of the time, and in-context memory degrades silently across compactions. Never report from memory, never guess design/architecture without checking prior art, never block on shell `sleep` loops, and never expect a human to verify work by wading through a wall of text.

This skill enforces a **3-stage closed loop** backed by deterministic scripts in `scripts/`:
1. **Pre-Flight Scope Fence & Prior-Art Check** — lock tasks on disk and inspect internal + external references before building.
2. **Live Append-Only Ledger & Timely Queue** — log changes, proofs, open loops, deferred tangents, and async waits *as they happen*.
3. **Lightweight Standup Subagent** — delegate status updates, recaps, and completion handoffs to a fresh lightweight subagent fed by a deterministic ground-truth bundle (`scripts/collect_standup.py`).

Locate this skill's directory as `$SKILL_DIR` (the directory containing this `SKILL.md`). All scripts require only Python 3 stdlib and `git`.

---

## Stage 1 — Pre-Flight Scope Fence & Prior-Art Check

Run this at the start of any non-trivial task (3+ steps, multiple asks, UI/UX, copy, product, or architecture work):

### 1.1 Initialize the Compaction-Proof Ledger
```bash
python3 "$SKILL_DIR/scripts/ledger.py" init \
  --goal "<one-line user goal>" \
  --scope "<what is in scope; what NOT to touch>" \
  --tasks "task 1|task 2|task 3"
```
- Writes append-only JSONL to `.agent-standups/ledger.jsonl` and automatically excludes `.agent-standups/` in `.git/info/exclude` so working trees stay clean.
- If a ledger already exists for an ongoing task in this repo, inspect it first with `ledger.py status` instead of overwriting it.

### 1.2 Mandatory 60-Second Prior-Art Check (UI, Copy, Product, Architecture)
Before writing line 1 of code on any design, UI/UX, copy, landing page, or architecture task, do **both** checks (see `references/preflight-inspiration.md` for detailed queries):
1. **Internal Prior Art:** Inspect existing sibling pages, components, design tokens, or conventions already in the repository. Never invent a conflicting visual or API pattern when one exists.
2. **External Prior Art:** Run 2 targeted web/reference searches for best-in-class implementations or industry benchmarks rather than coding purely from training priors.
3. Log takeaways to the ledger so they survive compaction:
```bash
python3 "$SKILL_DIR/scripts/ledger.py" prior-art \
  --kind internal --source "src/components/Card.tsx" --takeaway "Uses 8px radius, zinc-900 border, no colored pills"
python3 "$SKILL_DIR/scripts/ledger.py" prior-art \
  --kind external --source "<url or reference>" --takeaway "<concrete pattern adopted>"
```
*(Skip external search for purely mechanical bugfixes, renames, or isolated test fixes where speed matters more than exploration.)*

---

## Stage 2 — Live Ledger, Anti-Sidetrack & Timely Waits

Update the ledger **incrementally as work happens**—never retroactively from memory at the end:

```bash
# Mark a tracked task done
python3 "$SKILL_DIR/scripts/ledger.py" task done "<id or substring>" --note "<what actually changed>"

# Log real verification proof (visual or engineering)
python3 "$SKILL_DIR/scripts/ledger.py" proof --kind visual --ref "path/or/url" --result pass --note "Checked mobile + desktop render"
python3 "$SKILL_DIR/scripts/ledger.py" proof --kind eng --ref "pytest tests/api" --result pass --note "42 passed, 0 failed"

# Track open loops and close them explicitly
python3 "$SKILL_DIR/scripts/ledger.py" loop add "Production migration not yet applied"
python3 "$SKILL_DIR/scripts/ledger.py" loop close "Production migration" --note "Applied rev 0042"
```

### Anti-Sidetrack Rule (Scope Fence)
If you notice an unrelated bug, cleanup, eval suite, or refactor outside `--scope`:
- **Do NOT edit out-of-scope files unasked.**
- Park it in the ledger so the standup surfaces it cleanly for user approval:
```bash
python3 "$SKILL_DIR/scripts/ledger.py" defer "Refactor legacy auth middleware" --reason "Out of scope for current PR"
```

### Timely / Async Wait Rule (No Blocking `sleep` Loops)
- **Never** run blocking `sleep > 5` shell loops to poll deploys, CI, builds, or background processes.
- Use your harness's native wakeup, monitor, timer, or cron primitive (e.g., `ScheduleWakeup`, `Monitor`, `schedule`), and record the wait in the ledger:
```bash
python3 "$SKILL_DIR/scripts/ledger.py" wait add --what "Staging deploy rollout" --check-at "+3m" --mechanism wakeup
# When resolved:
python3 "$SKILL_DIR/scripts/ledger.py" wait close "Staging deploy" --note "Healthy on commit abc1234"
```

---

## Stage 3 — Dedicated Lightweight Standup Subagent

Trigger a standup whenever:
- The user asks for a **status update, recap, summary, report, TL;DR, walkthrough, or artifact**;
- A multi-step build reaches a **completion or human hand-waive checkpoint**; or
- Right before/after **context compaction**.

### Step 3.1 — Collect Deterministic Ground Truth
```bash
python3 "$SKILL_DIR/scripts/collect_standup.py"
```
This outputs a compact JSON bundle combining `.agent-standups/ledger.jsonl` with live `git status`, `git diff --stat`, branch/unpushed commit counts, verification proofs, open loops, active waits, and deferred items.

### Step 3.2 — Delegate Formatting to a Lightweight Subagent
Spawn a **fresh lightweight subagent** (e.g., Haiku / Flash tier) using `references/standup-subagent-prompt.md` as its instructions and the JSON output of `collect_standup.py` (plus any screenshot/artifact paths) as its sole input.
- The subagent has **no bloated main-thread history**, preventing memory-reconstructed omissions and walls of text.
- If your harness cannot spawn subagents, apply `references/standup-contract.md` directly using ONLY the JSON output of `collect_standup.py`.

### Step 3.3 — Required 3-Part CTO Standup Contract
Every standup presented to the user MUST follow `references/standup-contract.md`:
1. **Verdict (≤5 lines, zero fluff):** Shipped vs. not shipped · exact branch / push / deploy state · the exact decision or hand-waive needed from the user right now.
2. **Visual Output:** Live screenshot, before/after comparison, preview URL, or full end-to-end trace artifact. If no UI/visual verification was performed on a visual change, explicitly emit `[UNVERIFIED VISUALLY]`—never claim "looks good" without proof.
3. **Engineering Output:** Files/commits touched, exact verification commands run with real outcomes, and explicit ledger delta (`Done` · `Open Loops` · `Timely Waits` · `Deferred Tangents`).

---

## Optional: Automatic Enforcement via Claude Code Hooks

Pure-prompt rules decay across long sessions. In Claude Code, bind deterministic hooks with one command:
```bash
bash "$SKILL_DIR/scripts/install_claude_hooks.sh" --scope project
```
This safely merges three lightweight hooks into `.claude/settings.local.json` (or `~/.claude/settings.json` with `--scope user`):
- **`PreCompact`** — snapshots ledger + git state via `collect_standup.py` before context compaction.
- **`PreToolUse (Bash)`** — flags blocking shell `sleep > 5s` polling loops and nudges native wakeup/monitor + `ledger.py wait`.
- **`Stop`** — checks `.agent-standups/ledger.jsonl` for open tasks, unclosed loops, or unpushed work before ending a turn.

Use `--dry-run` to preview or `--uninstall` to cleanly remove hooks.
