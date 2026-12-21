#!/usr/bin/env bash
set -euo pipefail

# Zero-Node universal installer for agent-standups.
# Installs to ~/.agents/skills/agent-standups and links into any detected agent skill dirs
# (Claude Code, Codex, Antigravity, Cursor, OpenCode).
#
# Usage:
#   curl -fsSL https://raw.githubusercontent.com/tyhh00/agent-standups/main/scripts/install.sh | bash
#   curl -fsSL https://raw.githubusercontent.com/tyhh00/agent-standups/main/scripts/install.sh | bash -s -- --hooks

REPO_URL="${AGENT_STANDUPS_REPO:-https://github.com/tyhh00/agent-standups.git}"
INSTALL_ROOT="${AGENT_STANDUPS_HOME:-$HOME/.agents/skills/agent-standups}"
ENABLE_HOOKS=0
HOOK_SCOPE="user"

while [[ $# -gt 0 ]]; do
  case "$1" in
    --hooks)
      ENABLE_HOOKS=1
      shift
      ;;
    --hooks-project)
      ENABLE_HOOKS=1
      HOOK_SCOPE="project"
      shift
      ;;
    -h|--help)
      echo "Usage: install.sh [--hooks | --hooks-project]"
      exit 0
      ;;
    *)
      echo "Unknown option: $1" >&2
      exit 1
      ;;
  esac
done

mkdir -p "$(dirname "$INSTALL_ROOT")"

if [[ -d "$INSTALL_ROOT/.git" && -f "$INSTALL_ROOT/SKILL.md" ]]; then
  echo "Updating agent-standups in $INSTALL_ROOT..."
  git -C "$INSTALL_ROOT" pull --ff-only --quiet
elif [[ -e "$INSTALL_ROOT" ]]; then
  echo "Error: $INSTALL_ROOT already exists and is not an agent-standups git clone. Refusing to modify or delete it." >&2
  echo "Move or remove it manually, or set AGENT_STANDUPS_HOME to a clean path." >&2
  exit 1
else
  echo "Cloning agent-standups into $INSTALL_ROOT..."
  git clone --depth 1 --quiet "$REPO_URL" "$INSTALL_ROOT"
fi

chmod +x "$INSTALL_ROOT"/scripts/*.py "$INSTALL_ROOT"/scripts/*.sh 2>/dev/null || true

link_agent() {
  local agent_name="$1"
  local parent_dir="$2"
  local skills_dir="$3"
  if [[ -d "$parent_dir" ]]; then
    mkdir -p "$skills_dir"
    local target="$skills_dir/agent-standups"
    if [[ -L "$target" || ! -e "$target" ]]; then
      ln -sfn "$INSTALL_ROOT" "$target"
      echo "  ✓ Linked $agent_name -> $target"
    else
      echo "  • Skipped $agent_name ($target already exists and is not a symlink)"
    fi
  fi
}

echo "Linking into detected agents:"
link_agent "Claude Code" "$HOME/.claude" "$HOME/.claude/skills"
link_agent "Codex"       "$HOME/.codex"  "$HOME/.codex/skills"
link_agent "Antigravity" "$HOME/.gemini/antigravity" "$HOME/.gemini/antigravity/skills"
link_agent "Cursor"      "$HOME/.cursor" "$HOME/.cursor/skills"
link_agent "OpenCode"    "$HOME/.config/opencode" "$HOME/.config/opencode/skills"

if [[ "$ENABLE_HOOKS" -eq 1 ]]; then
  echo "Installing Claude Code hooks (--scope $HOOK_SCOPE)..."
  bash "$INSTALL_ROOT/scripts/install_claude_hooks.sh" --scope "$HOOK_SCOPE"
fi

echo ""
echo "Done! agent-standups is installed at $INSTALL_ROOT."
echo "Optional: enable automatic Claude Code hooks anytime with:"
echo "  bash \"$INSTALL_ROOT/scripts/install_claude_hooks.sh\" --scope project"
