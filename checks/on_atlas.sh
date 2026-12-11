#!/bin/bash
# Run a check on Atlas (MLX and the server run there, never on Hyperion's GPU while Atin works).
# Usage: checks/on_atlas.sh <check.py> [args]. On Atlas itself it runs in place. Elsewhere it copies this working
# tree (read only; no .git, .venv or caches) to a fresh directory on Atlas per run,
# ~/swarm/familiar-remote/<caller>/run-<id>/, runs it there and removes it after, so two runs from one checkout
# never share build inputs.
# Two lanes, whoever starts the check (the host operator's terms, Dec 2, 11:39 PM PST): a phone check (it imports ios.py,
# calls simctl, or lives under ios/) runs four at once (one until Dec 3, 12:51 AM: a phone check is about 2 min, 22 s
# of simulator boot and then UI tests that wait on the clock at a few percent of a core, and the one lane held two
# W13 Feed checks while Atlas was 61 percent idle; ios.py's SIM_SLOTS says 2 as well); server checks run six at once
# (Familiar Test Speed, Dec 3, 12:40 AM,
# on Atin's ruling that Familiar has Atlas tonight: two lanes left seven runs waiting on Hyperion while Atlas was 75
# percent idle, and a server check costs Atlas a core or two now that its environment is cloned from uv's cache in
# under a second). On Dec 1 ten started at once, each with its own copy and uv sync, and Atlas's load passed 340. A run
# takes its slot before it copies anything and keeps it until its folder there is removed. Atlas holds a slot of its
# own for the check itself, so one that outlives a dropped connection still keeps the next waiting. Once it holds its
# slot on Atlas, a phone check waits for room: 20 percent of Atlas idle or reniced, fewer than sim_cap simulators booted in
# total (4 on the night of Dec 3, 3 since) and fewer familiar-check simulators than phone lanes. A server check starts as soon as it
# holds a lane: another project's load on
# Atlas does not hold Familiar (Atin, Dec 3, 12:35 AM). One check at a time reads Atlas and starts, so two never pass
# on the same reading. Callers need no wait of their own before this script.
set -euo pipefail
cd "$(dirname "$0")/.."
check="$1"; shift
# Names are relative to checks/; a caller that writes checks/<name> means the same file (it once ran nothing, exit 2).
check="${check#checks/}"
# A check that outlives this many seconds is stopped with everything it started (Dec 3, 12:24 AM: one hung for 38
# minutes on 0.2 s of CPU while it held a server lane).
limit="${FAMILIAR_CHECK_LIMIT:-2400}"
# Server and phone lanes on Atlas; tests pin them to prove the caps.
lanes="${FAMILIAR_SERVER_LANES:-6}"
# Three phone lanes since Dec 3, 1:27 AM (two from 12:51 AM): three phone checks waited 5 to 7 min for two lanes while
# Atlas was 80 percent idle with all eight lanes held. The room gate caps the simulators booted on Atlas in total, ours
# and other projects': fewer than 4 for the night of Dec 3 (the host operator, 1:37 AM: another project keeps an idle one booted, and
# under 3 only two of ours could run beside it), fewer than 3 since 7:12 AM that morning, the check queue clear.
# Four phone lanes and a cap of 5 ran from Dec 3, 5:55 AM until Feed 0.8 landed at 5:57 AM (the host operator's yes, 5:51 AM:
# three lanes were the critical path for Feed's seven phone checks; a phone check is 41 s of work, 19 s of it a
# simulator boot). Three lanes and a cap of 4 again since; the cap went to 3 at 7:12 AM, the check queue clear and
# Rules the one branch left (the host operator's term for the morning after).
# Four lanes and a cap of 5 again from Dec 3, 10:30 AM for the day's queue (nine app seats, a round of eight phone
# checks each waiting 30 to 45 min on three lanes; the host operator's yes), three and fewer than 3 once it clears.
# sim_cap is the host operator's term as it says it, "fewer than N booted in total", so a check starts only when its own
# simulator keeps the total under N; one still booting counts (until 10:30 AM only Booted ones did and the cap was
# read as at most N: the host operator saw three of ours booted under a cap of 3, 10:21 AM).
phone_lanes="${FAMILIAR_PHONE_LANES:-4}"
sim_cap="${FAMILIAR_SIM_CAP:-5}"
floor="${FAMILIAR_PHONE_IDLE:-20}"

lane=server
case "$check" in
  *ios/*) lane=phone ;;
  *) if grep -q -E '^(from ios import|import ios)|simctl' "checks/$check" 2>/dev/null; then lane=phone; fi ;;
esac
# How often a waiting run tries for its slot, and how long a start holds the start gate (tests shorten both). A phone
# check holds it 15 s so the next reading of Atlas sees its load; a server check reads nothing, so 3 s only keeps the
# copies and syncs of a burst from landing in the same second.
poll="${FAMILIAR_TURN_POLL:-2}"
if [ "$lane" = phone ]; then spacing="${FAMILIAR_START_SPACING:-15}"; else spacing="${FAMILIAR_START_SPACING:-3}"; fi
# How often a phone check waiting for room reads Atlas again (tests shorten it).
room_poll="${FAMILIAR_ROOM_POLL:-30}"

# Holds a flock on fd 9 of one slot file in $1 for this lane: the kernel frees it once every process that inherited
# fd 9 has exited. The phone lane's slot keeps the name of the old single slot, so a caller on an older runner and a
# phone check still exclude each other. A blocking `lockf 9` busy-waits in the macOS kernel and pins a core per
# waiter (Hyperion, Dec 2, 11:14 PM), so this polls.
# Waiters take a freed slot in the order they arrived: each leaves a ticket (named by its arrival time and pid) in
# $dir/queue-<lane>/, and only the oldest live ticket's holder tries the slot files; a ticket whose process is gone is
# removed by whoever finds it. Before Dec 3, 5:50 AM a freed slot went to whichever waiter polled first, and three
# Feed phone checks waited 33 min while younger ones took the lanes.
# A check run with FAMILIAR_CHECK_PRIORITY=1 leaves a ticket named 0-<time>-<pid>, which sorts before every plain
# one (those begin with the epoch's digits) on this machine's queue and on Atlas's, so it takes the next freed slot in
# each; runners on older trees defer to it too, since they read the same folder. For the one check that decides
# something, not a seat's round (Crow's Nest, Dec 3, 11:07 AM: W16 Cellular's a1, 23 runs back in arrival order).
prio=""
if [ "${FAMILIAR_CHECK_PRIORITY:-0}" = 1 ]; then prio="0-"; fi
first_in_line() {
  local t
  for t in $(ls "$1" 2>/dev/null | sort); do
    if kill -0 "${t##*-}" 2>/dev/null; then echo "$t"; return 0; fi
    /bin/rm -f "$1/$t"
  done
}

take_slot() {
  local dir="$1" old="$2" i said="" queue ticket
  local -a files=()
  mkdir -p "$dir"
  if [ "$lane" = phone ]; then
    files=("$dir/$old"); for ((i = 2; i <= phone_lanes; i++)); do files+=("$dir/phone-$i.lock"); done
  else
    for ((i = 1; i <= lanes; i++)); do files+=("$dir/server-$i.lock"); done
  fi
  queue="$dir/queue-$lane"
  mkdir -p "$queue"
  ticket="$prio$(date +%s)-$$"
  echo "$check" > "$queue/$ticket"
  while :; do
    if [ "$(first_in_line "$queue")" = "$ticket" ]; then
      for i in "${files[@]}"; do
        exec 9>>"$i"
        if lockf -s -t 0 9; then
          echo "$check (pid $$ in $PWD, since $(date +%H:%M:%S))" > "$i"
          /bin/rm -f "$queue/$ticket"
          return 0
        fi
      done
    fi
    if [ -z "$said" ]; then
      if [ -n "$prio" ]; then
        echo "waiting for the next $lane slot, with priority, $(ls "$queue" | grep -vc "^$ticket$") others in line: $(cat "${files[@]}" 2>/dev/null | tr '\n' ';')" >&2
      else
        echo "waiting for a $lane slot behind $(ls "$queue" | grep -vc "^$ticket$"): $(cat "${files[@]}" 2>/dev/null | tr '\n' ';')" >&2
      fi
      said=1
    fi
    sleep "$poll"
  done
}

# A process and all its descendants, children first.
tree() {
  local c
  for c in $(ps -axo pid=,ppid= | awk -v p="$1" '$2 == p {print $1}'); do tree "$c"; done
  echo "$1"
}

# A phone check waits for Atlas to have 20 percent of its CPU for it, its own simulator keeping the total booted or
# booting under sim_cap,
# and fewer familiar-check simulators than phone lanes (one left booted by a run that died still counts). A server
# check waits for nothing but its lane (Atin, Dec 3: Familiar has Atlas tonight; other projects' runners were reniced
# to yield to ours).
# What a reniced process uses counts as free: Familiar runs at nice 0 and wins the scheduler, so a reniced load yields
# to a simulator the moment it boots (Dec 3, 5:41 AM: another project's load test ran 24 busy loops at nice 10 on 17 of Atlas's
# 24 cores, top said 0 percent idle, and three phone checks had waited 27 min for nothing).
# One reading of Atlas; `reading` says what it saw.
room_now() {
  local idle ceded ncpu booted ours
  idle=$(top -l 2 -n 0 -s 2 | grep "CPU usage" | tail -1 | sed -E 's/.* ([0-9.]+)% idle.*/\1/')
  ncpu=$(/usr/sbin/sysctl -n hw.ncpu 2>/dev/null || echo 24)
  ceded=$(ps -axo pcpu=,nice= | awk -v n="$ncpu" '$2 > 0 {s += $1} END {printf "%d", s / n}')
  devices=$(xcrun simctl list devices | grep -E '\((Booted|Booting)\)' || true)
  booted=$(printf '%s\n' "$devices" | grep -c . || true)
  ours=$(printf '%s\n' "$devices" | grep -c familiar-check || true)
  if [ "${FAMILIAR_KEEP_SIMS:-0}" = 1 ]; then
    # (keep) Settled kept lane simulators are outside the cap (the host operator, Dec 3, 2:02 PM): it counts boots in
    # progress and every other simulator, and the total may reach sim_cap (the kept ones and one other). This check
    # boots only when its lane's simulator is down, so its own boot counts only while fewer lanes are up than lanes.
    kept=$(printf '%s\n' "$devices" | grep 'familiar-lane-' | grep -c '(Booted)' || true)
    own=1; if [ "$kept" -ge "$phone_lanes" ]; then own=0; fi
    reading="${idle}% idle and ${ceded}% reniced, $kept kept lane simulators up, $((booted - kept)) others booted or booting"
    [ $(( ${idle%.*} + ceded )) -ge "$floor" ] && [ $((booted + own)) -le "$sim_cap" ]
  else
    reading="${idle}% idle and ${ceded}% reniced, $booted simulators booted or booting, $ours of them familiar-check"
    [ $(( ${idle%.*} + ceded )) -ge "$floor" ] && [ $((booted + 1)) -lt "$sim_cap" ] && [ "$ours" -lt "$phone_lanes" ]
  fi
}

wait_for_room() {
  # 20 percent, was 40 (Dec 3, 12:54 AM: Familiar's five running checks took 4 percent of Atlas while another
  # project's reniced checks took 500 and held the phone lane at 14 percent idle; ours run at nice 0 and win the
  # scheduler, and a phone check's UI tests wait on the clock, not the CPU).
  local said=""
  if [ "$lane" = server ]; then return 0; fi
  while ! room_now; do
    if [ -z "$said" ]; then
      echo "waiting for room on Atlas: $reading" >&2
      said=1
    fi
    sleep "$room_poll"
  done
}

if [ "$(uname -n)" = "${FAMILIAR_ATLAS_NODENAME:-studio.local}" ]; then
  locks="$HOME/swarm/familiar-ios/locks"
  take_slot "$locks" one-check.lock
  # Unused copies in the remote folder go, detached and at most once an hour (scripts/prune-atlas-remote; Engine
  # Room, Dec 7: 17 GiB in four days with nothing pruning it).
  stamp="$HOME/swarm/familiar-remote.noindex/.prune-stamp"
  if [ -z "$(find "$stamp" -mmin -60 2>/dev/null)" ]; then
    touch "$stamp" 2>/dev/null && { nohup scripts/prune-atlas-remote > /dev/null 2>&1 < /dev/null & }
  fi
  # This run's checkout wins every `import familiar`, in the check, the tests and the servers they start. The shared
  # environment holds the project as an editable install whose one path pointer is rewritten by whichever run synced
  # last, so without this a run that lost the race tested another seat's tree (W13 Jev, Dec 3, 2:01 AM: one gate in
  # six imported a neighbour's package). The guard after the sync fails loudly if it ever happens again.
  export PYTHONPATH="$PWD"
  uv sync -q --frozen
  py="${UV_PROJECT_ENVIRONMENT:-$PWD/.venv}/bin/python"
  if [ -x "$py" ] && [ -f familiar/__init__.py ]; then   # a tree without the package (the runner's own test) has nothing to assert
    "$py" -c 'import os, sys, familiar; p = os.path.realpath(familiar.__file__); here = os.path.realpath(os.getcwd()); sys.exit(0 if p.startswith(here + os.sep) else f"familiar imported from {p}, not this run at {here}")'
  fi
  # The start gate (fd 8): one check reads Atlas and starts at a time, and the next reads only after this one has had
  # 15 s to show its load (or has ended). A phone check waits for room before it takes the gate and reads once more
  # holding it (another may have started in between); a check waiting for room never holds the gate, which until
  # Dec 3, 5:44 AM would have kept every server check behind it while Atlas was busy.
  while :; do
    wait_for_room
    exec 8>>"$locks/start.lock"
    until lockf -s -t 0 8; do sleep "$poll"; done
    if [ "$lane" = server ] || room_now; then break; fi
    exec 8>&-
  done
  uv run --frozen python "checks/$check" "$@" 8>&- &
  pid=$!
  trap 'kill "$pid" 2>/dev/null || true' HUP INT TERM
  end=$((SECONDS + spacing))
  while [ "$SECONDS" -lt "$end" ] && kill -0 "$pid" 2>/dev/null; do sleep 1; done
  exec 8>&-
  # The watchdog: no output and none of this run's locks, so a sleeping one never holds the caller's ssh or a slot.
  # Its sleep is a child it kills on TERM: until Dec 3, 9:10 AM the kill below ended the subshell alone, and the
  # sleep outlived every run for the whole limit (687 of them on Atlas at ppid 1; the Captain, from another
  # project's orchestrator).
  ( exec >/dev/null 2>&1 8>&- 9>&-
    trap 'kill "${s:-}" 2>/dev/null; exit 0' TERM HUP INT
    sleep "$limit" & s=$!
    wait "$s"
    for p in $(tree "$pid"); do kill "$p"; done ) &
  watch=$!
  started=$SECONDS
  set +e
  wait "$pid"
  rc=$?
  set -e
  # The watchdog and its sleep, children first (the trap above covers a sleep this listing missed).
  for p in $(tree "$watch"); do kill "$p" 2>/dev/null || true; done
  if [ $((SECONDS - started)) -ge "$limit" ]; then
    echo "on_atlas: $check ran past its limit of $limit s and was stopped" >&2
    exit 124
  fi
  exit "$rc"
fi
take_slot "$HOME/.cache/familiar" on-atlas.lock
key="$(uname -n | cut -d. -f1)-$(pwd | shasum | cut -c1-10)"
# .noindex: Spotlight on Atlas indexed every copy (329 files a run, 1,589 in ten minutes; fseventsd at 115 to 165
# percent and six mdworkers, the host operator, Dec 3, 2:36 AM). Finder skips a folder whose name ends in .noindex.
remote="swarm/familiar-remote.noindex"
dest="$remote/$key/run-$(date +%Y%m%d-%H%M%S)-$$"
# 9>&-: ssh and rsync never inherit this machine's slot, which a shared ssh connection left behind would keep for good.
ssh -o BatchMode=yes atlas "mkdir -p ~/$dest" 9>&-
cleanup() { ssh -o BatchMode=yes atlas "/bin/rm -rf ~/$dest" 9>&- || true; }
trap cleanup EXIT
# *.noindex: local derived data (a compile-only build here, the probes' copy), never a build input on Atlas.
rsync -a --delete --exclude .git --exclude .venv --exclude __pycache__ --exclude .ruff_cache --exclude .swarm \
  --exclude '*.noindex' ./ "atlas:$dest/" 9>&-
args=""
for a in "$@"; do args="$args $(printf '%q' "$a")"; done
# One Python environment per uv.lock, shared by every caller and run whose lock matches (uv locks it during a sync):
# a fresh .venv per run cost about 1 GB of Atlas disk each, and Atlas ran out (Nov 23); one per caller reached 19
# copies by Dec 3 (APFS clones of uv's cache, so little real disk, but a sync and a directory per caller). Two trees
# with the same lock want the same packages, and uv clones them from its cache in under a second, so a new lock
# costs nothing but the first sync.
lock=$( { shasum uv.lock 2>/dev/null || echo none; } | cut -c1-12)
venv="$remote/venv-$lock"
# (w11) The archive's destination, when the caller names one (S8, S8b), goes along: ssh carries no environment.
pass=""
for v in FAMILIAR_ARCHIVE_DEST FAMILIAR_ARCHIVE_SUDO FAMILIAR_CHECK_PRIORITY FAMILIAR_KEEP_SIMS; do
  if [ -n "${!v:-}" ]; then pass="$pass $v=$(printf '%q' "${!v}")"; fi
done
# UV_CACHE_DIR: uv's cache in a .noindex folder of our own (a clone of ~/.cache/uv), so Spotlight indexes none of it.
ssh -o BatchMode=yes atlas "export PATH=\$HOME/.local/bin:/opt/homebrew/bin:\$PATH UV_PROJECT_ENVIRONMENT=\$HOME/$venv UV_CACHE_DIR=\$HOME/.cache/uv-familiar.noindex FAMILIAR_CALLER_KEY=$key$pass; cd ~/$dest && checks/on_atlas.sh $(printf '%q' "$check")$args" 9>&-
