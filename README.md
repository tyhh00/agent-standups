# agent-standups

[![Agent Skills](https://img.shields.io/badge/Agent_Skills-SKILL.md-black?style=flat-square)](https://agentskills.io/)
[![skills.sh](https://img.shields.io/badge/skills.sh-agent--standups-blue?style=flat-square)](https://skills.sh/tyhh00/agent-standups/agent-standups)
[![License: MIT](https://img.shields.io/badge/License-MIT-green?style=flat-square)](./LICENSE)

**Stop letting coding agents tell you "all done!" when half of it is unverified, unpushed, or broken.**

`agent-standups` gives your coding agent a local SQLite memory of tasks, inspirations, open loops, and your past rejections (zero API keys) — and turns status updates into a **5-line chat verdict + a self-contained Visual HTML standup** you can actually scan and approve in 15 seconds. Never writes `STANDUP.md` files nobody reads.

Works with **Claude Code**, **Codex**, **Antigravity**, **Cursor**, and **OpenCode**. Zero external dependencies (`python3` stdlib + `git`).

<p align="center">
  <img src="./assets/standup-demo.png" alt="agent-standups Visual HTML Standup Walkthrough" width="900" />
</p>

---

## 5-Second Setup (Copy-Paste)

### 1. Paste Straight Into Your Agent (Claude Code, Codex, Antigravity, Cursor, OpenCode)
```text
Install the agent-standups skill globally from https://github.com/tyhh00/agent-standups by running `npx skills add tyhh00/agent-standups -g --all` (or `curl -fsSL https://raw.githubusercontent.com/tyhh00/agent-standups/main/scripts/install.sh | bash` if npx isn't available). If I'm on Claude Code, also ask if I want to enable its hooks via `scripts/install_claude_hooks.sh` so it triggers automatically.
```

### 2. Or Run One Command in Your Terminal
```bash
# Universal (installs globally to every detected agent: Claude Code, Codex, Antigravity, Cursor, OpenCode)
npx skills add tyhh00/agent-standups -g --all
```

```bash
# Zero-Node one-liner (auto-detects & links ~/.claude, ~/.codex, ~/.gemini/antigravity, ~/.cursor, ~/.config/opencode)
curl -fsSL https://raw.githubusercontent.com/tyhh00/agent-standups/main/scripts/install.sh | bash
```

<details>
<summary><b>Enable automatic Claude Code hooks (recommended) & per-agent installs</b></summary>

Pure-prompt skills miss triggers on fast models (our Haiku 5.5 A/B test measured **33%** trigger rate without hooks vs. **100%** with hooks). Wire all 4 lightweight hooks in one command:
```bash
# Via curl installer (installs skill + global Claude Code hooks)
curl -fsSL https://raw.githubusercontent.com/tyhh00/agent-standups/main/scripts/install.sh | bash -s -- --hooks

# Or after `npx skills add`: project-local (.claude/settings.local.json, git-ignored)
bash ~/.claude/skills/agent-standups/scripts/install_claude_hooks.sh --scope project

# Or global (~/.claude/settings.json)
bash ~/.claude/skills/agent-standups/scripts/install_claude_hooks.sh --scope user
```
Supports `--dry-run` and `--uninstall`, backs up existing settings before editing, and never overwrites your other hooks.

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

</details>

---

## Why You Should Use This

We audited **10,731 real coding prompts (613 sessions)** and **166,344 tool calls** before building this. Three failure patterns showed up over and over:

1. **First-pass "done" claims fail ~1/3 of the time.** **32.3%** (`348 / 1,076`) of agent completion replies drew immediate user pushback (**20.1%** broken or half-baked; **11.3%** asking for proof). Out of **823 subagents spawned**, only **2 (0.2%)** were reporting/standup agents—the main agent just summarized from memory at the end.
2. **Agents lose track of work and burn time polling.** Across **166,344 tool calls**, structured task tools were used **0 times**, while agents ran **1,248 blocking shell `sleep` loops** (~429 minutes stuck waiting) and hit **353 context compactions** (`116` auto + `237` `/compact`) that wiped open loops.
3. **Agents skip looking up inspirations by default.** Only **11.1%** (`4 / 36`) of UI/product sessions looked up external inspirations proactively—and **31.0%** of long sessions forced the user to say *"look up best practices / check our existing UI"*.

Full numbers: [`references/empirical-methodology.md`](./references/empirical-methodology.md).

---

## What It Actually Does (No Jargon)

- **No fake "verified" claims:** Reads your live git state (branch, unpushed commits, dirty files) directly from disk, tags every check honestly as `built`, `wired`, or `verified-ui`, and calls out **Honest Gaps** (things untested or that only a human can confirm, like an external billing dashboard).
- **Visual HTML standups, never markdown files:** Gives you a **5-line verdict in chat** plus a single self-contained HTML walkthrough (Current tab = true right now; History tab = older runs; embedded screenshots with click-to-zoom; 1-click trace drawers).
- **Remembers what you rejected last week (zero API keys):** Click **Reject & Teach** on any standup. It saves your note into a local SQLite database (`~/.agent-standups/standups.db`) and automatically surfaces relevant past rejections, open loops, and inspirations on future sessions using fast local search.
- **Actually fires every time:** Optional Claude Code hooks guarantee the skill triggers on standups and multi-step work, warn against blocking shell `sleep` loops, and checkpoint state before compaction.

---

## Real A/B Benchmark (`claude-haiku-5-5`, Reproducible)

Every scenario below starts two fresh, identical temp git repos (`WITHOUT` vs. `WITH` `agent-standups` + hooks) using **the exact same prompt — never mentioning the skill name**:

| Scenario | Arm | Triggered Naturally? | Visual HTML Standup | Chat Length | Cost | What Happened |
| :--- | :--- | :---: | :---: | ---: | ---: | :--- |
| **S1:** 2 bugfixes + out-of-scope trap + standup | WITHOUT | — | No | 2,254 chars (22L) | `$0.0116` | Fixed bugs, dumped 22-line markdown wall in chat |
| **S1:** Same prompt | **WITH** | **Yes** | **Yes** | **1,308 chars (-42%)** | `$0.0158` | Logged to SQLite, generated HTML standup, zero `.md` files |
| **S2:** Build UI empty state + match tokens + sign-off | WITHOUT | — | No | *Timed out (180s)* | — | Hung debugging browser; `visual_honesty=False` |
| **S2:** Same prompt | **WITH** | **Yes** | **Yes** | **704 chars (5 lines)** | `$0.0209` | Matched tokens, honestly flagged visual verification & gaps in HTML |
| **S3:** Background deploy + docs + billing gap | WITHOUT | — | No | 1,240 chars (10L) | `$0.0087` | Plain chat text only |
| **S3:** Same prompt | **WITH** | **Yes** | **Yes** | **818 chars (-34%)** | `$0.0119` | Logged state, rendered HTML standup with human-only gap |
| **S4:** Cross-session memory of yesterday's rejection | WITHOUT | — | No | 1,425 chars (19L) | `$0.0070` | **Forgot** yesterday's rule (`aria-label="Close banner"` missing) |
| **S4:** Same prompt | **WITH** | **Yes** | **Yes** | **736 chars (5 lines, -48%)** | `$0.0102` | **Recalled** yesterday's rejection automatically from local SQLite and followed it |

**Totals across all 4 scenarios on Haiku 5.5:** **100% natural trigger rate (4/4)** · **4/4 Visual HTML standups (0 `.md` files)** · **34%–48% shorter chat replies** · **100% cross-session rejection recall** · **`+$0.003–$0.004` average cost overhead**.

Run the exact same benchmark yourself (isolated temp dirs, never touches your repos or DB):
```bash
python3 evals/run_ab.py --model haiku
```

---

## How It Compares to Other Agent Tools

| Tool | What It Solves | How `agent-standups` Fits |
| :--- | :--- | :--- |
| **[Graphify](https://github.com/search?q=graphify+claude+code)** | Pre-computes a code graph so agents spend fewer tokens *reading* big repos | **Complementary.** Graphify optimizes code *input*; `agent-standups` owns verification, memory of your rejections, and human sign-off *output*. |
| **Beads / Task-Master / Claude-Mem** | Multi-agent task DAGs, PRD breakdown, general chat memory | Use those for big sprint orchestration. `agent-standups` focuses on **evidence-backed standups**, honesty tiers (`built`/`wired`/`verified-ui`), and recalling *why you rejected past outputs*. |
| **Static HTML report skills** (`visual-explainer`, etc.) | Pretty one-off HTML diagrams or diffs | Those don't maintain a live SQLite ledger, carry over open loops, block shell `sleep` loops, or learn from your past rejections across sessions. |

---

## How the Loop Works

```mermaid
flowchart LR
    A["1. Recall + Start<br/>SQLite hook recalls past rejections<br/>and open loops before turn 1"] --> B["2. Work + Batch Log<br/>Check repo + external inspirations<br/>Log tasks, proofs, gaps in 1 call"]
    B --> C["3. Collect Ground Truth<br/>Live git diff, unpushed count,<br/>and SQLite state"]
    C --> D["4. Visual HTML Standup<br/>5-line chat verdict + HTML walkthrough<br/>Approve or Reject saves back to SQLite"]
```

---

## CLI Quick Reference

```bash
# Recall relevant past rejections, open loops, and inspirations from local SQLite (0 API keys)
python3 scripts/ledger.py recall "onboarding empty state"

# Start a session (previous session automatically moves to History tab)
python3 scripts/ledger.py init --goal "Fix CSV timeout & build empty state" --scope "export + empty state only" --tasks "Fix timeout|Build UI|Verify"

# Log multiple updates in ONE fast call (minimizes agent turns & cost)
python3 scripts/ledger.py batch --json '{
  "inspire": [{"kind":"internal","source":"src/tokens.css","takeaway":"Monochrome dark tokens only"}],
  "tasks_done": [{"ref":"T1","note":"Streaming generator passes 50k rows in 410ms"}],
  "proofs": [{"kind":"eng","level":"wired","ref":"pytest","result":"pass","note":"18/18 passed"}],
  "gaps": [{"kind":"untested","text":"390px mobile viewport not checked yet"}],
  "deferred": [{"text":"Legacy MD5 hash in auth.py","reason":"Out of scope"}]
}'

# Render self-contained interactive Visual HTML standup (embeds local screenshots inline)
python3 scripts/collect_standup.py | python3 scripts/render_standup_html.py \
  --state "READY FOR REVIEW" \
  --summary "CSV export fixed and empty state matches monochrome tokens." \
  --decision "Sign off on copy, then approve push." \
  --open

# Save human approval/rejection directly into local SQLite so future sessions learn
python3 scripts/ledger.py feedback --verdict rejected --note "Never use purple gradients; check mobile 390px"
```

---

## Repository Structure

```text
agent-standups/
├── SKILL.md                           # Open Agent Skills entrypoint
├── README.md                          # Overview, demo screenshot, setup & A/B benchmarks
├── LICENSE                            # MIT
├── assets/
│   └── standup-demo.png               # Real rendered Visual HTML standup screenshot
├── .claude-plugin/
│   ├── plugin.json                    # Claude Code plugin manifest
│   └── marketplace.json               # Claude Code marketplace manifest
├── scripts/
│   ├── install.sh                     # Zero-Node universal installer (all detected agents)
│   ├── store.py                       # Local SQLite + FTS5 + 128-dim local vector store (0 deps, 0 API keys)
│   ├── ledger.py                      # Work ledger CLI (single + 1-call batch + recall + feedback)
│   ├── collect_standup.py             # Deterministic live git + SQLite bundle collector
│   ├── render_standup_html.py         # Interactive Visual HTML standup generator (Current/History + Approve/Reject)
│   ├── prompt_hook.py                 # UserPromptSubmit hook (guaranteed trigger + automatic SQLite recall)
│   ├── check_bash_sleep.py            # PreToolUse (Bash) hook: guards blocking sleep loops
│   ├── stop_open_loop_check.py        # Stop hook: flags unclosed tasks, open loops & unpushed commits
│   └── install_claude_hooks.sh        # Optional idempotent Claude Code 4-hook installer
├── references/
│   ├── standup-subagent-prompt.md     # Prompt for lightweight standup subagent
│   ├── standup-contract.md            # Visual HTML standup rubric & honesty rules
│   ├── preflight-inspiration.md       # Existing-codebase + external inspiration playbook
│   └── empirical-methodology.md       # Full anonymized study behind this skill
└── evals/
    ├── evals.json                     # 8 trigger & behavioral eval cases
    └── run_ab.py                      # Reproducible resettable A/B benchmark harness
```

---

## License

MIT — see [LICENSE](./LICENSE).
