"""Bullpen MCP server: lets an agent drive a headless Project Rio client.

The server holds one emulator between calls, so an agent can boot a scenario, step it, read and
write memory, press buttons, take screenshots and read the stat files the client writes.

    .venv/bin/python -m bullpen.mcp_server        (stdio)
"""

from __future__ import annotations

import base64
import functools
import os
import tempfile
import threading
from dataclasses import asdict
from pathlib import Path
from typing import Any

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.server.mcpserver.utilities.types import Image

from . import hud as hudmod
from . import batting, fielding, menus, msb, play, statfile, symbols
from .client import Bullpen, BullpenError

INSTRUCTIONS = """\
Bullpen runs the Project Rio client (Mario Superstar Baseball on Dolphin) headless and lets you
control it. One emulator at a time; it stays running between calls and is paused whenever no
call is running it.

Typical use:
1. bullpen_make_hud to write a game situation (inning, outs, count, runners) as a HUD file, then
   bullpen_start with it: the game boots straight into that at bat. Keep the human ("Bullpen") as the
   away team against a CPU home team; the human is controller port 0.
2. bullpen_play_step to play one pitch as the batter (take, swing with a frame delay, steal), or drive
   inputs yourself with bullpen_press / bullpen_pad_script and bullpen_run. bullpen_swing swings so
   the bat meets the ball on the swing frame you pick (2-10 slap, 3-9 charge; early frames pull,
   late ones go the other way), optionally walking the box to aim for a contact quality.
   bullpen_throw pitches for a human pitcher (curve, change-up, slider, perfect, star), and
   bullpen_bunt bunts or fakes one. A swing with star=true is a star swing.
   bullpen_trace_play then steps the live ball frame by frame, recording the ball, all nine fielders
   and every throw; bullpen_fielders and bullpen_ball read them at any moment.
3. bullpen_state for the game's situation, bullpen_read / bullpen_write for any address (bullpen_symbol finds
   mssb-dtk symbols), bullpen_screenshot to see the screen (start with video="Metal").
4. bullpen_finish_game to take pitches until the game ends, then bullpen_stat_file to read the stat file
   the tracker wrote. Save states (bullpen_save_state / bullpen_load_state) are good for trying inputs,
   but loading one confuses the stat tracker: record stat files from a fresh bullpen_start.
5. Menus: bullpen_start without a HUD boots to the main menu. bullpen_start_exhibition presses
   through the menus into a game against the CPU; bullpen_enter_mode starts Toy Field, a minigame
   or Practice. In any game bullpen_pause opens the pause menu (only between pitches, before the
   windup), bullpen_pause_select picks an item, and bullpen_quit quits to the main menu as a player
   does, returning the stat files the quit wrote (quit.* and the normal ones).
Runs are deterministic: the same HUD and inputs replay the same game.
"""

server = MCPServer("bullpen", instructions=INSTRUCTIONS)
_lock = threading.Lock()
_pen: Bullpen | None = None
_work = Path(tempfile.mkdtemp(prefix="bullpen-mcp-"))


def _tool():
    """server.tool(), but Bullpen's own errors reach the agent: the SDK hides the text of any
    exception that isn't a ToolError."""
    register = server.tool()

    def deco(fn):
        @functools.wraps(fn)
        def wrapper(*args, **kwargs):
            try:
                return fn(*args, **kwargs)
            except (BullpenError, ValueError) as err:
                raise ToolError(str(err)) from err
        return register(wrapper)
    return deco


def _need() -> Bullpen:
    if _pen is None or _pen.proc is None or _pen.proc.poll() is not None:
        raise BullpenError("no emulator is running; call bullpen_start first")
    return _pen


def _addr(a: Any) -> int:
    return int(a, 0) if isinstance(a, str) else int(a)


@_tool()
def bullpen_start(hud: str | None = None, video: str = "Null", binary: str | None = None,
              paused: bool = False) -> dict:
    """Start the emulator, optionally booting into the game state in a HUD file.

    video: "Null" (fastest, no screenshots) or "Metal"/"OGL" (screenshots work).
    binary: a dolphin-emu-nogui build to use instead of the default (e.g. to compare builds).
    Stops any emulator this server already runs.
    """
    global _pen
    with _lock:
        if _pen is not None:
            _pen.close()
        pen = Bullpen(hud=hud, video=video, paused=paused, log_dir=_work)
        if binary:
            pen.binary = Path(binary)
        _pen = pen.start()
        st = _pen.status()
        if hud:
            msb.wait_for_game_start(_pen)
            st["game"] = msb.read_state(_pen).to_dict()
        return st


@_tool()
def bullpen_stop() -> str:
    """Stop the emulator."""
    global _pen
    with _lock:
        if _pen is not None:
            _pen.close()
            _pen = None
    return "stopped"


@_tool()
def bullpen_status() -> dict:
    """The emulator's state (paused/running, frame, user and stat folders)."""
    with _lock:
        return _need().status()


@_tool()
def bullpen_state() -> dict:
    """The game's situation: inning, outs, count, score, runners, control and pitcher states."""
    with _lock:
        s = msb.read_state(_need())
        d = s.to_dict()
        d["summary"] = s.short()
        return d


@_tool()
def bullpen_run(frames: int | None = None, until: list[dict] | None = None, mode: str = "any",
            watch: list[dict] | None = None, timeout: float = 300) -> dict:
    """Run the game, then pause it.

    frames: how many frames to run (60 a second). until: conditions such as
    [{"addr": "0x80892AAA", "size": 1, "op": "==", "value": 9}] (ops ==, !=, <, <=, >, >=, & and
    changed); the run stops when any holds (mode "all": when all do) or after `frames`.
    watch: [{"addr", "size"}] to get a trace of every change to those addresses.
    """
    with _lock:
        return _need().run(frames=frames, until=until, mode=mode, watch=watch, timeout=timeout)


@_tool()
def bullpen_read(addr: str, size: int = 1, type: str | None = None, count: int | None = None) -> dict:
    """Read memory. addr like "0x80892AAA"; size 1/2/4 or type u8/s8/u16/s16/u32/s32/f32;
    count to read an array."""
    with _lock:
        value = _need().read(_addr(addr), size=size, type=type, count=count)
        return {"addr": addr, "value": value}


@_tool()
def bullpen_write(addr: str, value: float, size: int = 1, type: str | None = None) -> dict:
    """Write memory (size 1/2/4 or type). Changes the game, so a test that writes isn't natural play."""
    with _lock:
        return {"addr": addr, "value": _need().write(_addr(addr), value, size=size, type=type)}


@_tool()
def bullpen_press(port: int, buttons: list[str], frames: int = 3, stick: list[int] | None = None) -> dict:
    """Press buttons on a controller for a few frames, then release (applies when the game runs).

    port 0-3 (0 = controller 1). Buttons: A B X Y Z L R START UP DOWN LEFT RIGHT.
    stick: [x, y], 0-255, 128 centered (y 255 = up).
    """
    with _lock:
        return _need().press(port, buttons, frames=frames, stick=stick)


@_tool()
def bullpen_pad_script(port: int, steps: list[dict], append: bool = False) -> dict:
    """Queue controller states: [{"frames": 5, "buttons": ["A"], "stick": [128, 255]}, ...]."""
    with _lock:
        return _need().pad_script(port, steps, append=append)


@_tool()
def bullpen_pad(port: int, buttons: list[str] | None = None, stick: list[int] | None = None,
            cstick: list[int] | None = None) -> dict:
    """Hold a controller state until changed (bullpen_pad_clear releases it)."""
    with _lock:
        return _need().pad(port, buttons, stick, cstick)


@_tool()
def bullpen_pad_clear(port: int | None = None) -> dict:
    """Release a controller (or all of them)."""
    with _lock:
        return _need().pad_clear(port)


@_tool()
def bullpen_play_step(do: str = "take", delay: int = 20, stick: list[int] | None = None,
                  button: str = "A", star: bool = False, pull_back: bool = False,
                  pitch: str | None = None, curve: str | None = None) -> dict:
    """Play one pitch as the batter on controller 1: do "take", "swing" (A `delay` frames after the
    pitch leaves the hand; star holds R for a star swing), "bunt" (B from the windup; pull_back
    fakes it), "steal" (every runner goes on the windup) or "pickoff" (the CPU pitcher throws over
    while the runners break, so a runner is usually out). When the human's team is in the field it
    pitches instead: pitch "curve", "change-up", "slider", "perfect" or "star", curve "left" or
    "right". Returns the state before and after and what happened during the play."""
    step: dict = {"do": do}
    if do == "swing":
        step.update(delay=delay, button=button, star=star)
        if stick:
            step["stick"] = stick
    if do == "bunt":
        step["pull_back"] = pull_back
    if pitch:
        step.update(pitch=pitch, curve=curve)
    with _lock:
        return play.play_step(_need(), step)


@_tool()
def bullpen_swing(contact_frame: int = 6, kind: str = "slap", direction: str = "none",
                  aim: float | None = None, middle: bool = False, port: int = 0,
                  pitch_from: int | None = None, pitch_kind: str = "curve",
                  star: bool = False) -> dict:
    """Swing as the batter (controller `port`; 0 is controller 1) so contact lands on swing
    frame `contact_frame`. In a game between two humans, pitch_from is the pitching team's
    controller: it throws a pitch_kind pitch first (see bullpen_throw). star: hold R for a star
    swing (needs star skills and stars; the result says whether the game made it one).

    Call before the pitch is released. kind "slap" (frames 2-10) or "charge" (3-9, A held from the
    windup). direction "none", "pull" or "push": the stick through the swing. aim: a
    contactQualityAbsolute to stand for (100 dead centre, a perfect; lower toward the plate,
    higher away), reached by walking the box with the D-pad during the pitch. middle: the CPU
    throws its batting-practice pitch. Returns the contact frame, contact type and quality and
    the hit's angles as the game recorded them; on contact the ball is live: follow with
    bullpen_trace_play."""
    with _lock:
        pen = _need()
        if pitch_from is not None:
            batting.pitch(pen, pitch_from, pitch_kind)
        return batting.swing(pen, contact_frame, kind=kind, direction=direction, aim=aim,
                             middle=middle, port=port, star=star).to_dict()


@_tool()
def bullpen_throw(port: int = 1, kind: str = "curve", curve: str | None = None) -> dict:
    """Pitch for a human pitcher on controller `port` (the fielding team's), from the pitcher set
    on the mound: kind "curve" (A), "change-up" (A with D-pad down), "slider" (A held 16+ frames,
    let go early in the windup), "perfect" (let go in the windup's last 15 frames),
    "over-charged" (A held through the release: the game throws a slider at a random charge),
    "star" (A with R; costs stars) or "charged star" (a star pitch with A held through the
    release, which the stat file calls Charged Captain Star). curve "left"/"right" bends it in flight. Returns at the release with what
    the game threw and the team's stars before and after; fails if the game threw something else."""
    with _lock:
        return batting.pitch(_need(), port, kind, curve=curve).to_dict()


@_tool()
def bullpen_bunt(port: int = 0, aim: float | None = None, middle: bool = False,
                 pull_back: bool = False) -> dict:
    """Bunt as the batter on controller `port`: B from the windup, kept out until the ball meets the
    bat or goes by. aim walks the box for a contact quality (as bullpen_swing). pull_back lets go
    while the ball is still far off, faking the bunt; the pitch is then judged as a take. Call
    before the pitch is released. On contact the ball is live."""
    with _lock:
        return batting.bunt(_need(), port=port, aim=aim, middle=middle,
                            pull_back=pull_back).to_dict()


@_tool()
def bullpen_pitch() -> dict:
    """The pitch in flight and the batter: frames until the ball crosses the batter, the
    predicted crossing x, pitch type and speed, the batter's box spot, contact size and swing."""
    with _lock:
        pen = _need()
        return {"pitch": asdict(batting.read_pitch(pen)), "batter": asdict(batting.read_batter(pen))}


@_tool()
def bullpen_fielders() -> list[dict]:
    """All nine fielders by position: place, hitbox, lockout, speed, jump, dive/catch state."""
    with _lock:
        return [asdict(f) for f in fielding.read_fielders(_need())]


@_tool()
def bullpen_ball() -> dict:
    """The ball: place, velocity, state (hit, held, thrown, loose), and the current throw."""
    with _lock:
        return asdict(fielding.read_ball(_need()))


@_tool()
def bullpen_trace_play(every: int = 1, fielders: bool = True, max_frames: int = 1800,
                       field_with: int | None = None, throw_to: str | None = "FIRST") -> dict:
    """Step the live ball one frame at a time from contact until the play is over, recording the
    ball and (with fielders) all nine fielders each frame, and each throw on the frame it's made:
    thrower, receiver, release point, speed, angle, the game's own frame estimate and the throw
    logic it used. every=n keeps one frame in n in the result. Call right after a swing made
    contact.

    field_with: the controller (0 or 1) of a human fielding team, for Bullpen to field well with
    it (fielding.GoodFielder: runs the selected fielder to the ball's path, sprints, dives and
    jumps by the game's catch rules, then throws to throw_to). The result's "fielding" has pyrio's
    plan for each position, the A presses and the catch."""
    with _lock:
        pen = _need()
        driver = fielding.GoodFielder(field_with, throw_to=throw_to) if field_with is not None else None
        out = fielding.trace_play(pen, max_frames=max_frames, fielders=fielders,
                                  driver=driver).to_dict(every)
        if driver is not None:
            log = asdict(driver.log)
            log.pop("steps")
            out["fielding"] = log
        return out


@_tool()
def bullpen_finish_game(max_pitches: int = 200) -> dict:
    """Take pitches until the game ends, then wait for the stat file. Returns its summary."""
    with _lock:
        pen = _need()
        path = play.finish_game(pen, max_pitches=max_pitches)
        stat = statfile.load(path)
        return {"stat_file": str(path), "summary": statfile.summarize(stat)}


@_tool()
def bullpen_stat_file(path: str | None = None, raw: bool = False) -> dict:
    """The latest decoded stat file the tracker wrote (or the one at `path`): a per-event summary,
    or the whole JSON with raw=True."""
    with _lock:
        p = Path(path) if path else statfile.latest(_need().stat_files_dir)
        if not p:
            return {"stat_file": None, "note": "no stat file yet; the tracker writes one when the game ends"}
        stat = statfile.load(p)
        return {"stat_file": str(p), "stat": stat} if raw else {"stat_file": str(p), "summary": statfile.summarize(stat)}


@_tool()
def bullpen_save_state(path: str) -> dict:
    """Save the emulator state to a file."""
    with _lock:
        return _need().save_state(path)


@_tool()
def bullpen_load_state(path: str) -> dict:
    """Load a saved state. The stat tracker doesn't follow loads: record stat files from a fresh start."""
    with _lock:
        return _need().load_state(path)


@_tool()
def bullpen_screenshot(path: str | None = None) -> Image:
    """A screenshot of the next frame (needs bullpen_start with video="Metal" or "OGL")."""
    with _lock:
        p = Path(path) if path else _work / f"shot_{_need().status()['frame']}.png"
        _need().screenshot(p)
        return Image(path=str(p))


@_tool()
def bullpen_make_hud(out_dir: str, innings_selected: int = 3, inning: int = 3, half: str = "top",
                 outs: int = 0, balls: int = 0, strikes: int = 0, runners: str = "none",
                 away_score: int | None = None, home_score: int | None = None,
                 lead: int | None = None, human: str = "away",
                 roster_away: list[str] | None = None, roster_home: list[str] | None = None,
                 stadium: str | None = None, batter: str | None = None,
                 pitcher: str | None = None, tag_set_id: int | None = None) -> dict:
    """Write a HUD (hud.json and decoded.hud.json) for an exact game situation, with pyrio.synthetic.

    runners: "none", "loaded", bases like "1,3", or who is on them, "1=Toad(R),3=Mario". Give the
    score as away_score and home_score, or as lead (home minus away: 0 tied, -1 away up by one).
    human: "away" or "home", the side the Bullpen player takes against the CPU. Rosters are 9
    names in batting order. batter and pitcher put those characters at the plate and on the
    mound. tag_set_id is the game mode, whose rules (duplicate characters, superstars, bans)
    the teams follow; the lobby must be in the same mode for the client to load the file.
    """
    if (away_score is None) != (home_score is None):
        raise ValueError("give both away_score and home_score, or neither")
    score = (away_score, home_score) if away_score is not None else None
    players = ("Bullpen", "CPU") if human == "away" else ("CPU", "Bullpen")
    path = hudmod.make_hud(Path(out_dir), innings_selected=innings_selected, inning=inning, half=half,
                           outs=outs, balls=balls, strikes=strikes, runners=runners, score=score,
                           lead=lead, roster_away=roster_away, roster_home=roster_home,
                           stadium=stadium, away_player=players[0], home_player=players[1],
                           batter=batter, pitcher=pitcher, tag_set_id=tag_set_id)
    import json
    d = json.loads((path.parent / "decoded.hud.json").read_text())
    return {"hud": str(path), "away": d["Away Score"], "home": d["Home Score"],
            "plays": (path.parent / "plays.txt").read_text().splitlines()}


@_tool()
def bullpen_symbol(query: str, limit: int = 20) -> list[dict]:
    """Find mssb-dtk symbols by name and their address in the running game: main.dol, and every
    section of whichever REL is loaded (the menus REL on a menu, the game REL in a game)."""
    with _lock:
        return symbols.lookup(query, limit, pen=_pen)


@_tool()
def bullpen_logs(lines: int = 60) -> dict:
    """The tail of the emulator's stdout (the stat tracker's log) and stderr."""
    with _lock:
        pen = _need()
        return {"stdout": pen.stdout_tail(lines), "stderr": pen.stderr_tail(lines)}


def main() -> None:
    try:
        server.run()
    finally:
        if _pen is not None:
            _pen.close()


if __name__ == "__main__":
    main()


@_tool()
def bullpen_start_exhibition(port: int = 0) -> dict:
    """From the main menu (bullpen_start with no HUD), press A through every menu to an exhibition
    game against the CPU with the defaults. Returns the state at the first pitch."""
    with _lock:
        pen = _need()
        menus.wait_for_main_menu(pen)
        return menus.start_exhibition(pen, port).to_dict()


@_tool()
def bullpen_enter_mode(mode: str, port: int = 0) -> dict:
    """From the main menu, start "toy field", "minigames" or "practice" with the menus' defaults.
    Returns the mode and the stat files written so far (none are expected outside games)."""
    with _lock:
        pen = _need()
        menus.wait_for_main_menu(pen)
        menus.enter_mode(pen, mode, port)
        files = sorted(p.name for p in pen.stat_files_dir.glob("*.json")) if pen.stat_files_dir.exists() else []
        return {"mode": mode, "stat_files": files}


@_tool()
def bullpen_pause(port: int = 0) -> dict:
    """Pause from controller `port` (a human team's): only between pitches, before the windup.
    Returns the pause menu: who paused, its items and the cursor."""
    with _lock:
        return menus.pause(_need(), port).to_dict()


@_tool()
def bullpen_pause_select(item: str, port: int = 0) -> dict:
    """With the pause menu open, pick an item: "return to game", "swap positions" (fielding team
    only), "control options", "how to play" or "return to main menu" (bullpen_quit confirms it)."""
    with _lock:
        return menus.pause_select(_need(), item, port).to_dict()


@_tool()
def bullpen_quit(port: int = 0, already_paused: bool = False) -> dict:
    """Quit the game as a player does: pause (unless already paused), Return to Main Menu, Yes.
    Returns the stat files the quit wrote once the main menu is back."""
    with _lock:
        files = menus.quit_to_main_menu(_need(), port, already_paused=already_paused)
        return {"stat_files": [str(f) for f in files]}
