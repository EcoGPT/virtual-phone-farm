#!/usr/bin/env python3
"""human.py — human-like touch input for the guest (touch only, no hardware keyboard).

The iOS on-screen software keyboard is used for typing (taps on key glyphs), with
jitter, reaction-time gaps, press-and-hold durations and occasional corrections, the
way a person uses a phone with a thumb.

Built from the TikTok email/username keyboard layout (393x852 pt screen):
rows (points): q..p y=588; a..l y=644; shift z..m backspace y=700; 123 space @ . return y=755
"""
import os, sys, json, time, random, math
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ui

SCREEN_W, SCREEN_H = 393.0, 852.0

# Keyboard key centres in points (measured from screenshot 1179x2556 / 3)
ROW1 = {'q': 24, 'w': 63, 'e': 100, 'r': 139, 't': 176, 'y': 216, 'u': 254, 'i': 291, 'o': 331, 'p': 368}
ROW2 = {'a': 40, 's': 80, 'd': 118, 'f': 155, 'g': 193, 'h': 230, 'j': 268, 'k': 307, 'l': 346}
ROW3 = {'z': 83, 'x': 121, 'c': 158, 'v': 195, 'b': 232, 'n': 270, 'm': 311}
KEYS = {}
for k, x in ROW1.items(): KEYS[k] = (x, 588.0)
for k, x in ROW2.items(): KEYS[k] = (x, 644.0)
for k, x in ROW3.items(): KEYS[k] = (x, 700.0)
KEYS.update({
    'shift': (28.0, 700.0), 'backspace': (368.0, 700.0),
    '123': (46.0, 755.0), 'space': (148.0, 755.0), '@': (223.0, 755.0),
    '.': (267.0, 755.0), 'return': (341.0, 755.0), 'more': (46.0, 755.0),
    'emoji': (36.0, 815.0), 'dictate': (368.0, 815.0),
})


def _rpc(method, params, timeout=30):
    return ui.rpc(method, params, timeout=timeout)


def touch(phase, x, y):
    """One raw finger event at screen points."""
    return _rpc('input.touch', {'phase': phase, 'x': x, 'y': y, 'normalized': False})


def tap(x, y, hold=None, jitter=2.2):
    """Human tap: jittered point, press, small hold, release."""
    x += random.uniform(-jitter, jitter)
    y += random.uniform(-jitter, jitter)
    hold = random.uniform(0.035, 0.11) if hold is None else hold
    touch('down', x, y)
    time.sleep(hold)
    touch('up', x, y)
    return (x, y)


def typing_gap():
    """Inter-key delay for a thumb typist: mostly 90-240ms with occasional pauses."""
    r = random.random()
    if r < 0.04:
        return random.uniform(0.45, 0.9)     # hesitation / look at keyboard
    if r < 0.08:
        return random.uniform(0.30, 0.45)
    return random.uniform(0.085, 0.235)


def type_text(text, correct_rate=0.0, per_char_gap=True):
    """Type text by tapping the on-screen keyboard keys.
    correct_rate: chance to hit a neighbour key first then fix with backspace."""
    for ch in text:
        key = ch.lower()
        if key == ' ':
            key = 'space'
        elif key == '_':
            # underscore on iOS: 123 page then #+= ... handled by caller (see type_symbol_page)
            key = 'underscore'
        if key == 'underscore':
            type_123('_')
            continue
        if key == '-':
            type_123('-')
            continue
        if key == '+':
            type_123('+')
            continue
        if key not in KEYS:
            raise ValueError(f'no key for {ch!r}')
        kx, ky = KEYS[key]
        if correct_rate and key in 'abcdefghijklmnopqrstuvwxyz' and random.random() < correct_rate:
            # fat-finger: hit a nearby key then backspace
            nk = random.choice('abcdefghijklmnopqrstuvwxyz')
            if nk != key:
                nx, ny = KEYS[nk]
                tap(nx, ny)
                time.sleep(typing_gap() * 1.4)
                tap(*KEYS['backspace'])
                time.sleep(typing_gap())
        tap(kx, ky)
        if per_char_gap:
            time.sleep(typing_gap())



# 123 page layout (points), measured from screenshot kbd123.jpg
K123 = {
    '1': (24, 589), '2': (63, 589), '3': (101, 589), '4': (139, 589), '5': (177, 589), '6': (215, 589),
    '7': (253, 589), '8': (291, 589), '9': (329, 589), '0': (367, 589),
    '-': (24, 645), '/': (62, 645), ':': (101, 645), ';': (139, 645), '(': (177, 645), ')': (215, 645),
    '$': (253, 645), '&': (291, 645), '@': (329, 645), '"': (367, 645),
    '#+=': (24, 700), '.': (62, 700), ',': (101, 700), '?': (139, 700), '!': (177, 700), "'": (215, 700),
    'backspace': (368, 700), 'ABC': (46, 755), 'space': (200, 755), 'return': (341, 755),
}
K_SYM = {}  # #+= page, filled from OCR when needed


def _key_pos_123(ch):
    if ch in K123: return K123[ch]
    raise KeyError(ch)


def type_text2(text, correct_rate=0.03):
    """Type text on the iOS keyboard (letters + digits/symbols via the 123 page), touch only."""
    letters = 'abcdefghijklmnopqrstuvwxyz'
    for ch in text:
        low = ch.lower()
        if low in KEYS and low not in ('space',):
            kx, ky = KEYS[low]
            # lowercase keyboard: letter keys are lowercase glyphs
            if correct_rate and low in letters and random.random() < correct_rate:
                nk = random.choice(letters)
                if nk != low:
                    tap(*KEYS[nk]); time.sleep(typing_gap() * 1.3)
                    tap(*KEYS['backspace']); time.sleep(typing_gap())
            tap(kx, ky)
            time.sleep(typing_gap())
        elif ch == ' ':
            tap(*KEYS['space']); time.sleep(typing_gap())
        elif ch in K123 and ch not in letters:
            if ch in '@':   # @ is directly on letters page
                tap(*KEYS['@']); time.sleep(typing_gap())
            elif ch == '.':
                tap(*KEYS['.']); time.sleep(typing_gap())
            else:
                tap(*KEYS['123']); time.sleep(random.uniform(0.18, 0.32))
                tap(*K123[ch]); time.sleep(random.uniform(0.12, 0.25))
                tap(*K123['ABC']); time.sleep(random.uniform(0.15, 0.3))
        else:
            raise ValueError('unsupported char %r' % ch)


def type_123(symbol):
    """Switch to the 123 page, tap the symbol, switch back. Positions of symbol glyphs on the 123
    page are read from OCR each time (page layout differs from letters)."""
    K = live_keys_ocr()
    if '123' not in K:
        raise RuntimeError('123 key not on screen (keyboard hidden?)')
    tap(*K['123'])
    time.sleep(random.uniform(0.18, 0.32))
    K2 = live_keys_ocr()
    if symbol not in K2:
        raise RuntimeError(f'symbol {symbol!r} not found on 123 page; keys={sorted(K2)}')
    tap(*K2[symbol])
    time.sleep(random.uniform(0.15, 0.28))
    K3 = live_keys_ocr()
    abc = K3.get('abc') or K3.get('ABC')
    if abc:
        tap(*abc)
        time.sleep(random.uniform(0.15, 0.28))


def live_keys_ocr():
    """OCR the keyboard area and return {glyph: (x,y)} in points."""
    out = {}
    for b in ui.ocr():
        t = (b.get('text') or '').strip()
        if not t or b['y'] < 500:
            continue
        if len(t) == 1:
            out.setdefault(t.lower(), (b['x'], b['y']))
        elif t.lower() in ('abc', 'return', 'space', '123', 'more', 'delete', 'shift'):
            out.setdefault(t.lower(), (b['x'], b['y']))
    return out


# ---------------- swipes / drags ----------------

def swipe(x1, y1, x2, y2, duration=None, steps=None, curve=None, hold_start=None, hold_end=None):
    """Human flick: slight arc, ease-in-out velocity, finger jitter, optional hold at start/end."""
    duration = duration or random.uniform(0.22, 0.42)
    steps = steps or random.randint(14, 26)
    curve = random.uniform(-14, 14) if curve is None else curve
    hold_start = random.uniform(0.02, 0.07) if hold_start is None else hold_start
    hold_end = random.uniform(0.02, 0.06) if hold_end is None else hold_end
    mx, my = (x1 + x2) / 2, (y1 + y2) / 2
    dx, dy = x2 - x1, y2 - y1
    L = math.hypot(dx, dy) or 1.0
    nx, ny = -dy / L, dx / L    # normal
    touch('down', x1, y1)
    if hold_start:
        time.sleep(hold_start)
    t0 = time.time()
    for i in range(1, steps + 1):
        u = i / steps
        # ease-in-out (smoothstep-ish) plus a little noise
        e = u * u * (3 - 2 * u)
        arc = math.sin(math.pi * u) * curve
        px = x1 + dx * e + nx * arc + random.uniform(-0.7, 0.7)
        py = y1 + dy * e + ny * arc + random.uniform(-0.7, 0.7)
        target_t = t0 + hold_start + duration * u
        dt = target_t - time.time()
        if dt > 0:
            time.sleep(dt)
        touch('move', px, py)
    if hold_end:
        time.sleep(hold_end)
    touch('up', x2, y2)
    return (x2, y2)


if __name__ == '__main__':
    cmd = sys.argv[1]
    if cmd == 'tap':
        print(tap(float(sys.argv[2]), float(sys.argv[3])))
    elif cmd == 'type':
        type_text(sys.argv[2], correct_rate=float(sys.argv[3]) if len(sys.argv) > 3 else 0.0)
    elif cmd == 'swipe':
        print(swipe(float(sys.argv[2]), float(sys.argv[3]), float(sys.argv[4]), float(sys.argv[5])))
    elif cmd == 'keys':
        print(json.dumps(live_keys_ocr()))
