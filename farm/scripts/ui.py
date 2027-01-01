#!/usr/bin/env python3
"""ui.py: tiny guest UI helper via control socket.
usage: ui.py ocr | tap x y (points) | tapx x y (pixels) | swipe x1 y1 x2 y2 [secs] | shot out.jpg | rpc method json"""
import sys, json, socket, time, base64, os
os.chdir('/Users/eco/repos/.worktrees/ecogpt-mono/e3-357bb93e-131b76d386e834c4')
import os as _os
PHONE = _os.environ.get('VPHONE_NAME', 'phone-a')
SOCK = 'tmp/vphone/root/machines/%s/vphone.sock' % PHONE

def send(obj, timeout=90):
    s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM); s.settimeout(timeout); s.connect(SOCK)
    s.sendall((json.dumps(obj) + '\n').encode()); buf = b''
    while True:
        d = s.recv(1 << 20)
        if not d: break
        buf += d
        if buf.endswith(b'\n'): break
    s.close()
    return json.loads(buf.decode('utf-8', 'replace'))

def rpc(m, p=None, timeout=90): return send({'t': 'rpc', 'method': m, 'params': p or {}}, timeout)

def ocr():
    r = rpc('ui.ocr')
    return (r.get('result') or {}).get('blocks', [])

def show(blocks, n=60):
    for b in blocks[:n]:
        print(round(b['x']), round(b['y']), repr(b['text'][:80]))

if __name__ == '__main__':
    a = sys.argv[1:]
    if not a: print(__doc__); sys.exit()
    if a[0] == 'ocr':
        show(ocr())
    elif a[0] == 'tap':
        print(rpc('input.tap', {'x': float(a[1]), 'y': float(a[2])}))
    elif a[0] == 'tapx':
        print(rpc('input.tap', {'x': float(a[1]) / 3, 'y': float(a[2]) / 3}))
    elif a[0] == 'swipe':
        secs = float(a[5]) if len(a) > 5 else 0.35
        print(rpc('input.swipe', {'from': [float(a[1]), float(a[2])], 'to': [float(a[3]), float(a[4])], 'seconds': secs, 'steps': 14}))
    elif a[0] == 'shot':
        r = rpc('screen.screenshot')
        open(a[1], 'wb').write(base64.b64decode(r['result']['data']))
        print(a[1], r['result'].get('bytes'))
    elif a[0] == 'rpc':
        print(json.dumps(rpc(a[1], json.loads(a[2]) if len(a) > 2 else {}))[:3000])
    elif a[0] == 'text':
        print(rpc('input.type', {'text': a[1], 'delay_ms': 40}))
    elif a[0] == 'key':
        print(rpc('input.key', {'name': a[1]}))
