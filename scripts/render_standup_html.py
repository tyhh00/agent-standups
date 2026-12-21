#!/usr/bin/env python3
"""
Render a deterministic standup JSON bundle (from collect_standup.py) into a clean,
editorial, multi-agent Visual HTML Standup Room:
  - Crisp typography (Inter / system sans + clean monospace), light-first with dark toggle
  - Personified agent roster (Standup Lead, Builder, Verifier, Scout) with clean SVG monograms
  - Real embedded screenshots (click-to-zoom) + 1-click trace drawers
  - Current (True Now) vs. History tabs + interactive Approve / Reject & Teach bar
  - Honest verification split (built / wired / verified-ui vs. Needs Your Eye / Not Tested)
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

# Tasteful geometric SVG avatars for the standup crew (zero cartoon bloat)
AGENTS = {
    "lead": {
        "name": "Standup Lead",
        "role": "Verdict & gaps",
        "bg": "#111827",
        "fg": "#FFFFFF",
        "svg": '<svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2"><circle cx="12" cy="12" r="8"/><path d="M12 8v4l2.5 2.5"/></svg>',
    },
    "builder": {
        "name": "Builder",
        "role": "Code & diffs",
        "bg": "#2563EB",
        "fg": "#FFFFFF",
        "svg": '<svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2"><path d="M8 9l-3 3 3 3M16 9l3 3-3 3M13.5 6l-3 12"/></svg>',
    },
    "verifier": {
        "name": "Verifier",
        "role": "Browser & tests",
        "bg": "#059669",
        "fg": "#FFFFFF",
        "svg": '<svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2"><path d="M20 6L9 17l-5-5"/></svg>',
    },
    "scout": {
        "name": "Scout",
        "role": "Patterns & refs",
        "bg": "#7C3AED",
        "fg": "#FFFFFF",
        "svg": '<svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2"><circle cx="11" cy="11" r="7"/><path d="M20 20l-3.5-3.5"/></svg>',
    },
}


def esc(v: Any) -> str:
    return html.escape("" if v is None else str(v), quote=True)


def avatar_chip(agent_key: str, subtitle: str = "") -> str:
    a = AGENTS[agent_key]
    sub = f'<span class="agent-sub">{esc(subtitle)}</span>' if subtitle else ""
    return (
        f'<span class="agent-chip">'
        f'<span class="avatar" style="background:{a["bg"]};color:{a["fg"]}">{a["svg"]}</span>'
        f'<span class="agent-meta"><span class="agent-name">{esc(a["name"])}</span>{sub}</span>'
        f'</span>'
    )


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
        return {"bg": "#ECFDF5", "fg": "#047857", "bd": "#A7F3D0", "dot": "#10B981"}
    if s == "READY FOR REVIEW":
        return {"bg": "#EFF6FF", "fg": "#1D4ED8", "bd": "#BFDBFE", "dot": "#3B82F6"}
    if s == "BLOCKED":
        return {"bg": "#FEF2F2", "fg": "#B91C1C", "bd": "#FECACA", "dot": "#EF4444"}
    return {"bg": "#FFFBEB", "fg": "#B45309", "bd": "#FDE68A", "dot": "#F59E0B"}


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
        return (
            f'<figure class="shot-frame">'
            f'<img src="{data_uri}" alt="{esc(ref)}" class="shot" onclick="openZoom(this.src)" />'
            f'<figcaption>{esc(Path(ref).name)} · click to enlarge</figcaption>'
            f'</figure>'
        )
    if ref.startswith(("http://", "https://")):
        return f'<div class="link-row"><a class="ext-link" href="{esc(ref)}" target="_blank" rel="noopener">{esc(ref)} ↗</a></div>'
    return f'<div class="link-row"><code>{esc(ref)}</code></div>'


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

    if git.get("is_git_repo"):
        dirty_n = git.get("staged_count", 0) + git.get("unstaged_count", 0) + git.get("untracked_count", 0)
        unpushed = git.get("unpushed_commits", 0)
        git_pills = (
            f'<span class="meta-pill">branch <strong>{esc(git.get("branch"))}</strong></span>'
            f'<span class="meta-pill"><code>{esc(git.get("head"))}</code></span>'
            f'<span class="meta-pill {"warn" if unpushed else ""}">{unpushed} unpushed</span>'
            f'<span class="meta-pill {"warn" if dirty_n else ""}">{"clean tree" if dirty_n == 0 else f"{dirty_n} uncommitted"}</span>'
        )
    else:
        git_pills = '<span class="meta-pill">no git repo</span>'

    # Crew roster summary strip
    crew_html = "".join([
        avatar_chip("builder", f"{len(done_tasks)}/{total_tasks} tasks"),
        avatar_chip("verifier", f"{len(eng_proofs) + len(visual_proofs)} checks"),
        avatar_chip("scout", f"{len(inspirations)} refs"),
        avatar_chip("lead", f"{len(gaps) + len(open_loops)} open"),
    ])

    # Standup Feed: Journey Walkthrough + Embedded Visuals
    feed_items: List[str] = []
    for s in steps:
        st = (s.get("status") or "pass").lower()
        st_cls = "ok" if st == "pass" else ("bad" if st == "fail" else "warn")
        wait_tag = f'<span class="tag">{s["wait_ms"]} ms</span>' if s.get("wait_ms") is not None else ""
        media = render_media(s.get("media", ""), root)
        choice = f'<div class="callout"><strong>Why this way:</strong> {esc(s["choice"])}</div>' if s.get("choice") else ""
        underneath = (
            f'<details class="drawer"><summary>Inspect system trace</summary><pre>{esc(s["underneath"])}</pre></details>'
            if s.get("underneath") else ""
        )
        feed_items.append(
            f'<article class="feed-card">'
            f'<div class="feed-top">'
            f'<div class="feed-who">{avatar_chip("verifier" if s.get("media") or s.get("wait_ms") is not None else "builder", s["id"])}'
            f'<h3>{esc(s["title"])}</h3></div>'
            f'<div class="tag-row">{wait_tag}<span class="tag {st_cls}">{esc(st)}</span></div>'
            f'</div>'
            f'<div class="feed-body">'
            f'{"<p><span class=lbl>Action</span> " + esc(s["did"]) + "</p>" if s.get("did") else ""}'
            f'{"<p><span class=lbl>Result</span> " + esc(s["saw"]) + "</p>" if s.get("saw") else ""}'
            f'{media}{choice}{underneath}'
            f'</div>'
            f'</article>'
        )

    # Also render any standalone visual proofs not already embedded via step.media
    step_medias = {s.get("media") for s in steps if s.get("media")}
    extra_visuals = [vp for vp in visual_proofs if vp.get("ref") not in step_medias]

    # Auto-discover any PNG/JPG/WebP saved directly into .agent-standups/ during this session
    # so screenshots captured by the agent are never silently omitted from the visual standup
    embedded_paths = set()
    for ref in list(step_medias) + [vp.get("ref", "") for vp in extra_visuals]:
        if ref and not ref.startswith(("http://", "https://", "data:")):
            rp = Path(ref) if Path(ref).is_absolute() else (root / ref)
            embedded_paths.add(rp.resolve())
    local_dir = root / ".agent-standups"
    if local_dir.is_dir():
        for img_p in sorted(local_dir.iterdir(), key=lambda x: x.stat().st_mtime, reverse=True)[:6]:
            if img_p.is_file() and img_p.suffix.lower() in IMAGE_EXTS and img_p.resolve() not in embedded_paths:
                extra_visuals.append({
                    "ref": str(img_p),
                    "result": "pass",
                    "level": "verified-ui",
                    "note": f"Captured screenshot ({img_p.name})",
                })
                embedded_paths.add(img_p.resolve())

    for vp in extra_visuals:
        res = (vp.get("result") or "info").lower()
        st_cls = "ok" if res == "pass" else ("bad" if res == "fail" else "")
        feed_items.append(
            f'<article class="feed-card">'
            f'<div class="feed-top">'
            f'<div class="feed-who">{avatar_chip("verifier", vp.get("level") or "verified-ui")}'
            f'<h3>{esc(vp.get("note") or vp.get("ref"))}</h3></div>'
            f'<div class="tag-row"><span class="tag {st_cls}">{esc(res)}</span></div>'
            f'</div>'
            f'<div class="feed-body">{render_media(vp.get("ref", ""), root)}</div>'
            f'</article>'
        )

    if not feed_items:
        feed_html = (
            '<div class="unverified-banner">'
            '<strong>Unverified visually</strong> — No screenshots or walkthrough steps were captured during this run.'
            '</div>'
        )
    else:
        feed_html = f'<div class="feed-stack">{"".join(feed_items)}</div>'

    # Verified checks list
    if eng_proofs:
        chk_rows = []
        for pr in eng_proofs:
            res = (pr.get("result") or "info").lower()
            st_cls = "ok" if res == "pass" else ("bad" if res == "fail" else "")
            lvl = pr.get("level") or "wired"
            chk_rows.append(
                f'<li class="row-item">'
                f'<span class="tag {st_cls}">{esc(res)}</span>'
                f'<span class="tag">{esc(lvl)}</span>'
                f'<span class="row-main"><code>{esc(pr.get("ref", ""))}</code>'
                f'{" <span class=muted>— " + esc(pr.get("note", "")) + "</span>" if pr.get("note") else ""}</span>'
                f'</li>'
            )
        checks_html = f'<ul class="clean-list">{"".join(chk_rows)}</ul>'
    else:
        checks_html = '<div class="unverified-banner">No test or verification commands were logged.</div>'

    # Honest Gaps + Open Loops + Active Waits + Deferred
    gap_rows = []
    for g in gaps:
        is_h = g.get("kind") == "human-only"
        gap_rows.append(
            f'<li class="row-item">'
            f'<span class="tag {"warn" if is_h else ""}">{"needs your eye" if is_h else "not tested"}</span>'
            f'<span class="row-main">{esc(g["text"])}</span>'
            f'</li>'
        )
    for lp in open_loops:
        gap_rows.append(
            f'<li class="row-item"><span class="tag bad">open loop</span><span class="row-main">{esc(lp["text"])}</span></li>'
        )
    for w in active_waits:
        when = f" ({w['check_at']})" if w.get("check_at") else ""
        gap_rows.append(
            f'<li class="row-item"><span class="tag warn">waiting</span><span class="row-main">{esc(w["what"])}{esc(when)}</span></li>'
        )
    gaps_html = (
        f'<ul class="clean-list">{"".join(gap_rows)}</ul>'
        if gap_rows else '<p class="muted">No open loops, blockers, or unconfirmed gaps logged.</p>'
    )

    # Tasks strip
    task_rows = []
    for t in done_tasks:
        note = f' <span class="muted">— {esc(t.get("note"))}</span>' if t.get("note") else ""
        task_rows.append(f'<li class="task-row done"><span class="t-dot ok">✓</span><span><strong>{esc(t["title"])}</strong>{note}</span></li>')
    for t in rem_tasks:
        st = t.get("status", "pending")
        dot_cls = "bad" if st == "blocked" else ""
        sym = "!" if st == "blocked" else "○"
        note = f' <span class="muted">— {esc(t.get("note"))}</span>' if t.get("note") else ""
        task_rows.append(f'<li class="task-row"><span class="t-dot {dot_cls}">{sym}</span><span><strong>{esc(t["title"])}</strong>{note}</span></li>')
    tasks_html = f'<ul class="clean-list">{"".join(task_rows)}</ul>' if task_rows else '<p class="muted">No tasks logged.</p>'

    # Scout inspirations & parked tangents
    insp_rows = [
        f'<li class="row-item"><span class="tag">{esc(i.get("kind", "ref"))}</span>'
        f'<span class="row-main"><code>{esc(i.get("source", ""))}</code> <span class="muted">— {esc(i.get("takeaway", ""))}</span></span></li>'
        for i in inspirations
    ]
    insp_html = f'<ul class="clean-list">{"".join(insp_rows)}</ul>' if insp_rows else '<p class="muted">None logged.</p>'

    defer_rows = [
        f'<li class="row-item"><span class="tag">parked</span>'
        f'<span class="row-main">{esc(d["text"])} <span class="muted">({esc(d.get("reason", "out of scope"))})</span></span></li>'
        for d in deferred
    ]
    defer_html = f'<ul class="clean-list">{"".join(defer_rows)}</ul>' if defer_rows else '<p class="muted">None.</p>'

    commits = git.get("recent_commits") or []
    commits_html = (
        '<ul class="clean-list">' + "".join(f'<li><code>{esc(c)}</code></li>' for c in commits) + '</ul>'
        if commits else '<p class="muted">No commits in this window.</p>'
    )
    diff_stat = git.get("diff_stat") or "No uncommitted diff."

    telem = bundle.get("telemetry") or {}
    telem_line = (
        f"{telem.get('total_sessions', 1)} session(s) · "
        f"{telem.get('visual_verified_sessions', 0)} visually verified · "
        f"{telem.get('approvals', 0)} approved · "
        f"{telem.get('rejections', 0)} rejections remembered"
    )
    history_cards = []
    for h in history:
        history_cards.append(
            f'<div class="hist-row">'
            f'<div><strong>{esc(h.get("goal") or "Previous session")}</strong>'
            f'<div class="muted">{h["tasks_done"]}/{h["tasks_total"]} tasks · {h["steps_count"]} steps · {h["proofs_count"]} checks</div></div>'
            f'<span class="tag">{esc(h.get("started_at") or "")}</span>'
            f'</div>'
        )
    history_html = (
        f'<div class="muted" style="margin-bottom:12px">{esc(telem_line)}</div><div class="hist-list">{"".join(history_cards)}</div>'
        if history_cards else f'<p class="muted">{esc(telem_line)}. No prior sessions recorded yet.</p>'
    )

    summary_text = summary or (f"Current focus: {goal}" if goal else "Session snapshot.")
    decision_text = decision or (
        "Review the items under Needs Your Eye and approve push." if (gaps or open_loops or flags.get("has_unpushed_commits")) else "No blockers — ready to ship."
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
    --bg: #F7F8FA; --surface: #FFFFFF; --subtle: #F3F4F6; --border: #E5E7EB; --border-strong: #D1D5DB;
    --ink: #111827; --ink-2: #374151; --muted: #6B7280;
    --ok-bg: #ECFDF5; --ok-fg: #047857; --ok-bd: #A7F3D0;
    --warn-bg: #FFFBEB; --warn-fg: #B45309; --warn-bd: #FDE68A;
    --bad-bg: #FEF2F2; --bad-fg: #B91C1C; --bad-bd: #FECACA;
    --code-bg: #F3F4F6; --code-fg: #1F2937;
    --sans: Inter, -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
    --mono: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
  }}
  [data-theme="dark"] {{
    --bg: #0C0E12; --surface: #14171F; --subtle: #1B1F2A; --border: #262B38; --border-strong: #374151;
    --ink: #F3F4F6; --ink-2: #D1D5DB; --muted: #9CA3AF;
    --ok-bg: #064E3B44; --ok-fg: #34D399; --ok-bd: #05966966;
    --warn-bg: #78350F44; --warn-fg: #FBBF24; --warn-bd: #D9770666;
    --bad-bg: #7F1D1D44; --bad-fg: #F87171; --bad-bd: #DC262666;
    --code-bg: #1B1F2A; --code-fg: #E5E7EB;
  }}
  * {{ box-sizing: border-box; }}
  body {{ margin: 0; background: var(--bg); color: var(--ink); font-family: var(--sans); font-size: 14px; line-height: 1.55; -webkit-font-smoothing: antialiased; padding: 28px 20px 64px; }}
  .wrap {{ max-width: 980px; margin: 0 auto; display: grid; gap: 16px; }}
  .topbar {{ display: flex; align-items: center; justify-content: space-between; gap: 12px; }}
  .tabs {{ display: inline-flex; background: var(--subtle); padding: 3px; border-radius: 9px; border: 1px solid var(--border); }}
  .tab-btn {{ background: transparent; border: none; color: var(--muted); padding: 6px 13px; border-radius: 7px; font-family: var(--sans); font-size: 13px; font-weight: 550; cursor: pointer; }}
  .tab-btn.active {{ background: var(--surface); color: var(--ink); box-shadow: 0 1px 2px rgba(0,0,0,.06); }}
  .theme-btn {{ background: var(--surface); border: 1px solid var(--border); color: var(--ink-2); padding: 6px 11px; border-radius: 8px; font-size: 12.5px; font-weight: 500; cursor: pointer; }}
  .tab-panel {{ display: none; gap: 16px; }}
  .tab-panel.active {{ display: grid; }}
  .card {{ background: var(--surface); border: 1px solid var(--border); border-radius: 12px; padding: 20px 22px; box-shadow: 0 1px 2px rgba(0,0,0,.03); }}
  .hero-head {{ display: flex; flex-wrap: wrap; align-items: flex-start; justify-content: space-between; gap: 12px; }}
  h1 {{ margin: 0; font-size: 21px; font-weight: 650; letter-spacing: -0.02em; line-height: 1.25; }}
  h2 {{ margin: 0 0 14px; font-size: 12px; font-weight: 650; text-transform: uppercase; letter-spacing: 0.06em; color: var(--muted); display: flex; align-items: center; justify-content: space-between; }}
  h3 {{ margin: 0; font-size: 14.5px; font-weight: 600; letter-spacing: -0.01em; }}
  .state-pill {{ display: inline-flex; align-items: center; gap: 7px; font-size: 12px; font-weight: 650; padding: 4px 11px; border-radius: 999px; background: {pal["bg"]}; color: {pal["fg"]}; border: 1px solid {pal["bd"]}; white-space: nowrap; }}
  .state-dot {{ width: 7px; height: 7px; border-radius: 50%; background: {pal["dot"]}; }}
  .summary {{ margin: 10px 0 0; font-size: 15px; color: var(--ink-2); max-width: 78ch; }}
  .meta-row {{ display: flex; flex-wrap: wrap; gap: 6px; margin-top: 12px; }}
  .meta-pill {{ font-size: 12px; color: var(--ink-2); background: var(--subtle); border: 1px solid var(--border); padding: 2px 9px; border-radius: 6px; }}
  .meta-pill.warn {{ background: var(--warn-bg); color: var(--warn-fg); border-color: var(--warn-bd); }}
  .crew-strip {{ display: flex; flex-wrap: wrap; gap: 10px; margin-top: 16px; padding-top: 14px; border-top: 1px solid var(--border); }}
  .agent-chip {{ display: inline-flex; align-items: center; gap: 8px; padding: 4px 10px 4px 5px; border-radius: 999px; background: var(--subtle); border: 1px solid var(--border); }}
  .avatar {{ width: 24px; height: 24px; border-radius: 50%; display: inline-flex; align-items: center; justify-content: center; flex-shrink: 0; }}
  .agent-meta {{ display: inline-flex; align-items: baseline; gap: 6px; }}
  .agent-name {{ font-size: 12.5px; font-weight: 600; color: var(--ink); }}
  .agent-sub {{ font-size: 11.5px; color: var(--muted); }}
  .signoff {{ margin-top: 16px; padding: 14px 16px; border-radius: 10px; background: var(--subtle); border: 1px solid var(--border); }}
  .signoff-ask {{ font-size: 13.5px; color: var(--ink); margin-bottom: 10px; }}
  .signoff-controls {{ display: flex; flex-wrap: wrap; gap: 8px; align-items: center; }}
  .signoff-controls input {{ flex: 1; min-width: 220px; background: var(--surface); color: var(--ink); border: 1px solid var(--border-strong); border-radius: 8px; padding: 7px 11px; font-family: var(--sans); font-size: 13px; }}
  .btn {{ border-radius: 8px; padding: 7px 13px; font-family: var(--sans); font-size: 13px; font-weight: 600; cursor: pointer; border: 1px solid transparent; }}
  .btn-ok {{ background: #111827; color: #FFFFFF; }}
  [data-theme="dark"] .btn-ok {{ background: #F9FAFB; color: #111827; }}
  .btn-no {{ background: var(--surface); color: var(--bad-fg); border-color: var(--bad-bd); }}
  .feed-stack {{ display: grid; gap: 14px; }}
  .feed-card {{ border: 1px solid var(--border); border-radius: 10px; padding: 16px 18px; background: var(--surface); }}
  .feed-top {{ display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 10px; margin-bottom: 10px; }}
  .feed-who {{ display: flex; flex-wrap: wrap; align-items: center; gap: 10px; }}
  .feed-body p {{ margin: 4px 0; color: var(--ink-2); font-size: 13.5px; }}
  .lbl {{ display: inline-block; width: 52px; font-size: 11.5px; font-weight: 600; text-transform: uppercase; letter-spacing: 0.04em; color: var(--muted); }}
  .shot-frame {{ margin: 12px 0 6px; }}
  .shot {{ width: 100%; border-radius: 8px; border: 1px solid var(--border); display: block; cursor: zoom-in; background: var(--subtle); }}
  .shot-frame figcaption {{ margin-top: 6px; font-size: 12px; color: var(--muted); }}
  .callout {{ margin-top: 10px; padding: 9px 12px; border-radius: 8px; background: var(--subtle); border-left: 3px solid var(--ink); font-size: 13px; color: var(--ink-2); }}
  .drawer {{ margin-top: 10px; }}
  .drawer summary {{ cursor: pointer; font-size: 12.5px; font-weight: 500; color: var(--muted); user-select: none; }}
  pre {{ font-family: var(--mono); font-size: 12px; background: var(--code-bg); color: var(--code-fg); padding: 12px; border-radius: 8px; border: 1px solid var(--border); overflow-x: auto; margin: 8px 0 0; white-space: pre-wrap; }}
  code {{ font-family: var(--mono); font-size: 12px; background: var(--code-bg); color: var(--code-fg); padding: 1px 5px; border-radius: 4px; }}
  .tag-row {{ display: flex; gap: 6px; align-items: center; }}
  .tag {{ display: inline-flex; align-items: center; font-size: 11px; font-weight: 600; padding: 2px 8px; border-radius: 999px; background: var(--subtle); color: var(--ink-2); border: 1px solid var(--border); white-space: nowrap; }}
  .tag.ok {{ background: var(--ok-bg); color: var(--ok-fg); border-color: var(--ok-bd); }}
  .tag.warn {{ background: var(--warn-bg); color: var(--warn-fg); border-color: var(--warn-bd); }}
  .tag.bad {{ background: var(--bad-bg); color: var(--bad-fg); border-color: var(--bad-bd); }}
  .grid2 {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(300px, 1fr)); gap: 16px; }}
  .clean-list {{ list-style: none; margin: 0; padding: 0; display: grid; gap: 9px; }}
  .row-item {{ display: flex; align-items: flex-start; gap: 8px; font-size: 13.5px; }}
  .row-main {{ color: var(--ink-2); min-width: 0; word-break: break-word; }}
  .task-row {{ display: flex; align-items: flex-start; gap: 9px; font-size: 13.5px; color: var(--ink-2); }}
  .t-dot {{ width: 18px; height: 18px; border-radius: 50%; display: inline-flex; align-items: center; justify-content: center; font-size: 11px; font-weight: 700; flex-shrink: 0; margin-top: 2px; background: var(--subtle); color: var(--muted); border: 1px solid var(--border); }}
  .t-dot.ok {{ background: var(--ok-bg); color: var(--ok-fg); border-color: var(--ok-bd); }}
  .t-dot.bad {{ background: var(--bad-bg); color: var(--bad-fg); border-color: var(--bad-bd); }}
  .bar {{ height: 5px; background: var(--subtle); border-radius: 999px; overflow: hidden; margin-bottom: 14px; }}
  .bar > div {{ height: 100%; width: {pct}%; background: #10B981; border-radius: 999px; }}
  .unverified-banner {{ padding: 12px 14px; border-radius: 8px; background: var(--warn-bg); border: 1px solid var(--warn-bd); color: var(--warn-fg); font-size: 13.5px; }}
  .link-row {{ margin-top: 8px; }}
  .ext-link {{ color: #2563EB; text-decoration: none; font-size: 13px; font-weight: 500; }}
  .muted {{ color: var(--muted); font-size: 13px; }}
  .hist-list {{ display: grid; gap: 10px; }}
  .hist-row {{ display: flex; justify-content: space-between; align-items: center; gap: 12px; padding: 12px 14px; border: 1px solid var(--border); border-radius: 8px; }}
  .footer {{ text-align: right; font-size: 12px; color: var(--muted); }}
  #zoom {{ display: none; position: fixed; inset: 0; background: rgba(0,0,0,.84); z-index: 99; align-items: center; justify-content: center; padding: 24px; cursor: zoom-out; }}
  #zoom img {{ max-width: 95vw; max-height: 92vh; border-radius: 10px; box-shadow: 0 20px 60px rgba(0,0,0,.5); }}
</style>
</head>
<body>
<div class="wrap">
  <div class="topbar">
    <div class="tabs">
      <button class="tab-btn active" onclick="showTab('current', this)">Current</button>
      <button class="tab-btn" onclick="showTab('history', this)">History ({len(history)})</button>
    </div>
    <button class="theme-btn" onclick="toggleTheme()">Toggle Dark</button>
  </div>

  <div id="tab-current" class="tab-panel active">
    <section class="card">
      <div class="hero-head">
        <h1>{esc(goal)}</h1>
        <span class="state-pill"><span class="state-dot"></span>{esc(state)}</span>
      </div>
      <p class="summary">{esc(summary_text)}</p>
      <div class="meta-row">
        {git_pills}
        {f'<span class="meta-pill">scope: {esc(scope)}</span>' if scope else ''}
      </div>
      <div class="crew-strip">{crew_html}</div>
      <div class="signoff">
        <div class="signoff-ask"><strong>Needs your sign-off:</strong> {esc(decision_text)}</div>
        <div class="signoff-controls">
          <input id="fb-note" type="text" placeholder="Leave feedback (e.g. 'Check mobile 390px' or 'Ship it')" />
          <button class="btn btn-ok" onclick="copyFeedback('approved')">Approve</button>
          <button class="btn btn-no" onclick="copyFeedback('rejected')">Reject &amp; Teach</button>
        </div>
        <div id="fb-cmd-box" style="display:none;margin-top:10px;font-size:12px;color:var(--muted)"></div>
      </div>
    </section>

    <section class="card">
      <h2>Standup Walkthrough &amp; Visual Proof <span>{len(steps) + len(extra_visuals)} update(s)</span></h2>
      {feed_html}
    </section>

    <div class="grid2">
      <section class="card">
        <h2>Verified Checks <span>{avatar_chip("verifier")}</span></h2>
        {checks_html}
        <details class="drawer" style="margin-top:14px">
          <summary>Git diff &amp; recent commits ({len(commits)})</summary>
          <pre>{esc(diff_stat)}</pre>
          <div style="margin-top:10px">{commits_html}</div>
        </details>
      </section>
      <section class="card">
        <h2>Honest Gaps &amp; Open Loops <span>{avatar_chip("lead")}</span></h2>
        {gaps_html}
      </section>
    </div>

    <section class="card">
      <h2>Tasks ({len(done_tasks)} / {total_tasks} Complete) <span>{avatar_chip("builder")}</span></h2>
      <div class="bar"><div></div></div>
      {tasks_html}
    </section>

    <div class="grid2">
      <section class="card">
        <h2>Patterns &amp; Inspirations Used <span>{avatar_chip("scout")}</span></h2>
        {insp_html}
      </section>
      <section class="card">
        <h2>Parked Out of Scope (Not Touched)</h2>
        {defer_html}
      </section>
    </div>
  </div>

  <div id="tab-history" class="tab-panel">
    <section class="card">
      <h2>Past Standups &amp; Self-Audit</h2>
      {history_html}
    </section>
  </div>

  <div class="footer">agent-standups · {esc(bundle.get("collected_at", ""))}</div>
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
  const root = document.documentElement;
  root.setAttribute('data-theme', root.getAttribute('data-theme') === 'dark' ? 'light' : 'dark');
}}
function openZoom(src) {{
  document.getElementById('zoom-img').src = src;
  document.getElementById('zoom').style.display = 'flex';
}}
function copyFeedback(verdict) {{
  const noteInput = document.getElementById('fb-note').value.trim();
  const note = noteInput || (verdict === 'approved' ? 'Approved' : 'Needs fixes before shipping');
  const safeNote = note.replace(/'/g, "'\\''");
  const cmd = `python3 "{esc(ledger_script)}" feedback --verdict ${{verdict}} --note '${{safeNote}}'`;
  const box = document.getElementById('fb-cmd-box');
  box.style.display = 'block';
  if (navigator.clipboard && navigator.clipboard.writeText) {{
    navigator.clipboard.writeText(cmd).then(() => {{
      box.innerHTML = `Copied — paste in terminal or chat so future sessions learn:<pre>${{cmd.replace(/</g,'&lt;')}}</pre>`;
    }}).catch(() => {{
      box.innerHTML = `Run in terminal or chat:<pre>${{cmd.replace(/</g,'&lt;')}}</pre>`;
    }});
  }} else {{
    box.innerHTML = `Run in terminal or chat:<pre>${{cmd.replace(/</g,'&lt;')}}</pre>`;
  }}
}}
</script>
</body>
</html>
"""


def main(argv: Optional[List[str]] = None) -> int:
    p = argparse.ArgumentParser(description="Render a clean multi-agent visual HTML standup.")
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
