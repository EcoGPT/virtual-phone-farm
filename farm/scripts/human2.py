#!/usr/bin/env python3
"""human2.py — human.py with a more human touch model (touch only, no hardware keyboard).

Drop-in copy of human.py: same public names (touch, tap, typing_gap, type_text,
type_text2, type_123, live_keys_ocr, swipe, KEYS, K123, ROW1..3, SCREEN_W/H),
same CLI (`tap|type|swipe|keys`), same stdlib-only imports (os, sys, json, time,
random, math) plus scripts/ui.py, which human.py already uses.

What is added on top of human.py:
  - swipe(): ease-in-out velocity curve with per-sample timing jitter, slight
    curvature and a decaying curl, micro-movement jitter, and a held "up"
    that lifts where the finger really was, not at the ideal end point.
  - tap()/touch(): lognormal press duration (~55-130 ms), lognormal hold for
    tap(), optional micro-movement between down and up (a thumb never lands
    and leaves at one exact sub-pixel), and a small roll on release.
  - double_tap(): two taps 70-170 ms apart with a slight shared target drift.
  - press_and_hold(): long press with lognormal hold, slow pressure drift, and
    pointer wobble that fades in after the finger settles.
  - fling() / scroll(): momentum swipe with decelerating distance samples
    (exponential decay), to get iOS scroll inertia instead of a linear drag.
  - drag(): curved multi-point drag built from the same velocity model.
`random.seed()` behaviour is unchanged; nothing is seeded on import.

Public API kept:
  touch(phase, x, y) -> raw input.touch RPC (unchanged signature)
  tap(x, y, hold=None, jitter=2.2) -> (x, y)
  typing_gap(), type_text(), type_text2(), type_123(), live_keys_ocr()
  swipe(x1, y1, x2, y2, duration=None, steps=None, curve=None, hold_start=None, hold_end=None) -> (x, y)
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


# ---------------------------------------------------------------- randomness helpers

def _lognormal(median, sigma, low=None, high=None):
    """Lognormal sample with the given median and log-sigma, clamped to [low, high]."""
    v = median * math.exp(sigma * random.gauss(0.0, 1.0))
    if low is not None and v < low: v = low
    if high is not None and v > high: v = high
    return v


def _clamp(v, lo, hi):
    return lo if v < lo else hi if v > hi else v


def _press_duration():
    """Finger contact time for an ordinary tap: lognormal median ~85 ms, usually 55-130 ms."""
    return _lognormal(0.085, 0.22, 0.050, 0.160)


def _micro_path(x, y, ms, amp=0.35):
    """A tiny, smooth sub-pixel-visible wobble path during a press, returning points.
    amp is in points (a fingertip's pressure drift is well under a point)."""
    n = max(2, int(ms * 60 / 1000.0))        # ~60 Hz samples
    n = min(n, 12)
    phase = random.uniform(0, 2 * math.pi)
    freq = random.uniform(4.0, 9.0)
    out = []
    for i in range(1, n + 1):
        t = i / n
        # wobble grows slightly as the press settles, then decays towards the end
        env = math.sin(math.pi * t) ** 0.7
        dx = amp * env * math.sin(2 * math.pi * freq * t + phase)
        dy = amp * env * math.cos(2 * math.pi * freq * t * 0.8 + phase * 1.3)
        out.append((x + dx, y + dy))
    return out


# ---------------------------------------------------------------- raw touch / tap

def touch(phase, x, y):
    """One raw finger event at screen points."""
    return _rpc('input.touch', {'phase': phase, 'x': x, 'y': y, 'normalized': False})


def tap(x, y, hold=None, jitter=2.2, micro=True):
    """Human tap: jittered point, lognormal press duration, optional micro-movement, release."""
    # A thumb lands slightly off-centre and the finger tilts; 2-3 points is common.
    x += random.uniform(-jitter, jitter)
    y += random.uniform(-jitter, jitter)
    hold = _press_duration() if hold is None else hold
    t0 = time.time()
    touch('down', x, y)
    if micro and hold > 0.030:
        # Move a fraction of a point while the finger is down; keep the same
        # down/up x/y for callers that expect a steady contact point.
        path = _micro_path(x, y, hold, amp=random.uniform(0.15, 0.55))
        n = len(path)
        for i, (px, py) in enumerate(path, 1):
            target = t0 + hold * i / n
            dt = target - time.time()
            if dt > 0:
                time.sleep(dt)
            touch('move', px, py)
        # release a hair off the last move point, never more than a point away
        x += random.uniform(-0.12, 0.12)
        y += random.uniform(-0.12, 0.12)
    else:
        dt = (t0 + hold) - time.time()
        if dt > 0:
            time.sleep(dt)
    touch('up', x, y)
    return (x, y)


def double_tap(x, y, interval=None, jitter=2.2):
    """Two human taps at nearly the same point: 70-170 ms apart, 2-6% of double taps
    drift a point or two between the two contacts (a thumb doesn't hit the same sub-pixel)."""
    interval = _lognormal(0.115, 0.25, 0.065, 0.190) if interval is None else interval
    t_start = time.time()
    tap(x, y, jitter=jitter)
    gap = (t_start + interval) - time.time()
    if gap > 0:
        time.sleep(gap)
    # slight drift on the second contact, mostly toward the same key centre
    drift = random.uniform(0.0, 0.9) if random.random() < 0.7 else random.uniform(0.9, 1.8)
    ang = random.uniform(0, 2 * math.pi)
    tap(x + drift * math.cos(ang), y + drift * math.sin(ang), jitter=jitter * 0.8)


def press_and_hold(x, y, seconds=None, jitter=2.2, wobble=True):
    """Long press: lognormal hold centred on `seconds` (default 0.55-1.2 s), with a
    settling wobble and a small slide before lifting (what iOS long-press expects)."""
    x += random.uniform(-jitter, jitter)
    y += random.uniform(-jitter, jitter)
    if seconds is None:
        seconds = random.choice([_lognormal(0.62, 0.20, 0.42, 0.95),
                                 _lognormal(0.95, 0.18, 0.65, 1.45)])
    t0 = time.time()
    touch('down', x, y)
    if wobble:
        # ~10 Hz samples: slow pressure drift then a settling tremor
        n = max(3, int(seconds * 10))
        for i in range(1, n + 1):
            target = t0 + seconds * i / n
            dt = target - time.time()
            if dt > 0:
                time.sleep(dt)
            t = i / n
            amp = 0.25 * (1.0 - math.exp(-4.0 * t)) + 0.08
            phase = i * 1.7
            touch('move', x + amp * math.sin(phase), y + amp * math.cos(phase * 0.9))
        # a tiny drift slide before lifting (finger unrolls off the glass)
        x += random.uniform(-0.4, 0.4); y += random.uniform(-0.4, 0.4)
        touch('move', x, y)
    dt = (t0 + seconds) - time.time()
    if dt > 0:
        time.sleep(dt)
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

def _ease_u(u, curve_type):
    """Velocity eased progress: 1 = ease-in-out, 2 = ease-out (fast start), 3 = ease-in."""
    if curve_type == 2:
        return 1 - (1 - u) ** 3
    if curve_type == 3:
        return u ** 3
    # smoothstep blended with a fraction of a sine for a softer start/stop
    return 0.5 * (u * u * (3 - 2 * u)) + 0.5 * (0.5 - 0.5 * math.cos(math.pi * u))


def swipe(x1, y1, x2, y2, duration=None, steps=None, curve=None, hold_start=None, hold_end=None):
    """Human flick: slight arc, ease-in-out velocity, finger jitter, optional hold at start/end.

    Same signature and return value as human.py. Improvements:
      - velocity curve: smoothstep blended with a sine ease, boostable per gesture
      - per-sample timing jitter (finger speed is never uniform: +-6-12% on each step)
      - gentle curvature that starts straight and curves in (sin^1.3 instead of sin)
      - perpendicular and tangential sub-point jitter that scales with speed
      - the "up" lands where the finger actually was, not on the ideal end point
    """
    duration = duration or random.uniform(0.22, 0.42)
    steps = steps or random.randint(14, 26)
    steps = max(4, int(steps))
    curve = random.uniform(-14, 14) if curve is None else curve
    hold_start = random.uniform(0.02, 0.07) if hold_start is None else hold_start
    hold_end = random.uniform(0.02, 0.06) if hold_end is None else hold_end
    dx, dy = x2 - x1, y2 - y1
    L = math.hypot(dx, dy) or 1.0
    nx, ny = -dy / L, dx / L    # normal

    # Per-swipe velocity profile: 60% ease-in-out, 25% fast start, 15% slow start.
    r = random.random()
    profile = 1 if r < 0.60 else (2 if r < 0.85 else 3)
    # Build non-uniform sample times: jitter each step's fraction of the duration
    # and renormalise so the total is still `duration`.
    weights = []
    for i in range(steps):
        # mid-swipe steps are slightly more regular; the first and last few wobble more
        u = (i + 0.5) / steps
        j = 0.07 + 0.10 * math.sin(math.pi * u)          # 7-17% timing jitter
        weights.append(1.0 + random.uniform(-j, j))
    total = sum(weights)

    # Curvature: begin almost straight, bow most around 55-65% of the gesture.
    curve_power = random.uniform(1.15, 1.45)
    # Accumulate the real finger position so the tail follows a plausible path.
    touch('down', x1, y1)
    if hold_start:
        time.sleep(hold_start)
    t0 = time.time()
    acc = 0.0
    px, py = x1, y1
    for i in range(steps + 1):
        if i > 0:
            acc += weights[i - 1] / total
        u = min(1.0, acc)
        e = _ease_u(u, profile)
        arc = (math.sin(math.pi * u) ** curve_power) * curve
        # Real position: driven by the eased progress along the ideal curve...
        ix = x1 + dx * e + nx * arc
        iy = y1 + dy * e + ny * arc
        # ...with a small hand tremor that is strongest mid-swipe
        speed = math.sin(math.pi * u)
        amp = 0.35 + 0.75 * speed
        px = ix + random.uniform(-amp, amp)
        py = iy + random.uniform(-amp, amp)
        if i > 0:
            target_t = t0 + hold_start + duration * u
            dt = target_t - time.time()
            if dt > 0:
                time.sleep(dt)
            touch('move', px, py)
    if hold_end:
        time.sleep(hold_end)
    # Lift where the finger ended up, with a sub-point drift on release.
    up_x = px + random.uniform(-0.6, 0.6)
    up_y = py + random.uniform(-0.6, 0.6)
    touch('up', up_x, up_y)
    # Return the intended end point, as human.py does (callers assert destination).
    return (x2, y2)


def drag(points, duration=None, step_ms=None, jitter=0.5):
    """Drag through [(x, y), ...] waypoints with eased velocity and per-segment timing jitter."""
    if len(points) < 2:
        raise ValueError('drag needs at least 2 points')
    segs = len(points) - 1
    duration = duration or random.uniform(0.35, 0.75) * segs
    per_seg = duration / segs
    px, py = points[0]
    touch('down', px, py)
    time.sleep(random.uniform(0.02, 0.08))
    for si in range(segs):
        ax, ay = points[si]
        bx, by = points[si + 1]
        dist = math.hypot(bx - ax, by - ay)
        n = max(3, int(dist / 6.0))
        t0 = time.time()
        for i in range(1, n + 1):
            u = i / n
            e = _ease_u(u, 1)
            px = ax + (bx - ax) * e + random.uniform(-jitter, jitter)
            py = ay + (by - ay) * e + random.uniform(-jitter, jitter)
            target = t0 + per_seg * (u + random.uniform(-0.05, 0.05))
            dt = target - time.time()
            if dt > 0:
                time.sleep(dt)
            if i == n and si == segs - 1:
                break
            touch('move', px, py)
    time.sleep(random.uniform(0.02, 0.06))
    touch('up', px, py)
    return (px, py)


def fling(x1, y1, x2, y2, velocity=None, duration=None, friction=None, tail=0.18):
    """Momentum swipe: the finger covers most of the distance early, then the
    displacement per frame decays exponentially (a flick the scroll view follows
    with inertia). Ends with a short, nearly still tail before lifting, as a
    thumb does when it lets go while the content is still moving."""
    dx, dy = x2 - x1, y2 - y1
    duration = duration or random.uniform(0.10, 0.20)
    friction = random.uniform(3.8, 6.5) if friction is None else friction   # decay rate per second
    # Sample at 60-120 Hz; the time step is jittered so frame times are not perfectly regular
    n = max(6, int(duration * 90))
    L = math.hypot(dx, dy) or 1.0
    nx, ny = -dy / L, dx / L
    c_amp = random.uniform(-3, 3)
    touch('down', x1, y1)
    time.sleep(random.uniform(0.015, 0.05))
    t0 = time.time()
    for i in range(1, n + 1):
        u = i / n
        # Ease-out: fast start, slowing towards the end (integral of exp(-k t)).
        e = (1 - math.exp(-friction * u)) / (1 - math.exp(-friction))
        # slight curvature like a flick that isn't perfectly straight
        c = c_amp * math.sin(math.pi * u)
        px = x1 + dx * e + nx * c + random.uniform(-0.4, 0.4)
        py = y1 + dy * e + ny * c + random.uniform(-0.4, 0.4)
        target = t0 + duration * (u + random.uniform(-0.04, 0.04))
        dt = target - time.time()
        if dt > 0:
            time.sleep(dt)
        touch('move', px, py)
    if tail:
        time.sleep(tail * random.uniform(0.7, 1.3))
        touch('move', x2 + random.uniform(-0.5, 0.5), y2 + random.uniform(-0.5, 0.5))
    touch('up', x2, y2)
    return (x2, y2)


def scroll(x, y1, y2, steps=None, inertia=True, **kw):
    """Convenience feed scroll at x: a fling followed (optionally) by inertial
    content motion. Returns the finger end point."""
    if inertia:
        return fling(x, y1, x, y2, **kw)
    return swipe(x, y1, x, y2, **kw)


if __name__ == '__main__':
    if len(sys.argv) < 2 or sys.argv[1] in ('-h', '--help', 'help'):
        print(__doc__)
        sys.exit(0)
    cmd = sys.argv[1]
    if cmd == 'tap':
        print(tap(float(sys.argv[2]), float(sys.argv[3])))
    elif cmd == 'type':
        type_text(sys.argv[2], correct_rate=float(sys.argv[3]) if len(sys.argv) > 3 else 0.0)
    elif cmd == 'swipe':
        print(swipe(float(sys.argv[2]), float(sys.argv[3]), float(sys.argv[4]), float(sys.argv[5])))
    elif cmd == 'keys':
        print(json.dumps(live_keys_ocr()))
    elif cmd == 'double_tap':
        print(double_tap(float(sys.argv[2]), float(sys.argv[3])))
    elif cmd == 'hold':
        print(press_and_hold(float(sys.argv[2]), float(sys.argv[3])))
    elif cmd == 'fling':
        print(fling(float(sys.argv[2]), float(sys.argv[3]), float(sys.argv[4]), float(sys.argv[5])))
    elif cmd == 'selftest':
        # Offline self-test: no RPCs. Verifies the distributions and geometry helpers.
        import statistics
        holds = [_press_duration() for _ in range(2000)]
        assert 0.050 <= min(holds) and max(holds) <= 0.160, (min(holds), max(holds))
        med = statistics.median(holds)
        assert 0.070 <= med <= 0.100, med
        for _ in range(200):
            p = _micro_path(100.0, 200.0, 0.09, amp=0.4)
            assert len(p) >= 2 and all(abs(px - 100.0) < 0.45 and abs(py - 200.0) < 0.45 for px, py in p)
        assert _ease_u(0.0, 1) == 0.0 and abs(_ease_u(1.0, 1) - 1.0) < 1e-9
        assert _ease_u(0.5, 1) > 0.45 and _ease_u(0.5, 1) < 0.55
        assert abs(_ease_u(1.0, 2) - 1.0) < 1e-9 and abs(_ease_u(1.0, 3) - 1.0) < 1e-9
        print('human2 selftest OK  median hold=%.3fs' % med)
    else:
        raise SystemExit(f'unknown command {cmd!r}')
