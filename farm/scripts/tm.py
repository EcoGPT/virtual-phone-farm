#!/usr/bin/env python3
"""tm.py new | inbox <email> <token> | read <email> <token> [msgid]
temp-mail.io disposable inbox helper (host side). State saved to tmp/vphone/tmpmail-<label>.json"""
import sys, json, os, re, urllib.request, time
BASE = 'https://api.internal.temp-mail.io/api/v3'
UA = 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Safari/537.36'

def req(url, data=None, token=None):
    h = {'User-Agent': UA, 'Accept': 'application/json'}
    if data is not None:
        h['Content-Type'] = 'application/json'
        data = json.dumps(data).encode()
    if token:
        h['Authorization'] = 'Bearer ' + token
    r = urllib.request.Request(url, data=data, headers=h)
    return json.loads(urllib.request.urlopen(r, timeout=25).read().decode())

def new(label='default', minlen=10, maxlen=10):
    r = req(BASE + '/email/new', {'min_name_length': minlen, 'max_name_length': maxlen})
    rec = {'email': r['email'], 'token': r.get('token', ''), 'created': int(time.time())}
    p = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', f'tmpmail-{label}.json')
    json.dump(rec, open(p, 'w'))
    print(json.dumps(rec))

def msgs(email, token):
    return req(f'{BASE}/email/{email}/messages', token=token)

def body(email, token, mid):
    return req(f'{BASE}/email/{email}/messages/{mid}', token=token)

if __name__ == '__main__':
    a = sys.argv[1:]
    if a[0] == 'new':
        new(*a[1:])
    elif a[0] == 'inbox':
        for m in msgs(a[1], a[2]):
            print(m.get('created_at'), m.get('from'), m.get('subject'), m.get('id'))
    elif a[0] == 'read':
        if len(a) > 3:
            m = body(a[1], a[2], a[3])
        else:
            ms = msgs(a[1], a[2])
            m = body(a[1], a[2], ms[0]['id']) if ms else {}
        print(json.dumps(m)[:3000])
        txt = (m.get('subject') or '') + ' ' + (m.get('body_text') or m.get('body_html') or '')
        codes = re.findall(r'\b(\d{6})\b', txt)
        if codes: print('CODES', codes)
