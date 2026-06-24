#!/bin/sh
set -e

echo "[mcpo] Substituting environment variables into config..."
envsubst '$GITHUB_TOKEN $NOTION_API_KEY' \
  < /config/config.json.template \
  > /tmp/config.json

echo "[mcpo] Starting MCP proxy on port 8000..."
exec mcpo --config /tmp/config.json --port 8000 --host 0.0.0.0
