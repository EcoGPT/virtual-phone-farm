#!/usr/bin/env python3
"""phone_signup_phone3.py <vm>: on the TikTok Create account phone screen, buy never-used SMS-Bus numbers
and try each until one is NOT already a TikTok account (existing accounts jump to 'Verify it's really you').
Handles: type number, Continue, poll SMS-Bus get/sms, enter code. Stops at Create password / Create name / For You."""
import os, sys, json, time, random, re, subprocess, urllib.request, urllib.parse
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import farmkit as fk
ROOT = '/Users/eco/repos/.worktrees/ecogpt-mono/e3-357bb93e-131b76d386e834c4'
TOKEN = '9b8eb02c78fc408ea4160d2d0e59d4a1'
def sms(rid):
    url = 'https://sms-bus.com/api/control/get/sms?' + urllib.parse.urlencode({'token': TOKEN, 'request_id': rid})
    return json.load(urllib.request.urlopen(urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'}), timeout=25))
def buy():
    out = subprocess.run(['python3', '-I', os.path.join(ROOT, 'tmp/vphone/scripts/smsbuy.py')], capture_output=True, text=True).stdout.strip().splitlines()[-1]
    return json.loads(out)
def ocr():
    r = fk.rpc('ui.ocr', {}, 25); return ' '.join(b.get('text','') for b in (r.get('result') or {}).get('blocks',[]) if b.get('text'))
def tree():
    r = fk.rpc('ui.tree', {'visible_only': True, 'limit': 150}, 20); return (r.get('result') or {}).get('elements', [])
def center_of(label):
    for e in tree():
        if str(e.get('label') or '') == label and e.get('frame'):
            f = e['frame']; return (f['x'] + f['width']/2, f['y'] + f['height']/2)
    return None
def tap_text(t, hold=0.07):
    for b in fk.ocr():
        if t.lower() in b.get('text','').lower():
            fk.tap(b['x']+b['width']/2, b['y']+b['height']/2, hold=hold); return True
    return False

def main(vm, max_tries=8):
    fk.set_phone(vm)
    for k in range(max_tries):
        # make sure we're on Create account phone screen
        txt = ocr()
        if 'Create account' not in txt:
            print('not on Create account screen:', txt[:160]); return 1
        d = buy(); num = d['local']; rid = d['request_id']
        print('try', k, 'number', num, 'req', rid, flush=True)
        fk.tap(235, 231); time.sleep(1.0)
        kk = fk.keyboard_keys()
        for i in range(12): fk.press_key('delete'); time.sleep(0.04)
        time.sleep(0.3)
        for ch in num:
            x, y = kk[ch]; fk.tap(x, y, jitter=1.2); time.sleep(random.uniform(0.1, 0.24))
        time.sleep(0.5)
        fk.tap(230, 517, hold=0.08)
        t0 = time.time(); accepted = False
        while time.time() - t0 < 25:
            time.sleep(1.5); s = ocr()
            if 'Enter code' in s: accepted = True; break
            if 'Maximum number' in s: break
        if not accepted:
            print('  -> not accepted:', ocr()[:160], flush=True); continue
        # poll SMS
        code = None; t0 = time.time()
        while time.time() - t0 < 150:
            try: r = sms(rid)
            except Exception as e: r = {'err': str(e)}
            if r.get('code') == 200 and r.get('data'): code = r['data']; break
            if r.get('code') == 50102: break
            time.sleep(4)
        if not code:
            print('  -> no sms', flush=True); return 2
        print('  code', code, flush=True)
        kk = fk.keyboard_keys()
        for ch in code:
            x, y = kk[ch]; fk.tap(x, y, jitter=1.2); time.sleep(random.uniform(0.12, 0.26))
        t0 = time.time(); nxt = ''
        while time.time() - t0 < 40:
            time.sleep(2); nxt = ocr()
            if any(w in nxt for w in ('Create password','Create name','For You','Verify it','suspended','banned','Verification failed')): break
        print('  ->', nxt[:200].replace('\n',' '), flush=True)
        if 'Verify it' in nxt:
            # existing account: close (X at 366,84) then back chevron (32,90) to Create account
            fk.tap(366, 84, hold=0.06); time.sleep(2.0); fk.tap(32, 90, hold=0.06); time.sleep(2.5)
            continue
        if 'Verification failed' in nxt:
            fk.tap(32, 90, hold=0.06); time.sleep(2.5); continue
        print(json.dumps({'ok': True, 'number': num, 'local': num, 'request_id': rid, 'sms_code': code, 'next': nxt[:120]}))
        return 0
    print(json.dumps({'ok': False})); return 1

if __name__ == '__main__':
    sys.exit(main(sys.argv[1], int(sys.argv[2]) if len(sys.argv) > 2 else 8))
