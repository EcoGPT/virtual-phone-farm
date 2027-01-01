#!/usr/bin/env python3
"""geo.py <vm> <relay-port>: align the phone's timezone, location and host/device name with the
residential egress IP (so the device doesn't look like a San Francisco phone on a Georgia/Missouri
Cox/Wisper line). Prints JSON. Uses ip-api.com through the VM's relay (so it sees what TikTok sees)."""
import os, sys, json, subprocess, time, urllib.request
ROOT='/Users/eco/repos/.worktrees/ecogpt-mono/e3-357bb93e-131b76d386e834c4'
sys.path.insert(0, os.path.join(ROOT,'tmp/vphone/scripts'))
import importlib.util
spec=importlib.util.spec_from_file_location('vq', os.path.join(ROOT,'tmp/vphone/scripts/vq.py')); vq=importlib.util.module_from_spec(spec); spec.loader.exec_module(vq)

def geo(port):
    out=subprocess.run(['curl','-s','-m','25','--socks5-hostname','127.0.0.1:%d'%port,
        'http://ip-api.com/json/?fields=status,countryCode,regionName,city,zip,lat,lon,timezone,isp,proxy,hosting,query'],capture_output=True,text=True).stdout
    try: return json.loads(out)
    except Exception: return {'raw': out[:200]}

def main(vm, port):
    os.chdir(ROOT); vq.SOCK="tmp/vphone/root/machines/%s/vphone.sock"%vm
    g=geo(port)
    res={'vm':vm,'geo':{k:g.get(k) for k in ('status','countryCode','regionName','city','lat','lon','timezone','isp','query')}}
    if g.get('countryCode')=='US' and g.get('timezone'):
        r=vq.parse(vq.send({'t':'rpc','method':'time.timezone','params':{'identifier':g['timezone']}}, timeout=20))
        res['timezone']=r.get('result', r)
        if g.get('lat') is not None:
            r=vq.parse(vq.send({'t':'rpc','method':'location.services','params':{'enabled':True}}, timeout=20))
            r=vq.parse(vq.send({'t':'rpc','method':'location.set','params':{'latitude':g['lat'],'longitude':g['lon'],'horizontal_accuracy':35}}, timeout=20))
            res['location']=r.get('ok')
    r=vq.parse(vq.send({'t':'rpc','method':'device.name.set','params':{'name':'iPhone'}}, timeout=20)); res['device_name']=r.get('result', r)
    r=vq.parse(vq.send({'t':'rpc','method':'network.hostname.set','params':{'local_host_name':'iPhone'}}, timeout=20)); res['hostname']=r.get('result', r)
    print(json.dumps(res))

if __name__=='__main__':
    main(sys.argv[1], int(sys.argv[2]) if len(sys.argv)>2 else 1089)
