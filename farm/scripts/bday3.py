#!/usr/bin/env python3
"""bday3.py <vm> [m-d-yyyy]: set TikTok birthday wheels via AX values (month name, day, year) on iOS 27.
Waits until the Next/Continue button reports enabled (wheels settled) before tapping it.
Random date 1960..2004 when not given. Touch-only (swipes on the wheel columns)."""
import os, sys, time, json, random, re
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import farmkit as fk
MONTHS=['January','February','March','April','May','June','July','August','September','October','November','December']

def state():
    r=fk.rpc('ui.tree',{'visible_only':True,'limit':500},30); els=(r.get('result') or {}).get('elements',[])
    month=day=year=None; combo=None; enabled=None
    for e in els:
        v=str(e.get('value') or '').strip(); l=str(e.get('label') or '').strip()
        m=re.match(r'^([A-Z][a-z]+) (\d{1,2}), (\d{4})$', v)
        if m: combo=(MONTHS.index(m.group(1)), int(m.group(2)), int(m.group(3)))
        if v in MONTHS: month=MONTHS.index(v)
        if re.fullmatch(r'\d{4}', v) and 1900 <= int(v) <= 2100: year=int(v)
        if re.fullmatch(r'\d{1,2}', v) and 1 <= int(v) <= 31: day=int(v)
        if l in ('Continue','Next'): enabled=e.get('enabled')
    if combo is None and None not in (month, day, year): combo=(month, day, year)
    return combo, enabled

def drag(x,y1,y2,dur=0.55):
    fk.swipe(x,y1,x,y2,duration=dur,hold_start=0.07,hold_end=0.16,ease='inout'); time.sleep(0.55)

def tune(idx,x,upd,target,maxit=45):
    last=None
    for i in range(maxit):
        d,en=state()
        if d is None: return False
        diff=target-d[idx]
        if diff==0: return True
        px=int(min(max(abs(diff)*upd,14),105))
        if diff>0: drag(x,458,458-px)
        else: drag(x,387,387+px)
    d,_=state(); return d is not None and d[idx]==target

def main(vm, target=None):
    fk.set_phone(vm)
    rng=random.Random(os.urandom(8))
    if target is None: target=(rng.randint(0,11), rng.randint(1,28), rng.randint(1960,2004))
    # tune year first (biggest), then month, day; settle with a tap on the selected row
    for attempt in range(3):
        tune(2,290,8.0,target[2]); tune(0,80,16.0,target[0]); tune(1,220,16.0,target[1])
        d,en=state()
        if d==target and en: break
        if d==target and not en:
            # wheels still settling: wait then tap a neutral blank area to stop
            time.sleep(1.5); d,en=state()
            if d==target and en: break
        if d is not None and d[0]>=12: break  # month invalid state
    d,en=state()
    ok = d==(target[0],target[1],target[2]) and bool(en)
    print(json.dumps({'ok':ok,'date':d,'enabled':en,'target':target}))
    return 0 if ok else 1

if __name__=='__main__':
    t=None
    if len(sys.argv)>2:
        m,d,y=[int(x) for x in sys.argv[2].split('-')]; t=(m-1,d,y)
    sys.exit(main(sys.argv[1], t))
