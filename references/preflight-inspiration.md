# Pre-Flight Inspiration & Existing-Pattern Playbook

Empirical session audits show coding agents proactively search for inspirations or benchmarks in only **11.1%** of design/product/UI sessions—and frequently ignore sibling UI/components already built in the same repo.

## When to Run the 60-Second Inspiration Check
Run **before writing line 1 of code** whenever a task involves:
- UI/UX layout, visual design, animations, dashboards, landing pages, or onboarding flows
- Product positioning, hero copy, microcopy, or pricing/plan UX
- System/API/workflow architecture where established patterns exist

**Skip external search** for purely mechanical bugfixes, typo fixes, renames, or isolated 1-file fixes.

## The Two-Half Check

### Half 1 — Existing Codebase Patterns (Always First, ~20 seconds)
1. Locate 2–3 existing sibling pages, components, styles, or handlers in the current repo.
2. Extract concrete invariants: spacing, radius, color tokens, typography scale, error-state patterns, naming conventions, auth wrappers.
3. Log them:
   ```bash
   python3 "$SKILL_DIR/scripts/ledger.py" inspire \
     --kind internal \
     --source "<file path>" \
     --takeaway "<exact convention to preserve>"
   ```

### Half 2 — External Inspirations (2 Targeted Queries, ~40 seconds)
Run **two sharp searches** (not ten) to ground decisions in real references instead of generic model defaults:
- **Query 1 (Best-in-class pattern):** How top products or libraries solve this exact interaction/architecture.
- **Query 2 (Failure modes / anti-patterns):** Common UX mistakes or production gotchas to avoid.
- Log the 1–2 concrete takeaways you are actually applying:
  ```bash
  python3 "$SKILL_DIR/scripts/ledger.py" inspire \
    --kind external \
    --source "<url or reference>" \
    --takeaway "<concrete pattern adopted or mistake avoided>"
  ```
