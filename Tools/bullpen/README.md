# Bullpen

Bullpen runs the Project Rio client headless and lets a script or an agent control it. It can:
- boot straight into any game situation, using a HUD file and the Fast Reset boot code
- run the game a set number of frames, or until memory conditions hold
- read and write memory
- press buttons on any controller
- take screenshots and save states
- read the stat files the client's tracker writes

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
| `batting.py` | Swings so contact lands on the swing frame you pick, aiming the batter in the box for a contact quality |
| `fielding.py` | Reads the fielders, the ball and throws, and traces a play frame by frame |
| `hud.py` | Makes scenario HUDs with [pyrio](https://github.com/ProjectRio/pyrio)'s `pyrio.synthetic` |
| `statfile.py` | Reads and summarizes stat files |
| `symbols.py` | Looks up mssb-dtk symbols and gives their address in the running game |
| `mcp_server.py` | The MCP server: one emulator kept between calls, for agents |
| `pr181.py` | Tests for ProjectRio PR #181's stat tracker fixes, on any number of builds |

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

with Bullpen(hud=str(path)) as pen:
    msb.wait_for_game_start(pen)
    print(msb.read_state(pen).short())
    print(play.play_step(pen, {"do": "swing", "delay": 38, "middle": True}))
    print(play.finish_game(pen))            # the stat file the tracker wrote
```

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

Memory reads retry at the physical address when the CPU stopped with address translation off (an
interrupt handler, say), where `0x80...` isn't mapped.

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
- `bullpen_swing` (with `pitch_from` for a human pitcher) and `bullpen_pitch`
- `bullpen_trace_play` (with `field_with` to field for a human team), `bullpen_fielders` and `bullpen_ball`
- `bullpen_screenshot`, `bullpen_save_state` and `bullpen_load_state`
- `bullpen_finish_game` and `bullpen_stat_file`
- `bullpen_make_hud`, `bullpen_symbol` and `bullpen_logs`

The server's instructions describe the workflow.

## Test PR #181

```bash
Tools/bullpen/.venv/bin/python -m bullpen.pr181 --binary base=build-base/Binaries/dolphin-emu-nogui --binary pr=build-bullpen/Binaries/dolphin-emu-nogui --out bullpen-pr181
```

Each scenario:
1. boots a HUD in the top of the last inning with the CPU home team ahead, so the play ends the game or leads to its end
2. finds inputs for the play in a throwaway emulator
3. replays those inputs from a fresh boot on each build
4. checks the stat files

## What to know

- **Bottom-half CPU boots need the fixed Boot To Match.** Clients from before ProjectRio-Modding's bottom-half fix boot a bottom-half CPU game with the pitchers' control backwards, in that half and every one after. On those builds, boot the top half with 2 outs and take strike three.
- **Set up the play, don't search for it.** `make_hud` takes the exact score (`score`, `lead`), who is at the plate, on the mound and on base (`batter`, `pitcher`, `runners="1=Toad(R)"`), rosters, stadium and game mode (`tag_set_id`, which the lobby must match). Star meters and star chances are off unless asked for, since a star chance changes what the CPU does. Each HUD folder also gets the seed and the simulated game's play-by-play (`seed.txt`, `plays.txt`). A step with `"middle": true` makes the CPU throw the game's batting-practice pitch, straight down the middle with no pickoff. Then contact comes 35-44 frames after the release for any pitcher, and a take is a strike. `"pickoff"` makes the CPU throw over. When the human's team is in the field, every step pitches (A on controller 1, aimed with `"pitch_stick"`), so games run through every half and extra innings.
- **Searches and recordings run in parallel.** `play.find_step` splits the candidates over several throwaway emulators (`BULLPEN_WORKERS`, half the cores by default), and `pr181` records each build at the same time.
- **A HUD-loaded game's first event logs 0 outs.** The out count reaches memory only when the first pitch starts.
- **Load states only for searching.** Loading a state confuses the stat tracker, which doesn't follow it. `play.find_step` searches in a throwaway emulator, and `play.record` replays the found inputs from a fresh boot.
- **Game-ending plays replay.** With 2 outs, the game replays a game-ending strikeout. The replay loads the state saved at the pitch's windup, so the box score drops back for about 300 frames, and the stat tracker waits that out (`g_Stats.replayInd`, 0x8088A81A).
- **Nothing is uploaded.** Games against the CPU are never submitted, and Bullpen's user folder has no tag set.
- **The pause menu's Return to Main Menu can't be selected** in these games. Collect stat files by finishing the game.
