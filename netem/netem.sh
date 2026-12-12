#!/usr/bin/env bash
# Add controlled delay, jitter, loss and duplication with Linux tc/netem.
#
# Usage:
#   netem/netem.sh apply  IFACE [options]   clear old rules, then add new ones
#   netem/netem.sh change IFACE [options]   change the rules mid-run (for S4)
#   netem/netem.sh clear  IFACE             remove all rules
#   netem/netem.sh show   IFACE             print the current rules
#
# Options (all optional, numbers only):
#   --delay MS       fixed delay added to every packet
#   --jitter MS      random variation around the delay (needs --delay)
#   --loss PCT       percentage of packets dropped (100 drops everything)
#   --duplicate PCT  percentage of packets sent twice
#   --dry-run        print the tc commands without running them
#
# Examples:
#   sudo netem/netem.sh apply enp0s3 --delay 50 --jitter 30 --loss 1
#   sudo netem/netem.sh change enp0s3 --delay 50
#   sudo netem/netem.sh clear enp0s3
#
# Rules apply to packets leaving IFACE, so run this on the sender.
# Jitter can reorder packets, which the receiver is meant to handle.
set -euo pipefail

usage() { sed -n '2,24p' "$0" | sed 's/^# \{0,1\}//'; exit "${1:-0}"; }
die() { echo "netem.sh: $*" >&2; exit 2; }
is_num() { [[ $1 =~ ^[0-9]+([.][0-9]+)?$ ]]; }

[[ $# -ge 1 ]] || usage 2
cmd=$1; shift
case $cmd in -h|--help|help) usage 0 ;; esac
[[ $# -ge 1 ]] || die "missing interface name"
iface=$1; shift

delay="" jitter="" loss="" dup="" dry=0
while [[ $# -gt 0 ]]; do
  case $1 in
    --delay|--jitter|--loss|--duplicate)
      [[ $# -ge 2 ]] || die "$1 needs a value"
      is_num "$2" || die "$1 must be a number, got '$2'"
      case $1 in
        --delay) delay=$2 ;; --jitter) jitter=$2 ;;
        --loss) loss=$2 ;; --duplicate) dup=$2 ;;
      esac
      shift 2 ;;
    --dry-run) dry=1; shift ;;
    *) die "unknown option '$1'" ;;
  esac
done

for v in "$loss" "$dup"; do
  [[ -z $v ]] || awk -v x="$v" 'BEGIN{exit !(x<=100)}' || die "percentages must be 100 or less"
done

if [[ $cmd == clear || $cmd == show ]]; then
  [[ -z $delay$jitter$loss$dup ]] || die "$cmd takes no impairment options"
fi

if [[ $dry -eq 0 ]]; then
  ip link show "$iface" >/dev/null 2>&1 || die "no interface called '$iface'"
fi

run() {
  if [[ $dry -eq 1 ]]; then echo "$*"; return; fi
  if [[ $EUID -ne 0 ]]; then sudo "$@"; else "$@"; fi
}

netem_args() {
  local a=()
  [[ -n $jitter && -z $delay ]] && die "--jitter needs --delay"
  if [[ -n $delay ]]; then
    a+=(delay "${delay}ms")
    [[ -n $jitter ]] && a+=("${jitter}ms")
  fi
  [[ -n $loss ]] && a+=(loss "${loss}%")
  [[ -n $dup ]] && a+=(duplicate "${dup}%")
  [[ ${#a[@]} -gt 0 ]] || die "give at least one of --delay, --loss or --duplicate"
  echo "${a[@]}"
}

case $cmd in
  apply)
    args=$(netem_args)
    # Remove old rules first; an error here only means there were none.
    if [[ $dry -eq 1 ]]; then echo "tc qdisc del dev $iface root"
    else run tc qdisc del dev "$iface" root 2>/dev/null || true; fi
    # shellcheck disable=SC2086
    run tc qdisc add dev "$iface" root netem $args ;;
  change)
    args=$(netem_args)
    # shellcheck disable=SC2086
    run tc qdisc change dev "$iface" root netem $args ;;
  clear)
    if [[ $dry -eq 1 ]]; then echo "tc qdisc del dev $iface root"
    else run tc qdisc del dev "$iface" root 2>/dev/null || true; fi ;;
  show)
    if [[ $dry -eq 1 ]]; then echo "tc qdisc show dev $iface"; else tc qdisc show dev "$iface"; fi ;;
  *) die "unknown command '$cmd' (use apply, change, clear or show)" ;;
esac
