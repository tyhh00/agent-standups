# Standup Output Contract & Anti-Slop Rubric

A standup exists for **15-second human hand-waiving**: a reviewer should immediately see whether work shipped, looks right visually, passed real checks, and left any open loops—**without reading a markdown file or a wall of text**.

## Delivery Surface Rule
- **Primary:** Native in-product visual HTML artifact (Claude Artifact / inline interactive widget) OR self-contained `.agent-standups/standup.html` rendered via `scripts/render_standup_html.py` (with Current + History tabs, click-to-zoom embedded screenshots, and 1-click "See underneath" trace drawers).
- **Chat accompaniment:** Maximum **5 lines** (State, Changed, Git reality, Decision needed, Artifact link).
- **Hard ban:** Never write `STANDUP.md`, `SUMMARY.md`, `REPORT.md`, or multi-screen markdown recaps.
- **Honesty levels:** Explicitly separate `built` (compiles), `wired` (API/unit tested), and `verified-ui` (watched render on real UI). Never let a `curl` 200 masquerade as a verified UI journey.
- **True NOW:** The Current tab shows only what holds today. Move superseded runs to the History tab—never leave yesterday's broken claim next to today's fix.
- **Open it before handing over:** Inspect the rendered standup as a fresh reviewer before sending. Whatever you'd still have to explain in chat belongs on the page.

## The 3-Part Contract

| Section | Budget | Required Contents | Hard Failure Condition |
| :--- | :--- | :--- | :--- |
| **1. Verdict** | ≤ 5 lines | State (`SHIPPED` / `READY FOR REVIEW` / `IN PROGRESS` / `BLOCKED`), 1–2 sentence delta, branch/push/dirty state, exact decision needed | Claiming "shipped" when commits are unpushed or tests failed; burying blockers |
| **2. Visual Output** | Visual proof | Embedded screenshots, before/after renders, preview URL, or full end-to-end trace | Saying "looks clean" without a real visual check or loud `UNVERIFIED VISUALLY` badge |
| **3. Engineering Output** | Grounded badges | Verification commands + real pass/fail output, collapsible `git diff --stat`, and exact ledger delta (`Done` / `Open Loops` / `Timely Waits` / `Deferred`) | Reconstructing changes from memory instead of `collect_standup.py`; hiding unfinished tasks |
