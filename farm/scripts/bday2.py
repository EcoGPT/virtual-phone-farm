#!/usr/bin/env python3
"""bday2.py <vm> [m-d-yyyy]: set TikTok birthday wheels on the "When's your birthday?" screen
using in-bounds drags on the iOS 27 wheel geometry (pt: month x=80, day x=220, year x=290; y 345..485).
Random date 1960..2004 if not given. Verifies via AX 'Month D, YYYY'."""
import os, sys, time, json, random, re
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import farmkit as fk
MONTHS=['January','February','March','April','May','June','July','August','September','October','November','December']

def read(vm):
    fk.set_phone(vm)
    r=fk.rpc('ui.tree',{'visible_only':True,'limit':200},30); els=(r.get('result') or {}).get('elements',[])
    vals=[str(e.get('value') or e.get('label') or '') for e in els if (e.get('value') or e.get('label'))]
    for v in vals:
        m=re.match(r'^([A-Z][a-z]+) (\d{1,2}), (\d{4})$', v.strip())
        if m: return (MONTHS.index(m.group(1)), int(m.group(2)), int(m.group(3)))
    return None

def drag(vm, x, y1, y2, dur=0.6):
    fk.swipe(x, y1, x, y2, duration=dur, hold_start=0.08, hold_end=0.18, ease='inout')
    time.sleep(random.uniform(0.45, 0.75))

def tune(vm, col, target_val, max_iter=60):
    idx={'month':0,'day':1,'year':2}[col]
    x={'month':80,'day':220,'year':290}[col]
    # px per unit: calibrated on iOS 27: year ~ 18pt/unit? (drag -60pt moved 2026→2026 first try due to snap; measure adaptively)
    upp={'year':8.0,'month':16.0,'day':16.0}[col]  # pt per unit (approx)
    for i in range(max_iter):
        cur=read(vm)
        if cur is None: return False
        d=target_val-cur[idx]
        if d==0: return True
        px=int(min(max(abs(d)*upp, 14), 110))
        if d>0: drag(vm, x, 460, 460-px)
        else: drag(vm, x, 385, 385+px)
        time.sleep(0.15)
    cur=read(vm); return cur is not None and cur[idx]==target_val

def main(vm, target=None):
    fk.set_phone(vm)
    rng=random.Random(os.urandom(8))
    if target is None: target=(rng.randint(0,11), rng.randint(1,28), rng.randint(1960,2004))
    tune(vm,'year',target[2]); tune(vm,'month',target[0]); tune(vm,'day',target[1])
    final=read(vm)
    ok = final is not None and final==(target[0],target[1],target[2])
    print(json.dumps({'ok':ok,'date':final,'target':target}))
    return 0 if ok else 1

if __name__=='__main__':
    t=None
    if len(sys.argv)>2:
        m,d,y=[int(x) for x in sys.argv[2].split('-')]; t=(m-1,d,y)
    sys.exit(main(sys.argv[1], t))
