"""Scenario HUD files, made with MSB-simulator's hud_randomizer.py.

The randomizer simulates the game up to the requested situation, so the box score, stats and
scores in the HUD agree with each other. Ask for the score with `score` (away, home) or `lead`
(home minus away); `accept` is only for conditions the randomizer can't take, and then make_hud
tries seeds until it likes the HUD.
"""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path
from typing import Callable

from .client import WORKSPACE, BullpenError


def simulator_dir() -> Path:
    return Path(os.environ.get("BULLPEN_HUD_SIMULATOR", WORKSPACE / "MSB-simulator"))


def _python(sim: Path) -> str:
    venv = sim / ".venv" / "bin" / "python"
    return str(venv) if venv.exists() else "python3"


def make_hud(out_dir: Path, *, innings_selected: int, inning: int, half: str, outs: int,
             balls: int = 0, strikes: int = 0, runners: str = "none",
             away_player: str = "Bullpen", home_player: str = "CPU",
             score: tuple[int, int] | None = None, lead: int | None = None,
             roster_away: list[str] | None = None, roster_home: list[str] | None = None,
             stadium: str | None = None, allow_bottom_cpu: bool = False,
             accept: Callable[[dict], bool] | None = None, seeds=range(1, 400),
             extra_args: list[str] | None = None) -> Path:
    """Write hud.json and decoded.hud.json into out_dir and return the hud.json path.

    runners: "none", "loaded" or bases such as "1,3". score: (away, home). lead: home minus away,
    so 0 is tied and -1 is the away side up by one. roster_away/home: 9 names in batting order,
    captain first.

    Use a top-half HUD (the human away or home). A bottom-half HUD in a CPU game boots with the
    pitchers' control backwards, in that half and the next: with the human away the CPU pitches
    for the human and then the CPU's pitcher waits for input; with the human home the CPU's
    pitcher waits on controller 2 and then the CPU pitches for the human. So make_hud refuses
    one unless allow_bottom_cpu=True; for a bottom-half play, start from the top half with 2 outs.
    """
    sim = simulator_dir()
    script = sim / "hud_randomizer.py"
    if not script.exists():
        raise BullpenError(f"no hud_randomizer.py in {sim}; set BULLPEN_HUD_SIMULATOR")
    if half in ("bottom", "1") and "CPU" in (away_player, home_player) and not allow_bottom_cpu:
        raise BullpenError("a bottom-half HUD boots a CPU game with the pitchers' control backwards; "
                           "start from the top half with 2 outs (or pass allow_bottom_cpu=True)")
    out_dir = Path(out_dir)
    extra = list(extra_args or [])
    if score is not None:
        extra += ["--score", f"{score[0]}-{score[1]}"]
    if lead is not None:
        extra += ["--lead", str(lead)]
    for flag, roster in (("--roster-away", roster_away), ("--roster-home", roster_home)):
        if roster:
            extra += [flag, ",".join(roster)]
    if stadium:
        extra += ["--stadium", stadium]
    for seed in seeds:
        args = [_python(sim), str(script), "--innings-selected", str(innings_selected),
                "--inning", str(inning), "--half-inning", half, "--outs", str(outs),
                "--balls", str(balls), "--strikes", str(strikes), "--runners", runners,
                "--away-player", away_player, "--home-player", home_player,
                "--seed", str(seed), "--out-dir", str(out_dir)] + extra
        p = subprocess.run(args, capture_output=True, text=True, cwd=sim)
        if p.returncode != 0:
            raise BullpenError(f"hud_randomizer failed:\n{p.stderr[-2000:]}")
        hud_path = out_dir / "hud.json"
        decoded = json.loads((out_dir / "decoded.hud.json").read_text())
        if accept is None or accept(decoded):
            (out_dir / "seed.txt").write_text(str(seed))
            return hud_path
    raise BullpenError("no seed gave an acceptable HUD")


def home_leads_by(n: int) -> Callable[[dict], bool]:
    return lambda hud: hud["Home Score"] - hud["Away Score"] >= n
