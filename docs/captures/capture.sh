#!/usr/bin/env bash
# Capture one 60-second adaptive run per scenario, headers only, for docs/wireshark.md.
#
# Run from the repository root:  docs/captures/capture.sh [CONDITION...]
# It runs in a private network namespace with its own `lo`, so it needs no sudo
# and other traffic on the machine is neither impaired nor captured.
set -euo pipefail

if [[ ${1:-} != --inside ]]; then
  exec unshare --user --map-root-user --net "$0" --inside "$@"
fi

out=docs/captures
py=python3; [[ -x .venv/bin/python ]] && py=.venv/bin/python
ids=("${@:2}"); [[ ${#ids[@]} -gt 0 ]] || ids=(S1 S2-j30 S3-l5 S4 S5)
ip link set lo up
for id in "${ids[@]}"; do
  tmp=$(mktemp)
  # Same as tcpdump -s 64, but tcpdump cannot drop its privileges inside the namespace.
  # 64 bytes = Ethernet 14 + IP 20 + UDP 8 + our header 12 (feedback 13), and a little audio.
  dumpcap -q -i lo -s 64 -P -f "udp port 5004 or udp port 5005" -w "$tmp" &
  cap=$!
  sleep 1
  "$py" -m experiments.run_all --only "$id" --modes adaptive --reps 1 --seconds 60 --out "$out" --redo
  kill -INT $cap; wait $cap || true
  mv "$tmp" "$out/$id/adaptive/rep1/$id.pcap"
done
