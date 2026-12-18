# Bullpen

Bullpen runs the Project Rio client headless and lets a script or an agent control it. It can:
- boot straight into any game situation, using a HUD file and the Fast Reset boot code
- run the game a set number of frames, or until memory conditions hold
- read and write memory
- press buttons on any controller
- take screenshots and save states
- read the stat files the client's tracker writes
- pitch every kind of pitch, swing star swings and bunt
- drive the menus: start a game from the main menu, enter other modes, pause and quit

Runs are deterministic: the same HUD and inputs replay the same game, frame for frame.

There are two halves:

- **In the client** ([Source/Core/Core/Bullpen.cpp](../../Source/Core/Core/Bullpen.cpp)): a control server in `dolphin-emu-nogui`, on when started with `--bullpen-port`. It speaks newline-delimited JSON on 127.0.0.1 and only knows frames, memory and pads. It hooks the client in three places:
  - the per-frame Rio hook (`RunRioFunctions`)
  - the GameCube controller poll (`SI_DeviceGCController::GetPadStatus`)
  - the NoGUI command line
- **In Python** ([bullpen/](bullpen/)): the game knowledge.

| Module | What it does |
|---|---|
| `client.py` | Launches the emulator with a throwaway user folder and talks to it |
| `msb.py` | Memory map, `read_state()`, and at-bat helpers (wait for the pitch, swing, steal) |
| `play.py` | Plays scripted at-bats, searches for inputs that produce a play, records a game's stat file |
| `batting.py` | Swings so contact lands on the swing frame you pick, aiming the batter in the box for a contact quality; star swings, bunts, and every kind of pitch for a human pitcher |
| `menus.py` | The main menu, a fresh exhibition game, Toy Field, minigames and Practice, and the pause menu (pause, swap positions, quit) |
| `fielding.py` | Reads the fielders, the ball and throws, and traces a play frame by frame |
| `hud.py` | Makes scenario HUDs: `make_hud` plays a game up to the situation with [pyrio](https://github.com/ProjectRio/pyrio)'s `pyrio.synthetic`; `boot_hud` writes just the situation |
| `statfile.py` | Reads and summarizes stat files |
| `symbols.py` | Looks up mssb-dtk symbols and gives their address in the running game, for main.dol and whichever REL is loaded |
| `mcp_server.py` | The MCP server: one emulator kept between calls, for agents |
| `pr181.py` | Tests for ProjectRio PR #181's stat tracker fixes, on any number of builds |
| `moves_check.py` | Checks each pitch, swing, bunt, quit and mode against what the stat tracker records |
| `boot_check.py` | Checks Fast Reset boots against their HUD: who controls each side, the batter, the pitcher and every fielder |

## Build

Bullpen needs the NoGUI frontend. On macOS:

```bash
cmake -S . -B build-bullpen -G Ninja -DCMAKE_BUILD_TYPE=Release -DENABLE_NOGUI=ON -DENABLE_QT=OFF -DENABLE_VULKAN=OFF -DUSE_MGBA=OFF -DUSE_DISCORD_PRESENCE=OFF -DUSE_RETRO_ACHIEVEMENTS=OFF -DENABLE_ANALYTICS=OFF -DMACOS_CODE_SIGNING=OFF -DSKIP_POSTPROCESS_BUNDLE=ON -DCMAKE_POLICY_VERSION_MINIMUM=3.5
```

```bash
ninja -C build-bullpen dolphin-nogui
```

Run both from the repository root. The binary is `build-bullpen/Binaries/dolphin-emu-nogui`. Bullpen links `Data/Sys` next to it the first time it runs.

## Install

```bash
python3 -m venv Tools/bullpen/.venv
```

```bash
Tools/bullpen/.venv/bin/pip install -e "Tools/bullpen[mcp]"
```

Run both from the repository root. Bullpen's one dependency is [pyrio](https://github.com/ProjectRio/pyrio) 1.1 or later (`projectrio` on PyPI), which makes the HUD files; the `mcp` extra is only for the MCP server.

## Use it from Python

```python
from bullpen import Bullpen, msb, play, hud

path = hud.make_hud("out/hud", innings_selected=3, inning=3, half="top", outs=2,
                    runners="1,3", lead=3)        # or score=(2, 5); home minus away
path = hud.make_hud("out/hud2", innings_selected=3, inning=3, half="top", outs=1,
                    runners="1=Toad(R),3=Mario", batter="Luigi", pitcher="Bowser",
                    tag_set_id=74)                # who is where, under a ranked mode's rules
path = hud.boot_hud("out/hud3", innings_selected=3, inning=3, half="top", outs=2,
                    runners="loaded", lead=4)     # just the situation, no game behind it

with Bullpen(hud=str(path)) as pen:
    msb.wait_for_game_start(pen)
    print(msb.read_state(pen).short())
    print(play.play_step(pen, {"do": "swing", "delay": 38, "middle": True}))
    print(play.finish_game(pen))            # the stat file the tracker wrote
```

`make_hud` plays a game up to the situation, so the box score, each player's stats and the score agree, the way a real game's HUD would. Use it when the test reads those, as a stat file check does when it adds the HUD's totals to the game's.

`boot_hud` writes only the fields the client's HUD loader reads (`MSB_HUDStateLoader.cpp`): teams, positions, the score, the count, the batter and who is on base. There's no box score, no previous event and no hits, and the score sits in the first inning. It takes the same situation arguments, plus `batter` (the batting slot at the plate; the runners are the batters before it). Rosters default to two fixed teams, and `seed` picks 18 other characters at random, for a search that wants other pitchers, fielders and runners. Use it when the test only needs the game to start in that situation: `boot_check`, and the PR #181 scenarios marked `boot=True`.

`Bullpen(video="Metal")` (or `"OGL"`) draws frames, so `pen.screenshot(path)` works. The default `"Null"` runs about 30× real time but draws nothing.

Settings come from environment variables, each with a default:

| Variable | What it sets | Default |
|---|---|---|
| `BULLPEN_BINARY` | The emulator binary | `build-bullpen/Binaries/dolphin-emu-nogui` |
| `BULLPEN_ISO` | The game image | `../game/*.iso` in the Rio workspace |
| `BULLPEN_DTK` | Your mssb-dtk checkout | `../mssb-dtk` |

## Swing timing

`batting.swing(pen, contact_frame, kind=, direction=, aim=, middle=)` picks the frame of the swing
the bat meets the ball on, so a test can send the ball where it wants. It follows the game
(mssb-dtk `batter.c`):

- Contact can only happen on the frame the ball crosses the batter, and only on a hittable frame of
  the swing: 2-10 for a slap, 3-9 for a charge (`hittableFrameInd`). That swing frame is the stat
  file's "Frame of Swing Upon Contact".
- The swing frame picks the horizontal angle range: early frames pull the ball, late ones go the
  other way. `direction` ("pull", "push") is the stick through the swing, read at contact.
- Contact quality comes from where the ball crosses relative to the batter's spot in the box, not
  from timing. `aim` is the `contactQualityAbsolute` to stand for: 100 is dead centre (a perfect),
  lower is toward the plate, higher away. The batter walks the box with the D-pad during the pitch,
  to within half a step (`box_move_speed`); a spot past the batter's reach is clamped.
- `swing` watches `framesUntilBallReachesBatterZ`, the game's own count of frames until the ball
  crosses the batter, and presses one frame early (`PRESS_LATENCY`, measured): pressing on the
  frame it reads `n` puts contact on swing frame `n`. A charge holds A from the windup.

```python
from bullpen import batting, fielding

s = batting.swing(pen, 3, direction="pull", aim=100, middle=True)   # pulled, perfect
print(s.contact_frame, s.contact_type, s.horizontal_angle, s.vertical_angle)
trace = fielding.trace_play(pen)                                     # the live ball, frame by frame
```

Checked on Mario (right-handed) and DK (left-handed), slap and charge, on the batting-practice
pitch and real ones: every frame asked for was the frame the game recorded.

## Pitching, star swings and bunts

`batting.pitch(pen, port, kind)` throws for a human pitcher, from the fielding team's controller, the
way `pitcher.c` reads the pad:

| kind | Input | The stat file says |
|---|---|---|
| `curve` | A | Curve |
| `change-up` | A with the D-pad down | ChangeUp |
| `slider` | A held 16 frames or more, let go early in the windup | Charge, Slider |
| `perfect` | A held, let go in the windup's last 15 frames | Charge, Perfect |
| `over-charged` | A held through the release (the game throws a slider at a random charge) | Charge, Slider |
| `star` | A with R held | Star Pitch 1 |
| `charged star` | A with R, A held through the release | Charge, Charged Captain Star, Star Pitch 1 |

`curve="left"` or `"right"` bends the pitch in flight. It returns at the release, so the batter can
still swing, with what the game threw and the team's stars, and raises if the game threw a
different pitch. Star pitches need star skills on, stars and pitcher stamina.

`batting.swing(..., star=True)` holds R as the swing starts, which makes it a star swing; the stars
go at contact. `batting.bunt(pen)` shows the bunt from the windup (B for 8 frames) and keeps it out
until the ball meets the bat or passes; `pull_back=True` lets go while the ball is still more than
15 frames out, as a CPU batter does when it fakes a bunt. The pitch then counts as taken.

```python
p = hud.make_hud("out/two", innings_selected=3, inning=1, half="top", outs=0, lead=0,
                 away_player="Bullpen", home_player="Bullpen2", star_skills=True, home_stars=5)
with Bullpen(hud=str(p)) as pen:
    msb.wait_for_game_start(pen); msb.wait_for_pitch_ready(pen)
    batting.pitch(pen, 1, "perfect")        # controller 2 pitches
    batting.bunt(pen, port=0)                # controller 1 bunts it
```

`play_step` takes them too: `{"do": "bunt"}`, `{"do": "swing", "star": true}`, and, when the
human's team is in the field, `{"pitch": "slider", "curve": "left"}`.

## Menus, pausing and quitting

Without a HUD the client's Boot to Main code boots to the main menu. `menus.start_exhibition(pen)`
presses A through captain select, teammates, CPU level and the rest, so controller 1 plays the CPU
with the menus' defaults (about 1,800 frames). `menus.enter_mode(pen, "toy field")` does the same
for Toy Field, `"minigames"` and `"practice"`. Challenge stops on its map and isn't driven yet.

In any game, HUD-booted or not, `menus.pause(pen, port)` pauses from a human team's controller and
`menus.quit_to_main_menu(pen, port)` takes Return to Main Menu and Yes, as a player quits. It returns
the stat files the quit wrote: Rio writes `quit.*` and the normal files. That makes stat files
quick to collect: play a few pitches, then quit.

- The game only pauses between pitches, before the windup, and not while a model is still
  loading, which is often true for a few frames after the pitcher is set. `pause` presses START
  until it takes.
- Menus ignore input while they open, so the helpers steer by the game's own cursors
  (`pauseControl.cursor`, the menus REL's `menuCursors`) and check where they landed.
- The fielding team's pause menu has Swap Positions; the batting team's doesn't.
- The menus REL is loaded in the game REL's slot, so its symbols move. `symbols.rel_sections(pen)`
  reads each loaded REL's sections from the game's module list, and `symbols.lookup(name, pen=pen)`
  gives REL symbols their live address.

## Check the moves

```bash
Tools/bullpen/.venv/bin/python -m bullpen.moves_check --out bullpen-moves
```

Run from the repository root. It checks every pitch kind, star swings, bunts, Quitter Team for each
side quitting while batting and fielding (checklist s13), and that Toy Field, minigames and
Practice write no stat files (s17), each against the stat file, in about a minute and a half.

## Fielding traces

`fielding.trace_play(pen)` steps the live ball one frame at a time from contact until the play is
over, reading the ball (place, velocity, state, the current throw) and all nine fielders (place,
hitbox, lockout, speed, jump and dive state, catch animation, bobble) each frame. Each throw is also
recorded on the frame it's made: thrower and receiver, where it left the hand, its speed and angle
(with the release frame's air resistance and gravity taken back off), the game's own frame estimate,
the throw logic (`throwSpeedType`, chemistry, flicked) and the catch height the angle search aimed
for. Struct layouts are mssb-dtk's (`fielder_types.h`, `UnknownHomes_Game.h`).

## Human against human, fielded well

Give `make_hud` a name for both players (`away_player="Bullpen", home_player="Bullpen2"`) and both
teams are human: controller 1 (port 0) has the away team and controller 2 (port 1) the home team.
Bullpen then plays both sides: `batting.pitch(pen, port)` throws a plain pitch for the team in the
field, `batting.swing(..., port=)` bats, and `fielding.trace_play(pen, driver=GoodFielder(port))`
fields with the other controller.

`GoodFielder` steers whichever fielder the game has selected, every frame, from the game's own
predicted flight (`g_Ball.physicsSubstruct.futureCoordsAndDist`) and the game's rules
(`fielder.c`):

- **Auto-run handover.** For the first 180 frames the game runs the selected fielder at the ball
  itself. It hands over to the stick only when the stick points within 67.5 degrees of that run,
  or when B is held with the stick pushed.
- **Sprint.** B starts a sprint on its third press, each within 15 frames of the last. Speed then
  jumps to jogging speed and climbs to 1.4 times with more presses. A sprinting fielder can't stop
  by letting go of the stick: the sprint runs on for 15 frames after the last press and slows over
  20 more.
- **Catches.** A standing catch needs the ball, within the next 12 frames, inside the catch radius,
  below the catch height and coming at the fielder: within 90 degrees of head on. A fielder level
  with the ball, or behind it, doesn't catch it. So the driver stands on the ball's path just past
  the first point it can reach in time.
- **A.** One button for both: the game dives if its dive search finds a catch, and jumps otherwise.
  A fly ball is dived for only in its last 45 frames in the air.

It records pyrio's plan for every position one frame after contact (`geometry.find_catch` on the
same flight), what it pressed, and the catch, to compare. It works only while the selected fielder
is the one that can make the play: the game switches the selection itself.

**Holding the ball.** `GoodFielder(port, throw_to="FIRST", hold_until=fielding.runner_touched(3, 4))`
keeps the ball after fielding it until the runner from third touches home, then throws. While it
holds, `hold_stick=(dx, dz)` walks the fielder that way. Use it to step out of a runner's path:
a runner who reaches the fielder holding the ball is tagged out.

**A whole at-bat, both sides.** A plan step `{"do": "at_bat", ...}` plays one pitch with Bullpen
on both controllers. The fielding team's controller pitches (`"pitch"`), the batting team's swings
(`"swing"`, batting.swing's arguments) or bunts (`"bunt"`), and a GoodFielder fields (`"field"`,
its arguments, with `"hold": "runner 3 home"`). It works in either half, with a slap or a charge:
a charge holds A from the windup, so `batting.pitch(..., on_windup=)` starts it before the pitch
returns at the release. Builds with Boot To
Match from ProjectRio-Modding e2d0cf6 on have the HUD's outs on the board from the load, so the
first pitch after a Fast Reset boot can come at once. Older builds put the outs on 180 frames
after the start and skip them if a pitch comes first: on those, give the first pitch
`"wait": 200`.

Prefer this to playing the CPU. Against the CPU only the swing is ours and a play has to be
searched for; with both sides driven, the play is set up.

A frame can end with the CPU's data translation off (in an interrupt handler, say), where
`0x80...` isn't mapped. The client's server then reads and writes the game's RAM at its physical
address, for memory commands and for a run's watches and conditions alike, so a traced play
doesn't fail partway (a charge-swing play in testing hit one). The Python client also retries
memory commands at the physical address, for builds from before that.

## Use it from an agent (MCP)

With Bullpen installed as above:

```bash
claude mcp add bullpen -- "$PWD/Tools/bullpen/.venv/bin/python" -m bullpen.mcp_server
```

Run it from the repository root.

The tools:
- `bullpen_start` and `bullpen_stop`
- `bullpen_state`, `bullpen_run`, `bullpen_read` and `bullpen_write`
- `bullpen_press`, `bullpen_pad_script` and `bullpen_play_step`
- `bullpen_swing` (with `pitch_from`/`pitch_kind` for a human pitcher, `star` for a star swing), `bullpen_throw`, `bullpen_bunt` and `bullpen_pitch`
- `bullpen_trace_play` (with `field_with` to field for a human team), `bullpen_fielders` and `bullpen_ball`
- `bullpen_screenshot`, `bullpen_save_state` and `bullpen_load_state`
- `bullpen_finish_game` and `bullpen_stat_file`
- `bullpen_start_exhibition`, `bullpen_enter_mode`, `bullpen_pause`, `bullpen_pause_select` and `bullpen_quit`
- `bullpen_make_hud`, `bullpen_symbol` and `bullpen_logs`

The server's instructions describe the workflow.

## Test PR #181

```bash
Tools/bullpen/.venv/bin/python -m bullpen.pr181 --binary base=build-base/Binaries/dolphin-emu-nogui --binary pr=build-bullpen/Binaries/dolphin-emu-nogui --out bullpen-pr181
```

Each scenario:
1. boots a HUD in the top of the last inning with the home team ahead, so the play ends the game or leads to its end
2. finds inputs for the play in a throwaway emulator, or, with Bullpen on both teams, sets it up (`forced_third_out_bases_loaded`)
3. replays those inputs from a fresh boot on each build
4. checks the stat files

## Check a boot

Run this on any change to Boot To Match, the HUD loader or the boot payload:

```bash
Tools/bullpen/.venv/bin/python -m bullpen.boot_check --binary build-bullpen/Binaries/dolphin-emu-nogui --out bullpen-boot
```

It boots six HUDs: the top and the bottom half, with the human away, home, or against a second human. Each plays through the boot half into the next. At every pitch it checks these against the HUD:
- who pitches (the CPU with no input, or controller 1 or 2 on A) and whether the CPU bats
- the batter and the pitcher
- the character at each fielding position, in the game logic (`g_Fielders`) and in the models on the field

The match load picks the fielders' models separately from the game logic, so the logic can be right while the wrong team stands on the field. A check of who pitches, or of the logic alone, misses that.

## What to know

- **Bottom-half boots need the fixed Boot To Match.** Clients from before ProjectRio-Modding#21 boot a bottom-half CPU game with the pitchers' control backwards, in that half and every one after. Clients with #21 but not its follow-up put the home team's models in the field for the boot half. On those builds, boot the top half with 2 outs and take strike three.
- **Set up the play, don't search for it.** `make_hud` takes the exact score (`score`, `lead`), who is at the plate, on the mound and on base (`batter`, `pitcher`, `runners="1=Toad(R)"`), rosters, stadium and game mode (`tag_set_id`, which the lobby must match). Star meters and star chances are off unless asked for, since a star chance changes what the CPU does. Each HUD folder also gets the seed and the simulated game's play-by-play (`seed.txt`, `plays.txt`). A step with `"middle": true` makes the CPU throw the game's batting-practice pitch, straight down the middle with no pickoff. Then contact comes 35-44 frames after the release for any pitcher, and a take is a strike. `"pickoff"` makes the CPU throw over. When the human's team is in the field, every step pitches (A on controller 1, aimed with `"pitch_stick"`), so games run through every half and extra innings.
- **Searches and recordings run in parallel.** `play.find_step` splits the candidates over several throwaway emulators (`BULLPEN_WORKERS`, half the cores by default), and `pr181` records each build at the same time.
- **Older builds log 0 outs in a HUD-loaded game's first event.** Before ProjectRio-Modding e2d0cf6, Boot To Match put the outs on 180 frames after the start, after the stat tracker had logged the first event. Builds with it log the HUD's outs.
- **Load states only for searching.** Loading a state confuses the stat tracker, which doesn't follow it. `play.find_step` searches in a throwaway emulator, and `play.record` replays the found inputs from a fresh boot.
- **Game-ending plays replay.** With 2 outs, the game replays a game-ending strikeout. The replay loads the state saved at the pitch's windup, so the box score drops back for about 300 frames, and the stat tracker waits that out (`g_Stats.replayInd`, 0x8088A81A).
- **Nothing is uploaded.** Games against the CPU are never submitted, and Bullpen's user folder has no tag set.
- **Collect stat files by finishing the game or by quitting** (`menus.quit_to_main_menu`). A quit game's files say who quit (Quitter Team).
