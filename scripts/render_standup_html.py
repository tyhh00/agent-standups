#!/usr/bin/env python3
"""
Render a deterministic standup JSON bundle (from collect_standup.py) into a calm,
editorial Visual HTML Walkthrough inspired by first-principles product proofing:
  - Warm paper canvas (#FAF9F6), crisp typography (Inter / system sans + monospace), generous whitespace
  - Story-first single reading column (820px) — zero sidebar clutter, zero badge soup
  - Real side-by-side Before vs. After (or full-width step) visual frames on a soft neutral matte
  - Design thinking inline at the exact moment it shaped, with 1-click "See underneath" trace drawers
  - Quiet typographic Verified vs. Still Open / Needs Your Eye close-out + Approve / Reject & Teach at the end
  - Hardened: strict repo/tmp image path boundary, automatic secret/token redaction, zero innerHTML XSS
Zero external dependencies (Python 3 stdlib only).
"""

import argparse
import base64
import html
import json
import mimetypes
import re
import sys
import tempfile
import webbrowser
from pathlib import Path
from typing import Any, Dict, List, Optional

SCRIPT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_DIR))
from collect_standup import build_bundle  # noqa: E402
from ledger import current_branch, ensure_git_exclude, find_root  # noqa: E402
from store import StandupStore, default_db_path  # noqa: E402

IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".gif"}

SECRET_PATTERNS = [
    (re.compile(r"(Authorization\s*:\s*Bearer\s+)[^\s'\"\\]+", re.I), r"\1[REDACTED]"),
    (re.compile(r"\b(sk-(?:ant-|proj-|live-|test-)?[A-Za-z0-9_\-]{16,})\b"), "[REDACTED_KEY]"),
    (re.compile(r"\b(gh[pousr]_[A-Za-z0-9_]{20,})\b"), "[REDACTED_GH_TOKEN]"),
    (re.compile(r"\b(xox[baprs]-[A-Za-z0-9\-]{10,})\b"), "[REDACTED_SLACK_TOKEN]"),
    (re.compile(r"\b(AKIA[0-9A-Z]{16})\b"), "[REDACTED_AWS_KEY]"),
    (re.compile(r"((?:postgres|postgresql|mysql|mongodb(?:\+srv)?|redis)://[^:\s/@]+:)([^@\s/]+)(@)", re.I), r"\1[REDACTED]\3"),
    (re.compile(r"\b([A-Z0-9_]*(?:API_KEY|SECRET|TOKEN|PASSWORD)\s*=\s*)['\"]?[^\s'\"\\;]{8,}['\"]?"), r"\1[REDACTED]"),
]


def redact_secrets(text: str) -> str:
    s = text
    for rx, rep in SECRET_PATTERNS:
        s = rx.sub(rep, s)
    return s


def esc(v: Any) -> str:
    return html.escape("" if v is None else redact_secrets(str(v)), quote=True)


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


def maybe_embed_image(ref: str, root: Path) -> Optional[str]:
    """Embed local images ONLY if their resolved realpath sits inside repo root or system temp dir."""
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


def render_html(bundle: Dict[str, Any], root: Path, state: str, summary: str, decision: str) -> str:
    ledger = bundle.get("ledger") or {}
    git = bundle.get("git") or {}
    flags = bundle.get("flags") or {}

    goal = ledger.get("goal") or "Standup Walkthrough"
    done_tasks = ledger.get("tasks_done") or []
    rem_tasks = ledger.get("tasks_remaining") or []
    steps = ledger.get("steps") or []
    visual_proofs = ledger.get("visual_proofs") or []
    eng_proofs = ledger.get("eng_proofs") or []
    gaps = ledger.get("gaps") or []
    inspirations = ledger.get("inspirations") or []
    open_loops = ledger.get("open_loops") or []
    active_waits = ledger.get("active_waits") or []
    deferred = ledger.get("deferred_tangents") or []
    history = ledger.get("history") or []

    # Auto-discover any PNG/JPG/WebP saved directly into .agent-standups/
    step_medias = set()
    for s in steps:
        for part in str(s.get("media") or "").split("|"):
            if part.strip():
                step_medias.add(part.strip())
    extra_visuals = [vp for vp in visual_proofs if vp.get("ref") not in step_medias]
    embedded_paths = set()
    for ref in list(step_medias) + [vp.get("ref", "") for vp in extra_visuals]:
        if ref and not ref.startswith(("http://", "https://", "data:")):
            rp = Path(ref) if Path(ref).is_absolute() else (root / ref)
            try:
                embedded_paths.add(rp.resolve())
            except Exception:
                pass
    local_dir = root / ".agent-standups"
    if local_dir.is_dir():
        for img_p in sorted(local_dir.iterdir(), key=lambda x: x.stat().st_mtime, reverse=True)[:6]:
            if img_p.is_file() and img_p.suffix.lower() in IMAGE_EXTS and img_p.resolve() not in embedded_paths:
                extra_visuals.append({"ref": str(img_p), "result": "pass", "level": "verified-ui", "note": img_p.name})
                embedded_paths.add(img_p.resolve())

    # Quiet metadata strip
    if git.get("is_git_repo"):
        dirty_n = git.get("staged_count", 0) + git.get("unstaged_count", 0) + git.get("untracked_count", 0)
        unpushed = git.get("unpushed_commits", 0)
        git_meta = f"{git.get('branch')} · {git.get('head')} · {unpushed} unpushed · {'clean' if dirty_n == 0 else f'{dirty_n} uncommitted'}"
    else:
        git_meta = "local workspace"

    state_dot = "#16A34A" if state == "SHIPPED" else ("#DC2626" if state == "BLOCKED" else ("#D97706" if state == "IN PROGRESS" else "#2563EB"))

    # Journey chapters (supports single media OR `before.png|after.png` side-by-side comparison!)
    chapters: List[str] = []
    for idx, s in enumerate(steps, 1):
        media_raw = str(s.get("media") or "").strip()
        media_parts = [m.strip() for m in media_raw.split("|") if m.strip()]
        media_html = ""
        if len(media_parts) == 2:
            b_uri = maybe_embed_image(media_parts[0], root)
            a_uri = maybe_embed_image(media_parts[1], root)
            if b_uri and a_uri:
                media_html = (
                    '<div class="compare-grid">'
                    f'<figure class="frame"><div class="frame-lbl">Before</div><img src="{b_uri}" alt="Before" onclick="openZoom(this.src)" /></figure>'
                    f'<figure class="frame after"><div class="frame-lbl">After</div><img src="{a_uri}" alt="After" onclick="openZoom(this.src)" /></figure>'
                    '</div>'
                )
        elif len(media_parts) == 1:
            uri = maybe_embed_image(media_parts[0], root)
            if uri:
                media_html = f'<figure class="frame single"><img src="{uri}" alt="{esc(s["title"])}" onclick="openZoom(this.src)" /></figure>'
            elif media_parts[0].startswith(("http://", "https://")):
                media_html = f'<p class="link-line"><a href="{esc(media_parts[0])}" target="_blank" rel="noopener">{esc(media_parts[0])} ↗</a></p>'

        wait_note = f' <span class="wait-meta">· {s["wait_ms"]} ms</span>' if s.get("wait_ms") is not None else ""
        story_lines = []
        if s.get("did"):
            story_lines.append(f'<p class="story">{esc(s["did"])}</p>')
        if s.get("saw"):
            story_lines.append(f'<p class="story strong">{esc(s["saw"])}</p>')
        choice_html = f'<p class="choice"><span>Why we built it this way —</span> {esc(s["choice"])}</p>' if s.get("choice") else ""
        under_html = (
            f'<details class="under"><summary>See underneath</summary><pre>{esc(s["underneath"])}</pre></details>'
            if s.get("underneath") else ""
        )
        chapters.append(
            f'<section class="chapter">'
            f'<div class="chap-head"><span class="chap-num">0{idx}</span><h2>{esc(s.get("title") or "Step")}{wait_note}</h2></div>'
            f'{"".join(story_lines)}'
            f'{media_html}'
            f'{choice_html}'
            f'{under_html}'
            f'</section>'
        )

    for vp in extra_visuals:
        uri = maybe_embed_image(vp.get("ref", ""), root)
        if uri:
            chapters.append(
                f'<section class="chapter">'
                f'<div class="chap-head"><h2>{esc(vp.get("note") or vp.get("ref"))}</h2></div>'
                f'<figure class="frame single"><img src="{uri}" alt="{esc(vp.get("ref"))}" onclick="openZoom(this.src)" /></figure>'
                f'</section>'
            )

    if not chapters:
        chapters_html = (
            '<div class="unverified">'
            '<strong>Not verified visually yet.</strong> No screenshot or rendered walkthrough was captured in this run.'
            '</div>'
        )
    else:
        chapters_html = "".join(chapters)

    # Quiet typographic Verified vs. Still Open close-out
    verified_lines = []
    for pr in eng_proofs:
        mark = "✓" if (pr.get("result") or "pass").lower() == "pass" else "✗"
        lvl = pr.get("level") or "wired"
        note = f" — {esc(pr['note'])}" if pr.get("note") else ""
        verified_lines.append(f'<li><span class="mk">{mark}</span><span><code>{esc(pr.get("ref", ""))}</code>{note} <em class="lvl">({esc(lvl)})</em></span></li>')
    for t in done_tasks:
        if not eng_proofs:
            verified_lines.append(f'<li><span class="mk">✓</span><span>{esc(t.get("title") or "")}</span></li>')
    verified_html = f'<ul class="clean">{"".join(verified_lines)}</ul>' if verified_lines else '<p class="muted">No automated checks logged.</p>'

    open_lines = []
    for g in gaps:
        tag = "Needs your eye" if g.get("kind") == "human-only" else "Not tested yet"
        open_lines.append(f'<li><span class="dot-warn"></span><span><strong>{tag}:</strong> {esc(g.get("text") or "")}</span></li>')
    for lp in open_loops:
        open_lines.append(f'<li><span class="dot-open"></span><span><strong>Open loop:</strong> {esc(lp.get("text") or "")}</span></li>')
    for w in active_waits:
        when = f" ({w['check_at']})" if w.get("check_at") else ""
        open_lines.append(f'<li><span class="dot-warn"></span><span><strong>Waiting:</strong> {esc(w.get("what") or "")}{esc(when)}</span></li>')
    for t in rem_tasks:
        open_lines.append(f'<li><span class="dot-open"></span><span><strong>Remaining:</strong> {esc(t.get("title") or "")}</span></li>')
    for d in deferred:
        open_lines.append(f'<li><span class="dot-muted"></span><span><strong>Untouched (out of scope):</strong> {esc(d.get("text") or "")}</span></li>')
    open_html = f'<ul class="clean">{"".join(open_lines)}</ul>' if open_lines else '<p class="muted">Nothing open — ready to ship.</p>'

    commits = git.get("recent_commits") or []
    diff_stat = git.get("diff_stat") or "No uncommitted diff."
    insp_lines = "".join(
        f'<li><code>{esc(i.get("source", ""))}</code> — {esc(i.get("takeaway", ""))}</li>'
        for i in inspirations
    )
    under_work = (
        f'<details class="under"><summary>Diff, commits &amp; references ({len(commits)} commit(s))</summary>'
        f'<pre>{esc(diff_stat)}</pre>'
        f'{("<pre>" + esc(chr(10).join(commits)) + "</pre>") if commits else ""}'
        f'{("<ul class=clean style=margin-top:10px>" + insp_lines + "</ul>") if insp_lines else ""}'
        f'</details>'
    )

    telem = bundle.get("telemetry") or {}
    telem_line = f"{telem.get('total_sessions', 1)} session(s) · {telem.get('visual_verified_sessions', 0)} visually verified · {telem.get('approvals', 0)} approved · {telem.get('rejections', 0)} rejections remembered"
    hist_rows = "".join(
        f'<div class="h-row"><div><strong>{esc(h.get("goal") or "Previous run")}</strong>'
        f'<div class="muted">{h.get("tasks_done", 0)}/{h.get("tasks_total", 0)} tasks · {h.get("proofs_count", 0)} checks</div></div>'
        f'<span class="muted">{esc(h.get("started_at") or "")}</span></div>'
        for h in history
    )
    history_html = (
        f'<p class="muted" style="margin-bottom:16px">Current always wins. Older runs live here ({esc(telem_line)}).</p>{hist_rows}'
        if hist_rows else f'<p class="muted">{esc(telem_line)}. No older runs yet.</p>'
    )

    summary_text = summary or (f"Current state of: {goal}" if goal else "Current standup walkthrough.")
    decision_text = decision or ("Approve to ship, or leave a note on what needs fixing." if (gaps or open_loops or flags.get("has_unpushed_commits")) else "Ready when you are.")
    ledger_script = str((SCRIPT_DIR / "ledger.py").resolve())
    ledger_script_js = json.dumps(ledger_script).replace("</", "<\\/")
    repo_root_js = json.dumps(str(root.resolve())).replace("</", "<\\/")

    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width,initial-scale=1" />
<title>{esc(goal)}</title>
<style>
  :root {{
    --bg: #FAF9F6; --paper: #FFFFFF; --matte: #F1EFEA; --border: #E6E3DC; --border-2: #D4CFC5;
    --ink: #171614; --ink-2: #4A4843; --muted: #7C7870;
    --sans: Inter, -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
    --mono: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
  }}
  [data-theme="dark"] {{
    --bg: #111110; --paper: #191917; --matte: #222220; --border: #2C2B28; --border-2: #3D3B36;
    --ink: #F2F0EC; --ink-2: #C2BFB8; --muted: #8C887F;
  }}
  * {{ box-sizing: border-box; }}
  body {{ margin: 0; background: var(--bg); color: var(--ink); font-family: var(--sans); font-size: 15px; line-height: 1.6; -webkit-font-smoothing: antialiased; padding: 36px 24px 72px; }}
  .page {{ max-width: 860px; margin: 0 auto; }}
  .nav {{ display: flex; align-items: center; justify-content: space-between; gap: 16px; padding-bottom: 24px; border-bottom: 1px solid var(--border); font-size: 12.5px; color: var(--muted); }}
  .nav-left {{ display: flex; align-items: center; gap: 10px; flex-wrap: wrap; }}
  .status-dot {{ width: 8px; height: 8px; border-radius: 50%; background: {state_dot}; display: inline-block; }}
  .state-txt {{ color: var(--ink); font-weight: 600; letter-spacing: 0.02em; font-size: 12px; }}
  .nav-right {{ display: flex; align-items: center; gap: 14px; }}
  .tab-link {{ background: none; border: none; padding: 0; font-family: var(--sans); font-size: 12.5px; color: var(--muted); cursor: pointer; font-weight: 500; }}
  .tab-link.active {{ color: var(--ink); font-weight: 650; text-decoration: underline; text-underline-offset: 5px; }}
  .panel {{ display: none; }}
  .panel.active {{ display: block; }}

  header.hero {{ padding: 32px 0 28px; }}
  h1 {{ margin: 0; font-size: 30px; font-weight: 650; letter-spacing: -0.03em; line-height: 1.18; color: var(--ink); }}
  .lead {{ margin: 12px 0 0; font-size: 16.5px; line-height: 1.55; color: var(--ink-2); max-width: 68ch; }}

  .chapter {{ padding: 28px 0; border-top: 1px solid var(--border); }}
  .chap-head {{ display: flex; align-items: baseline; gap: 12px; margin-bottom: 8px; }}
  .chap-num {{ font-family: var(--mono); font-size: 12px; color: var(--muted); }}
  h2 {{ margin: 0; font-size: 18px; font-weight: 600; letter-spacing: -0.015em; }}
  .wait-meta {{ font-weight: 450; font-size: 13.5px; color: var(--muted); }}
  .story {{ margin: 4px 0 0; font-size: 14.5px; color: var(--ink-2); max-width: 72ch; }}
  .story.strong {{ color: var(--ink); }}

  .compare-grid {{ display: grid; grid-template-columns: 1fr 1fr; gap: 16px; margin: 20px 0 16px; }}
  @media (max-width: 700px) {{ .compare-grid {{ grid-template-columns: 1fr; }} }}
  .frame {{ margin: 0; background: var(--matte); border: 1px solid var(--border); border-radius: 12px; padding: 14px; }}
  .frame.single {{ margin: 20px 0 16px; padding: 18px; }}
  .frame.after {{ border-color: var(--border-2); }}
  .frame-lbl {{ font-size: 11px; font-weight: 650; text-transform: uppercase; letter-spacing: 0.07em; color: var(--muted); margin-bottom: 10px; }}
  .frame.after .frame-lbl {{ color: var(--ink); }}
  .frame img {{ width: 100%; border-radius: 8px; display: block; cursor: zoom-in; border: 1px solid var(--border); box-shadow: 0 4px 18px rgba(0,0,0,.06); }}

  .choice {{ margin: 14px 0 0; padding-left: 14px; border-left: 2px solid var(--ink); font-size: 14px; color: var(--ink-2); max-width: 70ch; }}
  .choice span {{ color: var(--ink); font-weight: 600; }}

  .under {{ margin-top: 14px; }}
  .under summary {{ cursor: pointer; font-size: 12.5px; font-weight: 550; color: var(--muted); user-select: none; }}
  pre {{ font-family: var(--mono); font-size: 12px; background: var(--paper); color: var(--ink-2); padding: 12px 14px; border-radius: 8px; border: 1px solid var(--border); overflow-x: auto; margin: 8px 0 0; white-space: pre-wrap; }}
  code {{ font-family: var(--mono); font-size: 12.5px; background: var(--matte); padding: 1px 5px; border-radius: 4px; }}

  .reality {{ display: grid; grid-template-columns: 1fr 1fr; gap: 32px; padding: 28px 0; border-top: 1px solid var(--border); }}
  @media (max-width: 700px) {{ .reality {{ grid-template-columns: 1fr; gap: 22px; }} }}
  h3 {{ margin: 0 0 12px; font-size: 11.5px; font-weight: 650; text-transform: uppercase; letter-spacing: 0.08em; color: var(--muted); }}
  .clean {{ list-style: none; margin: 0; padding: 0; display: grid; gap: 9px; font-size: 13.5px; color: var(--ink-2); }}
  .clean li {{ display: flex; align-items: flex-start; gap: 9px; }}
  .mk {{ color: #15803D; font-weight: 700; flex-shrink: 0; }}
  .lvl {{ font-style: normal; font-size: 12px; color: var(--muted); }}
  .dot-warn, .dot-open, .dot-muted {{ width: 7px; height: 7px; border-radius: 50%; flex-shrink: 0; margin-top: 7px; }}
  .dot-warn {{ background: #D97706; }}
  .dot-open {{ background: #DC2626; }}
  .dot-muted {{ background: var(--border-2); }}

  .signoff {{ padding: 24px 0 0; border-top: 1px solid var(--border); }}
  .signoff-q {{ margin: 0 0 12px; font-size: 14.5px; color: var(--ink); }}
  .signoff-row {{ display: flex; flex-wrap: wrap; gap: 8px; align-items: center; }}
  .signoff-row input {{ flex: 1; min-width: 240px; background: var(--paper); color: var(--ink); border: 1px solid var(--border-2); border-radius: 8px; padding: 9px 12px; font-family: var(--sans); font-size: 13.5px; }}
  .btn {{ border-radius: 8px; padding: 9px 16px; font-family: var(--sans); font-size: 13.5px; font-weight: 600; cursor: pointer; border: 1px solid transparent; }}
  .btn-ok {{ background: var(--ink); color: var(--bg); }}
  .btn-no {{ background: transparent; color: var(--ink); border-color: var(--border-2); }}
  .unverified {{ padding: 14px 16px; border-radius: 10px; background: var(--matte); border-left: 3px solid #D97706; font-size: 14px; color: var(--ink-2); }}
  .muted {{ color: var(--muted); font-size: 13.5px; }}
  .h-row {{ display: flex; justify-content: space-between; align-items: baseline; padding: 12px 0; border-bottom: 1px solid var(--border); }}
  #zoom {{ display: none; position: fixed; inset: 0; background: rgba(0,0,0,.85); z-index: 99; align-items: center; justify-content: center; padding: 28px; cursor: zoom-out; }}
  #zoom img {{ max-width: 94vw; max-height: 92vh; border-radius: 10px; }}
</style>
</head>
<body>
<div class="page">
  <nav class="nav">
    <div class="nav-left">
      <span class="status-dot"></span>
      <span class="state-txt">{esc(state)}</span>
      <span>·</span>
      <span>{esc(git_meta)}</span>
    </div>
    <div class="nav-right">
      <button class="tab-link active" onclick="showTab('current', this)">Current</button>
      <button class="tab-link" onclick="showTab('history', this)">History ({len(history)})</button>
      <button class="tab-link" id="theme-btn" onclick="toggleTheme(this)">Dark</button>
    </div>
  </nav>

  <div id="tab-current" class="panel active">
    <header class="hero">
      <h1>{esc(goal)}</h1>
      <p class="lead">{esc(summary_text)}</p>
    </header>

    {chapters_html}

    <section class="reality">
      <div>
        <h3>Verified</h3>
        {verified_html}
        {under_work}
      </div>
      <div>
        <h3>Still open &amp; needs your eye</h3>
        {open_html}
      </div>
    </section>

    <section class="signoff">
      <p class="signoff-q"><strong>Over to you:</strong> {esc(decision_text)}</p>
      <div class="signoff-row">
        <input id="fb-note" type="text" placeholder="Leave a note if something feels off (saved for future sessions)" />
        <button class="btn btn-ok" onclick="copyFeedback('approved')">Approve</button>
        <button class="btn btn-no" onclick="copyFeedback('rejected')">Reject &amp; Teach</button>
      </div>
      <div id="fb-cmd-box" style="display:none;margin-top:10px;font-size:12.5px;color:var(--muted)"></div>
    </section>
  </div>

  <div id="tab-history" class="panel" style="padding-top:24px">
    {history_html}
  </div>
</div>

<div id="zoom" onclick="this.style.display='none'"><img id="zoom-img" alt="Zoomed visual" /></div>
<script>
function showTab(name, btn) {{
  document.querySelectorAll('.panel').forEach(p => p.classList.remove('active'));
  document.querySelectorAll('.tab-link').forEach(b => b.classList.remove('active'));
  document.getElementById('tab-' + name).classList.add('active');
  btn.classList.add('active');
}}
function toggleTheme(btn) {{
  const r = document.documentElement;
  const next = r.getAttribute('data-theme') === 'dark' ? 'light' : 'dark';
  r.setAttribute('data-theme', next);
  if (btn) btn.textContent = next === 'dark' ? 'Light' : 'Dark';
}}
function openZoom(src) {{
  document.getElementById('zoom-img').src = src;
  document.getElementById('zoom').style.display = 'flex';
}}
document.addEventListener('keydown', e => {{
  if (e.key === 'Escape') document.getElementById('zoom').style.display = 'none';
}});
function copyFeedback(verdict) {{
  const rawNote = document.getElementById('fb-note').value.replace(/[\r\n]+/g, ' ').trim();
  const note = rawNote || (verdict === 'approved' ? 'Approved' : 'Needs fixes before shipping');
  const safe = note.replace(/'/g, "'\\\\''");
  const ledgerPath = {ledger_script_js};
  const safePath = ledgerPath.replace(/'/g, "'\\\\''");
  const repoRoot = {repo_root_js};
  const safeRoot = repoRoot.replace(/'/g, "'\\\\''");
  const cmd = "python3 '" + safePath + "' --root '" + safeRoot + "' feedback --verdict " + verdict + " --note '" + safe + "'";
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
    p = argparse.ArgumentParser(description="Render an editorial visual HTML standup walkthrough.")
    p.add_argument("--root", help="Explicit project root directory.")
    p.add_argument("--db", help="Explicit SQLite DB path.")
    p.add_argument("--state", choices=["SHIPPED", "READY FOR REVIEW", "IN PROGRESS", "BLOCKED"], help="Override state.")
    p.add_argument("--summary", default="", help="1-2 sentence plain-English story summary.")
    p.add_argument("--decision", default="", help="Exact human sign-off or decision needed.")
    p.add_argument("-o", "--output", help="Output HTML path (default: .agent-standups/standup.html).")
    p.add_argument("--open", action="store_true", help="Open rendered HTML standup in default browser.")
    args = p.parse_args(argv)

    root = find_root(args.root)
    dbp = default_db_path(args.db) if args.db else None
    if not sys.stdin.isatty():
        raw = sys.stdin.read().strip()
        bundle = json.loads(raw) if raw else build_bundle(root, dbp, readonly=True)
    else:
        bundle = build_bundle(root, dbp, readonly=True)

    state = infer_state(bundle, args.state)
    html_out = render_html(bundle, root, state, args.summary, args.decision)

    out_path = Path(args.output).resolve() if args.output else (root / ".agent-standups" / "standup.html")
    if not args.output:
        ensure_git_exclude(root)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(html_out, encoding="utf-8")

    try:
        branch = current_branch(root)
        store = StandupStore(dbp)
        try:
            store.record_standup_meta(str(root), state, args.summary, args.decision, str(out_path), branch=branch)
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
