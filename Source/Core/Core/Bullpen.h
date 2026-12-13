// Copyright 2026 Project Rio
// SPDX-License-Identifier: GPL-2.0-or-later

// Bullpen: a control server for driving the emulator from a test harness or an agent.
//
// When started (dolphin-emu-nogui --bullpen-port N), the emulator listens on 127.0.0.1:N for
// newline-delimited JSON requests, one connection at a time. A client can pause the game, run it
// for a number of frames or until memory conditions hold, read and write game memory, hold or
// script controller inputs, and save and load states. The Python side (bullpen) knows the game;
// this file only knows frames, memory and pads.
//
// It can also boot straight into a game state from a HUD file (--bullpen-hud), through the same boot
// code Fast Reset uses.

#pragma once

#include <optional>
#include <string>

#include "Common/CommonTypes.h"

struct GCPadStatus;

namespace Core
{
class CPUThreadGuard;
}

namespace Bullpen
{
struct Options
{
  u16 port = 0;
  // A HUD file (hud.json or decoded.hud.json) to boot into, via the Fast Reset boot code
  std::string hud_path;
  // Break before the first frame runs, so a client controls the game from frame 0
  bool start_paused = false;
  // Turn on the client's Disable Replays option (its built-in gecko code), as players can
  bool no_replays = false;
};

// Host thread, before boot. Returns false (with a message on stderr) if the HUD can't be loaded
// or the port can't be bound.
bool Start(const Options& options);
void Shutdown();
bool IsActive();

// CPU thread, once per emulated frame (from RunRioFunctions)
void OnFrame(const Core::CPUThreadGuard& guard);

// SI thread (CPU thread), on every controller poll: replaces the pad's state with the one the
// client set, if any
void ApplyPadOverride(int port, GCPadStatus* status);
}  // namespace Bullpen
