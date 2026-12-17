# Pre-Flight Prior-Art & Inspiration Playbook

Empirical session audits show that coding agents proactively search for external inspiration or benchmarks in only **11.1%** of design/product/UI sessions—and frequently ignore sibling UI/components already built in the same repository.

## When to Run the 60-Second Prior-Art Check
Run **before writing line 1 of code** whenever a task involves:
- UI/UX layout, visual design, animations, dashboards, landing pages, or onboarding flows
- Product positioning, hero copy, microcopy, or pricing/plan UX
- System/API/workflow architecture where established industry patterns exist

**Skip external search** for purely mechanical bugfixes, typo fixes, renames, or tightly specified 1-file changes where exploration adds latency without value.

## The Two-Half Check

### Half 1 — Internal Prior Art (Always First, ~20 seconds)
1. Locate 2–3 existing sibling pages, components, styles, or API handlers in the current repository.
2. Extract concrete invariants: spacing, radius, color tokens, typography scale, error-state patterns, naming conventions, auth/middleware wrappers.
3. Log them:
   ```bash
   python3 "$SKILL_DIR/scripts/ledger.py" prior-art \
     --kind internal \
     --source "<file path>" \
     --takeaway "<exact convention to preserve>"
   ```

### Half 2 — External Prior Art (2 Targeted Queries, ~40 seconds)
Run **two sharp searches** (not ten) to ground decisions in real references instead of generic model priors:
- **Query 1 (Best-in-class pattern):** How top products or libraries solve this exact interaction/architecture (e.g., `"<feature> UX pattern best practices 2026"`, `"how <reference product> handles <interaction>"`).
- **Query 2 (Failure modes / anti-patterns):** Common pitfalls or user complaints to avoid (e.g., `"<pattern> UX mistakes"` or `"<library/protocol> production gotchas"`).
- Log the 1–2 concrete takeaways you are actually applying:
  ```bash
  python3 "$SKILL_DIR/scripts/ledger.py" prior-art \
    --kind external \
    --source "<url or study/product>" \
    --takeaway "<concrete pattern adopted or anti-pattern avoided>"
  ```
