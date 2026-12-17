"""Talks to a running Bullpen emulator (dolphin-emu-nogui --bullpen-port N) and launches one.

The wire protocol is newline-delimited JSON over 127.0.0.1, one request and one reply at a time.
See Source/Core/Core/Bullpen.cpp for every command.
"""

from __future__ import annotations

import json
import os
import shutil
import socket
import subprocess
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]  # ProjectRio checkout
WORKSPACE = REPO.parent  # the Rio workspace, if this checkout lives in one


class BullpenError(RuntimeError):
    pass


def _default_binary() -> Path:
    env = os.environ.get("BULLPEN_BINARY")
    if env:
        return Path(env)
    for build in ("build-bullpen", "build"):
        p = REPO / build / "Binaries" / "dolphin-emu-nogui"
        if p.exists():
            return p
    return REPO / "build-bullpen" / "Binaries" / "dolphin-emu-nogui"


def _default_iso() -> Path:
    env = os.environ.get("BULLPEN_ISO")
    if env:
        return Path(env)
    for p in (WORKSPACE / "game").glob("*.iso"):
        return p
    return WORKSPACE / "game" / "Mario Superstar Baseball (USA).iso"


# Settings for a reproducible, unattended emulator. Single core and a fixed clock keep runs
# deterministic, so the same HUD and inputs replay the same game; speed 0
# runs as fast as the host allows; ports 1 and 2 hold standard controllers Bullpen drives.
_DOLPHIN_INI = """[Core]
CPUThread = False
EmulationSpeed = 0.0
SIDevice0 = 6
SIDevice1 = 6
SIDevice2 = 0
SIDevice3 = 0
AudioStretch = False
EnableCustomRTC = True
CustomRTCValue = 0x5F5E1000
[DSP]
Backend = No Audio Output
[Interface]
ConfirmStop = False
PauseOnFocusLost = False
[Analytics]
Enabled = False
PermissionAsked = True
"""


def _ensure_sys_dir(binary: Path) -> None:
    """On macOS a bare executable looks for Sys at <exe dir>/Contents/Resources/Sys."""
    if os.uname().sysname != "Darwin":
        return
    sys_link = binary.parent / "Contents" / "Resources" / "Sys"
    if sys_link.exists():
        return
    sys_link.parent.mkdir(parents=True, exist_ok=True)
    target = REPO / "Data" / "Sys"
    try:
        sys_link.symlink_to(target)
    except FileExistsError:   # another worker, starting the same binary, made it first
        pass


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@dataclass
class Bullpen:
    """One emulator process with Bullpen on. Use as a context manager, or call close()."""

    hud: str | None = None
    paused: bool = False
    # Turn on the client's Disable Replays option
    no_replays: bool = False
    binary: Path = field(default_factory=_default_binary)
    iso: Path = field(default_factory=_default_iso)
    user_dir: Path | None = None
    port: int = 0
    log_dir: Path | None = None
    # "Null" runs fastest but draws nothing; "Metal" (macOS) or "OGL" can take screenshots
    video: str = "Null"

    proc: subprocess.Popen | None = None
    _sock: socket.socket | None = None
    _file = None
    _next_id: int = 0
    _own_user_dir: bool = False

    def start(self, timeout: float = 30.0) -> "Bullpen":
        if not self.binary.exists():
            raise BullpenError(f"no Bullpen build at {self.binary}; build the dolphin-nogui target "
                           "(see Tools/bullpen/README.md) or set BULLPEN_BINARY")
        if not self.iso.exists():
            raise BullpenError(f"no game at {self.iso}; set BULLPEN_ISO")
        _ensure_sys_dir(self.binary)
        if self.user_dir is None:
            self.user_dir = Path(tempfile.mkdtemp(prefix="bullpen-user-"))
            self._own_user_dir = True
        self.user_dir = Path(self.user_dir)
        (self.user_dir / "Config").mkdir(parents=True, exist_ok=True)
        (self.user_dir / "Config" / "Dolphin.ini").write_text(_DOLPHIN_INI)
        self.log_dir = Path(self.log_dir or self.user_dir)
        self.log_dir.mkdir(parents=True, exist_ok=True)
        self.port = self.port or _free_port()

        args = [str(self.binary), "-p", "headless", "-u", str(self.user_dir), "-v", self.video,
                "-e", str(self.iso), "--bullpen-port", str(self.port)]
        if self.hud:
            args += ["--bullpen-hud", str(self.hud)]
        if self.paused:
            args += ["--bullpen-paused"]
        if self.no_replays:
            args += ["--bullpen-no-replays"]
        self.stdout_path = self.log_dir / "emulator_stdout.log"
        self.stderr_path = self.log_dir / "emulator_stderr.log"
        self.proc = subprocess.Popen(args, stdout=open(self.stdout_path, "w"),
                                     stderr=open(self.stderr_path, "w"),
                                     stdin=subprocess.DEVNULL)
        deadline = time.time() + timeout
        while True:
            if self.proc.poll() is not None:
                raise BullpenError("the emulator exited during startup:\n" + self.stderr_tail())
            try:
                self._sock = socket.create_connection(("127.0.0.1", self.port), timeout=1)
                break
            except OSError:
                if time.time() > deadline:
                    self.close()
                    raise BullpenError("the emulator never opened its Bullpen port")
                time.sleep(0.05)
        self._sock.settimeout(None)
        self._file = self._sock.makefile("rw", encoding="utf-8")
        while not self.call("status").get("started"):
            if time.time() > deadline:
                raise BullpenError("the game never started")
            time.sleep(0.05)
        return self

    def stderr_tail(self, lines: int = 30) -> str:
        try:
            return "\n".join(Path(self.stderr_path).read_text(errors="replace").splitlines()[-lines:])
        except OSError:
            return ""

    def stdout_tail(self, lines: int = 60) -> str:
        try:
            return "\n".join(Path(self.stdout_path).read_text(errors="replace").splitlines()[-lines:])
        except OSError:
            return ""

    def call(self, cmd: str, **params) -> dict:
        if self._file is None:
            raise BullpenError("not connected")
        self._next_id += 1
        params = {k: v for k, v in params.items() if v is not None}
        self._file.write(json.dumps({"id": self._next_id, "cmd": cmd, **params}) + "\n")
        self._file.flush()
        line = self._file.readline()
        if not line:
            raise BullpenError("the emulator closed the connection:\n" + self.stderr_tail())
        reply = json.loads(line)
        if not reply.get("ok"):
            raise BullpenError(f"{cmd}: {reply.get('error')}")
        reply.pop("ok", None)
        reply.pop("id", None)
        return reply

    # Thin wrappers over the protocol

    def status(self) -> dict:
        return self.call("status")

    def pause(self) -> dict:
        return self.call("pause")

    def run(self, frames: int | None = None, until: list[dict] | None = None, mode: str = "any",
            watch: list[dict] | None = None, timeout: float | None = None) -> dict:
        return self.call("run", frames=frames, until=until, mode=mode, watch=watch, timeout=timeout)

    def _memory(self, cmd: str, addr: int, **params) -> dict:
        """A memory command, retried at the physical address if the CPU stopped with address
        translation off (in an interrupt handler, say), when 0x80000000-0x817FFFFF isn't mapped."""
        try:
            return self.call(cmd, addr=addr, **params)
        except BullpenError as err:
            if "is not a RAM address" not in str(err) or not 0x80000000 <= addr < 0x81800000:
                raise
            return self.call(cmd, addr=addr - 0x80000000, **params)

    def read(self, addr: int, size: int = 1, type: str | None = None, count: int | None = None):
        r = self._memory("read", addr, size=size, type=type, count=count)
        return r["values"] if "values" in r else r["value"]

    def read_bytes(self, addr: int, length: int) -> bytes:
        """Raw memory, big-endian as the GameCube holds it; up to 1 MiB."""
        return bytes.fromhex(self._memory("read_bytes", addr, len=length)["hex"])

    def write(self, addr: int, value, size: int = 1, type: str | None = None):
        return self._memory("write", addr, value=value, size=size, type=type)["value"]

    def pad(self, port: int = 0, buttons: list[str] | None = None, stick=None, cstick=None):
        return self.call("pad", port=port, buttons=buttons or [], stick=stick, cstick=cstick)

    def pad_script(self, port: int, steps: list[dict], append: bool = False) -> dict:
        return self.call("pad_script", port=port, steps=steps, append=append)

    def press(self, port: int, buttons: list[str], frames: int = 3, stick=None, release: int = 2):
        """Press and release: hold for `frames`, then neutral for `release` frames."""
        steps = [{"frames": frames, "buttons": buttons, "stick": stick}]
        if release:
            steps.append({"frames": release})
        return self.pad_script(port, steps)

    def pad_clear(self, port: int | None = None):
        return self.call("pad_clear", port=port)

    def save_state(self, path) -> dict:
        return self.call("save_state", path=str(path))

    def load_state(self, path) -> dict:
        return self.call("load_state", path=str(path))

    def screenshot(self, path, max_frames: int = 10) -> Path:
        """Save the next frame as a PNG. Advances the game a frame or two."""
        path = Path(path).resolve()
        self.call("screenshot", path=str(path))
        for _ in range(max_frames):
            self.run(frames=1)
            for _ in range(50):
                if path.exists() and path.stat().st_size > 0:
                    return path
                time.sleep(0.01)
        raise BullpenError("no screenshot was saved; start the Bullpen with video='Metal' or 'OGL'")

    @property
    def stat_files_dir(self) -> Path:
        return Path(self.user_dir) / "StatFiles" / "MarioSuperstarBaseball"

    def close(self) -> None:
        if self._file is not None:
            try:
                self.call("stop")
            except Exception:
                pass
        if self._sock is not None:
            try:
                self._sock.close()
            except OSError:
                pass
        self._sock = None
        self._file = None
        if self.proc is not None and self.proc.poll() is None:
            try:
                self.proc.wait(timeout=15)
            except subprocess.TimeoutExpired:
                self.proc.kill()
                self.proc.wait()
        self.proc = None

    def remove_user_dir(self) -> None:
        if self._own_user_dir and self.user_dir and Path(self.user_dir).exists():
            shutil.rmtree(self.user_dir, ignore_errors=True)

    def __enter__(self) -> "Bullpen":
        return self.start() if self.proc is None else self

    def __exit__(self, *exc) -> None:
        self.close()
