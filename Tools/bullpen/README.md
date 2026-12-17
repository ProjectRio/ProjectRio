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
| `hud.py` | Makes scenario HUDs: `make_hud` plays a game up to the situation with [pyrio](https://github.com/ProjectRio/pyrio)'s `pyrio.synthetic`; `boot_hud` writes just the situation |
| `statfile.py` | Reads and summarizes stat files |
| `symbols.py` | Looks up mssb-dtk symbols and gives their address in the running game |
| `mcp_server.py` | The MCP server: one emulator kept between calls, for agents |
| `pr181.py` | Tests for ProjectRio PR #181's stat tracker fixes, on any number of builds |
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
- **A HUD-loaded game's first event logs 0 outs.** The out count reaches memory only when the first pitch starts.
- **Load states only for searching.** Loading a state confuses the stat tracker, which doesn't follow it. `play.find_step` searches in a throwaway emulator, and `play.record` replays the found inputs from a fresh boot.
- **Game-ending plays replay.** With 2 outs, the game replays a game-ending strikeout. The replay loads the state saved at the pitch's windup, so the box score drops back for about 300 frames, and the stat tracker waits that out (`g_Stats.replayInd`, 0x8088A81A).
- **Nothing is uploaded.** Games against the CPU are never submitted, and Bullpen's user folder has no tag set.
- **The pause menu's Return to Main Menu can't be selected** in these games. Collect stat files by finishing the game.
