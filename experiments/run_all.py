"""Run scenarios S1 to S5 unattended and save every log in its own folder.

Each run streams the same test WAV from sender to receiver while netem
impairs the sender's outgoing interface, then stores the logs in
    results/<condition>/<mode>/rep<N>/
Modes are the adaptive buffer and fixed 60, 100 and 200 ms buffers.

Conditions are in experiments/scenarios.csv. The netem column sets the
impairment for the whole run; events change it at a given second, for
example "30:delay=50 jitter=50;60:delay=50". With --seconds below 120 the
event times are scaled to fit, which is what the rehearsal uses.

Run from the repository root on the sender machine:

    # Full experiment: 10 conditions x 4 modes x 3 repeats, about 4 hours
    python3 -m experiments.run_all --iface lo

    # 10-second rehearsal of every condition, results kept apart
    python3 -m experiments.run_all --iface lo --seconds 10 --reps 1 --out results/rehearsal

    # Receiver on another machine (reached with ssh, repo already cloned there)
    python3 -m experiments.run_all --iface enp0s3 --receiver 192.168.56.102 \\
        --ssh user@192.168.56.102 --remote-dir ~/CN-Project

    # See what would happen without running anything
    python3 -m experiments.run_all --dry-run

Netem needs root: you are asked for your sudo password once at the start.
Finished runs are skipped, so the command can be restarted after a crash.
Netem rules are always cleared at the end, also after an error or Ctrl+C.
"""

import argparse
import csv
import json
import os
import shlex
import signal
import subprocess
import sys
import threading
import time
from datetime import datetime

from common import config

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCENARIOS = os.path.join(ROOT, "experiments", "scenarios.csv")
NETEM = os.path.join(ROOT, "netem", "netem.sh")
FULL_SECONDS = 120
MODES = ("adaptive", "fixed60", "fixed100", "fixed200")
NETEM_KEYS = {"delay": "--delay", "jitter": "--jitter", "loss": "--loss", "duplicate": "--duplicate"}
START_WAIT_S = 1.5      # receiver start-up time before the sender begins
DRAIN_S = 1.5           # time after the sender ends for the last packets to play
LOG_FILES = ("sent.csv", "feedback.csv", "packets.csv", "intervals.csv", "adjustments.csv", "playout.csv")


# ---------- scenario file ----------

def parse_netem(text):
    """'delay=50 jitter=30' -> {'delay': '50', 'jitter': '30'}."""
    out = {}
    for part in text.split():
        key, sep, value = part.partition("=")
        if not sep or key not in NETEM_KEYS:
            raise ValueError(f"bad netem setting {part!r}; use {', '.join(NETEM_KEYS)}")
        float(value)  # raises ValueError if not a number
        out[key] = value
    return out


def parse_events(text):
    """'30:delay=50 jitter=50;60:delay=50' -> [(30.0, {...}), (60.0, {...})]."""
    events = []
    for item in filter(None, (s.strip() for s in text.split(";"))):
        at, sep, rule = item.partition(":")
        if not sep:
            raise ValueError(f"bad event {item!r}; use seconds:settings")
        events.append((float(at), parse_netem(rule)))
    return sorted(events, key=lambda e: e[0])


def load_scenarios(path=SCENARIOS):
    with open(path, newline="") as f:
        rows = list(csv.DictReader(f))
    for row in rows:
        row["netem_rules"] = parse_netem(row["netem"] or "")
        row["event_list"] = parse_events(row["events"] or "")
        if row["event_list"] and not row["netem_rules"]:
            raise ValueError(f"{row['id']}: events need a starting netem rule to change")
    return rows


def scale_events(events, seconds):
    """Fit event times written for a 120 s run into a shorter one."""
    k = min(1.0, seconds / FULL_SECONDS)
    return [(round(at * k, 3), rule) for at, rule in events]


def netem_args(rules):
    args = []
    for key, value in rules.items():
        args += [NETEM_KEYS[key], value]
    return args


def mode_args(mode):
    if mode == "adaptive":
        return ["--mode", "adaptive"]
    return ["--mode", "fixed", "--buffer", mode.removeprefix("fixed")]


def plan_runs(scenarios, modes, reps):
    """All runs in order. Repeats form the outer loop, so a stopped
    experiment still has every condition at least once."""
    return [(rep, sc, mode) for rep in range(1, reps + 1) for sc in scenarios for mode in modes]


def run_dir(out, sc, mode, rep):
    return os.path.join(out, sc["id"], mode, f"rep{rep}")


def is_complete(folder):
    try:
        with open(os.path.join(folder, "meta.json")) as f:
            return json.load(f).get("complete") is True
    except (OSError, ValueError):
        return False


# ---------- running ----------

class Netem:
    def __init__(self, iface, enabled, dry_run, log):
        self.iface, self.enabled, self.dry_run, self.log = iface, enabled, dry_run, log
        self._keepalive = None

    def _call(self, *args):
        cmd = [NETEM, args[0], self.iface, *args[1:]]
        if self.dry_run or not self.enabled:
            cmd.append("--dry-run")
        out = subprocess.run(cmd, check=True, capture_output=True, text=True).stdout.strip()
        tag = "" if self.enabled and not self.dry_run else " (not applied)"
        for line in out.splitlines():
            self.log(f"    netem{tag}: {line}")
        return out

    def apply(self, rules):
        return self._call("apply", *netem_args(rules)) if rules else self.clear()

    def change(self, rules):
        return self._call("change", *netem_args(rules))

    def clear(self):
        return self._call("clear")

    def start_sudo(self):
        """Ask for the sudo password once and keep it valid for the whole run."""
        if not self.enabled or self.dry_run or os.geteuid() == 0:
            return
        subprocess.run(["sudo", "-v"], check=True)
        stop = threading.Event()

        def refresh():
            while not stop.wait(60):
                subprocess.run(["sudo", "-n", "-v"], capture_output=True)
        threading.Thread(target=refresh, daemon=True).start()
        self._keepalive = stop

    def stop_sudo(self):
        if self._keepalive:
            self._keepalive.set()


def receiver_cmd(args, folder, mode, python):
    return [python, "-m", "receiver.receiver", "--quiet", "--port", str(args.port),
            "--feedback-port", str(args.feedback_port), *mode_args(mode),
            "--out", os.path.join(folder, "received.wav"),
            "--log", os.path.join(folder, "packets.csv"),
            "--stats", os.path.join(folder, "intervals.csv"),
            "--adjust-log", os.path.join(folder, "adjustments.csv")]


def sender_cmd(args, folder, wav):
    return [sys.executable, "-m", "sender.sender", wav, "--host", args.receiver,
            "--port", str(args.port), "--feedback-port", str(args.feedback_port),
            "--log", os.path.join(folder, "sent.csv"),
            "--feedback-log", os.path.join(folder, "feedback.csv")]


def start_receiver(args, folder, mode):
    if not args.ssh:
        cmd = receiver_cmd(args, folder, mode, sys.executable)
        return subprocess.Popen(cmd, cwd=ROOT, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
    # On the other machine, write to a scratch folder and stop with SIGINT after a time limit.
    remote = f"/tmp/cn-run/{os.path.relpath(folder, args.out)}"
    limit = args.seconds + START_WAIT_S + DRAIN_S + 10
    inner = " ".join(shlex.quote(c) for c in receiver_cmd(args, remote, mode, args.remote_python))
    script = (f"rm -rf {shlex.quote(remote)} && mkdir -p {shlex.quote(remote)} && "
              f"cd {args.remote_dir} && exec timeout -s INT {limit:.0f} {inner}")
    return subprocess.Popen(["ssh", args.ssh, script], stdout=subprocess.DEVNULL,
                            stderr=subprocess.PIPE, text=True)


def stop_receiver(args, proc, folder):
    if args.ssh:
        subprocess.run(["ssh", args.ssh, "pkill -INT -f receiver.receiver"], capture_output=True)
    else:
        proc.send_signal(signal.SIGINT)
    try:
        _, err = proc.communicate(timeout=15)
    except subprocess.TimeoutExpired:
        proc.kill()
        _, err = proc.communicate()
    if args.ssh:
        remote = f"/tmp/cn-run/{os.path.relpath(folder, args.out)}"
        subprocess.run(["scp", "-q", f"{args.ssh}:{remote}/*", folder], check=False)
    return proc.returncode, (err or "").strip()


def count_rows(path):
    try:
        with open(path) as f:
            return max(0, sum(1 for _ in f) - 1)
    except OSError:
        return 0


def run_one(args, sc, mode, rep, wav, netem, log):
    folder = run_dir(args.out, sc, mode, rep)
    events = scale_events(sc["event_list"], args.seconds)
    meta = {"condition": sc["id"], "scenario": sc["scenario"], "mode": mode, "rep": rep,
            "seconds": args.seconds, "netem": sc["netem"], "events": [[t, r] for t, r in events],
            "iface": args.iface, "netem_applied": netem.enabled and not args.dry_run,
            "commit": git_commit(), "started": datetime.now().isoformat(timespec="seconds"),
            "complete": False}
    log(f"  {sc['id']} {mode} rep{rep}: {sc['purpose']}")
    if args.dry_run:
        netem.apply(sc["netem_rules"])
        for at, rule in events:
            log(f"    at {at:g} s:")
            netem.change(rule)
        netem.clear()
        return True

    os.makedirs(folder, exist_ok=True)
    for name in LOG_FILES + ("received.wav", "meta.json"):
        if os.path.exists(os.path.join(folder, name)):
            os.remove(os.path.join(folder, name))

    netem.apply(sc["netem_rules"])
    rx = start_receiver(args, folder, mode)
    tx = None
    try:
        time.sleep(START_WAIT_S)
        if rx.poll() is not None:
            raise RuntimeError(f"receiver stopped at start: {rx.stderr.read().strip()}")
        t0 = time.monotonic()
        tx = subprocess.Popen(sender_cmd(args, folder, wav), cwd=ROOT,
                              stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
        applied = []
        for at, rule in events:
            wait = t0 + at - time.monotonic()
            if wait > 0 and tx.poll() is None:
                time.sleep(wait)
            if tx.poll() is not None:
                break
            netem.change(rule)
            applied.append([round(time.monotonic() - t0, 3), rule])
        _, tx_err = tx.communicate(timeout=args.seconds + 60)
        time.sleep(DRAIN_S)
    finally:
        if tx is not None and tx.poll() is None:
            tx.kill()
        rx_code, rx_err = stop_receiver(args, rx, folder)
        netem.clear()

    sent = count_rows(os.path.join(folder, "sent.csv"))
    got = count_rows(os.path.join(folder, "packets.csv"))
    expected = args.seconds * config.PACKETS_PER_SECOND
    missing = [n for n in LOG_FILES if not os.path.exists(os.path.join(folder, n))]
    problems = []
    if tx.returncode != 0:
        problems.append(f"sender exited with {tx.returncode}: {tx_err[-300:]}")
    if missing:
        problems.append(f"missing logs: {', '.join(missing)}")
    if sent < 0.98 * expected:
        problems.append(f"only {sent} of about {expected} packets sent")
    if got == 0:
        problems.append("receiver logged no packets")
    if rx_err and "Traceback" in rx_err:
        problems.append(f"receiver error: {rx_err[-300:]}")
    meta.update({"events_applied": applied, "packets_sent": sent, "packets_logged": got,
                 "receiver_exit": rx_code, "problems": problems, "complete": not problems,
                 "finished": datetime.now().isoformat(timespec="seconds")})
    with open(os.path.join(folder, "meta.json"), "w") as f:
        json.dump(meta, f, indent=2)
    log(f"    {'ok' if not problems else 'FAILED'}: {sent} sent, {got} logged"
        + ("" if not problems else " - " + "; ".join(problems)))
    return not problems


def git_commit():
    try:
        return subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT, check=True,
                              capture_output=True, text=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return "unknown"


def ensure_wav(seconds, out):
    """The standard 2-minute test WAV, or a shorter one for rehearsals."""
    import wave
    from experiments import make_audio
    path = (os.path.join(ROOT, make_audio.DEFAULT_PATH) if seconds == FULL_SECONDS
            else os.path.join(out, f"test_audio_{seconds}s.wav"))
    if not os.path.exists(path):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with wave.open(path, "wb") as w:
            w.setnchannels(config.CHANNELS)
            w.setsampwidth(config.SAMPLE_WIDTH)
            w.setframerate(config.SAMPLE_RATE)
            w.writeframes(make_audio.make(seconds))
    return path


def main(argv=None):
    p = argparse.ArgumentParser(description="Run the S1 to S5 experiments unattended.")
    p.add_argument("--iface", default="lo", help="sender's outgoing interface for netem (default lo)")
    p.add_argument("--receiver", default="127.0.0.1", help="receiver address")
    p.add_argument("--port", type=int, default=config.AUDIO_PORT)
    p.add_argument("--feedback-port", type=int, default=config.FEEDBACK_PORT)
    p.add_argument("--seconds", type=int, default=FULL_SECONDS, help="length of each run (default 120)")
    p.add_argument("--reps", type=int, default=3)
    p.add_argument("--only", nargs="+", metavar="ID", help="conditions to run, e.g. S1 S2-j50")
    p.add_argument("--modes", nargs="+", default=list(MODES), choices=MODES)
    p.add_argument("--out", default=os.path.join(ROOT, "results"))
    p.add_argument("--redo", action="store_true", help="run again even if a run finished before")
    p.add_argument("--no-netem", action="store_true", help="skip impairments (to test the pipeline)")
    p.add_argument("--dry-run", action="store_true", help="print the plan and netem commands only")
    p.add_argument("--ssh", help="user@host to start the receiver on another machine")
    p.add_argument("--remote-dir", default="~/CN-Project", help="repo folder on the receiver machine")
    p.add_argument("--remote-python", default="python3")
    args = p.parse_args(argv)
    if args.seconds < 5:
        p.error("--seconds must be at least 5")
    if args.ssh and args.receiver == "127.0.0.1":
        p.error("with --ssh, give the receiver's address with --receiver")

    scenarios = load_scenarios()
    if args.only:
        unknown = set(args.only) - {s["id"] for s in scenarios}
        if unknown:
            p.error(f"unknown condition(s): {', '.join(sorted(unknown))}")
        scenarios = [s for s in scenarios if s["id"] in args.only]
    runs = plan_runs(scenarios, args.modes, args.reps)
    todo = [r for r in runs if args.redo or args.dry_run or not is_complete(run_dir(args.out, r[1], r[2], r[0]))]
    per_run = args.seconds + START_WAIT_S + DRAIN_S + 2
    print(f"{len(runs)} runs planned, {len(todo)} to do, about {len(todo) * per_run / 60:.0f} minutes.")

    def log(msg):
        print(msg, flush=True)

    netem = Netem(args.iface, not args.no_netem, args.dry_run, log)
    wav = None if args.dry_run else ensure_wav(args.seconds, args.out)
    signal.signal(signal.SIGTERM, lambda *_: (_ for _ in ()).throw(KeyboardInterrupt()))
    failed = []
    try:
        netem.start_sudo()
        for i, (rep, sc, mode) in enumerate(todo, 1):
            log(f"[{i}/{len(todo)}]")
            try:
                if not run_one(args, sc, mode, rep, wav, netem, log):
                    failed.append((sc["id"], mode, rep))
            except (RuntimeError, subprocess.SubprocessError, OSError) as e:
                log(f"    FAILED: {e}")
                failed.append((sc["id"], mode, rep))
    except KeyboardInterrupt:
        log("\nStopped. Finished runs are kept; run the same command to continue.")
        return 130
    finally:
        try:
            netem.clear()
        except subprocess.CalledProcessError as e:
            log(f"WARNING: could not clear netem on {args.iface}: {e}. "
                f"Run: netem/netem.sh clear {args.iface}")
        netem.stop_sudo()
    if failed:
        log(f"{len(failed)} run(s) failed: " + ", ".join(f"{c}/{m}/rep{r}" for c, m, r in failed))
        log("Run the same command again to repeat only those.")
        return 1
    log("All runs finished.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
