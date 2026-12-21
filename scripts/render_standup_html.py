#!/usr/bin/env python3
"""
Render a deterministic standup JSON bundle (from collect_standup.py) into a clean,
2-column desktop-app Visual HTML Standup Room:
  - Crisp typography (Inter / SF Pro / system sans + clean monospace), light/dark toggle
  - Left rail: branch/git reality, personified Agent Crew feed, compact task progress, parked items
  - Main stage: 1-click Approve / Reject & Teach header, high-contrast Visual Proof stage
    with embedded click-to-zoom screenshots, and a clean Verified Checks vs. Honest Gaps split
  - Zero nested-box clutter; fits cleanly above the fold on desktop
Zero external dependencies (Python 3 stdlib only).
"""

import argparse
import base64
import html
import json
import mimetypes
import sys
import tempfile
import webbrowser
from pathlib import Path
from typing import Any, Dict, List, Optional

SCRIPT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_DIR))
from collect_standup import build_bundle  # noqa: E402
from ledger import find_root  # noqa: E402
from store import StandupStore, default_db_path  # noqa: E402

IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".gif"}

AGENTS = {
    "builder": {
        "name": "Builder",
        "bg": "#18181B",
        "fg": "#FAFAFA",
        "svg": '<svg viewBox="0 0 24 24" width="13" height="13" fill="none" stroke="currentColor" stroke-width="2.1" stroke-linecap="round" stroke-linejoin="round"><polyline points="16 18 22 12 16 6"/><polyline points="8 6 2 12 8 18"/></svg>',
    },
    "verifier": {
        "name": "Verifier",
        "bg": "#047857",
        "fg": "#FFFFFF",
        "svg": '<svg viewBox="0 0 24 24" width="13" height="13" fill="none" stroke="currentColor" stroke-width="2.3" stroke-linecap="round" stroke-linejoin="round"><polyline points="20 6 9 17 4 12"/></svg>',
    },
    "scout": {
        "name": "Scout",
        "bg": "#4F46E5",
        "fg": "#FFFFFF",
        "svg": '<svg viewBox="0 0 24 24" width="13" height="13" fill="none" stroke="currentColor" stroke-width="2.1" stroke-linecap="round" stroke-linejoin="round"><circle cx="11" cy="11" r="7"/><line x1="21" y1="21" x2="16.65" y2="16.65"/></svg>',
    },
    "lead": {
        "name": "Standup Lead",
        "bg": "#B45309",
        "fg": "#FFFFFF",
        "svg": '<svg viewBox="0 0 24 24" width="13" height="13" fill="none" stroke="currentColor" stroke-width="2.1" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="9"/><polyline points="12 7 12 12 15 15"/></svg>',
    },
}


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


def state_palette(state: str) -> Dict[str, str]:
    s = state.upper()
    if s == "SHIPPED":
        return {"bg": "#ECFDF5", "fg": "#065F46", "bd": "#A7F3D0", "dot": "#10B981"}
    if s == "READY FOR REVIEW":
        return {"bg": "#EFF6FF", "fg": "#1E40AF", "bd": "#BFDBFE", "dot": "#3B82F6"}
    if s == "BLOCKED":
        return {"bg": "#FEF2F2", "fg": "#991B1B", "bd": "#FECACA", "dot": "#EF4444"}
    return {"bg": "#FFFBEB", "fg": "#92400E", "bd": "#FDE68A", "dot": "#F59E0B"}


def maybe_embed_image(ref: str, root: Path) -> Optional[str]:
    """Embed local images ONLY if their resolved realpath is inside the repo root or system temp dir."""
    if not ref or ref.startswith(("http://", "https://", "data:")):
        return None
    p = Path(ref)
    if not p.is_absolute():
        p = root / p
    try:
        resolved = p.resolve(strict=True)
    except Exception:
        return None
    allowed_roots = [root.resolve(), Path(tempfile.gettempdir()).resolve()]
    if not any(resolved == ar or ar in resolved.parents for ar in allowed_roots):
        return None
    if not resolved.is_file() or resolved.suffix.lower() not in IMAGE_EXTS:
        return None
    if resolved.stat().st_size > 4 * 1024 * 1024:
        return None
    mime, _ = mimetypes.guess_type(str(resolved))
    mime = mime or "image/png"
    b64 = base64.b64encode(resolved.read_bytes()).decode("ascii")
    return f"data:{mime};base64,{b64}"


def agent_row(key: str, stat: str, detail: str) -> str:
    a = AGENTS[key]
    return (
        f'<div class="crew-row">'
        f'<span class="av" style="background:{a["bg"]};color:{a["fg"]}">{a["svg"]}</span>'
        f'<div class="crew-txt">'
        f'<div class="crew-top"><strong>{esc(a["name"])}</strong><span class="crew-stat">{esc(stat)}</span></div>'
        f'<div class="crew-sub">{esc(detail)}</div>'
        f'</div>'
        f'</div>'
    )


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
    pal = state_palette(state)

    # Auto-discover any PNG/JPG/WebP saved directly into .agent-standups/
    step_medias = {s.get("media") for s in steps if s.get("media")}
    extra_visuals = [vp for vp in visual_proofs if vp.get("ref") not in step_medias]
    embedded_paths = set()
    for ref in list(step_medias) + [vp.get("ref", "") for vp in extra_visuals]:
        if ref and not ref.startswith(("http://", "https://", "data:")):
            rp = Path(ref) if Path(ref).is_absolute() else (root / ref)
            embedded_paths.add(rp.resolve())
    local_dir = root / ".agent-standups"
    if local_dir.is_dir():
        for img_p in sorted(local_dir.iterdir(), key=lambda x: x.stat().st_mtime, reverse=True)[:6]:
            if img_p.is_file() and img_p.suffix.lower() in IMAGE_EXTS and img_p.resolve() not in embedded_paths:
                extra_visuals.append({"ref": str(img_p), "result": "pass", "level": "verified-ui", "note": img_p.name})
                embedded_paths.add(img_p.resolve())

    # Git pills
    if git.get("is_git_repo"):
        dirty_n = git.get("staged_count", 0) + git.get("unstaged_count", 0) + git.get("untracked_count", 0)
        unpushed = git.get("unpushed_commits", 0)
        git_html = (
            f'<div class="git-line"><code>{esc(git.get("branch"))}</code>'
            f'<span class="sep">·</span><code>{esc(git.get("head"))}</code></div>'
            f'<div class="git-sub">{"0 unpushed" if unpushed == 0 else f"{unpushed} unpushed"} · '
            f'{"clean tree" if dirty_n == 0 else f"{dirty_n} uncommitted"}</div>'
        )
    else:
        git_html = '<div class="git-sub">Not a git repository</div>'

    # Left rail: Crew roster with real concise status lines
    b_detail = done_tasks[0]["title"] if done_tasks else (rem_tasks[0]["title"] if rem_tasks else "No tasks logged")
    v_detail = eng_proofs[0]["note"] or eng_proofs[0]["ref"] if eng_proofs else "No automated checks logged"
    s_detail = inspirations[0]["source"] if inspirations else "No external refs logged"
    l_detail = (gaps[0]["text"] if gaps else (open_loops[0]["text"] if open_loops else "No open blockers"))
    crew_html = "".join([
        agent_row("builder", f"{len(done_tasks)}/{total_tasks}", b_detail),
        agent_row("verifier", f"{len(eng_proofs) + len(visual_proofs)} checks", v_detail),
        agent_row("scout", f"{len(inspirations)} refs", s_detail),
        agent_row("lead", f"{len(gaps) + len(open_loops)} open", l_detail),
    ])

    # Left rail: Compact tasks
    t_items = []
    for t in done_tasks:
        t_items.append(f'<li class="t-item done"><span class="chk ok">✓</span><span>{esc(t["title"])}</span></li>')
    for t in rem_tasks:
        sym = "!" if t.get("status") == "blocked" else "○"
        cls = "bad" if t.get("status") == "blocked" else ""
        t_items.append(f'<li class="t-item"><span class="chk {cls}">{sym}</span><span>{esc(t["title"])}</span></li>')
    tasks_html = f'<ul class="t-list">{"".join(t_items)}</ul>' if t_items else '<p class="muted">No tasks logged.</p>'

    # Left rail: Parked out of scope
    defer_html = (
        '<ul class="t-list">' + "".join(f'<li class="t-item"><span class="chk">–</span><span>{esc(d["text"])}</span></li>' for d in deferred) + '</ul>'
        if deferred else '<p class="muted">None.</p>'
    )

    # Main stage: Visual Proof Showcase (embed primary image prominently on a dark contrast stage!)
    primary_shot_html = ""
    other_steps_html = []
    for s in steps:
        st = (s.get("status") or "pass").lower()
        st_cls = "ok" if st == "pass" else ("bad" if st == "fail" else "warn")
        wait_badge = f'<span class="pill">{s["wait_ms"]} ms</span>' if s.get("wait_ms") is not None else ""
        data_uri = maybe_embed_image(s.get("media", ""), root) if s.get("media") else None
        under = f'<details class="trace"><summary>System trace</summary><pre>{esc(s["underneath"])}</pre></details>' if s.get("underneath") else ""
        choice = f'<div class="why"><strong>Design choice:</strong> {esc(s["choice"])}</div>' if s.get("choice") else ""
        if data_uri and not primary_shot_html:
            primary_shot_html = (
                f'<div class="stage-block">'
                f'<div class="stage-head">'
                f'<div><span class="kicker">Visual Proof</span><h3>{esc(s["title"])}</h3></div>'
                f'<div class="pills">{wait_badge}<span class="pill ok">verified-ui</span></div>'
                f'</div>'
                f'<div class="shot-stage"><img src="{data_uri}" alt="{esc(s["title"])}" class="shot-img" onclick="openZoom(this.src)" /></div>'
                f'<div class="stage-foot">'
                f'{"<p class=saw>" + esc(s["saw"]) + "</p>" if s.get("saw") else ""}'
                f'{choice}{under}'
                f'</div>'
                f'</div>'
            )
        else:
            img_inline = f'<div class="shot-stage small"><img src="{data_uri}" alt="{esc(s["title"])}" class="shot-img" onclick="openZoom(this.src)" /></div>' if data_uri else ""
            other_steps_html.append(
                f'<div class="step-row">'
                f'<div class="step-top"><strong>{esc(s["title"])}</strong><div class="pills">{wait_badge}<span class="pill {st_cls}">{esc(st)}</span></div></div>'
                f'{"<div class=step-desc>" + esc(s["saw"] or s["did"]) + "</div>" if (s.get("saw") or s.get("did")) else ""}'
                f'{img_inline}{choice}{under}'
                f'</div>'
            )

    for vp in extra_visuals:
        data_uri = maybe_embed_image(vp.get("ref", ""), root)
        if data_uri and not primary_shot_html:
            primary_shot_html = (
                f'<div class="stage-block">'
                f'<div class="stage-head"><div><span class="kicker">Visual Proof</span><h3>{esc(vp.get("note") or vp.get("ref"))}</h3></div>'
                f'<div class="pills"><span class="pill ok">{esc(vp.get("level") or "verified-ui")}</span></div></div>'
                f'<div class="shot-stage"><img src="{data_uri}" alt="{esc(vp.get("ref"))}" class="shot-img" onclick="openZoom(this.src)" /></div>'
                f'</div>'
            )
        elif data_uri:
            other_steps_html.append(
                f'<div class="step-row"><div class="step-top"><strong>{esc(vp.get("note") or vp.get("ref"))}</strong><span class="pill ok">verified-ui</span></div>'
                f'<div class="shot-stage small"><img src="{data_uri}" class="shot-img" onclick="openZoom(this.src)" /></div></div>'
            )

    if not primary_shot_html and not other_steps_html:
        visual_section = (
            '<div class="unverified-bar"><strong>Unverified visually</strong> — No screenshot or browser render was captured in this session.</div>'
        )
    else:
        steps_list = f'<div class="steps-list">{"".join(other_steps_html)}</div>' if other_steps_html else ""
        visual_section = primary_shot_html + steps_list

    # Verified checks
    if eng_proofs:
        chk_rows = []
        for pr in eng_proofs:
            res = (pr.get("result") or "info").lower()
            cls = "ok" if res == "pass" else ("bad" if res == "fail" else "")
            chk_rows.append(
                f'<li class="kv-row"><span class="pill {cls}">{esc(res)}</span><span class="pill">{esc(pr.get("level") or "wired")}</span>'
                f'<span><code>{esc(pr.get("ref", ""))}</code>{" <span class=muted>— " + esc(pr.get("note", "")) + "</span>" if pr.get("note") else ""}</span></li>'
            )
        checks_html = f'<ul class="kv-list">{"".join(chk_rows)}</ul>'
    else:
        checks_html = '<p class="muted">No test commands logged.</p>'

    # Honest Gaps & Open Loops
    gap_rows = []
    for g in gaps:
        is_h = g.get("kind") == "human-only"
        gap_rows.append(
            f'<li class="kv-row"><span class="pill {"warn" if is_h else ""}">{"needs your eye" if is_h else "not tested"}</span><span>{esc(g["text"])}</span></li>'
        )
    for lp in open_loops:
        gap_rows.append(f'<li class="kv-row"><span class="pill bad">open loop</span><span>{esc(lp["text"])}</span></li>')
    for w in active_waits:
        when = f" ({w['check_at']})" if w.get("check_at") else ""
        gap_rows.append(f'<li class="kv-row"><span class="pill warn">waiting</span><span>{esc(w["what"])}{esc(when)}</span></li>')
    gaps_html = f'<ul class="kv-list">{"".join(gap_rows)}</ul>' if gap_rows else '<p class="muted">No gaps or open loops.</p>'

    # Inspirations
    insp_html = (
        '<ul class="kv-list">' + "".join(
            f'<li class="kv-row"><span class="pill">{esc(i.get("kind", "ref"))}</span><span><code>{esc(i.get("source", ""))}</code> <span class="muted">— {esc(i.get("takeaway", ""))}</span></span></li>'
            for i in inspirations
        ) + '</ul>'
        if inspirations else '<p class="muted">None logged.</p>'
    )

    commits = git.get("recent_commits") or []
    diff_stat = git.get("diff_stat") or "No uncommitted diff."
    commits_html = "".join(f'<div><code>{esc(c)}</code></div>' for c in commits) if commits else '<span class="muted">No commits in window.</span>'

    telem = bundle.get("telemetry") or {}
    telem_line = f"{telem.get('total_sessions', 1)} session(s) · {telem.get('visual_verified_sessions', 0)} visually verified · {telem.get('approvals', 0)} approved · {telem.get('rejections', 0)} rejections learned"
    history_html = (
        '<div class="hist-list">' + "".join(
            f'<div class="hist-row"><div><strong>{esc(h.get("goal") or "Previous session")}</strong>'
            f'<div class="muted">{h["tasks_done"]}/{h["tasks_total"]} tasks · {h["steps_count"]} steps · {h["proofs_count"]} checks</div></div>'
            f'<span class="pill">{esc(h.get("started_at") or "")}</span></div>'
            for h in history
        ) + '</div>'
        if history else '<p class="muted">No prior sessions recorded yet.</p>'
    )

    summary_text = summary or (f"Current focus: {goal}" if goal else "Session snapshot.")
    decision_text = decision or ("Review Honest Gaps and approve next step." if (gaps or open_loops or flags.get("has_unpushed_commits")) else "Ready to ship.")
    ledger_script = str((SCRIPT_DIR / "ledger.py").resolve())
    ledger_script_js = json.dumps(ledger_script).replace("</", "<\\/")

    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width,initial-scale=1" />
<title>Standup — {esc(goal)}</title>
<style>
  :root {{
    --bg: #FFFFFF; --rail: #F7F7F8; --surface: #FFFFFF; --stage: #1A1D24;
    --border: #E6E7EB; --border-2: #D4D6DC;
    --ink: #0F1115; --ink-2: #3F4450; --muted: #6E7485;
    --ok-bg: #ECFDF5; --ok-fg: #047857; --ok-bd: #A7F3D0;
    --warn-bg: #FFFBEB; --warn-fg: #B45309; --warn-bd: #FDE68A;
    --bad-bg: #FEF2F2; --bad-fg: #B91C1C; --bad-bd: #FECACA;
    --pill-bg: #F1F2F5; --code-bg: #F3F4F6;
    --sans: Inter, -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
    --mono: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
  }}
  [data-theme="dark"] {{
    --bg: #0D0F13; --rail: #12151C; --surface: #151922; --stage: #080A0E;
    --border: #232836; --border-2: #32394B;
    --ink: #F3F4F6; --ink-2: #C7CDD8; --muted: #868E9E;
    --ok-bg: #064E3B44; --ok-fg: #34D399; --ok-bd: #05966966;
    --warn-bg: #78350F44; --warn-fg: #FBBF24; --warn-bd: #D9770666;
    --bad-bg: #7F1D1D44; --bad-fg: #F87171; --bad-bd: #DC262666;
    --pill-bg: #1D2230; --code-bg: #1A1F2B;
  }}
  * {{ box-sizing: border-box; }}
  body {{ margin: 0; background: var(--bg); color: var(--ink); font-family: var(--sans); font-size: 13.5px; line-height: 1.5; -webkit-font-smoothing: antialiased; }}
  .shell {{ display: grid; grid-template-columns: 288px minmax(0, 1fr); min-height: 100vh; }}
  @media (max-width: 860px) {{ .shell {{ grid-template-columns: 1fr; }} .rail {{ border-right: none; border-bottom: 1px solid var(--border); }} }}
  .rail {{ background: var(--rail); border-right: 1px solid var(--border); padding: 18px 16px; display: flex; flex-direction: column; gap: 18px; min-width: 0; overflow: hidden; }}
  .brand {{ display: flex; align-items: center; justify-content: space-between; }}
  .brand-name {{ font-size: 13px; font-weight: 650; letter-spacing: -0.01em; display: inline-flex; align-items: center; gap: 7px; }}
  .brand-dot {{ width: 8px; height: 8px; border-radius: 3px; background: var(--ink); }}
  .theme-btn {{ background: var(--surface); border: 1px solid var(--border); color: var(--muted); font-size: 11.5px; font-weight: 500; padding: 3px 8px; border-radius: 6px; cursor: pointer; }}
  .sec-lbl {{ font-size: 11px; font-weight: 650; text-transform: uppercase; letter-spacing: 0.06em; color: var(--muted); margin-bottom: 8px; display: flex; justify-content: space-between; }}
  .git-box {{ padding: 9px 11px; background: var(--surface); border: 1px solid var(--border); border-radius: 8px; min-width: 0; overflow: hidden; }}
  .git-line {{ display: flex; align-items: center; gap: 5px; font-size: 12px; min-width: 0; }}
  .git-line code:first-child {{ overflow: hidden; text-overflow: ellipsis; white-space: nowrap; min-width: 0; }}
  .sep {{ color: var(--muted); flex-shrink: 0; }}
  .git-sub {{ font-size: 11.5px; color: var(--muted); margin-top: 4px; }}
  .crew {{ display: grid; gap: 7px; min-width: 0; }}
  .crew-row {{ display: flex; gap: 9px; align-items: flex-start; padding: 7px 9px; border-radius: 8px; background: var(--surface); border: 1px solid var(--border); min-width: 0; overflow: hidden; width: 100%; }}
  .av {{ width: 24px; height: 24px; border-radius: 7px; display: inline-flex; align-items: center; justify-content: center; flex-shrink: 0; margin-top: 1px; }}
  .crew-txt {{ min-width: 0; flex: 1; }}
  .crew-top {{ display: flex; justify-content: space-between; align-items: baseline; gap: 6px; font-size: 12.5px; }}
  .crew-stat {{ font-size: 11px; color: var(--muted); font-weight: 500; white-space: nowrap; }}
  .crew-sub {{ font-size: 11.5px; color: var(--muted); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }}
  .bar {{ height: 4px; background: var(--border); border-radius: 99px; overflow: hidden; margin-bottom: 10px; }}
  .bar > div {{ height: 100%; width: {pct}%; background: #10B981; }}
  .t-list {{ list-style: none; margin: 0; padding: 0; display: grid; gap: 6px; }}
  .t-item {{ display: flex; gap: 7px; align-items: flex-start; font-size: 12.5px; color: var(--ink-2); }}
  .chk {{ width: 15px; height: 15px; border-radius: 4px; font-size: 10px; font-weight: 700; display: inline-flex; align-items: center; justify-content: center; flex-shrink: 0; margin-top: 2px; background: var(--surface); border: 1px solid var(--border-2); color: var(--muted); }}
  .chk.ok {{ background: var(--ok-bg); color: var(--ok-fg); border-color: var(--ok-bd); }}
  .chk.bad {{ background: var(--bad-bg); color: var(--bad-fg); border-color: var(--bad-bd); }}

  .main {{ padding: 20px 28px 40px; display: flex; flex-direction: column; gap: 18px; min-width: 0; }}
  .top-bar {{ display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 12px; padding-bottom: 14px; border-bottom: 1px solid var(--border); }}
  .tabs {{ display: inline-flex; background: var(--rail); padding: 3px; border-radius: 8px; border: 1px solid var(--border); }}
  .tab-btn {{ background: transparent; border: none; color: var(--muted); padding: 4px 12px; border-radius: 6px; font-family: var(--sans); font-size: 12.5px; font-weight: 600; cursor: pointer; }}
  .tab-btn.active {{ background: var(--surface); color: var(--ink); box-shadow: 0 1px 2px rgba(0,0,0,.06); }}
  .state-pill {{ display: inline-flex; align-items: center; gap: 6px; font-size: 11.5px; font-weight: 650; padding: 4px 10px; border-radius: 999px; background: {pal["bg"]}; color: {pal["fg"]}; border: 1px solid {pal["bd"]}; }}
  .state-dot {{ width: 6px; height: 6px; border-radius: 50%; background: {pal["dot"]}; }}

  .tab-panel {{ display: none; gap: 18px; }}
  .tab-panel.active {{ display: grid; }}
  .hero h1 {{ margin: 0; font-size: 21px; font-weight: 650; letter-spacing: -0.025em; line-height: 1.25; }}
  .hero p {{ margin: 5px 0 0; font-size: 14px; color: var(--ink-2); max-width: 78ch; }}
  .signoff {{ margin-top: 12px; display: flex; flex-wrap: wrap; gap: 8px; align-items: center; padding: 10px 12px; border-radius: 9px; background: var(--rail); border: 1px solid var(--border); }}
  .signoff-lbl {{ font-size: 12.5px; color: var(--ink); flex: 1 1 100%; }}
  .signoff input {{ flex: 1; min-width: 220px; background: var(--surface); color: var(--ink); border: 1px solid var(--border-2); border-radius: 7px; padding: 6px 10px; font-family: var(--sans); font-size: 12.5px; }}
  .btn {{ border-radius: 7px; padding: 6px 12px; font-family: var(--sans); font-size: 12.5px; font-weight: 600; cursor: pointer; border: 1px solid transparent; }}
  .btn-ok {{ background: var(--ink); color: var(--bg); }}
  .btn-no {{ background: var(--surface); color: var(--bad-fg); border-color: var(--bad-bd); }}

  .stage-block {{ border: 1px solid var(--border); border-radius: 12px; overflow: hidden; background: var(--surface); }}
  .stage-head {{ display: flex; justify-content: space-between; align-items: center; gap: 10px; padding: 12px 16px; border-bottom: 1px solid var(--border); }}
  .kicker {{ display: block; font-size: 10.5px; font-weight: 650; text-transform: uppercase; letter-spacing: 0.06em; color: var(--muted); }}
  .stage-head h3 {{ margin: 1px 0 0; font-size: 14px; font-weight: 600; }}
  .shot-stage {{ background: var(--stage); padding: 16px 20px; display: flex; justify-content: center; align-items: center; }}
  .shot-stage.small {{ padding: 12px; margin-top: 8px; border-radius: 8px; }}
  .shot-img {{ max-width: 100%; max-height: 270px; border-radius: 8px; display: block; cursor: zoom-in; box-shadow: 0 10px 28px rgba(0,0,0,.28); }}
  .stage-foot {{ padding: 12px 16px; display: grid; gap: 6px; }}
  .saw {{ margin: 0; font-size: 13px; color: var(--ink-2); }}
  .why {{ font-size: 12.5px; color: var(--ink-2); padding-left: 10px; border-left: 2px solid var(--ink); }}

  .steps-list {{ display: grid; gap: 10px; }}
  .step-row {{ padding: 11px 14px; border: 1px solid var(--border); border-radius: 9px; background: var(--surface); }}
  .step-top {{ display: flex; justify-content: space-between; align-items: center; gap: 10px; font-size: 13px; }}
  .step-desc {{ font-size: 12.5px; color: var(--ink-2); margin-top: 3px; }}

  .split {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(300px, 1fr)); gap: 16px; padding-top: 4px; }}
  .panel {{ border-top: 1px solid var(--border); padding-top: 14px; }}
  .kv-list {{ list-style: none; margin: 0; padding: 0; display: grid; gap: 7px; }}
  .kv-row {{ display: flex; align-items: flex-start; gap: 7px; font-size: 12.5px; color: var(--ink-2); }}
  .pills {{ display: inline-flex; gap: 5px; align-items: center; }}
  .pill {{ display: inline-flex; align-items: center; font-size: 11px; font-weight: 600; padding: 1px 7px; border-radius: 5px; background: var(--pill-bg); color: var(--ink-2); border: 1px solid var(--border); white-space: nowrap; }}
  .pill.ok {{ background: var(--ok-bg); color: var(--ok-fg); border-color: var(--ok-bd); }}
  .pill.warn {{ background: var(--warn-bg); color: var(--warn-fg); border-color: var(--warn-bd); }}
  .pill.bad {{ background: var(--bad-bg); color: var(--bad-fg); border-color: var(--bad-bd); }}
  code {{ font-family: var(--mono); font-size: 11.5px; background: var(--code-bg); padding: 1px 5px; border-radius: 4px; }}
  .trace summary {{ cursor: pointer; font-size: 12px; color: var(--muted); user-select: none; }}
  pre {{ font-family: var(--mono); font-size: 11.5px; background: var(--code-bg); padding: 10px; border-radius: 7px; border: 1px solid var(--border); overflow-x: auto; margin: 6px 0 0; white-space: pre-wrap; }}
  .unverified-bar {{ padding: 11px 14px; border-radius: 9px; background: var(--warn-bg); border: 1px solid var(--warn-bd); color: var(--warn-fg); font-size: 13px; }}
  .muted {{ color: var(--muted); font-size: 12.5px; }}
  .hist-list {{ display: grid; gap: 8px; }}
  .hist-row {{ display: flex; justify-content: space-between; align-items: center; gap: 12px; padding: 10px 14px; border: 1px solid var(--border); border-radius: 8px; }}
  #zoom {{ display: none; position: fixed; inset: 0; background: rgba(0,0,0,.86); z-index: 99; align-items: center; justify-content: center; padding: 24px; cursor: zoom-out; }}
  #zoom img {{ max-width: 95vw; max-height: 92vh; border-radius: 10px; }}
</style>
</head>
<body>
<div class="shell">
  <aside class="rail">
    <div class="brand">
      <span class="brand-name"><span class="brand-dot"></span>agent-standups</span>
      <button class="theme-btn" onclick="toggleTheme()">Theme</button>
    </div>

    <div>
      <div class="sec-lbl">Repository</div>
      <div class="git-box">{git_html}</div>
    </div>

    <div>
      <div class="sec-lbl">Agent Crew</div>
      <div class="crew">{crew_html}</div>
    </div>

    <div>
      <div class="sec-lbl"><span>Tasks</span><span>{len(done_tasks)}/{total_tasks}</span></div>
      <div class="bar"><div></div></div>
      {tasks_html}
    </div>

    <div>
      <div class="sec-lbl">Parked Out of Scope</div>
      {defer_html}
    </div>
  </aside>

  <main class="main">
    <div class="top-bar">
      <div class="tabs">
        <button class="tab-btn active" onclick="showTab('current', this)">Current</button>
        <button class="tab-btn" onclick="showTab('history', this)">History ({len(history)})</button>
      </div>
      <span class="state-pill"><span class="state-dot"></span>{esc(state)}</span>
    </div>

    <div id="tab-current" class="tab-panel active">
      <section class="hero">
        <h1>{esc(goal)}</h1>
        <p>{esc(summary_text)}</p>
        <div class="signoff">
          <div class="signoff-lbl"><strong>Needs your sign-off:</strong> {esc(decision_text)}</div>
          <input id="fb-note" type="text" placeholder="Leave feedback to teach future sessions (e.g. 'Always test 390px mobile')" />
          <button class="btn btn-ok" onclick="copyFeedback('approved')">Approve</button>
          <button class="btn btn-no" onclick="copyFeedback('rejected')">Reject &amp; Teach</button>
          <div id="fb-cmd-box" style="display:none;flex:1 1 100%;font-size:12px;color:var(--muted)"></div>
        </div>
      </section>

      {visual_section}

      <div class="split">
        <section class="panel">
          <div class="sec-lbl">Verified Checks</div>
          {checks_html}
          <details class="trace" style="margin-top:10px">
            <summary>Git diff &amp; recent commits ({len(commits)})</summary>
            <pre>{esc(diff_stat)}</pre>
            <div style="margin-top:8px">{commits_html}</div>
          </details>
        </section>
        <section class="panel">
          <div class="sec-lbl">Honest Gaps &amp; Open Loops</div>
          {gaps_html}
        </section>
      </div>

      <section class="panel">
        <div class="sec-lbl">Patterns &amp; Inspirations Applied</div>
        {insp_html}
      </section>
    </div>

    <div id="tab-history" class="tab-panel">
      <section class="panel" style="border-top:none;padding-top:0">
        <div class="sec-lbl">Past Standups &amp; Telemetry</div>
        <div class="muted" style="margin-bottom:12px">{esc(telem_line)}</div>
        {history_html}
      </section>
    </div>
  </main>
</div>

<div id="zoom" onclick="this.style.display='none'"><img id="zoom-img" alt="Zoomed visual proof" /></div>
<script>
function showTab(name, btn) {{
  document.querySelectorAll('.tab-panel').forEach(p => p.classList.remove('active'));
  document.querySelectorAll('.tab-btn').forEach(b => b.classList.remove('active'));
  document.getElementById('tab-' + name).classList.add('active');
  btn.classList.add('active');
}}
function toggleTheme() {{
  const r = document.documentElement;
  r.setAttribute('data-theme', r.getAttribute('data-theme') === 'dark' ? 'light' : 'dark');
}}
function openZoom(src) {{
  document.getElementById('zoom-img').src = src;
  document.getElementById('zoom').style.display = 'flex';
}}
function copyFeedback(verdict) {{
  const rawNote = document.getElementById('fb-note').value.replace(/[\r\n]+/g, ' ').trim();
  const note = rawNote || (verdict === 'approved' ? 'Approved' : 'Needs fixes before shipping');
  const safe = note.replace(/'/g, "'\\''");
  const ledgerPath = {ledger_script_js};
  const safePath = ledgerPath.replace(/'/g, "'\\''");
  const cmd = "python3 '" + safePath + "' feedback --verdict " + verdict + " --note '" + safe + "'";
  const box = document.getElementById('fb-cmd-box');
  box.style.display = 'block';
  box.textContent = '';
  const label = document.createElement('div');
  const pre = document.createElement('pre');
  pre.textContent = cmd;
  box.appendChild(label);
  box.appendChild(pre);
  if (navigator.clipboard && navigator.clipboard.writeText) {{
    navigator.clipboard.writeText(cmd).then(() => {{
      label.textContent = 'Copied — paste in terminal or chat:';
    }}).catch(() => {{ label.textContent = 'Run in terminal or chat:'; }});
  }} else {{ label.textContent = 'Run in terminal or chat:'; }}
}}
</script>
</body>
</html>
"""


def main(argv: Optional[List[str]] = None) -> int:
    p = argparse.ArgumentParser(description="Render a clean 2-column multi-agent visual HTML standup.")
    p.add_argument("--root", help="Explicit project root directory.")
    p.add_argument("--db", help="Explicit SQLite DB path.")
    p.add_argument("--state", choices=["SHIPPED", "READY FOR REVIEW", "IN PROGRESS", "BLOCKED"], help="Override state badge.")
    p.add_argument("--summary", default="", help="1-2 sentence plain-English summary.")
    p.add_argument("--decision", default="", help="Exact human sign-off or decision needed.")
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
