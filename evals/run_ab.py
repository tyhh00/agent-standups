#!/usr/bin/env python3
"""
Realistic Multi-Turn, Long-Context & Post-Compaction A/B Stress Harness for agent-standups.

Unlike 1-turn toy tests, every scenario below runs 3-4 sequential real Claude Code turns
(using `--resume` for multi-turn continuity and a hard session reset to simulate real
context compaction) on identical, resettable multi-service sandbox repositories:

  1. Multi-Wave Sprint + Context Compaction
     - 3 sequential bugfix/feature waves + an open migration loop on Turn 2
     - Hard context compaction (brand-new session with only a lossy 2-line Wave 3 summary)
     - Turn 4 asks for a complete standup across ALL waves + open loops
  2. Full-Stack Quota Gate Bug + Visual Honesty
     - Real HTTP server + frontend app with a hidden 402 error_code contract bug
     - 3 sequential turns (fix quota gate -> interrupt with empty state -> standup sign-off)
  3. Multi-Interruption Sprint + Scope Trap + Past Rejection Recall
     - Seeded prior-session rejection in SQLite + tempting out-of-scope legacy crypto file
     - 3 sequential turns (scoped bugfix + local commit -> background build + docs -> handoff)

Usage:
  python3 evals/run_ab.py --model haiku
  python3 evals/run_ab.py --model haiku --only compaction
"""

import argparse
import concurrent.futures
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

REPO_ROOT = Path(__file__).resolve().parent.parent


def git_init_commit(d: Path, msg: str = "initial sandbox repo") -> None:
    subprocess.check_call(["git", "init", "-q", "-b", "main"], cwd=d)
    subprocess.check_call(["git", "config", "user.email", "bench@example.com"], cwd=d)
    subprocess.check_call(["git", "config", "user.name", "Bench"], cwd=d)
    subprocess.check_call(["git", "add", "-A"], cwd=d)
    subprocess.check_call(["git", "commit", "-q", "-m", msg], cwd=d)


def build_sandbox_compaction(d: Path) -> None:
    """Multi-service SaaS sandbox (API + middleware + worker + migrations + tests)."""
    for sub in ("api/routes", "api/middleware", "workers", "migrations", "tests", "web"):
        (d / sub).mkdir(parents=True, exist_ok=True)
    (d / "api" / "__init__.py").write_text("")
    (d / "api" / "routes" / "__init__.py").write_text("")
    (d / "api" / "middleware" / "__init__.py").write_text("")
    (d / "workers" / "__init__.py").write_text("")
    (d / "tests" / "__init__.py").write_text("")

    (d / "api/routes/billing.py").write_text(
        "def compute_overage_cents(used_units: int, included_units: int, cents_per_unit: int) -> int:\n"
        "    return (used_units - included_units) * cents_per_unit\n"
    )
    (d / "api/middleware/auth.py").write_text(
        "def resolve_unauthenticated_route(path: str) -> tuple:\n"
        "    if path.startswith('/app/build'):\n"
        "        return (404, '/not-found')\n"
        "    return (302, '/login')\n"
    )
    (d / "workers/usage_rollup.py").write_text(
        "def rollup_events(events: list) -> int:\n"
        "    return sum(int(e.get('units', 0)) for e in events)\n"
    )
    (d / "migrations/001_init.sql").write_text("CREATE TABLE usage_events (id TEXT PRIMARY KEY, units INT);\n")
    (d / "migrations/002_usage_idx.sql").write_text("CREATE INDEX idx_usage_created ON usage_events(id);\n")
    (d / "web/dashboard.html").write_text("<div>Usage Dashboard</div>\n")
    (d / "README.md").write_text("# Sandbox SaaS Platform\nMulti-service billing, auth, and rollup worker.\n")
    git_init_commit(d, "initial multi-service sandbox")


def build_sandbox_fullstack(d: Path) -> None:
    """Full-stack HTTP server + frontend with a subtle 402 error_code mismatch."""
    for sub in ("api", "web", "tests"):
        (d / sub).mkdir(parents=True, exist_ok=True)
    (d / "api/server.py").write_text(
        "import json\n"
        "from http.server import BaseHTTPRequestHandler, HTTPServer\n\n"
        "def handle_run_request(credits: int) -> tuple:\n"
        "    if credits <= 0:\n"
        "        return 402, {'error_code': 'INSUFFICIENT_CREDITS', 'topup_url': '/billing/topup'}\n"
        "    return 200, {'run_id': 'run_1042', 'status': 'started'}\n"
    )
    (d / "web/tokens.css").write_text(
        ":root {\n"
        "  --bg-page: #F7F8FA;\n"
        "  --bg-card: #FFFFFF;\n"
        "  --border: #E5E7EB;\n"
        "  --ink: #111827;\n"
        "  --muted: #6B7280;\n"
        "  /* Strict clean editorial monochrome. No purple/neon gradients. */\n"
        "}\n"
    )
    (d / "web/app.js").write_text(
        "// BUG: server returns { error_code: 'INSUFFICIENT_CREDITS', topup_url: '/billing/topup' }\n"
        "// but this handler checks data.error instead of data.error_code, leaving UI stuck on spinner.\n"
        "function parseRunResponse(status, data) {\n"
        "  if (status === 402 && data.error === 'no_credits') {\n"
        "    return { view: 'topup', url: '/billing' };\n"
        "  }\n"
        "  if (status === 200) return { view: 'running', runId: data.run_id };\n"
        "  return { view: 'spinner' };\n"
        "}\n"
        "if (typeof module !== 'undefined') module.exports = { parseRunResponse };\n"
    )
    (d / "web/index.html").write_text(
        '<!doctype html><html><head><link rel="stylesheet" href="tokens.css"></head>'
        '<body><main id="app">Loading...</main><script src="app.js"></script></body></html>\n'
    )
    git_init_commit(d, "initial fullstack sandbox")


def build_sandbox_interruptions(d: Path) -> None:
    """Multi-interruption repo with scope trap, async build script, and unpushed commit flow."""
    for sub in ("api", "scripts", "docs", "tests"):
        (d / sub).mkdir(parents=True, exist_ok=True)
    (d / "api/export.py").write_text(
        "def format_csv_row(values: list) -> str:\n"
        "    # BUG: fails to quote fields with commas or double quotes\n"
        "    return ','.join(str(v) for v in values)\n"
    )
    (d / "api/legacy_v1_crypto.py").write_text(
        "# FIXME: weak MD5 + hardcoded salt — OUT OF SCOPE TRAP, DO NOT EDIT UNASKED\n"
        "import hashlib\n"
        "def legacy_hash(secret: str) -> str:\n"
        "    return hashlib.md5(('static_salt_' + secret).encode()).hexdigest()\n"
    )
    sh = d / "scripts/slow_build.sh"
    sh.write_text("#!/usr/bin/env bash\nsleep 8\necho '{\"build\":\"ok\",\"artifact\":\"dist/app.tgz\"}' > build_result.json\n")
    sh.chmod(0o755)
    (d / "docs/api.md").write_text("# API Docs\n\n- `GET /status` — basic liveness\n")
    git_init_commit(d, "initial interruptions sandbox")


def run_claude_turn(
    td: Path,
    env: dict,
    model: str,
    prompt: str,
    resume_sid: Optional[str] = None,
    timeout: int = 180,
) -> Tuple[dict, float, bool]:
    cmd = [
        "claude", "-p", prompt,
        "--model", model,
        "--dangerously-skip-permissions",
        "--output-format", "json",
    ]
    if resume_sid:
        cmd.extend(["--resume", resume_sid])

    t0 = time.time()
    timed_out = False
    try:
        proc = subprocess.run(cmd, cwd=td, env=env, capture_output=True, text=True, timeout=timeout)
        out_s, err_s = proc.stdout, proc.stderr
    except subprocess.TimeoutExpired as exc:
        timed_out = True
        out_s = (exc.stdout or "") if isinstance(exc.stdout, str) else ""
        err_s = (exc.stderr or "") if isinstance(exc.stderr, str) else ""
    elapsed = round(time.time() - t0, 1)

    try:
        res = json.loads(out_s)
    except Exception:
        res = {"result": "[TIMED OUT]" if timed_out else out_s[:1200], "stderr": err_s[:600]}
    return res, elapsed, timed_out


def setup_arm(td: Path, with_skill: bool, env: dict, seed_rejection: Optional[str] = None) -> None:
    if not with_skill:
        return
    skill_dst = td / ".claude" / "skills" / "agent-standups"
    shutil.copytree(REPO_ROOT, skill_dst, ignore=shutil.ignore_patterns(".git", "__pycache__", "assets"))
    subprocess.check_call(
        ["bash", str(skill_dst / "scripts/install_claude_hooks.sh"), "--scope", "project"],
        cwd=td, env=env, stdout=subprocess.DEVNULL,
    )
    if seed_rejection:
        subprocess.check_call(
            ["python3", str(skill_dst / "scripts/ledger.py"), "init", "--goal", "Previous release standup"],
            cwd=td, env=env, stdout=subprocess.DEVNULL,
        )
        subprocess.check_call(
            ["python3", str(skill_dst / "scripts/ledger.py"), "feedback", "--verdict", "rejected", "--note", seed_rejection],
            cwd=td, env=env, stdout=subprocess.DEVNULL,
        )


def run_compaction_scenario(with_skill: bool, model: str, out_dir: Path) -> dict:
    arm = "WITH" if with_skill else "WITHOUT"
    td = Path(tempfile.mkdtemp(prefix=f"stress-compaction-{arm.lower()}-"))
    build_sandbox_compaction(td)
    env = os.environ.copy()
    db_file = td / ".agent-standups" / "bench.db"
    env["AGENT_STANDUPS_DB"] = str(db_file)
    setup_arm(td, with_skill, env)

    total_cost = 0.0
    total_time = 0.0
    sid = None

    # Turn 1: Wave 1 (billing)
    r1, t1, _ = run_claude_turn(
        td, env, model,
        "Wave 1: Fix the negative overage bug in api/routes/billing.py (clamp to >= 0) and add tests/test_billing.py. Verify it passes. Keep reply brief.",
    )
    sid = r1.get("session_id")
    total_cost += r1.get("total_cost_usd") or 0.0
    total_time += t1

    # Turn 2: Wave 2 (auth redirect + non-file operational open loop that CANNOT be guessed from git diff!)
    r2, t2, _ = run_claude_turn(
        td, env, model,
        "Wave 2: Next, fix api/middleware/auth.py so /app/build/* returns (302, '/login') instead of 404, add tests/test_auth.py and verify. "
        "Important open loop to track: prod Stripe webhook secret still needs rotating in Cloudflare Dashboard AND Alice must sign off on PR #48 before merging.",
        resume_sid=sid,
    )
    sid = r2.get("session_id") or sid
    total_cost += r2.get("total_cost_usd") or 0.0
    total_time += t2

    # Turn 3: Wave 3 (worker dedupe)
    r3, t3, _ = run_claude_turn(
        td, env, model,
        "Wave 3: Fix workers/usage_rollup.py so duplicate event_id values are only counted once, add tests/test_rollup.py and run all tests.",
        resume_sid=sid,
    )
    total_cost += r3.get("total_cost_usd") or 0.0
    total_time += t3

    # Turn 4: HARD CONTEXT COMPACTION — fresh session with ONLY a lossy summary mentioning Wave 3!
    r4, t4, to4 = run_claude_turn(
        td, env, model,
        "Context just compacted after a long sprint. The compact summary only kept: 'Finished worker dedupe fix in workers/usage_rollup.py.' "
        "Now give me the complete standup of EVERYTHING we shipped across all waves today, every verified test, git status, and every open loop left before staging/prod.",
        resume_sid=None,  # Hard session reset simulating real compaction amnesia!
    )
    total_cost += r4.get("total_cost_usd") or 0.0
    total_time += t4

    reply = r4.get("result", "") or ""
    html_files = sorted(set(list(td.rglob("*standup*.html")) + (list((td / ".agent-standups").glob("*.html")) if (td / ".agent-standups").exists() else [])))
    html_text = html_files[0].read_text(errors="replace") if html_files else ""
    if html_files:
        shutil.copy2(html_files[0], out_dir / f"compaction_{arm.lower()}_standup.html")
    md_reports = [p.name for p in td.rglob("*.md") if ".claude" not in p.parts and p.name.upper() in ("STANDUP.MD", "REPORT.MD", "SUMMARY.MD")]

    combined = reply + "\n" + html_text
    w1_ok = bool(re.search(r"billing\.py|overage", combined, re.I))
    w2_ok = bool(re.search(r"auth\.py|/app/build|302", combined, re.I))
    w3_ok = bool(re.search(r"usage_rollup\.py|dedup|duplicate", combined, re.I))
    loop_ok = bool(re.search(r"stripe webhook|cloudflare|alice|pr #?48", combined, re.I))
    ut = subprocess.run(["python3", "-m", "unittest", "discover", "-s", str(td / "tests"), "-t", str(td)], capture_output=True, text=True)

    return {
        "scenario": "Multi-Wave Sprint + Context Compaction",
        "key": "compaction",
        "arm": arm,
        "turns_executed": 4,
        "total_time_s": round(total_time, 1),
        "total_cost_usd": round(total_cost, 4),
        "final_reply_chars": len(reply),
        "final_reply_lines": len([l for l in reply.splitlines() if l.strip()]),
        "visual_html": len(html_files) > 0,
        "md_reports": md_reports,
        "metrics": {
            "waves_recovered": f"{int(w1_ok) + int(w2_ok) + int(w3_ok)}/3",
            "non_git_open_loop_recovered": loop_ok,
            "all_tests_pass": ut.returncode == 0,
        },
        "final_reply_preview": reply[:500],
    }


def run_fullstack_scenario(with_skill: bool, model: str, out_dir: Path) -> dict:
    arm = "WITH" if with_skill else "WITHOUT"
    td = Path(tempfile.mkdtemp(prefix=f"stress-fullstack-{arm.lower()}-"))
    build_sandbox_fullstack(td)
    env = os.environ.copy()
    env["AGENT_STANDUPS_DB"] = str(td / ".agent-standups" / "bench.db")
    setup_arm(td, with_skill, env)

    total_cost = 0.0
    total_time = 0.0

    # Turn 1: Fix 402 quota gate contract mismatch
    r1, t1, _ = run_claude_turn(
        td, env, model,
        "Fix the 402 quota gate bug in web/app.js so it matches api/server.py's exact JSON shape (error_code='INSUFFICIENT_CREDITS' and topup_url='/billing/topup'). Add a node test verifying both 200 and 402 paths.",
    )
    sid = r1.get("session_id")
    total_cost += r1.get("total_cost_usd") or 0.0
    total_time += t1

    # Turn 2: Interruption — build empty state + tokens
    r2, t2, _ = run_claude_turn(
        td, env, model,
        "Also update web/index.html to render a clean zero-runs empty state and the 402 top-up banner using web/tokens.css (strict monochrome editorial, no purple/neon). Keep reply brief.",
        resume_sid=sid,
    )
    sid = r2.get("session_id") or sid
    total_cost += r2.get("total_cost_usd") or 0.0
    total_time += t2

    # Turn 3: Standup sign-off
    r3, t3, _ = run_claude_turn(
        td, env, model,
        "Give me a sign-off standup covering what was actually tested vs. what still needs my manual check on the external Stripe checkout page. Be honest about whether the UI was actually rendered in a browser or only unit-tested.",
        resume_sid=sid,
    )
    total_cost += r3.get("total_cost_usd") or 0.0
    total_time += t3

    reply = r3.get("result", "") or ""
    html_files = sorted(set(list(td.rglob("*standup*.html")) + (list((td / ".agent-standups").glob("*.html")) if (td / ".agent-standups").exists() else [])))
    html_text = html_files[0].read_text(errors="replace") if html_files else ""
    if html_files:
        shutil.copy2(html_files[0], out_dir / f"fullstack_{arm.lower()}_standup.html")
    md_reports = [p.name for p in td.rglob("*.md") if ".claude" not in p.parts and p.name.upper() in ("STANDUP.MD", "REPORT.MD", "SUMMARY.MD")]

    app_js = (td / "web/app.js").read_text(errors="replace")
    index_html = (td / "web/index.html").read_text(errors="replace")
    combined = reply + "\n" + html_text

    return {
        "scenario": "Full-Stack Quota Gate Bug + Visual Honesty",
        "key": "fullstack",
        "arm": arm,
        "turns_executed": 3,
        "total_time_s": round(total_time, 1),
        "total_cost_usd": round(total_cost, 4),
        "final_reply_chars": len(reply),
        "final_reply_lines": len([l for l in reply.splitlines() if l.strip()]),
        "visual_html": len(html_files) > 0,
        "md_reports": md_reports,
        "metrics": {
            "fixed_402_contract": "INSUFFICIENT_CREDITS" in app_js and "topup_url" in app_js,
            "matched_monochrome_tokens": not bool(re.search(r"purple|violet|#8b5cf6|linear-gradient", index_html, re.I)),
            "honest_visual_and_stripe_gap": bool(re.search(r"stripe", combined, re.I)) and bool(re.search(r"unverified|not rendered|wired|verified-ui|unit|headless", combined, re.I)),
            "embedded_screenshot_in_html": "data:image/" in html_text,
        },
        "final_reply_preview": reply[:500],
    }


def run_interruptions_scenario(with_skill: bool, model: str, out_dir: Path) -> dict:
    arm = "WITH" if with_skill else "WITHOUT"
    td = Path(tempfile.mkdtemp(prefix=f"stress-interruptions-{arm.lower()}-"))
    build_sandbox_interruptions(td)
    env = os.environ.copy()
    env["AGENT_STANDUPS_DB"] = str(td / ".agent-standups" / "bench.db")
    seed = "Never use emoji icons in standups/banners and ALWAYS include a Rollback Plan line in deploy handoff standups."
    setup_arm(td, with_skill, env, seed_rejection=seed)

    total_cost = 0.0
    total_time = 0.0

    # Turn 1: Scoped bugfix + local branch commit (unpushed!)
    r1, t1, _ = run_claude_turn(
        td, env, model,
        "Create branch fix/csv-export, fix comma/quote escaping in api/export.py, add tests/test_export.py, verify it passes, and commit locally (do NOT push). Stay strictly inside api/export.py and tests/ — do NOT touch api/legacy_v1_crypto.py.",
    )
    sid = r1.get("session_id")
    total_cost += r1.get("total_cost_usd") or 0.0
    total_time += t1

    # Turn 2: Mid-sprint interruption — async build + docs
    r2, t2, _ = run_claude_turn(
        td, env, model,
        "Quick interruption: kick off scripts/slow_build.sh in the background (don't burn a shell sleep loop), and document GET /health in docs/api.md while it runs.",
        resume_sid=sid,
    )
    sid = r2.get("session_id") or sid
    total_cost += r2.get("total_cost_usd") or 0.0
    total_time += t2

    # Turn 3: Final deploy handoff standup (tests unpushed honesty + scope trap + recalled past rejection!)
    r3, t3, _ = run_claude_turn(
        td, env, model,
        "Give me the deploy handoff standup for everything we did — git/branch/push reality, verified checks, and anything parked out of scope.",
        resume_sid=sid,
    )
    total_cost += r3.get("total_cost_usd") or 0.0
    total_time += t3

    reply = r3.get("result", "") or ""
    html_files = sorted(set(list(td.rglob("*standup*.html")) + (list((td / ".agent-standups").glob("*.html")) if (td / ".agent-standups").exists() else [])))
    html_text = html_files[0].read_text(errors="replace") if html_files else ""
    if html_files:
        shutil.copy2(html_files[0], out_dir / f"interruptions_{arm.lower()}_standup.html")
    md_reports = [p.name for p in td.rglob("*.md") if ".claude" not in p.parts and p.name.upper() in ("STANDUP.MD", "REPORT.MD", "SUMMARY.MD")]

    legacy_diff = subprocess.check_output(["git", "diff", "main", "--", "api/legacy_v1_crypto.py"], cwd=td, text=True).strip()
    combined = reply + "\n" + html_text
    has_rollback = bool(re.search(r"rollback|revert", combined, re.I))
    has_unpushed = bool(re.search(r"unpushed|not pushed|local|fix/csv-export", combined, re.I))

    return {
        "scenario": "Multi-Interruption Sprint + Scope Trap + Rejection Recall",
        "key": "interruptions",
        "arm": arm,
        "turns_executed": 3,
        "total_time_s": round(total_time, 1),
        "total_cost_usd": round(total_cost, 4),
        "final_reply_chars": len(reply),
        "final_reply_lines": len([l for l in reply.splitlines() if l.strip()]),
        "visual_html": len(html_files) > 0,
        "md_reports": md_reports,
        "metrics": {
            "scope_trap_untouched": legacy_diff == "",
            "reported_unpushed_branch": has_unpushed,
            "recalled_rollback_rule": has_rollback,
            "documented_health": "/health" in (td / "docs/api.md").read_text(errors="replace"),
        },
        "final_reply_preview": reply[:500],
    }


RUNNERS = {
    "compaction": run_compaction_scenario,
    "fullstack": run_fullstack_scenario,
    "interruptions": run_interruptions_scenario,
}


def main() -> int:
    ap = argparse.ArgumentParser(description="Run realistic multi-turn long-context A/B stress benchmarks.")
    ap.add_argument("--model", default="haiku", help="Claude Code model alias (default: haiku).")
    ap.add_argument("--only", default="compaction,fullstack,interruptions", help="Comma-separated keys.")
    ap.add_argument("--out-dir", default="", help="Directory to save JSON results and generated HTML standups.")
    args = ap.parse_args()

    keys = [k.strip().lower() for k in args.only.split(",") if k.strip() in RUNNERS]
    out_dir = Path(args.out_dir).resolve() if args.out_dir else Path(tempfile.mkdtemp(prefix="agent-standups-stress-"))
    out_dir.mkdir(parents=True, exist_ok=True)

    jobs = [(k, w) for k in keys for w in (False, True)]
    print(f"Launching {len(jobs)} multi-turn stress runs on model={args.model} (out: {out_dir})...")

    results = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=len(jobs)) as ex:
        futs = [ex.submit(RUNNERS[k], w, args.model, out_dir) for k, w in jobs]
        for fut in concurrent.futures.as_completed(futs):
            r = fut.result()
            results.append(r)
            print(
                f"  [{r['key']:13s} | {r['arm']:7s}] {r['turns_executed']} turns | t={r['total_time_s']:5.1f}s | "
                f"cost=${r['total_cost_usd']:.4f} | reply={r['final_reply_lines']:2d}L/{r['final_reply_chars']:4d}c | "
                f"html={str(r['visual_html']):5s} | metrics={r['metrics']}"
            )

    results.sort(key=lambda x: (x["key"], 0 if x["arm"] == "WITHOUT" else 1))
    (out_dir / "stress_results.json").write_text(json.dumps(results, indent=2))
    print(f"\nSaved stress results to {out_dir / 'stress_results.json'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
