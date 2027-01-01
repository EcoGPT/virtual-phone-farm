#!/usr/bin/env python3
"""logcap_any.py <phone> <seconds> <outdir> <proc> [<proc> ...] — like logcap.py but any VM."""
import os, sys, json, socket, threading
os.chdir('/Users/eco/repos/.worktrees/ecogpt-mono/e3-357bb93e-131b76d386e834c4')
phone = sys.argv[1]; secs = float(sys.argv[2]); outdir = sys.argv[3]; procs = sys.argv[4:]
SOCK = 'tmp/vphone/root/machines/%s/vphone.sock' % phone

def send(obj, timeout=300):
    s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM); s.settimeout(timeout); s.connect(SOCK)
    s.sendall((json.dumps(obj) + '\n').encode()); buf = b''
    while True:
        d = s.recv(1 << 20)
        if not d: break
        buf += d
        if buf.endswith(b'\n'): break
    s.close(); return buf.decode('utf-8', 'replace')

def run(proc, res):
    try:
        r = send({'t': 'rpc', 'method': 'logs.syslog', 'params': {'seconds': secs, 'max_lines': 4000, 'process': proc}})
        res[proc] = r
    except Exception as e:
        res[proc] = 'ERR ' + repr(e)

res = {}
ts = [threading.Thread(target=run, args=(p, res), daemon=True) for p in procs]
for t in ts: t.start()
for t in ts: t.join()
os.makedirs(outdir, exist_ok=True)
for p in procs:
    fn = os.path.join(outdir, 'cap-%s.json' % p.replace('/', '_'))
    open(fn, 'w').write(res.get(p, '') or '')
    try:
        j = json.loads(res.get(p, '{}')); rr = j.get('result', {})
        print(p, 'count', rr.get('count'), 'len', len(res.get(p, '') or ''))
    except Exception as e:
        print(p, 'parse-fail', (res.get(p, '') or '')[:120])
