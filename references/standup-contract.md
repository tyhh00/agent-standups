# Standup Output Contract & Anti-Slop Rubric

A standup exists for **fast human hand-waiving**: a reviewer should know in **15 seconds** whether work actually shipped, looks right visually, passed real checks, and left any open loops.

## The 3-Part Contract

| Section | Budget | Required Contents | Hard Failure Condition |
| :--- | :--- | :--- | :--- |
| **1. Verdict** | ≤ 5 lines | State (`SHIPPED` / `READY FOR REVIEW` / `IN PROGRESS` / `BLOCKED`), 1–2 sentence delta, branch/push/dirty state, exact decision needed from human | Claiming "shipped" when commits are unpushed or tests failed; burying blockers under prose |
| **2. Visual Output** | Concrete refs | Screenshots, before/after renders, preview URL, or full end-to-end trace artifact (no omitted middle steps) | Saying "looks clean" or "UI updated" without a real visual check or `[UNVERIFIED VISUALLY]` tag |
| **3. Engineering Output** | Compact list | Verification commands + real pass/fail output, `git diff --stat` summary, and explicit ledger delta (`Done` / `Open Loops` / `Timely Waits` / `Deferred`) | Reconstructing changes from memory instead of `collect_standup.py`; hiding deferred or unfinished tasks |

## Anti-Patterns Killed by This Contract
- **Wall-of-text recaps (>3,000 chars):** Replace narrative essays with the 3-part structure. Put deep logs in files/artifacts and link them.
- **"Committed locally, not pushed" surprises:** Always state `unpushed_commits` and `dirty` counts in the Verdict.
- **"Done" with unverified middle steps:** Show full end-to-end flow proofs (request → intermediate state → rendered output), not isolated unit claims.
- **Silent scope creep:** Out-of-scope ideas must appear under **Deferred Tangents (not touched)**, never silently modified.
- **Post-compaction amnesia:** Always run `collect_standup.py` first; never trust in-context memory after a `/compact` or auto-compaction.
