# Empirical Methodology & Anonymized Benchmark Data

Why does `agent-standups` exist? Before designing a single rule, we ran a methodological quantitative and forensic audit over 10 months of real production coding-agent usage.

## 1. Corpus Summary
All synthetic scratchpad, temporary, and automated eval/probe directories (347 directories / 154 files) were excluded before analysis.

| Dataset | Scope | Volume | Time Window |
| :--- | :--- | :--- | :--- |
| **Longitudinal Prompt History** | User prompt log | **10,731 prompts** across **613 sessions** (299 sessions w/ 5+ turns; 158 long sessions w/ 15+ turns) | 10 months (Feb – Dec 2026) |
| **Full Top-Level Transcripts** | Complete session JSONLs | **56 top-level sessions** (46 substantive w/ ≥3 human turns), **58,883 tool calls** (4.09 GB) | 5 months (Jul – Dec 2026) |
| **Subagent Transcripts** | Spawned worker JSONLs | **923 subagent transcripts**, **107,461 tool calls** (5.29 GB) | 5 months (Jul – Dec 2026) |
| **Combined Tool Telemetry** | Top-level + subagents | **166,344 total tool calls** | — |

## 2. Precision & De-Noising Controls
To prevent inflated rates, three classes of measurement noise were explicitly stripped:
1. **System-injected user records:** Auto-compaction continuation summaries and system artifact wrappers stored under `role: user` were removed prior to turn counting and pushback detection (reducing raw completion pushback from 41.3% → **32.3% clean human verbal pushback**).
2. **Screenshot path strings:** File paths containing the word `Screenshot` were stripped before running verbal pushback classification.
3. **Code heredocs containing `sleep`:** Shell `<<EOF` blocks were stripped before counting blocking shell `sleep N` polling calls (reducing raw matches from 1,361 → **1,248 real shell `sleep` polls**).

## 3. Core Quantitative Findings

### A. Completion Pushback & Missing Standup Delegation
- **32.3%** (`348 / 1,076`) of assistant completion turns followed by a human reply drew immediate verbal pushback:
  - **20.1%** (`216 / 1,076`) — broken, wrong, or inadequate output
  - **11.3%** (`122 / 1,076`) — demanding proof, verification, or end-to-end audit
  - **5.6%** (`60 / 1,076`) — too verbose, rambling, or process friction
  - **2.7%** (`29 / 1,076`) — forgotten, incomplete, or unpushed work
  - **1.6%** (`17 / 1,076`) — sidetracking or wrong direction
- **Subagent Role Distribution (all 823 top-level subagent calls):**
  - Implementation / Build / Fix: **441 (53.6%)**
  - Verification / QA / Forensics: **192 (23.3%)**
  - Codebase Exploration / Planning: **148 (18.0%)**
  - External Research / Inspiration: **40 (4.9%)**
  - **Reporting / Standups / Visual Proof: 2 (0.2%)**
- **Reactive-only visual proof:** Visual/artifact tools were used proactively (before the user asked for proof/status) in only **28.6%** (`10 / 35`) of sessions that used them. Even a dedicated visual-proof skill was explicitly forced by the user **62.8%** (`27 / 43`) of the time.
- **Accelerating friction over time:** Monthly standup/proof/quality friction climbed from **1.2%–2.7%** of prompts (Mar–Aug) to **5.5%** (Sep), **4.6%** (Oct), **9.8%** (Nov), and **10.8%** (Dec)—proving prompt-only rules do not hold as session complexity scales.

### B. Zero Structured Task Tracking, Compaction Amnesia & Blocking Sleeps
- **0 / 166,344** structured task-tool calls (`TodoWrite`, `TaskCreate`, `TaskUpdate`, `TaskList`, `TaskGet`).
- **1,248** real shell `sleep N` polling commands across **70%** (`39 / 56`) of full sessions (~**429 minutes** blocked waiting) versus **15** `ScheduleWakeup` calls, **71** `Monitor` calls, and **0** `CronCreate` calls.
- **116 auto-compactions** across **57%** (`32 / 56`) of full sessions plus **237 manual `/compact`** commands in prompt history—erasing unlogged tasks and intermediate changes.
- In long sessions (15+ turns, `n = 158`): **27.2%** hit sidetracking/unasked edits, **15.2%** required explicit user instructions to track progress in a file, and **15.2%** had manual async/timely wait chasing.

### C. Default Blindness to Inspirations & Existing Patterns
- Top-level `WebSearch` represented just **0.19%** (`111 / 58,883`) of all top-level tool calls.
- Across **36 substantive design/product/UI/architecture sessions**, only **11.1%** (`4 / 36`) ran a proactive top-level inspiration/benchmark search before user prompting; **61.1%** (`22 / 36`) ran zero inspiration search even including all 923 subagents.
- In long sessions (15+ turns, `n = 158`), **31.0%** (`49 / 158`) required the user to explicitly ask the agent to look up best practices, competitors, or existing codebase UI patterns.
