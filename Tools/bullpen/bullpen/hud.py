"""Scenario HUD files, made with pyrio.synthetic.

pyrio.synthetic simulates the game up to the requested situation, so the box score, stats and
scores in the HUD agree with each other. Ask for the score with `score` (away, home) or `lead`
(home minus away); `accept` is only for conditions synthetic_hud can't take, and then make_hud
tries seeds until it likes the HUD.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Callable

from pyrio.synthetic import SimulationError, synthetic_hud

from .client import BullpenError


def _runners(runners: str) -> frozenset[int]:
    if runners == "none":
        return frozenset()
    if runners == "loaded":
        return frozenset({1, 2, 3})
    return frozenset(int(b) for b in runners.split(","))


def _half(half: str) -> int:
    if half in ("top", "0"):
        return 0
    if half in ("bottom", "1"):
        return 1
    raise BullpenError(f"half is top or bottom, not {half!r}")


def make_hud(out_dir: Path, *, innings_selected: int, inning: int, half: str, outs: int,
             balls: int = 0, strikes: int = 0, runners: str = "none",
             away_player: str = "Bullpen", home_player: str = "CPU",
             score: tuple[int, int] | None = None, lead: int | None = None,
             roster_away: list[str] | None = None, roster_home: list[str] | None = None,
             stadium: str | None = None, allow_bottom_cpu: bool = False,
             accept: Callable[[dict], bool] | None = None, seeds=range(1, 400),
             **hud_args: Any) -> Path:
    """Write hud.json and decoded.hud.json into out_dir and return the hud.json path.

    runners: "none", "loaded" or bases such as "1,3". score: (away, home). lead: home minus away,
    so 0 is tied and -1 is the away side up by one. roster_away/home: 9 names in batting order,
    captain first. Any other keyword goes to pyrio.synthetic.synthetic_hud.

    Use a top-half HUD (the human away or home). A bottom-half HUD in a CPU game boots with the
    pitchers' control backwards, in that half and the next: with the human away the CPU pitches
    for the human and then the CPU's pitcher waits for input; with the human home the CPU's
    pitcher waits on controller 2 and then the CPU pitches for the human. So make_hud refuses
    one unless allow_bottom_cpu=True; for a bottom-half play, start from the top half with 2 outs.
    """
    half_inning = _half(half)
    if half_inning == 1 and "CPU" in (away_player, home_player) and not allow_bottom_cpu:
        raise BullpenError("a bottom-half HUD boots a CPU game with the pitchers' control backwards; "
                           "start from the top half with 2 outs (or pass allow_bottom_cpu=True)")
    out_dir = Path(out_dir)
    situation: dict[str, Any] = dict(
        innings_selected=innings_selected, inning=inning, half_inning=half_inning, outs=outs,
        balls=balls, strikes=strikes, runners=_runners(runners), score=score, lead=lead,
        roster_away=roster_away, roster_home=roster_home, stadium=stadium,
        away_player=away_player, home_player=home_player, **hud_args)
    for seed in seeds:
        try:
            hud = synthetic_hud(seed=seed, **situation)
        except (SimulationError, ValueError) as err:
            raise BullpenError(f"pyrio.synthetic couldn't make that HUD: {err}") from err
        if hud.errors:
            raise BullpenError("pyrio.synthetic made a HUD that fails its checks:\n"
                               + "\n".join(hud.errors))
        if accept is None or accept(hud.decoded):
            path = hud.write(out_dir)
            (out_dir / "seed.txt").write_text(str(seed))
            return path
    raise BullpenError("no seed gave an acceptable HUD")


def home_leads_by(n: int) -> Callable[[dict], bool]:
    return lambda hud: hud["Home Score"] - hud["Away Score"] >= n
