// Copyright 2019 Dolphin Emulator Project
// SPDX-License-Identifier: GPL-2.0-or-later

#import <Cocoa/Cocoa.h>

@interface ViewController : NSViewController

// Built in code in viewDidLoad. The window keeps them alive as subviews.
@property(assign) NSProgressIndicator* progressCurrent;
@property(assign) NSTextField* labelProgress;

- (void)SetDescription:(NSString*)string;

- (void)SetTotalMarquee:(bool)marquee;
- (void)SetCurrentMarquee:(bool)marquee;

- (void)SetTotalProgress:(double)current total:(double)total;
- (void)SetCurrentProgress:(double)current total:(double)total;

@end
