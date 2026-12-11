#!/usr/bin/env bash
# Installs the pinned wrangler into ~/.cache/familiar/pages-worker/ (never into the repo),
# then runs the local wrangler-dev test. Needs node >= 20 and npm network on first run.
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
CACHE="${HOME}/.cache/familiar/pages-worker"
mkdir -p "$CACHE"
if ! cmp -s "$HERE/package-lock.json" "$CACHE/package-lock.json" \
   || ! cmp -s "$HERE/package.json" "$CACHE/package.json" \
   || [ ! -x "$CACHE/node_modules/.bin/wrangler" ]; then
  /bin/cp -f "$HERE/package.json" "$HERE/package-lock.json" "$CACHE/"
  (cd "$CACHE" && npm ci --no-audit --no-fund --loglevel=error)
fi
export WRANGLER_BIN="$CACHE/node_modules/.bin/wrangler"
export PAGES_DIR="$HERE"
export WRANGLER_SEND_METRICS=false
export CLOUDFLARE_API_TOKEN= CLOUDFLARE_ACCOUNT_ID=
cd "$HERE"
exec node --test test/worker.test.mjs
