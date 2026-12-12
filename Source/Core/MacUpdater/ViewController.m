// Copyright 2019 Dolphin Emulator Project
// SPDX-License-Identifier: GPL-2.0-or-later

#import "ViewController.h"

// The window follows the layout of a standard macOS progress panel: the app icon on the left, then
// a bold title, one progress bar and a line of small secondary text. The updater reports two kinds
// of progress, but on macOS only the current step carries information (the bytes downloaded, or an
// indeterminate bar while verifying, unpacking and installing), so one bar shows all of it.

static const CGFloat kMargin = 20;
static const CGFloat kIconSize = 64;
static const CGFloat kContentWidth = 340;

@implementation ViewController
{
  NSTextField* _titleLabel;
  NSTextField* _detailLabel;
  NSByteCountFormatter* _byteFormatter;
}

static NSTextField* MakeLabel(NSFont* font, NSColor* color)
{
  NSTextField* label = [NSTextField labelWithString:@""];
  label.font = font;
  label.textColor = color;
  label.lineBreakMode = NSLineBreakByTruncatingMiddle;
  label.translatesAutoresizingMaskIntoConstraints = NO;
  [label setContentCompressionResistancePriority:NSLayoutPriorityDefaultLow
                                  forOrientation:NSLayoutConstraintOrientationHorizontal];
  return label;
}

- (void)viewDidLoad
{
  [super viewDidLoad];

  NSView* view = self.view;

  NSImageView* icon = [NSImageView imageViewWithImage:NSApp.applicationIconImage];
  icon.imageScaling = NSImageScaleProportionallyUpOrDown;
  icon.translatesAutoresizingMaskIntoConstraints = NO;

  _titleLabel = MakeLabel([NSFont boldSystemFontOfSize:NSFont.systemFontSize], NSColor.labelColor);
  _titleLabel.stringValue = @"Updating Project Rio";

  NSFont* small = [NSFont systemFontOfSize:NSFont.smallSystemFontSize];
  NSTextField* status = MakeLabel(small, NSColor.secondaryLabelColor);
  status.stringValue = @"Preparing…";

  _detailLabel = MakeLabel([NSFont monospacedDigitSystemFontOfSize:NSFont.smallSystemFontSize
                                                            weight:NSFontWeightRegular],
                           NSColor.secondaryLabelColor);
  _detailLabel.alignment = NSTextAlignmentRight;
  [_detailLabel setContentCompressionResistancePriority:NSLayoutPriorityRequired
                                         forOrientation:NSLayoutConstraintOrientationHorizontal];
  [_detailLabel setContentHuggingPriority:NSLayoutPriorityRequired
                           forOrientation:NSLayoutConstraintOrientationHorizontal];

  // The view keeps the bar and the status line alive once they are added, so hold them in
  // locals until then.
  NSProgressIndicator* bar = [[NSProgressIndicator alloc] init];
  bar.style = NSProgressIndicatorStyleBar;
  bar.indeterminate = YES;
  bar.minValue = 0;
  bar.maxValue = 1;
  bar.translatesAutoresizingMaskIntoConstraints = NO;

  for (NSView* subview in @[ icon, _titleLabel, bar, status, _detailLabel ])
    [view addSubview:subview];
  _progressCurrent = bar;
  _labelProgress = status;

  [NSLayoutConstraint activateConstraints:@[
    [icon.leadingAnchor constraintEqualToAnchor:view.leadingAnchor constant:kMargin],
    [icon.topAnchor constraintEqualToAnchor:view.topAnchor constant:kMargin],
    [icon.widthAnchor constraintEqualToConstant:kIconSize],
    [icon.heightAnchor constraintEqualToConstant:kIconSize],
    [view.bottomAnchor constraintGreaterThanOrEqualToAnchor:icon.bottomAnchor constant:kMargin],

    [_titleLabel.leadingAnchor constraintEqualToAnchor:icon.trailingAnchor constant:16],
    [_titleLabel.trailingAnchor constraintEqualToAnchor:view.trailingAnchor constant:-kMargin],
    [_titleLabel.topAnchor constraintEqualToAnchor:view.topAnchor constant:kMargin + 2],

    [_progressCurrent.leadingAnchor constraintEqualToAnchor:_titleLabel.leadingAnchor],
    [_progressCurrent.trailingAnchor constraintEqualToAnchor:_titleLabel.trailingAnchor],
    [_progressCurrent.topAnchor constraintEqualToAnchor:_titleLabel.bottomAnchor constant:10],
    [_progressCurrent.widthAnchor constraintEqualToConstant:kContentWidth],

    [_labelProgress.leadingAnchor constraintEqualToAnchor:_titleLabel.leadingAnchor],
    [_labelProgress.topAnchor constraintEqualToAnchor:_progressCurrent.bottomAnchor constant:6],
    [_detailLabel.leadingAnchor constraintGreaterThanOrEqualToAnchor:_labelProgress.trailingAnchor
                                                            constant:8],
    [_detailLabel.trailingAnchor constraintEqualToAnchor:_titleLabel.trailingAnchor],
    [_detailLabel.firstBaselineAnchor constraintEqualToAnchor:_labelProgress.firstBaselineAnchor],
    [view.bottomAnchor constraintGreaterThanOrEqualToAnchor:_labelProgress.bottomAnchor
                                                   constant:kMargin],
  ]];

  _byteFormatter = [[NSByteCountFormatter alloc] init];
  _byteFormatter.countStyle = NSByteCountFormatterCountStyleFile;
}

- (void)viewWillAppear
{
  [super viewWillAppear];

  // Set up here rather than in viewDidLoad, where the view isn't in its window yet.
  NSWindow* window = self.view.window;
  window.title = @"Project Rio Updater";
  window.titleVisibility = NSWindowTitleHidden;
  window.titlebarAppearsTransparent = YES;
  window.styleMask |= NSWindowStyleMaskFullSizeContentView;
  window.movableByWindowBackground = YES;
  window.level = kCGMainMenuWindowLevel - 1;
  [window setContentSize:self.view.fittingSize];
  window.collectionBehavior = NSWindowCollectionBehaviorStationary |
                              NSWindowCollectionBehaviorCanJoinAllSpaces |
                              NSWindowCollectionBehaviorFullScreenAuxiliary;
  [window center];
}

- (void)SetDescription:(NSString*)string
{
  // The shared updater code names the package file while downloading and checking it, and writes
  // "..." where macOS text uses an ellipsis. Players don't need the file name.
  if ([string hasPrefix:@"Downloading "])
    string = @"Downloading update…";
  else if ([string hasPrefix:@"Verifying "] && ![string isEqualToString:@"Verifying update..."])
    string = @"Verifying download…";
  else if ([string isEqualToString:@"Done!"])
  {
    string = @"Update complete.";
    _titleLabel.stringValue = @"Project Rio is up to date";
  }
  _labelProgress.stringValue = [string stringByReplacingOccurrencesOfString:@"..." withString:@"…"];
}

- (void)SetTotalMarquee:(bool)marquee
{
  // Only the current step is shown on macOS.
}

- (void)SetCurrentMarquee:(bool)marquee
{
  _progressCurrent.indeterminate = marquee;
  if (marquee)
  {
    [_progressCurrent startAnimation:nil];
    _detailLabel.stringValue = @"";
  }
  else
  {
    [_progressCurrent stopAnimation:nil];
  }
}

- (void)SetTotalProgress:(double)current total:(double)total
{
  // Only the current step is shown on macOS.
}

- (void)SetCurrentProgress:(double)current total:(double)total
{
  _progressCurrent.maxValue = total > 0 ? total : 1;
  _progressCurrent.doubleValue = current;

  // Downloads report bytes. Other steps reset the bar to 0 of 1 or fill it as 1 of 1.
  if (total > 1)
  {
    _detailLabel.stringValue = [NSString
        stringWithFormat:@"%@ of %@", [_byteFormatter stringFromByteCount:(long long)current],
                         [_byteFormatter stringFromByteCount:(long long)total]];
  }
  else
  {
    _detailLabel.stringValue = @"";
  }
}

@end
