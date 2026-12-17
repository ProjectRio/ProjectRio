"""Check a Fast Reset (HUD) boot against its HUD: who is where, and who controls them.

Each case boots a HUD with 2 outs and 2 strikes and plays through the boot half into the next.
At every pitch it checks, against the HUD:

- who pitches (the CPU with no input, or controller 1 or 2 on A) and whether the CPU bats
- the batter (the HUD's current batter at the first pitch, then someone from the batting team)
- the pitcher, and the character at each fielding position, in two places: the game logic
  (g_Fielders) and the models the match load put on the field. The load picks the models
  separately from the logic, so one can be right while the other is wrong.
- the scoreboard logos

    python -m bullpen.boot_check --binary build-bullpen/Binaries/dolphin-emu-nogui --out bullpen-boot

Cases are <half>-<human>: half is top or bottom, human is away or home (against the CPU) or two
(two humans). All six run by default; --case picks some.
"""

from __future__ import annotations

import argparse
import json
import sys
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path

from . import hud, msb
from .client import Bullpen, BullpenError
from .msb import A, cond

GL = msb.G_GAMELOGIC
LOGOS = (GL + 0x24, GL + 0x30)            # g_GameLogic.logo[0/1].ID, away/home row
BATTER_AI_IND = GL + 0x146                # u8[2] by side
BATTER_CHAR = msb.G_BATTER + 0x62         # g_Batter.charID, s16
PITCHER_CHAR = msb.G_PITCHER + 0x11A      # g_Pitcher.charID, s16
G_FIELDERS = msb.REL_BSS + 0x2E288        # InMemFielder[9], by fielding position
FIELDER_SIZE = 0x268
FIELDER_CHAR = 0x17A                      # InMemFielder.CharID, s16
# hugeAnimStruct (0x8036E548) + 0x2C50: the 9 fielders' model objects, by fielding position,
# filled by practice_loadAllGraphics. A model's character is the s8 at +0x252.
FIELD_MODEL_SLOTS = 0x8036E548 + 0x2C50
MODEL_CHAR = 0x252

POSITIONS = ("P", "C", "1B", "2B", "3B", "SS", "LF", "CF", "RF")
SIDES = ("away", "home")
CASES = [f"{half}-{human}" for half in ("top", "bottom") for human in ("away", "home", "two")]
PLAYERS = {"away": ("Bullpen", "CPU"), "home": ("CPU", "Bullpen"), "two": ("Bullpen", "Bullpen2")}


@dataclass
class Team:
    side: str
    controller: str                 # "CPU", "C1" or "C2"
    by_position: list[int]          # charID at each fielding position
    batting_order: list[int]        # charID by roster slot
    current_batter: int             # charID
    logo: int


def teams_from_hud(hud_json: dict) -> dict[str, Team]:
    teams = {}
    for side in SIDES:
        S = side.capitalize()
        roster = [hud_json[f"{S} Roster {i}"] for i in range(9)]
        by_position = [None] * 9
        for r in roster:
            by_position[r["Fielding Position"]] = r["CharID"]
        port = hud_json[f"{S} Port"]
        teams[side] = Team(
            side=side, controller="CPU" if port >= 4 else f"C{port + 1}",
            by_position=by_position,
            batting_order=[r["CharID"] for r in roster],
            current_batter=roster[hud_json[f"{S} Batter Roster Loc"]]["CharID"],
            logo=hud_json[f"{S} Logo"])
    return teams


def who_pitches(pen: Bullpen) -> str:
    """CPU (pitches with no input), C1 or C2 (pitches on A), or none."""
    if pen.run(until=[cond(A.PitchThrown, 1)], frames=600).get("matched"):
        return "CPU"
    for port in (0, 1):
        for _ in range(15):
            pen.press(port, ["A"], frames=3)
            if pen.run(until=[cond(A.PitchThrown, 1)], frames=30).get("matched"):
                return f"C{port + 1}"
    return "none"


def read_field(pen: Bullpen) -> dict:
    r = pen.read
    models = []
    for pos in range(9):
        obj = r(FIELD_MODEL_SLOTS + 4 * pos, 4)
        models.append(r(obj + MODEL_CHAR, type="s8") if obj else None)
    return dict(
        inning=r(A.Inning), half=r(A.HalfInning),
        batter=r(BATTER_CHAR, 2, type="s16"), pitcher=r(PITCHER_CHAR, 2, type="s16"),
        fielders=[r(G_FIELDERS + pos * FIELDER_SIZE + FIELDER_CHAR, 2, type="s16")
                  for pos in range(9)],
        models=models,
        cpu_pitches=r(A.PitcherAIInd_Current), cpu_bats=r(A.BatterAIInd_Current),
        logos=[r(LOGOS[0], 4), r(LOGOS[1], 4)])


def check_pitch(s: dict, teams: dict[str, Team], first: bool) -> list[str]:
    """Everything at one pitch-ready that the HUD says, except who pitches (checked after)."""
    batting = teams[SIDES[s["half"]]]
    fielding = teams[SIDES[s["half"] ^ 1]]
    bad = []
    if first and s["batter"] != batting.current_batter:
        bad.append(f"batter is char {s['batter']}, the HUD's {batting.side} batter is "
                   f"{batting.current_batter}")
    elif s["batter"] not in batting.batting_order:
        bad.append(f"batter char {s['batter']} isn't on the batting ({batting.side}) team")
    if s["pitcher"] != fielding.by_position[0]:
        bad.append(f"pitcher is char {s['pitcher']}, the {fielding.side} pitcher is "
                   f"{fielding.by_position[0]}")
    for what in ("fielders", "models"):
        wrong = [f"{POSITIONS[p]} {got} (want {want})"
                 for p, (got, want) in enumerate(zip(s[what], fielding.by_position)) if got != want]
        if wrong:
            label = "game logic's fielders" if what == "fielders" else "fielders' models"
            bad.append(f"{label} aren't the {fielding.side} team's: " + ", ".join(wrong))
    if s["cpu_bats"] != (batting.controller == "CPU"):
        bad.append(f"the CPU {'bats' if s['cpu_bats'] else 'does not bat'} for the "
                   f"{batting.side} team ({batting.controller})")
    if s["logos"] != [teams["away"].logo, teams["home"].logo]:
        bad.append(f"logos {s['logos']}, HUD away/home {teams['away'].logo}/{teams['home'].logo}")
    return bad


@dataclass
class CaseResult:
    case: str
    pitches: list[dict] = field(default_factory=list)
    failures: list[str] = field(default_factory=list)
    error: str | None = None

    @property
    def ok(self) -> bool:
        return self.error is None and not self.failures


def run_case(case: str, out: Path, binary: Path | None = None, inning: int = 2) -> CaseResult:
    half, human = case.split("-")
    result = CaseResult(case)
    out.mkdir(parents=True, exist_ok=True)
    away, home = PLAYERS[human]
    hud_path = hud.boot_hud(out / "hud", innings_selected=5, inning=inning, half=half, outs=2,
                            strikes=2, away_player=away, home_player=home, lead=0)
    teams = teams_from_hud(json.loads(Path(hud_path).read_text()))
    kw = dict(hud=str(hud_path), log_dir=out)
    if binary:
        kw["binary"] = Path(binary)
    try:
        with Bullpen(**kw) as pen:
            msb.wait_for_game_start(pen)
            halves = []
            for pitch in range(40):
                if not msb.wait_for_pitch_ready(pen)["matched"]:
                    result.error = f"pitch {pitch}: the pitcher never got ready"
                    break
                s = read_field(pen)
                key = (s["inning"], s["half"])
                if key not in halves:
                    halves.append(key)
                if len(halves) > 2:
                    break
                bad = check_pitch(s, teams, first=pitch == 0)
                if s["cpu_pitches"] and not s["cpu_bats"]:
                    pen.write(A.AIPitchDownTheMiddle, 1)   # so a human's take is strike three
                s["who_pitches"] = who_pitches(pen)
                want = teams[SIDES[s["half"] ^ 1]].controller
                if s["who_pitches"] != want:
                    bad.append(f"{s['who_pitches']} pitched for the {SIDES[s['half'] ^ 1]} team "
                               f"({want})")
                s["pitch"] = pitch
                result.pitches.append(s)
                where = f"{'top' if s['half'] == 0 else 'bottom'} {s['inning']}, pitch {pitch}"
                result.failures += [f"{where}: {b}" for b in bad]
                if s["who_pitches"] == "none":
                    break
                msb.wait_for_pitch_over(pen)
            if result.error is None and len(halves) < 2:
                result.error = f"only saw {halves}; the boot half never ended"
    except BullpenError as err:
        result.error = str(err)
    (out / "boot_check.json").write_text(json.dumps(
        dict(case=case, failures=result.failures, error=result.error, pitches=result.pitches),
        indent=1))
    return result


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--binary", type=Path, help="the emulator (default: BULLPEN_BINARY)")
    ap.add_argument("--case", action="append", choices=CASES, help="run just this case (repeatable)")
    ap.add_argument("--out", type=Path, default=Path("bullpen-boot"))
    ap.add_argument("--workers", type=int, default=3)
    args = ap.parse_args(argv)

    cases = args.case or CASES
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        results = list(pool.map(lambda c: run_case(c, args.out / c, args.binary), cases))
    for r in results:
        status = "PASS" if r.ok else "FAIL"
        print(f"{status}  {r.case}  ({len(r.pitches)} pitches)")
        if r.error:
            print(f"      error: {r.error}")
        for f in r.failures:
            print(f"      {f}")
    return 0 if all(r.ok for r in results) else 1


if __name__ == "__main__":
    sys.exit(main())
