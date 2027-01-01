# Spoofing home Wi-Fi in the vphone-cli iOS 26.1 guest

Read from iOS 26.1 restore dumps (decompiled `.mm`); I ran nothing on the guest.

## 1. What queries Wi-Fi state

**Settings top-level row** (`Preferences_09.mm`, `_06.mm`): Swift `WiFiListItemProvider` owns a `WFWiFiStateMonitor` (`initWithClient:nil handler:`). That monitor's `WFClient` (`WFClient.mm`) creates the private **`CWFInterface`** (`initWithServiceType:1` → `resume`), held in `WFClient.cInterface` / `WFInterface.cInterface`, and `WFClient.powered = [cInterface powerOn]`. `WiFiManagerClientCreate()` (MobileWiFi) is still called only for the legacy `__WiFiDeviceClient` path. The row renders from just two values (`sub_1000EE1FC`/`sub_1000EDA90`): `WFWiFiStateMonitor.state` and `WFWiFiStateMonitor.linkQuality.ssid`. **state 4 + non-empty `WFLinkQuality.ssid` ⇒ “Wi-Fi  <SSID>” connected**; state 2 ⇒ Off, 3 ⇒ Not Connected (enum 0 unknown, 1 off, 2 off/not-connected, 3 not connected, 4 connected, 5 busy). `CNCopyCurrentNetworkInfo` / `NEHotspotNetwork.fetchCurrent` are app APIs; Settings does not use them.

**Control Center** (`WiFiModule.bundle`, `CCUIWiFiModuleViewController.mm`): gets `WFControlCenterStateMonitor` (a `WFWiFiStateMonitor` subclass) from `CCUIConnectivityManager.wifiStateMonitor`. `_currentState = [stateMonitor state]`; `_subtitleTextWithState:` returns `stateMonitor.linkQuality.ssid` only when state == 4; blue/selected comes from `_enabledForState:` (state 4). Same two overrides fix it.

**Wi-Fi detail page** (`WiFiSettingsKit.framework`, `_07.mm`, `_04.mm`, `_09.mm`, `WiFiSettingsKit.mm`): owns its own `CWFInterface` and calls `powerOn`, `wifiUIStateFlags` (bit 0x2 powered, 0x4 associated, 0x8 ?, 0x1 auto-join off), `currentScanResult` → `networkName`, `SSID` (NSData), `BSSID`, `RSSI`, `noise`, `channel`, `supportedSecurityTypes`, `strongestSupportedSecurityType`, `isPersonalHotspot`, `isEAP`, `isOpen`, `matchingKnownNetworkProfile`; plus `IPv4Addresses`, `IPv4SubnetMasks`, `IPv4RouterAddress`, `DNSServerAddresses`, `interfaceName`, `hardwareMACAddress`. Some paths fall back to `SCNetworkServiceCopyProtocol` + `SCNetworkProtocolGetConfiguration` (via `SCPreferencesCreateWithAuthorization("com.apple.wifi.wfsettingskit")`). CoreWiFi is backed by XPC to `wifid`'s `CWFXPCManager`/`CWFXPCRequestProxy` (`__getSSID:`, `__getCurrentScanResult:`, `__getPowerOn`, `__getWiFiUIStateFlags`); the selector is `-SSID`/`-networkName`, not `currentSSID`.

## 2. Tweak precedents
Web search for named “Fake Wi-Fi” tweaks was thin. Verified: `BesiktasliSeba/MacStatusBarAndDock` `macsettings/EthernetFix.x` (hooks `AppleEthernetSettingsController`/`AppleEthernetController`); Frida/jailbreak examples hook `CWFInterface -currentSSID/-SSID`, MobileWiFi `WiFiManagerClientCopyCurrentNetwork`, `CNCopyCurrentNetworkInfo` for SSID spoofing. For iOS 26 Settings/CC the right target is `WFWiFiStateMonitor`.

## 3. Ethernet row
`EthernetListItemProvider` (`Preferences_06.mm`) shows iff `[PSSystemConfigurationDynamicStoreEthernetWatcher.sharedManager hasEthernetNetworkInterfaces]` (`Preferences_08.mm`). That (`…EthernetWatcher.mm`) enumerates `SCNetworkInterfaceCopyAll()`, keeps `en*` unless `isHiddenEthernetInterface:` (USB NCM/USB Ethernet IORegistry parent), requires `_SCNetworkInterfaceGetIOInterfaceType() == 6` (Ethernet), family type 2, subtype ≤1, and no `IFM_ACTIVE` (0x2) in the `SIOCGIFMEDIA` word. Suppress by hooking `-hasEthernetNetworkInterfaces` → `NO` (and `-ethernetNetworkInterfaces` → `@[]`), not by touching en0.

## 4. Simulator
Same situation: no Wi-Fi chip, host interface is Ethernet en0, same `WFWiFiStateMonitor` path. `xcrun simctl status_bar … --dataNetwork wifi --wifiMode active --wifiBars 3` only changes the status-bar glyph (no SSID field, no Settings/CC effect). No plist sets a displayed SSID; the hooks below work there too.

## 5. Hook plan

**P0 — Settings row + Control Center** (Preferences and SpringBoard processes). Swizzle `WFWiFiStateMonitor` (inherited by `WFControlCenterStateMonitor`):
- `- (long long)state` → `4`
- `- (WFLinkQuality *)linkQuality` → `[[WFLinkQuality alloc] initWithSSID:@"NETGEAR47-5G" rssi:-52 scaledRSSI:0.9]`
- `- (BOOL)associatedToCarPlayOnly` → `NO`
Keep monitoring alive so the handler still fires. Also `WFClient -powered` → `YES`, `WFClient -cInterface` non-nil, `WFInterface -cInterface` non-nil.

**P1 — detail page** (Preferences, `dlopen` CoreWiFi, swizzle `CWFInterface`):
- `- (BOOL)powerOn` → `YES`; `- (unsigned long long)wifiUIStateFlags` → `6`
- `- (id)currentScanResult` → fake: `networkName`/`SSID`/`BSSID` `a4:2b:b0:12:34:56`/`RSSI -52`/`noise -92`/`channel` 44 5GHz/`supportedSecurityTypes 0x200`/`strongestSupportedSecurityType`/`isPersonalHotspot NO`/`isEAP NO`/`isOpen NO`/`isWPA YES`/`isOWE NO`/`isWAPI NO`/`isCarPlay NO`/`matchingKnownNetworkProfile nil`.
- `- (id)SSID` → `[@"NETGEAR47-5G" dataUsingEncoding:NSUTF8StringEncoding]`; `-networkName` → `@"NETGEAR47-5G"`; `-BSSID` and `-MACAddress`/`-hardwareMACAddress` → `@"a4:2b:b0:12:34:56"`; `-RSSI` → `-52`; `-interfaceName` → `@"en0"`.
- `-IPv4Addresses` → `@[@"192.168.1.42"]`; `-IPv4SubnetMasks` → `@[@"255.255.255.0"]`; `-IPv4RouterAddress` → `@"192.168.1.1"`; `-DNSServerAddresses` → `@[@"192.168.1.1", @"8.8.8.8"]`; mirror on `globalIPv4*`/`globalDNSServerAddresses`.

**P2 — hide Ethernet row** (Preferences): `PSSystemConfigurationDynamicStoreEthernetWatcher -hasEthernetNetworkInterfaces` → `NO`, `-ethernetNetworkInterfaces` → `@[]`; post `com.apple.Preferences.Ethernet` after install.

**P3 — optional** (configd): dynamic-store keys `State:/Network/Interface/en0/IPv4` {Addresses:["192.168.1.42"], Router:"192.168.1.1", SubnetMasks:["255.255.255.0"]}, `State:/Network/Global/IPv4` {PrimaryInterface:"en0", PrimaryService:"<svcID>", Router:"192.168.1.1"}, `Setup:/Network/Service/<svcID>/IPv4` {ConfigMethod:DHCP, Router:"192.168.1.1"}, `State:/Network/Service/<svcID>/DNS` {ServerAddresses:["192.168.1.1"], DomainName:"lan"}. If `wifid` runs, swizzle `CWFXPCRequestProxy` getters too. Traffic still rides en0.

**MobileGestalt:** the row is gated on `MobileGestalt_get_wifiCapability` (`Preferences_01.mm`); spoof true if the row is missing.

## Sources
- [iPhone18-3_26.1_23B85_Restore](https://github.com/EthanArbuckle/iPhone18-3_26.1_23B85_Restore): `Preferences_06/08/09.mm`, `WiFiKit/WFWiFiStateMonitor.mm`, `WFClient.mm`, `WFInterface.mm`, `CCUIWiFiModuleViewController.mm`, `WiFiSettingsKit_*.mm`, `PSSystemConfigurationDynamicStoreEthernetWatcher.mm`, `CWFInterface.mm`, `configd_01.mm`
- [CWFInterface.h](https://github.com/qingralf/iOS18-Runtime-Headers/blob/main/PrivateFrameworks/CoreWiFi.framework/CWFInterface.h), [CWFSCNetworkConfiguration.h](https://github.com/qingralf/iOS18-Runtime-Headers/blob/main/PrivateFrameworks/CoreWiFi.framework/CWFSCNetworkConfiguration.h)
- [EthernetFix.x](https://github.com/BesiktasliSeba/MacStatusBarAndDock/blob/main/macsettings/EthernetFix.x)
- Apple: [NEHotspotNetwork](https://developer.apple.com/documentation/networkextension/nehotspotnetwork), [CNCopyCurrentNetworkInfo](https://developer.apple.com/documentation/systemconfiguration/cncopycurrentnetworkinfo), [SCNetworkConfiguration](https://developer.apple.com/documentation/systemconfiguration/scnetworkconfiguration), [SCNetworkInterface](https://developer.apple.com/documentation/systemconfiguration/scnetworkinterface)
