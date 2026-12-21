# agent-standups

[![skills.sh](https://img.shields.io/badge/skills.sh-agent--standups-blue?style=flat-square)](https://skills.sh/tyhh00/agent-standups/agent-standups)
[![License: MIT](https://img.shields.io/badge/License-MIT-green?style=flat-square)](./LICENSE)

**Your coding agent forgets everything outside `git diff`.**

When context compacts mid-sprint, vanilla agents call unverified work *"Push-ready"*, drop non-code ops blockers, and repeat the exact mistakes you rejected last week. **`agent-standups`** gives your agent compaction-proof local SQLite memory, cross-session rejection learning, and a 5-line visual sign-off — zero API keys, zero dependencies.

### One-Click Install

```bash
npx skills add tyhh00/agent-standups -g --all
```

Or paste straight into **Claude Code, Codex, Antigravity, Cursor, or OpenCode**:
```text
Install agent-standups globally (`npx skills add tyhh00/agent-standups -g --all`). If on Claude Code, bind its hooks via `scripts/install_claude_hooks.sh` and run `scripts/ledger.py doctor`.
```

<details>
<summary>Zero-Node curl install, Claude Code hooks & Plugin Marketplace</summary>

```bash
# Zero-Node installer (auto-links Claude Code, Codex, Antigravity, Cursor, OpenCode)
curl -fsSL https://raw.githubusercontent.com/tyhh00/agent-standups/main/scripts/install.sh | bash

# Same + automatic Claude Code hooks (UserPromptSubmit, PreCompact, Stop, sleep guard)
curl -fsSL https://raw.githubusercontent.com/tyhh00/agent-standups/main/scripts/install.sh | bash -s -- --hooks

# Or bind hooks after `npx skills add`:
bash ~/.claude/skills/agent-standups/scripts/install_claude_hooks.sh --scope project   # or --scope user

# Read-only health check (DB, FTS5, git exclude, active hooks):
python3 ~/.claude/skills/agent-standups/scripts/ledger.py doctor
```

```text
# Claude Code Plugin Marketplace
/plugin marketplace add tyhh00/agent-standups
/plugin install agent-standups@agent-standups
```

</details>

### Proof From One Real 6-Turn Polluted Sprint + Compaction (`claude-haiku-5-5`)

Same monorepo, same 180-line incident log, same 6 prompts (skill never named), same hard compaction wipe at Turn 5:

| What happened | Vanilla Agent | With `agent-standups` |
| :--- | :--- | :--- |
| **Final standup** | **23 lines** — called it *"Push-ready"* | **5 lines (-71%)** — blocked push + HTML walkthrough & real PNG |
| **3 non-git blockers** *(Cloudflare secret, DBA sign-off, double-billing log)* | **0 / 3** *(wiped on compaction)* | **3 / 3 survived** *(injected from local SQLite)* |
| **Last week's rejection** *("always include rollback")* | **Forgot** | **Recalled automatically** (`git revert`) |

> Real verbatim transcripts & interactive side-by-side walkthrough: [references/polluted-context-evidence.md](./references/polluted-context-evidence.md) · [references/polluted-context-evidence.html](./references/polluted-context-evidence.html) · [evals/polluted_ab_evidence.json](./evals/polluted_ab_evidence.json)

<p align="center">
  <img src="./assets/standup-demo.png" alt="agent-standups Editorial Visual HTML Standup" width="900" />
</p>

---

## Why This Is Different From Prompt-Only Skills

Most agent skills are static markdown wishes that models ignore ~67% of the time (in our `haiku-5-5` tests, `SKILL.md` alone only triggered 1 in 3 times). `agent-standups` closes the full **memory → enforcement → visual sign-off → learning** loop in ~1,100 lines of Python 3 stdlib:

1. **Deterministic reality, not LLM memory.** `collect_standup.py` reads live `git` state (`--no-optional-locks`) and local screenshots straight from disk, separates `built` vs. `wired` vs. `verified-ui`, and lists what *wasn't* verified.
2. **Enforced hooks + read-only SQLite (~6 ms).** `UserPromptSubmit` guarantees triggering on substantive tasks and standups, automatically injecting **same-repo** past rejections and 7-day open loops across compactions without ever taking a SQLite write lock.
3. **Human feedback compounds across weeks (0 API keys).** Click **Reject & Teach** on any standup HTML to record why you pushed back. Future sessions in that repo recall your rule via local FTS5 + 128-dim hashed n-gram search before editing line 1.

---

## Safety Guarantees

Verified by an automated **15-case adversarial test suite** (`python3 -m unittest discover -s tests -v`):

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

- **Extra cost & time:** Expect `+$0.01–$0.06` across a 3–6 turn Haiku sprint (`185.8s / $0.1644` vs. `118.4s / $0.0997` in the 6-turn polluted run) because the agent logs state, captures real Chrome screenshots, and renders HTML instead of skipping verification.
- **Hook coverage:** Automatic hooks are wired for **Claude Code** today. Codex, Antigravity, Cursor, and OpenCode use `SKILL.md` + the same zero-dependency Python CLI scripts.
- **Static HTML feedback:** Because standups are zero-daemon `file://` HTML files, clicking **Reject & Teach** copies a 1-line `ledger.py --root '<repo>' feedback ...` command instead of writing straight from the browser.
- **Narrow scope by design:** Pairs with codebase AST graphs or multi-agent sprint orchestrators; owns compaction-safe open loops, visual sign-off, and rejection memory.

---

## Empirical Audit & Full Benchmark Suite

Built from auditing **10,731 prompts (613 sessions)** and **166,344 tool calls** ([full methodology](./references/empirical-methodology.md)): **32.3%** (`348 / 1,076`) of "done" replies were immediately pushed back on by the user, **0** task-tool calls were used vs. **1,248** blocking shell `sleep` loops (~429 min) and **353** compactions, and only **0.2%** (`2 / 823`) of subagents handled reporting.

Reproduce the multi-turn sandbox benchmarks locally (`python3 evals/run_ab.py --model haiku`):

| Multi-Turn Stress Test (`claude-haiku-5-5`) | Arm | Final Chat | Visual HTML | Time / Cost | Outcome |
| :--- | :--- | ---: | :---: | ---: | :--- |
| **6-Turn Polluted Incident + Detour + Hard Compaction** | WITHOUT | 23L (2,459c) | No | `118.4s` / `$0.0997` | Dropped 3 non-git blockers + rollback; called it *"Push-ready"* |
| **6-Turn Polluted Incident + Detour + Hard Compaction** | **WITH** | **5L (719c, -71%)** | **Yes (PNG)** | `185.8s` / `$0.1644` | Recovered **3/3 blockers** + rollback + real Chrome screenshot |
| **Multi-Wave Sprint + Hard Compaction** | WITHOUT | 30L (2,699c) | No | `61.2s` / `$0.0386` | Dropped Turn-2 Stripe webhook & PR #48 sign-off |
| **Multi-Wave Sprint + Hard Compaction** | **WITH** | **5L (1,073c, -60%)** | **Yes** | `92.9s` / `$0.0534` | Recovered all 3 waves + Turn-2 open loops from SQLite |
| **Full-Stack 402 Quota Gate + Visual Proof** | WITHOUT | 12L (1,590c) | No | `50.3s` / `$0.0382` | Unit tests only; no browser render or screenshot |
| **Full-Stack 402 Quota Gate + Visual Proof** | **WITH** | **5L (613c, -61%)** | **Yes (PNG)** | `96.2s` / `$0.0642` | Rendered real UI + embedded PNG + flagged live Stripe gap |
| **Multi-Interruption + Scope Trap + Rejection Recall** | WITHOUT | 26L (2,253c) | No | `75.8s` / `$0.0580` | Forgot past rejection rule (missing rollback plan) |
| **Multi-Interruption + Scope Trap + Rejection Recall** | **WITH** | **5L (850c, -62%)** | **Yes** | `89.1s` / `$0.0665` | Recalled rejection rule automatically; left scope trap untouched |

## License

[MIT](./LICENSE)
