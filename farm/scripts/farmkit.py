#!/usr/bin/env python3
"""farmkit.py — humanized touch control for virtual iPhones (touch-only, no hardware keyboard).

Everything a person does with a thumb:
  * keyboard built by MEASURING the on-screen keys from the accessibility tree (ui.tree),
    falling back to OCR; it caches per keyboard-page (letters / numbers / symbols) and
    invalidates when the measured layout changes (e.g. keyboard page switched).
  * taps: gaussian jitter around key centre, realistic press duration (touch down .. up),
    occasional micro-movement (finger resting), double-tap, press-and-hold.
  * typing: inter-key latencies drawn from a log-normal-ish thumb distribution with
    word-boundary pauses, occasional backspace corrections, and slow start for a new field.
  * swipes: cubic-bezier velocity profile with arc deviation, down/up holds, inertia
    for scrolls, random step count and inter-event timing.
All input is dispatched through vphoned `input.touch` (digitizer), never hardware keyboard.

Usage as a module:
  import farmkit as fk
  fk.tap(196, 495)                   # human tap at point
  fk.type("hello world")             # touch-type on the visible soft keyboard (tap field first)
  fk.swipe(196, 600, 196, 250)       # human flick
  fk.ocr(); fk.tree(); fk.text_on_screen()

CLI: farmkit.py [--phone NAME] ocr | tree | tap x y | type TEXT | swipe x1 y1 x2 y2 | keys
"""
import os, sys, json, time, random, math, socket, re

ROOT = '/Users/eco/repos/.worktrees/ecogpt-mono/e3-357bb93e-131b76d386e834c4'
os.chdir(ROOT)   # unix socket paths are short relative to cwd
PHONE = os.environ.get('VPHONE_NAME', 'phone-a')
SOCK = 'tmp/vphone/root/machines/%s/vphone.sock' % PHONE


def set_phone(name):
    global PHONE, SOCK
    PHONE = name
    os.environ['VPHONE_NAME'] = name
    SOCK = 'tmp/vphone/root/machines/%s/vphone.sock' % PHONE


def send(obj, timeout=60):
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
    return json.loads(buf.decode('utf-8', 'replace'))


def rpc(method, params=None, timeout=60):
    r = send({'t': 'rpc', 'method': method, 'params': params or {}}, timeout)
    return r


# ---------------------------------------------------------------- observation

def ocr(timeout=60):
    r = rpc('ui.ocr', {}, timeout)
    return (r.get('result') or {}).get('blocks', [])


def tree(visible_only=True, limit=250, timeout=60):
    r = rpc('ui.tree', {'visible_only': visible_only, 'limit': limit}, timeout)
    return (r.get('result') or {}).get('elements', [])


def screen_text(timeout=60):
    return [b.get('text') for b in ocr(timeout)]


def find_text(text, timeout=60):
    """OCR blocks whose text contains `text` (case-insensitive) -> list of (x, y, text)."""
    out = []
    for b in ocr(timeout):
        if text.lower() in (b.get('text') or '').lower():
            out.append((b['x'], b['y'], b['text']))
    return out


def wait_for(text, seconds=20, timeout=60):
    t0 = time.time()
    while time.time() - t0 < seconds:
        hits = find_text(text, timeout)
        if hits:
            return hits
        time.sleep(random.uniform(0.8, 1.4))
    return []


# ---------------------------------------------------------------- keyboard (measured)

_KB_CACHE = {'sig': None, 'keys': {}}


def _normalise_label(lab):
    """Keyboard keys report labels like 'a', 'A' (shift), 'delete', 'space', '123', 'ABC', 'more', 'return', 'shift'."""
    s = (lab or '').strip()
    if not s:
        return None
    low = s.lower()
    if low in ('delete', 'backspace'):
        return 'delete'
    if low in ('space',):
        return 'space'
    if low in ('return', 'next', 'go', 'search', 'done', 'send', 'join', 'done'):
        return 'return'
    if low in ('123', 'more', 'numbers', 'num', 'numbersandpunctuation'):
        return '123'
    if low in ('abc', 'letters'):
        return 'abc'
    if low in ('symbols',):
        return 'symbols'
    if low in ('shift', 'caps', 'uppercase'):
        return 'shift'
    if low in ('ampersand',):
        return '&'
    if low in ('space', ' '):
        return 'space'
    if len(s) == 1:
        return s
    return None


def keyboard_keys(use_ocr_fallback=True):
    """Measure the visible on-screen keyboard from the accessibility tree.
    Returns {glyph: (cx, cy)} in points. Cached until the layout signature changes."""
    els = tree(True, 400)
    keys = {}
    sig_parts = []
    for e in els:
        fr = e.get('frame') or {}
        if fr.get('y', 0) < 520:       # keyboard area (screen height 852)
            continue
        k = _normalise_label(e.get('label') or e.get('value') or e.get('title'))
        if not k:
            continue
        cx = fr.get('x', 0) + fr.get('width', 0) / 2.0
        cy = fr.get('y', 0) + fr.get('height', 0) / 2.0
        if k not in keys:
            keys[k] = (cx, cy)
            sig_parts.append((k, round(cx), round(cy)))
    sig = tuple(sorted(sig_parts))
    if keys:
        _KB_CACHE['sig'] = sig
        _KB_CACHE['keys'] = keys
        return keys
    # fallback: OCR the glyphs
    if use_ocr_fallback:
        for b in ocr():
            if b['y'] < 520:
                continue
            k = _normalise_label(b.get('text'))
            if k and k not in keys:
                keys[k] = (b['x'], b['y'])
        if keys:
            _KB_CACHE['sig'] = None
            _KB_CACHE['keys'] = keys
    return keys


def keyboard_page(keys=None):
    k = keys or keyboard_keys()
    has_digits = any(d in k for d in '0123456789')
    has_letters = 'abc' in k or 'letters' in k
    if 'symbols' in k and has_digits and has_letters:
        return 'numbers'          # numbers page has a 'symbols' key (iOS 26 label)
    if 'symbols' in k and not has_digits:
        return 'symbols'
    if '123' in k and not has_letters and any(ch.isalpha() and len(ch) == 1 for ch in k):
        return 'letters'
    if has_letters and has_digits:
        return 'numbers'
    if has_letters and not has_digits:
        return 'symbols'
    if has_digits and not has_letters and '123' not in k:
        return 'pin'
    if '123' in k:
        return 'letters'
    return 'unknown'


# ---------------------------------------------------------------- human touch primitives

def _gauss(sigma):
    return random.gauss(0, sigma)


def touch_down(x, y):
    return rpc('input.touch', {'phase': 'down', 'x': x, 'y': y, 'normalized': False}, 30)


def touch_move(x, y):
    return rpc('input.touch', {'phase': 'move', 'x': x, 'y': y, 'normalized': False}, 30)


def touch_up(x, y):
    return rpc('input.touch', {'phase': 'up', 'x': x, 'y': y, 'normalized': False}, 30)


def tap(x, y, hold=None, jitter=1.6, micro=True):
    """Human tap: gaussian jitter, press-hold (thumb contact ~45-130ms), occasional micro-drag."""
    px = x + _gauss(jitter)
    py = y + _gauss(jitter)
    if hold is None:
        hold = random.lognormvariate(math.log(0.075), 0.35)
        hold = min(max(hold, 0.035), 0.19)
    touch_down(px, py)
    if micro and random.random() < 0.25:
        # tiny finger settle movement while pressed
        time.sleep(hold * 0.45)
        touch_move(px + _gauss(0.35), py + _gauss(0.35))
        time.sleep(hold * 0.55)
    else:
        time.sleep(hold)
    touch_up(px, py)
    return px, py


def double_tap(x, y, gap=None):
    tap(x, y)
    time.sleep(gap if gap is not None else random.uniform(0.09, 0.17))
    tap(x, y)


def press_hold(x, y, seconds=None):
    seconds = seconds if seconds is not None else random.uniform(0.45, 0.8)
    px, py = x + _gauss(1.2), y + _gauss(1.2)
    touch_down(px, py)
    time.sleep(seconds)
    touch_up(px, py)


def swipe(x1, y1, x2, y2, duration=None, steps=None, curve=None, hold_start=None, hold_end=None, ease='inout'):
    """Human flick / drag: arc, eased velocity, optional hold at start & end."""
    if duration is None:
        dur = random.lognormvariate(math.log(0.30), 0.35)
        duration = min(max(dur, 0.16), 0.75)
    if steps is None:
        steps = random.randint(16, 30)
    if curve is None:
        curve = random.gauss(0, 6.0)
    if hold_start is None:
        hold_start = random.uniform(0.015, 0.07)
    if hold_end is None:
        hold_end = random.uniform(0.015, 0.06)
    dx, dy = x2 - x1, y2 - y1
    L = math.hypot(dx, dy) or 1.0
    nx, ny = -dy / L, dx / L
    touch_down(x1, y1)
    if hold_start:
        time.sleep(hold_start)
    t0 = time.time()
    for i in range(1, steps + 1):
        u = i / steps
        if ease == 'inout':
            e = u * u * (3 - 2 * u)
        elif ease == 'out':
            e = 1 - (1 - u) ** 2.2
        else:
            e = u
        arc = math.sin(math.pi * u) * curve
        px = x1 + dx * e + nx * arc + _gauss(0.45)
        py = y1 + dy * e + ny * arc + _gauss(0.45)
        dt = (t0 + duration * u) - time.time()
        if dt > 0:
            time.sleep(dt)
        touch_move(px, py)
    if hold_end:
        time.sleep(hold_end)
    # release exactly at the end point with slight movement
    touch_up(x2 + _gauss(0.3), y2 + _gauss(0.3))
    return (x2, y2)


def scroll_up(amount=380, x=None, y1=None):
    """Flick content upward (scroll down the page): finger moves from lower to upper."""
    x = x if x is not None else random.uniform(180, 215)
    y1 = y1 if y1 is not None else random.uniform(560, 640)
    swipe(x, y1, x + random.uniform(-12, 12), y1 - amount, duration=random.uniform(0.18, 0.34), ease='out')


def scroll_down(amount=380, x=None, y1=None):
    x = x if x is not None else random.uniform(180, 215)
    y1 = y1 if y1 is not None else random.uniform(240, 320)
    swipe(x, y1, x + random.uniform(-12, 12), y1 + amount, duration=random.uniform(0.18, 0.34), ease='out')


# ---------------------------------------------------------------- human typing

def _gap(after_char=None, before_char=None, last_gap=0.15):
    """Inter-key delay (~thumb): log-normal 90-220ms with autocorrelation, word pauses, punctuation slower."""
    if before_char == ' ':
        base = random.lognormvariate(math.log(0.17), 0.40)     # reaching for space
    elif after_char == ' ':
        base = random.lognormvariate(math.log(0.21), 0.42)     # start of word
    elif before_char and before_char in '@._-':
        base = random.lognormvariate(math.log(0.20), 0.40)
    else:
        base = random.lognormvariate(math.log(0.135), 0.38)
    # autocorrelation: fast stretches stay fast
    base = 0.75 * base + 0.25 * last_gap
    if random.random() < 0.035:                                # hesitation / glance
        base += random.uniform(0.35, 0.85)
    if random.random() < 0.06:                                 # quick double-tap
        base *= 0.65
    return min(max(base, 0.06), 1.3)



def _resolve_key(keys, ch):
    """Case-insensitive lookup: prefer exact, then lower, then upper."""
    if ch in keys: return keys[ch]
    if ch.lower() in keys: return keys[ch.lower()]
    if ch.upper() in keys: return keys[ch.upper()]
    return None

def press_key(k, jitter=1.5):
    keys = keyboard_keys()
    pt = _resolve_key(keys, k)
    if pt is None:
        raise KeyError('key %r not on current keyboard (have: %s)' % (k, ''.join(sorted(x for x in keys if len(x) == 1))))
    x, y = pt
    tap(x, y, jitter=jitter)


def _switch_page(target):
    """Switch soft-keyboard page: target in {'letters','numbers','symbols'}."""
    for _ in range(3):
        keys = keyboard_keys()
        page = keyboard_page(keys)
        if page == target:
            return keys
        # keys to reach target
        if target == 'letters':
            cand = ['abc', 'letters', 'ABC']
        elif target == 'numbers':
            cand = ['123', 'more', 'numbers'] if page == 'letters' else ['abc', 'letters', 'ABC']
        else:
            cand = ['symbols', '#+=', 'more', '123']
        picked = None
        for c in cand:
            if c in keys:
                picked = keys[c]; break
        if picked is None and target == 'symbols':
            # '#+=' is a glyph the AX tree doesn't label: fall back to OCR
            for b in ocr():
                if b['y'] > 520 and ('#+=' in (b.get('text') or '') or '#+' in (b.get('text') or '')):
                    picked = (b['x'], b['y']); break
        if picked is None:
            # symbols page reached via 123 then #+=
            if target == 'symbols' and '123' in keys:
                tap(*keys['123']); time.sleep(random.uniform(0.18, 0.34)); continue
            raise RuntimeError('cannot switch keyboard page to %s from %s (keys=%s)' % (target, page, sorted(keys)))
        tap(*picked)
        time.sleep(random.uniform(0.18, 0.36))
    return keyboard_keys()


def type_text(text, correct_rate=0.015, initial_delay=True):
    """Touch-type `text` on the visible soft keyboard with human timing.
    Handles lowercase/uppercase letters, digits, space, @ . _ - + etc."""
    if initial_delay:
        time.sleep(random.uniform(0.25, 0.7))    # focus + thumb travel to keyboard
    last = 0.14
    prev = None
    for ch in text:
        if ch == ' ':
            _switch_page('letters')
            press_key('space')
            nxt = _gap(prev, ch, last); last = nxt; prev = ch
            time.sleep(nxt)
            continue
        need_page = None
        cur_keys = keyboard_keys()
        if ch.isalpha():
            need_page = 'letters'
        elif ch.isdigit():
            need_page = 'numbers'
        elif ch in cur_keys and not ch.isalpha():
            need_page = None          # already visible on the current page (e.g. '@' or '.' on numbers)
        elif ch == '@':
            need_page = 'numbers'
        elif ch in '.-+':
            need_page = 'numbers'
        elif ch == '_':
            need_page = 'symbols'
        else:
            need_page = 'numbers'
        keys = _switch_page(need_page) if need_page else cur_keys
        key = ch
        if ch.isalpha():
            if ch.isupper():
                # tap shift then letter (letters page: shift key exists)
                if 'shift' in keys:
                    tap(*keys['shift']); time.sleep(random.uniform(0.12, 0.25))
                    keys = keyboard_keys()
                key = ch.lower()
            else:
                key = ch
            # fat-finger correction: hit a neighbouring key then delete
            if correct_rate and random.random() < correct_rate:
                nk = random.choice('abcdefghijklmnopqrstuvwxyz')
                if nk != key and nk in keys:
                    tap(*keys[nk]); time.sleep(random.uniform(0.14, 0.30))
                    if 'delete' in keys:
                        tap(*keys['delete']); time.sleep(random.uniform(0.12, 0.24))
        else:
            # symbols/digits may live on numbers page; '.' and '-' exist on both letters and numbers pages
            if key not in keys:
                if key in ('-', '.'):
                    keys = _switch_page('numbers')
                else:
                    keys = _switch_page('symbols')
            if key not in keys:
                raise KeyError('key %r not found on %s page (have %s)' % (key, keyboard_page(keys), ''.join(sorted(keys))))
        keys = keyboard_keys()
        pt = _resolve_key(keys, key)
        if pt is None:
            keys = keyboard_keys(); pt = _resolve_key(keys, key)
        if pt is None:
            raise KeyError('key %r missing after page switch (%s: %s)' % (key, keyboard_page(keys), ''.join(sorted(keys))))
        tap(*pt)
        nxt = _gap(prev, ch, last)
        last = nxt
        prev = ch
        time.sleep(nxt)
    _switch_page('letters')


def backspace(n=1):
    keys = keyboard_keys()
    if 'delete' not in keys:
        keys = _switch_page('letters')
    x, y = keys['delete']
    for _ in range(n):
        tap(x, y)
        time.sleep(random.uniform(0.10, 0.22))


def type_code(code, length=6):
    """Type a 6-digit verification code on the numeric keypad (or 123 page)."""
    time.sleep(random.uniform(0.25, 0.6))
    keys = keyboard_keys()
    for ch in code:
        keys = keyboard_keys()
        if ch not in keys:
            keys = _switch_page('numbers')
        if ch not in keys:
            raise KeyError('digit %r not on keyboard' % ch)
        tap(*keys[ch])
        time.sleep(_gap(None, ch, 0.12))


# ---------------------------------------------------------------- common gestures

def swipe_back():
    """Edge swipe from left edge to go back (iOS)."""
    swipe(2.0, random.uniform(380, 470), random.uniform(200, 290), random.uniform(390, 460), duration=random.uniform(0.22, 0.34), ease='out')


def pull_refresh(y1=None):
    y1 = y1 if y1 is not None else random.uniform(170, 230)
    swipe(random.uniform(180, 220), y1, random.uniform(180, 220), y1 + random.uniform(260, 340), duration=random.uniform(0.3, 0.5))


def unlock():
    r = rpc('screen.unlock', {})
    return r


def ensure_keyboard_visible():
    """Make sure the on-screen keyboard is shown the way a touch-only iPhone would:
    GSEventHardwareKeyboardAttached must be 0 (hidden flag). Post toggle if state's bit0 is 1."""
    r = rpc('notify.state', {'name': 'GSEventHardwareKeyboardAttached'})
    st = ((r.get('result') or {}).get('state') or 0)
    if st & 1:
        rpc('notify.post', {'name': 'GSEventHardwareKeyboardAttached', 'state': str(st ^ 1)})
        time.sleep(0.5)
    return st


if __name__ == '__main__':
    a = sys.argv[1:]
    if '--phone' in a:
        i = a.index('--phone'); set_phone(a[i + 1]); a = a[:i] + a[i + 2:]
    cmd = a[0] if a else 'help'
    if cmd == 'ocr':
        for b in ocr(): print(round(b['x']), round(b['y']), repr(b['text'][:70]))
    elif cmd == 'tree':
        for e in tree(True, 400):
            fr = e.get('frame') or {}
            print(e.get('type'), repr((e.get('label') or e.get('value') or e.get('title') or '')[:50]), round(fr.get('x', 0)), round(fr.get('y', 0)), round(fr.get('width', 0)), round(fr.get('height', 0)))
    elif cmd == 'keys':
        k = keyboard_keys(); print(keyboard_page(k), json.dumps({kk: (round(v[0]), round(v[1])) for kk, v in sorted(k.items())}))
    elif cmd == 'tap':
        print(tap(float(a[1]), float(a[2])))
    elif cmd == 'type':
        type_text(a[1])
    elif cmd == 'swipe':
        print(swipe(float(a[1]), float(a[2]), float(a[3]), float(a[4])))
    elif cmd == 'shot':
        import base64
        r = rpc('screen.screenshot', {}, timeout=90)
        res = r.get('result') or {}
        open(a[1], 'wb').write(base64.b64decode(res['data']))
        print(a[1], res.get('bytes'))
    elif cmd == 'screenshot':
        import base64
        r = rpc('screen.screenshot', {}, timeout=90)
        res = r.get('result') or {}
        open(a[1], 'wb').write(base64.b64decode(res['data']))
        print(a[1], res.get('bytes'))
