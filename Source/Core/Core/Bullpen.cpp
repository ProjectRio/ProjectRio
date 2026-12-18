// Copyright 2026 Project Rio
// SPDX-License-Identifier: GPL-2.0-or-later

#include "Core/Bullpen.h"

#include <algorithm>
#include <array>
#include <atomic>
#include <chrono>
#include <condition_variable>
#include <cstdio>
#include <deque>
#include <mutex>
#include <optional>
#include <string>
#include <thread>
#include <tuple>
#include <vector>

#ifdef _WIN32
#include <WinSock2.h>
#include <ws2tcpip.h>
using socket_t = SOCKET;
static constexpr socket_t INVALID_SOCK = INVALID_SOCKET;
static void CloseSocket(socket_t s)
{
  closesocket(s);
}
#else
#include <arpa/inet.h>
#include <netinet/in.h>
#include <netinet/tcp.h>
#include <sys/socket.h>
#include <unistd.h>
using socket_t = int;
static constexpr socket_t INVALID_SOCK = -1;
static void CloseSocket(socket_t s)
{
  close(s);
}
#endif

#include <fmt/format.h>
#include <picojson.h>

#include "Common/BitUtils.h"
#include "Common/FileUtil.h"
#include "Common/SocketContext.h"
#include "Common/StringUtil.h"
#include "Common/Thread.h"
#include "Core/ConfigManager.h"
#include "Core/Core.h"
#include "Core/GeckoCodeConfig.h"
#include "Core/HW/CPU.h"
#include "Core/Host.h"
#include "Core/LocalPlayersConfig.h"
#include "Core/MSB_HUDStateLoader.h"
#include "Core/PowerPC/MMU.h"
#include "Core/State.h"
#include "Core/System.h"
#include "InputCommon/GCPadStatus.h"
#include "VideoCommon/FrameDumper.h"

namespace Bullpen
{
namespace
{
constexpr int PROTOCOL_VERSION = 1;
constexpr size_t MAX_TRACE = 20000;

struct Condition
{
  u32 addr = 0;
  int size = 1;
  std::string op = "==";
  u32 value = 0;
  u32 last = 0;  // for "changed"
};

struct Watch
{
  u32 addr = 0;
  int size = 1;
  u32 last = 0;
};

struct PadStep
{
  u32 frames = 1;
  GCPadStatus pad;
};

struct RunRequest
{
  bool active = false;
  bool done = false;
  bool matched = false;
  bool all = false;
  u64 max_frames = 0;  // 0 = no limit
  u64 frames_run = 0;
  std::vector<Condition> conditions;
  std::vector<Watch> watches;
  picojson::array trace;
  bool trace_truncated = false;
};

std::atomic<bool> s_active{false};
std::atomic<bool> s_running{false};
std::thread s_server_thread;
socket_t s_listen_socket = INVALID_SOCK;
std::optional<Common::SocketContext> s_socket_context;

std::mutex s_mutex;
std::condition_variable s_cv;
u64 s_frame = 0;
bool s_break_pending = false;
RunRequest s_run;
std::array<std::optional<GCPadStatus>, 4> s_held_pads;
std::array<std::deque<PadStep>, 4> s_pad_scripts;

GCPadStatus NeutralPad()
{
  GCPadStatus pad;
  pad.stickX = GCPadStatus::MAIN_STICK_CENTER_X;
  pad.stickY = GCPadStatus::MAIN_STICK_CENTER_Y;
  pad.substickX = GCPadStatus::C_STICK_CENTER_X;
  pad.substickY = GCPadStatus::C_STICK_CENTER_Y;
  pad.isConnected = true;
  return pad;
}

// Where a request's address is: through the MMU, or, for the game's RAM at
// 0x80000000-0x817FFFFF, straight in physical memory when the CPU stopped with data translation
// off (in an interrupt handler, say), where those addresses aren't mapped. A frame can end there,
// so a run's watches and conditions would otherwise fail on some frames and not others.
struct Location
{
  u32 addr;
  PowerPC::RequestedAddressSpace space;
};

std::optional<Location> Locate(const Core::CPUThreadGuard& guard, u32 addr, u32 len = 1)
{
  using PowerPC::RequestedAddressSpace;
  const u32 last = addr + len - 1;
  if (PowerPC::MMU::HostIsRAMAddress(guard, addr) && PowerPC::MMU::HostIsRAMAddress(guard, last))
    return Location{addr, RequestedAddressSpace::Effective};
  if (addr >= 0x80000000 && last < 0x81800000 &&
      PowerPC::MMU::HostIsRAMAddress(guard, addr - 0x80000000, RequestedAddressSpace::Physical) &&
      PowerPC::MMU::HostIsRAMAddress(guard, last - 0x80000000, RequestedAddressSpace::Physical))
  {
    return Location{addr - 0x80000000, RequestedAddressSpace::Physical};
  }
  return std::nullopt;
}

// 0 if the address can't be read this frame (CheckAddress has already vetted it)
u32 ReadSized(const Core::CPUThreadGuard& guard, u32 addr, int size)
{
  const auto at = Locate(guard, addr, size);
  if (!at)
    return 0;
  switch (size)
  {
  case 1:
  {
    const auto r = PowerPC::MMU::HostTryReadU8(guard, at->addr, at->space);
    return r ? r->value : 0;
  }
  case 2:
  {
    const auto r = PowerPC::MMU::HostTryReadU16(guard, at->addr, at->space);
    return r ? r->value : 0;
  }
  default:
  {
    const auto r = PowerPC::MMU::HostTryReadU32(guard, at->addr, at->space);
    return r ? r->value : 0;
  }
  }
}

bool Holds(const Condition& c, u32 v)
{
  if (c.op == "==")
    return v == c.value;
  if (c.op == "!=")
    return v != c.value;
  if (c.op == "<")
    return v < c.value;
  if (c.op == "<=")
    return v <= c.value;
  if (c.op == ">")
    return v > c.value;
  if (c.op == ">=")
    return v >= c.value;
  if (c.op == "&")
    return (v & c.value) != 0;
  if (c.op == "changed")
    return v != c.last;
  return false;
}

// ---- JSON helpers ----

class RequestError : public std::exception
{
public:
  explicit RequestError(std::string msg) : m_msg(std::move(msg)) {}
  const char* what() const noexcept override { return m_msg.c_str(); }

private:
  std::string m_msg;
};

const picojson::value* Find(const picojson::object& o, const char* key)
{
  auto it = o.find(key);
  return it == o.end() || it->second.is<picojson::null>() ? nullptr : &it->second;
}

// Accepts a JSON number or a string such as "0x80892AB3"
u32 ToU32(const picojson::value& v, const char* what)
{
  if (v.is<double>())
    return static_cast<u32>(static_cast<s64>(v.get<double>()));
  if (v.is<std::string>())
  {
    try
    {
      return static_cast<u32>(std::stoul(v.get<std::string>(), nullptr, 0));
    }
    catch (...)
    {
    }
  }
  throw RequestError(fmt::format("'{}' must be a number or hex string", what));
}

u32 GetU32(const picojson::object& o, const char* key, std::optional<u32> fallback = std::nullopt)
{
  if (const picojson::value* v = Find(o, key))
    return ToU32(*v, key);
  if (fallback)
    return *fallback;
  throw RequestError(fmt::format("missing '{}'", key));
}

std::string GetString(const picojson::object& o, const char* key, const std::string& fallback)
{
  const picojson::value* v = Find(o, key);
  return v && v->is<std::string>() ? v->get<std::string>() : fallback;
}

bool GetBool(const picojson::object& o, const char* key, bool fallback)
{
  const picojson::value* v = Find(o, key);
  return v && v->is<bool>() ? v->get<bool>() : fallback;
}

int SizeOf(const picojson::object& o)
{
  const std::string type = GetString(o, "type", "");
  if (!type.empty())
  {
    if (type == "u8" || type == "s8")
      return 1;
    if (type == "u16" || type == "s16")
      return 2;
    if (type == "u32" || type == "s32" || type == "f32")
      return 4;
    throw RequestError("type must be u8, s8, u16, s16, u32, s32 or f32");
  }
  const u32 size = GetU32(o, "size", 1);
  if (size != 1 && size != 2 && size != 4)
    throw RequestError("size must be 1, 2 or 4");
  return static_cast<int>(size);
}

picojson::value Num(double d)
{
  return picojson::value(d);
}

picojson::value TypedValue(u32 raw, const std::string& type, int size)
{
  if (type == "s8")
    return Num(static_cast<s8>(raw));
  if (type == "s16")
    return Num(static_cast<s16>(raw));
  if (type == "s32")
    return Num(static_cast<s32>(raw));
  if (type == "f32")
    return Num(Common::BitCast<float>(raw));
  (void)size;
  return Num(raw);
}

void CheckAddress(const Core::CPUThreadGuard& guard, u32 addr, u32 len)
{
  if (!Locate(guard, addr, len))
  {
    throw RequestError(fmt::format("0x{:08X} is not a RAM address", addr));
  }
}

const char* StateName(Core::State state)
{
  switch (state)
  {
  case Core::State::Uninitialized:
    return "uninitialized";
  case Core::State::Paused:
    return "paused";
  case Core::State::Running:
    return "running";
  case Core::State::Stopping:
    return "stopping";
  case Core::State::Starting:
    return "starting";
  }
  return "unknown";
}

u16 ParseButtons(const picojson::object& o)
{
  static const std::pair<const char*, u16> names[] = {
      {"A", PAD_BUTTON_A},         {"B", PAD_BUTTON_B},         {"X", PAD_BUTTON_X},
      {"Y", PAD_BUTTON_Y},         {"Z", PAD_TRIGGER_Z},        {"L", PAD_TRIGGER_L},
      {"R", PAD_TRIGGER_R},        {"START", PAD_BUTTON_START}, {"UP", PAD_BUTTON_UP},
      {"DOWN", PAD_BUTTON_DOWN},   {"LEFT", PAD_BUTTON_LEFT},   {"RIGHT", PAD_BUTTON_RIGHT},
      {"DUP", PAD_BUTTON_UP},      {"DDOWN", PAD_BUTTON_DOWN},  {"DLEFT", PAD_BUTTON_LEFT},
      {"DRIGHT", PAD_BUTTON_RIGHT}};
  u16 buttons = 0;
  const picojson::value* v = Find(o, "buttons");
  if (!v)
    return 0;
  if (!v->is<picojson::array>())
    throw RequestError("'buttons' must be a list such as [\"A\", \"R\"]");
  for (const picojson::value& b : v->get<picojson::array>())
  {
    const std::string name = b.is<std::string>() ? b.get<std::string>() : "";
    bool found = false;
    for (const auto& [n, bit] : names)
    {
      if (name == n)
      {
        buttons |= bit;
        found = true;
      }
    }
    if (!found)
      throw RequestError(fmt::format("unknown button '{}'", name));
  }
  return buttons;
}

std::pair<u8, u8> ParseStick(const picojson::object& o, const char* key)
{
  const picojson::value* v = Find(o, key);
  if (!v)
    return {0x80, 0x80};
  if (!v->is<picojson::array>() || v->get<picojson::array>().size() != 2)
    throw RequestError(fmt::format("'{}' must be [x, y], each 0-255 with 128 centered", key));
  const auto& a = v->get<picojson::array>();
  return {static_cast<u8>(std::clamp<u32>(ToU32(a[0], key), 0, 255)),
          static_cast<u8>(std::clamp<u32>(ToU32(a[1], key), 0, 255))};
}

GCPadStatus ParsePad(const picojson::object& o)
{
  GCPadStatus pad = NeutralPad();
  pad.button = ParseButtons(o);
  std::tie(pad.stickX, pad.stickY) = ParseStick(o, "stick");
  std::tie(pad.substickX, pad.substickY) = ParseStick(o, "cstick");
  pad.triggerLeft = static_cast<u8>(GetU32(o, "l", (pad.button & PAD_TRIGGER_L) ? 255 : 0));
  pad.triggerRight = static_cast<u8>(GetU32(o, "r", (pad.button & PAD_TRIGGER_R) ? 255 : 0));
  pad.analogA = (pad.button & PAD_BUTTON_A) ? 0xFF : 0;
  pad.analogB = (pad.button & PAD_BUTTON_B) ? 0xFF : 0;
  return pad;
}

int GetPort(const picojson::object& o)
{
  const u32 port = GetU32(o, "port", 0);
  if (port > 3)
    throw RequestError("port must be 0-3 (controller 1-4)");
  return static_cast<int>(port);
}

// ---- Commands ----

picojson::object CmdStatus()
{
  picojson::object r;
  r["protocol"] = Num(PROTOCOL_VERSION);
  r["state"] = picojson::value(StateName(Core::GetState()));
  r["started"] = picojson::value(Core::IsRunningAndStarted());
  r["game_id"] = picojson::value(SConfig::GetInstance().GetGameID());
  {
    std::lock_guard lk(s_mutex);
    r["frame"] = Num(static_cast<double>(s_frame));
    r["running_request"] = picojson::value(s_run.active);
  }
  r["stat_files_dir"] = picojson::value(File::GetUserPath(D_MSSBFILES_IDX));
  r["hud_files_dir"] = picojson::value(File::GetUserPath(D_HUDFILES_IDX));
  r["user_dir"] = picojson::value(File::GetUserPath(D_USER_IDX));
  return r;
}

void WaitForPause()
{
  auto& cpu = Core::System::GetInstance().GetCPU();
  for (int i = 0; i < 500 && cpu.GetState() == CPU::State::Running; ++i)
    std::this_thread::sleep_for(std::chrono::milliseconds(2));
}

picojson::object CmdPause()
{
  Core::SetState(Core::State::Paused);
  WaitForPause();
  return CmdStatus();
}

picojson::object CmdResume()
{
  {
    std::lock_guard lk(s_mutex);
    s_break_pending = false;
  }
  Core::SetState(Core::State::Running);
  return CmdStatus();
}

picojson::object CmdRun(const picojson::object& o)
{
  if (!Core::IsRunningAndStarted())
    throw RequestError("the game isn't running yet");

  RunRequest req;
  req.max_frames = GetU32(o, "frames", 0);
  req.all = GetString(o, "mode", "any") == "all";
  const double timeout_s = Find(o, "timeout") && Find(o, "timeout")->is<double>() ?
                               Find(o, "timeout")->get<double>() :
                               300.0;

  {
    Core::CPUThreadGuard guard(Core::System::GetInstance());
    if (const picojson::value* until = Find(o, "until"))
    {
      if (!until->is<picojson::array>())
        throw RequestError("'until' must be a list of conditions");
      for (const picojson::value& cv : until->get<picojson::array>())
      {
        if (!cv.is<picojson::object>())
          throw RequestError("each condition must be an object");
        const auto& co = cv.get<picojson::object>();
        Condition c;
        c.addr = GetU32(co, "addr");
        c.size = SizeOf(co);
        c.op = GetString(co, "op", "==");
        c.value = GetU32(co, "value", 0);
        CheckAddress(guard, c.addr, c.size);
        c.last = ReadSized(guard, c.addr, c.size);
        req.conditions.push_back(c);
      }
    }
    if (const picojson::value* watch = Find(o, "watch"))
    {
      if (!watch->is<picojson::array>())
        throw RequestError("'watch' must be a list of {addr, size}");
      for (const picojson::value& wv : watch->get<picojson::array>())
      {
        if (!wv.is<picojson::object>())
          throw RequestError("each watch must be an object");
        const auto& wo = wv.get<picojson::object>();
        Watch w;
        w.addr = GetU32(wo, "addr");
        w.size = SizeOf(wo);
        CheckAddress(guard, w.addr, w.size);
        w.last = ReadSized(guard, w.addr, w.size);
        req.watches.push_back(w);
      }
    }
  }
  if (req.max_frames == 0 && req.conditions.empty())
    throw RequestError("give 'frames', 'until' or both");

  req.active = true;
  {
    std::lock_guard lk(s_mutex);
    if (s_run.active)
      throw RequestError("another run is in progress");
    s_run = std::move(req);
    s_break_pending = false;
  }

  const auto t0 = std::chrono::steady_clock::now();
  Core::SetState(Core::State::Running, false);

  std::unique_lock lk(s_mutex);
  const bool finished = s_cv.wait_for(lk, std::chrono::duration<double>(timeout_s),
                                      [] { return s_run.done || !s_running; });
  picojson::object r;
  if (!finished)
  {
    s_run.active = false;
    lk.unlock();
    Core::SetState(Core::State::Paused, false);
    WaitForPause();
    lk.lock();
  }
  const double elapsed =
      std::chrono::duration<double>(std::chrono::steady_clock::now() - t0).count();
  r["matched"] = picojson::value(s_run.matched);
  r["timed_out"] = picojson::value(!finished);
  r["frames_run"] = Num(static_cast<double>(s_run.frames_run));
  r["frame"] = Num(static_cast<double>(s_frame));
  r["seconds"] = Num(elapsed);
  if (!s_run.watches.empty())
  {
    r["trace"] = picojson::value(s_run.trace);
    r["trace_truncated"] = picojson::value(s_run.trace_truncated);
  }
  s_run = RunRequest{};
  lk.unlock();
  WaitForPause();
  return r;
}

picojson::object CmdRead(const picojson::object& o)
{
  const u32 addr = GetU32(o, "addr");
  const int size = SizeOf(o);
  const std::string type = GetString(o, "type", "");
  const u32 count = GetU32(o, "count", 1);
  if (count == 0 || count > 4096)
    throw RequestError("count must be 1-4096");

  Core::CPUThreadGuard guard(Core::System::GetInstance());
  CheckAddress(guard, addr, size * count);
  picojson::object r;
  if (count == 1 && !Find(o, "count"))
  {
    r["value"] = TypedValue(ReadSized(guard, addr, size), type, size);
  }
  else
  {
    picojson::array values;
    for (u32 i = 0; i < count; ++i)
      values.push_back(TypedValue(ReadSized(guard, addr + i * size, size), type, size));
    r["values"] = picojson::value(values);
  }
  return r;
}

picojson::object CmdReadBytes(const picojson::object& o)
{
  const u32 addr = GetU32(o, "addr");
  const u32 len = GetU32(o, "len");
  if (len == 0 || len > 0x100000)
    throw RequestError("len must be 1-1048576");
  Core::CPUThreadGuard guard(Core::System::GetInstance());
  CheckAddress(guard, addr, len);
  std::string hex;
  hex.reserve(len * 2);
  for (u32 i = 0; i < len; ++i)
    hex += fmt::format("{:02x}", ReadSized(guard, addr + i, 1));
  picojson::object r;
  r["hex"] = picojson::value(hex);
  return r;
}

picojson::object CmdWrite(const picojson::object& o)
{
  const u32 addr = GetU32(o, "addr");
  const int size = SizeOf(o);
  const std::string type = GetString(o, "type", "");
  const picojson::value* v = Find(o, "value");
  if (!v)
    throw RequestError("missing 'value'");
  u32 raw;
  if (type == "f32")
    raw = Common::BitCast<u32>(static_cast<float>(v->is<double>() ? v->get<double>() : 0.0));
  else if (v->is<double>() && v->get<double>() < 0)
    raw = static_cast<u32>(static_cast<s32>(v->get<double>()));
  else
    raw = ToU32(*v, "value");

  Core::CPUThreadGuard guard(Core::System::GetInstance());
  CheckAddress(guard, addr, size);
  const Location at = *Locate(guard, addr, size);
  switch (size)
  {
  case 1:
    PowerPC::MMU::HostTryWriteU8(guard, raw, at.addr, at.space);
    break;
  case 2:
    PowerPC::MMU::HostTryWriteU16(guard, raw, at.addr, at.space);
    break;
  default:
    PowerPC::MMU::HostTryWriteU32(guard, raw, at.addr, at.space);
    break;
  }
  picojson::object r;
  r["value"] = TypedValue(ReadSized(guard, addr, size), type, size);
  return r;
}

picojson::object CmdPad(const picojson::object& o)
{
  const int port = GetPort(o);
  const GCPadStatus pad = ParsePad(o);
  std::lock_guard lk(s_mutex);
  s_held_pads[port] = pad;
  return {};
}

picojson::object CmdPadClear(const picojson::object& o)
{
  std::lock_guard lk(s_mutex);
  if (Find(o, "port"))
  {
    const int port = GetPort(o);
    s_held_pads[port].reset();
    s_pad_scripts[port].clear();
  }
  else
  {
    s_held_pads = {};
    for (auto& script : s_pad_scripts)
      script.clear();
  }
  return {};
}

picojson::object CmdPadScript(const picojson::object& o)
{
  const int port = GetPort(o);
  const picojson::value* steps = Find(o, "steps");
  if (!steps || !steps->is<picojson::array>())
    throw RequestError("'steps' must be a list of {frames, buttons, stick, ...}");
  std::deque<PadStep> parsed;
  for (const picojson::value& sv : steps->get<picojson::array>())
  {
    if (!sv.is<picojson::object>())
      throw RequestError("each step must be an object");
    const auto& so = sv.get<picojson::object>();
    PadStep step;
    step.frames = std::max<u32>(1, GetU32(so, "frames", 1));
    step.pad = ParsePad(so);
    parsed.push_back(step);
  }
  std::lock_guard lk(s_mutex);
  if (!GetBool(o, "append", false))
    s_pad_scripts[port].clear();
  u64 total = 0;
  for (auto& step : parsed)
    s_pad_scripts[port].push_back(step);
  for (const auto& step : s_pad_scripts[port])
    total += step.frames;
  picojson::object r;
  r["queued_frames"] = Num(static_cast<double>(total));
  return r;
}

picojson::object CmdSaveState(const picojson::object& o)
{
  const std::string path = GetString(o, "path", "");
  if (path.empty())
    throw RequestError("missing 'path'");
  State::SaveAs(path, true);
  picojson::object r;
  r["path"] = picojson::value(path);
  r["exists"] = picojson::value(File::Exists(path));
  return r;
}

picojson::object CmdLoadState(const picojson::object& o)
{
  const std::string path = GetString(o, "path", "");
  if (path.empty() || !File::Exists(path))
    throw RequestError("missing or nonexistent 'path'");
  {
    std::lock_guard lk(s_mutex);
    for (auto& script : s_pad_scripts)
      script.clear();
  }
  State::LoadAs(path);
  picojson::object r;
  r["path"] = picojson::value(path);
  return r;
}

// The frame dumper saves the next frame presented, so the client runs a frame or two after this.
// Needs a video backend that renders (Metal, OGL), not Null
picojson::object CmdScreenshot(const picojson::object& o)
{
  const std::string path = GetString(o, "path", "");
  if (path.empty())
    throw RequestError("missing 'path'");
  if (!g_frame_dumper)
    throw RequestError("no frame dumper: start the emulator with a video backend that renders");
  File::Delete(path);
  g_frame_dumper->SaveScreenshot(path);
  picojson::object r;
  r["path"] = picojson::value(path);
  return r;
}

picojson::object CmdStop()
{
  Host_Message(HostMessageID::WMUserStop);
  return {};
}

picojson::object Dispatch(const std::string& cmd, const picojson::object& o)
{
  if (cmd == "status" || cmd == "hello")
    return CmdStatus();
  if (cmd == "pause")
    return CmdPause();
  if (cmd == "resume")
    return CmdResume();
  if (cmd == "run")
    return CmdRun(o);
  if (cmd == "read")
    return CmdRead(o);
  if (cmd == "read_bytes")
    return CmdReadBytes(o);
  if (cmd == "write")
    return CmdWrite(o);
  if (cmd == "pad")
    return CmdPad(o);
  if (cmd == "pad_clear")
    return CmdPadClear(o);
  if (cmd == "pad_script")
    return CmdPadScript(o);
  if (cmd == "save_state")
    return CmdSaveState(o);
  if (cmd == "load_state")
    return CmdLoadState(o);
  if (cmd == "screenshot")
    return CmdScreenshot(o);
  if (cmd == "stop")
    return CmdStop();
  throw RequestError(fmt::format("unknown cmd '{}'", cmd));
}

std::string HandleLine(const std::string& line)
{
  picojson::value req;
  picojson::object resp;
  const std::string err = picojson::parse(req, line);
  if (!err.empty() || !req.is<picojson::object>())
  {
    resp["ok"] = picojson::value(false);
    resp["error"] = picojson::value("request must be a JSON object: " + err);
    return picojson::value(resp).serialize();
  }
  const auto& o = req.get<picojson::object>();
  if (const picojson::value* id = Find(o, "id"))
    resp["id"] = *id;
  try
  {
    const std::string cmd = GetString(o, "cmd", "");
    picojson::object result = Dispatch(cmd, o);
    for (auto& [k, v] : result)
      resp[k] = v;
    resp["ok"] = picojson::value(true);
  }
  catch (const std::exception& e)
  {
    resp["ok"] = picojson::value(false);
    resp["error"] = picojson::value(std::string(e.what()));
  }
  return picojson::value(resp).serialize();
}

bool SendAll(socket_t s, const std::string& data)
{
  size_t sent = 0;
  while (sent < data.size())
  {
    const auto n = send(s, data.data() + sent, static_cast<int>(data.size() - sent), 0);
    if (n <= 0)
      return false;
    sent += static_cast<size_t>(n);
  }
  return true;
}

void ServeClient(socket_t client)
{
  std::string buffer;
  char chunk[4096];
  while (s_running)
  {
    const auto n = recv(client, chunk, sizeof(chunk), 0);
    if (n <= 0)
      break;
    buffer.append(chunk, static_cast<size_t>(n));
    size_t pos;
    while ((pos = buffer.find('\n')) != std::string::npos)
    {
      std::string line = buffer.substr(0, pos);
      buffer.erase(0, pos + 1);
      if (!line.empty() && line.back() == '\r')
        line.pop_back();
      if (line.empty())
        continue;
      if (!SendAll(client, HandleLine(line) + "\n"))
        return;
    }
  }
}

void ServerLoop()
{
  Common::SetCurrentThreadName("Bullpen");
  while (s_running)
  {
    const socket_t client = accept(s_listen_socket, nullptr, nullptr);
    if (client == INVALID_SOCK)
      continue;
    int one = 1;
    setsockopt(client, IPPROTO_TCP, TCP_NODELAY, reinterpret_cast<const char*>(&one), sizeof(one));
    ServeClient(client);
    CloseSocket(client);
  }
}

bool PrepareHudBoot(const std::string& path)
{
  std::string json;
  if (!ReadHUDFile(path, json))
  {
    fprintf(stderr, "Bullpen: can't read HUD file %s\n", path.c_str());
    return false;
  }
  picojson::value v;
  if (!picojson::parse(v, json).empty() || !v.is<picojson::object>())
  {
    fprintf(stderr, "Bullpen: HUD file isn't a JSON object\n");
    return false;
  }
  const auto& o = v.get<picojson::object>();
  const std::string away = GetString(o, "Away Player", "");
  const std::string home = GetString(o, "Home Player", "");
  const bool away_cpu = away == "CPU" || away.empty();
  const bool home_cpu = home == "CPU" || home.empty();
  if (away_cpu && home_cpu)
  {
    fprintf(stderr, "Bullpen: the HUD needs at least one human player\n");
    return false;
  }
  // Player 1 (controller 1) is the away player unless the away team is the CPU
  const std::string p1 = away_cpu ? home : away;
  const std::string p2 = away_cpu || home_cpu ? "" : home;

  MSBQuickMatchGameState state;
  if (!LoadStateFromHudJson(json, state, p1, p2))
  {
    fprintf(stderr, "Bullpen: the client's HUD loader refused %s (see the log)\n", path.c_str());
    return false;
  }
  Gecko::HUDState = state;
  Gecko::setFastResetFromHUD(true);

  // The stat tracker names local players from the local player config
  LocalPlayers::m_local_player_1 = LocalPlayers::LocalPlayers::Player{p1, "0"};
  LocalPlayers::m_local_player_2 =
      LocalPlayers::LocalPlayers::Player{p2.empty() ? "No Player Selected" : p2, "0"};
  fprintf(stderr, "Bullpen: booting from HUD %s (P1=%s, P2=%s)\n", path.c_str(), p1.c_str(),
          p2.empty() ? "CPU" : p2.c_str());
  return true;
}
}  // namespace

bool Start(const Options& options)
{
  // The tracker writes its files with WriteStringToFile, which doesn't create folders. The Qt
  // frontend makes them at startup; NoGUI doesn't
  File::CreateFullPath(File::GetUserPath(D_MSSBFILES_IDX));
  File::CreateFullPath(File::GetUserPath(D_HUDFILES_IDX));

  if (!options.hud_path.empty() && !PrepareHudBoot(options.hud_path))
    return false;

  s_socket_context.emplace();
  s_listen_socket = socket(AF_INET, SOCK_STREAM, IPPROTO_TCP);
  if (s_listen_socket == INVALID_SOCK)
  {
    fprintf(stderr, "Bullpen: can't create a socket\n");
    return false;
  }
  int one = 1;
  setsockopt(s_listen_socket, SOL_SOCKET, SO_REUSEADDR, reinterpret_cast<const char*>(&one),
             sizeof(one));
  sockaddr_in addr{};
  addr.sin_family = AF_INET;
  addr.sin_port = htons(options.port);
  addr.sin_addr.s_addr = htonl(INADDR_LOOPBACK);  // never reachable from another machine
  if (bind(s_listen_socket, reinterpret_cast<sockaddr*>(&addr), sizeof(addr)) != 0 ||
      listen(s_listen_socket, 1) != 0)
  {
    fprintf(stderr, "Bullpen: can't listen on 127.0.0.1:%u\n", options.port);
    CloseSocket(s_listen_socket);
    s_listen_socket = INVALID_SOCK;
    return false;
  }

  {
    std::lock_guard lk(s_mutex);
    s_frame = 0;
    s_break_pending = options.start_paused;
    s_run = RunRequest{};
  }
  if (options.no_replays)
    Gecko::setDisableReplaysLocal(true);
  s_running = true;
  s_active = true;
  s_server_thread = std::thread(ServerLoop);
  fprintf(stderr, "BULLPEN READY 127.0.0.1:%u\n", options.port);
  fflush(stderr);
  return true;
}

void Shutdown()
{
  if (!s_active)
    return;
  s_running = false;
  s_active = false;
  s_cv.notify_all();
#ifdef _WIN32
  shutdown(s_listen_socket, SD_BOTH);
#else
  shutdown(s_listen_socket, SHUT_RDWR);
#endif
  CloseSocket(s_listen_socket);
  s_listen_socket = INVALID_SOCK;
  if (s_server_thread.joinable())
    s_server_thread.detach();  // a client may still be connected; the process is exiting
}

bool IsActive()
{
  return s_active;
}

void OnFrame(const Core::CPUThreadGuard& guard)
{
  if (!s_active)
    return;

  bool do_break = false;
  {
    std::lock_guard lk(s_mutex);
    ++s_frame;

    // Advance controller scripts by one frame
    for (auto& script : s_pad_scripts)
    {
      if (!script.empty() && --script.front().frames == 0)
        script.pop_front();
    }

    if (s_break_pending)
    {
      s_break_pending = false;
      do_break = true;
    }

    if (s_run.active)
    {
      ++s_run.frames_run;
      for (Watch& w : s_run.watches)
      {
        const u32 v = ReadSized(guard, w.addr, w.size);
        if (v != w.last)
        {
          if (s_run.trace.size() < MAX_TRACE)
          {
            picojson::object t;
            t["frame"] = Num(static_cast<double>(s_frame));
            t["addr"] = picojson::value(fmt::format("0x{:08X}", w.addr));
            t["old"] = Num(w.last);
            t["new"] = Num(v);
            s_run.trace.emplace_back(t);
          }
          else
          {
            s_run.trace_truncated = true;
          }
          w.last = v;
        }
      }

      bool matched = false;
      if (!s_run.conditions.empty())
      {
        matched = s_run.all;
        for (Condition& c : s_run.conditions)
        {
          const u32 v = ReadSized(guard, c.addr, c.size);
          const bool holds = Holds(c, v);
          c.last = v;
          if (s_run.all)
            matched = matched && holds;
          else
            matched = matched || holds;
        }
      }

      if (matched || (s_run.max_frames != 0 && s_run.frames_run >= s_run.max_frames))
      {
        s_run.matched = matched;
        s_run.active = false;
        s_run.done = true;
        do_break = true;
      }
    }
  }

  if (do_break)
  {
    guard.GetSystem().GetCPU().Break();
    s_cv.notify_all();
  }
}

void ApplyPadOverride(int port, GCPadStatus* status)
{
  if (!s_active || port < 0 || port > 3)
    return;
  std::lock_guard lk(s_mutex);
  // With Bullpen on, the client owns the pads: anything it hasn't set is neutral
  if (!s_pad_scripts[port].empty())
    *status = s_pad_scripts[port].front().pad;
  else if (s_held_pads[port])
    *status = *s_held_pads[port];
  else
    *status = NeutralPad();
}
}  // namespace Bullpen
