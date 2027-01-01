#!/usr/bin/env python3
"""bday.py <vm>: drive TikTok birthday picker wheels to a random date between 1960-01-01 and 2004-12-31.
Reads the selected date from AX (combined 'MMMM d, YYYY' or separate month/day/year values), adjusts
year/month/day with slow human drags. Works with slop: stops when AX matches target or after bounded tries."""
import os, sys, time, json, random
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import farmkit as fk

MONTHS = ['January','February','March','April','May','June','July','August','September','October','November','December']

def read_date():
    vals = []
    for e in fk.tree(True, 200):
        v = e.get('value')
        if v is None: continue
        vals.append(str(v))
        lbl = e.get('label')
        if lbl and lbl not in vals: vals.append(str(lbl))
    import re
    for v in vals:
        m = re.match(r'^([A-Z][a-z]+) (\d{1,2}), (\d{4})$', v.strip())
        if m: return (MONTHS.index(m.group(1)), int(m.group(2)), int(m.group(3)))
    m_i = next((MONTHS.index(v) for v in vals if v in MONTHS), None)
    nums = [int(v) for v in vals if v.isdigit()]
    # day is 1..31, year 1900..2100
    years = [n for n in nums if n >= 1900]
    days = [n for n in nums if 1 <= n <= 31]
    if m_i is not None and years and days:
        return (m_i, days[0], years[0])
    return None

def drag(x, y1, y2, dur=0.75, hold_end=0.22, hold_start=0.05):
    fk.swipe(x, y1, x, y2, duration=dur, hold_start=hold_start, hold_end=hold_end, ease='inout')

def main(vm, target=None):
    fk.set_phone(vm)
    rng = random.Random(os.urandom(8))
    if target is None:
        target = (rng.randint(0, 11), rng.randint(1, 28), rng.randint(1960, 2004))
    start = read_date()
    if start is None:
        print(json.dumps({'ok': False, 'error': 'no birthday value visible'})); sys.exit(1)
    print('start', start, 'target', target)
    # YEAR: calibrate points-per-year from observation: year wheel (x~292, y 336..627)
    # empirical: slow drag ~22pt per year? We use adaptive: measure delta, adjust.
    def get(): return read_date()
    def tune(col, x, lo, hi, target_val, max_iter=40):
        # col in {'year','month','day'}; y-range [lo,hi]
        obj = lambda: get()[0 if col=='month' else (1 if col=='day' else 2)]
        units_per_px = {'year': 1/22.0, 'month': 1/30.0, 'day': 1/27.0}[col]
        for i in range(max_iter):
            c = get()
            if c is None: return False
            cur = c[0 if col=='month' else (1 if col=='day' else 2)]
            if cur == target_val: return True
            diff = target_val - cur
            # direction: for year & month & day: finger up (y decreasing) moves forward (later/+)? From observations:
            # year: 1951 -> 1953 with drag up 60pt (+2: forward); down = earlier.
            # month: 11 -> 9 with drag down 60pt (-2: down = earlier). so up = forward (+).
            # day: 31 -> 26 with drag down 27pt (down = earlier). so up = forward (+).
            px = abs(diff) / units_per_px
            px = max(12, min(px, hi - lo))
            if diff > 0:   # need forward → finger up
                y1 = hi; y2 = hi - px
            else:
                y1 = lo; y2 = lo + px
            drag(x, y1, y2, dur=0.75 if abs(diff) > 3 else 0.6, hold_end=0.2)
            time.sleep(0.85)
            c2 = get()
            if c2 is not None and c2 == c:
                # no movement — try bigger or opposite sign nudge
                drag(x, hi, lo, dur=0.9, hold_end=0.3); time.sleep(0.9)
        return get() is not None and get()[0 if col=='month' else (1 if col=='day' else 2)] == target_val
    tune('year', 292, 350, 615, target[2], 48)
    tune('month', 124, 345, 620, target[0], 30)
    tune('day', 214, 345, 620, target[1], 30)
    final = get()
    print('final', final)
    print(json.dumps({'ok': final is not None and final[0]==target[0] and final[2]==target[2], 'date': final, 'target': target}))

if __name__ == '__main__':
    main(sys.argv[1], tuple(int(x) for x in sys.argv[2].split('-')) if len(sys.argv) > 2 else None)
