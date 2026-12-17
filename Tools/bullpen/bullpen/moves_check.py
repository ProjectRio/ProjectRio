"""Checks pitches, swings, bunts, quits and game modes against what the client's stat tracker records.

Each case boots a fresh emulator, plays the move, and reads the stat file: games are collected by
quitting through the pause menu, so a case takes seconds. Covers Rio 2.3.0 checklist items s10
(bunt), s11 (charged captain star), s13 (Quitter Team) and s17 (no stat files outside games), and
checks that each of Bullpen's moves is the move the game recorded.

    python -m bullpen.moves_check --out bullpen-moves
    python -m bullpen.moves_check --binary build-bullpen/Binaries/dolphin-emu-nogui --case quit

Cases: pitches, swings, quit, modes (all by default).
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import batting, hud, menus, msb
from .client import Bullpen

TWO_HUMANS = dict(away_player="Bullpen", home_player="Bullpen2")


class Checks:
    def __init__(self) -> None:
        self.rows: list[tuple[str, bool, str]] = []

    def check(self, name: str, ok: bool, detail: str) -> None:
        self.rows.append((name, ok, detail))
        print(f"{'PASS' if ok else 'FAIL'}  {name}: {detail}", flush=True)


def _quit_stat(files: list[Path]) -> dict:
    quit_files = [p for p in files if p.name.startswith("quit.decode")]
    if not quit_files:
        raise RuntimeError(f"no quit.decode file among {[p.name for p in files]}")
    return json.loads(quit_files[0].read_text())


def _pitch_fields(event: dict) -> dict:
    p = event.get("Pitch") or {}
    return {k: p.get(k) for k in ("Pitch Type", "Charge Type", "Star Pitch", "Type of Swing")}


def case_pitches(c: Checks, out: Path, binary: Path | None) -> None:
    """Every pitch kind from a human pitcher, then a bunt, in one game; checked in the stat file."""
    path = hud.make_hud(out / "pitches", innings_selected=3, inning=1, half="top", outs=0, lead=0,
                        star_skills=True, away_stars=0, home_stars=5, pitcher="Mario",
                        home_captain="Mario", **TWO_HUMANS)
    want = {
        "curve": ("Curve", "N/A", 0), "change-up": ("ChangeUp", "N/A", 0),
        "slider": ("Charge", "Slider", 0), "perfect": ("Charge", "Perfect", 0),
        "over-charged": ("Charge", "Slider", 0), "charged star": ("Charge", "Charged Captain Star", 1),
    }
    thrown = []
    with Bullpen(hud=str(path), **({"binary": binary} if binary else {})) as pen:
        msb.wait_for_game_start(pen)
        for kind in want:
            msb.wait_for_pitch_ready(pen)
            batting.pitch(pen, 1, kind)
            thrown.append(kind)
            msb.wait_for_pitch_over(pen)
        msb.wait_for_pitch_ready(pen)
        batting.pitch(pen, 1, "curve")
        b = batting.bunt(pen, port=0)
        msb.wait_for_pitch_over(pen)
        msb.wait_for_pitch_ready(pen)
        stat = _quit_stat(menus.quit_to_main_menu(pen, 0))
    events = stat["Events"]
    for kind, event in zip(thrown, events):
        got = _pitch_fields(event)
        triple = (got["Pitch Type"], got["Charge Type"], got["Star Pitch"])
        c.check(f"pitch {kind}", triple == want[kind], f"stat file {triple}, want {want[kind]}")
    last = _pitch_fields(events[len(thrown)]) if len(events) > len(thrown) else {}
    c.check("bunt (s10)", b.contact and last.get("Type of Swing") == "Bunt",
            f"contact {b.contact}, stat file Type of Swing {last.get('Type of Swing')!r}")


def case_swings(c: Checks, out: Path, binary: Path | None) -> None:
    """Star swings and a pulled-back bunt against the CPU's batting-practice pitch."""
    def boot(name: str, batter: str) -> Path:
        return hud.make_hud(out / name, innings_selected=3, inning=1, half="top", outs=0, lead=0,
                            star_skills=True, away_stars=5, home_stars=0, batter=batter,
                            away_captain="Mario")
    kw = {"binary": binary} if binary else {}
    for name, batter, kind, frame in (("slap star", "Toad(R)", "slap", 6),
                                      ("charge star", "Mario", "charge", 5)):
        with Bullpen(hud=str(boot(name.replace(" ", "_"), batter)), **kw) as pen:
            msb.wait_for_game_start(pen)
            msb.wait_for_pitch_ready(pen)
            before = pen.read(batting.TEAM_STARS)
            s = batting.swing(pen, frame, kind=kind, star=True, middle=True, aim=100)
            msb.wait_for_pitch_over(pen)
            after = pen.read(batting.TEAM_STARS)
            c.check(f"{name} swing", s.contact and s.star and after < before,
                    f"contact {s.contact} on frame {s.contact_frame}, star {s.star}, "
                    f"stars {before}->{after}")
    with Bullpen(hud=str(boot("pull_back", "Toad(R)")), **kw) as pen:
        msb.wait_for_game_start(pen)
        msb.wait_for_pitch_ready(pen)
        b = batting.bunt(pen, middle=True, pull_back=True)
        msb.wait_for_pitch_over(pen)
        c.check("bunt pulled back", b.pulled_back and not b.contact,
                f"status {b.bunt_status}, contact {b.contact}, count "
                f"{pen.read(msb.A.Balls)}-{pen.read(msb.A.Strikes)}")


def case_quit(c: Checks, out: Path, binary: Path | None) -> None:
    """s13: quit from each side's controller while batting and while fielding."""
    kw = {"binary": binary} if binary else {}
    for half, port, side, role in (("top", 0, "Away", "batting"), ("top", 1, "Home", "fielding"),
                                   ("bottom", 1, "Home", "batting"), ("bottom", 0, "Away", "fielding")):
        path = hud.make_hud(out / f"quit_{half}_{port}", innings_selected=3, inning=2, half=half,
                            outs=1, lead=0, **TWO_HUMANS)
        with Bullpen(hud=str(path), **kw) as pen:
            msb.wait_for_game_start(pen)
            msb.wait_for_pitch_ready(pen)
            files = menus.quit_to_main_menu(pen, port)
        stat = _quit_stat(files)
        c.check(f"quit by {side.lower()} {role} (s13)", stat.get("Quitter Team") == side,
                f"Quitter Team {stat.get('Quitter Team')!r}, files "
                f"{sorted(p.name.split('_')[0] for p in files)}")


def case_modes(c: Checks, out: Path, binary: Path | None) -> None:
    """s17: Toy Field, a minigame and Practice write no stat files; an exhibition started from the
    menus plays and quits like any game."""
    kw = {"binary": binary} if binary else {}
    for mode in menus.ENTERABLE:
        with Bullpen(**kw) as pen:
            menus.wait_for_main_menu(pen)
            menus.enter_mode(pen, mode)
            for _ in range(60):          # play on: A every 20 frames for a while
                pen.press(0, ["A"], frames=3)
                pen.run(frames=20)
            files = list(pen.stat_files_dir.glob("*.json")) if pen.stat_files_dir.exists() else []
            c.check(f"{mode}: no stat files (s17)", not files, f"{len(files)} stat files")
    with Bullpen(**kw) as pen:
        menus.wait_for_main_menu(pen)
        menus.start_exhibition(pen)
        files = menus.quit_to_main_menu(pen, 0)
        names = sorted(p.name.split("_")[0] for p in files)
        menus.wait_for_main_menu(pen)
        again = menus.start_exhibition(pen)
        c.check("exhibition from the menus, quit, start again", bool(files) and again.inning == 1,
                f"quit wrote {names}; second game at {again.short()}")


CASES = {"pitches": case_pitches, "swings": case_swings, "quit": case_quit, "modes": case_modes}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--binary", type=Path, help="the dolphin-emu-nogui to test (default: BULLPEN_BINARY)")
    ap.add_argument("--out", type=Path, default=Path("bullpen-moves"), help="where HUDs go")
    ap.add_argument("--case", action="append", choices=sorted(CASES), help="run only these")
    args = ap.parse_args(argv)
    c = Checks()
    for name in args.case or list(CASES):
        try:
            CASES[name](c, args.out, args.binary)
        except Exception as err:  # a case that can't run is a failure, and the rest still run
            c.check(name, False, f"{type(err).__name__}: {err}")
    failed = [r for r in c.rows if not r[1]]
    print(f"\n{len(c.rows) - len(failed)} of {len(c.rows)} checks passed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
