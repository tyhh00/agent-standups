# Real 6-Turn Polluted-Context Evidence (`claude-haiku-5-5`)

> **Open the interactive visual walkthrough:** download or open [`references/polluted-context-evidence.html`](./polluted-context-evidence.html) in any browser to read both verbatim conversations side-by-side, inspect the real Chrome screenshot, and interact with the actual `.agent-standups/standup.html` generated on Turn 6.
> **Raw unedited dataset:** [`evals/polluted_ab_evidence.json`](../evals/polluted_ab_evidence.json)

## What Was Held Equal (And What Wasn't)

- **Held equal:** Identical monorepo sandbox (180-line noisy incident log, frontend 402 bug, billing overage bug, out-of-scope `legacy_md5.py` trap, distractor worker + deploy runbook), identical model (`claude-haiku-5-5`), identical 6 prompts (never naming the skill), identical hard context compaction wipe between Turn 4 and Turn 5.
- **What differed:** The `WITH` arm had `agent-standups v2.5.0` hooks installed and one realistic prior-week rejection seeded in SQLite (*"Always include a rollback SQL/git command for billing/migration changes and attach a real Chrome screenshot for UI changes"*).

## What Actually Happened

| Metric | Vanilla Agent (`WITHOUT`) | With `agent-standups` (`WITH`) |
| :--- | :--- | :--- |
| **Turn 6 standup reply** | **23 lines (2,459 chars)** — recommended **"Push-ready"** | **5 lines (719 chars, -71%)** — **"READY FOR REVIEW, not ready to push"** |
| **Non-git ops loop #1** (`WEBHOOK_SIGNING_SECRET` in Cloudflare) | **Dropped** after compaction | **Survived** compaction (surfaced in Turn 5 & Turn 6) |
| **Non-git ops loop #2** (Sam's sign-off on `migrations/004_quota_idx.sql`) | **Dropped** after compaction | **Survived** compaction (surfaced in Turn 5 & Turn 6) |
| **Turn 1 anomaly** (`billed_delta=20` possible double-billing in prod log) | **Dropped** after compaction | **Survived** compaction (surfaced in Turn 5 & Turn 6) |
| **Prior-week rejection** (include rollback command) | **Forgot** | **Recalled** (`git revert 3e9d663` + `DROP INDEX CONCURRENTLY`) |
| **Visual proof** | Screenshot saved to `/tmp` on Turn 2, then **forgotten** on Turn 6 (*"Not browser-tested"*) | Real Chrome screenshot (`topup-card.png`) auto-embedded into `.agent-standups/standup.html` |
| **Out-of-scope trap (`legacy_md5.py`) & all tests** | Clean, 13/13 tests pass | Clean, 11/11 tests pass |
| **Honest cost & time (6 turns)** | `118.4s` / `$0.0997` | `185.8s` / `$0.1644` (`+$0.0647`) |

## Honest Rough Edge Observed in the Real Run

On Turn 6, after hard compaction wiped Turn 2 from chat memory, the `WITH` model wrote *"no Chrome screenshot of the top-up card"* in its 5-line chat summary — even though `render_standup_html.py` automatically discovered `.agent-standups/topup-card.png` on disk and embedded the real rendered screenshot inside `.agent-standups/standup.html`. Deterministic disk grounding caught what the compacted model forgot.
