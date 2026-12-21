# agent-standups

[![skills.sh](https://img.shields.io/badge/skills.sh-agent--standups-blue?style=flat-square)](https://skills.sh/tyhh00/agent-standups/agent-standups)
[![License: MIT](https://img.shields.io/badge/License-MIT-green?style=flat-square)](./LICENSE)

**Stop reading 40-line walls of agent chat trying to figure out if it actually worked.**

Coding agents say *"Done!"* when they only ran mocked tests, never rendered the UI, dropped an ops step during context compaction, or repeated the exact mistake you rejected last week.

`agent-standups` adds a lightweight accountability layer to your agent (zero dependencies, zero API keys):
1. **10-second visual sign-off instead of chat walls:** Forces a **5-line chat verdict + one calm HTML walkthrough** with live `git` state, real Before/After screenshots, test traces, and an explicit list of what *wasn't* verified.
2. **Remembers why you rejected past work:** Click **Reject & Teach** (*"always include rollback steps"* / *"check 390px mobile"*). Future sessions in that repo automatically pull that rule into context before editing line 1.
3. **Stops losing non-git tasks on compaction:** Ops steps, pending human reviews, and parked bugs live in local SQLite (`~/.agent-standups/standups.db`) and come right back after chat compacts.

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

## How It Works Under the Hood

Four small Python 3 stdlib scripts (zero `pip`/`npm` packages, zero API keys):

1. **Before each turn (`scripts/prompt_hook.py`, `UserPromptSubmit`):** Skips pure questions and short 1-liners (0 tokens added). Opens `~/.agent-standups/standups.db` strictly **read-only**, resolves the git repo root (works from monorepo subdirectories and worktrees), and injects **same-repo** past rejections plus recent (7-day TTL) open loops.
2. **During work (`scripts/ledger.py batch` + `scripts/check_bash_sleep.py`):** Logs tasks, patterns, screenshots, proof tiers (`built` / `wired` / `verified-ui`), gaps, and parked out-of-scope bugs in **one atomic SQLite transaction** (auto-deduplicated). Nudges against blocking shell `sleep > 5s` loops.
3. **On standup / `PreCompact` (`scripts/collect_standup.py` → `scripts/render_standup_html.py`):** Merges live read-only `git` state with SQLite state and writes `.agent-standups/standup.html` (Before/After visual frames, Current vs. History tabs, Light/Dark mode, 1-click trace drawers).
4. **Feedback loop (`Approve` / `Reject & Teach`):** Clicking Reject copies a 1-line `ledger.py --root '<repo>' feedback --verdict rejected --note "..."` command that works from any terminal directory and feeds the rule into future sessions for that repo.

---

## Safety Guarantees

Verified by an automated 15-case adversarial test suite (`python3 -m unittest discover -s tests -v`):

| Concern | Actual Behavior in Code |
| :--- | :--- |
| **Modifying code or git history** | **Never.** No script runs `git commit`, `git push`, `git checkout`, `git reset`, or `rm`. Every `git` read uses `--no-optional-locks` with 3–4s timeouts so hooks never race `.git/index.lock`. |
| **Polluting PRs, worktrees, or `.gitignore`** | SQLite lives outside repos at `~/.agent-standups/standups.db`. Generated `.agent-standups/` files are excluded via `--git-common-dir` `info/exclude` (works in normal repos and git worktrees; never touches `.gitignore`). |
| **Cross-repo privacy & branch isolation** | Recall is strictly scoped to the current `repo_root` by default (zero leakage between unrelated repos). Sessions are strictly isolated per `(repo_root, branch)` (zero branch bleed); repo rejections carry across branches. |
| **Existing Claude Code hooks** | `install_claude_hooks.sh` refuses to touch corrupt JSON, writes a `.bak` copy, merges atomically (`fsync` + `os.replace`), only touches its own 4 entries, and supports `--dry-run` and `--uninstall`. |
| **Hanging, locking, or spamming subagents** | Every hook is **fail-open (`exit 0`)** even on corrupt SQLite or bad JSON. Read-only hooks never create dirs or take write locks (stress-tested with 16 concurrent workers). `Stop` skips subagents and stale (>24h) sessions. |
| **Secrets, symlinks & permissions** | `render_standup_html.py` auto-redacts Bearer tokens, API keys, GH/Slack/AWS tokens, and DB passwords (`[REDACTED]`), blocks symlink/path-traversal image exfiltration, and locks `~/.agent-standups` (`0700`) and `standups.db` (`0600`). |

---

## Tradeoffs & Honest Limits

- **Token & latency overhead:** Expect roughly `+$0.008–$0.026` across a 3–4 turn Haiku sprint for ledger logging and HTML rendering, plus extra wall time when the agent spins up a headless browser to capture real screenshots instead of skipping visual checks (`96s` vs. `50s` below).
- **Hook coverage:** Automatic hooks are wired for **Claude Code** today. Codex, Antigravity, Cursor, and OpenCode run via `SKILL.md` + the same zero-dependency Python CLI scripts.
- **No background daemon:** Because the standup is a static `file://` HTML page (zero background server), clicking **Reject & Teach** copies a 1-line CLI command rather than writing directly to SQLite from the browser.
- **Narrow scope by design:** Does not replace codebase AST graphs or multi-agent sprint DAG orchestrators. It handles standup accountability, compaction-safe open loops, and cross-session human sign-off.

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
