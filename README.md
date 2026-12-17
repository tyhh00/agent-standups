# agent-standups

[![skills.sh](https://img.shields.io/badge/skills.sh-agent--standups-blue?style=flat-square)](https://skills.sh/tyhh00/agent-standups/agent-standups)
[![License: MIT](https://img.shields.io/badge/License-MIT-green?style=flat-square)](./LICENSE)

Visual HTML standups (never `.md` files), live git/verification truth (`built` / `wired` / `verified-ui`), and local SQLite memory of your past standup rejections & open loops — zero dependencies, zero API keys.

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
<summary>Claude Code hooks, zero-Node curl install & per-agent commands</summary>

```bash
# Zero-Node installer (auto-links Claude Code, Codex, Antigravity, Cursor, OpenCode)
curl -fsSL https://raw.githubusercontent.com/tyhh00/agent-standups/main/scripts/install.sh | bash

# Same + automatic Claude Code hooks (UserPromptSubmit, PreCompact, Stop, sleep guard)
curl -fsSL https://raw.githubusercontent.com/tyhh00/agent-standups/main/scripts/install.sh | bash -s -- --hooks

# Or bind hooks after `npx skills add`:
bash ~/.claude/skills/agent-standups/scripts/install_claude_hooks.sh --scope project   # or --scope user
```

```bash
# Claude Code Plugin Marketplace
/plugin marketplace add tyhh00/agent-standups
/plugin install agent-standups@agent-standups
```

</details>

## Why This Exists

Measured across **10,731 prompts (613 sessions)** and **166,344 tool calls** ([full data](./references/empirical-methodology.md)):

| Problem | Measured Rate |
| :--- | :--- |
| "Done" replies immediately pushed back on by the user | **32.3%** (`348 / 1,076`) — **20.1%** broken/inadequate, **11.3%** asking for proof |
| Subagents dedicated to reporting/standups | **0.2%** (`2 / 823`) |
| Structured task-tool calls vs. blocking shell `sleep` polls | **0** task-tool calls vs. **1,248** `sleep` loops (~429 min blocked) & **353** compactions |
| UI/product sessions that proactively looked up inspirations | **11.1%** (`4 / 36`) |

## Benchmarks (`claude-haiku-5-5`, With vs. Without)

Identical resettable temp repos, identical prompts that **never mention the skill** (`python3 evals/run_ab.py --model haiku`):

| Scenario | Arm | Triggered | Visual HTML | Chat Chars | Cost | Result |
| :--- | :--- | :---: | :---: | ---: | ---: | :--- |
| **S1:** 2 bugfixes + out-of-scope trap + standup | WITHOUT / **WITH** | — / **Yes** | No / **Yes** | 2,254 / **1,308 (-42%)** | `$0.0116` / `$0.0158` | 0 `.md` files; SQLite logged |
| **S2:** UI empty state + tokens + sign-off | WITHOUT / **WITH** | — / **Yes** | No / **Yes** | *180s timeout* / **704 (5L)** | — / `$0.0209` | Matched tokens; flagged visual gaps |
| **S3:** Background deploy + docs + billing gap | WITHOUT / **WITH** | — / **Yes** | No / **Yes** | 1,240 / **818 (-34%)** | `$0.0087` / `$0.0119` | Flagged human-only billing gap |
| **S4:** Cross-session recall of yesterday's rejection | WITHOUT / **WITH** | — / **Yes** | No / **Yes** | 1,425 / **736 (-48%)** | `$0.0070` / `$0.0102` | WITHOUT missed rule; **WITH recalled & followed it** |

## License

[MIT](./LICENSE)
