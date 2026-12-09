#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
REMOTE_HOST="${HERMES_REMOTE_HOST:-hermes}"
REMOTE_DIR="${HERMES_REMOTE_DIR:-~/.hermes/plugins/hermes-reflex}"

echo "▶ Running local unit tests…"
(cd "$ROOT" && python3 -m unittest discover -s tests -v)

echo "▶ Checking Desktop plugin syntax…"
node --check "$ROOT/desktop/plugin.js"

echo "▶ Installing locally…"
"$ROOT/scripts/install.sh"

echo "▶ Syncing to remote host ($REMOTE_HOST)…"
ssh -o BatchMode=yes "$REMOTE_HOST" "mkdir -p $REMOTE_DIR"
rsync -az --delete \
  --exclude '.git' \
  --exclude '__pycache__' \
  --exclude '*.pyc' \
  --exclude '.DS_Store' \
  "$ROOT/" "${REMOTE_HOST}:${REMOTE_DIR}/"

echo "▶ Linking into remote bot profiles & running remote tests…"
ssh -o BatchMode=yes "$REMOTE_HOST" bash -s <<'EOF'
set -euo pipefail
TARGET="$HOME/.hermes/plugins/hermes-reflex"
if [ -d "$HOME/.hermes/profiles" ]; then
  for prof in "$HOME/.hermes/profiles"/*; do
    [ -d "$prof" ] || continue
    mkdir -p "$prof/plugins"
    ln -sfn "$TARGET" "$prof/plugins/hermes-reflex"
  done
fi
cd "$TARGET"
python3 -m unittest discover -s tests
EOF

echo "✓ Deployed hermes-reflex locally and to $REMOTE_HOST (live state.json preserved)."
echo "  Restart remote gateway if needed, and press ⌘R in Hermes Desktop to reload the UI."
