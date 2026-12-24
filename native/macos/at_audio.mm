// Core Audio for Audio Tower on macOS: what the Windows build reads from MMDevice, WASAPI
// process loopback and the volume engine. C ABI for ctypes (platforms/macos/coreaudio.py).
//
// - Devices and the processes that play or record, as JSON (AudioObject properties).
// - Default output, device volume and mute (the same public properties Sound settings set).
// - Process taps (macOS 14.2+, AudioHardwareCreateProcessTap): the sound of chosen
//   processes, or of everything but chosen processes, as 48 kHz stereo int16 with the host
//   time of the first frame. A tap may mute its processes and play them again at another
//   gain on one output device (the app mixer), and a tap of one device's stream is its meter.
//
// macOS gives a tap silence until the user allows the app to record system audio
// (NSAudioCaptureUsageDescription); nothing here can tell that silence from a quiet system.
#import <AppKit/AppKit.h>
#import <CoreAudio/AudioHardwareTapping.h>
#import <CoreAudio/CATapDescription.h>
#import <CoreAudio/CoreAudio.h>
#import <Foundation/Foundation.h>
#include <atomic>
#include <cmath>
#include <cstring>
#include <libproc.h>
#include <mach/mach_time.h>
#include <map>
#include <memory>
#include <mutex>
#include <vector>

#define AT_API extern "C" __attribute__((visibility("default")))

namespace {

const UInt32 kRate = 48000;
const UInt32 kRing = kRate * 10;  // frames kept for a reader that is late

AudioObjectPropertyAddress addr(AudioObjectPropertySelector s,
                                AudioObjectPropertyScope scope = kAudioObjectPropertyScopeGlobal) {
    return {s, scope, kAudioObjectPropertyElementMain};
}

template <typename T> bool get(AudioObjectID obj, AudioObjectPropertyAddress a, T* value) {
    UInt32 size = sizeof(T);
    return AudioObjectHasProperty(obj, &a) && AudioObjectGetPropertyData(obj, &a, 0, NULL, &size, value) == noErr;
}

NSString* text(AudioObjectID obj, AudioObjectPropertySelector s) {
    CFStringRef value = NULL;
    if (!get(obj, addr(s), &value) || !value) return @"";
    return (__bridge_transfer NSString*)value;
}

std::vector<AudioObjectID> list(AudioObjectID obj, AudioObjectPropertyAddress a) {
    UInt32 size = 0;
    if (AudioObjectGetPropertyDataSize(obj, &a, 0, NULL, &size) != noErr || !size) return {};
    std::vector<AudioObjectID> ids(size / sizeof(AudioObjectID));
    if (AudioObjectGetPropertyData(obj, &a, 0, NULL, &size, ids.data()) != noErr) return {};
    ids.resize(size / sizeof(AudioObjectID));
    return ids;
}

UInt32 channels(AudioObjectID device, AudioObjectPropertyScope scope) {
    AudioObjectPropertyAddress a = addr(kAudioDevicePropertyStreamConfiguration, scope);
    UInt32 size = 0;
    if (AudioObjectGetPropertyDataSize(device, &a, 0, NULL, &size) != noErr || !size) return 0;
    std::vector<char> raw(size);
    AudioBufferList* buffers = (AudioBufferList*)raw.data();
    if (AudioObjectGetPropertyData(device, &a, 0, NULL, &size, buffers) != noErr) return 0;
    UInt32 total = 0;
    for (UInt32 i = 0; i < buffers->mNumberBuffers; i++) total += buffers->mBuffers[i].mNumberChannels;
    return total;
}

NSString* fourcc(UInt32 code) {
    if (!code) return @"";
    char s[5] = {char(code >> 24), char(code >> 16), char(code >> 8), char(code), 0};
    return [NSString stringWithCString:s encoding:NSMacOSRomanStringEncoding] ?: @"";
}

AudioObjectID deviceByUID(const char* uid) {
    if (!uid || !*uid) return kAudioObjectUnknown;
    AudioObjectPropertyAddress a = addr(kAudioHardwarePropertyTranslateUIDToDevice);
    CFStringRef key = CFStringCreateWithCString(NULL, uid, kCFStringEncodingUTF8);
    AudioObjectID device = kAudioObjectUnknown;
    UInt32 size = sizeof(device);
    AudioObjectGetPropertyData(kAudioObjectSystemObject, &a, sizeof(key), &key, &size, &device);
    CFRelease(key);
    return device;
}

// The volume Sound settings shows: the device's main volume, else its first channels'.
bool volumeAddress(AudioObjectID device, AudioObjectPropertyScope scope, AudioObjectPropertyAddress* found) {
    for (AudioObjectPropertySelector s : {(AudioObjectPropertySelector)'vmvc', (AudioObjectPropertySelector)kAudioDevicePropertyVolumeScalar}) {
        for (UInt32 element : {0u, 1u}) {
            AudioObjectPropertyAddress a = {s, scope, element};
            if (AudioObjectHasProperty(device, &a)) { *found = a; return true; }
        }
    }
    return false;
}

int copyOut(NSString* json, char* buffer, int capacity) {
    const char* utf8 = json.UTF8String;
    int need = (int)strlen(utf8) + 1;
    if (buffer && capacity >= need) memcpy(buffer, utf8, need);
    return need;
}

int fail(char* error, int capacity, NSString* message, OSStatus status = 0) {
    if (error && capacity > 0) {
        NSString* full = status ? [NSString stringWithFormat:@"%@ (%d)", message, (int)status] : message;
        strlcpy(error, full.UTF8String, capacity);
    }
    return 0;
}

double hostSeconds(UInt64 host) {
    static mach_timebase_info_data_t base;
    if (!base.denom) mach_timebase_info(&base);
    return (double)host * base.numer / base.denom / 1e9;
}

struct Tap {
    AudioObjectID tap = kAudioObjectUnknown, device = kAudioObjectUnknown;
    AudioDeviceIOProcID proc = NULL;
    bool keep = true;              // fill the ring for a reader
    std::atomic<float> gain{1.f};  // play-through gain
    std::atomic<float> peak{0.f};
    std::atomic<double> start{0.0};
    std::atomic<double> energy{0.0};
    std::atomic<uint64_t> samples{0};
    bool primed = false;  // live reads: the cushion is filled (the reader's thread only)
    std::atomic<bool> live{false};  // read as it plays: no pause fill, no backlog
    std::atomic<uint64_t> counted{0};  // frames delivered, for the start estimate
    std::atomic<uint64_t> written{0}, read{0}, dropped{0};
    std::vector<int16_t> ring;
    Tap() : ring(kRing * 2) {}

    void silence(uint64_t frames) {
        counted.fetch_add(frames);
        samples.fetch_add(frames * 2);
        if (!keep) return;
        uint64_t w = written.load(), fill = std::min<uint64_t>(frames, kRing);
        for (uint64_t i = 0; i < fill; i++) {
            size_t at = (size_t)((w + frames - fill + i) % kRing) * 2;
            ring[at] = ring[at + 1] = 0;
        }
        written.store(w + frames);
        if (written.load() - read.load() > kRing) {
            uint64_t lost = written.load() - read.load() - kRing;
            read.fetch_add(lost);
            dropped.fetch_add(lost);
        }
    }

    void push(const AudioBufferList* in, const AudioTimeStamp* when) {
        if (!in || !in->mNumberBuffers) return;
        // The streams of the device a replay plays on come first (its microphone, or a
        // cable's own loopback); the tap's one stereo stream is always the last.
        const AudioBuffer& first = in->mBuffers[in->mNumberBuffers - 1];
        if (!first.mData) return;
        UInt32 perBuffer = first.mNumberChannels ? first.mNumberChannels : 1;
        UInt32 frames = first.mDataByteSize / (sizeof(float) * perBuffer);
        if (!frames) return;
        // The timeline is frames / 48000 from when the tap was opened (start). Core Audio
        // only runs the tap while a tapped process plays, so a block whose stamp is later
        // than the frames so far account for follows a pause: that pause is put in as
        // silence first, and frame k stays at start + k / 48000.
        double stamp = when && (when->mFlags & kAudioTimeStampHostTimeValid)
            ? hostSeconds(when->mHostTime) : hostSeconds(mach_absolute_time());
        int64_t gap = (int64_t)std::llround((stamp - start.load()) * kRate) - (int64_t)counted.load();
        if (gap > 2048 && !live.load()) silence((uint64_t)gap);
        counted.fetch_add(frames);
        const float* left = (const float*)first.mData;
        const float* right = left;
        UInt32 step = perBuffer;
        if (perBuffer >= 2) right = left + 1;
        float top = peak.load();
        double sum = 0;
        uint64_t w = written.load();
        if (keep && w + frames - read.load() > kRing) {  // the reader stopped: drop the oldest
            uint64_t lost = w + frames - read.load() - kRing;
            read.fetch_add(lost);
            dropped.fetch_add(lost);
        }
        for (UInt32 i = 0; i < frames; i++) {
            float l = left[i * step], r = right[i * step];
            top = std::max(top, std::max(std::fabs(l), std::fabs(r)));
            sum += (double)l * l + (double)r * r;
            if (keep) {
                size_t at = (size_t)((w + i) % kRing) * 2;
                ring[at] = (int16_t)std::lrintf(std::clamp(l, -1.f, 1.f) * 32767.f);
                ring[at + 1] = (int16_t)std::lrintf(std::clamp(r, -1.f, 1.f) * 32767.f);
            }
        }
        peak.store(top);
        energy.store(energy.load() + sum);
        samples.fetch_add((uint64_t)frames * 2);
        if (keep) written.store(w + frames);
    }

    void play(const AudioBufferList* in, AudioBufferList* out) {
        if (!out) return;
        float g = gain.load();
        const AudioBuffer* i = in && in->mNumberBuffers ? &in->mBuffers[in->mNumberBuffers - 1] : nullptr;
        UInt32 ic = i && i->mNumberChannels ? i->mNumberChannels : 1, channel = 0;
        for (UInt32 b = 0; b < out->mNumberBuffers; b++) {
            AudioBuffer& o = out->mBuffers[b];
            UInt32 oc = o.mNumberChannels ? o.mNumberChannels : 1, base = channel;
            channel += oc;
            if (!o.mData) continue;
            memset(o.mData, 0, o.mDataByteSize);
            if (!i || !i->mData || g == 0.f) continue;
            UInt32 frames = std::min(i->mDataByteSize / (4 * ic), o.mDataByteSize / (4 * oc));
            const float* x = (const float*)i->mData;
            float* y = (float*)o.mData;
            // Left and right on the device's first two channels, wherever its streams split;
            // an interface's further outputs stay silent.
            for (UInt32 c = 0; c < oc && base + c < 2; c++)
                for (UInt32 f = 0; f < frames; f++)
                    y[f * oc + c] = std::clamp(x[f * ic + std::min(base + c, ic - 1)] * g, -1.f, 1.f);
        }
    }

    void close() {
        if (device != kAudioObjectUnknown) {
            if (proc) {
                AudioDeviceStop(device, proc);
                AudioDeviceDestroyIOProcID(device, proc);
            }
            AudioHardwareDestroyAggregateDevice(device);
        }
        if (tap != kAudioObjectUnknown) AudioHardwareDestroyProcessTap(tap);
        device = tap = kAudioObjectUnknown;
        proc = NULL;
    }
};

std::mutex gLock;
std::map<int, std::shared_ptr<Tap>> gTaps;  // a close never frees a tap mid-read
int gNext = 1;

std::shared_ptr<Tap> find(int handle) {
    std::lock_guard<std::mutex> guard(gLock);
    auto it = gTaps.find(handle);
    return it == gTaps.end() ? nullptr : it->second;
}

// Leave the played device's own inputs off: replaying an app must not open a microphone.
void onlyTapInput(AudioObjectID device, AudioDeviceIOProcID proc) {
    AudioObjectPropertyAddress a = addr(kAudioDevicePropertyIOProcStreamUsage, kAudioObjectPropertyScopeInput);
    UInt32 size = 0;
    if (AudioObjectGetPropertyDataSize(device, &a, 0, NULL, &size) != noErr || !size) return;
    std::vector<uint8_t> data(size);
    auto* usage = (AudioHardwareIOProcStreamUsage*)data.data();
    usage->mIOProc = (void*)proc;
    if (AudioObjectGetPropertyData(device, &a, 0, NULL, &size, usage) != noErr || usage->mNumberStreams < 2) return;
    for (UInt32 i = 0; i + 1 < usage->mNumberStreams; i++) usage->mStreamIsOn[i] = 0;
    AudioObjectSetPropertyData(device, &a, 0, NULL, size, usage);
}

// Start a described tap on a private aggregate device at 48 kHz. play: the output device's
// UID the tapped sound is played on again (through the tap's gain), or nil to only listen.
// source: instead of a tap (description nil), an input device whose first stream is played on.
int openTap(CATapDescription* description, NSString* play, bool keep, char* error, int capacity,
            NSString* source = nil) {
    if (@available(macOS 14.2, *)) {
    } else {
        return fail(error, capacity, @"macOS 14.2 이상이 필요합니다.");
    }
    auto tap = std::make_shared<Tap>();  // the IO block keeps it too, until the proc is gone
    tap->keep = keep;
    OSStatus status = noErr;
    NSMutableDictionary* config = [@{
        @kAudioAggregateDeviceNameKey: @"Audio Tower Tap",
        @kAudioAggregateDeviceUIDKey: [[NSUUID UUID] UUIDString],
        @kAudioAggregateDeviceIsPrivateKey: @YES,
        @kAudioAggregateDeviceIsStackedKey: @NO,
    } mutableCopy];
    if (description) {
        description.UUID = [NSUUID UUID];
        description.privateTap = YES;
        description.name = @"Audio Tower";
        status = AudioHardwareCreateProcessTap(description, &tap->tap);
        if (status != noErr) return fail(error, capacity, @"소리 탭을 만들지 못했습니다.", status);
        config[@kAudioAggregateDeviceTapAutoStartKey] = @YES;
        config[@kAudioAggregateDeviceTapListKey] = @[@{@kAudioSubTapDriftCompensationKey: @YES,
                                                       @kAudioSubTapUIDKey: description.UUID.UUIDString}];
    }
    if (play.length) {
        // The played device first: its streams lead both sides, so the sound to play is the
        // last input stream and the device's own channels are the first outputs.
        NSMutableArray* devices = [NSMutableArray arrayWithObject:@{@kAudioSubDeviceUIDKey: play}];
        if (source) [devices addObject:@{@kAudioSubDeviceUIDKey: source, @kAudioSubDeviceDriftCompensationKey: @YES}];
        config[@kAudioAggregateDeviceMainSubDeviceKey] = play;
        config[@kAudioAggregateDeviceSubDeviceListKey] = devices;
    }
    status = AudioHardwareCreateAggregateDevice((__bridge CFDictionaryRef)config, &tap->device);
    if (status != noErr) {
        tap->close();
        return fail(error, capacity, @"탭 장치를 만들지 못했습니다.", status);
    }
    if (!play.length) {  // listening only: ask for the app's rate; with an output its own rate stays
        Float64 rate = kRate;
        AudioObjectPropertyAddress a = addr(kAudioDevicePropertyNominalSampleRate);
        AudioObjectSetPropertyData(tap->device, &a, 0, NULL, sizeof(rate), &rate);
    }
    bool playing = play.length > 0;
    tap->start.store(hostSeconds(mach_absolute_time()));
    status = AudioDeviceCreateIOProcIDWithBlock(
        &tap->proc, tap->device, dispatch_queue_create("audio-tower.tap", DISPATCH_QUEUE_SERIAL),
        ^(const AudioTimeStamp*, const AudioBufferList* in, const AudioTimeStamp* inTime,
          AudioBufferList* out, const AudioTimeStamp*) {
            tap->push(in, inTime);
            if (playing) tap->play(in, out);
        });
    if (status == noErr && playing) onlyTapInput(tap->device, tap->proc);
    if (status == noErr) status = AudioDeviceStart(tap->device, tap->proc);
    if (status != noErr) {
        tap->close();
        return fail(error, capacity, @"탭을 시작하지 못했습니다.", status);
    }
    std::lock_guard<std::mutex> guard(gLock);
    gTaps[gNext] = tap;
    return gNext++;
}

NSArray<NSNumber*>* processObjects(const int32_t* pids, int count) {
    NSMutableArray* objects = [NSMutableArray array];
    AudioObjectPropertyAddress a = addr(kAudioHardwarePropertyTranslatePIDToProcessObject);
    for (int i = 0; i < count; i++) {
        pid_t pid = pids[i];
        AudioObjectID object = kAudioObjectUnknown;
        UInt32 size = sizeof(object);
        if (AudioObjectGetPropertyData(kAudioObjectSystemObject, &a, sizeof(pid), &pid, &size, &object) == noErr
            && object != kAudioObjectUnknown)
            [objects addObject:@(object)];
    }
    return objects;
}

}  // namespace

AT_API int at_version(void) { return 1; }

// Draw a PNG at the lower right of the app's Dock icon; length 0 shows the plain icon again.
// Main thread only. Returns 1 when the Dock tile took it.
AT_API int at_dock_badge(const char* png, int length) {
    @autoreleasepool {
        if (!NSApp || !NSThread.isMainThread) return 0;
        NSDockTile* tile = NSApp.dockTile;
        if (length <= 0) {
            tile.contentView = nil;
            [tile display];
            return 1;
        }
        NSImage* badge = [[NSImage alloc] initWithData:[NSData dataWithBytes:png length:length]];
        NSImage* icon = NSApp.applicationIconImage;
        if (!badge || !icon) return 0;
        NSImage* whole = [NSImage imageWithSize:NSMakeSize(256, 256) flipped:NO
                                 drawingHandler:^BOOL(NSRect) {
            [icon drawInRect:NSMakeRect(0, 0, 256, 256)];
            [badge drawInRect:NSMakeRect(154, 6, 96, 96)];
            return YES;
        }];
        tile.contentView = [NSImageView imageViewWithImage:whole];
        [tile display];
        return 1;
    }
}

// Seconds on the clock the taps stamp with (mach_absolute_time, as time.perf_counter).
AT_API double at_now(void) { return hostSeconds(mach_absolute_time()); }

// Every device as JSON: [{uid, name, maker, transport, source, inputs, outputs, default_output,
// default_input, system_output, volume, muted, input_volume, input_muted, running}].
AT_API int at_devices(char* buffer, int capacity) {
    @autoreleasepool {
        AudioObjectID out = 0, in = 0, system = 0;
        get(kAudioObjectSystemObject, addr(kAudioHardwarePropertyDefaultOutputDevice), &out);
        get(kAudioObjectSystemObject, addr(kAudioHardwarePropertyDefaultInputDevice), &in);
        get(kAudioObjectSystemObject, addr(kAudioHardwarePropertyDefaultSystemOutputDevice), &system);
        NSMutableArray* rows = [NSMutableArray array];
        for (AudioObjectID device : list(kAudioObjectSystemObject, addr(kAudioHardwarePropertyDevices))) {
            if ([text(device, kAudioObjectPropertyName) isEqualToString:@"Audio Tower Tap"]) continue;  // our own
            UInt32 transport = 0, source = 0, running = 0;
            get(device, addr(kAudioDevicePropertyTransportType), &transport);
            get(device, addr(kAudioDevicePropertyDataSource, kAudioObjectPropertyScopeOutput), &source);
            get(device, addr(kAudioDevicePropertyDeviceIsRunningSomewhere), &running);
            NSMutableDictionary* row = [@{
                @"uid": text(device, kAudioDevicePropertyDeviceUID),
                @"name": text(device, kAudioObjectPropertyName),
                @"maker": text(device, kAudioObjectPropertyManufacturer),
                @"transport": fourcc(transport),
                @"source": fourcc(source),
                @"inputs": @(channels(device, kAudioObjectPropertyScopeInput)),
                @"outputs": @(channels(device, kAudioObjectPropertyScopeOutput)),
                @"default_output": @(device == out),
                @"default_input": @(device == in),
                @"system_output": @(device == system),
                @"running": @(running != 0),
            } mutableCopy];
            struct { AudioObjectPropertyScope scope; NSString* volume; NSString* muted; } sides[] = {
                {kAudioObjectPropertyScopeOutput, @"volume", @"muted"},
                {kAudioObjectPropertyScopeInput, @"input_volume", @"input_muted"}};
            for (auto& side : sides) {
                AudioObjectPropertyAddress a;
                Float32 volume = 0;
                UInt32 muted = 0;
                if (volumeAddress(device, side.scope, &a) && get(device, a, &volume)) row[side.volume] = @(volume);
                if (get(device, addr(kAudioDevicePropertyMute, side.scope), &muted)) row[side.muted] = @(muted != 0);
            }
            [rows addObject:row];
        }
        NSData* data = [NSJSONSerialization dataWithJSONObject:rows options:0 error:nil];
        return copyOut([[NSString alloc] initWithData:data encoding:NSUTF8StringEncoding], buffer, capacity);
    }
}

// Every process Core Audio knows as JSON: [{pid, bundle, path, output, input, devices: [uid]}].
// output/input: it is running IO in that direction now.
AT_API int at_processes(char* buffer, int capacity) {
    @autoreleasepool {
        NSMutableArray* rows = [NSMutableArray array];
        for (AudioObjectID process : list(kAudioObjectSystemObject, addr(kAudioHardwarePropertyProcessObjectList))) {
            pid_t pid = 0;
            UInt32 output = 0, input = 0;
            get(process, addr(kAudioProcessPropertyPID), &pid);
            get(process, addr(kAudioProcessPropertyIsRunningOutput), &output);
            get(process, addr(kAudioProcessPropertyIsRunningInput), &input);
            char path[PROC_PIDPATHINFO_MAXSIZE] = "";
            proc_pidpath(pid, path, sizeof(path));
            NSMutableArray* outs = [NSMutableArray array];
            NSMutableArray* ins = [NSMutableArray array];
            for (AudioObjectID device : list(process, addr(kAudioProcessPropertyDevices, kAudioObjectPropertyScopeOutput)))
                [outs addObject:text(device, kAudioDevicePropertyDeviceUID)];
            for (AudioObjectID device : list(process, addr(kAudioProcessPropertyDevices, kAudioObjectPropertyScopeInput)))
                [ins addObject:text(device, kAudioDevicePropertyDeviceUID)];
            [rows addObject:@{@"pid": @(pid), @"bundle": text(process, kAudioProcessPropertyBundleID),
                              @"path": [NSString stringWithUTF8String:path] ?: @"",
                              @"output": @(output != 0), @"input": @(input != 0),
                              @"outputs": outs, @"inputs": ins}];
        }
        NSData* data = [NSJSONSerialization dataWithJSONObject:rows options:0 error:nil];
        return copyOut([[NSString alloc] initWithData:data encoding:NSUTF8StringEncoding], buffer, capacity);
    }
}

// The output other apps play through (and the one alerts use), as Sound settings sets it.
AT_API int at_set_default_output(const char* uid) {
    AudioObjectID device = deviceByUID(uid);
    if (device == kAudioObjectUnknown) return 0;
    AudioObjectPropertyAddress a = addr(kAudioHardwarePropertyDefaultOutputDevice);
    bool ok = AudioObjectSetPropertyData(kAudioObjectSystemObject, &a, 0, NULL, sizeof(device), &device) == noErr;
    a = addr(kAudioHardwarePropertyDefaultSystemOutputDevice);
    AudioObjectSetPropertyData(kAudioObjectSystemObject, &a, 0, NULL, sizeof(device), &device);
    return ok;
}

AT_API int at_set_volume(const char* uid, int input, float volume) {
    AudioObjectID device = deviceByUID(uid);
    AudioObjectPropertyAddress a;
    Float32 value = std::clamp(volume, 0.f, 1.f);
    return device != kAudioObjectUnknown
        && volumeAddress(device, input ? kAudioObjectPropertyScopeInput : kAudioObjectPropertyScopeOutput, &a)
        && AudioObjectSetPropertyData(device, &a, 0, NULL, sizeof(value), &value) == noErr;
}

AT_API int at_set_mute(const char* uid, int input, int muted) {
    AudioObjectID device = deviceByUID(uid);
    AudioObjectPropertyAddress a = addr(kAudioDevicePropertyMute,
                                        input ? kAudioObjectPropertyScopeInput : kAudioObjectPropertyScopeOutput);
    UInt32 value = muted ? 1 : 0;
    return device != kAudioObjectUnknown && AudioObjectHasProperty(device, &a)
        && AudioObjectSetPropertyData(device, &a, 0, NULL, sizeof(value), &value) == noErr;
}

// Tap processes. exclude 0: the mix of these pids alone. exclude 1: everything but them.
// mute 1: the tapped processes are no longer heard on their own device while the tap runs.
// play_uid: an output device that plays the tapped sound again through at_tap_gain (the app
// mixer); then nothing is kept for at_tap_read. Returns a handle, or 0 with error filled.
AT_API int at_tap_open(const int32_t* pids, int count, int exclude, int mute, const char* play_uid,
                       char* error, int capacity) {
    @autoreleasepool {
        if (@available(macOS 14.2, *)) {
            NSArray<NSNumber*>* objects = processObjects(pids, count);
            if (!exclude && !objects.count) return fail(error, capacity, @"소리를 내는 프로세스를 찾지 못했습니다.");
            CATapDescription* description = exclude
                ? [[CATapDescription alloc] initStereoGlobalTapButExcludeProcesses:objects]
                : [[CATapDescription alloc] initStereoMixdownOfProcesses:objects];
            description.muteBehavior = mute ? CATapMutedWhenTapped : CATapUnmuted;
            NSString* play = play_uid && *play_uid ? [NSString stringWithUTF8String:play_uid] : nil;
            return openTap(description, play, play == nil, error, capacity);
        }
        return fail(error, capacity, @"macOS 14.2 이상이 필요합니다.");
    }
}

// Everything one output device plays (its first stream) but the given pids, for its meter:
// at_tap_peak and at_tap_energy only. The pids are the apps the mixer replays at another
// volume: a tap still hears their own, muted, output, and the replay is this process' sound.
AT_API int at_tap_open_device(const char* uid, const int32_t* pids, int count, char* error, int capacity) {
    @autoreleasepool {
        if (@available(macOS 14.2, *)) {
            CATapDescription* description = [[CATapDescription alloc]
                initExcludingProcesses:processObjects(pids, count)
                andDeviceUID:[NSString stringWithUTF8String:uid] withStream:0];
            description.mixdown = YES;  // to stereo; without it the tap of other apps reads silent
            description.mono = NO;
            description.muteBehavior = CATapUnmuted;
            return openTap(description, nil, false, error, capacity);
        }
        return fail(error, capacity, @"macOS 14.2 이상이 필요합니다.");
    }
}

// Play an input device on an output device as it is (최종 입력 듣기: the cable's capture side
// on the earphones). Core Audio keeps the two clocks together.
AT_API int at_link_open(const char* source_uid, const char* play_uid, char* error, int capacity) {
    @autoreleasepool {
        return openTap(nil, [NSString stringWithUTF8String:play_uid], false, error, capacity,
                       [NSString stringWithUTF8String:source_uid]);
    }
}

// Frames not read yet as interleaved stereo int16 at 48 kHz; returns the frame count.
AT_API int at_tap_read(int handle, int16_t* out, int max_frames) {
    std::shared_ptr<Tap> tap = find(handle);
    if (!tap || !out || max_frames <= 0) return 0;
    uint64_t r = tap->read.load(), w = tap->written.load();
    if (tap->live.load() && w - r > (uint64_t)max_frames + 9600) {
        // A reader that plays the tap on (to the cable) fell behind, or the two devices'
        // clocks drifted apart: keep 50 ms and let the rest go, so the delay never builds.
        r = w - (uint64_t)max_frames - 2400;
        tap->read.store(r);
    }
    if (tap->live.load()) {
        // Blocks arrive and are read in different sizes on different clocks: start 30 ms
        // behind, or every late block would be a click on the cable.
        if (!tap->primed && w - r < (uint64_t)std::min(max_frames, 1024) + 1440) return 0;
        tap->primed = w - r >= (uint64_t)max_frames;
    }
    int frames = (int)std::min<uint64_t>(w - r, (uint64_t)max_frames);
    for (int i = 0; i < frames; i++) {
        size_t at = (size_t)((r + i) % kRing) * 2;
        out[i * 2] = tap->ring[at];
        out[i * 2 + 1] = tap->ring[at + 1];
    }
    tap->read.fetch_add(frames);
    return frames;
}

AT_API void at_tap_live(int handle, int live) {
    if (std::shared_ptr<Tap> tap = find(handle)) tap->live.store(live != 0);
}

AT_API double at_tap_start_time(int handle) {
    std::shared_ptr<Tap> tap = find(handle);
    return tap ? tap->start.load() : 0.0;
}

AT_API int at_tap_alive(int handle) {
    std::shared_ptr<Tap> tap = find(handle);
    if (!tap || tap->device == kAudioObjectUnknown) return 0;
    // The device only runs while a tapped process plays, so "running" would read a quiet
    // moment as a dead capture: alive is the device still being there.
    UInt32 alive = 0;
    return get(tap->device, addr(kAudioDevicePropertyDeviceIsAlive), &alive) && alive;
}

AT_API uint64_t at_tap_dropped(int handle) {
    std::shared_ptr<Tap> tap = find(handle);
    return tap ? tap->dropped.load() : 0;
}

// Highest sample (0..1) since the last call.
AT_API float at_tap_peak(int handle) {
    std::shared_ptr<Tap> tap = find(handle);
    return tap ? tap->peak.exchange(0.f) : 0.f;
}

// Sum of squared samples and their count since the tap started (the caller keeps a window).
AT_API void at_tap_energy(int handle, double* energy, uint64_t* samples) {
    std::shared_ptr<Tap> tap = find(handle);
    if (energy) *energy = tap ? tap->energy.load() : 0.0;
    if (samples) *samples = tap ? tap->samples.load() : 0;
}

AT_API void at_tap_gain(int handle, float gain) {
    std::shared_ptr<Tap> tap = find(handle);
    if (tap) tap->gain.store(std::max(0.f, gain));
}

AT_API void at_tap_close(int handle) {
    std::shared_ptr<Tap> tap;
    {
        std::lock_guard<std::mutex> guard(gLock);
        auto it = gTaps.find(handle);
        if (it == gTaps.end()) return;
        tap = it->second;
        gTaps.erase(it);
    }
    tap->close();
}
