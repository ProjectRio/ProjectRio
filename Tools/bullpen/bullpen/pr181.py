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
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from . import hud, play, statfile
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


def _swing_candidates(steal: bool = False) -> list[dict]:
    # The contact window depends on the pitcher and pitch (about 20-26 frames after release for a
    # fast pitch, 39-46 for a slow one), so cover both; fouls come from its edges
    out = []
    for stick in (None, [128, 255], [128, 0], [0, 128], [255, 128]):
        for delay in range(8, 62):
            step = {"do": "swing", "delay": delay}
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
    # Runners stealing on the pitch are past their base when the foul is called
    for candidates in (_swing_candidates(steal=True), _swing_candidates()):
        try:
            step, _ = play.find_step(hud_path, [], candidates, want, log_dir, binary)
            return [step]
        except BullpenError:
            pass
    raise BullpenError("no foul with a runner off their base")


def _plan_takes(sc, hud_path, log_dir, binary):
    return []  # finish_game takes every pitch


def _plan_walk(sc, hud_path, log_dir, binary):
    """Take every pitch; try HUDs (other pitchers, other seeds) until the at bat ends in a walk."""
    from .client import Bullpen
    seed = 1
    for _ in range(25):
        path = hud.make_hud(Path(log_dir) / "hud", accept=hud.home_leads_by(4), seeds=range(seed, 400),
                            **sc.hud_args)
        seed = int((Path(path).parent / "seed.txt").read_text()) + 1
        pen = Bullpen(hud=str(path), log_dir=log_dir)
        pen.binary = Path(binary)
        with pen:
            play.play_plan(pen, [])
            results = []
            for _ in range(6):
                o = play.play_step(pen, {"do": "take"})
                results += o["at_bat_results"]
                if results or o["game_over"]:
                    break
        if "WALK" in results:
            return str(path), []
    raise BullpenError("no HUD gave a walk")


_STEALS = [{"do": "steal", "when": "pre"}, {"do": "steal"}] + [
    {"do": "steal", "when": "release", "delay": d} for d in (0, 8, 16, 24)]


def _search_huds(sc, log_dir, binary, candidates, want, tries=10, max_takes=2):
    """Try candidates on the first pitches of HUDs from successive seeds (other pitchers, runners
    and fielders) until one gives the play. Returns (hud path, plan)."""
    seed = 1
    for _ in range(tries):
        path = hud.make_hud(Path(log_dir) / "hud", accept=hud.home_leads_by(4), seeds=range(seed, 400),
                            **sc.hud_args)
        seed = int((Path(path).parent / "seed.txt").read_text()) + 1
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


def _plan_caught_fly(sc, hud_path, log_dir, binary):
    """A fly caught for the third out after the runner on third has touched home (the game puts
    them on base 0), so the run doesn't count. Runners going on the pitch get there first."""
    def want(o):
        third = o["bases_seen"].get("Runner3CurrentBase", [])
        return o["caught"] and not o["foul"] and o["runs"] == 0 and 0 in third
    candidates = [c for c in _swing_candidates(steal=True) if "stick" not in c and c["delay"] % 2 == 0]
    return _search_huds(sc, log_dir, binary, candidates, want, tries=15)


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
    Scenario("fly_caught_runner_on_third", "a fly caught for the third out with a runner on third (fix 1)",
             dict(innings_selected=3, inning=3, half="top", outs=2, balls=0, strikes=0, runners="3"),
             _plan_caught_fly, is_play=lambda e: e["Result of AB"] in ("Caught", "Caught line-drive")),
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
            hud_path = str(hud.make_hud(sc_dir / "hud", accept=hud.home_leads_by(4), **sc.hud_args))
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
        for label, binary in binaries.items():
            user_dir = sc_dir / f"user-{label}"
            outcomes, stat, path = play.record(hud_path, plan, log_dir=sc_dir, keep_user_dir=user_dir,
                                               binary=binary)
            (sc_dir / f"{label}.decoded.json").write_text(json.dumps(stat, indent=2))
            results = {name: CHECKS[name](stat) for name in sc.checks}
            plays = [statfile.describe_event(e) for e in stat["Events"] if sc.is_play(e)]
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
            builds[label] = {"plays": [statfile.describe_event(e) for e in stat["Events"] if sc.is_play(e)],
                             "failures": results}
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
