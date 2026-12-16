#!/usr/bin/env bash
# Live demo, run on the SENDER machine (netem shapes packets leaving it).
# Start the receiver on the other machine first (see docs/demo.md).
#
# Usage:
#   sudo -E experiments/demo.sh RECEIVER_IP IFACE [SOURCE]
#
# SOURCE is a WAV file (default experiments/test_audio.wav) or "mic".
#
# Timeline (about 80 s):
#    0 s  clean stream               buffer settles near its minimum
#   20 s  add 50 ms delay, 50 ms jitter   buffer grows
#   45 s  remove the jitter          buffer shrinks back
#   60 s  drop every packet for 3 s  outage, then playback resumes
#   80 s  stop
set -euo pipefail

[[ $# -ge 2 ]] || { sed -n '2,15p' "$0" | sed 's/^# \{0,1\}//'; exit 2; }
host=$1 iface=$2 source=${3:-experiments/test_audio.wav}
cd "$(dirname "$0")/.."
netem=${NETEM:-netem/netem.sh}
py=${PYTHON:-python3}

[[ $source == mic || -f $source ]] || $py -m experiments.make_audio

cleanup() {
  [[ -n ${pid:-} ]] && kill "$pid" 2>/dev/null || true
  $netem clear "$iface" >/dev/null 2>&1 || true
}
trap cleanup EXIT INT TERM

say() { printf '\n[%3ds] === %s ===\n' "$SECONDS" "$*"; }
wait_until() { while (( SECONDS < $1 )); do sleep 0.2; done; }

$netem clear "$iface" >/dev/null 2>&1 || true
mkdir -p logs/demo
SECONDS=0
say "clean stream to $host"
$py -m sender.sender "$source" --host "$host" \
  --log logs/demo/sent.csv --feedback-log logs/demo/feedback.csv &
pid=$!

wait_until 20; say "adding 50 ms delay with 50 ms jitter: watch the buffer grow"
$netem apply "$iface" --delay 50 --jitter 50

wait_until 45; say "removing the jitter: watch the buffer shrink"
$netem change "$iface" --delay 50

wait_until 60; say "outage: dropping every packet for 3 s"
$netem change "$iface" --delay 50 --loss 100

wait_until 63; say "network back: playback should resume within 1 s"
$netem clear "$iface"

wait_until 80; say "demo over"
