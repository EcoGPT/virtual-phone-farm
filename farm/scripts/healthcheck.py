#!/usr/bin/env python3
"""healthcheck.py <vm>: re-apply what the host resets on every VM boot/connect
(TZ+location from egress via geo.py, device name, battery ~80% discharging, dark mode).
Safe to run repeatedly; prints JSON."""
import os, sys, json, subprocess, socket, time
ROOT='/Users/eco/repos/.worktrees/ecogpt-mono/e3-357bb93e-131b76d386e834c4'
sys.path.insert(0, os.path.join(ROOT,'tmp/vphone/scripts'))
import farmkit as fk

def host_sock(vm, obj, timeout=20):
    s=socket.socket(socket.AF_UNIX, socket.SOCK_STREAM); s.settimeout(timeout)
    os.chdir(ROOT)
    s.connect('tmp/vphone/root/machines/%s/vphone.sock' % vm)
    s.sendall((json.dumps(obj)+'\n').encode()); buf=b''
    while True:
        d=s.recv(1<<20)
        if not d: break
        buf+=d
        if buf.endswith(b'\n'): break
    s.close(); return buf.decode('utf-8','replace')

def main(vm, port, charge=80):
    out={'vm':vm}
    # battery: ~80% discharging (host synthetic battery; resets to 100% charging on VM restart)
    try:
        r=host_sock(vm, {'t':'battery','charge':charge,'external_power':False,'charging':False})
        out['battery']=json.loads(r).get('result',{}).get('charge')
    except Exception as e: out['battery_err']=str(e)
    # dark mode (system appearance pref, persists)
    fk.set_phone(vm)
    try:
        r=fk.rpc('settings.get',{'domain':'com.apple.uikitservices.userInterfaceStyleMode','key':'UserInterfaceStyleMode'},20)
        if (r.get('result') or {}).get('value')!=2:
            r=fk.rpc('settings.set',{'domain':'com.apple.uikitservices.userInterfaceStyleMode','key':'UserInterfaceStyleMode','value':'2','type':'int'},20)
        out['dark']= (r.get('result') or {}).get('value')
    except Exception as e: out['dark_err']=str(e)
    # geo (TZ, location, device name, hostname) — go through the relay so it sees the egress
    try:
        g=subprocess.run(['python3','-I',os.path.join(ROOT,'tmp/vphone/scripts/geo.py'),vm,str(port)],capture_output=True,text=True,timeout=75).stdout
        j=json.loads(g); out['geo']=j.get('geo'); out['tz']=(j.get('timezone') or {}).get('identifier'); out['name']=(j.get('device_name') or {}).get('name')
    except Exception as e: out['geo_err']=str(e)
    print(json.dumps(out))

if __name__=='__main__':
    main(sys.argv[1], int(sys.argv[2]) if len(sys.argv)>2 else 1089, int(sys.argv[3]) if len(sys.argv)>3 else 80)
