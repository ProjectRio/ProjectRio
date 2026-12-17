"""Drives the game's menus: the main menu, a fresh exhibition game, and the in-game pause menu.

With no HUD, the client's Boot to Main code boots straight to the main menu (LoadedRel 4). From
there start_exhibition() presses A through captain select, teammates, CPU level and the rest, so
Player 1 (controller 1) plays a normal game against the CPU with the menus' defaults.

In any game, HUD-booted or not, pause() opens the pause menu and quit_to_main_menu() takes
"Return to Main Menu" and confirms it, which is how a player quits: the stat tracker writes
quit.* files (and the normal ones) for the game.

Menus ignore input while they open, so every helper steers by the game's own cursor and checks
where it landed instead of counting presses.

Addresses: the menus REL is loaded at runtime, so its symbols are found through the loaded module
list (symbols.rel_sections). pauseControl is in the game REL (mssb-dtk pause_menu.h).
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from pathlib import Path

from . import msb, symbols
from .client import Bullpen, BullpenError
from .msb import A, cond

MAIN_MENU = ("exhibition", "challenge", "toy field", "minigames", "practice", "records", "options")
REL_MAIN_MENU, REL_GAME = 4, 5            # A.LoadedRel

# g_d_GameSettings.GameModeSelected (main.dol 0x800E86FC + 7), mssbTypes.h GAME_TYPE
GAME_MODE = 0x800E8703
GAME_TYPE = {0: "exhibition", 2: "practice", 4: "demo", 5: "challenge", 6: "toy field",
             7: "minigames"}
# The modes enter_mode() reaches by pressing A through their menus with the defaults
ENTERABLE = {"toy field": 6, "minigames": 7, "practice": 2}

# mssb-dtk menus/symbols.txt: menuCursors (.bss 0xF410). Word 0 is the main menu's cursor.
MENU_CURSORS_BSS = 0xF410

# pauseControl (game REL .bss 0x34C90), mssb-dtk include/game/match_setup/pause_menu.h
PAUSE_CONTROL = msb.REL_BSS + 0x34C90
PAUSE_MENU_KIND = PAUSE_CONTROL + 0x1D0   # 0 fielding team's menu, 1 batting team's (2/3 outside exhibition)
PAUSE_STATE = PAUSE_CONTROL + 0x1D2
PAUSE_CURSOR = PAUSE_CONTROL + 0x1DA      # s8
PAUSE_WHO = PAUSE_CONTROL + 0x1D8         # 0 the fielding team paused, 1 the batting team
PAUSE_CONFIRM_STATE = 7                   # pauseControl.state once "Return to Main Menu?" is up

# The pause menu's items, as they read top to bottom, by who paused (pauseControl._1D0)
PAUSE_ITEMS = {
    0: ("return to game", "swap positions", "control options", "how to play", "return to main menu"),
    1: ("return to game", "control options", "how to play", "return to main menu"),
}


def _press(pen: Bullpen, port: int, buttons: list[str], wait: int = 12) -> None:
    pen.press(port, buttons, frames=3)
    pen.run(frames=wait)


def menu_cursor_addr(pen: Bullpen) -> int:
    rels = symbols.rel_sections(pen)
    if "menus" not in rels:
        raise BullpenError("the menus REL isn't loaded: not on a menu")
    return rels["menus"][".bss"] + MENU_CURSORS_BSS


def wait_for_main_menu(pen: Bullpen, max_frames: int = 6000) -> None:
    """Until the main menu is up and takes input."""
    r = pen.run(until=[cond(A.LoadedRel, REL_MAIN_MENU, size=2)], frames=max_frames)
    if not r.get("matched"):
        raise BullpenError("the main menu never came up")
    # The menu opens with an animation that ignores the stick; give it time before steering
    pen.run(frames=120)


def main_menu(pen: Bullpen, item: str, port: int = 0, max_presses: int = 40) -> None:
    """Move the main menu's cursor to `item` (one of MAIN_MENU) and press A."""
    if item not in MAIN_MENU:
        raise BullpenError(f"item must be one of {', '.join(MAIN_MENU)}, not {item}")
    want = MAIN_MENU.index(item)
    addr = menu_cursor_addr(pen)
    for _ in range(max_presses):
        here = pen.read(addr, 4)
        if here == want:
            break
        _press(pen, port, ["DOWN" if here < want else "UP"], wait=20)
    else:
        raise BullpenError(f"the main menu's cursor never reached {item}")
    _press(pen, port, ["A"], wait=20)


def in_game(pen: Bullpen) -> bool:
    return pen.read(A.LoadedRel, 2) == REL_GAME and bool(pen.read(A.GameHasStarted))


def start_exhibition(pen: Bullpen, port: int = 0, max_presses: int = 300) -> msb.GameState:
    """From the main menu, start an exhibition game against the CPU with every menu's default:
    press A until the first at bat. Returns the state at the first pitch."""
    if pen.read(A.LoadedRel, 2) != REL_MAIN_MENU:
        raise BullpenError("not on the main menu (wait_for_main_menu first)")
    main_menu(pen, "exhibition", port)
    for _ in range(max_presses):
        if in_game(pen):
            break
        _press(pen, port, ["A"], wait=20)
    else:
        raise BullpenError("pressing A through the menus never reached a game")
    msb.wait_for_pitch_ready(pen)
    return msb.read_state(pen)


def enter_mode(pen: Bullpen, item: str, port: int = 0, max_presses: int = 200) -> str:
    """From the main menu, start Toy Field, a minigame or Practice with every menu's default,
    pressing A until the game REL is running in that mode. Returns the mode.

    Exhibition has start_exhibition(). Challenge stops on its map, which needs its own steering."""
    if item not in ENTERABLE:
        raise BullpenError(f"enter_mode reaches {', '.join(ENTERABLE)}; {item} isn't one")
    if pen.read(A.LoadedRel, 2) != REL_MAIN_MENU:
        raise BullpenError("not on the main menu (wait_for_main_menu first)")
    main_menu(pen, item, port)
    for _ in range(max_presses):
        if pen.read(A.LoadedRel, 2) == REL_GAME and pen.read(GAME_MODE) == ENTERABLE[item]:
            return item
        _press(pen, port, ["A"], wait=20)
    raise BullpenError(f"pressing A through the menus never started {item}")


@dataclass
class PauseMenu:
    """The pause menu as it is open."""
    who: str
    """"batting" or "fielding": the team that paused."""
    items: tuple
    cursor: int
    item: str

    def to_dict(self) -> dict:
        return asdict(self)


def read_pause_menu(pen: Bullpen) -> PauseMenu:
    kind = pen.read(PAUSE_MENU_KIND)
    items = PAUSE_ITEMS.get(kind % 2, ())
    cursor = pen.read(PAUSE_CURSOR, type="s8")
    return PauseMenu(who="batting" if pen.read(PAUSE_WHO) else "fielding", items=items,
                     cursor=cursor, item=items[cursor] if 0 <= cursor < len(items) else "?")


def pause(pen: Bullpen, port: int = 0, tries: int = 20) -> PauseMenu:
    """Press START on controller `port` until the game pauses, then wait for the menu to open.

    The game only takes a pause between pitches, before the windup (match_checkForPause), and not
    while a model is still loading, and only from a human team's controller. Call it from
    PRE_PITCH (msb.wait_for_pitch_ready)."""
    for _ in range(tries):
        if pen.read(A.PitcherActionState) == msb.WINDUP:
            raise BullpenError("the windup has started: the game pauses only before it")
        pen.press(port, ["START"], frames=2, release=1)
        if pen.run(until=[cond(A.IsPaused, 1)], frames=12).get("matched"):
            break
    else:
        raise BullpenError(f"START on controller {port} never paused the game: is it a human "
                           "team's controller, and is the pitcher set on the mound?")
    # The menu slides in; it takes the stick once it's open (state 2)
    r = pen.run(until=[cond(PAUSE_STATE, 2)], frames=300)
    if not r.get("matched"):
        raise BullpenError("the pause menu never opened")
    pen.run(frames=10)
    return read_pause_menu(pen)


def pause_select(pen: Bullpen, item: str, port: int = 0, max_presses: int = 30) -> PauseMenu:
    """With the pause menu open, move to `item` and press A."""
    menu = read_pause_menu(pen)
    if item not in menu.items:
        raise BullpenError(f"the {menu.who} team's pause menu has {', '.join(menu.items)}, not {item}")
    want = menu.items.index(item)
    for _ in range(max_presses):
        here = pen.read(PAUSE_CURSOR, type="s8")
        if here == want:
            break
        _press(pen, port, ["DOWN" if here < want else "UP"])
    else:
        raise BullpenError(f"the pause menu's cursor never reached {item}")
    _press(pen, port, ["A"], wait=30)
    return menu


def resume(pen: Bullpen, port: int = 0) -> None:
    """Close the pause menu with "Return to Game"."""
    pause_select(pen, "return to game", port)
    r = pen.run(until=[cond(A.IsPaused, 0)], frames=600)
    if not r.get("matched"):
        raise BullpenError("the game never unpaused")


def quit_to_main_menu(pen: Bullpen, port: int = 0, *, already_paused: bool = False,
                      max_frames: int = 1800) -> list[Path]:
    """Quit the game the way a player does: pause, "Return to Main Menu", Yes.

    Returns the stat files written for the game (quit.* and the normal ones) once the main menu is
    back. Raises if the game doesn't leave."""
    before = set(pen.stat_files_dir.glob("*.json")) if pen.stat_files_dir.exists() else set()
    if not already_paused:
        pause(pen, port)
    pause_select(pen, "return to main menu", port)
    r = pen.run(until=[cond(PAUSE_STATE, PAUSE_CONFIRM_STATE)], frames=120)
    if not r.get("matched"):
        raise BullpenError("the Return to Main Menu? box never came up")
    pen.run(frames=10)
    # No is picked when the box opens; Yes is to its left
    _press(pen, port, ["LEFT"])
    _press(pen, port, ["LEFT"])
    _press(pen, port, ["A"], wait=2)
    r = pen.run(until=[cond(A.LoadedRel, REL_MAIN_MENU, size=2)], frames=max_frames)
    if not r.get("matched"):
        raise BullpenError("the game didn't return to the main menu after Yes")
    pen.run(frames=60)
    after = set(pen.stat_files_dir.glob("*.json")) if pen.stat_files_dir.exists() else set()
    return sorted(after - before)
