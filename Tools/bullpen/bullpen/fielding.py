"""Fielders, the ball and throws, read from the game's memory, and a frame-by-frame trace of a play.

Struct layouts are mssb-dtk's: InMemFielder (include/game/fielding/fielder_types.h), InMemBallType
(include/game/UnknownHomes_Game.h) and g_FieldingLogic_s (fielder_types.h). g_Fielders is indexed by
position: 0 pitcher, 1 catcher, 2 first, 3 second, 4 third, 5 shortstop, 6 left, 7 center, 8 right.
Coordinates are the game's: x toward first base, y up, z from home toward second.
"""

from __future__ import annotations

import math
import struct
from typing import Callable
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
    watched: list[dict] = field(default_factory=list)
    """The changes to trace_play's `watch` addresses, as pen.run reports them."""

    def to_dict(self, every: int = 1) -> dict:
        """As plain data; every=n keeps one frame in n (throws are always kept)."""
        return {"frames": [asdict(f) for f in self.frames[::every]],
                "throws": [asdict(t) for t in self.throws]}


def wait_for_contact(pen: Bullpen, max_frames: int = 600) -> bool:
    """Run until the batter makes contact or the pitch is over. True on contact."""
    r = pen.run(until=[cond(A.ContactMade, 1), cond(A.PitchThrown, 0)], frames=max_frames)
    return bool(pen.read(A.ContactMade))


def trace_play(pen: Bullpen, max_frames: int = 1800, fielders: bool = True,
               driver: "GoodFielder | None" = None, watch: list[dict] | None = None) -> PlayTrace:
    """Step the live ball one frame at a time from contact until the play is over.

    Call it on the frame contact is made (after wait_for_contact). Each frame records the ball and,
    with fielders, all nine fielders; each throw is also recorded on the frame it's made, with
    who threw it to whom and the throw logic the game used. With a driver (a GoodFielder for a
    human fielding team), the driver sets that team's controller after each frame is read.
    watch: addresses to watch, as for pen.run; their changes go in PlayTrace.watched.
    Leaves the emulator paused, with the driver's controller cleared.
    """
    if not pen.read(A.ContactMade):
        raise BullpenError("no contact this pitch: call trace_play after wait_for_contact")
    trace = PlayTrace()
    throws_seen = read_ball(pen).throws
    if driver is not None:
        driver.start(pen, Frame(frame=0, ball=read_ball(pen), fielders=read_fielders(pen)))
    for _ in range(max_frames):
        r = pen.run(frames=1, watch=watch) if watch else pen.run(frames=1)
        trace.watched += r.get("trace", [])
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
        if driver is not None:
            driver.step(pen, frame)
    if driver is not None:
        pen.pad_clear(driver.port)
    return trace


# --- Fielding for a human team -------------------------------------------------------------------

G_FUTURE = G_BALL + 0x180 + 0x1D4  # physicsSubstruct.futureCoordsAndDist[360]: x, y, z, distance
SELECTED_FIELDER = G_FIELDING_LOGIC + 0xB0  # g_FieldingLogic.selectedFielder (-1 none)
# fielderSelectionConsts (gameplay_tables.c): until frame 180 the game runs the selected fielder
# at the ball itself (autoMovement21_23_humanControlInitialSelectedFielders) and hands it to the
# stick only when the stick points within 0x300 (67.5 degrees) of that run, or B (sprint) is held
# with the stick pushed (updateFielderMovementIfNoBall).
AUTO_TRACK_FRAMES = 180
# divingCatch: a fly ball (apex 5 or higher) is dived for only in its last 45 frames in the air
# (slidingCatchArray[0]; 60 with Sliding Catch), and no dive starts before lockout + 5.
DIVE_WINDOW = {False: 45, True: 60}
FLY_BALL_APEX = 5.0
# jumpArray (startFielderJump): rise per frame, gravity, horizontal speed, frames held at the top
JUMP = {False: (0.3, 0.02, 0.75, 6), True: (0.4, 0.02, 0.75, 12)}


def runner_touched(runner: int, base: int = 4) -> "Callable[[Bullpen, Frame], bool]":
    """A hold_until: the runner who started on `runner` (0 the batter, 1-3 a base) has reached
    `base` (4 home)."""
    addr = A.RunnerCurrentBase + msb.RUNNER_SIZE * runner
    return lambda pen, frame: pen.read(addr) >= base


def read_future(pen: Bullpen, frames: int = 360) -> list[tuple[float, float, float]]:
    """The game's own prediction of the ball's flight: [k] is where it will be k frames from now
    ([0] is now). The game recomputes it when the ball bounces or is touched."""
    b = pen.read_bytes(G_FUTURE, 16 * frames)
    return [struct.unpack_from(">3f", b, 16 * k) for k in range(frames)]


def stick_toward(dx: float, dz: float) -> list[int]:
    """The stick pushed all the way toward (dx, dz) on the field. The game's stick angle is
    atan2(up, right) (InterpretControllerInputsIntoMagnitude) and a fielder runs along
    (cos, sin) of it in (x, z): right is toward first base's side, up toward center field."""
    a = math.atan2(dz, dx)
    return [max(0, min(255, round(128 + 127 * math.cos(a)))),
            max(0, min(255, round(128 + 127 * math.sin(a))))]


def jump_lifts(super_jump: bool) -> list[float]:
    """How high a jump has lifted the fielder each frame after it starts (jumpSetPosAndVelo)."""
    rise, gravity, _, top = JUMP[super_jump]
    v = rise
    apex = int(v / gravity) + 1
    countdown = 2 * apex + top
    y, out = 0.0, []
    while countdown > 0:
        v -= gravity
        if countdown >= apex and v < 0:
            v = 0.0
        y += v
        countdown -= 1
        out.append(max(y, 0.0))
    return out


@dataclass
class CatchPlan:
    """What pyrio says the fielder at a position can do with this ball (pyrio.geometry.find_catch
    on the game's own predicted flight), and when the driver presses A for it."""
    position: str
    kind: str | None
    """pyrio's CatchKind value (standard, dive, jump), or None: out of reach."""
    frame: int | None
    point: list | None
    margin: float | None
    press_a_at: int | None


@dataclass
class FieldingLog:
    plans: list[CatchPlan] = field(default_factory=list)
    """pyrio's plan for every position, made one frame after contact."""
    selected: list[tuple[int, str]] = field(default_factory=list)
    """(frame, position) each time the game changed the selected fielder."""
    a_presses: list[tuple[int, str, str]] = field(default_factory=list)
    """(frame, position, why)."""
    held: list[int] | None = None
    """[first, last] frame the fielder held the ball for hold_until before throwing."""
    took_over: int | None = None
    """The frame the driver first sprinted, which ends the game's auto-run."""
    caught: tuple[int, str] | None = None
    """(frame, position) when the ball was caught in the air."""
    steps: list[tuple] = field(default_factory=list)
    """(frame, position, frames until the point it ran for, stick, buttons) each frame it steered."""


class GoodFielder:
    """Plays the fielding team's controller the way a good human would, for trace_play(driver=).

    It steers whichever fielder the game has selected, every frame, from the game's own predicted
    flight (read_future) and the game's rules for catching (fielder.c):

    - Where to go: the earliest point on the flight below the fielder's catch height that they can
      reach LEAD frames before the ball, running as the game moves them (speed builds by jogging/30
      a frame, to 1.4 times jogging while sprinting). B (sprint) is mashed on alternate frames on
      the way, which also takes the fielder off the game's auto-run.
    - The catch: checkIfCatchOccurs only catches a ball that will be within the catch radius in
      the next 12 frames and is coming at the fielder (within 90 degrees of head on), so it
      stands on the path just past that point. A sprinting fielder can't stop by letting go of
      the stick, so it stops mashing STOP_SPRINT short.
    - Out of reach on foot: A when the ball, within 45 frames, passes within the fielder's run plus
      dive range (the game dives if its own search finds a dive, and jumps otherwise), or when the
      ball k frames on is as high as a jump lifts in k frames.
    - With the ball, if it wasn't caught in the air: a throw to throw_to (stick toward the base and
      A: right first, up second, left third, down home). With hold_until, the fielder keeps the
      ball until hold_until(pen, frame) is true first, such as runner_touched(3, 4): wait for the
      runner from third to touch home, then throw. hold_stick (dx, dz) walks the fielder that
      way while holding, out of a runner's path: a runner who reaches the fielder is tagged out.

    One frame after contact it also records pyrio's plan for every position
    (pyrio.geometry.find_catch on the same flight), to compare with what happened.
    """

    LEAD = 4
    PAST = 2
    STOP_SPRINT = 6.0
    SPARE_FRAMES = 10

    def __init__(self, port: int, *, throw_to: str | None = "FIRST", sprint: bool = True,
                 hold_until: "Callable[[Bullpen, Frame], bool] | None" = None,
                 hold_stick: tuple[float, float] | None = None):
        if throw_to not in (None, "FIRST", "SECOND", "THIRD", "HOME"):
            raise BullpenError(f"throw_to is FIRST, SECOND, THIRD, HOME or None, not {throw_to}")
        self.port = port
        self.throw_to = throw_to
        self.sprint = sprint
        self.hold_until = hold_until
        self.hold_stick = hold_stick
        self.log = FieldingLog()
        self._path: list[tuple[float, float, float]] = []
        self._plans: dict[int, CatchPlan] = {}
        self._landing: tuple[int, list] | None = None
        self._fly = False
        self._pressed: set[int] = set()
        self._selected = -1
        self._thrown = False

    def start(self, pen: Bullpen, frame: Frame) -> None:
        self._path = [tuple(frame.ball.pos)]

    def _plan(self, pen: Bullpen, frame: Frame) -> None:
        from pyrio import Character, Position
        from pyrio.geometry import find_catch

        future = read_future(pen)
        flight = list(self._path) + future
        # pyrio's flights stop where the ball first comes down (the ball rests at y 0.155, so
        # the game's own count says when)
        end = min(len(self._path) - 1 + max(frame.ball.frames_until_lands, 1), len(flight) - 1)
        flight = flight[:end + 1]
        self._landing = (end, [flight[-1][0], 0.0, flight[-1][2]])
        self._fly = max(p[1] for p in flight) >= FLY_BALL_APEX
        for f in frame.fielders:
            i = POSITIONS.index(f.position)
            char = Character(f.char_id)
            c = find_catch(tuple(flight), char, Position(i))
            press = None
            if c is not None and c.kind.name == "DIVE":
                window = DIVE_WINDOW[False]
                press = max(f.lockout + 5, c.frame - window + 1)
            elif c is not None and c.kind.name == "JUMP":
                lifts = jump_lifts(f.super_jump)
                height = c.point[1]
                k = next((k for k, lift in enumerate(lifts, start=1)
                          if lift <= height <= lift + f.hitbox[3]), len(lifts))
                press = c.frame - k
            plan = CatchPlan(position=f.position, kind=c.kind.value if c else None,
                             frame=c.frame if c else None, point=list(c.point) if c else None,
                             margin=round(c.margin, 4) if c else None, press_a_at=press)
            self._plans[i] = plan
            self.log.plans.append(plan)

    def _press(self, frame: Frame, who: int, why: str) -> list[str]:
        self._pressed.add(who)
        self.log.a_presses.append((frame.frame, POSITIONS[who], why))
        return ["A"]

    def step(self, pen: Bullpen, frame: Frame) -> None:
        from pyrio import Character

        t = frame.frame
        ball = frame.ball
        if t == len(self._path):
            self._path.append(tuple(ball.pos))
        if t == 1 and frame.fielders:
            self._plan(pen, frame)
        sel = pen.read(SELECTED_FIELDER, type="s16")
        if sel != self._selected:
            self._selected = sel
            if 0 <= sel < 9:
                self.log.selected.append((t, POSITIONS[sel]))
        if ball.state == "HELD":
            if ball.contact_result == "CAUGHT" and self.log.caught is None:
                self.log.caught = (t, POSITIONS[ball.fielder_with_ball])
            ready = (not self._thrown and self.throw_to and ball.contact_result != "CAUGHT"
                     and 0 <= ball.fielder_with_ball < 9)
            if ready and self.hold_until is not None and not self.hold_until(pen, frame):
                self.log.held = [self.log.held[0] if self.log.held else t, t]
                stick = stick_toward(*self.hold_stick) if self.hold_stick else None
                pen.pad(self.port, buttons=[], stick=stick)
            elif ready:
                self._thrown = True
                way = {"FIRST": (1, 0), "SECOND": (0, 1), "THIRD": (-1, 0), "HOME": (0, -1)}
                pen.pad(self.port, buttons=["A"], stick=stick_toward(*way[self.throw_to]))
            else:
                pen.pad(self.port, buttons=[])
            return
        if not 0 <= sel < 9 or not frame.fielders or ball.state not in ("HIT", "LOOSE"):
            pen.pad(self.port, buttons=[])
            return
        me = frame.fielders[sel]
        if me.catch_animation or me.is_jump:
            pen.pad(self.port, buttons=[])
            return
        future = read_future(pen)
        jog = Character(me.char_id).attributes.jogging_speed
        cap = jog * (1.4 if self.sprint else 1.0)
        v, run, reach = me.velocity, 0.0, [0.0]
        for _ in range(len(future)):
            v = min(v + jog / 30, cap)
            run += v
            reach.append(run)
        height, radius = me.hitbox[3], me.hitbox[0]
        locked = max(me.lockout - t, 0)

        def can_reach(k: int, extra: float = 0.0) -> float:
            p = future[k]
            return reach[max(k - locked, 0)] + extra - math.hypot(p[0] - me.pos[0], p[2] - me.pos[2])

        # framesUntilBallHitsGround: the game's own count (the ball rests at y 0.155, not 0)
        land = min(max(ball.frames_until_lands, 0), len(future) - 1)
        if ball.contact_result != "IN_AIR":
            land = 0
        # The ball in the air: the first point below the catch height reachable LEAD frames early
        target_k = next((k for k in range(1, land)
                         if future[k][1] < height and can_reach(max(k - self.LEAD, 0), radius / 2) >= 0),
                        None)
        buttons: list[str] = []
        if target_k is None and land and t >= me.lockout + 5 and sel not in self._pressed:
            # Not on foot: dive (the game's divingCatch decides; fly balls only in their last
            # 45 frames up) or jump, if either is on
            fly = max(p[1] for p in future[:land + 1]) >= FLY_BALL_APEX or ball.max_y >= FLY_BALL_APEX
            dives = [k for k in range(1, min(land, DIVE_WINDOW[False]) + 1)
                     if future[k][1] < height and can_reach(k, me.hitbox[7]) >= 0]
            lifts = jump_lifts(me.super_jump)
            if dives and (not fly or land <= DIVE_WINDOW[False]):
                buttons += self._press(frame, sel, "dive")
                target_k = dives[0]
            elif any(k < land and lifts[k - 1] <= future[k][1] <= lifts[k - 1] + height
                     and can_reach(k, radius + 1.0) >= 0 for k in range(1, len(lifts) + 1)):
                buttons += self._press(frame, sel, "jump")
        if target_k is None:
            # Where a diving catch could come, else where it can be picked up after it lands
            reachable = [k for k in range(1, land) if future[k][1] < height]
            target_k = (max(reachable, key=lambda k: can_reach(k, me.hitbox[7])) if reachable
                        else next((k for k in range(max(land, 1), len(future))
                                   if can_reach(k, radius / 2) >= 0), len(future) - 1))
        # Stand on the path a little past that point, so the ball comes at the fielder. A
        # sprinting fielder can't stop by letting go of the stick (a sprint runs on for 15 frames
        # after the last B and slows over 20 more), so stop mashing STOP_SPRINT short unless
        # there's no time to spare.
        p = future[min(target_k + self.PAST, len(future) - 1)]
        dx, dz = p[0] - me.pos[0], p[2] - me.pos[2]
        dist = math.hypot(dx, dz)
        need = next((n for n, r in enumerate(reach) if r >= dist), len(reach))
        spare = target_k - locked - need
        stick = stick_toward(dx, dz) if dist > max(me.velocity, 0.05) else None
        if (stick is not None and self.sprint and t % 2 == 0
                and (dist > self.STOP_SPRINT or spare < self.SPARE_FRAMES)):
            buttons.append("B")
            if self.log.took_over is None:
                self.log.took_over = t
        self.log.steps.append((t, POSITIONS[sel], target_k, stick, buttons))
        pen.pad(self.port, buttons=buttons, stick=stick)
