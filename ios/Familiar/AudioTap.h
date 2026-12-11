// The app's one Objective-C function, for the one call Swift cannot make safely (Mic Open Crash, Dec 6).
#import <AVFAudio/AVFAudio.h>

NS_ASSUME_NONNULL_BEGIN

/// `-[AVAudioNode installTapOnBus:bufferSize:format:block:]`, with any Objective-C exception it raises returned as an
/// error instead of ending the app. AVFAudio raises when the node refuses the tap (on Sun Dec 6, iOS 27.2.1:
/// "Failed to create tap due to format mismatch", the input's format having moved under the open), and Swift cannot
/// catch an Objective-C exception. Returns NO with `error` set to the exception's name and reason.
BOOL FamiliarInstallTap(AVAudioNode *node, AVAudioNodeBus bus, AVAudioFrameCount bufferSize,
                        AVAudioFormat *_Nullable format, AVAudioNodeTapBlock block, NSError **error);

NS_ASSUME_NONNULL_END
