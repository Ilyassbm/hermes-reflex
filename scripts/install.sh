#!/usr/bin/env bash
set -euo pipefail

REPO_DIR="$(cd "$(dirname "$0")/.." && pwd)"
HERMES_HOME="${HERMES_HOME:-$HOME/.hermes}"
PLUGIN_DST="$HERMES_HOME/plugins/hermes-reflex"
DESKTOP_DST="$HERMES_HOME/desktop-plugins/hermes-reflex"

mkdir -p "$HERMES_HOME/plugins" "$HERMES_HOME/desktop-plugins"

# Link the unified plugin into ~/.hermes/plugins/hermes-reflex (dev-friendly)
if [ -L "$PLUGIN_DST" ] || [ -e "$PLUGIN_DST" ]; then
  rm -rf "$PLUGIN_DST"
fi
ln -s "$REPO_DIR" "$PLUGIN_DST"
echo "linked    agent plugin   -> $PLUGIN_DST"

# Also copy the Desktop half in-place so Hermes Desktop loads it immediately
mkdir -p "$DESKTOP_DST"
cp "$REPO_DIR/desktop/plugin.js" "$DESKTOP_DST/plugin.js"
echo "installed desktop plugin -> $DESKTOP_DST/plugin.js"

# Enable via hermes CLI when available
if command -v hermes >/dev/null 2>&1; then
  hermes plugins enable hermes-reflex >/dev/null 2>&1 || true
  echo "enabled   hermes-reflex"
fi

echo ""
echo "Next step: ensure allow_gateway_injection is enabled in $HERMES_HOME/config.yaml:"
echo "  plugins:"
echo "    entries:"
echo "      hermes-reflex:"
echo "        enabled: true"
echo "        allow_gateway_injection: true"
