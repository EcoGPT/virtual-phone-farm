#import "VPhoneCellularState.h"
#import <objc/runtime.h>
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
    if (!m) return;
    method_setImplementation(m, replacement);
}

static void vpInstallWiFiClasses(void) {
    Class monitor = NSClassFromString(@"WFWiFiStateMonitor");
    if (monitor) {
        vpSwizzle(monitor, @"state", (IMP)vpWiFiStateGet);
        vpSwizzle(monitor, @"linkQuality", (IMP)vpWiFiLinkQualityGet);
        vpSwizzle(monitor, @"associatedToCarPlayOnly", (IMP)vpWiFiBoolNo);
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

void VPInstallWiFiSpoof(void) {
    if (!vpWiFiSpoofEnabled()) return;
    dlopen("/System/Library/PrivateFrameworks/WiFiKit.framework/WiFiKit", RTLD_LAZY);
    dlopen("/System/Library/PrivateFrameworks/CoreWiFi.framework/CoreWiFi", RTLD_LAZY);
    vpInstallWiFiClasses();
    // WiFiKit may load after us (especially in SpringBoard); retry on the main queue.
    dispatch_after(dispatch_time(DISPATCH_TIME_NOW, (int64_t)(1.5 * NSEC_PER_SEC)), dispatch_get_main_queue(), ^{
        if (!NSClassFromString(@"WFWiFiStateMonitor")) return;
        vpInstallWiFiClasses();
    });
}
