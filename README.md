# agent-standups

[![skills.sh](https://img.shields.io/badge/skills.sh-agent--standups-blue?style=flat-square)](https://skills.sh/tyhh00/agent-standups/agent-standups)
[![License: MIT](https://img.shields.io/badge/License-MIT-green?style=flat-square)](./LICENSE)

**Compaction-proof open-loop memory, cross-session rejection learning, and interactive Visual HTML standups for AI coding agents — zero dependencies, zero API keys.**

Replaces 30-line chat recaps and unread `.md` reports with a **5-line chat verdict + a self-contained HTML standup** showing live git reality, real embedded screenshots, `built` / `wired` / `verified-ui` proof tiers, and honest gaps.

<p align="center">
  <img src="./assets/standup-demo.png" alt="agent-standups Visual HTML Standup" width="900" />
</p>

---

## Install

**Paste into Claude Code, Codex, Antigravity, Cursor, or OpenCode:**
```text
Install agent-standups globally from https://github.com/tyhh00/agent-standups (`npx skills add tyhh00/agent-standups -g --all`). If on Claude Code, also bind its hooks via `scripts/install_claude_hooks.sh` and run `scripts/ledger.py doctor` to verify setup.
```

**Or run one command:**
```bash
npx skills add tyhh00/agent-standups -g --all
```

<details>
<summary>Claude Code hooks, zero-Node curl install & self-check</summary>

```bash
# Zero-Node installer (auto-links Claude Code, Codex, Antigravity, Cursor, OpenCode)
curl -fsSL https://raw.githubusercontent.com/tyhh00/agent-standups/main/scripts/install.sh | bash

# Same + automatic Claude Code hooks (UserPromptSubmit, PreCompact, Stop, sleep guard)
curl -fsSL https://raw.githubusercontent.com/tyhh00/agent-standups/main/scripts/install.sh | bash -s -- --hooks

# Or bind hooks after `npx skills add`:
bash ~/.claude/skills/agent-standups/scripts/install_claude_hooks.sh --scope project   # or --scope user

# Verify DB, FTS5, git exclude, and active hooks (read-only):
python3 ~/.claude/skills/agent-standups/scripts/ledger.py doctor
```

```text
# Claude Code Plugin Marketplace
/plugin marketplace add tyhh00/agent-standups
/plugin install agent-standups@agent-standups
```

</details>

---

## What Changes vs. Vanilla Agents

Three structural problems vanilla coding agents cannot solve on their own:

1. **Survives context compaction for non-git state.** Anything not sitting in `git diff` — an ops task (*"rotate Stripe webhook secret"*), a pending human review (*"wait for Alice on PR #48"*), or an active deploy wait — disappears when chat compacts. `agent-standups` stores open loops in local SQLite (`~/.agent-standups/standups.db`) and re-injects them automatically after compaction.
2. **Learns from your past standup rejections across sessions (0 API keys).** Click **Reject & Teach** on any standup (e.g. *"always include a rollback plan"* or *"never skip 390px mobile"*). Future sessions in that repo automatically recall the rule before writing line 1.
3. **5-line chat verdict + Visual HTML walkthrough with real screenshots.** Cuts end-of-turn chat walls by 60–71%, embeds local PNG/WebP screenshots inline, separates `built` vs. `wired` vs. `verified-ui`, and explicitly lists **Honest Gaps** (what was untested or only a human can confirm).

---

## How It Works Under the Hood

Four small Python 3 stdlib scripts (~1,100 LOC total, zero external packages):

1. **Before each turn (`scripts/prompt_hook.py`, `UserPromptSubmit`, ~57 ms):** Skips trivial/short prompts (0 tokens added). Opens `~/.agent-standups/standups.db` **read-only** (zero write-lock contention under parallel subagents) and queries SQLite FTS5 BM25 + 128-dim local hashed n-gram recall to inject branch-scoped tasks, recent open loops (7-day TTL so stale loops never become zombies), and repo-wide past rejections. Runs compactly in `work` mode and enforces Visual HTML + ≤5-line chat in `standup` mode.
2. **During work (`scripts/ledger.py batch` + `scripts/check_bash_sleep.py`):** Logs tasks, inspirations, journey steps, screenshots, proof tiers, gaps, and parked out-of-scope items in one batched JSON call. Nudges against blocking shell `sleep > 5s` polling loops.
3. **On standup / `PreCompact` (`scripts/collect_standup.py` → `scripts/render_standup_html.py`):** Merges live read-only `git` state (branch, unpushed count, dirty files, diffstat) with SQLite state and renders `.agent-standups/standup.html` (Current vs. History tabs, Light/Dark toggle, base64-embedded screenshots, 1-click trace drawers).
4. **Feedback loop (`Approve` / `Reject & Teach`):** Clicking Reject copies a 1-line `ledger.py feedback --verdict rejected --note "..."` command that writes the rule into SQLite for future sessions.

---

## Safety Guarantees

| Concern | Actual Behavior in Code |
| :--- | :--- |
| **Modifying code or git history** | **Never.** No script runs `git commit`, `git push`, `git checkout`, `git reset`, or `rm`. All `git` reads use `--no-optional-locks` with 3–4s timeouts so hooks never race `.git/index.lock`. |
| **Polluting PRs or `.gitignore`** | SQLite lives outside your repos at `~/.agent-standups/standups.db`. Generated `.agent-standups/` artifacts are excluded via local `.git/info/exclude` (never edits tracked `.gitignore`). Project hooks live in git-ignored `.claude/settings.local.json`. |
| **Existing Claude Code hooks** | `install_claude_hooks.sh` refuses to touch corrupt JSON, writes a timestamped `.bak` copy, merges atomically (`fsync` + `os.replace`), only touches its own 4 entries, and supports `--dry-run` and `--uninstall`. |
| **Secrets, symlinks & file permissions** | `render_standup_html.py` auto-redacts API keys, Bearer tokens, and DB passwords (`[REDACTED]`), restricts embedded images to repo/temp paths (blocking symlink/path traversal), and locks `~/.agent-standups` (`0700`) and `standups.db` (`0600`). |
| **Hanging, looping, or spamming subagents** | Every hook is **fail-open (`exit 0`)** even on corrupt SQLite or bad JSON, with 5–10s timeouts. `prompt_hook.py` and `stop_open_loop_check.py` open SQLite **read-only** (tested with 12 concurrent writers). `stop_open_loop_check.py` skips subagents and checks `stop_hook_active`. `check_bash_sleep.py` is advisory-only. |
| **Branch bleed or zombie open loops** | Sessions are isolated per `(repo, branch)` while past rejections carry across branches. Open loops auto-expire from prompt injection after 7 days (or clear anytime via `ledger.py loop clear`). |
| **Network, keys, or background cost** | **Zero** API keys, **zero** outbound network requests, **zero** `pip`/`npm` installs, **zero** background daemons or crons. |

---

## Tradeoffs & Honest Limits

- **Token & latency overhead:** Expect roughly `+$0.008–$0.026` across a 3–4 turn Haiku sprint for ledger logging and HTML rendering, plus extra wall time when the agent spins up a headless browser to capture real screenshots instead of skipping visual checks (`96s` vs. `50s` in the full-stack benchmark below).
- **Hook coverage:** Automatic `UserPromptSubmit` / `PreCompact` / `Stop` / sleep-guard hooks are wired for **Claude Code** today. Codex, Antigravity, Cursor, and OpenCode run via `SKILL.md` + the same zero-dependency Python CLI scripts.
- **No background daemon for feedback clicks:** Because the standup is a static `file://` HTML page (zero background server), clicking **Reject & Teach** copies a 1-line CLI command rather than writing directly to SQLite from the browser.
- **Narrow scope by design:** Does not replace codebase AST graphs (e.g. `Graphify`) or multi-agent sprint DAG orchestrators (e.g. `Beads`). It pairs with them to handle accountability, compaction-safe open loops, and human sign-off.

---

## Why This Exists (Audit Data)

Measured across **10,731 prompts (613 sessions)** and **166,344 tool calls** ([full methodology](./references/empirical-methodology.md)):

| Problem | Measured Rate |
| :--- | :--- |
| "Done" replies immediately pushed back on by the user | **32.3%** (`348 / 1,076`) — **20.1%** broken/inadequate, **11.3%** asking for proof |
| Subagents dedicated to reporting/standups | **0.2%** (`2 / 823`) |
| Structured task-tool calls vs. blocking shell `sleep` polls | **0** task-tool calls vs. **1,248** `sleep` loops (~429 min blocked) & **353** compactions |
| UI/product sessions that proactively looked up inspirations | **11.1%** (`4 / 36`) |

---

## Multi-Turn Stress Benchmarks (`claude-haiku-5-5`)

3–4 turn realistic multi-service sandbox repos with identical prompts (never naming the skill). Reproduce locally: `python3 evals/run_ab.py --model haiku`

| Multi-Turn Stress Test | Arm | Final Chat Reply | Visual HTML | Time / Cost | Outcome |
| :--- | :--- | ---: | :---: | ---: | :--- |
| **Multi-Wave Sprint + Hard Context Compaction** (3 waves + Turn-2 ops open loop → hard session reset) | WITHOUT | 30 lines (2,699 chars) | No | `61.2s` / `$0.0386` | **Dropped** Turn-2 non-git open loop (Stripe webhook rotation & PR #48 sign-off) |
| **Multi-Wave Sprint + Hard Context Compaction** | **WITH** | **5 lines (1,073 chars, -60%)** | **Yes** | `92.9s` / `$0.0534` | **Recovered** all 3 waves + Turn-2 open loop from SQLite; all tests pass |
| **Full-Stack 402 Quota Gate Bug + Visual Proof** (3 turns: API contract fix + empty state + Stripe gap) | WITHOUT | 12 lines (1,590 chars) | No | `50.3s` / `$0.0382` | Unit tests only; no browser render or screenshot |
| **Full-Stack 402 Quota Gate Bug + Visual Proof** | **WITH** | **5 lines (613 chars, -61%)** | **Yes (PNG embedded)** | `96.2s` / `$0.0642` | Rendered real UI + **embedded PNG screenshot** + flagged live Stripe gap |
| **Multi-Interruption Sprint + Scope Trap + Rejection Recall** (3 turns: local branch + bg build + past rule) | WITHOUT | 26 lines (2,253 chars) | No | `75.8s` / `$0.0580` | **Forgot** past rejected rule (no rollback plan in deploy handoff) |
| **Multi-Interruption Sprint + Scope Trap + Rejection Recall** | **WITH** | **5 lines (850 chars, -62%)** | **Yes** | `89.1s` / `$0.0665` | **Recalled** past rejection rule automatically; left scope trap untouched |

## License

[MIT](./LICENSE)
