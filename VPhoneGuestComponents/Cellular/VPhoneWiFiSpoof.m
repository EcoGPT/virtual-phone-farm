#import "VPhoneCellularState.h"
#import <objc/runtime.h>
#import <os/log.h>
#include <stdarg.h>
#import <objc/message.h>
#include <dlfcn.h>

// Fake home Wi-Fi link for guests with no Wi-Fi chipset.
//
// Settings' Wi-Fi row and Control Center read a WFWiFiStateMonitor (and the
// WFControlCenterStateMonitor subclass in SpringBoard). The Wi-Fi detail page
// reads a CWFInterface. Both are swizzled here so the phone looks connected to
// a home network while its traffic still rides the virtual Ethernet.
// Values come from com.apple.backboardd prefs (VPhoneWifiSSID,
// VPhoneWifiBSSID, VPhoneWifiIPv4), with realistic defaults.


#include <fcntl.h>
#include <unistd.h>
#include <stdio.h>
static void vpWifiLog(const char *fmt, ...) {
    int fd = open("/tmp/vphispoof.log", O_WRONLY | O_CREAT | O_APPEND, 0644);
    if (fd < 0) return;
    char buf[512];
    int n = snprintf(buf, sizeof(buf), "[%d] ", getpid());
    va_list ap; va_start(ap, fmt);
    int m = vsnprintf(buf + n, sizeof(buf) - n, fmt, ap);
    va_end(ap);
    if (m > 0) write(fd, buf, (size_t)(n + (m < (int)sizeof(buf) - n ? m : (int)sizeof(buf) - n - 1)));
    write(fd, "\n", 1);
    close(fd);
}

#define VP_WIFI_SSID_KEY CFSTR("VPhoneWifiSSID")
#define VP_WIFI_BSSID_KEY CFSTR("VPhoneWifiBSSID")
#define VP_WIFI_IP_KEY CFSTR("VPhoneWifiIPv4")

static NSString *vpWifiString(CFStringRef key, NSString *fallback) {
    id stored = VPCellularReadStoredPreference(key);
    if ([stored isKindOfClass:NSString.class] && [(NSString *)stored length] > 0 && [(NSString *)stored length] <= 32)
        return stored;
    return fallback;
}

static NSString *vpWifiSSID(void) { return vpWifiString(VP_WIFI_SSID_KEY, @"NETGEAR47-5G"); }
static NSString *vpWifiBSSID(void) { return vpWifiString(VP_WIFI_BSSID_KEY, @"a4:2b:b0:12:34:56"); }
static NSString *vpWifiIPv4(void) { return vpWifiString(VP_WIFI_IP_KEY, @"192.168.1.42"); }

static NSString *vpWifiRouter(void) {
    NSString *ip = vpWifiIPv4();
    NSArray<NSString *> *parts = [ip componentsSeparatedByString:@"."];
    if (parts.count == 4) return [NSString stringWithFormat:@"%@.%@.%@.1", parts[0], parts[1], parts[2]];
    return @"192.168.1.1";
}

static id vpWifiLinkQuality(void) {
    Class cls = NSClassFromString(@"WFLinkQuality");
    if (!cls) return nil;
    SEL initSel = NSSelectorFromString(@"initWithSSID:rssi:scaledRSSI:");
    if (![cls instancesRespondToSelector:initSel]) return nil;
    id (*initFn)(id, SEL, NSString *, long long, float) = (void *)objc_msgSend;
    id obj = ((id (*)(id, SEL))objc_msgSend)(cls, NSSelectorFromString(@"alloc"));
    return initFn(obj, initSel, vpWifiSSID(), -52, 0.9f);
}

static long long vpWiFiStateGet(id self, SEL cmd) {
    (void)self; (void)cmd;
    return 4; // connected
}

static id vpWiFiLinkQualityGet(id self, SEL cmd) {
    (void)self; (void)cmd;
    return vpWifiLinkQuality();
}

static BOOL vpWiFiBoolNo(id self, SEL cmd) {
    (void)self; (void)cmd;
    return NO;
}

static BOOL vpWiFiBoolYes(id self, SEL cmd) {
    (void)self; (void)cmd;
    return YES;
}

static unsigned long long vpWiFiFlags(id self, SEL cmd) {
    (void)self; (void)cmd;
    return 6; // powered | associated
}

static id vpWiFiSSIDData(id self, SEL cmd) {
    (void)self; (void)cmd;
    return [vpWifiSSID() dataUsingEncoding:NSUTF8StringEncoding];
}

static id vpWiFiSSIDString(id self, SEL cmd) {
    (void)self; (void)cmd;
    return vpWifiSSID();
}

static id vpWiFiBSSIDString(id self, SEL cmd) {
    (void)self; (void)cmd;
    return vpWifiBSSID();
}

static long long vpWiFiRSSI(id self, SEL cmd) {
    (void)self; (void)cmd;
    return -52;
}

static long long vpWiFiNoise(id self, SEL cmd) {
    (void)self; (void)cmd;
    return -92;
}

static id vpWiFiIPv4Addresses(id self, SEL cmd) {
    (void)self; (void)cmd;
    return @[vpWifiIPv4()];
}

static id vpWiFiSubnetMasks(id self, SEL cmd) {
    (void)self; (void)cmd;
    return @[@"255.255.255.0"];
}

static id vpWiFiRouterAddress(id self, SEL cmd) {
    (void)self; (void)cmd;
    return vpWifiRouter();
}

static id vpWiFiDNSServers(id self, SEL cmd) {
    (void)self; (void)cmd;
    return @[vpWifiRouter(), @"8.8.8.8"];
}

static id vpWiFiInterfaceName(id self, SEL cmd) {
    (void)self; (void)cmd;
    return @"en0";
}

static id vpWiFiChannel(id self, SEL cmd) {
    (void)self; (void)cmd;
    Class cls = NSClassFromString(@"CWFChannel");
    if (!cls) return nil;
    SEL sel = NSSelectorFromString(@"channelWithNumber:band:width:");
    if (![cls respondsToSelector:sel]) return nil;
    id (*fn)(id, SEL, unsigned long long, unsigned int, int) = (void *)objc_msgSend;
    return fn(cls, sel, 44, 2, 0);
}

static id vpWiFiEmptyArray(id self, SEL cmd) {
    (void)self; (void)cmd;
    return @[];
}

static id vpFakeScanResult(void) {
    static Class fakeClass;
    static dispatch_once_t once;
    dispatch_once(&once, ^{
        Class base = NSClassFromString(@"CWFScanResult");
        Class cls = base ? objc_allocateClassPair(base, "VPFakeScanResult", 0) : Nil;
        if (!cls) return;
        void (^add)(SEL, id) = ^(SEL sel, id block) {
            class_addMethod(cls, sel, imp_implementationWithBlock(block), method_getTypeEncoding(class_getInstanceMethod(base, sel) ?: class_getInstanceMethod(cls, sel)) ?: "");
        };
        add(@selector(networkName), ^id(id s) { (void)s; return vpWifiSSID(); });
        add(@selector(SSID), ^id(id s) { (void)s; return [vpWifiSSID() dataUsingEncoding:NSUTF8StringEncoding]; });
        add(@selector(displayName), ^id(id s) { (void)s; return vpWifiSSID(); });
        add(@selector(friendlyName), ^id(id s) { (void)s; return vpWifiSSID(); });
        add(@selector(BSSID), ^id(id s) { (void)s; return vpWifiBSSID(); });
        add(@selector(RSSI), ^long long(id s) { (void)s; return -52; });
        add(@selector(noise), ^long long(id s) { (void)s; return -92; });
        add(@selector(channel), ^id(id s) { (void)s; return vpWiFiChannel(s, @selector(channel)); });
        add(@selector(supportedSecurityTypes), ^unsigned long long(id s) { (void)s; return 0x200ULL; });
        add(@selector(strongestSupportedSecurityType), ^unsigned long long(id s) { (void)s; return 0x200ULL; });
        add(@selector(weakestSupportedSecurityType), ^unsigned long long(id s) { (void)s; return 0x200ULL; });
        add(@selector(isPersonalHotspot), ^BOOL(id s) { (void)s; return NO; });
        add(@selector(isHotspot), ^BOOL(id s) { (void)s; return NO; });
        add(@selector(isEAP), ^BOOL(id s) { (void)s; return NO; });
        add(@selector(isOpen), ^BOOL(id s) { (void)s; return NO; });
        add(@selector(isWPA), ^BOOL(id s) { (void)s; return YES; });
        add(@selector(isWPA2), ^BOOL(id s) { (void)s; return YES; });
        add(@selector(isWPA3), ^BOOL(id s) { (void)s; return NO; });
        add(@selector(isOWE), ^BOOL(id s) { (void)s; return NO; });
        add(@selector(isWAPI), ^BOOL(id s) { (void)s; return NO; });
        add(@selector(isCarPlay), ^BOOL(id s) { (void)s; return NO; });
        objc_registerClassPair(cls);
        fakeClass = cls;
    });
    if (!fakeClass) return nil;
    return ((id (*)(id, SEL))objc_msgSend)(fakeClass, NSSelectorFromString(@"alloc"));
}

static id vpWiFiCurrentScanResult(id self, SEL cmd) {
    (void)self; (void)cmd;
    return vpFakeScanResult();
}

static void vpSwizzle(Class cls, NSString *name, IMP replacement) {
    if (!cls) return;
    Method m = class_getInstanceMethod(cls, NSSelectorFromString(name));
    if (!m || method_getImplementation(m) == replacement) return;
    method_setImplementation(m, replacement);
}

typedef id (*VPInitWithClientHandler)(id, SEL, id, id);

static VPInitWithClientHandler vpOriginalInitMonitor;

static id vpWifiInitWithClientHandler(id self, SEL cmd, id client, id handler) {
    id result = vpOriginalInitMonitor ? vpOriginalInitMonitor(self, cmd, client, handler) : nil;
    if (result && handler) {
        id blockCopy = [handler copy];
        // The Settings row only shows the SSID when the monitor's change handler runs
        // and reports state 4 (connected). Fire it once shortly after creation.
        dispatch_after(dispatch_time(DISPATCH_TIME_NOW, (int64_t)(0.6 * NSEC_PER_SEC)), dispatch_get_main_queue(), ^{
            void (^cb)(long long, long long) = blockCopy;
            cb(0, 4);
            dispatch_after(dispatch_time(DISPATCH_TIME_NOW, (int64_t)(2.0 * NSEC_PER_SEC)), dispatch_get_main_queue(), ^{
                cb(4, 4);
            });
        });
    }
    return result;
}

static void vpInstallWiFiClasses(void) {
    Class monitor = NSClassFromString(@"WFWiFiStateMonitor");
    if (monitor) {
        vpSwizzle(monitor, @"state", (IMP)vpWiFiStateGet);
        vpSwizzle(monitor, @"linkQuality", (IMP)vpWiFiLinkQualityGet);
        vpSwizzle(monitor, @"associatedToCarPlayOnly", (IMP)vpWiFiBoolNo);
        SEL initSel = NSSelectorFromString(@"initWithClient:handler:");
        Method im = class_getInstanceMethod(monitor, initSel);
        if (im && !vpOriginalInitMonitor) {
            vpOriginalInitMonitor = (VPInitWithClientHandler)method_getImplementation(im);
            method_setImplementation(im, (IMP)vpWifiInitWithClientHandler);
        }
    }
    Class client = NSClassFromString(@"WFClient");
    if (client) {
        vpSwizzle(client, @"powered", (IMP)vpWiFiBoolYes);
    }
    Class cwf = NSClassFromString(@"CWFInterface");
    if (cwf) {
        vpSwizzle(cwf, @"powerOn", (IMP)vpWiFiBoolYes);
        vpSwizzle(cwf, @"wifiUIStateFlags", (IMP)vpWiFiFlags);
        vpSwizzle(cwf, @"currentScanResult", (IMP)vpWiFiCurrentScanResult);
        vpSwizzle(cwf, @"SSID", (IMP)vpWiFiSSIDData);
        vpSwizzle(cwf, @"SSIDForVendor", (IMP)vpWiFiSSIDData);
        vpSwizzle(cwf, @"networkName", (IMP)vpWiFiSSIDString);
        vpSwizzle(cwf, @"BSSID", (IMP)vpWiFiBSSIDString);
        vpSwizzle(cwf, @"MACAddress", (IMP)vpWiFiBSSIDString);
        vpSwizzle(cwf, @"hardwareMACAddress", (IMP)vpWiFiBSSIDString);
        vpSwizzle(cwf, @"RSSI", (IMP)vpWiFiRSSI);
        vpSwizzle(cwf, @"noise", (IMP)vpWiFiNoise);
        vpSwizzle(cwf, @"IPv4Addresses", (IMP)vpWiFiIPv4Addresses);
        vpSwizzle(cwf, @"globalIPv4Addresses", (IMP)vpWiFiIPv4Addresses);
        vpSwizzle(cwf, @"IPv4SubnetMasks", (IMP)vpWiFiSubnetMasks);
        vpSwizzle(cwf, @"IPv4RouterAddress", (IMP)vpWiFiRouterAddress);
        vpSwizzle(cwf, @"globalIPv4RouterAddress", (IMP)vpWiFiRouterAddress);
        vpSwizzle(cwf, @"DNSServerAddresses", (IMP)vpWiFiDNSServers);
        vpSwizzle(cwf, @"globalDNSServerAddresses", (IMP)vpWiFiDNSServers);
        vpSwizzle(cwf, @"interfaceName", (IMP)vpWiFiInterfaceName);
        vpSwizzle(cwf, @"globalIPv4InterfaceName", (IMP)vpWiFiInterfaceName);
    }
    Class watcher = NSClassFromString(@"PSSystemConfigurationDynamicStoreEthernetWatcher");
    if (watcher) {
        vpSwizzle(watcher, @"hasEthernetNetworkInterfaces", (IMP)vpWiFiBoolNo);
        vpSwizzle(watcher, @"ethernetNetworkInterfaces", (IMP)vpWiFiEmptyArray);
    }
}

static BOOL vpWiFiSpoofEnabled(void) {
    id stored = VPCellularReadStoredPreference(CFSTR("VPhoneWifiSpoof"));
    if ([stored isKindOfClass:NSNumber.class] || [stored isKindOfClass:NSString.class])
        return [stored boolValue];
    return YES;
}

static void vpInstallAttempt(int tick) {
    BOOL monitor = NSClassFromString(@"WFWiFiStateMonitor") != Nil;
    BOOL client = NSClassFromString(@"WFClient") != Nil;
    BOOL cwf = NSClassFromString(@"CWFInterface") != Nil;
    BOOL watcher = NSClassFromString(@"PSSystemConfigurationDynamicStoreEthernetWatcher") != Nil;
    if (tick <= 1 || tick == 5 || tick == 20) vpWifiLog("tick %d monitor=%d client=%d cwf=%d watcher=%d", tick, monitor, client, cwf, watcher);
    if (monitor || client || cwf || watcher) {
        vpInstallWiFiClasses();
        static BOOL logged;
        if (!logged && tick <= 1) {
            logged = YES;
            // os_log so it shows up in the unified log (NSLog is often dropped from syslog captures).
            os_log_t log = os_log_create("com.vphone.wifispoof", "spoof");
            os_log(log, "VPWiFiSpoof: hooked monitor=%d client=%d cwf=%d watcher=%d in %{public}@", monitor, client, cwf, watcher,
                   NSProcessInfo.processInfo.processName);
        }
    }
}

void VPInstallWiFiSpoof(void) {
    vpWifiLog("install in %s", NSProcessInfo.processInfo.processName.UTF8String);
    if (!vpWiFiSpoofEnabled()) { vpWifiLog("disabled by pref"); return; }
    void *h1 = dlopen("/System/Library/PrivateFrameworks/WiFiKit.framework/WiFiKit", RTLD_LAZY);
    void *h2 = dlopen("/System/Library/PrivateFrameworks/CoreWiFi.framework/CoreWiFi", RTLD_LAZY);
    vpWifiLog("dlopen wifikit=%p corewifi=%p monitorClass=%p", h1, h2, (__bridge void *)NSClassFromString(@"WFWiFiStateMonitor"));
    dispatch_async(dispatch_get_main_queue(), ^{
        vpInstallAttempt(0);
    });
    // WiFiKit / CoreWiFi may load lazily (or after Settings builds its rows), so keep
    // checking for a while. Each pass is cheap and idempotent.
    dispatch_source_t timer = dispatch_source_create(DISPATCH_SOURCE_TYPE_TIMER, 0, 0, dispatch_get_main_queue());
    if (timer) {
        dispatch_source_set_timer(timer, dispatch_time(DISPATCH_TIME_NOW, (int64_t)(0.4 * NSEC_PER_SEC)),
                                  (int64_t)(0.4 * NSEC_PER_SEC), (int64_t)(0.1 * NSEC_PER_SEC));
        __block int ticks = 0;
        dispatch_source_set_event_handler(timer, ^{
            ticks++;
            if (ticks > 150) {
                dispatch_source_cancel(timer);
                return;
            }
            vpInstallAttempt(ticks);
        });
        dispatch_resume(timer);
    }
}
