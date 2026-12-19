"""Reads the stat files the client's tracker writes (StatFiles/MarioSuperstarBaseball)."""

from __future__ import annotations

import json
from pathlib import Path

RUNNER_KEYS = ("Runner Batter", "Runner 1B", "Runner 2B", "Runner 3B")


def latest(stat_dir: Path, decoded: bool = True) -> Path | None:
    stat_dir = Path(stat_dir)
    if not stat_dir.exists():
        return None
    files = [p for p in stat_dir.glob("*.json")
             if p.name.startswith("decoded.") == decoded and not p.name.startswith("quit.")]
    return max(files, key=lambda p: p.stat().st_mtime, default=None)


def load(path: Path) -> dict:
    return json.loads(Path(path).read_text())


def runner_line(event: dict, key: str) -> str | None:
    r = event.get(key)
    if not r:
        return None
    out = "" if r.get("Out Type") in (None, "None") else f" OUT({r['Out Type']})"
    steal = "" if r.get("Steal") in (None, "None") else f" steal={r['Steal']}"
    return f"{r['Runner Initial Base']}->{r['Runner Result Base']}{out}{steal}"


def describe_event(e: dict) -> str:
    runners = ", ".join(f"{k.split()[-1]} {runner_line(e, k)}" for k in RUNNER_KEYS if e.get(k))
    contact = ""
    pitch = e.get("Pitch") or {}
    if pitch.get("Contact"):
        c = pitch["Contact"]
        contact = f" contact={c.get('Contact Result - Primary')}/{c.get('Contact Result - Secondary')}"
    return (f"#{e['Event Num']} {'T' if e['Half Inning'] == 0 else 'B'}{e['Inning']} "
            f"{e['Outs']} out {e['Balls']}-{e['Strikes']} {e['Away Score']}-{e['Home Score']}: "
            f"{e['Result of AB']}, outs during play {e['Num Outs During Play']}, RBI {e['RBI']}"
            f"{contact} | {runners}")


def summarize(stat: dict) -> str:
    lines = [f"{stat.get('Away Player')} {stat.get('Away Score')} - {stat.get('Home Score')} "
             f"{stat.get('Home Player')}, {len(stat.get('Events', []))} events, "
             f"loaded from HUD {stat.get('Loaded from HUD')}"]
    lines += ["  " + describe_event(e) for e in stat.get("Events", [])]
    return "\n".join(lines)
