#!/usr/bin/env python3
"""try_numbers.py <vm> [n]: buy never-used SMS-Bus numbers and test each once on the TikTok 'Create account' phone screen.
Each tap: if TikTok accepts it ("Enter code" screen) → stop and print the accepted number + request_id; the caller polls SMS-Bus get/sms.
If TikTok answers "Maximum number of attempts reached" → replace with next number (never tap the same number twice)."""
import os, sys, time, json, subprocess
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import farmkit as fk

def main(vm, n=6):
    fk.set_phone(vm)
    for k in range(n):
        out = subprocess.run(['python3', '-I', os.path.join(os.path.dirname(os.path.abspath(__file__)), 'smsbuy.py')], capture_output=True, text=True).stdout.strip()
        d = json.loads(out.splitlines()[-1])
        local = d['local']; rid = d['request_id']
        print('try', k, 'number', d['number'], 'req', rid, flush=True)
        # clear field: tap field, delete up to 16 digits typed so far
        # find phone field/continue: screen layout y~196 field, Continue ~503
        fk.tap(180, 196); time.sleep(0.9)
        kk = fk.keyboard_keys()
        if fk.keyboard_page(kk) != 'pin':
            print('keyboard not pin:', fk.keyboard_page(kk)); return
        for i in range(17):
            fk.press_key('delete'); time.sleep(0.06)
        time.sleep(0.3)
        for ch in local:
            fk.press_key(ch); time.sleep(0.12)
        time.sleep(0.4)
        # verify field
        oc = [b['text'] for b in fk.ocr()]
        fk.tap(196, 503)
        t0 = time.time(); accepted = False
        while time.time() - t0 < 12:
            time.sleep(1.5)
            oc = [b['text'] for b in fk.ocr()]
            s = ' '.join(oc)
            if 'Enter code' in s or '6-digit' in s or 'Verify' in s:
                accepted = True; break
            if 'Maximum number' in s:
                break
        print('  ->', 'ACCEPTED' if accepted else ('MAX' if any('Maximum number' in t for t in oc) else 'UNKNOWN'), '|', ' / '.join(t[:30] for t in oc[:6]), flush=True)
        if accepted:
            print(json.dumps({'ok': True, 'number': d['number'], 'local': local, 'request_id': rid}))
            return
        # back to Create account phone screen if we navigated? (we didn't). Next iteration replaces the number.
    print(json.dumps({'ok': False}))

if __name__ == '__main__':
    main(sys.argv[1], int(sys.argv[2]) if len(sys.argv) > 2 else 6)
