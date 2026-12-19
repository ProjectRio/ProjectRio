// Copyright 2019 Dolphin Emulator Project
// SPDX-License-Identifier: GPL-2.0-or-later

#import "AppDelegate.h"

#include "UpdaterCommon/UpdaterCommon.h"

#include <Cocoa/Cocoa.h>
#include <string>
#include <vector>

// Refer to docs/autoupdate_overview.md for a detailed overview of the autoupdate process

@interface AppDelegate ()

@end

@implementation AppDelegate

- (void)applicationDidFinishLaunching:(NSNotification*)aNotification
{
  NSArray* arguments = [[NSProcessInfo processInfo] arguments];

  __block std::vector<std::string> args;
  [arguments
      enumerateObjectsUsingBlock:^(NSString* _Nonnull obj, NSUInteger idx, BOOL* _Nonnull stop) {
        args.push_back(std::string([obj UTF8String]));
      }];

  dispatch_queue_t queue = dispatch_get_global_queue(DISPATCH_QUEUE_PRIORITY_DEFAULT, 0ul);
  dispatch_async(queue, ^{
    RunUpdater(args);
    // A delayed perform needs a run loop, and this background thread has none, so ask the main
    // thread to quit. Otherwise the updater, which has no Dock icon, never exits when RunUpdater
    // returns early (for example when it refuses its arguments).
    // If an error alert is up, it quits the updater once it's dismissed.
    dispatch_async(dispatch_get_main_queue(), ^{
      if (NSApp.windows.firstObject.attachedSheet)
        return;
      [NSApp terminate:nil];
    });
  });
}

- (void)applicationWillTerminate:(NSNotification*)aNotification
{
}

@end
