"""Tests for ProjectRio PR #181 ("Stat tracker: fix five recurring errors found in 2.2.0 games").

Each scenario boots a HUD in the top of the last inning with the CPU home team ahead, so the play
under test (or the outs after it) ends the game and the tracker writes a full stat file. It finds
inputs that produce the play in a throwaway emulator, then records the same inputs from a fresh
boot on each build and checks the stat file.

    python -m bullpen.pr181 --binary base=.../dolphin-emu-nogui-base --binary pr=.../dolphin-emu-nogui-pr181
"""

from __future__ import annotations

import argparse
import json
import sys
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from . import hud, msb, play, statfile
from .client import BullpenError

WALKS = ("Walk (BB)", "Walk (HBP)")


# ---- Checks over a stat file. Each returns a list of failures (empty = pass). ----

def _runners(e: dict):
    for key in statfile.RUNNER_KEYS:
        if e.get(key):
            yield key, e[key]


def _is_out(r: dict) -> bool:
    return r.get("Out Type") not in (None, "None")


def check_no_runner_left_at_home(stat: dict) -> list[str]:
    """Fix 1: a runner other than the batter, not out, never ends a play on base 0."""
    bad = []
    for e in stat["Events"]:
        for key, r in _runners(e):
            if key != "Runner Batter" and not _is_out(r) and r["Runner Result Base"] == 0:
                bad.append(f"event {e['Event Num']}: {key} {statfile.runner_line(e, key)}")
    return bad


def check_home_means_a_run(stat: dict) -> list[str]:
    """Fix 1: a play's runners at Result Base 4 are the runs it scored.

    Rio Web counts a play's runs that way, so a runner who touched home on a play whose run
    didn't count (a forced third out, strike three, a caught fly) must not be logged at 4.
    """
    bad = []
    events = stat["Events"]
    for i, e in enumerate(events):
        side = "Home Score" if e["Half Inning"] else "Away Score"
        after = events[i + 1][side] if i + 1 < len(events) else stat[side]
        runs = after - e[side]
        home = [key for key, r in _runners(e) if r["Runner Result Base"] == 4]
        if len(home) != runs:
            bad.append(f"event {e['Event Num']} ({e['Result of AB']}): {len(home)} runner(s) at "
                       f"base 4 ({', '.join(home) or 'none'}) but {runs} run(s) scored")
    return bad


def _foul(e: dict) -> bool:
    c = (e.get("Pitch") or {}).get("Contact") or {}
    return c.get("Contact Result - Primary") == "Foul"


def check_fouls_reset_runners(stat: dict) -> list[str]:
    """Fix 2: after a foul every runner who isn't out is back where they started."""
    bad = []
    for e in stat["Events"]:
        if not _foul(e):
            continue
        for key, r in _runners(e):
            if not _is_out(r) and r["Runner Result Base"] != r["Runner Initial Base"]:
                bad.append(f"event {e['Event Num']} (foul): {key} {statfile.runner_line(e, key)}")
    return bad


def check_walks_force_runners(stat: dict) -> list[str]:
    """Fix 3: on a walk or HBP the batter reaches first and forced runners move up."""
    bad = []
    for e in stat["Events"]:
        if e["Result of AB"] not in WALKS:
            continue
        b = e["Runner Batter"]
        if b["Runner Result Base"] != 1:
            bad.append(f"event {e['Event Num']} ({e['Result of AB']}): batter {statfile.runner_line(e, 'Runner Batter')}")
        forced = True
        for key in ("Runner 1B", "Runner 2B", "Runner 3B"):
            r = e.get(key)
            if not r or _is_out(r):
                forced = False
            if forced and r["Runner Result Base"] < r["Runner Initial Base"] + 1:
                bad.append(f"event {e['Event Num']} ({e['Result of AB']}): forced {key} {statfile.runner_line(e, key)}")
            if not forced:
                break
    return bad


def check_outs_during_play(stat: dict) -> list[str]:
    """Fix 4: Num Outs During Play counts every runner marked out."""
    bad = []
    for e in stat["Events"]:
        marked = sum(1 for _, r in _runners(e) if _is_out(r))
        if e["Num Outs During Play"] < marked:
            bad.append(f"event {e['Event Num']}: {marked} runner(s) out but Num Outs During Play "
                       f"{e['Num Outs During Play']}")
    return bad


def _team_sum(stat: dict, side: str, group: str, stat_name: str) -> int:
    return sum(v[group][stat_name] for k, v in stat["Character Game Stats"].items() if k.startswith(side))


def check_box_score(stat: dict) -> list[str]:
    """Fix 5: the box score counts every strikeout and walk in the events, the final play too.

    A HUD-loaded game's box score starts from zero, so it should match this game's events.
    """
    bad = []
    for half, bat, field in ((0, "Away", "Home"), (1, "Home", "Away")):
        events = [e for e in stat["Events"] if e["Half Inning"] == half]
        ks = sum(1 for e in events if e["Result of AB"] == "Strikeout")
        walks = sum(1 for e in events if e["Result of AB"] == "Walk (BB)")
        pairs = [
            (f"{field} pitchers' Strikeouts", _team_sum(stat, field, "Defensive Stats", "Strikeouts"), ks),
            (f"{bat} batters' Strikeouts", _team_sum(stat, bat, "Offensive Stats", "Strikeouts"), ks),
            (f"{field} pitchers' Batters Walked", _team_sum(stat, field, "Defensive Stats", "Batters Walked"), walks),
            (f"{bat} batters' Walks (4 Balls)", _team_sum(stat, bat, "Offensive Stats", "Walks (4 Balls)"), walks),
        ]
        for name, got, want in pairs:
            if got != want:
                bad.append(f"{name} {got}, but the events have {want}")
    return bad


CHECKS: dict[str, Callable[[dict], list[str]]] = {
    "1 runner not left at home": check_no_runner_left_at_home,
    "1 base 4 means a run": check_home_means_a_run,
    "2 fouls reset runners": check_fouls_reset_runners,
    "3 walks force runners": check_walks_force_runners,
    "4 outs during play": check_outs_during_play,
    "5 box score has final play": check_box_score,
}


# ---- Scenarios ----

@dataclass
class Scenario:
    name: str
    about: str
    hud_args: dict
    # Finds the plan (list of steps) that makes the play, using throwaway emulators
    find_plan: Callable[["Scenario", str, Path, Path], list[dict]]
    # Which event (by predicate) is the play under test, to show in the report
    is_play: Callable[[dict], bool] = lambda e: True
    checks: list[str] = field(default_factory=lambda: list(CHECKS))
    # Extra test on the HUD, for what make_hud can't ask for directly
    accept: Callable[[dict], bool] | None = None
    # Options for the recorded games, e.g. no_replays=True
    pen_args: dict = field(default_factory=dict)
    # Show only the last event is_play matches (the play that ended the game)
    last_only: bool = False
    # Write the HUD straight away (hud.boot_hud) instead of playing a game up to it
    # (hud.make_hud): for a play that only needs the situation, not a history behind it
    boot: bool = False


def _make_hud(sc: "Scenario", out_dir: Path, seed: int = 1) -> Path:
    """The scenario's HUD. Searches pass a seed for another HUD: for make_hud, the first
    simulation seed to try; for boot_hud, which random teams to field."""
    if sc.boot:
        return hud.boot_hud(out_dir, **_hud_args(sc), seed=None if seed == 1 else seed)
    return hud.make_hud(out_dir, accept=sc.accept, seeds=range(seed, 400), **_hud_args(sc))


def _next_seed(sc: "Scenario", path: Path, seed: int) -> int:
    return seed + 1 if sc.boot else int((Path(path).parent / "seed.txt").read_text()) + 1


def _hud_args(sc: "Scenario") -> dict:
    """The scenario's HUD; unless it says otherwise, the CPU home team leads by 4, so the game
    ends when the top of the last inning does."""
    return {"lead": 4, **sc.hud_args}


def _swing_candidates(steal: bool = False) -> list[dict]:
    # The CPU pitches down the middle ("middle"), so contact comes 35-44 frames after the release
    # for any pitcher; fouls come from the window's edges
    out = []
    for stick in (None, [128, 255], [128, 0], [0, 128], [255, 128]):
        for delay in range(30, 50):
            step = {"do": "swing", "delay": delay, "middle": True}
            if stick:
                step["stick"] = stick
            if steal:
                step["steal"] = True
            out.append(step)
    return out


def _plan_foul(sc, hud_path, log_dir, binary):
    def want(o):
        # a foul the batter or a runner ran on, which is when the tracker used to log them moved
        moved = any(max(v) > 0 and k == "Runner0CurrentBase" or len(set(v)) > 1
                    for k, v in o["bases_seen"].items())
        return o["foul"] and moved
    # Runners stealing on the pitch are past their base when the foul is called. Some batters
    # put every swing in play, so try other HUDs too
    try:
        return _search_huds(sc, log_dir, binary, _swing_candidates(steal=True) + _swing_candidates(),
                            want, tries=6, max_takes=0)
    except BullpenError as err:
        raise BullpenError(f"no foul with a runner off their base: {err}") from err


def _plan_takes(sc, hud_path, log_dir, binary):
    return []  # finish_game takes every pitch


def _plan_walk(sc, hud_path, log_dir, binary):
    """Take every pitch; try HUDs (other pitchers, other seeds) until the at bat ends in a walk."""
    from .client import Bullpen
    seed = 1
    for _ in range(25):
        path = _make_hud(sc, Path(log_dir) / "hud", seed)
        seed = _next_seed(sc, path, seed)
        pen = Bullpen(hud=str(path), log_dir=log_dir)
        pen.binary = Path(binary)
        with pen:
            play.play_plan(pen, [])
            results = []
            takes = 0
            for _ in range(6):
                o = play.play_step(pen, {"do": "take"})
                takes += 1
                results += o["at_bat_results"]
                if results or o["game_over"]:
                    break
        if "WALK" in results:
            # The takes go in the plan: the recording finishes the game with the CPU throwing
            # down the middle, which would strike the batter out instead
            return str(path), [{"do": "take"}] * takes
    raise BullpenError("no HUD gave a walk")


# Down the middle, so the pitch is a strike and the CPU pitcher doesn't throw over
_STEALS = [{"do": "steal", "when": "pre", "middle": True}, {"do": "steal", "middle": True}] + [
    {"do": "steal", "when": "release", "delay": d, "middle": True} for d in (0, 8, 16, 24)]


def _search_huds(sc, log_dir, binary, candidates, want, tries=10, max_takes=2):
    """Try candidates on the first pitches of HUDs from successive seeds (other pitchers, runners
    and fielders) until one gives the play. Returns (hud path, plan)."""
    seed = 1
    for _ in range(tries):
        path = _make_hud(sc, Path(log_dir) / "hud", seed)
        seed = _next_seed(sc, path, seed)
        for takes in range(max_takes + 1):
            try:
                step, _ = play.find_step(str(path), [{"do": "take"}] * takes, candidates, want, log_dir, binary)
                return str(path), [{"do": "take"}] * takes + [step]
            except BullpenError:
                pass
    raise BullpenError(f"no HUD gave the play in {tries} tries")


def _plan_caught_stealing(sc, hud_path, log_dir, binary):
    """Steal at different moments, on other HUDs (runner speed, catcher's arm) until one is out."""
    want = lambda o: any(v and max(v) > 0 for k, v in o["runner_outs"].items() if k != "Runner0OutType")
    return _search_huds(sc, log_dir, binary, _STEALS, want, tries=12, max_takes=1)


def _plan_pickoff(sc, hud_path, log_dir, binary):
    """The CPU pitcher throws over to first while the runner breaks (see play_step's "pickoff")."""
    return [{"do": "pickoff"}]


def _plan_runner_reaches_home(sc, hud_path, log_dir, binary):
    """The runner on third steals home and touches the plate, but strike three ends the inning first
    (or the pitch is the third out some other way), so the run doesn't count."""
    def want(o):
        third = o["bases_seen"].get("Runner3CurrentBase", [])
        out = o["runner_outs"].get("Runner3OutType", [])
        return 0 in third and o["runs"] == 0 and not any(out) and o["after"] != o["before"] and \
            "STRIKEOUT" in o["at_bat_results"]
    return _search_huds(sc, log_dir, binary, _STEALS, want, tries=12, max_takes=2)


def _plan_walk_off(sc, hud_path, log_dir, binary):
    """From a tied top of the last inning: the human takes strike three, then pitches the bottom
    half (and any extra innings) until the game ends. Try HUDs (other rosters) until the CPU home
    team wins it in a bottom half."""
    from .client import Bullpen
    seed = 1
    for _ in range(10):
        path = _make_hud(sc, Path(log_dir) / "hud", seed)
        seed = _next_seed(sc, path, seed)
        pen = Bullpen(hud=str(path), log_dir=log_dir, **sc.pen_args)
        pen.binary = Path(binary)
        with pen:
            play.play_plan(pen, [])
            for _ in range(300):
                if play.play_step(pen, {"do": "take", "middle": True})["game_over"]:
                    break
            end = msb.read_state(pen)
            if end.half == "bottom" and end.home_score > end.away_score:
                return str(path), []
    raise BullpenError("no HUD gave a walk-off")


def _plan_caught_fly(sc, hud_path, log_dir, binary):
    """A fly caught for the third out after the runner on third has touched home (the game puts
    them on base 0), so the run doesn't count. Runners going on the pitch get there first."""
    def want(o):
        third = o["bases_seen"].get("Runner3CurrentBase", [])
        return o["caught"] and not o["foul"] and o["runs"] == 0 and 0 in third
    candidates = [c for c in _swing_candidates(steal=True) if "stick" not in c and c["delay"] % 2 == 0]
    return _search_huds(sc, log_dir, binary, candidates, want, tries=15)


# Both teams human, both driven by Bullpen: the play is set up, not searched for
TWO_HUMANS = dict(away_player="Bullpen", home_player="Bullpen2")
# The three fastest runners on base, one of the slowest at the plate (batting slot 3)
FAST_ON_BASE_SLOW_AT_BAT = ["Toadette", "Baby Luigi", "Toad(B)", "Petey", "Mario", "Peach", "Daisy",
                            "Luigi", "Koopa(G)"]


def _plan_forced_third_out(sc, hud_path, log_dir, binary):
    """Petey bunts with the bases loaded and 2 outs. The fielder holds the ball, walking toward
    short so Petey doesn't run into him (that's a tag), until Toadette touches home, then throws
    to first: a force out for the third out, after the runner from third touched home."""
    return [{"do": "at_bat", "pitch": "curve", "bunt": {}, "wait": 200,
             "field": {"throw_to": "FIRST", "hold": "runner 3 home", "hold_stick": [-1, 1]}}]


def _last_play(e: dict) -> bool:
    """An at bat that ended in a bottom half; with last_only, the walk-off."""
    return e.get("Result of AB") not in ("None", None) and e.get("Half Inning") == 1


SCENARIOS = [
    Scenario("foul_runners_on", "a foul with the bases loaded and 2 outs (fix 2)",
             dict(innings_selected=3, inning=3, half="top", outs=2, balls=0, strikes=0, runners="loaded"),
             _plan_foul, is_play=_foul),
    Scenario("bases_loaded_walk", "a walk with the bases loaded (fix 3)",
             dict(innings_selected=3, inning=3, half="top", outs=2, balls=3, strikes=0, runners="loaded"),
             _plan_walk, is_play=lambda e: e["Result of AB"] in WALKS),
    Scenario("caught_stealing_third_out", "a runner caught stealing for the third out, ending the game (fix 4)",
             dict(innings_selected=3, inning=3, half="top", outs=2, balls=0, strikes=0, runners="1"),
             _plan_caught_stealing,
             is_play=lambda e: any(_is_out(r) for k, r in _runners(e) if k != "Runner Batter")),
    Scenario("caught_stealing_not_third_out", "a runner caught stealing for the second out; the at bat goes on (fix 4)",
             dict(innings_selected=3, inning=3, half="top", outs=1, balls=0, strikes=0, runners="1"),
             _plan_caught_stealing,
             is_play=lambda e: any(_is_out(r) for k, r in _runners(e) if k != "Runner Batter")),
    Scenario("pickoff_out", "a runner picked off first for the second out; the at bat goes on (fix 4)",
             dict(innings_selected=3, inning=3, half="top", outs=1, balls=0, strikes=0, runners="1"),
             _plan_pickoff,
             is_play=lambda e: any(_is_out(r) for k, r in _runners(e) if k != "Runner Batter")),
    Scenario("game_ends_on_strikeout_no_replays", "the game ending on a strikeout, with replays off (fix 5)",
             dict(innings_selected=3, inning=3, half="top", outs=2, balls=0, strikes=2, runners="none"),
             _plan_takes, is_play=lambda e: e["Result of AB"] == "Strikeout", pen_args=dict(no_replays=True)),
    Scenario("walk_off", "the CPU home team winning in the bottom of the last inning (fix 5)",
             dict(innings_selected=3, inning=3, half="top", outs=2, balls=0, strikes=2, runners="none", lead=0),
             _plan_walk_off, is_play=_last_play, last_only=True),
    Scenario("walk_off_no_replays", "the same walk-off with replays off (fix 5)",
             dict(innings_selected=3, inning=3, half="top", outs=2, balls=0, strikes=2, runners="none", lead=0),
             _plan_walk_off, is_play=_last_play, last_only=True,
             pen_args=dict(no_replays=True)),
    Scenario("caught_stealing_mid_game_third_out",
             "a runner caught stealing for the third out before the last inning; the same batter leads off next (fix 4)",
             dict(innings_selected=3, inning=2, half="top", outs=2, balls=0, strikes=0, runners="1"),
             _plan_caught_stealing,
             is_play=lambda e: any(_is_out(r) for k, r in _runners(e) if k != "Runner Batter")),
    Scenario("runner_reaches_home_on_third_out", "the runner on third touches home, but strike three ends the game first (fix 1)",
             dict(innings_selected=3, inning=3, half="top", outs=2, balls=0, strikes=2, runners="3"),
             _plan_runner_reaches_home, is_play=lambda e: e["Result of AB"] == "Strikeout"),
    Scenario("fly_caught_runner_on_third", "a fly caught for the third out with a runner on third (fix 1)",
             dict(innings_selected=3, inning=3, half="top", outs=2, balls=0, strikes=0, runners="3"),
             _plan_caught_fly, is_play=lambda e: e["Result of AB"] in ("Caught", "Caught line-drive")),
    Scenario("forced_third_out_bases_loaded",
             "the runner from third touches home, then a force out at first ends the inning: no run (fix 1)",
             dict(innings_selected=3, inning=3, half="top", outs=2, runners="loaded",
                  roster_away=FAST_ON_BASE_SLOW_AT_BAT, captains=(4, 0), **TWO_HUMANS),
             _plan_forced_third_out, boot=True,
             is_play=lambda e: "Runner 3B" in e and any(_is_out(r) for _, r in _runners(e))),
    Scenario("game_ends_on_strikeout", "the game ending on a strikeout (fix 5)",
             dict(innings_selected=3, inning=3, half="top", outs=2, balls=0, strikes=2, runners="none"),
             _plan_takes, is_play=lambda e: e["Result of AB"] == "Strikeout"),
]


def run(binaries: dict[str, Path], out_dir: Path, only: list[str] | None = None) -> dict:
    out_dir.mkdir(parents=True, exist_ok=True)
    search_binary = next(iter(binaries.values()))
    report_path = out_dir / "report.json"
    # Keep earlier scenarios' results, so scenarios can be run a few at a time
    report = json.loads(report_path.read_text()) if report_path.exists() else {}
    for sc in SCENARIOS:
        if only and sc.name not in only:
            continue
        print(f"\n=== {sc.name}: {sc.about}", flush=True)
        sc_dir = out_dir / sc.name
        try:
            hud_path = str(_make_hud(sc, sc_dir / "hud"))
            plan = sc.find_plan(sc, hud_path, sc_dir, search_binary)
        except BullpenError as e:
            first = str(e).splitlines()[0]
            print(f"could not set up the play: {first}", flush=True)
            report[sc.name] = {"about": sc.about, "error": first}
            report_path.write_text(json.dumps(report, indent=2))
            continue
        if isinstance(plan, tuple):
            hud_path, plan = plan
        print(f"plan: {plan}", flush=True)
        entry = {"about": sc.about, "plan": plan, "builds": {}}
        def rec(item):
            label, binary = item
            try:
                return label, play.record(hud_path, plan, log_dir=sc_dir / f"log-{label}",
                                          keep_user_dir=sc_dir / f"user-{label}", binary=binary,
                                          **sc.pen_args)
            except BullpenError as e:
                return label, e
        # Each build in its own emulator, at the same time
        with ThreadPoolExecutor(len(binaries)) as pool:
            recorded = list(pool.map(rec, binaries.items()))
        for label, result in recorded:
            if isinstance(result, BullpenError):
                first = str(result).splitlines()[0]
                print(f"--- {label}: could not record the game: {first}", flush=True)
                entry["builds"][label] = {"error": first}
                continue
            outcomes, stat, path = result
            (sc_dir / f"{label}.decoded.json").write_text(json.dumps(stat, indent=2))
            results = {name: CHECKS[name](stat) for name in sc.checks}
            plays = [statfile.describe_event(e) for e in stat["Events"] if sc.is_play(e)]
            if sc.last_only:
                plays = plays[-1:]
            # A check passes trivially on a game without the play, so that's a failure too
            results["6 the play happened"] = [] if plays else ["no event in the stat file is the scenario's play"]
            entry["builds"][label] = {"stat_file": str(path), "plays": plays, "failures": results}
            print(f"--- {label}: {path.name}")
            print(statfile.summarize(stat))
            for name, failures in results.items():
                print(f"  [{'FAIL' if failures else 'pass'}] {name}" + "".join(f"\n      {f}" for f in failures))
        report[sc.name] = entry
        report_path.write_text(json.dumps(report, indent=2))
    return report


def recheck(out_dir: Path) -> dict:
    """Run the checks again on the stat files a run saved, without playing anything."""
    report = {}
    for sc in SCENARIOS:
        builds = {}
        for f in sorted((out_dir / sc.name).glob("*.decoded.json")):
            stat = json.loads(f.read_text())
            label = f.name.removesuffix(".decoded.json")
            results = {name: CHECKS[name](stat) for name in sc.checks}
            plays = [statfile.describe_event(e) for e in stat["Events"] if sc.is_play(e)]
            if sc.last_only:
                plays = plays[-1:]
            results["6 the play happened"] = [] if plays else ["no event in the stat file is the scenario's play"]
            builds[label] = {"plays": plays, "failures": results}
            print(f"{sc.name} / {label}: " + ", ".join(
                f"{name.split()[0]} {'FAIL' if r else 'pass'}" for name, r in results.items()))
        if builds:
            report[sc.name] = {"about": sc.about, "builds": builds}
    return report


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--recheck", action="store_true",
                    help="only run the checks again on the stat files saved in --out")
    ap.add_argument("--binary", action="append",
                    help="label=path to a dolphin-emu-nogui build; give one per build to compare")
    ap.add_argument("--out", type=Path, default=Path("bullpen-pr181"))
    ap.add_argument("--only", action="append", help="run just this scenario (repeatable)")
    a = ap.parse_args(argv)
    if a.recheck:
        report = recheck(a.out)
        (a.out / "report.json").write_text(json.dumps(report, indent=2))
        return 0
    if not a.binary:
        ap.error("give at least one --binary")
    binaries = {}
    for b in a.binary:
        label, _, path = b.partition("=")
        binaries[label] = Path(path)
    run(binaries, a.out, a.only)
    return 0


if __name__ == "__main__":
    sys.exit(main())
