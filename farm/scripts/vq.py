#!/usr/bin/env python3
"""Tiny vphone guest RPC client for phone-a (control-socket transport).
usage: vq.py eval '<js>' [timeout_ms] | vq.py rpc <method> '<json params>' | vq.py shot <png path> | vq.py tap x y | vq.py swipe x1 y1 x2 y2
"""
import os, socket, json, sys, time
os.chdir('/Users/eco/repos/.worktrees/ecogpt-mono/e3-357bb93e-131b76d386e834c4')
SOCK = 'tmp/vphone/root/machines/phone-a/vphone.sock'

def send(obj, timeout=120, bufmax=1 << 26):
    s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    s.settimeout(timeout)
    s.connect(SOCK)
    s.sendall((json.dumps(obj) + '\n').encode())
    buf = b''
    while True:
        d = s.recv(1 << 20)
        if not d:
            break
        buf += d
        if buf.endswith(b'\n'):
            break
    s.close()
    return buf.decode('utf-8', 'replace')

def parse(text):
    try:
        return json.loads(text)
    except Exception:
        return {'raw': text[:2000]}

def main():
    a = sys.argv[1:]
    if not a:
        print(__doc__); return
    cmd = a[0]
    if cmd == 'eval':
        src = a[1]; timeout = int(a[2]) if len(a) > 2 else 30000
        r = parse(send({'t': 'rpc', 'method': 'script.eval', 'params': {'source': src, 'timeout_ms': timeout}}, timeout=timeout / 1000.0 + 20))
        res = r.get('result', r)
        if isinstance(res, dict):
            print(json.dumps({k: res.get(k) for k in ('ok', 'result', 'output', 'crashed', 'message') if k in res})[:6000])
        else:
            print(str(r)[:3000])
    elif cmd == 'rpc':
        params = json.loads(a[2]) if len(a) > 2 else {}
        r = send({'t': 'rpc', 'method': a[1], 'params': params})
        print(r)
    elif cmd == 'raw':
        print(send(json.loads(a[1]))[:6000])
    elif cmd == 'shot':
        r = parse(send({'t': 'screenshot', 'path': a[1]}, timeout=90))
        print(r.get('ok'), r.get('path'))
    elif cmd == 'tap':
        print(send({'t': 'tap', 'x': float(a[1]), 'y': float(a[2]), 'screen': False})[:200])
    elif cmd == 'swipe':
        print(send({'t': 'swipe', 'x1': float(a[1]), 'y1': float(a[2]), 'x2': float(a[3]), 'y2': float(a[4]), 'ms': 350, 'screen': False})[:200])
    else:
        print('unknown', cmd)

if __name__ == '__main__':
    main()
