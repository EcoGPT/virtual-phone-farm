#import "VPhoneCellularState.h"
#import <objc/runtime.h>
#import <objc/message.h>
#import <SystemConfiguration/CaptiveNetwork.h>
#include <dlfcn.h>
#include <ifaddrs.h>
#include <net/if.h>
#include <net/if_dl.h>
#include <net/if_types.h>
#include <netinet/in.h>
#include <arpa/inet.h>
#include <sys/socket.h>
#include <sys/mount.h>

#include <sys/statvfs.h>
#include <sys/param.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>
#include <fcntl.h>
#include <stdio.h>
#include <stdarg.h>

// VPhoneSpoof: the app-visible half of the virtual phone's identity.
//
// libvphonecellular serves the cellular-aware targets (SpringBoard, Settings
// and apps under /Bundle/Application): CoreTelephony, the status bar and the
// Settings Wi-Fi row. This library covers what every other app-facing API
// answers, and is inserted at launch (DYLD_INSERT_LIBRARIES) so its interposes
// bind before the app's own lazy binding:
//
//  - Wi-Fi: CNCopySupportedInterfaces / CNCopyCurrentNetworkInfo and
//    -[NEHotspotNetwork fetchCurrentWithCompletionHandler:] answer the fake home
//    network from com.apple.backboardd prefs (VPhoneWifiSSID/BSSID/IPv4 - the
//    same values the Settings row, Control Center and the status bar show).
//  - Interfaces: getifaddrs also reports a pdp_ip0 (cellular data, IPv4 + IPv6
//    derived from the SIM/SIM profile, stable per VM) and marks en0 as
//    IFT_IEEE80211 instead of Ethernet, matching a phone on home Wi-Fi with
//    cellular data attached. freeifaddrs frees our copies.
//  - Storage: statfs/fstatfs/getfsstat/statvfs/fstatvfs and NSFileManager's
//    attributesOfFileSystemForPath: report a 128 GB phone (127.7 GB usable)
//    instead of the VM's 64 GB disk; used bytes stay real, so free is the
//    phone's capacity minus real usage.
//
// Opt out with VPhoneSpoof = NO in com.apple.backboardd prefs.

#define VP_SPOOF_KEY CFSTR("VPhoneSpoof")

// Read com.apple.backboardd prefs directly: CFPreferences' first use from a
// preloaded constructor can block, and the plist is world-readable.
static id vpStoredPreference(CFStringRef key) {
    NSDictionary *plist = [NSDictionary dictionaryWithContentsOfFile:@"/private/var/mobile/Library/Preferences/com.apple.backboardd.plist"];
    return [plist isKindOfClass:NSDictionary.class] ? plist[(__bridge NSString *)key] : nil;
}

static int vpSpoofEnabled(void) {
    id stored = vpStoredPreference(VP_SPOOF_KEY);
    if ([stored isKindOfClass:NSNumber.class] || [stored isKindOfClass:NSString.class])
        return [stored boolValue];
    return 1;
}

static void vpSpoofLog(const char *fmt, ...) {
    static int fd = -2;
    if (fd == -2) {
        id on = vpStoredPreference(CFSTR("VPhoneSpoofLog"));
        fd = (on && [on boolValue]) ? open("/tmp/vphonespoof.log", O_WRONLY | O_CREAT | O_APPEND, 0644) : -1;
    }
    if (fd < 0) return;
    char buf[300];
    int n = snprintf(buf, sizeof(buf), "[%d] ", getpid());
    va_list ap; va_start(ap, fmt);
    int m = vsnprintf(buf + n, sizeof(buf) - n, fmt, ap);
    va_end(ap);
    if (m > 0) write(fd, buf, (size_t)(n + (m < (int)sizeof(buf) - n ? m : (int)sizeof(buf) - n - 1)));
    write(fd, "\n", 1);
}

// ---------------------------------------------------------------- Wi-Fi values

static NSString *vpWifiString(CFStringRef key, NSString *fallback) {
    id stored = vpStoredPreference(key);
    if ([stored isKindOfClass:NSString.class] && [(NSString *)stored length] > 0 && [(NSString *)stored length] <= 32)
        return stored;
    return fallback;
}
static NSString *vpSSID(void) { return vpWifiString(CFSTR("VPhoneWifiSSID"), @"NETGEAR47-5G"); }
static NSString *vpBSSID(void) { return vpWifiString(CFSTR("VPhoneWifiBSSID"), @"a4:2b:b0:12:34:56"); }

// ---------------------------------------------------------------- CaptiveNetwork

static CFArrayRef (*vpCNCopySupportedInterfaces)(void);
static CFDictionaryRef (*vpCNCopyCurrentNetworkInfo)(CFStringRef);

static CFArrayRef vpSupportedInterfaces(void) {
    CFArrayRef native = vpCNCopySupportedInterfaces ? vpCNCopySupportedInterfaces() : NULL;
    if (!vpSpoofEnabled()) return native;
    if (native) CFRelease(native);
    const void *values[] = {CFSTR("en0")};
    return CFArrayCreate(kCFAllocatorDefault, values, 1, &kCFTypeArrayCallBacks);
}

static CFDictionaryRef vpCurrentNetworkInfo(CFStringRef interface) {
    CFDictionaryRef native = vpCNCopyCurrentNetworkInfo ? vpCNCopyCurrentNetworkInfo(interface) : NULL;
    if (!vpSpoofEnabled()) return native;
    if (interface && CFStringCompare(interface, CFSTR("en0"), 0) != kCFCompareEqualTo) return native;
    NSDictionary *info = @{
        @"SSID": vpSSID(),
        @"BSSID": vpBSSID(),
        @"SSIDDATA": [vpSSID() dataUsingEncoding:NSUTF8StringEncoding] ?: [NSData data],
    };
    return (CFDictionaryRef)CFRetain((__bridge CFTypeRef)info);
}

__attribute__((used, section("__DATA,__interpose"))) static const struct {
    const void *replacement; const void *replacee;
} vpCNInterpose[] = {
    {(const void *)vpSupportedInterfaces, (const void *)CNCopySupportedInterfaces},
    {(const void *)vpCurrentNetworkInfo, (const void *)CNCopyCurrentNetworkInfo},
};

// ---------------------------------------------------------------- NEHotspotNetwork

// A fake NEHotspotNetwork subclass: overrides every readable selector instead
// of filling the private _network ivar.
static Class vpFakeHotspotClass(void) {
    static Class cls;
    static dispatch_once_t once;
    dispatch_once(&once, ^{
        Class base = objc_getClass("NEHotspotNetwork");
        if (!base) return;
        cls = objc_allocateClassPair(base, "VPFakeHotspotNetwork", 0);
        if (!cls) return;
        void (^add)(NSString *, id) = ^(NSString *name, id block) {
            SEL sel = NSSelectorFromString(name);
            Method m = class_getInstanceMethod(base, sel);
            class_addMethod(cls, sel, imp_implementationWithBlock(block), m ? method_getTypeEncoding(m) : "");
        };
        add(@"SSID", ^id(id s) { (void)s; return vpSSID(); });
        add(@"BSSID", ^id(id s) { (void)s; return vpBSSID(); });
        add(@"signalStrength", ^double(id s) { (void)s; return 0.93; });
        add(@"isSecure", ^BOOL(id s) { (void)s; return YES; });
        add(@"didAutoJoin", ^BOOL(id s) { (void)s; return YES; });
        add(@"didJustJoin", ^BOOL(id s) { (void)s; return NO; });
        add(@"isChosenHelper", ^BOOL(id s) { (void)s; return YES; });
        add(@"securityType", ^long long(id s) { (void)s; return 2; });
        objc_registerClassPair(cls);
    });
    return cls;
}

static IMP vpHotspotOrig;
static void vpFetchCurrent(id self, SEL cmd, id completion) {
    if (!vpSpoofEnabled()) {
        if (vpHotspotOrig) ((void (*)(id, SEL, id))vpHotspotOrig)(self, cmd, completion);
        return;
    }
    if (!completion) return;
    Class cls = vpFakeHotspotClass();
    id fake = cls ? ((id (*)(id, SEL))objc_msgSend)(cls, NSSelectorFromString(@"alloc")) : nil;
    // Answer asynchronously on a background queue, as the real fetch does.
    void (^cb)(id) = [completion copy];
    dispatch_async(dispatch_get_global_queue(QOS_CLASS_DEFAULT, 0), ^{ cb(fake); });
}

static void vpInstallHotspot(void);

// The class may not be realized yet when a preloaded constructor runs (dyld has
// not finished initializing frameworks), and the app may only link Network
// later. Retry briefly on the main queue until NEHotspotNetwork exists.
static void vpRetryHotspot(int attempt) {
    vpInstallHotspot();
    if (objc_getClass("NEHotspotNetwork") == nil && attempt < 25) {
        dispatch_after(dispatch_time(DISPATCH_TIME_NOW, (int64_t)(0.2 * NSEC_PER_SEC)), dispatch_get_main_queue(), ^{
            vpRetryHotspot(attempt + 1);
        });
    }
}

static void vpInstallHotspot(void) {
    Class cls = objc_getClass("NEHotspotNetwork");
    if (!cls) {
        static int tried;
        if (tried < 5) { tried++; dlopen("/System/Library/Frameworks/NetworkExtension.framework/NetworkExtension", RTLD_LAZY); dlopen("/System/Library/Frameworks/Network.framework/Network", RTLD_LAZY); }
        cls = objc_getClass("NEHotspotNetwork");
        if (!cls) return;
    }
    SEL sel = NSSelectorFromString(@"fetchCurrentWithCompletionHandler:");
    Class meta = object_getClass(cls);
    Method m = class_getInstanceMethod(meta, sel);
    if (!m) return;
    IMP imp = method_getImplementation(m);
    if (imp == (IMP)vpFetchCurrent) return;
    vpHotspotOrig = imp;
    method_setImplementation(m, (IMP)vpFetchCurrent);
}

// ---------------------------------------------------------------- getifaddrs

static int (*vpRealGetifaddrs)(struct ifaddrs **);
static __thread int vpInGetifaddrs;


static struct ifaddrs *vpCopyNode(const struct ifaddrs *src) {
    struct ifaddrs *n = calloc(1, sizeof(*n));
    if (!n) return NULL;
    n->ifa_next = src->ifa_next;
    n->ifa_flags = src->ifa_flags;
    if (src->ifa_name) n->ifa_name = strdup(src->ifa_name);
    if (src->ifa_addr) {
        size_t len = src->ifa_addr->sa_len ? src->ifa_addr->sa_len : sizeof(struct sockaddr);
        n->ifa_addr = malloc(len); memcpy(n->ifa_addr, src->ifa_addr, len);
    }
    if (src->ifa_netmask) {
        size_t len = src->ifa_netmask->sa_len ? src->ifa_netmask->sa_len : sizeof(struct sockaddr);
        n->ifa_netmask = malloc(len); memcpy(n->ifa_netmask, src->ifa_netmask, len);
    }
    if (src->ifa_dstaddr) {
        size_t len = src->ifa_dstaddr->sa_len ? src->ifa_dstaddr->sa_len : sizeof(struct sockaddr);
        n->ifa_dstaddr = malloc(len); memcpy(n->ifa_dstaddr, src->ifa_dstaddr, len);
    }
    return n;
}

// The synthetic cellular data address is stable per VM and differs between VMs,
// derived from the SIM profile and home Wi-Fi values (carrier NAT pool 10.x).
static void vpSynthesizePdp(unsigned *outV4, char *v6text, size_t v6len) {
    NSArray *carriersPair = vpStoredPreference(VP_CELLULAR_NAMES);
    NSArray *carriers = [carriersPair isKindOfClass:NSArray.class] && carriersPair.count == 2 ? carriersPair : @[@"Carrier", @"Carrier 2"];
    NSDictionary *profile = VPCellularBuildSubscriberProfile(vpStoredPreference(VP_CELLULAR_SUBSCRIBER_KEY), carriers);
    NSString *phone = [profile[@"phoneNumber"] isKindOfClass:NSString.class] ? profile[@"phoneNumber"] : @"";
    unsigned h = 2166136261u;
    for (NSUInteger i = 0; i < phone.length; i++) h = (h ^ [phone characterAtIndex:i]) * 16777619u;
    NSString *ssid = vpSSID();
    for (NSUInteger i = 0; i < ssid.length; i++) h = (h ^ [ssid characterAtIndex:i]) * 16777619u;
    unsigned a = 10 + (h % 90);
    unsigned b = ((h >> 8) % 250) + 1;
    unsigned c = ((h >> 16) % 250) + 1;
    unsigned d = ((h >> 24) % 240) + 2;
    *outV4 = (a << 24) | (b << 16) | (c << 8) | d;
    unsigned long long x = ((unsigned long long)h << 32) | (h * 2654435761u);
    snprintf(v6text, v6len, "2607:fb90:%x:%x:%x:%x:%x:%x", (unsigned)((x >> 44) & 0xffff), (unsigned)((x >> 32) & 0xffff),
             (unsigned)((x >> 20) & 0xffff), (unsigned)((x >> 8) & 0xffff), (unsigned)((x * 40503u >> 16) & 0xffff), (unsigned)(x & 0xffff));
}

static struct ifaddrs *vpBuildPdpNodes(void) {
    struct sockaddr_dl dl; memset(&dl, 0, sizeof(dl)); dl.sdl_len = sizeof(dl); dl.sdl_family = AF_LINK;
    struct sockaddr_in sin; memset(&sin, 0, sizeof(sin)); sin.sin_len = sizeof(sin); sin.sin_family = AF_INET;
    struct sockaddr_in6 sin6; memset(&sin6, 0, sizeof(sin6)); sin6.sin6_len = sizeof(sin6); sin6.sin6_family = AF_INET6;
    unsigned v4 = 0; char v6[64] = {0};
    vpSynthesizePdp(&v4, v6, sizeof(v6));
    sin.sin_addr.s_addr = htonl(v4);
    inet_pton(AF_INET6, v6, &sin6.sin6_addr);
    unsigned flags = IFF_UP | IFF_RUNNING | IFF_MULTICAST;
    struct ifaddrs *nodes[3] = {calloc(1, sizeof(struct ifaddrs)), calloc(1, sizeof(struct ifaddrs)), calloc(1, sizeof(struct ifaddrs))};
    const struct sockaddr *addrs[3] = {(const struct sockaddr *)&dl, (const struct sockaddr *)&sin, (const struct sockaddr *)&sin6};
    for (int i = 0; i < 3; i++) {
        nodes[i]->ifa_name = strdup("pdp_ip0");
        nodes[i]->ifa_flags = flags;
        size_t len = addrs[i]->sa_len ? addrs[i]->sa_len : sizeof(struct sockaddr);
        nodes[i]->ifa_addr = malloc(len);
        memcpy(nodes[i]->ifa_addr, addrs[i], len);
        nodes[i]->ifa_next = i < 2 ? nodes[i + 1] : NULL;
    }
    return nodes[0];
}

static int vpGetifaddrs(struct ifaddrs **ifap) {
    if (vpInGetifaddrs) return vpRealGetifaddrs ? vpRealGetifaddrs(ifap) : -1;
    vpInGetifaddrs = 1;
    struct ifaddrs *native = NULL;
    int r = vpRealGetifaddrs ? vpRealGetifaddrs(&native) : -1;
    if (r != 0 || !native || !ifap) { if (ifap) *ifap = native; vpInGetifaddrs = 0; return r; }
    if (!vpSpoofEnabled()) { *ifap = native; vpInGetifaddrs = 0; return r; }
    // Copy the native list (so freeifaddrs, ours, owns everything) and mark en0
    // as IEEE 802.11 rather than Ethernet.
    struct ifaddrs *head = NULL, *tail = NULL;
    for (struct ifaddrs *p = native; p; p = p->ifa_next) {
        struct ifaddrs *c = vpCopyNode(p);
        if (!c) break;
        c->ifa_next = NULL;
        if (p->ifa_addr && p->ifa_addr->sa_family == AF_LINK && p->ifa_name && strcmp(p->ifa_name, "en0") == 0) {
            ((struct sockaddr_dl *)c->ifa_addr)->sdl_type = 0x47; // IFT_IEEE80211
        }
        if (tail) tail->ifa_next = c; else head = c;
        tail = c;
    }
    if (tail) tail->ifa_next = vpBuildPdpNodes();
    *ifap = head;
    vpInGetifaddrs = 0;
    return r;
}

static void vpFreeifaddrs(struct ifaddrs *ifa) {
    while (ifa) {
        struct ifaddrs *next = ifa->ifa_next;
        free(ifa->ifa_name);
        free(ifa->ifa_addr);
        free(ifa->ifa_netmask);
        free(ifa->ifa_dstaddr);
        free(ifa->ifa_data);
        free(ifa);
        ifa = next;
    }
}

__attribute__((used, section("__DATA,__interpose"))) static const struct {
    const void *replacement; const void *replacee;
} vpGIInterpose[] = {
    {(const void *)vpGetifaddrs, (const void *)getifaddrs},
    {(const void *)vpFreeifaddrs, (const void *)freeifaddrs},
};

// ---------------------------------------------------------------- storage size

// Apple's 128 GB iPhone reports 127,735,398,400 bytes total to apps. The VM disk
// is 64,000,000,000 bytes. Used bytes stay real; total is the phone's capacity.
#define VP_FAKE_TOTAL_BYTES 127735398400ULL
static void *vpRealStatfs, *vpRealFstatfs, *vpRealGetfsstat, *vpRealStatvfs, *vpRealFstatvfs;

static void vpScaleBlocks(uint64_t *blocks, uint64_t *bfree, uint64_t *bavail, uint64_t bsize) {
    if (!bsize || !*blocks || *blocks >= 20000000ULL) return; // bigger disks already look like phones
    uint64_t usedBytes = (*blocks - *bfree) * bsize;
    uint64_t totalBlocks = VP_FAKE_TOTAL_BYTES / bsize;
    uint64_t usedBlocks = (usedBytes + bsize - 1) / bsize;
    *blocks = totalBlocks;
    *bfree = totalBlocks > usedBlocks ? totalBlocks - usedBlocks : 0;
    if (bavail) *bavail = *bfree;
}

static int vpStatfs(const char *path, struct statfs *buf) {
    int (*real)(const char *, struct statfs *) = (int (*)(const char *, struct statfs *))vpRealStatfs;
    if (!real) return -1;
    if (!real) return -1;
    if (!real) return -1;
    if (!real) return -1;
    if (!real) return -1;
    int r = real(path, buf);
    if (r == 0 && buf && vpSpoofEnabled())
        vpScaleBlocks((uint64_t *)&buf->f_blocks, (uint64_t *)&buf->f_bfree, (uint64_t *)&buf->f_bavail,
                      buf->f_bsize ? (uint64_t)buf->f_bsize : 4096);
    return r;
}
static int vpFstatfs(int fd, struct statfs *buf) {
    int (*real)(int, struct statfs *) = (int (*)(int, struct statfs *))vpRealFstatfs;
    if (!real) return -1;
    if (!real) return -1;
    if (!real) return -1;
    if (!real) return -1;
    if (!real) return -1;
    int r = real(fd, buf);
    if (r == 0 && buf && vpSpoofEnabled())
        vpScaleBlocks((uint64_t *)&buf->f_blocks, (uint64_t *)&buf->f_bfree, (uint64_t *)&buf->f_bavail,
                      buf->f_bsize ? (uint64_t)buf->f_bsize : 4096);
    return r;
}
static int vpGetfsstat(struct statfs *buf, int bufsize, int flags) {
    int (*real)(struct statfs *, int, int) = (int (*)(struct statfs *, int, int))vpRealGetfsstat;
    if (!real) return -1;
    if (!real) return -1;
    if (!real) return -1;
    if (!real) return -1;
    if (!real) return -1;
    int r = real(buf, bufsize, flags);
    if (r > 0 && buf && vpSpoofEnabled())
        for (int i = 0; i < r && (bufsize == 0 || i < bufsize); i++)
            vpScaleBlocks((uint64_t *)&buf[i].f_blocks, (uint64_t *)&buf[i].f_bfree, (uint64_t *)&buf[i].f_bavail,
                          buf[i].f_bsize ? (uint64_t)buf[i].f_bsize : 4096);
    return r;
}
static int vpStatvfs(const char *path, struct statvfs *buf) {
    int (*real)(const char *, struct statvfs *) = (int (*)(const char *, struct statvfs *))vpRealStatvfs;
    if (!real) return -1;
    if (!real) return -1;
    if (!real) return -1;
    if (!real) return -1;
    if (!real) return -1;
    int r = real(path, buf);
    if (r == 0 && buf && vpSpoofEnabled())
        vpScaleBlocks((uint64_t *)&buf->f_blocks, (uint64_t *)&buf->f_bfree, (uint64_t *)&buf->f_bavail,
                      buf->f_frsize ? (uint64_t)buf->f_frsize : (buf->f_bsize ? (uint64_t)buf->f_bsize : 4096));
    return r;
}
static int vpFstatvfs(int fd, struct statvfs *buf) {
    int (*real)(int, struct statvfs *) = (int (*)(int, struct statvfs *))vpRealFstatvfs;
    if (!real) return -1;
    if (!real) return -1;
    if (!real) return -1;
    if (!real) return -1;
    if (!real) return -1;
    int r = real(fd, buf);
    if (r == 0 && buf && vpSpoofEnabled())
        vpScaleBlocks((uint64_t *)&buf->f_blocks, (uint64_t *)&buf->f_bfree, (uint64_t *)&buf->f_bavail,
                      buf->f_frsize ? (uint64_t)buf->f_frsize : (buf->f_bsize ? (uint64_t)buf->f_bsize : 4096));
    return r;
}

__attribute__((used, section("__DATA,__interpose"))) static const struct {
    const void *replacement; const void *replacee;
} vpStatInterpose[] = {
    {(const void *)vpStatfs, (const void *)statfs},
    {(const void *)vpFstatfs, (const void *)fstatfs},
    {(const void *)vpGetfsstat, (const void *)getfsstat},
    {(const void *)vpStatvfs, (const void *)statvfs},
    {(const void *)vpFstatvfs, (const void *)fstatvfs},
};

// NSFileManager's attributesOfFileSystemForPath:error: goes through statfs, but
// some Foundation paths cache the real size; patch the returned dictionary too.
static IMP vpOrigAttributesOfFileSystem;
static NSDictionary *vpAttributesOfFileSystem(id self, SEL cmd, NSString *path, NSError **error) {
    NSDictionary *(*orig)(id, SEL, NSString *, NSError **) = (NSDictionary *(*)(id, SEL, NSString *, NSError **))vpOrigAttributesOfFileSystem;
    NSDictionary *result = orig ? orig(self, cmd, path, error) : nil;
    if (!result || !vpSpoofEnabled()) return result;
    NSNumber *size = result[NSFileSystemSize];
    if (![size isKindOfClass:NSNumber.class] || size.unsignedLongLongValue >= VP_FAKE_TOTAL_BYTES) return result;
    uint64_t realTotal = size.unsignedLongLongValue;
    NSNumber *freeSize = result[NSFileSystemFreeSize];
    uint64_t realFree = [freeSize isKindOfClass:NSNumber.class] ? freeSize.unsignedLongLongValue : 0;
    uint64_t used = realTotal > realFree ? realTotal - realFree : 0;
    NSMutableDictionary *m = [result mutableCopy];
    m[NSFileSystemSize] = @(VP_FAKE_TOTAL_BYTES);
    m[NSFileSystemFreeSize] = @(VP_FAKE_TOTAL_BYTES > used ? VP_FAKE_TOTAL_BYTES - used : 0);
    NSNumber *nfree = result[@"NSFileSystemNodes"];
    if ([nfree isKindOfClass:NSNumber.class]) m[@"NSFileSystemNodes"] = @(nfree.unsignedLongLongValue * 2);
    return [m copy];
}

static void vpInstallFileManager(void) {
    Class cls = NSClassFromString(@"NSFileManager");
    if (!cls) return;
    SEL sel = NSSelectorFromString(@"attributesOfFileSystemForPath:error:");
    Method m = class_getInstanceMethod(cls, sel);
    if (!m) return;
    IMP cur = method_getImplementation(m);
    if (cur == (IMP)vpAttributesOfFileSystem) return;
    vpOrigAttributesOfFileSystem = cur;
    method_setImplementation(m, (IMP)vpAttributesOfFileSystem);
}

// ---------------------------------------------------------------- install

__attribute__((constructor)) static void vpSpoofInit(void) {
    @autoreleasepool {
        // Under __interpose dyld rewrites the replacee slots to the original
        // implementation; dlsym(RTLD_NEXT) returns our own replacement once the
        // table is applied (found on iOS 27), so take the originals from the
        // table itself. The tables are above; dyld has relocated them by now.
        vpRealGetifaddrs = (int (*)(struct ifaddrs **))vpGIInterpose[0].replacee;
        vpRealStatfs = (void *)vpStatInterpose[0].replacee;
        vpRealFstatfs = (void *)vpStatInterpose[1].replacee;
        vpRealGetfsstat = (void *)vpStatInterpose[2].replacee;
        vpRealStatvfs = (void *)vpStatInterpose[3].replacee;
        vpRealFstatvfs = (void *)vpStatInterpose[4].replacee;
        vpCNCopySupportedInterfaces = (CFArrayRef (*)(void))vpCNInterpose[0].replacee;
        vpCNCopyCurrentNetworkInfo = (CFDictionaryRef (*)(CFStringRef))vpCNInterpose[1].replacee;
        if (!vpSpoofEnabled()) return;
        vpInstallHotspot();
        vpRetryHotspot(0);
        vpInstallFileManager();
        vpSpoofLog("init %s hotspot=%d", NSProcessInfo.processInfo.processName.UTF8String, objc_getClass("NEHotspotNetwork") != nil);
    }
}
