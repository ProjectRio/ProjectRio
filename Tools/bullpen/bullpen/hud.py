"""Scenario HUD files, made with MSB-simulator's hud_randomizer.py.

The randomizer simulates the game up to the requested situation, so the box score, stats and
scores in the HUD agree with each other. The score can't be asked for directly, so make_hud tries
seeds until `accept` likes the HUD.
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
             accept: Callable[[dict], bool] | None = None, seeds=range(1, 400),
             extra_args: list[str] | None = None) -> Path:
    """Write hud.json and decoded.hud.json into out_dir and return the hud.json path.

    runners: "none", "loaded" or bases such as "1,3". The human should be the away team against a
    CPU home team: in a CPU game where the human is home, the HUD boot leaves the CPU's pitcher
    waiting for controller 2.
    """
    sim = simulator_dir()
    script = sim / "hud_randomizer.py"
    if not script.exists():
        raise BullpenError(f"no hud_randomizer.py in {sim}; set BULLPEN_HUD_SIMULATOR")
    out_dir = Path(out_dir)
    for seed in seeds:
        args = [_python(sim), str(script), "--innings-selected", str(innings_selected),
                "--inning", str(inning), "--half-inning", half, "--outs", str(outs),
                "--balls", str(balls), "--strikes", str(strikes), "--runners", runners,
                "--away-player", away_player, "--home-player", home_player,
                "--seed", str(seed), "--out-dir", str(out_dir)] + (extra_args or [])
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
