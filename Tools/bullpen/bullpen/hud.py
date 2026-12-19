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

import json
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


# A boot HUD: only what the client's HUD loader (MSB_HUDStateLoader.cpp) reads, with no game
# played to reach it. Use it when a scenario needs the game to start in a situation and doesn't
# care what came before: no box score, no previous event, hits 0, and the score sits in the
# first inning.

DEFAULT_AWAY = ["Mario", "Luigi", "Peach", "Daisy", "Yoshi", "Toad(R)", "Koopa(G)", "Shy Guy(R)", "Pianta(B)"]
DEFAULT_HOME = ["Bowser", "Bowser Jr", "Wario", "Waluigi", "Boo", "King Boo", "Dry Bones(G)", "Hammer Bro",
                "Magikoopa(B)"]
# Fielding position by batting slot (0=P ... 8=RF): the pitcher bats ninth
DEFAULT_POSITIONS = [7, 3, 5, 2, 4, 6, 8, 1, 0]


def _team(names: list[str] | None, default: list[str]) -> list:
    from pyrio import Character
    names = default if names is None else names
    if len(names) != 9:
        raise BullpenError(f"a roster is 9 names in batting order, not {len(names)}")
    return [Character.parse(n) for n in names]


def _random_teams(rng) -> tuple[list, list]:
    """18 different characters, each team's captain first in its list."""
    from pyrio import Character
    pool = list(Character)
    rng.shuffle(pool)
    teams = []
    for _ in range(2):
        captain = next(c for c in pool if c.is_captain)
        pool.remove(captain)
        teams.append([captain] + [pool.pop() for _ in range(8)])
    return teams[0], teams[1]


def boot_hud(out_dir: Path, *, innings_selected: int, inning: int, half: str, outs: int,
             balls: int = 0, strikes: int = 0, runners: str = "none",
             away_player: str = "Bullpen", home_player: str = "CPU",
             score: tuple[int, int] | None = None, lead: int = 0, batter: int = 3,
             roster_away: list[str] | None = None, roster_home: list[str] | None = None,
             captains: tuple[int, int] = (0, 0), positions: list[int] = DEFAULT_POSITIONS,
             stadium: int = 0, stars: tuple[int, int] = (0, 0), star_skills: bool = True,
             mercy: bool = True, seed: int | None = None) -> Path:
    """Write hud.json for a situation straight away, with no game played up to it.

    Same situation arguments as make_hud. batter: the batting side's slot at the plate; the
    runners are the batters before it, the most recent on the lowest base. Rosters default to
    two fixed teams; seed picks 18 other characters at random instead (captains first in each
    team's list), for a search that wants other pitchers, fielders and runners.
    """
    import random
    from pyrio import Character
    from pyrio._team_names import team_name
    from pyrio.synthetic._checks import CPU_PLAYER, check_client_load

    rng = random.Random(seed) if seed is not None and roster_away is None and roster_home is None else None
    if rng is not None:
        away, home = _random_teams(rng)
        captains = (0, 0)
    else:
        away, home = _team(roster_away, DEFAULT_AWAY), _team(roster_home, DEFAULT_HOME)
    if score is None:
        score = (max(-lead, 0), max(lead, 0))
    side = _half(half)
    bat = 0 if side is Side.AWAY else 1
    lineups = (away, home)
    hud: dict[str, Any] = {
        "GameID": "b0071d", "TagSetID": -1, "Loaded from HUD": 0, "StadiumID": stadium,
        "Innings Selected": innings_selected, "First Batting Team": 0,
        "Star Skills On": int(star_skills), "Mercy On": int(mercy),
        "Event Num": "0a", "Away Player": away_player, "Home Player": home_player,
        "Inning": inning, "Half Inning": bat,
        "Away Score": score[0], "Home Score": score[1], "Away Hits": 0, "Home Hits": 0,
        "Away Inning Scores": [score[0]] + [0] * (inning - 1),
        "Home Inning Scores": [score[1]] + [0] * (inning - 1),
        "Balls": balls, "Strikes": strikes, "Outs": outs,
        "Star Chance": 0, "Away Stars": stars[0], "Home Stars": stars[1],
        "Away Batter Roster Loc": batter if bat == 0 else 0,
        "Home Batter Roster Loc": batter if bat == 1 else 0,
    }
    ports = iter((0, 1, 2, 3))
    cpus = iter((4, 5))
    for label, player, lineup, cap in (("Away", away_player, away, captains[0]),
                                       ("Home", home_player, home, captains[1])):
        hud[f"{label} Port"] = next(cpus) if player == CPU_PLAYER else next(ports)
        logo = team_name(lineup, lineup[cap])
        if logo is None:
            raise BullpenError(f"{lineup[cap].label} can't captain a team")
        hud[f"{label} Logo"] = int(logo)
        for slot, char in enumerate(lineup):
            a = char.attributes
            hud[f"{label} Roster {slot}"] = {
                "Team": str(0 if label == "Away" else 1), "RosterID": slot, "CharID": int(char),
                "Superstar": 0, "Captain": int(slot == cap), "Fielding Hand": int(a.fielding_arm),
                "Batting Hand": int(a.batting_stance), "Fielding Position": positions[slot]}
    hud["Pitcher Roster Loc"] = positions.index(0)
    on = _runners(runners)
    bases = [b for b in (1, 2, 3) if (_BASES[b - 1] in on if isinstance(on, dict) else _BASES[b - 1] & on)]
    batting = lineups[bat]
    for i, base in enumerate(bases):
        if isinstance(on, dict):
            char = Character.parse(on[_BASES[base - 1]])
            if char not in batting:
                raise BullpenError(f"{char.label} isn't on the batting team")
            slot = batting.index(char)
        else:
            slot = (batter - 1 - i) % 9
        hud[f"Runner {base}B"] = {"Runner Roster Loc": slot, "Runner Char Id": int(batting[slot]),
                                  "Runner Initial Base": base, "Runner Result Base": base}
    humans = [p for p in (away_player, home_player) if p != CPU_PLAYER]
    code, problems = check_client_load(hud, humans[0], humans[1] if len(humans) > 1 else "")
    if code:
        raise BullpenError("the client wouldn't load that boot HUD:\n" + "\n".join(problems))
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / "hud.json"
    path.write_text(json.dumps(hud, indent=2) + "\n")
    return path
