#!/usr/bin/env python3
"""ident.py <vm>: give each VM a random home Wi-Fi (SSID/BSSID/IP) + SIM subscriber phone in
com.apple.backboardd prefs (VPhoneWifiSSID/VPhoneWifiBSSID/VPhoneWifiIPv4/VPhoneCellularSubscriber)
so every phone looks like a different household. Prints what was set."""
import os, sys, random, json, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import farmkit as fk

SSIDS = ['NETGEAR%02d-5G', 'NETGEAR%02d', 'SpectrumSetup-%02X%02X', 'Xfinity Mobile %02d', 'Linksys%04d',
         'TP-Link_%04X', 'AT&T%04X', 'Verizon_%04X', 'ARRIS-%02X%02X', 'home-%04x', 'Bell%03d']
SSIDS2 = ['NETGEAR', 'Spectrum', 'Linksys', 'TP-Link', 'ASUS', 'D-Link', 'Motorola', 'eero', 'Google Fiber', 'HOME', 'WIFI', 'Xfinity']

def rand_ssid(rng):
    kind = rng.choice(['netgear', 'isp', 'router', 'plain'])
    if kind == 'netgear':
        return '%s%02d' % (rng.choice(['NETGEAR', 'NETGEAR']), rng.randint(10, 99)) + rng.choice(['', '-5G', '-2.4G'])
    if kind == 'isp':
        return rng.choice(['SpectrumSetup-%02X%02X', 'Xfinity Mobile %02d', 'AT&T%04X', 'Verizon_%04X', 'Bell%03d']) % tuple(
            rng.randint(0, 255) for _ in range(rng.choice([1, 2])))[:1] if False else (
            rng.choice(['SpectrumSetup-%02X%02X' % (rng.randint(0, 255), rng.randint(0, 255)),
                        'Xfinity Mobile %02d' % rng.randint(10, 99),
                        'AT&T%04X' % rng.randint(0x1000, 0xFFFF),
                        'Verizon_%04X' % rng.randint(0x1000, 0xFFFF),
                        'Bell%03d' % rng.randint(100, 999)]))
    if kind == 'router':
        return rng.choice(['Linksys%04d' % rng.randint(1000, 9999), 'TP-Link_%04X' % rng.randint(0x1000, 0xFFFF),
                           'ARRIS-%02X%02X' % (rng.randint(0, 255), rng.randint(0, 255))])
    return (rng.choice(SSIDS2) + '-%04x' % rng.randint(0, 0xFFFF))

def rand_bssid(rng):
    return ':'.join('%02x' % rng.randint(0, 255) for _ in range(5)) + ':%02x' % (rng.randint(0, 255) & 0xfe | 0x02)

def rand_ip(rng):
    return '192.168.%d.%d' % (rng.choice([0, 1, 1, 1, 2, 4, 50, 86]), rng.randint(20, 220))

def main(vm):
    fk.set_phone(vm)
    rng = random.Random(os.urandom(16))
    ssid = rand_ssid(rng)
    bssid = rand_bssid(rng)
    ip = rand_ip(rng)
    for k, v in [('VPhoneWifiSSID', ssid), ('VPhoneWifiBSSID', bssid), ('VPhoneWifiIPv4', ip)]:
        r = fk.rpc('settings.set', {'domain': 'com.apple.backboardd', 'key': k, 'value': v, 'type': 'string'}, timeout=25)
        assert (r.get('ok')), r
    # random SIM subscriber phone in the 555-01xx fiction range
    last4 = '01%02d' % rng.randint(0, 99)
    area = rng.choice([212, 310, 312, 415, 469, 512, 617, 646, 702, 713, 718, 786, 818, 832, 917, 949])
    sub = {'phoneNumber': '+1%d555%s' % (area, last4), 'carrierName': 'Verizon', 'mcc': '311', 'mnc': '480',
           'isoCountryCode': 'us', 'allowsVOIP': False, 'line': 1, 'label': 'mobile'}
    r = fk.rpc('settings.set', {'domain': 'com.apple.backboardd', 'key': 'VPhoneCellularSubscriber', 'value': sub, 'type': 'json'}, timeout=25)
    assert r.get('ok'), r
    print(json.dumps({'vm': vm, 'ssid': ssid, 'bssid': bssid, 'ip': ip, 'sim_phone': sub['phoneNumber']}))

if __name__ == '__main__':
    main(sys.argv[1])
