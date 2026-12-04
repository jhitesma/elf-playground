#!/usr/bin/env bash
# Runs once when the dev container is created.
set -u

# Claude Code. The config volume (shared with other dev containers as
# `claude-code-config`) is created root-owned; take it before anything writes.
sudo chown -R "$(id -u):$(id -g)" "$HOME/.claude"
# The workspace bind mount can be owned by a different uid than vscode;
# without this git refuses the repo ("dubious ownership").
git config --global --add safe.directory "$PWD"
# Restore project memory stashed in the workspace (see .gitignore). The config
# volume can be reset between revisions; the workspace bind mount persists.
MEMDIR="$HOME/.claude/projects/-workspaces-elf-playground/memory"
if [ -d .claude-memory ] && ls .claude-memory/*.md >/dev/null 2>&1; then
  mkdir -p "$MEMDIR" && cp -n .claude-memory/*.md "$MEMDIR/" && echo "Memory: restored from .claude-memory/"
fi
# Native install: self-updating, in ~/.local/bin; login and settings on the volume.
if curl -fsSL https://claude.ai/install.sh | bash; then
  echo "Claude Code: $("$HOME/.local/bin/claude" --version 2>/dev/null)"
else
  echo "Claude Code: native install failed; run: curl -fsSL https://claude.ai/install.sh | bash"
fi

# Test everything once so the container starts in a known-good state.
make test
echo
make tools
