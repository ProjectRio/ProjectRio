"""Scenario HUD files, made with pyrio.synthetic.

pyrio.synthetic plays a game up to the requested situation from real games' plate
appearances, so the box score, stats and scores in the HUD agree with each other. Ask for the
score with `score` (away, home) or `lead` (home minus away), and for who is up or on base with
`batter`, `pitcher` and `runners` ("1=Toad(R),3=Mario"); `accept` is only for conditions
synthetic_hud can't take, and then make_hud tries seeds until it likes the HUD.

Star meters and star chances are off unless asked for (`away_stars`, `home_stars`,
`is_star_chance`): a star chance changes what the CPU does, and the scenarios' swing plans
assume it doesn't.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Callable

from pyrio import Bases, Side
from pyrio.synthetic import SimulationError, synthetic_hud

from .client import BullpenError


_BASES = (Bases.FIRST, Bases.SECOND, Bases.THIRD)


def _runners(runners: str) -> Bases | dict[Bases, str]:
    """"none", "loaded", bases such as "1,3", or who is on them: "1=Toad(R),3=Mario"."""
    if runners == "none":
        return Bases(0)
    if runners == "loaded":
        return Bases.FIRST | Bases.SECOND | Bases.THIRD
    named: dict[Bases, str] = {}
    mask = Bases(0)
    for part in runners.split(","):
        base, _, who = part.strip().partition("=")
        if base not in ("1", "2", "3"):
            raise BullpenError(f"runners are bases 1-3, such as '1,3' or '1=Toad(R)', not {runners!r}")
        mask |= _BASES[int(base) - 1]
        if who:
            named[_BASES[int(base) - 1]] = who.strip()
    if named and len(named) != bin(mask.value).count("1"):
        raise BullpenError(f"name every runner or none, not some: {runners!r}")
    return named or mask


def _half(half: str) -> Side:
    if half in ("top", "0"):
        return Side.AWAY
    if half in ("bottom", "1"):
        return Side.HOME
    raise BullpenError(f"half is top or bottom, not {half!r}")


def make_hud(out_dir: Path, *, innings_selected: int, inning: int, half: str, outs: int,
             balls: int = 0, strikes: int = 0, runners: str = "none",
             away_player: str = "Bullpen", home_player: str = "CPU",
             score: tuple[int, int] | None = None, lead: int | None = None,
             roster_away: list[str] | None = None, roster_home: list[str] | None = None,
             stadium: str | None = None,
             accept: Callable[[dict], bool] | None = None, seeds=range(1, 400),
             **hud_args: Any) -> Path:
    """Write hud.json and decoded.hud.json into out_dir and return the hud.json path.

    runners: "none", "loaded", bases such as "1,3", or who is on them, "1=Toad(R),3=Mario".
    score: (away, home). lead: home minus away, so 0 is tied and -1 is the away side up by one.
    roster_away/home: 9 names in batting order. Any other keyword goes to
    pyrio.synthetic.synthetic_hud (batter, pitcher, tag_set_id, away_stars, is_play_over, ...).
    """
    out_dir = Path(out_dir)
    away_score, home_score = score if score is not None else (None, None)
    situation: dict[str, Any] = dict(
        innings_selected=innings_selected, inning=inning, batting_side=_half(half), outs=outs,
        balls=balls, strikes=strikes, bases=_runners(runners),
        away_score=away_score, home_score=home_score, lead=lead,
        away_roster=roster_away, home_roster=roster_home, stadium=stadium,
        away_player=away_player, home_player=home_player,
        away_stars=0, home_stars=0, is_star_chance=False)
    situation.update(hud_args)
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
            (out_dir / "plays.txt").write_text("\n".join(hud.plays) + "\n")
            return path
    raise BullpenError("no seed gave an acceptable HUD")


def home_leads_by(n: int) -> Callable[[dict], bool]:
    return lambda hud: hud["Home Score"] - hud["Away Score"] >= n
