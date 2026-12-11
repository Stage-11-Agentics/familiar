#import "AudioTap.h"

BOOL FamiliarInstallTap(AVAudioNode *node, AVAudioNodeBus bus, AVAudioFrameCount bufferSize,
                        AVAudioFormat *_Nullable format, AVAudioNodeTapBlock block, NSError **error) {
    @try {
#if __IPHONE_OS_VERSION_MAX_ALLOWED >= 270000
        // iOS 27 refuses with an error, raising nothing, when it is given somewhere to put one (the old form passes
        // none, which is what raised on Dec 6). Still inside @try for anything else it raises.
        if (@available(iOS 27.0, *)) {
            if (error) return [node installTapOnBus:bus bufferSize:bufferSize format:format error:error block:block];
        }
#endif
#pragma clang diagnostic push
#pragma clang diagnostic ignored "-Wdeprecated-declarations"
        // Deprecated in the iOS 27 SDK for the form above, which iOS 26 lacks.
        [node installTapOnBus:bus bufferSize:bufferSize format:format block:block];
#pragma clang diagnostic pop
        return YES;
    } @catch (NSException *exception) {
        if (error) {
            NSString *reason = exception.reason ?: @"no reason given";
            *error = [NSError errorWithDomain:exception.name code:1
                                     userInfo:@{NSLocalizedDescriptionKey: reason}];
        }
        return NO;
    }
}
