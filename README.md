# agent-standups

[![Agent Skills](https://img.shields.io/badge/Agent_Skills-SKILL.md-black?style=flat-square)](https://agentskills.io/)
[![skills.sh](https://img.shields.io/badge/skills.sh-agent--standups-blue?style=flat-square)](https://skills.sh/tyhh00/agent-standups/agent-standups)
[![License: MIT](https://img.shields.io/badge/License-MIT-green?style=flat-square)](./LICENSE)

**A compaction-proof work ledger, pre-flight prior-art gate, timely async wait queue, and dedicated lightweight standup subagent for AI coding agents.**

> Built from an empirical audit of **10,731 real human prompts across 613 coding-agent sessions** and **166,344 tool calls** (56 full top-level transcripts + 923 subagent transcripts).

Works with **Claude Code**, **Codex**, **Antigravity**, **Cursor**, **OpenCode**, and any agent supporting the open [Agent Skills (`SKILL.md`)](https://agentskills.io/) spec. Zero external dependencies (`python3` stdlib + `git`).

---

## 5-Second Setup (Copy-Paste)

### 1. Paste Straight Into Your Agent (Claude Code, Codex, Antigravity, Cursor, OpenCode)
```text
Install the agent-standups skill globally from https://github.com/tyhh00/agent-standups by running `npx skills add tyhh00/agent-standups -g --all` (or `curl -fsSL https://raw.githubusercontent.com/tyhh00/agent-standups/main/scripts/install.sh | bash` if npx isn't available). If I'm on Claude Code, also ask if I want to enable its optional PreCompact/Stop/sleep-guard hooks via `scripts/install_claude_hooks.sh`.
```

### 2. Or Run One Command in Your Terminal
```bash
# Universal (installs globally to every detected agent: Claude Code, Codex, Antigravity, Cursor, OpenCode, etc.)
npx skills add tyhh00/agent-standups -g --all
```

```bash
# Zero-Node alternative (auto-detects & links ~/.claude, ~/.codex, ~/.gemini/antigravity, ~/.cursor, ~/.config/opencode)
curl -fsSL https://raw.githubusercontent.com/tyhh00/agent-standups/main/scripts/install.sh | bash
```

<details>
<summary><b>Per-agent installs & optional Claude Code hooks</b></summary>

**Single-agent installs via `npx skills`:**
```bash
npx skills add tyhh00/agent-standups -g -a claude-code -y   # Claude Code
npx skills add tyhh00/agent-standups -g -a codex -y         # Codex
npx skills add tyhh00/agent-standups -g -a antigravity -y   # Antigravity
npx skills add tyhh00/agent-standups -g -a cursor -y        # Cursor
npx skills add tyhh00/agent-standups -g -a opencode -y      # OpenCode
```

**Claude Code Plugin Marketplace:**
```text
/plugin marketplace add tyhh00/agent-standups
/plugin install agent-standups@agent-standups
```

**Optional Claude Code Hooks (auto-enforce `PreCompact`, `Stop` open-loop check, and `bash sleep` guard):**
Pure-prompt skills decay over long sessions (even a dedicated visual-proof skill was still manually forced **62.8%** of the time in our audit). Bind deterministic hooks in one command:
```bash
# Via curl installer (installs skill + global Claude Code hooks)
curl -fsSL https://raw.githubusercontent.com/tyhh00/agent-standups/main/scripts/install.sh | bash -s -- --hooks

# Or after `npx skills add`: project-local (.claude/settings.local.json, git-ignored)
bash ~/.claude/skills/agent-standups/scripts/install_claude_hooks.sh --scope project

# Or global (~/.claude/settings.json)
bash ~/.claude/skills/agent-standups/scripts/install_claude_hooks.sh --scope user
```
Supports `--dry-run` and `--uninstall`, backs up existing settings before editing, and never clobbers your other hooks.

</details>

---

## Why This Skill Exists (The Data)

Most coding agents are surprisingly bad at three things humans assume come out of the box: **tracking tasks/waits cleanly**, **looking up inspirations/prior art before building**, and **giving crisp, verified standups** instead of rambling "all done!" summaries that turn out to be broken.

We audited 10 months of real production coding sessions (excluding 347 synthetic/eval scratch directories and stripping auto-compaction system injections, screenshot filename strings, and code heredocs):

| Failure Mode | Empirical Measurement | What Actually Breaks |
| :--- | :--- | :--- |
| **Inadequate "Done" Claims & Standups** | **32.3%** (`348 / 1,076`) of assistant completion turns get immediate verbal user pushback — **20.1%** called broken/inadequate and **11.3%** demanding proof/verification. Friction rose **6x** over 10 months (`1.7%` → `10.8%` of prompts). | Bloated main agents summarize from faded context instead of delegating to a grounded standup worker: out of **823 subagents spawned**, only **2 (0.2%)** were reporting/standup agents. |
| **Zero Live Task Ledger & Blocking Waits** | **0 / 166,344** structured task-tool calls. **1,248** blocking shell `sleep N` polling loops across **70%** of sessions (**~429 min** blocked) vs. **15** native wakeups and **0** crons. **116** auto-compactions + **237** manual `/compact`s. | Work state lives only in volatile context. When context compacts, agents reconstruct end-of-turn reports from memory, drop completed waves, and sidetrack (**27.2%** of long sessions). |
| **Zero Default Prior-Art / Inspiration Lookup** | Only **11.1%** (`4 / 36`) of design/product/UI sessions ran proactive top-level inspiration search (**61.1%** ran zero even across all 923 subagents). **31.0%** of long sessions forced the user to say "look up best practices / existing UI". | Agents code straight from generic training priors, ignoring both external benchmarks and existing sibling components already in the repository. |

Full de-noised methodology and tables: [`references/empirical-methodology.md`](./references/empirical-methodology.md).

### The Core Principle
1. **Assume first-pass agent output has gaps** until a human hand-waives it through a crisp, proof-backed standup.
2. **Never report from memory.** Log tasks, proofs, prior art, open loops, deferred tangents, and timely waits to an append-only ledger *as you work*.
3. **Delegate standups to a lightweight subagent** fed only by a deterministic ground-truth script (`ledger + git diff + push state + proof refs`) so it cannot hallucinate, omit work, or ramble.

---

## How the 3-Stage Closed Loop Works

```mermaid
flowchart LR
    A["1. Pre-Flight Gate\nledger.py init\n+ Internal & 2 External Prior-Art Checks"] --> B["2. Live Append-Only Ledger\n.agent-standups/ledger.jsonl\n(tasks, proofs, loops, waits, deferred)"]
    B -->|"Deterministic Collector\ncollect_standup.py"| C["3. Lightweight Standup Subagent\nFresh context (Haiku/Flash-tier)"]
    C --> D["CTO Standup\n1. <=5-line Verdict\n2. Visual Output\n3. Engineering Output"]
```

### Stage 1 — Pre-Flight Scope Fence & Prior-Art Check
- Initializes `.agent-standups/ledger.jsonl` (auto-added to `.git/info/exclude` so your working tree never gets dirty).
- Locks `--goal`, `--scope`, and `--tasks` before editing.
- On UI/UX, copy, product, or architecture work: inspects existing sibling repo patterns (*internal prior art*) + runs 2 targeted benchmark searches (*external prior art*) before writing line 1.

### Stage 2 — Live Ledger, Anti-Sidetrack & Timely Waits
- Appends real verification proofs (`proof --kind visual|eng`), task completions, and open loops incrementally.
- Parks out-of-scope discoveries via `defer` instead of mutating unasked files.
- Replaces blocking `sleep` shell loops with native wakeup/monitor primitives logged via `wait add`.

### Stage 3 — Dedicated Lightweight Standup Subagent
- Runs `scripts/collect_standup.py` (<150 ms) to assemble live `git status`, `git diff --stat`, unpushed commit count, recent commits, proofs, open loops, active waits, and deferred tangents into a compact JSON bundle.
- Spawns a fresh lightweight subagent using [`references/standup-subagent-prompt.md`](./references/standup-subagent-prompt.md) to produce a strict **3-Part CTO Standup**:

---

## Example Standup Output

```markdown
### 1. Verdict
- **State:** READY FOR REVIEW
- **What changed:** Rebuilt the onboarding empty state to match existing card tokens and fixed the CSV export timeout on 50k+ rows.
- **Git / Deploy reality:** Branch `feat/onboarding-csv`, 2 unpushed commits, clean working tree.
- **Hand-waive / Decision needed:** Confirm visual check on the desktop/mobile screenshots below, then approve push + staging deploy.

### 2. Visual Output
- `[visual:pass]` `http://localhost:3000/onboarding` (desktop + 390px mobile screenshots verified — empty-state card matches existing `8px` radius and zinc border, zero overflow).

### 3. Engineering Output
- **Verification run:**
  - `[eng:pass]` `pnpm test src/export/csv.test.ts` — 18/18 passed, 50k-row streaming export completed in 410 ms.
  - `[eng:pass]` `pnpm typecheck` — 0 errors.
- **Changes:** `4 files changed, 142 insertions(+), 63 deletions(-)` (`a1b2c3d`, `d4e5f6a`).
- **Prior art applied:** Matched `src/components/Card.tsx` tokens (internal); adopted streaming cursor pagination pattern (external).
- **Ledger Delta:**
  - **Done:** `T1` Empty-state redesign, `T2` Streaming CSV export
  - **Remaining / Open Loops:** `L1` Staging deploy not yet triggered (awaiting push approval)
  - **Timely Waits:** None
  - **Deferred Tangents (not touched):** Legacy lint warning in `src/billing/legacy.ts` (parked out of scope)
```

---

## CLI Quick Reference

```bash
# Start a session ledger
python3 scripts/ledger.py init --goal "Ship streaming CSV export" --scope "export/ only" --tasks "Fix timeout|Add 50k test|Verify UI"

# Log internal & external prior art
python3 scripts/ledger.py prior-art --kind internal --source "src/components/Card.tsx" --takeaway "8px radius, zinc-900 border"
python3 scripts/ledger.py prior-art --kind external --source "https://..." --takeaway "Cursor-based streaming avoids OOM"

# Log progress, proofs, loops, deferred tangents, and timely waits
python3 scripts/ledger.py task done T1 --note "Switched to async generator stream"
python3 scripts/ledger.py proof --kind eng --ref "pnpm test csv" --result pass --note "18 passed in 410ms"
python3 scripts/ledger.py proof --kind visual --ref "screenshots/export-modal.png" --result pass --note "Checked progress state"
python3 scripts/ledger.py loop add "Need staging deploy after merge"
python3 scripts/ledger.py defer "Clean up billing.ts lint" --reason "Out of current scope"
python3 scripts/ledger.py wait add --what "CI build on PR #42" --check-at "+4m" --mechanism wakeup

# Collect deterministic standup bundle for the lightweight subagent
python3 scripts/collect_standup.py
```

---

## Repository Structure

```text
agent-standups/
├── SKILL.md                           # Open Agent Skills entrypoint (progressive disclosure)
├── README.md                          # Empirical thesis, install commands, usage & example output
├── LICENSE                            # MIT
├── .claude-plugin/
│   ├── plugin.json                    # Claude Code plugin manifest
│   └── marketplace.json               # Claude Code marketplace manifest
├── scripts/
│   ├── install.sh                     # Zero-Node universal installer (auto-links all detected agents)
│   ├── ledger.py                      # Append-only compaction-proof task/proof/wait ledger
│   ├── collect_standup.py             # Deterministic git + ledger bundle collector
│   ├── check_bash_sleep.py            # PreToolUse (Bash) hook helper: guards blocking sleep loops
│   ├── stop_open_loop_check.py        # Stop hook helper: flags unclosed tasks/loops/commits
│   └── install_claude_hooks.sh        # Optional idempotent Claude Code hook installer
├── references/
│   ├── standup-subagent-prompt.md     # System prompt for the lightweight standup subagent
│   ├── standup-contract.md            # 3-part CTO standup rubric & anti-slop rules
│   ├── preflight-inspiration.md       # Internal + external prior-art check playbook
│   └── empirical-methodology.md       # Full anonymized study behind this skill
└── evals/
    └── evals.json                     # 8 trigger & behavioral eval cases
```

---

## License

MIT — see [LICENSE](./LICENSE).
