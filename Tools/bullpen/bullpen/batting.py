"""Swing timing: pick the swing frame the bat meets the ball on, and where it meets it.

How the game decides a swing (mssb-dtk src/game/batting/batter.c):
- A swing starts on the frame A is pressed (a slap) or let go after charging (a charge), and
  framesSinceStartOfSwing counts 1, 2, ... from then.
- Contact can only happen on the frame the ball crosses the batter's z (boxPosition.z), and only if
  that frame of the swing is a hittable one (hittableFrameInd): swing frames 2-10 for a slap, 3-9
  for a charge. It also needs the ball within batContactRange of the batter, along x.
- The swing frame at contact (the stat file's "Frame of Swing Upon Contact") picks the horizontal
  angle range (BattingAngleRanges[stick][charge][frame]): early frames pull the ball, late ones go
  the other way. The stick (or D-pad) left/right at contact is the pull/push input.
- Where the ball crosses relative to the batter (hitContactPos.x - boxPosition.x, mirrored for a
  left-handed batter) makes contactQualityAbsolute: 100 dead centre, 0 at the near edge of the
  batter's reach and 200 at the far edge. The thresholds from the batter's contact size turn that
  into sour, nice or perfect.
- The game's own predictor: g_Pitcher.framesUntilBallReachesBatterZ, updated every frame. The CPU
  batter starts its swing so contact lands on swing frame 6 (swingSoundFrame[...][1]).

So swing() watches the pitch every frame after release, moves the batter in the box toward where
the ball will cross (if asked to aim), and presses on the frame that puts contact on the swing frame
you ask for.
"""

from __future__ import annotations

import struct
from dataclasses import asdict, dataclass

from . import msb
from .client import Bullpen, BullpenError
from .msb import G_BATTER, G_PITCHER, A, cond

from pyrio import Character

G_BALL = msb.REL_BSS + 0x2FA58
PITCH_TYPE = 0x80890B21         # 0 curve, 1 charge, 2 change-up (MSB_StatTracker.h aAB_PitchType)
CHARGE_PITCH_TYPE = 0x80890B1F  # 1 captain star charge, 2 slider, 3 perfect

# gameplay_tables.c
HITTABLE_FRAMES = {"slap": range(2, 11), "charge": range(3, 10)}  # hittableFrameInd
CPU_CONTACT_FRAME = 6                                            # swingSoundFrame[0/1][1]
BAT_CONTACT_RANGE = ((-0.85, 0.15), (-0.35, 0.35))               # [trimmedBat] (near, far)
PERFECT_SPRITE = ((99.1, 100.9), (99.7, 100.3), (99.7, 100.3))   # ContactPerfectThresholds by type
FRAMES_TO_CHARGE = 12                                            # g_hitShorts.framesUntilChargeIsEnabled

CONTACT_TYPE = {0: "RIGHT_SOUR", 1: "RIGHT_NICE", 2: "PERFECT", 3: "LEFT_NICE", 4: "LEFT_SOUR",
                255: "NONE"}
SWING_KIND = {0: "slap", 1: "charge", 2: "star", 3: "bunt"}
PITCH_KIND = {0: "curve", 1: "charge", 2: "change-up"}

# Frames from a press reaching the pad to the swing starting; measured (see README).
PRESS_LATENCY = 1


def _f(b: bytes, o: int, n: int = 1):
    v = struct.unpack_from(f">{n}f", b, o)
    return list(v) if n > 1 else v[0]


def _h(b: bytes, o: int) -> int:
    return struct.unpack_from(">h", b, o)[0]


@dataclass
class Pitch:
    pitcher_char: int
    kind: str
    charge_kind: int
    speed: int
    """g_Pitcher.pitchSpeed, the speed the pitch was thrown at."""
    in_air: bool
    hang_frames: int
    """g_Ball.pitchHangtimeCounter: frames since the release."""
    frames_to_batter: int
    """framesUntilBallReachesBatterZ: the game's own count of frames until the ball crosses the
    batter's z. Swinging now puts contact on swing frame frames_to_batter + 1."""
    frames_to_plate: int
    ball: list
    release: list
    predicted_x: float
    """g_Batter.predictedPitchXWhenBallReachesBatter: the straight-line guess of the ball's x at
    the batter, from the release and the ball now."""


def read_pitch(pen: Bullpen) -> Pitch:
    p = pen.read_bytes(G_PITCHER, 0x158)
    return Pitch(
        pitcher_char=_h(p, 0x11A), kind=PITCH_KIND.get(pen.read(PITCH_TYPE), "?"),
        charge_kind=pen.read(CHARGE_PITCH_TYPE), speed=p[0x14A], in_air=bool(p[0x152]),
        hang_frames=pen.read(G_BALL + 0x1B68, type="s16"),
        frames_to_batter=_h(p, 0x132), frames_to_plate=_h(p, 0x134),
        ball=_f(p, 0x0, 3), release=_f(p, 0x94, 3),
        predicted_x=pen.read(G_BATTER + 0x48, type="f32"),
    )


@dataclass
class Batter:
    char: int
    right_handed: bool
    ai: bool
    box: list
    """boxPosition: where the batter stands in the box (x moves with the stick or D-pad)."""
    bat: list
    contact_size: list
    """contactSize_capped: [slap, charge]."""
    power: list
    """hitPower_capped: [slap, charge]."""
    trimmed_bat: bool
    swinging: bool
    swing_kind: str
    swing_frame: int
    """framesSinceStartOfSwing: 0 before the swing."""
    swing_frame_at_contact: int
    """Stored_Frame_SwingContact_SinceMiss: the swing frame contact was made on (or the last
    frame of a miss)."""
    charge: float
    charging: int
    contact: bool
    contact_type: str
    contact_absolute: float
    """contactQualityAbsolute: 0-200, 100 dead centre."""
    contact_quality: float
    nice_thresholds: list
    """rightNiceThreshold, set at contact: the contact_absolute boundaries between sour, nice,
    perfect, nice and sour for this batter's contact size."""
    contact_pos: list
    direction: int
    """inputDirection at contact: 0 none, else toward or away (STICK_SIDEWAYS_INPUT)."""
    hittable_now: int
    """isBallInHittableZone: 1 if a swing started now could make contact."""


def read_batter(pen: Bullpen) -> Batter:
    b = pen.read_bytes(G_BATTER, 0xB0)
    return Batter(
        char=_h(b, 0x62), right_handed=b[0x7B] == 0, ai=bool(b[0x78]), box=_f(b, 0x4C, 3),
        bat=_f(b, 0x08, 3), contact_size=[b[0x82], b[0x83]], power=[b[0x80], b[0x81]],
        trimmed_bat=bool(b[0x8A]), swinging=bool(b[0x8D]),
        swing_kind=SWING_KIND.get(b[0x8B], str(b[0x8B])), swing_frame=_h(b, 0x66),
        swing_frame_at_contact=b[0x9B], charge=_f(b, 0x58), charging=b[0x9D],
        contact=bool(b[0x91]), contact_type=CONTACT_TYPE.get(b[0x92], str(b[0x92])),
        contact_absolute=_f(b, 0x40), contact_quality=_f(b, 0x44),
        nice_thresholds=_f(b, 0x30, 4), contact_pos=_f(b, 0x24, 3), direction=b[0xA9],
        hittable_now=b[0xAD],
    )


@dataclass
class Swing:
    """What came of a swing() call."""
    asked_frame: int
    kind: str
    direction: str
    pressed_at: int
    """The pitch's hang frame the press went in on."""
    contact: bool
    contact_frame: int | None
    """The swing frame contact was made on, as the game recorded it."""
    contact_type: str | None
    contact_absolute: float | None
    contact_quality: float | None
    box_x: float
    """boxPosition.x when the swing started, in the batter's own frame."""
    aimed_box_x: float | None
    """Where aim wanted the batter to stand; differs from box_x by more than half a step when the
    spot is past the batter's reach (HorizontalRangeNear/Far), which clamps the box."""
    ball_x: float | None
    """hitContactPos.x: where the bat met the ball along x (mirrored for a left-handed batter)."""
    horizontal_angle: int | None
    vertical_angle: int | None
    horizontal_power: int | None
    pitch: Pitch
    batter: Batter

    def to_dict(self) -> dict:
        return asdict(self)


def pitch(pen: Bullpen, port: int, *, tries: int = 20) -> None:
    """A human pitcher's plain pitch: press A on the pitching team's controller until it's thrown.

    For a game with two human players; then swing() on the batting team's controller. Raises if
    the pitch never goes."""
    for _ in range(tries):
        pen.press(port, ["A"], frames=3)
        if pen.run(until=[cond(A.PitchThrown, 1)], frames=30).get("matched"):
            return
    raise BullpenError(f"no pitch from controller {port}: is that the fielding team's?")


def aim_offset(char_id: int, contact_absolute: float) -> float:
    """How far from the batter's spot (ball x minus box x, the batter's way round) the ball must
    cross for this contactQualityAbsolute: 100 dead centre, scaled by the batter's reach toward
    the plate (HorizontalRangeNear) below 100 and away from it (HorizontalRangeFar) above."""
    a = Character(char_id).attributes
    if contact_absolute >= 100:
        return (contact_absolute - 100) / 100 * a.horizontal_range_far
    return (100 - contact_absolute) / 100 * a.horizontal_range_near


def _hold(pen: Bullpen, port: int, buttons: list[str], stick=None) -> None:
    pen.pad(port, buttons=buttons, stick=stick)


def swing(pen: Bullpen, contact_frame: int = CPU_CONTACT_FRAME, *, kind: str = "slap",
          direction: str = "none", aim: float | None = None, middle: bool = False,
          port: int = 0) -> Swing:
    """Swing so the bat meets the ball on swing frame `contact_frame`.

    Call it while the human bats, before the pitch is released (from PRE_PITCH, say).

    kind: "slap" (press A) or "charge" (hold A from the windup, let go to swing).
    direction: "none", "pull" or "push": the stick held through the swing, read at contact.
    aim: a contactQualityAbsolute to stand for (100 is dead centre, a perfect); the batter walks
    the box with the D-pad from the release until the swing starts. None stands still.
    middle: make the CPU throw its batting-practice pitch, straight down the middle.

    Returns what happened, with the game's own record of the contact frame and contact quality.
    Raises if the frame can't make contact (slap 2-10, charge 3-9) or the pitch is already too
    close to reach it.
    """
    if kind not in HITTABLE_FRAMES:
        raise BullpenError(f"kind must be slap or charge, not {kind}")
    if contact_frame not in HITTABLE_FRAMES[kind]:
        r = HITTABLE_FRAMES[kind]
        raise BullpenError(f"a {kind} can only make contact on swing frames {r[0]}-{r[-1]}")
    if direction not in ("none", "pull", "push"):
        raise BullpenError(f"direction must be none, pull or push, not {direction}")
    if middle:
        pen.write(A.AIPitchDownTheMiddle, 1)
    batter = read_batter(pen)
    pull = "LEFT" if batter.right_handed else "RIGHT"
    push = "RIGHT" if batter.right_handed else "LEFT"
    side = {"none": [], "pull": [pull], "push": [push]}[direction]

    if kind == "charge":
        pen.run(until=[cond(A.PitcherActionState, msb.WINDUP)], frames=4000)
        _hold(pen, port, ["A"])
    r = pen.run(until=[cond(A.PitcherActionState, msb.IN_AIR)], frames=4000)
    if not r.get("matched"):
        raise BullpenError("the pitch was never released")

    pressed_at = None
    aimed = None
    for _ in range(200):
        pitch = read_pitch(pen)
        # Swinging now (the press lands PRESS_LATENCY frames on) puts contact on this swing frame
        frame_if_now = pitch.frames_to_batter + 1 - PRESS_LATENCY
        if frame_if_now < contact_frame:
            raise BullpenError(f"too late for swing frame {contact_frame}: the ball crosses in "
                               f"{pitch.frames_to_batter} frames")
        held = ["A"] if kind == "charge" else []
        if frame_if_now == contact_frame:
            # The box still moves on the frame the swing starts, so the direction comes in on the
            # next one (swing frame 2 at the earliest is the first contact frame).
            pressed_at = pitch.hang_frames
            _hold(pen, port, ["A"] if kind == "slap" else [])
            pen.run(frames=1)
            break
        if aim is not None:
            b = read_batter(pen)
            # boxPosition.x is in the batter's own frame (mirrored for a left-handed batter), as
            # is hitContactPos.x; calculateContactAndHitType flips a left-hander's offset once more.
            sign = 1 if b.right_handed else -1
            want = sign * pitch.predicted_x - sign * aim_offset(b.char, aim)
            here = b.box[0]
            aimed = want
            step = []
            half_step = Character(b.char).attributes.box_move_speed / 2
            if want > here + half_step:
                step = ["RIGHT"] if b.right_handed else ["LEFT"]
            elif want < here - half_step:
                step = ["LEFT"] if b.right_handed else ["RIGHT"]
            _hold(pen, port, held + step)
        pen.run(frames=1)
    if pressed_at is None:
        raise BullpenError("the pitch never came in range")

    # Through the swing: keep the direction held until contact or the swing's hittable frames end
    for _ in range(20):
        _hold(pen, port, side)
        b = read_batter(pen)
        if b.contact or b.swing_frame > 14 or not b.swinging:
            break
        pen.run(frames=1)
    pen.pad_clear(port)
    b = read_batter(pen)
    pitch = read_pitch(pen)
    hit = b.contact
    angles = pen.read_bytes(G_BALL + 0x1B9A, 6) if hit else None
    return Swing(
        asked_frame=contact_frame, kind=kind, direction=direction, pressed_at=pressed_at,
        contact=hit, contact_frame=b.swing_frame_at_contact if hit else None,
        contact_type=b.contact_type if hit else None,
        contact_absolute=b.contact_absolute if hit else None,
        contact_quality=b.contact_quality if hit else None,
        box_x=b.box[0], aimed_box_x=aimed, ball_x=b.contact_pos[0] if hit else None,
        horizontal_angle=struct.unpack_from(">h", angles, 2)[0] if hit else None,
        vertical_angle=struct.unpack_from(">h", angles, 0)[0] if hit else None,
        horizontal_power=struct.unpack_from(">h", angles, 4)[0] if hit else None,
        pitch=pitch, batter=b,
    )
