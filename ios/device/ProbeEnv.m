// The device probe's guard (scripts/device-drive). Compiled only into the probe build, the app as `ai.stage11.familiar.probe`
// ("Familiar Probe") that scripts/device-drive installs on the real phone for the UI checks and removes again; never into
// Familiar itself, whose sources and project.yml do not name this folder.
//
// It runs before main, in the app's own process, and changes only this process's environment and this app's own
// defaults:
// 1. The server. The probe build names its test server in its Info.plist (`FamiliarProbeServer`). A launch that names
//    none gets it (so a probe opened by hand never falls back to LaunchConfig.standingServer, the standing server on
//    :8795), and a launch that names any other server, but for FamiliarCheck's unroutable default on 127.0.0.1, ends
//    the app at once.
//    The build also has LaunchConfig.standingServer rewritten to its test server, and the drive fails a build whose
//    products still hold `:8795/ws`, so a Release build (which reads no environment) cannot reach :8795 either.
//    FAMILIAR_WORDS is pinned to off.
// 2. The stand-in audio. FAMILIAR_INPUT_FILE=bundle:<name> becomes the absolute path of <name> in this app's bundle (the
//    checks' generated clip, packed into the probe build): on the phone a UI test cannot name a path the app can read.
// 3. The screen. The Menu's Screen setting defaults to STAYS ON in this build (a registered default, so FAMILIAR_RESET
//    leaves it), so the phone does not lock under a UI test while a session records.
#import <Foundation/Foundation.h>
#include <stdlib.h>
#include <string.h>

static void probe_refuse(NSString *why) {
    NSLog(@"familiar-probe: refusing to run: %@", why);
    abort();
}

__attribute__((constructor)) static void familiar_probe_environment(void) {
    @autoreleasepool {
        NSBundle *bundle = NSBundle.mainBundle;
        NSString *own = [bundle objectForInfoDictionaryKey:@"FamiliarProbeServer"];
        if (![own isKindOfClass:NSString.class] || own.length == 0) {
            probe_refuse(@"the build names no FamiliarProbeServer");
        }
        if ([own containsString:@":8795"]) {
            probe_refuse(@"the build names the standing server (:8795)");
        }

        // getenv and setenv only: nothing here reads NSProcessInfo, so nothing caches the environment before main.
        const char *server = getenv("FAMILIAR_SERVER");
        if (server == NULL || server[0] == '\0') {
            setenv("FAMILIAR_SERVER", own.UTF8String, 1);
        } else if (strcmp(server, own.UTF8String) != 0 && strncmp(server, "ws://127.0.0.1:", 15) != 0) {
            probe_refuse([NSString stringWithFormat:@"FAMILIAR_SERVER %s is not the probe's server %@", server, own]);
        }

        // Words: off, always (a `relay:host:port` would open a raw connection anywhere; the phone's own recognizer would
        // ask for speech permission). Unset becomes off; anything else ends the app.
        const char *words = getenv("FAMILIAR_WORDS");
        if (words == NULL || words[0] == '\0') {
            setenv("FAMILIAR_WORDS", "off", 1);
        } else if (strcmp(words, "off") != 0) {
            probe_refuse([NSString stringWithFormat:@"FAMILIAR_WORDS %s: the probe runs with Words off", words]);
        }

        const char *input = getenv("FAMILIAR_INPUT_FILE");
        if (input != NULL && strncmp(input, "bundle:", 7) == 0) {
            NSString *name = [NSString stringWithUTF8String:input + 7];
            NSString *path = [bundle.resourcePath stringByAppendingPathComponent:name.lastPathComponent];
            if (![NSFileManager.defaultManager fileExistsAtPath:path]) {
                probe_refuse([NSString stringWithFormat:@"no %@ in the probe's bundle", name]);
            }
            setenv("FAMILIAR_INPUT_FILE", path.fileSystemRepresentation, 1);
        }

        [NSUserDefaults.standardUserDefaults registerDefaults:@{@"familiar.screen": @"on"}];
    }
}
