#!/usr/bin/env python3
"""warm.py <vm> [minutes]: one humanized warming session on the TikTok For You feed.
Watches videos (lognormal dwell), scrolls, likes some, opens comments to read, sometimes posts a
short natural comment or follows the creator, peeks at own profile, then leaves the app on the feed.
All input goes through farmkit touch events (touch_down/move/up with gaussian jitter, eased swipes)."""
import os, sys, json, time, random, math
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import farmkit as fk

LOG = '/Users/eco/repos/.worktrees/ecogpt-mono/e3-357bb93e-131b86e861a72a2a1a5/scripts'  # placeholder replaced below
ROOT = '/Users/eco/repos/.worktrees/ecogpt-mono/e3-357bb93e-131b86e861a72a2a1a5'
LOGF = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'logs', 'warm.log')

COMMENTS = [
    'this is so good', 'omg i needed this', 'love this!!', 'so true', 'haha this made my day',
    'wait this is actually helpful', 'saving this for later', 'the best one yet', 'this deserves more views',
    'how is this so underrated', 'love the energy', 'ok this is my new favorite', 'so satisfying to watch',
    'cant stop watching this', 'this is great content', 'the vibes are immaculate', 'obsessed with this',
    'you just gained a follower', 'this is so relatable', 'honestly needed to see this today',
]

def log(obj):
    try:
        with open(LOGF, 'a') as f:
            f.write(json.dumps(obj) + '\n')
    except Exception:
        pass
    print(json.dumps(obj), flush=True)

def tree():
    r = fk.rpc('ui.tree', {'visible_only': True, 'limit': 250}, 25)
    return (r.get('result') or {}).get('elements', [])

def el_by(prefix, els=None):
    for e in (els or tree()):
        lbl = str(e.get('label') or '')
        if lbl.startswith(prefix):
            return e
    return None

def center(e):
    f = e.get('frame') or {}
    return (f.get('x', 0) + f.get('width', 0) / 2, f.get('y', 0) + f.get('height', 0) / 2)

def handle_dialogs(vm):
    """Dismiss common TikTok popups like a person would: turn on viewer history, allow notifications."""
    els = tree()
    labels = [str(e.get('label') or '') for e in els]
    joined = ' | '.join(labels)
    if 'Turn on viewer history' in joined or 'viewer history' in joined.lower():
        for e in els:
            if str(e.get('label') or '') == 'Turn on':
                fk.tap(*center(e), hold=0.07); time.sleep(1.5); return True
    for e in els:
        lbl = str(e.get('label') or '')
        if lbl == 'Allow' or lbl == 'Allow While Using App' or lbl == 'Allow Full Access':
            fk.tap(*center(e), hold=0.07); time.sleep(1.5); return True
    for e in els:
        lbl = str(e.get('label') or '')
        if lbl == 'Close' or lbl == 'Not now':
            fk.tap(*center(e), hold=0.06); time.sleep(1.2); return True
    return False

def wait_for_feed(max_wait=12.0):
    t0 = time.time()
    while time.time() - t0 < max_wait:
        els = tree()
        if el_by('Like video', els) or el_by('Video liked', els):
            return els
        if handle_dialogs(vm=None):
            continue
        hh = el_by('Home', els)
        if hh and random.random() < 0.5:
            fk.tap(*center(hh), hold=0.06)
        time.sleep(1.0)
    return tree()

def human_scroll_next():
    x = random.uniform(150, 240)
    y1 = random.uniform(600, 680)
    y2 = random.uniform(170, 260)
    fk.swipe(x, y1, x + random.uniform(-14, 14), y2, duration=random.uniform(0.22, 0.42),
             ease='out', hold_start=random.uniform(0.01, 0.05), hold_end=random.uniform(0.02, 0.07))

def watch_time():
    # lognormal median ~11s, clamp 3..48s
    d = random.lognormvariate(math.log(11.0), 0.6)
    return min(max(d, 3.0), 48.0)

def type_comment(text, vm):
    fk.type_text(text, correct_rate=0.01)
    time.sleep(random.uniform(0.4, 0.9))
    # tap the send arrow (paper plane) — AX label 'Send comment' or red arrow top right of comment bar
    btn = None
    for e in tree():
        lbl = str(e.get('label') or '')
        if 'send' in lbl.lower() or lbl.lower() == 'post comment':
            btn = e; break
    if btn:
        fk.tap(*center(btn), hold=0.07)
    else:
        fk.tap(355, 500, hold=0.07)
    time.sleep(random.uniform(1.5, 3.0))

def session(vm, minutes=6.0):
    fk.set_phone(vm)
    t_end = time.time() + minutes * 60
    log({'ev': 'start', 'vm': vm, 'minutes': minutes})
    # be on the feed
    fg = fk.rpc('apps.foreground', {}, 20).get('result') or {}
    if fg.get('bundle_id') != 'com.zhiliaoapp.musically':
        fk.rpc('apps.launch', {'bundle_id': 'com.zhiliaoapp.musically'}, 30)
        time.sleep(random.uniform(4, 7))
    else:
        # if the app is open on another page, go Home via the tab bar
        els = tree()
        home = None
        for e in els:
            if str(e.get('label') or '') == 'Home':
                home = e; break
        if home and not el_by('Like video', els) and not el_by('Video liked', els) and not el_by('Like video', els):
            # only tab if we don't see feed buttons (maybe profile/settings)
            fk.tap(*center(home), hold=0.06); time.sleep(random.uniform(2.0, 3.5))
    n_videos = 0
    actions = []
    while time.time() < t_end and n_videos < 40:
        els = tree()
        feed = el_by('feedcells', els)
        like = el_by('Like video', els) or el_by('Video liked', els)
        if not (like or feed):
            # not on a feed cell (dialog, sheet, wrong page) — clear dialogs, tap Home, wait
            handle_dialogs(None)
            els = tree()
            feed = el_by('feedcells', els)
            like = el_by('Like video', els) or el_by('Video liked', els)
            if not (like or feed):
                hh = el_by('Home', els)
                if hh:
                    fk.tap(*center(hh), hold=0.06); time.sleep(random.uniform(1.8, 3.2))
                time.sleep(1.0)
                els = tree()
                if not (el_by('feedcells', els) or el_by('Like video', els) or el_by('Video liked', els)):
                    continue
        els = tree()
        like = el_by('Like video', els) or el_by('Video liked', els)
        n_videos += 1
        dwell = watch_time()
        # during dwell: maybe a tiny pause then nothing; just sleep in two chunks
        time.sleep(dwell * random.uniform(0.4, 0.6))
        time.sleep(dwell * random.uniform(0.4, 0.6))
        # like?
        liked = el_by('Video liked', els) is not None
        if not liked and like is not None and random.random() < 0.30:
            e = el_by('Like video', els)
            if e:
                fk.tap(*center(e), hold=random.uniform(0.05, 0.1)); time.sleep(random.uniform(0.4, 0.9))
                actions.append('like')
        # follow? (creator row 'Follow <name>')
        if random.random() < 0.12:
            fe = None
            for e in els:
                lbl = str(e.get('label') or '')
                if lbl.startswith('Follow ') and not lbl.startswith('Following'):
                    fe = e; break
            if fe:
                fk.tap(*center(fe), hold=random.uniform(0.05, 0.1)); time.sleep(random.uniform(0.8, 1.6))
                actions.append('follow')
        # comments: open, read, maybe write
        if random.random() < 0.30:
            ce = el_by('Read or add comments', els)
            if ce:
                fk.tap(*center(ce), hold=random.uniform(0.06, 0.1)); time.sleep(random.uniform(1.8, 3.0))
                # read a bit: small scrolls in the comment sheet
                for _ in range(random.randint(0, 3)):
                    x = random.uniform(140, 250)
                    fk.swipe(x, random.uniform(500, 560), x + random.uniform(-8, 8), random.uniform(360, 420),
                             duration=random.uniform(0.3, 0.5), ease='inout'); time.sleep(random.uniform(0.8, 1.8))
                if random.random() < 0.25:
                    # write a natural comment
                    add = None
                    for e in tree():
                        lbl = str(e.get('label') or '')
                        if 'Add comment' in lbl: add = e; break
                    if add:
                        fk.tap(*center(add), hold=0.07); time.sleep(random.uniform(1.0, 1.8))
                        try:
                            kk = {}
                            for _ in range(12):
                                kk = fk.keyboard_keys()
                                if kk: break
                                time.sleep(0.5)
                            if kk:
                                type_comment(random.choice(COMMENTS), vm)
                                actions.append('comment')
                            else:
                                log({'ev': 'comment_skip', 'err': 'no keyboard'})
                        except Exception as ex:
                            log({'ev': 'comment_err', 'err': str(ex)[:120]})
                # close comments: X button ('Close comment section'/"Close") or swipe down
                closed = False
                for e in tree():
                    lbl = str(e.get('label') or '')
                    if 'Close' in lbl and ('comment' in lbl.lower() or lbl == 'Close'):
                        fk.tap(*center(e), hold=0.06); closed = True; break
                if not closed:
                    fk.swipe(196, 300, 196, 760, duration=0.35, ease='in'); time.sleep(0.8)
                time.sleep(random.uniform(0.8, 1.6))
                actions.append('comments')
        # maybe double tap to like (small chance) - handled by tap on center? skip
        # next video
        if time.time() < t_end:
            human_scroll_next()
            time.sleep(random.uniform(1.0, 2.2))
    # peek at own profile briefly
    if random.random() < 0.6 and time.time() < t_end + 30:
        prof = el_by('Profile')
        if prof:
            fk.tap(*center(prof), hold=0.06); time.sleep(random.uniform(2.0, 3.5))
            handle_dialogs(None)
            time.sleep(0.8)
            if random.random() < 0.5:
                fk.swipe(196, 600, 196, 420, duration=random.uniform(0.3, 0.5), ease='inout'); time.sleep(1.0)
            home = el_by('Home')
            if home: fk.tap(*center(home), hold=0.06); time.sleep(random.uniform(1.5, 2.5))
            actions.append('profile')
    log({'ev': 'end', 'vm': vm, 'videos': n_videos, 'actions': actions})

if __name__ == '__main__':
    session(sys.argv[1], float(sys.argv[2]) if len(sys.argv) > 2 else 6.0)
