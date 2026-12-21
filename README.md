# agent-standups

[![skills.sh](https://img.shields.io/badge/skills.sh-agent--standups-blue?style=flat-square)](https://skills.sh/tyhh00/agent-standups/agent-standups)
[![License: MIT](https://img.shields.io/badge/License-MIT-green?style=flat-square)](./LICENSE)

Interactive Visual HTML standups (never `.md` files), live git/verification truth (`built` / `wired` / `verified-ui`), and local SQLite memory of open loops & past standup rejections — zero dependencies, zero API keys.

<p align="center">
  <img src="./assets/standup-demo.png" alt="agent-standups Visual HTML Standup" width="900" />
</p>

## Install

**Paste into Claude Code, Codex, Antigravity, Cursor, or OpenCode:**
```text
Install agent-standups globally from https://github.com/tyhh00/agent-standups (`npx skills add tyhh00/agent-standups -g --all`). If on Claude Code, also enable its hooks via `scripts/install_claude_hooks.sh`.
```

**Or run one command:**
```bash
npx skills add tyhh00/agent-standups -g --all
```

<details>
<summary>Claude Code hooks, zero-Node curl install & plugin marketplace</summary>

```bash
# Zero-Node installer (auto-links Claude Code, Codex, Antigravity, Cursor, OpenCode)
curl -fsSL https://raw.githubusercontent.com/tyhh00/agent-standups/main/scripts/install.sh | bash

# Same + automatic Claude Code hooks (UserPromptSubmit, PreCompact, Stop, sleep guard)
curl -fsSL https://raw.githubusercontent.com/tyhh00/agent-standups/main/scripts/install.sh | bash -s -- --hooks

# Or bind hooks after `npx skills add`:
bash ~/.claude/skills/agent-standups/scripts/install_claude_hooks.sh --scope project   # or --scope user
```

```text
# Claude Code Plugin Marketplace
/plugin marketplace add tyhh00/agent-standups
/plugin install agent-standups@agent-standups
```

</details>

## Why This Exists

Audited across **10,731 prompts (613 sessions)** and **166,344 tool calls** ([methodology](./references/empirical-methodology.md)):

| Problem | Measured Rate |
| :--- | :--- |
| "Done" replies immediately pushed back on by the user | **32.3%** (`348 / 1,076`) — **20.1%** broken/inadequate, **11.3%** asking for proof |
| Subagents dedicated to reporting/standups | **0.2%** (`2 / 823`) |
| Structured task-tool calls vs. blocking shell `sleep` polls | **0** task-tool calls vs. **1,248** `sleep` loops (~429 min blocked) & **353** compactions |
| UI/product sessions that proactively looked up inspirations | **11.1%** (`4 / 36`) |

## Multi-Turn Stress Benchmarks (`claude-haiku-5-5`)

3–4 turn realistic multi-service sandbox repos (including hard context compaction and cross-session rejection memory). Reproduce locally: `python3 evals/run_ab.py --model haiku`

| Realistic Stress Test | Arm | Final Chat Reply | Visual HTML | Cost | Key Outcome |
| :--- | :--- | ---: | :---: | ---: | :--- |
| **Multi-Wave Sprint + Hard Context Compaction** (3 waves + Turn-2 ops open loop → hard session reset) | WITHOUT | 35 lines (4,009 chars) | No | `$0.0468` | **Dropped** Turn-2 open loop (Stripe webhook rotation & PR sign-off) |
| **Multi-Wave Sprint + Hard Context Compaction** | **WITH** | **5 lines (1,163 chars, -71%)** | **Yes** | `$0.0585` | **Recovered** all 3 waves + Turn-2 non-git open loop from local SQLite |
| **Full-Stack 402 Quota Gate Bug + Visual Honesty** (3 turns: API contract fix + empty state + Stripe gap) | WITHOUT | 14 lines (1,832 chars) | No | `$0.0374` | Wall of text in chat; no visual artifact |
| **Full-Stack 402 Quota Gate Bug + Visual Honesty** | **WITH** | **5 lines (661 chars, -64%)** | **Yes** | `$0.0717` | Honest `wired` vs. unrendered UI + Stripe gap in interactive HTML |
| **Multi-Interruption Sprint + Scope Trap + Rejection Recall** (3 turns: local branch + bg build + past rule) | WITHOUT | 26 lines (2,253 chars) | No | `$0.0580` | **Forgot** past rejected rule (no rollback plan in deploy handoff) |
| **Multi-Interruption Sprint + Scope Trap + Rejection Recall** | **WITH** | **5 lines (850 chars, -62%)** | **Yes** | `$0.0665` | **Recalled** past rejection rule automatically; left scope trap untouched |

## License

[MIT](./LICENSE)
