"""Fielders, the ball and throws, read from the game's memory, and a frame-by-frame trace of a play.

Struct layouts are mssb-dtk's: InMemFielder (include/game/fielding/fielder_types.h), InMemBallType
(include/game/UnknownHomes_Game.h) and g_FieldingLogic_s (fielder_types.h). g_Fielders is indexed by
position: 0 pitcher, 1 catcher, 2 first, 3 second, 4 third, 5 shortstop, 6 left, 7 center, 8 right.
Coordinates are the game's: x toward first base, y up, z from home toward second.
"""

from __future__ import annotations

import math
import struct
from dataclasses import asdict, dataclass, field

from . import msb
from .client import Bullpen, BullpenError
from .msb import REL_BSS, A, cond

G_FIELDERS = REL_BSS + 0x2E288        # InMemFielder[9]
FIELDER_SIZE = 0x268
G_BALL = REL_BSS + 0x2FA58            # InMemBallType
G_FIELDING_LOGIC = REL_BSS + 0x31670  # g_FieldingLogic_s, 0x150 bytes

POSITIONS = ("P", "C", "1B", "2B", "3B", "SS", "LF", "CF", "RF")
BALL_STATE = {0: "HIT", 1: "HELD", 2: "THROWN", 3: "LOOSE"}
FIELDER_ACTION = {0: "NONE", 2: "DIVE", 3: "WALL_JUMP"}  # InMemFielder.action; jumps are is_jump
COVER_LOCATION = {-1: "NONE", 0: "HOME", 1: "FIRST", 2: "SECOND", 3: "THIRD", 4: "MOUND",
                  5: "MOUND_CUTOFF", 6: "CUTOFF", 8: "HOLD"}

# The ball's gravity and air resistance in flight (lbl_3_data_45FC; g_Ball.airResistance = 40)
GRAVITY = 0.00275
AIR = 1 - 40 / 10000


def _f(buf: bytes, off: int, n: int = 1):
    v = struct.unpack_from(f">{n}f", buf, off)
    return list(v) if n > 1 else v[0]


def _h(buf: bytes, off: int, n: int = 1):
    v = struct.unpack_from(f">{n}h", buf, off)
    return list(v) if n > 1 else v[0]


def _b(buf: bytes, off: int) -> int:
    return buf[off]


def _sb(buf: bytes, off: int) -> int:
    return struct.unpack_from(">b", buf, off)[0]


@dataclass
class Fielder:
    position: str
    char_id: int
    roster_loc: int
    pos: list
    hitbox: list
    """InMemFielder.hitbox: [0] catch radius, [1] pickup radius, [2] centred catch radius, [3] catch
    height, [4]/[5] animation zone widths, [6] runner contact height, [7] dive range, [8] line-drive
    dive height."""
    lockout: int
    locked_out: bool
    ai: bool
    speed: int
    weight: int
    arm: int
    super_jump: bool
    velocity: float
    """currentVelocity: ground speed this frame."""
    jump_y: float
    is_jump: bool
    jump_count_up: int
    action: str
    action_y_offset: float
    running_catch: bool
    catch_animation: int
    catch_centre: int
    """catchCentreRightLeftOfBody: 0 centred."""
    catch_fast_ball: bool
    bobble: int
    frames_to_auto_location: int
    """numFramesToGetToAutoLocation: what the thrower's angle search waits for when thrown to."""

    @property
    def height(self) -> float:
        """How high the fielder's feet are: the jump's lift (jump_y) on top of pos.y."""
        return self.pos[1] + self.jump_y


def _fielder(i: int, b: bytes) -> Fielder:
    return Fielder(
        position=POSITIONS[i], char_id=_h(b, 0x17A), roster_loc=_h(b, 0x178),
        pos=_f(b, 0x000, 3), hitbox=_f(b, 0x0E8, 9),
        lockout=_b(b, 0x1D2), locked_out=bool(_b(b, 0x1E2)), ai=bool(_b(b, 0x1C5)),
        speed=_b(b, 0x1D0), weight=_b(b, 0x1C9), arm=_b(b, 0x1CE), super_jump=bool(_b(b, 0x1CC)),
        velocity=_f(b, 0x050), jump_y=_f(b, 0x15C), is_jump=bool(_b(b, 0x203)),
        jump_count_up=_b(b, 0x204), action=FIELDER_ACTION.get(_b(b, 0x259), str(_b(b, 0x259))),
        action_y_offset=_f(b, 0x00C), running_catch=bool(_b(b, 0x260)),
        catch_animation=_b(b, 0x252), catch_centre=_b(b, 0x254), catch_fast_ball=bool(_b(b, 0x255)),
        bobble=_b(b, 0x258), frames_to_auto_location=_h(b, 0x17E),
    )


def read_fielders(pen: Bullpen) -> list[Fielder]:
    """All nine fielders, by position, in one read."""
    buf = pen.read_bytes(G_FIELDERS, 9 * FIELDER_SIZE)
    return [_fielder(i, buf[i * FIELDER_SIZE:(i + 1) * FIELDER_SIZE]) for i in range(9)]


@dataclass
class Ball:
    pos: list
    velocity: list
    state: str
    contact_result: str
    frames_since_hit: int
    frames_until_lands: int
    max_y: float
    energy: float
    hard_hit: bool
    """inAirOrBefore2ndBounceOrLowBallEnergy: the bobble table's hard-hit flag."""
    fielder_with_ball: int
    throws: int
    throwing_fielder: int
    fielder_thrown_to: int
    throw_target: list
    throw_destination: list
    throw_start: list
    throw_distance: float
    throw_frames: int
    """framesUntilThrowReachesDest: the thrower's own estimate (600 when it lands short)."""
    frames_since_throw: int
    throw_hit_ground: bool


def read_ball(pen: Bullpen) -> Ball:
    head = pen.read_bytes(G_BALL, 0xC)
    velo = pen.read_bytes(G_BALL + 0x318, 0xC)
    b = pen.read_bytes(G_BALL + 0x19D4, 0x1BF8 - 0x19D4)
    o = -0x19D4
    contact = _h(b, o + 0x1B7A)
    return Ball(
        pos=_f(head, 0, 3), velocity=_f(velo, 0, 3),
        state=BALL_STATE.get(_b(b, o + 0x1BC9), str(_b(b, o + 0x1BC9))),
        contact_result=msb.BALL_RESULT.get(contact, str(contact)),
        frames_since_hit=_h(b, o + 0x1B66), frames_until_lands=_h(b, o + 0x1B60),
        max_y=_f(b, o + 0x19D4), energy=_f(b, o + 0x1A58), hard_hit=bool(_b(b, o + 0x1BE5)),
        fielder_with_ball=_h(b, o + 0x1B78), throws=_b(b, o + 0x1BD9),
        throwing_fielder=_h(b, o + 0x1B94), fielder_thrown_to=_h(b, o + 0x1B8A),
        throw_target=_f(b, o + 0x19F8, 2), throw_destination=_f(b, o + 0x19EC, 3),
        throw_start=_f(b, o + 0x1A34, 2), throw_distance=_f(b, o + 0x1A4C),
        throw_frames=_h(b, o + 0x1B62), frames_since_throw=_h(b, o + 0x1B6C),
        throw_hit_ground=bool(_b(b, o + 0x1BC2)),
    )


@dataclass
class ThrowLogic:
    location_thrown_to: str
    assigned_fielders: list
    """fielderAssignedLocationIndex: the fielder covering home, first, second, third and the mound."""
    speed_type: int
    """throwSpeedType: 3 a normal throw, lower faster (0 1.3x, 1 1.2x, 2 1.1x), higher softer
    (4-6 0.9x-0.7x, 7 a lob, 8 a high toss, 9 a flat 0.55). Read on a Throw, it's after the
    game's chemistry and flick steps, which change it in place."""
    chemistry: int
    smash0_normal1: int
    """smash0_normalThrow1: 0 a flicked throw (the stick swung to the base just after A)."""
    windup_counter: int
    speed_increase: bool


def read_throw_logic(pen: Bullpen) -> ThrowLogic:
    b = pen.read_bytes(G_FIELDING_LOGIC, 0x150)
    loc = _h(b, 0xC4)
    return ThrowLogic(
        location_thrown_to=COVER_LOCATION.get(loc, str(loc)), assigned_fielders=_h(b, 0xD0, 5),
        speed_type=_b(b, 0x106), chemistry=_b(b, 0x13E), smash0_normal1=_b(b, 0x12D),
        windup_counter=_h(b, 0xE6), speed_increase=bool(_b(b, 0x10B)),
    )


@dataclass
class Throw:
    """A throw, read on the frame it was made."""
    frame: int
    """Frames after contact."""
    thrower: Fielder
    receiver: Fielder | None
    logic: ThrowLogic
    ball: Ball
    release_at: list
    """Where the ball left the hand: throwStartingLocation, at the height the ball was before the
    game moved it one frame."""
    aimed_catch_height: float
    """The catch height (hitbox[3]) the game's angle search aimed under: that of
    g_Fielders[fielderAssignedLocationIndex[locationThrownTo]]. For a throw to the cutoff
    (location 6) that index is read past the end of the five-entry array, so it isn't the
    cutoff man's."""
    speed: float
    """The release speed, from the ball's velocity with that frame's air resistance and gravity
    taken back off (the game moves a throw one frame as it releases it)."""
    angle: float
    """Radians above level, likewise."""


def _release(ball: Ball) -> tuple[float, float]:
    vx, vy, vz = ball.velocity
    ground = math.hypot(vx, vz) / AIR
    rise = vy / AIR + GRAVITY
    return math.hypot(ground, rise), math.atan2(rise, ground)


@dataclass
class Frame:
    frame: int
    ball: Ball
    fielders: list[Fielder]


@dataclass
class PlayTrace:
    frames: list[Frame] = field(default_factory=list)
    throws: list[Throw] = field(default_factory=list)

    def to_dict(self, every: int = 1) -> dict:
        """As plain data; every=n keeps one frame in n (throws are always kept)."""
        return {"frames": [asdict(f) for f in self.frames[::every]],
                "throws": [asdict(t) for t in self.throws]}


def wait_for_contact(pen: Bullpen, max_frames: int = 600) -> bool:
    """Run until the batter makes contact or the pitch is over. True on contact."""
    r = pen.run(until=[cond(A.ContactMade, 1), cond(A.PitchThrown, 0)], frames=max_frames)
    return bool(pen.read(A.ContactMade))


def trace_play(pen: Bullpen, max_frames: int = 1800, fielders: bool = True) -> PlayTrace:
    """Step the live ball one frame at a time from contact until the play is over.

    Call it on the frame contact is made (after wait_for_contact). Each frame records the ball and,
    with fielders, all nine fielders; each throw is also recorded on the frame it's made, with
    who threw it to whom and the throw logic the game used. Leaves the emulator paused.
    """
    if not pen.read(A.ContactMade):
        raise BullpenError("no contact this pitch: call trace_play after wait_for_contact")
    trace = PlayTrace()
    throws_seen = read_ball(pen).throws
    for _ in range(max_frames):
        pen.run(frames=1)
        ball = read_ball(pen)
        crew = read_fielders(pen) if fielders or ball.throws != throws_seen else []
        frame = Frame(frame=ball.frames_since_hit, ball=ball, fielders=crew if fielders else [])
        if ball.throws != throws_seen and ball.state == "THROWN":
            throws_seen = ball.throws
            to = ball.fielder_thrown_to
            speed, angle = _release(ball)
            logic = read_throw_logic(pen)
            loc = pen.read(G_FIELDING_LOGIC + 0xC4, type="s16")
            aimed = pen.read(G_FIELDING_LOGIC + 0xD0 + 2 * loc, type="s16")
            aimed_height = pen.read(G_FIELDERS + aimed * FIELDER_SIZE + 0xE8 + 12, type="f32")
            trace.throws.append(Throw(
                frame=ball.frames_since_hit, thrower=crew[ball.throwing_fielder],
                receiver=crew[to] if 0 <= to < 9 else None, logic=logic, ball=ball,
                release_at=[ball.throw_start[0], ball.pos[1] - ball.velocity[1], ball.throw_start[1]],
                aimed_catch_height=aimed_height, speed=speed, angle=angle))
        trace.frames.append(frame)
        if pen.read(A.GameControlStateCurr) != msb.LIVE_BALL or not pen.read(A.PitchThrown):
            break
    return trace
