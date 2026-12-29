#!/usr/bin/env bash
set -euo pipefail

DESTINATION_ROOT="${1:-${CODEX_HOME:-$HOME/.codex}/skills}"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SKILL_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
SKILL_NAME="civil-thesis-body-writing"
DESTINATION="$DESTINATION_ROOT/$SKILL_NAME"

mkdir -p "$DESTINATION_ROOT"

BACKUP=""
if [ -d "$DESTINATION" ] && [ "$(cd "$DESTINATION" && pwd -P)" = "$SKILL_ROOT" ]; then
  echo "Use a different source folder for installation." >&2
  exit 1
fi
if [ -e "$DESTINATION" ]; then
  BACKUP="$DESTINATION.bak-$(date +%Y%m%d-%H%M%S)"
  mv "$DESTINATION" "$BACKUP"
  echo "Existing skill backed up to: $BACKUP"
fi

mkdir -p "$DESTINATION"
tar -C "$SKILL_ROOT" --exclude=.git --exclude=.worktrees --exclude=.venv-validation \
  --exclude=.superpowers --exclude=.local --exclude=__pycache__ -cf - . | tar -C "$DESTINATION" -xf -
if [ -n "$BACKUP" ]; then
  for rel in project-rules references/mechanics; do
    if [ -d "$BACKUP/$rel/.local" ]; then
      cp -R "$BACKUP/$rel/.local" "$DESTINATION/$rel/"
    fi
  done
fi

echo "Installed $SKILL_NAME to: $DESTINATION"
echo "Restart Codex to load the skill."
