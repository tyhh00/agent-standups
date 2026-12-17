#!/usr/bin/env python3
"""
Render a deterministic standup JSON bundle (from collect_standup.py) into a single,
self-contained visual HTML standup walkthrough:
  - Current tab (only what is true NOW) + History tab (prior runs one click away)
  - Verdict banner + hand-waive decision box
  - Journey walkthrough (what the user did/saw, big readable embedded screenshots,
    design choice at the step it shaped, and 1-click "See underneath" trace drawer)
  - Cases Verified (built / wired / verified-ui) vs. Honest Gaps (human-only / untested)
  - Collapsible git diffstat, commits, tasks, open loops, timely waits, and deferred tangents
Zero external dependencies (Python 3 stdlib only).
"""

import argparse
import base64
import html
import json
import mimetypes
import sys
import webbrowser
from pathlib import Path
from typing import Any, Dict, List, Optional

SCRIPT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_DIR))
from collect_standup import build_bundle  # noqa: E402
from ledger import find_root  # noqa: E402
from store import StandupStore, default_db_path  # noqa: E402


IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".gif"}


def esc(v: Any) -> str:
    return html.escape("" if v is None else str(v), quote=True)


def infer_state(bundle: Dict[str, Any], explicit: Optional[str]) -> str:
    if explicit:
        return explicit.upper()
    f = bundle.get("flags") or {}
    if f.get("has_failing_proofs"):
        return "BLOCKED"
    if f.get("has_pending_tasks") or f.get("has_active_waits"):
        return "IN PROGRESS"
    if f.get("has_unpushed_commits") or f.get("has_uncommitted_changes") or f.get("has_open_loops"):
        return "READY FOR REVIEW"
    return "SHIPPED"


def state_color(state: str) -> str:
    s = state.upper()
    if s == "SHIPPED":
        return "#22c55e"
    if s == "READY FOR REVIEW":
        return "#38bdf8"
    if s == "BLOCKED":
        return "#ef4444"
    return "#f59e0b"


def maybe_embed_image(ref: str, root: Path) -> Optional[str]:
    if not ref or ref.startswith(("http://", "https://", "data:")):
        return None
    p = Path(ref)
    if not p.is_absolute():
        p = (root / p).resolve()
    if not p.exists() or not p.is_file() or p.suffix.lower() not in IMAGE_EXTS:
        return None
    if p.stat().st_size > 4 * 1024 * 1024:
        return None
    mime, _ = mimetypes.guess_type(str(p))
    mime = mime or "image/png"
    b64 = base64.b64encode(p.read_bytes()).decode("ascii")
    return f"data:{mime};base64,{b64}"


def render_media(ref: str, root: Path) -> str:
    if not ref:
        return ""
    data_uri = maybe_embed_image(ref, root)
    if data_uri:
        return f'<img src="{data_uri}" alt="{esc(ref)}" class="shot" onclick="openZoom(this.src)" />'
    if ref.startswith(("http://", "https://")):
        return f'<a class="ext-link" href="{esc(ref)}" target="_blank" rel="noopener">{esc(ref)} &rarr;</a>'
    return f'<div class="ref-path"><code>{esc(ref)}</code></div>'


def render_html(bundle: Dict[str, Any], root: Path, state: str, summary: str, decision: str) -> str:
    ledger = bundle.get("ledger") or {}
    git = bundle.get("git") or {}
    flags = bundle.get("flags") or {}

    goal = ledger.get("goal") or "Session Standup"
    scope = ledger.get("scope") or ""
    done_tasks = ledger.get("tasks_done") or []
    rem_tasks = ledger.get("tasks_remaining") or []
    total_tasks = len(done_tasks) + len(rem_tasks)
    pct = int(round(100 * len(done_tasks) / total_tasks)) if total_tasks else 0

    steps = ledger.get("steps") or []
    visual_proofs = ledger.get("visual_proofs") or []
    eng_proofs = ledger.get("eng_proofs") or []
    gaps = ledger.get("gaps") or []
    inspirations = ledger.get("inspirations") or []
    open_loops = ledger.get("open_loops") or []
    active_waits = ledger.get("active_waits") or []
    deferred = ledger.get("deferred_tangents") or []
    history = ledger.get("history") or []

    badge_col = state_color(state)

    if git.get("is_git_repo"):
        dirty_n = git.get("staged_count", 0) + git.get("unstaged_count", 0) + git.get("untracked_count", 0)
        git_line = (
            f"Branch <code>{esc(git.get('branch'))}</code> @ <code>{esc(git.get('head'))}</code> · "
            f"{git.get('unpushed_commits', 0)} unpushed · "
            f"{'clean tree' if dirty_n == 0 else f'{dirty_n} dirty file(s)'}"
        )
    else:
        git_line = "Not a git repository"

    # Journey Walkthrough (Steps)
    journey_html = ""
    if steps:
        cards = []
        for s in steps:
            st = (s.get("status") or "pass").lower()
            pc = "#22c55e" if st == "pass" else ("#ef4444" if st == "fail" else "#f59e0b")
            wait_badge = f'<span class="pill">{s["wait_ms"]} ms</span>' if s.get("wait_ms") is not None else ""
            media_html = render_media(s.get("media", ""), root)
            underneath = (
                f'<details class="under"><summary>See underneath (trace &amp; data)</summary><pre>{esc(s["underneath"])}</pre></details>'
                if s.get("underneath") else ""
            )
            choice = (
                f'<div class="choice"><strong>Design choice:</strong> {esc(s["choice"])}</div>'
                if s.get("choice") else ""
            )
            cards.append(
                f'<article class="step-card">'
                f'<div class="step-head"><div><span class="step-id">{esc(s["id"])}</span> <strong>{esc(s["title"])}</strong></div>'
                f'<div style="display:flex;gap:6px;align-items:center">{wait_badge}<span class="pill" style="background:{pc}22;color:{pc};border-color:{pc}55">{esc(st.upper())}</span></div></div>'
                f'{"<p class=kv><span>Did:</span> " + esc(s["did"]) + "</p>" if s.get("did") else ""}'
                f'{"<p class=kv><span>Saw:</span> " + esc(s["saw"]) + "</p>" if s.get("saw") else ""}'
                f'{media_html}{choice}{underneath}'
                f'</article>'
            )
        journey_html = f'<section class="card"><h2>Real Journey Walkthrough ({len(steps)} Step(s))</h2><div class="step-stack">{"".join(cards)}</div></section>'

    # Visual proofs gallery
    if visual_proofs:
        vp_cards = []
        for pr in visual_proofs:
            ref = pr.get("ref", "")
            res = (pr.get("result") or "info").lower()
            lvl = pr.get("level") or "verified-ui"
            pc = "#22c55e" if res == "pass" else ("#ef4444" if res == "fail" else "#94a3b8")
            vp_cards.append(
                f'<div class="proof-card">'
                f'<div class="proof-head"><span class="pill" style="background:{pc}22;color:{pc};border-color:{pc}55">{esc(res.upper())}</span>'
                f'<span class="pill">{esc(lvl)}</span><span class="proof-ref">{esc(ref)}</span></div>'
                f'{render_media(ref, root)}'
                f'{"<p class=note>" + esc(pr.get("note")) + "</p>" if pr.get("note") else ""}'
                f'</div>'
            )
        visual_html = f'<div class="proof-grid">{"".join(vp_cards)}</div>'
    elif any(s.get("media") for s in steps):
        visual_html = '<p class="muted">Visual captures are shown inline in the Journey Walkthrough above.</p>'
    else:
        visual_html = '<div class="unverified-box"><strong>UNVERIFIED VISUALLY</strong> — No screenshot, browser check, or interactive trace was captured.</div>'

    # Cases Verified vs Honest Gaps
    if eng_proofs:
        ep_rows = []
        for idx, pr in enumerate(eng_proofs, 1):
            res = (pr.get("result") or "info").lower()
            lvl = pr.get("level") or "wired"
            pc = "#22c55e" if res == "pass" else ("#ef4444" if res == "fail" else "#94a3b8")
            ep_rows.append(
                f'<li><strong>#{idx}</strong> <span class="pill" style="background:{pc}22;color:{pc};border-color:{pc}55">{esc(res.upper())}</span> '
                f'<span class="pill">{esc(lvl)}</span> <code>{esc(pr.get("ref", ""))}</code>'
                f'{" — " + esc(pr.get("note", "")) if pr.get("note") else ""}</li>'
            )
        eng_html = f'<ul class="list">{"".join(ep_rows)}</ul>'
    else:
        eng_html = '<div class="unverified-box"><strong>UNVERIFIED</strong> — No test or verification commands logged.</div>'

    human_gaps = [g for g in gaps if g.get("kind") == "human-only"]
    untested_gaps = [g for g in gaps if g.get("kind") != "human-only"]
    gap_blocks = []
    if human_gaps:
        gap_blocks.append('<div class="muted" style="margin-bottom:4px">Only human can verify</div><ul class="list">' + "".join(f'<li><strong>{esc(g["id"])}</strong> {esc(g["text"])}</li>' for g in human_gaps) + '</ul>')
    if untested_gaps:
        gap_blocks.append('<div class="muted" style="margin:8px 0 4px">Not tested yet</div><ul class="list">' + "".join(f'<li><strong>{esc(g["id"])}</strong> {esc(g["text"])}</li>' for g in untested_gaps) + '</ul>')
    gaps_html = "".join(gap_blocks) if gap_blocks else '<p class="muted">No unconfirmed gaps logged.</p>'

    def simple_list(items: List[str], empty: str) -> str:
        return f'<p class="muted">{esc(empty)}</p>' if not items else '<ul class="list">' + "".join(f"<li>{x}</li>" for x in items) + "</ul>"

    task_rows = []
    for t in done_tasks:
        note = f' <span class="muted">— {esc(t.get("note"))}</span>' if t.get("note") else ""
        task_rows.append(f'<li class="task done"><span class="chk">✓</span> <strong>{esc(t["id"])}</strong> {esc(t["title"])}{note}</li>')
    for t in rem_tasks:
        st = t.get("status", "pending")
        icon = "!" if st == "blocked" else "○"
        note = f' <span class="muted">— {esc(t.get("note"))}</span>' if t.get("note") else ""
        task_rows.append(f'<li class="task {esc(st)}"><span class="chk">{icon}</span> <strong>{esc(t["id"])}</strong> {esc(t["title"])}{note}</li>')
    tasks_html = f'<ul class="list">{"".join(task_rows)}</ul>' if task_rows else '<p class="muted">No tasks logged.</p>'

    loops_html = simple_list([f'<strong>{esc(l["id"])}</strong> {esc(l["text"])}' for l in open_loops], "None")
    waits_html = simple_list(
        [f'<strong>{esc(w["id"])}</strong> [{esc(w.get("mechanism", "wakeup"))}] {esc(w["what"])}' + (f' <span class="muted">(check {esc(w["check_at"])})</span>' if w.get("check_at") else "") for w in active_waits],
        "None",
    )
    deferred_html = simple_list([f'{esc(d["text"])} <span class="muted">({esc(d.get("reason", "Out of scope"))})</span>' for d in deferred], "None")
    insp_html = simple_list([f'<span class="pill">{esc(i.get("kind", "ref"))}</span> <code>{esc(i.get("source", ""))}</code> — {esc(i.get("takeaway", ""))}' for i in inspirations], "None logged")

    commits = git.get("recent_commits") or []
    commits_html = simple_list([f"<code>{esc(c)}</code>" for c in commits], "No commits in session window")
    diff_stat = git.get("diff_stat") or "No uncommitted diff."

    history_cards = []
    for h in history:
        loops_note = f" · Open loops at handoff: {len(h['open_loops_remaining'])}" if h.get("open_loops_remaining") else ""
        history_cards.append(
            f'<div class="step-card">'
            f'<div class="step-head"><strong>{esc(h.get("goal") or "Previous run")}</strong><span class="pill">{esc(h.get("started_at") or "")}</span></div>'
            f'<div class="muted">Tasks: {h["tasks_done"]}/{h["tasks_total"]} · Steps: {h["steps_count"]} · Proofs: {h["proofs_count"]}{loops_note}</div>'
            f'</div>'
        )
    history_html = (
        f'<div class="muted" style="margin-bottom:12px">The Current tab always wins. Past sessions live here so stale findings never pollute today.</div><div class="step-stack">{"".join(history_cards)}</div>'
        if history_cards else '<p class="muted">No prior sessions recorded in this ledger yet.</p>'
    )

    summary_text = summary or (f"Current focus: {goal}" if goal else "Session status snapshot.")
    decision_text = decision or (
        "Review open loops & approve next step." if (open_loops or flags.get("has_unpushed_commits")) else "None — ready to proceed."
    )
    telem = bundle.get("telemetry") or {}
    telem_line = (
        f"Sessions: {telem.get('total_sessions', 1)} · "
        f"Visually verified: {telem.get('visual_verified_sessions', 0)} · "
        f"Approvals: {telem.get('approvals', 0)} · "
        f"Rejections learned: {telem.get('rejections', 0)}"
    )
    ledger_script = str((SCRIPT_DIR / "ledger.py").resolve())

    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width,initial-scale=1" />
<title>Standup — {esc(goal)}</title>
<style>
  :root {{
    --bg: #0b0d12; --card: #131722; --border: #23293a; --text: #e6eaf2; --muted: #8b95ab;
    --accent: {badge_col}; --mono: ui-monospace, SFMono-Regular, Menlo, monospace;
    --sans: -apple-system, BlinkMacSystemFont, "Inter", "Segoe UI", sans-serif;
  }}
  * {{ box-sizing: border-box; }}
  body {{ margin: 0; background: var(--bg); color: var(--text); font-family: var(--sans); line-height: 1.5; padding: 24px 20px 64px; }}
  .wrap {{ max-width: 1020px; margin: 0 auto; display: grid; gap: 18px; }}
  .tabs {{ display: flex; gap: 8px; }}
  .tab-btn {{ background: var(--card); color: var(--muted); border: 1px solid var(--border); padding: 7px 14px; border-radius: 8px; cursor: pointer; font-size: 13px; font-weight: 600; }}
  .tab-btn.active {{ color: #fff; border-color: var(--accent); background: #1a2133; }}
  .tab-panel {{ display: none; gap: 18px; }}
  .tab-panel.active {{ display: grid; }}
  .card {{ background: var(--card); border: 1px solid var(--border); border-radius: 12px; padding: 20px 22px; }}
  .verdict {{ border-left: 4px solid var(--accent); }}
  .top-row {{ display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 10px; margin-bottom: 10px; }}
  h1 {{ font-size: 20px; margin: 0; font-weight: 650; letter-spacing: -0.01em; }}
  h2 {{ font-size: 12.5px; text-transform: uppercase; letter-spacing: 0.08em; color: var(--muted); margin: 0 0 12px; }}
  .state-badge {{ font-size: 12px; font-weight: 700; padding: 4px 10px; border-radius: 999px; background: {badge_col}22; color: {badge_col}; border: 1px solid {badge_col}66; }}
  .pill {{ display: inline-block; font-size: 11px; font-weight: 600; padding: 1px 7px; border-radius: 999px; background: #1f2637; color: #cbd5e1; border: 1px solid #334155; }}
  .meta {{ font-size: 13px; color: var(--muted); margin-top: 6px; }}
  .decision-box {{ margin-top: 12px; padding: 10px 14px; border-radius: 8px; background: #0f1420; border: 1px solid var(--border); font-size: 14px; }}
  code {{ font-family: var(--mono); font-size: 12.5px; background: #0f131d; padding: 2px 5px; border-radius: 5px; border: 1px solid #1f2636; }}
  pre {{ font-family: var(--mono); font-size: 12px; background: #090b10; padding: 12px; border-radius: 8px; border: 1px solid var(--border); overflow-x: auto; margin: 8px 0 0; color: #cbd5e1; white-space: pre-wrap; }}
  .grid2 {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(300px, 1fr)); gap: 18px; }}
  .step-stack {{ display: grid; gap: 14px; }}
  .step-card {{ background: #0e121b; border: 1px solid var(--border); border-radius: 10px; padding: 14px 16px; }}
  .step-head {{ display: flex; justify-content: space-between; align-items: center; gap: 10px; margin-bottom: 8px; }}
  .step-id {{ font-family: var(--mono); font-size: 12px; color: var(--muted); margin-right: 6px; }}
  .kv {{ margin: 4px 0; font-size: 13.5px; }}
  .kv span {{ color: var(--muted); font-weight: 600; margin-right: 4px; }}
  .choice {{ margin-top: 8px; padding: 8px 11px; border-radius: 6px; background: #131b2c; border-left: 3px solid #38bdf8; font-size: 13px; }}
  .under {{ margin-top: 10px; }}
  .proof-grid {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(320px, 1fr)); gap: 14px; }}
  .proof-card {{ background: #0e121b; border: 1px solid var(--border); border-radius: 10px; padding: 12px; }}
  .proof-head {{ display: flex; align-items: center; gap: 6px; margin-bottom: 8px; font-size: 12.5px; overflow: hidden; }}
  .proof-ref {{ color: var(--muted); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }}
  .shot {{ width: 100%; border-radius: 6px; border: 1px solid var(--border); display: block; margin-top: 8px; cursor: zoom-in; }}
  .ext-link {{ color: #38bdf8; text-decoration: none; font-size: 13px; word-break: break-all; display: inline-block; margin-top: 6px; }}
  .note {{ font-size: 13px; color: #cbd5e1; margin: 8px 0 0; }}
  .unverified-box {{ padding: 12px 14px; border-radius: 8px; background: #f59e0b14; border: 1px solid #f59e0b55; color: #fde68a; font-size: 13.5px; }}
  .list {{ margin: 0; padding-left: 18px; display: grid; gap: 6px; font-size: 13.5px; }}
  .task {{ list-style: none; margin-left: -18px; }}
  .task.done .chk {{ color: #22c55e; font-weight: 700; margin-right: 6px; }}
  .task.pending .chk {{ color: #94a3b8; margin-right: 6px; }}
  .task.blocked .chk {{ color: #ef4444; font-weight: 700; margin-right: 6px; }}
  .bar {{ height: 6px; background: #1e2433; border-radius: 999px; overflow: hidden; margin-bottom: 12px; }}
  .bar > div {{ height: 100%; width: {pct}%; background: #22c55e; }}
  .muted {{ color: var(--muted); font-size: 13px; }}
  details summary {{ cursor: pointer; color: var(--muted); font-size: 13px; user-select: none; }}
  .footer {{ text-align: right; font-size: 12px; color: var(--muted); }}
  #zoom {{ display:none; position:fixed; inset:0; background:rgba(0,0,0,.88); z-index:99; align-items:center; justify-content:center; padding:24px; cursor:zoom-out; }}
  #zoom img {{ max-width:96vw; max-height:94vh; border-radius:8px; border:1px solid #334155; }}
</style>
</head>
<body>
<div class="wrap">
  <div class="tabs">
    <button class="tab-btn active" onclick="showTab('current', this)">Current (True Now)</button>
    <button class="tab-btn" onclick="showTab('history', this)">History ({len(history)})</button>
  </div>

  <div id="tab-current" class="tab-panel active">
    <section class="card verdict">
      <div class="top-row">
        <h1>{esc(goal)}</h1>
        <span class="state-badge">{esc(state)}</span>
      </div>
      <div style="font-size:14.5px">{esc(summary_text)}</div>
      <div class="meta">{git_line}{f" · Scope: {esc(scope)}" if scope else ""}</div>
      <div class="decision-box">
        <div><strong>Hand-waive / Decision needed:</strong> {esc(decision_text)}</div>
        <div style="display:flex;flex-wrap:wrap;gap:8px;margin-top:10px;align-items:center">
          <input id="fb-note" type="text" placeholder="Optional note (e.g. 'Missing mobile check' or 'Looks great, ship it')" style="flex:1;min-width:220px;background:#090c14;color:#e6eaf2;border:1px solid #2a3347;border-radius:6px;padding:6px 10px;font-size:13px" />
          <button onclick="copyFeedback('approved')" style="background:#16a34a22;color:#4ade80;border:1px solid #22c55e66;border-radius:6px;padding:6px 12px;font-size:12.5px;font-weight:600;cursor:pointer">✓ Approve</button>
          <button onclick="copyFeedback('rejected')" style="background:#dc262622;color:#f87171;border:1px solid #ef444466;border-radius:6px;padding:6px 12px;font-size:12.5px;font-weight:600;cursor:pointer">✗ Reject &amp; Teach</button>
        </div>
        <div id="fb-cmd-box" style="display:none;margin-top:8px;font-size:12px;color:#94a3b8"></div>
      </div>
    </section>

    {journey_html}

    <section class="card">
      <h2>Visual Output</h2>
      {visual_html}
    </section>

    <div class="grid2">
      <section class="card">
        <h2>Cases Tested (Built vs Wired vs Verified-UI)</h2>
        {eng_html}
        <details style="margin-top:12px">
          <summary>Git diffstat &amp; recent commits ({len(commits)})</summary>
          <pre>{esc(diff_stat)}</pre>
          <div style="margin-top:10px">{commits_html}</div>
        </details>
      </section>
      <section class="card">
        <h2>Honest Gaps (Not Confirmed)</h2>
        {gaps_html}
      </section>
    </div>

    <div class="grid2">
      <section class="card">
        <h2>Tasks ({len(done_tasks)}/{total_tasks} Done)</h2>
        <div class="bar"><div></div></div>
        {tasks_html}
      </section>
      <section class="card">
        <h2>Open Loops &amp; Timely Waits</h2>
        <div style="margin-bottom:12px"><div class="muted" style="margin-bottom:4px">Open Loops</div>{loops_html}</div>
        <div><div class="muted" style="margin-bottom:4px">Active Waits</div>{waits_html}</div>
      </section>
    </div>

    <div class="grid2">
      <section class="card">
        <h2>Inspirations &amp; Existing Patterns Used</h2>
        {insp_html}
      </section>
      <section class="card">
        <h2>Deferred Tangents (Not Touched)</h2>
        {deferred_html}
      </section>
    </div>
  </div>

  <div id="tab-history" class="tab-panel">
    <section class="card">
      <h2>Past Standup Sessions &amp; Self-Audit</h2>
      <div class="meta" style="margin-bottom:12px">{esc(telem_line)}</div>
      {history_html}
    </section>
  </div>

  <div class="footer">Generated by agent-standups · {esc(bundle.get("collected_at", ""))}</div>
</div>
<div id="zoom" onclick="this.style.display='none'"><img id="zoom-img" alt="Zoomed screenshot" /></div>
<script>
function showTab(name, btn) {{
  document.querySelectorAll('.tab-panel').forEach(p => p.classList.remove('active'));
  document.querySelectorAll('.tab-btn').forEach(b => b.classList.remove('active'));
  document.getElementById('tab-' + name).classList.add('active');
  btn.classList.add('active');
}}
function openZoom(src) {{
  document.getElementById('zoom-img').src = src;
  document.getElementById('zoom').style.display = 'flex';
}}
function copyFeedback(verdict) {{
  const noteInput = document.getElementById('fb-note').value.trim();
  const note = noteInput || (verdict === 'approved' ? 'Hand-waived and approved' : 'Needs fixes before shipping');
  const safeNote = note.replace(/'/g, "'\\''");
  const cmd = `python3 "{esc(ledger_script)}" feedback --verdict ${{verdict}} --note '${{safeNote}}'`;
  const box = document.getElementById('fb-cmd-box');
  box.style.display = 'block';
  if (navigator.clipboard && navigator.clipboard.writeText) {{
    navigator.clipboard.writeText(cmd).then(() => {{
      box.innerHTML = `Copied to clipboard (run in terminal or paste to agent so future sessions learn): <pre style="margin-top:4px">${{cmd.replace(/</g,'&lt;')}}</pre>`;
    }}).catch(() => {{
      box.innerHTML = `Run in terminal or paste to agent: <pre style="margin-top:4px">${{cmd.replace(/</g,'&lt;')}}</pre>`;
    }});
  }} else {{
    box.innerHTML = `Run in terminal or paste to agent: <pre style="margin-top:4px">${{cmd.replace(/</g,'&lt;')}}</pre>`;
  }}
}}
</script>
</body>
</html>
"""


def main(argv: Optional[List[str]] = None) -> int:
    p = argparse.ArgumentParser(description="Render a self-contained visual HTML standup walkthrough.")
    p.add_argument("--root", help="Explicit project root directory.")
    p.add_argument("--db", help="Explicit SQLite DB path.")
    p.add_argument("--state", choices=["SHIPPED", "READY FOR REVIEW", "IN PROGRESS", "BLOCKED"], help="Override state badge.")
    p.add_argument("--summary", default="", help="1-2 sentence plain-English verdict summary.")
    p.add_argument("--decision", default="", help="Exact human hand-waive or decision needed.")
    p.add_argument("-o", "--output", help="Output HTML path (default: .agent-standups/standup.html).")
    p.add_argument("--open", action="store_true", help="Open rendered HTML standup in default browser.")
    args = p.parse_args(argv)

    root = find_root(args.root)
    dbp = default_db_path(args.db) if args.db else None
    if not sys.stdin.isatty():
        raw = sys.stdin.read().strip()
        bundle = json.loads(raw) if raw else build_bundle(root, dbp)
    else:
        bundle = build_bundle(root, dbp)

    state = infer_state(bundle, args.state)
    html_out = render_html(bundle, root, state, args.summary, args.decision)

    out_path = Path(args.output).resolve() if args.output else (root / ".agent-standups" / "standup.html")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(html_out, encoding="utf-8")

    try:
        store = StandupStore(dbp)
        try:
            store.record_standup_meta(str(root), state, args.summary, args.decision, str(out_path))
        finally:
            store.close()
    except Exception:
        pass

    print(str(out_path))

    if args.open:
        webbrowser.open(out_path.as_uri())
    return 0


if __name__ == "__main__":
    sys.exit(main())
