"""What Bullpen knows about Mario Superstar Baseball (GYQE01): addresses, enums and at-bat helpers.

Addresses come from Source/Core/Core/MSB_StatTracker.h and from mssb-dtk, where the game REL's
.bss is mapped at 0x808610E0 (tools/cvt_rel_addr_to_mapped_addr.py). Struct offsets are from
mssb-dtk include/game/UnknownHomes_Game.h.
"""

from __future__ import annotations

from dataclasses import dataclass, asdict

from .client import Bullpen, BullpenError

REL_BSS = 0x808610E0

# Globals in the game REL (mssb-dtk config/GYQE01/game/symbols.txt)
G_RUNNERS = REL_BSS + 0x2DD38   # InMemRunnerType[4], 0x154 each; [0] is the batter
G_BATTER = REL_BSS + 0x2F830    # InMemBatterType
G_PITCHER = REL_BSS + 0x2F8E0   # InMemPitcherType
G_GAMELOGIC = REL_BSS + 0x318AC
G_AILOGIC = REL_BSS + 0x31A04

RUNNER_SIZE = 0x154


class A:
    """Single addresses, named as in MSB_StatTracker.h where it has them."""
    LoadedRel = 0x800E877C             # u16: 4 main menu, 5 in game
    GameControlStateCurr = 0x80892AAA
    EndOfGameFlag = 0x80892AB3
    GameHasStarted = 0x80892AB5
    IsPaused = 0x80895F45
    PitchThrown = 0x8088A81B           # 1 from windup until the pitch (or steal) is over
    ContactResult = 0x808926B3         # BALL_RESULT_TYPE, s8
    ContactMade = 0x808909A1
    FinalResult = 0x80893BAA           # AT_BAT_RESULT
    NumOutsDuringPlay = 0x808938AD       # set at the out; cleared with LiveBallReason when the next at bat starts
    LiveBallReason = 0x80892857        # g_FieldingLogic.liveBallReason: 0 none, 1 pickoff, 2 steal
    AIPickoffInd = 0x80892B36          # g_AiLogic.aIPitcherPickOffInd: the CPU pitcher throws over this pitch
    Inning = 0x808928A3
    HalfInning = 0x8089294D            # 0 top, 1 bottom
    Balls = 0x8089296F
    Strikes = 0x8089296B
    Outs = 0x80892973
    AwayScore = 0x808928A4             # u16
    HomeScore = 0x808928CA             # u16
    InningsSelected = 0x8089294A
    BattingTeam = 0x80892990           # u32 team index (0 = player 1's team)
    FieldingTeam = 0x80892994
    Player1Port = 0x800E874C
    Player2Port = 0x800E874D
    TeamIsCPU = G_GAMELOGIC + 0x13E    # u8[2] by team
    PitcherAIInd = G_GAMELOGIC + 0x140  # u8[2], indexed by which side bats (see pitcher.c)
    PitcherActionState = G_PITCHER + 0x13E
    PitcherAIInd_Current = G_PITCHER + 0x13F  # who pitches this pitch: 1 the CPU, 0 a controller
    BatterAIInd_Current = G_BATTER + 0x78     # g_Batter.aiControlledInd: 1 the CPU bats
    AIPitchDownTheMiddle = G_AILOGIC + 0x54   # the CPU pitches straight down the middle (practice mode)
    AIFrameToBeginPitch = G_AILOGIC + 0x40    # s16: the CPU starts its windup on this pre-pitch frame
    PitcherStateFrames = G_PITCHER + 0x120  # s16
    RunnerRosterLoc = 0x8088EEF9       # + RUNNER_SIZE * base
    RunnerCurrentBase = 0x8088EF3D
    RunnerOutType = 0x8088EF44
    RunnerStealing = 0x8088EF66


GAME_CONTROL_STATE = {
    0x0: "DEFAULT", 0x1: "AT_BAT", 0x2: "LIVE_BALL", 0x3: "INNING_TRANSITION", 0x4: "LOAD_GAME",
    0x5: "GAME_START_MOVIE", 0x7: "TRANSITION_PREPARE_NEXT_PLAY", 0x8: "TRANSITION",
    0x9: "END_OF_GAME", 0xB: "PAUSED", 0xD: "HOW_TO_PLAY_SCREEN", 0xE: "MVP_END_GAME_SCREEN",
    0x13: "HOME_RUN_END", 0x14: "HOME_RUN_LAP", 0x15: "POST_REPLAY_BATTER_CELEBRATION",
    0x16: "STAR_CHANCE_VS_SCREEN",
}
PITCHER_ACTION_STATE = {
    0: "TRANSITION", 1: "PRE_PITCH", 2: "WINDUP", 3: "IN_AIR", 4: "NO_CONTACT", 5: "HIT",
    6: "POST_HIT", 7: "HIT_BY_PITCH",
}
AT_BAT_RESULT = {
    0: "NONE", 1: "STRIKEOUT", 2: "WALK", 3: "HIT_BY_PITCH", 4: "OUT", 5: "CAUGHT_LINE_DRIVE",
    6: "CAUGHT", 7: "SINGLE", 8: "DOUBLE", 9: "TRIPLE", 10: "HOME_RUN", 11: "ERROR",
    12: "FIELDERS_CHOICE",
}
BALL_RESULT = {-1: "FOUL", 0: "IN_AIR", 1: "LANDED", 2: "FIELDED", 3: "CAUGHT"}
OUT_TYPE = {0: "NONE", 1: "CAUGHT", 2: "FORCE", 3: "TAG", 4: "WHILE_TAGGING_UP"}

AT_BAT, LIVE_BALL, TRANSITION, END_OF_GAME, MVP = 0x1, 0x2, 0x8, 0x9, 0xE
PRE_PITCH, WINDUP, IN_AIR = 1, 2, 3


def cond(addr: int, value: int, op: str = "==", size: int = 1) -> dict:
    return {"addr": addr, "size": size, "op": op, "value": value}


@dataclass
class Runner:
    base: int          # base the runner started the play on (0 = batter)
    roster_loc: int
    current_base: int
    out_type: str
    stealing: int


@dataclass
class GameState:
    frame: int
    in_game: bool
    control_state: str
    pitcher_state: str
    inning: int
    half: str
    outs: int
    balls: int
    strikes: int
    away_score: int
    home_score: int
    innings_selected: int
    game_started: bool
    end_of_game_flag: bool
    pitch_thrown: bool
    contact_result: str
    final_result: str
    outs_during_play: int
    batting_team: int
    team_is_cpu: list
    runners: list

    def short(self) -> str:
        bases = "".join(str(r["base"]) if isinstance(r, dict) else str(r.base) for r in self.runners
                        if (r["base"] if isinstance(r, dict) else r.base) > 0) or "-"
        return (f"{'Top' if self.half == 'top' else 'Bot'} {self.inning} | {self.away_score}-"
                f"{self.home_score} | {self.outs} out, {self.balls}-{self.strikes} | on: {bases} | "
                f"{self.control_state}/{self.pitcher_state} | result {self.final_result}")

    def to_dict(self) -> dict:
        return asdict(self)


def read_state(pen: Bullpen) -> GameState:
    """One snapshot of the game, read while the emulator is paused."""
    r = pen.read
    in_game = r(A.LoadedRel, 2) == 5
    runners = []
    for base in range(4):
        roster = r(A.RunnerRosterLoc + RUNNER_SIZE * base)
        if roster == 0xFF:
            continue
        runners.append(Runner(
            base=base, roster_loc=roster,
            current_base=r(A.RunnerCurrentBase + RUNNER_SIZE * base),
            out_type=OUT_TYPE.get(r(A.RunnerOutType + RUNNER_SIZE * base), "?"),
            stealing=r(A.RunnerStealing + RUNNER_SIZE * base)))
    contact = r(A.ContactResult, type="s8")
    return GameState(
        frame=pen.status()["frame"],
        in_game=in_game,
        control_state=GAME_CONTROL_STATE.get(r(A.GameControlStateCurr), "?"),
        pitcher_state=PITCHER_ACTION_STATE.get(r(A.PitcherActionState), "?"),
        inning=r(A.Inning), half="bottom" if r(A.HalfInning) else "top",
        outs=r(A.Outs), balls=r(A.Balls), strikes=r(A.Strikes),
        away_score=r(A.AwayScore, 2), home_score=r(A.HomeScore, 2),
        innings_selected=r(A.InningsSelected),
        game_started=bool(r(A.GameHasStarted)), end_of_game_flag=bool(r(A.EndOfGameFlag)),
        pitch_thrown=bool(r(A.PitchThrown)),
        contact_result=BALL_RESULT.get(contact, str(contact)),
        final_result=AT_BAT_RESULT.get(r(A.FinalResult), "?"),
        outs_during_play=r(A.NumOutsDuringPlay),
        batting_team=r(A.BattingTeam, 4),
        team_is_cpu=r(A.TeamIsCPU, count=2),
        runners=[asdict(x) for x in runners],
    )


# ---- At-bat helpers. Each runs the emulator and leaves it paused. ----

def wait_for_game_start(pen: Bullpen, max_frames: int = 6000) -> dict:
    r = pen.run(until=[cond(A.GameHasStarted, 1)], frames=max_frames)
    if not r["matched"]:
        raise BullpenError("the game never reached its first at bat")
    return r


def wait_for_pitch_ready(pen: Bullpen, max_frames: int = 4000) -> dict:
    """Until the pitcher stands ready on the mound for the next pitch (or the game ends)."""
    return pen.run(until=[cond(A.PitcherActionState, PRE_PITCH), cond(A.GameControlStateCurr, AT_BAT)],
                   mode="all", frames=max_frames)


def wait_for_windup(pen: Bullpen, max_frames: int = 2000) -> dict:
    return pen.run(until=[cond(A.PitcherActionState, WINDUP)], frames=max_frames)


def wait_for_release(pen: Bullpen, max_frames: int = 600) -> dict:
    return pen.run(until=[cond(A.PitcherActionState, IN_AIR)], frames=max_frames)


def wait_for_pitch_over(pen: Bullpen, max_frames: int = 6000) -> dict:
    """Until the play is over: the pitcher is back on the mound, or the game has ended."""
    r = pen.run(until=[cond(A.PitchThrown, 0)], frames=max_frames)
    return pen.run(until=[
        cond(A.GameControlStateCurr, END_OF_GAME), cond(A.GameControlStateCurr, MVP),
        cond(A.PitcherActionState, PRE_PITCH),
    ], frames=max_frames)


def take_pitch(pen: Bullpen) -> GameState:
    """Let one pitch go by without swinging."""
    wait_for_pitch_ready(pen)
    wait_for_windup(pen)
    wait_for_pitch_over(pen)
    return read_state(pen)


def swing(pen: Bullpen, port: int = 0, frames_after_release: int = 20, stick=None,
          button: str = "A") -> GameState:
    """Swing (A, or B to bunt) a set number of frames after the pitch leaves the hand."""
    wait_for_pitch_ready(pen)
    wait_for_release(pen)
    if frames_after_release > 0:
        pen.run(frames=frames_after_release)
    pen.press(port, [button], frames=3, stick=stick)
    wait_for_pitch_over(pen)
    return read_state(pen)


def steal(pen: Bullpen, port: int = 0) -> None:
    """Send every runner (Y with the stick neutral) once the windup starts."""
    wait_for_pitch_ready(pen)
    wait_for_windup(pen)
    pen.press(port, ["Y"], frames=3)
