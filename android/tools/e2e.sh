#!/bin/sh
# The Kotlin engine against the real server, end to end. Runs on Atlas (never on Hyperion), from any folder:
#   android/tools/e2e.sh
# Starts android/tools/fake_server.py (the real `familiar serve`, fake model, scripted speech) on a free local port,
# runs :protocol:test's EndToEndTest against it, then stops the server by its PID.
set -eu
cd "$(dirname "$0")/../.."
REPO=$(pwd)
READY="$REPO/android/build/e2e-ready.json"
mkdir -p "$REPO/android/build"
/bin/rm -f "$READY"
uv sync --frozen -q
"$REPO/.venv/bin/python" android/tools/fake_server.py --ready-file "$READY" >/dev/null &
PID=$!
trap 'kill "$PID" 2>/dev/null || true; wait "$PID" 2>/dev/null || true' EXIT INT TERM
i=0
while [ ! -s "$READY" ]; do
    i=$((i + 1))
    if [ "$i" -gt 600 ] || ! kill -0 "$PID" 2>/dev/null; then echo "fake server not ready" >&2; exit 1; fi
    sleep 0.1
done
WS=$("$REPO/.venv/bin/python" -c 'import json, sys; print(json.load(open(sys.argv[1]))["ws"])' "$READY")
echo "fake server $WS (pid $PID)"
cd android
nice -n 19 ./gradlew --no-daemon -q -Dorg.gradle.workers.max=2 :protocol:test --tests '*EndToEndTest*' --rerun \
    -PfamiliarE2eWs="$WS"
