import json

import pytest

from experiments import run_all


def test_scenario_file_has_the_10_conditions():
    rows = run_all.load_scenarios()
    assert [r["id"] for r in rows] == [
        "S1", "S2-j10", "S2-j30", "S2-j50", "S2-j100",
        "S3-l1", "S3-l5", "S3-l10", "S4", "S5"]


def test_full_plan_is_120_runs():
    runs = run_all.plan_runs(run_all.load_scenarios(), run_all.MODES, 3)
    assert len(runs) == 120
    assert runs[0][0] == 1 and runs[-1][0] == 3     # repeats are the outer loop


def test_s4_and_s5_events():
    rows = {r["id"]: r for r in run_all.load_scenarios()}
    assert rows["S4"]["event_list"] == [(30.0, {"delay": "50", "jitter": "50"}), (60.0, {"delay": "50"})]
    assert rows["S5"]["event_list"] == [(60.0, {"loss": "100"}), (63.0, {"loss": "0"})]


def test_events_scale_for_short_runs():
    events = [(30.0, {}), (60.0, {})]
    assert run_all.scale_events(events, 10) == [(2.5, {}), (5.0, {})]
    assert run_all.scale_events(events, 120) == events


def test_netem_args_and_bad_settings():
    assert run_all.netem_args(run_all.parse_netem("delay=50 jitter=30 loss=1")) == \
        ["--delay", "50", "--jitter", "30", "--loss", "1"]
    for bad in ("delay50", "speed=5", "loss=abc"):
        with pytest.raises(ValueError):
            run_all.parse_netem(bad)
    with pytest.raises(ValueError):
        run_all.parse_events("delay=50")


def test_mode_args():
    assert run_all.mode_args("adaptive") == ["--mode", "adaptive"]
    assert run_all.mode_args("fixed200") == ["--mode", "fixed", "--buffer", "200"]


def test_is_complete(tmp_path):
    assert not run_all.is_complete(tmp_path)
    (tmp_path / "meta.json").write_text(json.dumps({"complete": False}))
    assert not run_all.is_complete(tmp_path)
    (tmp_path / "meta.json").write_text(json.dumps({"complete": True}))
    assert run_all.is_complete(tmp_path)


def test_dry_run_prints_every_netem_command(capsys):
    assert run_all.main(["--dry-run", "--only", "S4", "S5", "--modes", "adaptive", "--reps", "1"]) == 0
    out = capsys.readouterr().out
    assert "apply lo" not in out          # netem.sh prints tc commands, not its own
    assert "netem delay 50ms 50ms" in out
    assert "netem loss 100%" in out
    assert out.count("tc qdisc del dev lo root") >= 3
