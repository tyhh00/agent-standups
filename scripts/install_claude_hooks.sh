#!/usr/bin/env bash
set -euo pipefail

# Opt-in Claude Code hook installer for agent-standups v2.
# Safely merges UserPromptSubmit (guaranteed trigger + SQLite recall), PreCompact,
# PreToolUse (Bash sleep guard), and Stop (open-loop check) into
# .claude/settings.local.json (default) or ~/.claude/settings.json (--scope user).

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SCOPE="project"
DRY_RUN=0
UNINSTALL=0

usage() {
  cat <<'EOF'
Usage: install_claude_hooks.sh [--scope project|user] [--dry-run] [--uninstall]

Options:
  --scope project   Install into ./.claude/settings.local.json (default; git-ignored)
  --scope user      Install into ~/.claude/settings.json (global across projects)
  --dry-run         Preview merged settings without writing files
  --uninstall       Remove only agent-standups hooks, preserving all other hooks
  -h, --help        Show this help
EOF
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --scope)
      SCOPE="${2:-}"
      shift 2
      ;;
    --dry-run)
      DRY_RUN=1
      shift
      ;;
    --uninstall)
      UNINSTALL=1
      shift
      ;;
    -h|--help)
      usage
      exit 0
      ;;
    *)
      echo "Unknown option: $1" >&2
      usage >&2
      exit 1
      ;;
  esac
done

if [[ "$SCOPE" == "project" ]]; then
  TARGET=".claude/settings.local.json"
elif [[ "$SCOPE" == "user" ]]; then
  TARGET="$HOME/.claude/settings.json"
else
  echo "Invalid --scope '$SCOPE' (expected 'project' or 'user')" >&2
  exit 1
fi

python3 - "$TARGET" "$SCRIPT_DIR" "$DRY_RUN" "$UNINSTALL" <<'PY'
import json
import shlex
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path

target = Path(sys.argv[1]).expanduser()
script_dir = Path(sys.argv[2]).resolve()
dry_run = sys.argv[3] == "1"
uninstall = sys.argv[4] == "1"

MARKER = "agent-standups"
OUR_SCRIPTS = ("prompt_hook.py", "collect_standup.py", "check_bash_sleep.py", "stop_open_loop_check.py")

desired = {
    "UserPromptSubmit": [
        {
            "matcher": "",
            "hooks": [
                {
                    "type": "command",
                    "command": f"python3 {shlex.quote(str(script_dir / 'prompt_hook.py'))}",
                    "timeout": 5,
                }
            ],
        }
    ],
    "PreCompact": [
        {
            "matcher": "",
            "hooks": [
                {
                    "type": "command",
                    "command": f"python3 {shlex.quote(str(script_dir / 'collect_standup.py'))} --compact-note",
                    "timeout": 10,
                }
            ],
        }
    ],
    "PreToolUse": [
        {
            "matcher": "Bash",
            "hooks": [
                {
                    "type": "command",
                    "command": f"python3 {shlex.quote(str(script_dir / 'check_bash_sleep.py'))}",
                    "timeout": 5,
                }
            ],
        }
    ],
    "Stop": [
        {
            "matcher": "",
            "hooks": [
                {
                    "type": "command",
                    "command": f"python3 {shlex.quote(str(script_dir / 'stop_open_loop_check.py'))}",
                    "timeout": 10,
                }
            ],
        }
    ],
}

if target.exists():
    raw_txt = target.read_text(encoding="utf-8").strip()
    if not raw_txt:
        data = {}
    else:
        try:
            data = json.loads(raw_txt)
        except json.JSONDecodeError as exc:
            print(f"Error: {target} contains invalid JSON ({exc}). Refusing to overwrite.", file=sys.stderr)
            sys.exit(1)
        if not isinstance(data, dict):
            print(f"Error: {target} root JSON is not an object. Refusing to overwrite.", file=sys.stderr)
            sys.exit(1)
else:
    data = {}
hooks = data.setdefault("hooks", {})

def is_ours(entry: dict) -> bool:
    for h in entry.get("hooks", []):
        cmd = str(h.get("command", ""))
        if "agent-standups" in cmd and any(s in cmd for s in OUR_SCRIPTS):
            return True
    return False

for event_name in list(desired.keys()):
    existing_list = hooks.get(event_name, [])
    filtered = [e for e in existing_list if not is_ours(e)]
    if uninstall:
        if filtered:
            hooks[event_name] = filtered
        elif event_name in hooks:
            del hooks[event_name]
    else:
        hooks[event_name] = filtered + desired[event_name]

if not hooks:
    data.pop("hooks", None)

rendered = json.dumps(data, indent=2) + "\n"
if dry_run:
    print(f"[dry-run] Target: {target}")
    print(rendered)
    sys.exit(0)

target.parent.mkdir(parents=True, exist_ok=True)
if target.exists():
    ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    backup = target.with_suffix(f".json.bak.{ts}")
    shutil.copy2(target, backup)
    print(f"Backed up existing settings to {backup}")

import os, tempfile
fd, tmp_name = tempfile.mkstemp(dir=str(target.parent), prefix=".settings.tmp.")
try:
    with os.fdopen(fd, "w", encoding="utf-8") as tf:
        tf.write(rendered)
        tf.flush()
        os.fsync(tf.fileno())
    os.replace(tmp_name, target)
except Exception:
    try:
        os.unlink(tmp_name)
    except OSError:
        pass
    raise
action = "Uninstalled" if uninstall else "Installed"
print(f"{action} {MARKER} hooks in {target}")
PY
