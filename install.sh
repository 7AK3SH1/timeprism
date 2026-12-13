#!/usr/bin/env sh
set -eu

TARGET="${1:-antigravity}"
SKILL_NAME="timeprism"
SCRIPT_DIR="$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)"

case "$TARGET" in
  antigravity) DEST_BASE="${HOME}/.gemini/config/skills" ;;
  claude)      DEST_BASE="${HOME}/.claude/skills" ;;
  codex)       DEST_BASE="${HOME}/.codex/skills" ;;
  cursor)      DEST_BASE="${HOME}/.cursor/skills" ;;
  *)
    echo "Unsupported target: $TARGET (use: antigravity, claude, codex, cursor)" >&2
    exit 1
    ;;
esac

DEST_DIR="${DEST_BASE}/${SKILL_NAME}"
mkdir -p "$DEST_DIR"

for ITEM in SKILL.md LICENSE NOTICE requirements.txt scripts references examples; do
  if [ -e "${SCRIPT_DIR}/${ITEM}" ]; then
    rm -rf "${DEST_DIR:?}/${ITEM}"
    cp -R "${SCRIPT_DIR}/${ITEM}" "${DEST_DIR}/${ITEM}"
  fi
done

find "$DEST_DIR" -type d -name "__pycache__" -exec rm -rf {} + 2>/dev/null || true

echo "Installed ${SKILL_NAME} to ${DEST_DIR}"
