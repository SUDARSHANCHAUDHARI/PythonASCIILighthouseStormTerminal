#!/usr/bin/env python3
"""ASCII lighthouse in a storm for the terminal (truecolor, no dependencies).

Run:       python3 lighthouse.py [--weather clear|rain|fog|storm] [--time day|night|auto]
Snapshot:  python3 lighthouse.py --at 10 [same options]   (one plain-text frame)

Keys:  W weather · D day / night / auto · Space pause · R restart · Q/Esc quit
Mouse: click the scene: in a storm lightning strikes there (hit the ship to set its sails on fire);
       in other weather the keeper flashes a signal lamp at that spot.
Tip:   shrink the terminal font (Cmd -) for more detail; the scene scales to fit.

The scene logic is a line-for-line port of the SIM-START ... SIM-END block in the three.js page
(ThreeJSASCIILighthouseStorm/index.html). Keep the two in step.
"""
import argparse
import math
import os
import re
import select
import shutil
import sys
import time
from types import SimpleNamespace as NS

try:
    import termios
    import tty
except ImportError:  # non-POSIX: run without keyboard or mouse controls
    termios = tty = None

# ---------- scene logic (port of the page's SIM block) ----------
# The scene is 1 unit tall and A units wide (A = the terminal's shape); y grows upward from the bottom edge.
TAU = math.tau
WEATHERS = ["clear", "rain", "fog", "storm"]
TIMES = ["day", "night", "auto"]
# rain: drops in play, fog: 0..1, cloud: sky cover 0..1, swell: wave height in metres, wind: slant of the rain
WEATHER = {
    "clear": {"rain": 0, "fog": 0, "cloud": 0.2, "swell": 1.2, "wind": 0.15},
    "rain": {"rain": 1250, "fog": 0.15, "cloud": 0.8, "swell": 1.9, "wind": 0.32},
    "fog": {"rain": 0, "fog": 1, "cloud": 0.55, "swell": 0.8, "wind": 0.06},
    "storm": {"rain": 1800, "fog": 0.2, "cloud": 1, "swell": 3.1, "wind": 0.55},
}
DAY_CYCLE = 60                   # auto: day 0-20 s, sunset 20-30, night 30-50, sunrise 50-60
BEAM_PERIOD = 5                  # the lamp turns once every five seconds
HORIZON = 0.42
ISLAND_XF, ISLAND_Y = 0.62, 0.29  # island centre (fraction of A), waterline
ISLAND_Z = 1 - ISLAND_Y / HORIZON
LAMP_Y, ROD_Y = 0.7, 0.775
BOLT_LIFE, SIGNAL_LIFE = 0.55, 1.5
BURN_TIME, SINK_TIME, GONE_TIME = 5, 7, 4
NM_PER_UNIT = 2
DROP_TOP, SPLASH_TIME = 1.05, 0.12
WAVES = [(11.0, 0.25, 0.5, 0.0), (6.5, 0.35, -0.25, 1.7), (3.8, 0.4, 0.1, 4.1)]   # wave trains: K, amplitude, direction, phase
PT = 0.0045                      # spacing of the ship's points, scene units
M32 = 0xFFFFFFFF


def imul(a, b):
    return (a * b) & M32


class Rng:
    """mulberry32, bit for bit the same as the page's rng()."""

    def __init__(self, seed):
        self.a = seed & M32

    def __call__(self):
        self.a = (self.a + 0x6D2B79F5) & M32
        t = self.a
        t = imul(t ^ (t >> 15), t | 1)
        t ^= (t + imul(t ^ (t >> 7), t | 61)) & M32
        return ((t ^ (t >> 14)) & M32) / 4294967296

    def uniform(self, lo, hi):
        return lo + (hi - lo) * self()


def hash2(x, y):
    h = (imul(x & M32, 374761393) + imul(y & M32, 668265263)) & M32
    h = imul(h ^ (h >> 13), 1274126177)
    return ((h ^ (h >> 16)) & M32) / 4294967296


def clamp(x, lo, hi):
    return min(hi, max(lo, x))


def ss(a, b, x):
    t = clamp((x - a) / (b - a), 0, 1)
    return t * t * (3 - 2 * t)


def commas(n):
    return f"{n:,}"


def sky_clock(mode, t):
    """Time of day. c is the clock on the 60 s loop; day and night hold it still."""
    c = 8 if mode == "day" else 37 if mode == "night" else t % DAY_CYCLE
    light = 1 if c < 20 else 1 - ss(20, 30, c) if c < 30 else 0 if c < 50 else ss(50, 60, c)

    def near(m):
        d = ((c - m + 30) % DAY_CYCLE + DAY_CYCLE) % DAY_CYCLE - 30
        return max(0, 1 - (d / 7) ** 2)

    dusk = max(near(25), near(55)) if mode == "auto" else 0
    phi = TAU * (c - 55) / DAY_CYCLE
    sunE, sunU = math.sin(phi), math.cos(phi)       # sun elevation -1..1, and where it is across the sky
    name = mode if mode != "auto" else "day" if c < 20 else "sunset" if c < 30 else "night" if c < 50 else "sunrise"
    return {"c": c, "light": light, "dusk": dusk, "sunE": sunE, "sunU": sunU, "beam": ss(0.9, 0.3, light), "name": name}


def bodies(clock, A):
    return {"sunX": A * (0.5 - 0.38 * clock["sunU"]), "sunY": HORIZON + 0.42 * clock["sunE"],
            "moonX": A * (0.5 + 0.38 * clock["sunU"]), "moonY": HORIZON - 0.42 * clock["sunE"]}


def beam_angle(t):
    return (TAU * t / BEAM_PERIOD) % TAU          # 0 = pointing at the viewer


def swell_metres(sim):
    return WEATHER[sim.weather]["swell"] * (1 + 0.12 * math.sin(sim.t * 0.37) + 0.06 * math.sin(sim.t * 1.13 + 1))


def wave_at(x, z, t, A):
    """Sea surface at screen x and depth z (0 at the horizon, 1 at the bottom edge): three wave trains, -1..1."""
    D = 1 / (z + 0.08)
    X = (x - A * 0.5) * D
    s = 0
    for K, amp, dir_, ph in WAVES:
        s += amp * math.sin(K * (D * math.cos(dir_) + X * math.sin(dir_)) + math.sqrt(9.81 * K) * 0.4 * t + ph)
    return s * ss(0.0, 0.12, z)


def drop_at(i, t, wind, A):
    """Rain drop i at time t: (x, y, landing y, 1 while falling / 0 while it splashes on the water)."""
    yl = HORIZON * (0.02 + 0.96 * hash2(i, 3))
    v = 1.1 + 0.6 * hash2(i, 2)
    fall = (DROP_TOP - yl) / v
    cycle = fall + SPLASH_TIME
    u = t + hash2(i, 1) * cycle
    k = math.floor(u / cycle)
    tau = u - k * cycle
    xl = hash2(i, 4 + k * 7) * (A + 0.1) - 0.05
    if tau < fall:
        y = DROP_TOP - v * tau
        return (xl - wind * (y - yl), y, yl, 1)
    return (xl, yl, yl, 0)


def rain_count(sim):
    W = WEATHER[sim.weather]
    n = 0
    for i in range(W["rain"]):
        if drop_at(i, sim.t, W["wind"], sim.A)[3]:
            n += 1
    return n


def bolt_path(seed, x1, y1):
    """A crooked walk from the cloud base down to (x1, y1), with forks. Segments are [x0, y0, x1, y1, depth]."""
    r, segs = Rng(seed), []

    def walk(x, y, tx, ty, depth, steps):
        n = 0
        while n < steps and y > ty:
            left = y - ty
            dy = min(left, 0.022 + 0.03 * r())
            nx = x + (tx - x) * dy / left + (r() - 0.5) * 0.05
            ny = ty if dy == left else y - dy
            if ny == ty and depth == 0:
                nx = tx
            segs.append([x, y, nx, ny, depth])
            if depth < 2 and r() < (0.12 if depth else 0.2):
                ang = (-1 if r() < 0.5 else 1) * (0.35 + 0.6 * r())
                ln = (0.12 + 0.18 * r()) / (depth + 1)
                walk(nx, ny, nx + math.sin(ang) * ln, ny - math.cos(ang) * ln, depth + 1, 4 + math.floor(r() * 5))
            x, y = nx, ny
            n += 1

    x0 = x1 + (r() - 0.5) * 0.35
    walk(x0, 1.02, x1, y1, 0, 200)
    return segs


def bolt_glow(age):
    if age < 0.07:
        return 1
    if age < 0.15:
        return 0.25
    if age < 0.24:
        return 0.85
    return max(0, 0.5 * (1 - (age - 0.24) / (BOLT_LIFE - 0.24)))


def flash_level(sim):
    return bolt_glow(sim.bolt.age) if sim.bolt else 0


def make_sim(weather, time_mode, A, seed=1):
    sim = NS(weather=weather, time_mode=time_mode, A=A, t=0, r=Rng(seed * 7919 + 17), strikes=0, lost=0,
             bolt=None, signal=None, ship=None, next_strike=0)
    sim.next_strike = sim.r.uniform(3, 6)
    new_ship(sim, True)
    return sim


def new_ship(sim, first):
    r, prev = sim.r, sim.ship
    dir_ = 1 if first else (-1 if r() < 0.5 else 1)
    z = r.uniform(0.36, 0.56)
    speed = r.uniform(0.03, 0.045)
    x = r.uniform(0.08, 0.3) * sim.A if first else (-0.15 if dir_ > 0 else sim.A + 0.15)
    sim.ship = NS(state="sailing", dir=dir_, z=z, speed=speed, x=x, timer=0, sink=0, n=prev.n + 1 if prev else 1)


def ship_pose(sim):
    s = sim.ship
    S = 0.6 + 0.8 * s.z
    water = HORIZON * (1 - s.z)
    sw = swell_metres(sim)
    y = water + 0.004 * sw * wave_at(s.x, s.z, sim.t, sim.A) - s.sink * 0.14 * S
    tilt = 0.012 * sw * math.sin(sim.t * 1.3 + s.n) - s.dir * s.sink * 0.5
    return NS(x=s.x, y=y, water=water, S=S, tilt=tilt)


def ship_nm(sim):
    return math.hypot(sim.ship.x - sim.A * ISLAND_XF, (sim.ship.z - ISLAND_Z) * 1.5) * NM_PER_UNIT


def step_ship(sim, dt):
    s = sim.ship
    if s.state == "sailing":
        s.x += s.dir * s.speed * dt
        if s.x < -0.2 or s.x > sim.A + 0.2:
            new_ship(sim, False)
    elif s.state == "burning":
        s.x += s.dir * s.speed * 0.3 * dt
        s.timer -= dt
        if s.timer <= 0:
            s.state, s.timer = "sinking", SINK_TIME
    elif s.state == "sinking":
        s.timer -= dt
        s.sink = 1 - max(0, s.timer) / SINK_TIME
        if s.timer <= 0:
            s.state, s.timer = "gone", GONE_TIME
            sim.lost += 1
    else:
        s.timer -= dt
        if s.timer <= 0:
            new_ship(sim, False)


def strike(sim, x, y):
    """Lightning to (x, y). A strike close to a sailing ship snaps to its main mast and sets the sails on fire."""
    s = sim.ship
    hit = False
    if s.state == "sailing":
        p = ship_pose(sim)
        if abs(x - p.x) < 0.07 * p.S and p.y - 0.03 < y < p.y + 0.16 * p.S:
            x, y, hit = p.x, p.y + 0.1 * p.S, True
    sim.bolt = NS(segs=bolt_path(math.floor(sim.r() * 4294967296), x, y), age=0, x=x, y=y)
    sim.strikes += 1
    if hit:
        s.state, s.timer = "burning", BURN_TIME
    return hit


def auto_strike(sim):
    u, s = sim.r(), sim.ship
    if u < 0.3 and s.state == "sailing" and 0.05 < s.x < sim.A - 0.05:
        p = ship_pose(sim)
        return strike(sim, p.x, p.y + 0.1 * p.S)
    if u < 0.42:
        return strike(sim, sim.A * ISLAND_XF, ROD_Y)
    return strike(sim, sim.r() * sim.A, 0.02 + sim.r() * (HORIZON - 0.06))


def step_sim(sim, dt):
    sim.t += dt
    if sim.bolt:
        sim.bolt.age += dt
        if sim.bolt.age > BOLT_LIFE:
            sim.bolt = None
    if sim.signal:
        sim.signal.age += dt
        if sim.signal.age > SIGNAL_LIFE:
            sim.signal = None
    if sim.weather == "storm":
        sim.next_strike -= dt
        if sim.next_strike <= 0:
            auto_strike(sim)
            sim.next_strike = sim.r.uniform(2.5, 6.5)
    step_ship(sim, dt)


def poke(sim, x, y):
    """A click at (x, y): lightning there in a storm, otherwise the keeper flashes a signal lamp at that spot."""
    if sim.weather == "storm":
        return "lightning struck the ship" if strike(sim, x, y) else "lightning"
    sim.signal = NS(x=x, y=y, age=0)
    return "signal lamp"


def ship_text(sim):
    s = sim.ship
    if s.state == "sailing":
        return "ship %.2f nm off the rocks" % ship_nm(sim)
    if s.state == "burning":
        return "ship struck, sails on fire"
    if s.state == "sinking":
        return "ship going down"
    return "no ship in sight"


def status_parts(sim, rain):
    return ["lighthouse", "beam %d°" % math.floor(beam_angle(sim.t) * 180 / math.pi), "swell %.1f m" % swell_metres(sim),
            "rain %s drops" % commas(rain) if rain else "no rain", ship_text(sim), "strikes %d" % sim.strikes,
            sky_clock(sim.time_mode, sim.t)["name"], sim.weather]


# ---- drawing as points: push(x, y, r, g, b, size, layer). Layer 0 is solid (the ship), 1 adds light (rain, fire,
# lightning), 2 is soft additive glow. Sizes are in scene units.
def emit_ship(sim, push, amb, night):
    s = sim.ship
    if s.state == "gone":
        return
    p = ship_pose(sim)
    S, ct, st = p.S, math.cos(p.tilt), math.sin(p.tilt)
    burn = 1 - s.timer / BURN_TIME if s.state == "burning" else 1 if s.state == "sinking" else 0

    def put(lx, ly, r, g, b, size, layer):
        ax, ay = lx * s.dir * S, ly * S
        x, y = p.x + ax * ct - ay * st, p.y + ax * st + ay * ct
        if y < p.water - 0.003:                     # under the sea
            return
        push(x, y, r, g, b, size, layer)

    step = PT / S
    # hull: wider at the deck, the bow (+x) drawn out to a point, a gold band below the rail
    j = 0
    while j * step <= 0.022:
        ly = -0.006 + j * step
        f = (ly + 0.006) / 0.022
        back, front = -0.05 - 0.012 * f, 0.05 + 0.025 * f
        i = 0
        while back + i * step <= front:
            band = 0.008 < ly < 0.0115
            put(back + i * step, ly, (0.5 if band else 0.17) * amb, (0.36 if band else 0.1) * amb, (0.14 if band else 0.05) * amb, 0.006, 0)
            i += 1
        j += 1
    for mx, top in ((-0.022, 0.1), (0.024, 0.088)):
        j = 0
        while 0.016 + j * step <= top:
            put(mx, 0.016 + j * step, 0.22 * amb, 0.14 * amb, 0.07 * amb, 0.005, 0)
            j += 1
    # two square sails on each mast and a jib to the bow; fire eats holes in them and chars what is left
    sails = [(-0.022, 0.03, 0.06, 0.024), (-0.022, 0.066, 0.09, 0.018), (0.024, 0.03, 0.058, 0.021), (0.024, 0.063, 0.082, 0.015)]
    for k in range(len(sails)):
        mx, y0, y1, hw = sails[k]
        j = 0
        while y0 + j * step <= y1:
            ly = y0 + j * step
            bulge = 0.004 * math.sin(math.pi * (ly - y0) / (y1 - y0))
            i = 0
            while -hw + i * step <= hw:
                if burn > 0 and hash2(i + k * 50, j + s.n * 31) < burn * 0.85:
                    i += 1
                    continue
                lx = -hw + i * step + bulge
                sh = (0.8 + 0.2 * math.cos(lx * 40)) * amb * (1 - 0.7 * burn)
                put(mx + lx, ly, 0.8 * sh, 0.76 * sh, 0.66 * sh, 0.006, 0)
                i += 1
            j += 1
    j = 0
    while 0.02 + j * step <= 0.085:
        ly = 0.02 + j * step
        x1 = 0.078 - (ly - 0.02) * 0.82
        i = 0
        while 0.03 + i * step <= x1:
            if burn > 0 and hash2(i + 400, j + s.n * 31) < burn * 0.85:
                i += 1
                continue
            c = (1 - 0.7 * burn) * amb
            put(0.03 + i * step, ly, 0.74 * c, 0.7 * c, 0.6 * c, 0.006, 0)
            i += 1
        j += 1
    if s.state == "sailing" and night > 0.05:       # stern lantern
        put(-0.058, 0.026, 1.0 * night, 0.72 * night, 0.3 * night, 0.006, 1)
        put(-0.058, 0.026, 0.35 * night, 0.22 * night, 0.08 * night, 0.05, 2)
    if s.state == "burning" or (s.state == "sinking" and s.sink < 0.7):   # flickering fire on the sails
        fade = min(1, (BURN_TIME - s.timer) * 2) if s.state == "burning" else 1 - s.sink / 0.7
        for j in range(48):
            ph = (sim.t * (0.9 + 0.6 * hash2(j, 11)) + hash2(j, 12)) % 1
            lx = (0.024 if j % 2 else -0.022) + (hash2(j, 13) - 0.5) * 0.045 + 0.006 * math.sin(sim.t * 7 + j)
            ly = 0.028 + ph * 0.1
            k = (1 - ph) * (0.6 + 0.4 * hash2(j, math.floor(sim.t * 14))) * fade
            put(lx, ly, k, (0.78 - 0.55 * ph) * k, (0.28 - 0.25 * ph) * k, 0.007, 1)
            if j % 4 == 0:
                put(lx, ly, 0.3 * k, 0.12 * k, 0.02 * k, 0.05, 2)


def emit_bolt(sim, push):
    b = sim.bolt
    if not b:
        return
    g = bolt_glow(b.age)
    for x0, y0, x1, y1, depth in b.segs:
        n = max(1, math.ceil(math.hypot(x1 - x0, y1 - y0) / 0.004))
        k = g * (0.55 / depth if depth else 1)
        for i in range(n):
            f = i / n
            x, y = x0 + (x1 - x0) * f, y0 + (y1 - y0) * f
            push(x, y, 0.8 * k, 0.85 * k, 1.0 * k, 0.005 if depth else 0.008, 1)
            if i % 3 == 0 and depth < 2:
                push(x, y, 0.16 * k, 0.17 * k, 0.28 * k, 0.045, 2)


def emit_signal(sim, push):
    s = sim.signal
    if not s:
        return
    g = 1 - s.age / SIGNAL_LIFE
    lx = sim.A * ISLAND_XF
    dx, dy = s.x - lx, s.y - LAMP_Y
    n = max(1, math.ceil(math.hypot(dx, dy) / 0.005))
    for i in range(n + 1):
        f = i / n
        k = g * (1 - 0.5 * f)
        push(lx + dx * f, LAMP_Y + dy * f, 1.0 * k, 0.9 * k, 0.62 * k, 0.006, 1)
        if i % 4 == 0:
            push(lx + dx * f, LAMP_Y + dy * f, 0.14 * k, 0.12 * k, 0.08 * k, 0.03 + 0.03 * f, 2)
    push(s.x, s.y, 0.55 * g, 0.5 * g, 0.34 * g, 0.14, 2)


def emit(sim, push):
    """Every moving thing as points. Returns how many rain drops are falling (for the status line)."""
    t, W = sim.t, WEATHER[sim.weather]
    clock = sky_clock(sim.time_mode, t)
    flash = flash_level(sim)
    amb = min(1.3, 0.16 + 0.84 * clock["light"] + 1.1 * flash) * (1 - 0.45 * W["fog"])
    night = 1 - clock["light"]
    emit_ship(sim, push, amb, night)
    L = clock["light"]
    rc = (0.05 + 0.06 * L + 0.3 * flash, 0.06 + 0.07 * L + 0.3 * flash, 0.085 + 0.07 * L + 0.35 * flash)
    falling = 0
    for i in range(W["rain"]):
        x, y, yl, live = drop_at(i, t, W["wind"], sim.A)
        if live:
            falling += 1
            ln = 0.012 + 0.018 * (1 - yl / HORIZON)
            for k in range(3):
                push(x - W["wind"] * ln * k / 2, y + ln * k / 2, rc[0], rc[1], rc[2], 0.004, 1)
        else:
            push(x, y, rc[0] * 1.3, rc[1] * 1.3, rc[2] * 1.3, 0.007, 1)
    emit_bolt(sim, push)
    emit_signal(sim, push)
    return falling

# ---------- terminal rendering (follows the page's scene shader) ----------
RAMP = " .,:-~=+*vxo%#&W@"
BG = (4, 6, 14)
HUD = (139, 144, 168)
FPS = 24
MIN_W, MIN_H = 40, 16
STATUS_ROWS = 2
COVER = 0.35                      # share of a layer-1 point's light that reaches its cell (see render)
MOUSE_ON, MOUSE_OFF = "\x1b[?1000h\x1b[?1006h", "\x1b[?1000l\x1b[?1006l"   # SGR click reports
MOUSE_RE = re.compile(r"\x1b\[<(\d+);(\d+);(\d+)([Mm])")
ESC_PREFIX_RE = re.compile(r"\x1b[\[O](<[\d;]*)?")
# Day colours per weather: sky top, sky at the horizon, sea, clouds. Mid-ramp brightness (+ = * glyphs), so day
# reads as daylight by colour while the white and red tower (@ W) still stands out.
PALETTE = {
    "clear": ((0.08, 0.16, 0.3), (0.2, 0.26, 0.32), (0.04, 0.13, 0.2), (0.38, 0.4, 0.43)),
    "rain": ((0.15, 0.17, 0.2), (0.21, 0.23, 0.25), (0.06, 0.1, 0.12), (0.26, 0.27, 0.29)),
    "fog": ((0.24, 0.25, 0.26), (0.3, 0.31, 0.31), (0.11, 0.14, 0.15), (0.33, 0.34, 0.35)),
    "storm": ((0.08, 0.085, 0.1), (0.13, 0.135, 0.155), (0.04, 0.065, 0.08), (0.16, 0.165, 0.18)),
}
NIGHT_LOW, NIGHT_TOP = (0.02, 0.03, 0.055), (0.008, 0.012, 0.03)
FOG_PERIOD = 8                    # lattice cells before the cloud and fog noise repeats across


def tile_noise(x, y, period):
    """Value noise that repeats every `period` lattice cells across, so a table of it can scroll without a seam."""
    xi, yi = math.floor(x), math.floor(y)
    xf, yf = x - xi, y - yi
    u, v = xf * xf * (3 - 2 * xf), yf * yf * (3 - 2 * yf)
    x0, x1 = xi % period, (xi + 1) % period
    a, b, c, d = hash2(x0, yi), hash2(x1, yi), hash2(x0, yi + 1), hash2(x1, yi + 1)
    return a + (b - a) * u + (c - a) * v + (a - b - c + d) * u * v


def tile_fbm(x, y, period):
    """Three octaves scaled to the range of the shader's four-octave fbm."""
    s, a = 0.0, 0.5
    for _ in range(3):
        s += a * tile_noise(x, y, period)
        x, y, a, period = x * 2, y * 2, a * 0.5, period * 2
    return s * 0.9375 / 0.875


class Canvas:
    """Everything that does not move, worked out once per terminal size."""

    def __init__(self, W, rows, A):
        self.W, self.rows, self.A = W, rows, A
        self.cu, self.ru = A / W, 1 / rows                  # scene units per column and per row
        IX = A * ISLAND_XF
        self.IX = IX
        # Cloud and fog noise tables, one period wide, scrolled by whole columns each frame.
        self.cloud_cols = max(1, round(FOG_PERIOD / (2.2 * self.cu)))
        self.fog_cols = max(1, round(FOG_PERIOD / (2.6 * self.cu)))
        self.sky, self.sea, self.obj = [], [], []
        self.fog_w = [0.0] * rows
        self.cloud = {}
        self.fogn = []
        for r in range(rows):
            y = 1 - (r + 0.5) * self.ru
            self.fog_w[r] = 0.5 + 0.5 * ss(0.95, 0.3, y)
            self.fogn.append([tile_fbm(j * FOG_PERIOD / self.fog_cols, y * 7.0, FOG_PERIOD) for j in range(self.fog_cols)])
            if y >= HORIZON:
                self.cloud[r] = [tile_fbm(j * FOG_PERIOD / self.cloud_cols, y * 5.0, FOG_PERIOD) for j in range(self.cloud_cols)]
            for c in range(W):
                x = (c + 0.5) * self.cu
                if y >= HORIZON:
                    h = (y - HORIZON) / (1 - HORIZON)
                    st = hash2(c * 7 + 3, r * 13 + 5)
                    self.sky.append((r, c, x, y, h, math.sqrt(h), st if st > 0.985 else 0.0, math.exp(-h * 3.0), ss(0.0, 0.1, h)))
                else:
                    z = (HORIZON - y) / HORIZON
                    D = 1 / (z + 0.08)
                    X = (x - A * 0.5) * D
                    phases = tuple(K * (D * math.cos(d) + X * math.sin(d)) + ph for K, _, d, ph in WAVES)
                    fd = abs(x - IX) / 0.21
                    surf = ss(0.025, 0.0, abs(y - (ISLAND_Y - 0.016))) * ss(1.1, 0.8, fd)
                    self.sea.append((r, c, x, z, phases, ss(0.0, 0.12, z), ss(0.04, 0.3, z), math.exp(-z * 22.0),
                                     0.025 + 0.12 * z, 0.012 + 0.05 * z, ss(0.0, 0.08, z), math.exp(-z * 4.0), surf))
                o = self.solid(x, y, c, r)
                if o:
                    self.obj.append((r, c) + o)
        # Cells near the lamp's height, for the beam.
        self.beam_cells = []
        for r in range(rows):
            y = 1 - (r + 0.5) * self.ru
            if abs(y - LAMP_Y) < 0.3:
                for c in range(W):
                    self.beam_cells.append((r, c, (c + 0.5) * self.cu - IX, y - LAMP_Y))
        self.omega = [math.sqrt(9.81 * K) * 0.4 for K, _, _, _ in WAVES]
        self.amps = [a for _, a, _, _ in WAVES]

    def solid(self, x, y, c, r):
        """The island, house and lighthouse at (x, y): (kind, colour, extra) or None. Colours are full daylight."""
        IX = self.IX
        hit = None
        dx = (x - IX) / 0.2
        rock_top = ISLAND_Y + 0.075 * (1 - dx * dx) + 0.022 * (tile_fbm(x * 20.0, 3.0, 1 << 20) - 0.45) if abs(dx) < 1 else 0
        rock_bot = ISLAND_Y - 0.012 + 0.004 * math.sin(x * 70.0)
        if abs(dx) < 1 and rock_bot < y < rock_top:
            rn = tile_fbm(x * 45.0, y * 70.0, 1 << 20)
            k = (0.45 + 0.9 * rn) * (0.65 + 0.45 * ss(IX + 0.15, IX - 0.2, x))
            hit = ("rock", (0.22 * k, 0.2 * k, 0.17 * k), (ss(rock_bot + 0.02, rock_bot, y), x, rn))
        hx = IX - 0.075
        if abs(x - hx) < 0.04 and 0.345 < y < 0.395:
            k = 0.7 + 0.3 * ss(hx + 0.04, hx - 0.04, x)
            hit = ("lit", (0.66 * k, 0.63 * k, 0.56 * k), None)
            if abs(abs(x - hx) - 0.019) < 0.0085 and abs(y - 0.368) < 0.011:
                hit = ("window", None, None)
        if abs(x - hx) < 0.047 and 0.395 <= y < 0.395 + 0.035 * (1 - abs(x - hx) / 0.047):
            k = 0.75 + 0.25 * ss(hx, hx - 0.05, x)
            hit = ("lit", (0.32 * k, 0.12 * k, 0.08 * k), None)
        if abs(x - (hx - 0.024)) < 0.005 and 0.405 < y < 0.438:
            hit = ("lit", (0.25, 0.2, 0.18), None)
        ty = (y - 0.355) / 0.305
        thw = 0.036 + (0.024 - 0.036) * ty
        if 0 < ty < 1 and abs(x - IX) < thw:
            u = (x - IX) / thw
            paint = (0.8, 0.1, 0.07) if math.floor(ty * 6) % 2 == 0 else (0.88, 0.87, 0.82)
            cyl = 0.45 + 0.55 * math.sqrt(max(0.0, 1 - u * u)) - 0.15 * u
            hit = ("tower", tuple(p * cyl for p in paint), tuple(p * 0.18 * ss(0.6, 1.0, ty) for p in paint))
            if abs(ty - 0.55) < 0.025 and abs(u) < 0.22:
                hit = ("slit", None, None)
        if 0.66 <= y < 0.672 and abs(x - IX) < 0.034:
            hit = ("dim", (0.13, 0.13, 0.14), None)
        if 0.672 <= y < 0.684 and abs(x - IX) < 0.032 and (y > 0.68 or ((x - IX) * 90.0) % 1 < 0.35):
            hit = ("dim", (0.12, 0.12, 0.13), None)
        if 0.684 <= y < 0.716 and abs(x - IX) < max(0.019, 0.55 * self.cu):
            u = clamp((x - IX) / 0.019, -1, 1)
            hit = ("lantern", None, (u, (u * 1.5 + 0.5) % 1 < 0.12))
        ry = (y - 0.716) / 0.032
        if 0 <= ry < 1 and abs(x - IX) < 0.023 * (1 - ry) + 0.002:
            k = 1 - 0.3 * (x - IX) / 0.023
            hit = ("roof", (0.3 * k, 0.05 * k, 0.04 * k), None)
        if 0.748 <= y < ROD_Y and abs(x - IX) < max(0.0018, 0.6 * self.cu):
            hit = ("dim", (0.2, 0.2, 0.22), None)
        return hit


def render(sim, cv):
    """Return (chars, colours, falling rain drops) for the scene rows."""
    W, rows, A, t = cv.W, cv.rows, sim.A, sim.t
    clock = sky_clock(sim.time_mode, t)
    b = bodies(clock, A)
    wx, P = WEATHER[sim.weather], PALETTE[sim.weather]
    L = clock["light"]
    night, dusk, sunE = 1 - L, clock["dusk"], clock["sunE"]
    flash = flash_level(sim)
    swn = min(1, swell_metres(sim) / 3.4)
    cloud, fog = wx["cloud"], wx["fog"]
    ang = beam_angle(t)
    face, sb, bvis = 0.5 + 0.5 * math.cos(ang), math.sin(ang), clock["beam"]
    col = [[None] * W for _ in range(rows)]

    # ---- sky: gradient, dusk glow, stars, sun, moon, clouds
    top, low, ccol = P[0], P[1], P[3]
    sun_up, moon_up = ss(-0.05, 0.05, sunE), ss(-0.05, 0.05, -sunE)
    sx, sy, mx, my = b["sunX"], b["sunY"], b["moonX"], b["moonY"]
    stars = night if sim.weather == "clear" else 0
    dusk_k = dusk * (1 - 0.6 * cloud)
    c_lo, c_hi = 0.62 - 0.36 * cloud, 0.76 - 0.3 * cloud
    cshift = int(t * wx["wind"] * 0.1 / (2.2 * cv.cu))
    cc0 = (0.025 + (ccol[0] - 0.025) * L, 0.03 + (ccol[1] - 0.03) * L, 0.045 + (ccol[2] - 0.045) * L)
    tw = t * 2.0
    for r, c, x, y, h, sh, st, eh, sth in cv.sky:
        n0 = NIGHT_LOW[0] + (NIGHT_TOP[0] - NIGHT_LOW[0]) * h
        n1 = NIGHT_LOW[1] + (NIGHT_TOP[1] - NIGHT_LOW[1]) * h
        n2 = NIGHT_LOW[2] + (NIGHT_TOP[2] - NIGHT_LOW[2]) * h
        cr = n0 + (low[0] + (top[0] - low[0]) * sh - n0) * L + 0.4 * dusk_k * eh
        cg = n1 + (low[1] + (top[1] - low[1]) * sh - n1) * L + 0.15 * dusk_k * eh
        cb = n2 + (low[2] + (top[2] - low[2]) * sh - n2) * L + 0.04 * dusk_k * eh
        if st and stars:
            k = (0.55 + 0.45 * math.sin(tw + st * 500.0)) * stars * sth
            cr, cg, cb = cr + 0.42 * k, cg + 0.45 * k, cb + 0.55 * k
        if sun_up:
            ds = math.hypot(x - sx, y - sy)
            if ds < 0.4:
                k = (ss(0.04, 0.03, ds) * 1.2 + 0.25 * math.exp(-ds * 12.0)) * sun_up
                cr, cg, cb = cr + k, cg + 0.8 * k, cb + 0.45 * k
        if moon_up:
            dm = math.hypot(x - mx, y - my)
            if dm < 0.3:
                k = (ss(0.032, 0.026, dm) + 0.1 * math.exp(-dm * 16.0)) * moon_up
                cr, cg, cb = cr + 0.78 * k, cg + 0.82 * k, cb + 0.9 * k
        cn = cv.cloud[r][(c + cshift) % cv.cloud_cols]
        cm = ss(c_lo, c_hi, cn) * 0.93
        if cm:
            k = 0.75 + 0.6 * (cn - 0.45)
            fl = 0.5 + cn
            cr += (cc0[0] * k + 0.45 * flash * fl - cr) * cm
            cg += (cc0[1] * k + 0.47 * flash * fl - cg) * cm
            cb += (cc0[2] * k + 0.6 * flash * fl - cb) * cm
        col[r][c] = [cr, cg, cb]

    # ---- sea: three wave trains, foam on the crests, glitter under the sun or moon, the beam's reflection
    sea, IX = P[2], cv.IX
    w0, w1, w2 = (o * t for o in cv.omega)
    a0, a1, a2 = cv.amps
    hz = (0.02 + (low[0] - 0.02) * L, 0.03 + (low[1] - 0.03) * L, 0.05 + (low[2] - 0.05) * L)
    f_lo = 0.93 - 0.3 * swn
    foam_k = (0.25 + 0.75 * swn) * (0.3 + 0.7 * L)
    open_ = 1 - 0.85 * cloud
    sun_g = 0.45 * ss(0.0, 0.15, sunE) * open_
    moon_g = 0.35 * ss(0.0, 0.15, -sunE) * open_
    beam_k = bvis * (0.15 + 0.85 * face * face) * 0.5
    surf_k = (0.25 + 0.75 * L) * (0.3 + 0.7 * swn)
    dusk_s = 0.25 * dusk * (1 - 0.6 * cloud)
    for r, c, x, z, ph, fade, fz, hzw, gw, bw, bz, ez, surf in cv.sea:
        s = (a0 * math.sin(ph[0] + w0) + a1 * math.sin(ph[1] + w1) + a2 * math.sin(ph[2] + w2)) * fade
        shade = 0.5 + 0.5 * s
        kn, kd = 0.6 + 0.8 * shade, 0.55 + 0.75 * shade
        cr = 0.012 * kn + (sea[0] * kd - 0.012 * kn) * L
        cg = 0.022 * kn + (sea[1] * kd - 0.022 * kn) * L
        cb = 0.04 * kn + (sea[2] * kd - 0.04 * kn) * L
        if s > f_lo:
            k = ss(f_lo, 1.0, s) * fz * foam_k
            cr, cg, cb = cr + 0.3 * k, cg + 0.34 * k, cb + 0.38 * k
        k = hzw * 0.6
        cr, cg, cb = cr + (hz[0] - cr) * k, cg + (hz[1] - cg) * k, cb + (hz[2] - cb) * k
        g3 = shade * shade * shade
        if sun_g:
            k = math.exp(-((x - sx) / gw) ** 2) * g3 * sun_g
            cr, cg, cb = cr + k, cg + 0.78 * k, cb + 0.42 * k
        if moon_g:
            k = math.exp(-((x - mx) / gw) ** 2) * g3 * moon_g
            cr, cg, cb = cr + 0.55 * k, cg + 0.6 * k, cb + 0.7 * k
        if beam_k:
            e = (x - (IX + sb * (0.04 + 0.5 * z))) / bw
            if e * e < 12:
                k = math.exp(-e * e) * (0.3 + 0.7 * shade * shade) * beam_k * bz
                cr, cg, cb = cr + k, cg + 0.88 * k, cb + 0.6 * k
        if dusk_s:
            k = dusk_s * ez * shade
            cr, cg, cb = cr + k, cg + 0.4 * k, cb + 0.12 * k
        if surf:
            k = surf_k * surf * (0.4 + 0.6 * shade)
            cr, cg, cb = cr + 0.3 * k, cg + 0.33 * k, cb + 0.36 * k
        col[r][c] = [cr, cg, cb]

    # ---- island, keeper's house and lighthouse
    lit = 0.18 + 0.82 * L
    win = tuple(lo + (hi - lo) * ss(0.0, 0.7, night) for lo, hi in zip((0.5, 0.36, 0.16), (1.0, 0.74, 0.34)))
    slit_k = ss(0.2, 0.8, night) * 0.8
    slit = tuple(0.06 + (hi - 0.06) * slit_k for hi in (0.9, 0.66, 0.3))
    lamp_mix = max(bvis, 0.25 * night)
    lamp_k = 0.55 + 0.45 * face ** 3
    for r, c, kind, base, extra in cv.obj:
        if kind == "rock":
            k = 0.32 + 0.68 * L
            cr, cg, cb = base[0] * k, base[1] * k, base[2] * k
            sw, x, rn = extra
            if sw:
                m = sw * (0.55 + 0.45 * math.sin(x * 90.0 - t * 2.5 + 5.0 * rn)) * (0.35 + 0.65 * swn)
                fk = 0.25 + 0.75 * L
                cr, cg, cb = cr + (0.55 * fk - cr) * m, cg + (0.6 * fk - cg) * m, cb + (0.64 * fk - cb) * m
            col[r][c] = [cr, cg, cb]
        elif kind == "lit":
            col[r][c] = [base[0] * lit, base[1] * lit, base[2] * lit]
        elif kind == "window":
            col[r][c] = list(win)
        elif kind == "tower":
            k = 0.28 + 0.72 * L
            sp = night * bvis
            col[r][c] = [base[0] * k + extra[0] * sp, base[1] * k + extra[1] * sp, base[2] * k + extra[2] * sp]
        elif kind == "slit":
            col[r][c] = list(slit)
        elif kind == "dim":
            k = 0.3 + 0.7 * L
            col[r][c] = [base[0] * k, base[1] * k, base[2] * k]
        elif kind == "lantern":
            u, bar = extra
            gk = 0.4 + 0.6 * L
            lk = lamp_k + 0.3 * (1 - abs(u))
            cl = [0.22 * gk + (1.0 * lk - 0.22 * gk) * lamp_mix, 0.26 * gk + (0.9 * lk - 0.26 * gk) * lamp_mix,
                  0.28 * gk + (0.6 * lk - 0.28 * gk) * lamp_mix]
            if bar:
                cl = [v * 0.45 for v in cl]
            col[r][c] = cl
        else:   # roof
            k = 0.25 + 0.75 * L
            col[r][c] = [base[0] * k, base[1] * k, base[2] * k]

    # ---- fog: a soft grey layer, densest near the water
    if fog:
        fc = (0.035 + 0.305 * L, 0.04 + 0.31 * L, 0.05 + 0.31 * L)   # night grey to the page's day fog (0.34, 0.35, 0.36)
        fshift = int(t * 0.05 / (2.6 * cv.cu))
        for r in range(rows):
            fw, fn, row = fog * cv.fog_w[r], cv.fogn[r], col[r]
            for c in range(W):
                m = fw * (0.42 + 0.38 * fn[(c - fshift) % cv.fog_cols])
                cell = row[c]
                cell[0] += (fc[0] - cell[0]) * m
                cell[1] += (fc[1] - cell[1]) * m
                cell[2] += (fc[2] - cell[2]) * m

    # ---- the beam: a wedge that sweeps across as the lamp turns, long when side-on, a flare when it faces us
    if bvis:
        sgn = 1 if sb > 0 else -1 if sb < 0 else 0
        Lb = (1.9 - 0.9 * fog) * abs(sb) + 0.02
        spread = 0.06 + 0.09 * fog
        bk = (0.45 + 0.55 * face) * (1 + 0.7 * fog)
        f6 = face ** 6
        fr = 0.016 + 0.035 * f6 + 0.04 * fog
        fl_k = 0.35 + 1.1 * f6
        for r, c, rx, ry in cv.beam_cells:
            along = rx * sgn
            beam = 0.0
            if along > 0 and along < Lb:
                hw = 0.008 + along * spread
                q = ry / hw
                if q * q < 16:
                    beam = (math.exp(-q * q) * 0.6 + math.exp(-q * q / 0.1225) * 0.5) * ss(Lb, Lb * 0.1, along) \
                        * (0.4 + 0.6 * math.exp(-along * 1.5)) * bk
            d2 = (rx * rx + ry * ry) / (fr * fr)
            flare = math.exp(-d2) * fl_k if d2 < 16 else 0.0
            k = (beam * 0.6 + flare) * bvis
            if k > 0.002:
                cell = col[r][c]
                cell[0] += k
                cell[1] += 0.9 * k
                cell[2] += 0.62 * k

    # ---- lightning flash lights the whole scene
    if flash:
        hr = int((1 - HORIZON) / cv.ru)
        for r in range(rows):
            add = 0.55 * flash if r < hr else 0.3 * flash
            for cell in col[r]:
                k = 1 + 1.3 * flash
                cell[0] = cell[0] * k + 0.36 * add
                cell[1] = cell[1] * k + 0.38 * add
                cell[2] = cell[2] * k + 0.48 * add

    # ---- moving things: solid ship, then added light (rain, fire, lightning), then soft glow
    layers = ([], [], [])
    falling = emit(sim, lambda x, y, r, g, bl, size, layer: layers[layer].append((x, y, r, g, bl, size)))
    cu, ru = cv.cu, cv.ru
    for x, y, rr, gg, bb, _ in layers[0]:
        c, r = int(x / cu), int((1 - y) / ru)
        if 0 <= c < W and 0 <= r < rows:
            col[r][c] = [rr, gg, bb]
    # A terminal cell catches every point that lands in it; the page's ASCII pass samples only the middle of the
    # cell, so a small point shows about a third of the time. COVER scales the added light to match.
    for x, y, rr, gg, bb, _ in layers[1]:
        c, r = int(x / cu), int((1 - y) / ru)
        if 0 <= c < W and 0 <= r < rows:
            cell = col[r][c]
            cell[0] += rr * COVER
            cell[1] += gg * COVER
            cell[2] += bb * COVER
    for x, y, rr, gg, bb, size in layers[2]:
        rad = size / 2
        r0, r1 = max(0, int((1 - y - rad) / ru)), min(rows, int((1 - y + rad) / ru) + 1)
        c0, c1 = max(0, int((x - rad) / cu)), min(W, int((x + rad) / cu) + 1)
        for r in range(r0, r1):
            cy = 1 - (r + 0.5) * ru
            for c in range(c0, c1):
                d = math.hypot((c + 0.5) * cu - x, cy - y) / rad
                if d < 1:
                    f = (1 - d) ** 2
                    cell = col[r][c]
                    cell[0] += rr * f
                    cell[1] += gg * f
                    cell[2] += bb * f

    # ---- glyph from the brightest channel, colour normalised the same way as the page's ASCII pass
    chars, colours = [], []
    n = len(RAMP)
    for row in col:
        crow, ccol = [], []
        for rr, gg, bb in row:
            lum = max(rr, gg, bb)
            idx = int(min(0.999, max(0.0, lum ** 0.75 * 1.1 if lum > 0 else 0.0)) * n)
            crow.append(RAMP[idx])
            k = (0.45 + 0.75 * lum) / max(lum, 1e-3)
            ccol.append((min(255, max(0, int(rr * k * 255))), min(255, max(0, int(gg * k * 255))), min(255, max(0, int(bb * k * 255)))))
        chars.append(crow)
        colours.append(ccol)
    return chars, colours, falling


def status_lines(sim, rain, W, paused, last_poke):
    parts = status_parts(sim, rain)
    full = " · ".join(parts)
    extra = "t %.1fs%s%s · W weather · D time · click · Space R Q" % (
        sim.t, " · paused" if paused else "", (" · " + last_poke) if last_poke else "")
    if len(full) <= W:
        lines = [full, extra]
    else:
        lines = [" · ".join(parts[:4]), " · ".join(parts[4:]) + " · " + extra]
    return [(" " + s)[:W].ljust(W) for s in lines]


def to_ansi(ch, co, lines):
    out = ["\x1b[H", "\x1b[48;2;%d;%d;%dm" % BG, "\x1b[38;2;%d;%d;%dm" % HUD]
    for s in lines:
        out.append(s + "\r\n")
    last = None
    for k, (crow, ccol) in enumerate(zip(ch, co)):
        for s, rgb in zip(crow, ccol):
            if rgb != last:
                out.append("\x1b[38;2;%d;%d;%dm" % rgb)
                last = rgb
            out.append(s)
        if k < len(ch) - 1:
            out.append("\r\n")
    return "".join(out)


_pending = ""   # unfinished escape sequence carried over to the next read


def read_keys(fd):
    """Return keys pressed since the last frame: names, plus ("mouse", b, x, y, down) for SGR mouse events."""
    global _pending
    fresh = ""
    while select.select([fd], [], [], 0)[0]:
        chunk = os.read(fd, 64)
        if not chunk:
            break
        fresh += chunk.decode(errors="ignore")
    data, _pending = _pending + fresh, ""
    keys, i = [], 0
    while i < len(data):
        if data[i] == "\x1b":
            if data[i + 1:i + 2] in ("[", "O") and data[i + 2:i + 3] in ("A", "B", "C", "D"):
                i += 3                                   # arrow keys do nothing here
                continue
            m = MOUSE_RE.match(data, i)
            if m:
                keys.append(("mouse", int(m[1]), int(m[2]), int(m[3]), m[4] == "M"))
                i = m.end()
                continue
            if fresh and ESC_PREFIX_RE.fullmatch(data, i):   # split mid-sequence: finish it next frame
                _pending = data[i:]
                break
            if data.startswith("\x1b[<", i):   # malformed mouse report: skip it, never treat it as Esc
                i += 3
                continue
            keys.append("esc")
        else:
            keys.append(data[i].lower())
        i += 1
    return keys


def parse_args(argv):
    ap = argparse.ArgumentParser(description="ASCII lighthouse in a storm for the terminal.")
    ap.add_argument("--at", type=float, metavar="T", help="print one plain-text frame at T seconds and exit")
    ap.add_argument("--weather", choices=WEATHERS, default="storm")
    ap.add_argument("--time", choices=TIMES, default="night")
    return ap.parse_args(argv)


def scene_size():
    W, H = shutil.get_terminal_size((100, 40))
    return W, H - STATUS_ROWS               # the top rows are the status lines


def main():
    args = parse_args(sys.argv[1:])
    weather, time_mode = args.weather, args.time

    def new_sim(W, rows):
        return make_sim(weather, time_mode, W / (rows * 2))   # a terminal cell is about twice as tall as it is wide

    if args.at is not None:
        W, rows = scene_size()
        if W < MIN_W or rows < MIN_H - STATUS_ROWS:
            print("Make the terminal at least %dx%d." % (MIN_W, MIN_H))
            return
        sim = new_sim(W, rows)
        while sim.t + 1e-9 < args.at:
            step_sim(sim, min(1 / 30, args.at - sim.t))
        ch, _, falling = render(sim, Canvas(W, rows, sim.A))
        print("\n".join(s.rstrip() for s in status_lines(sim, falling, W, False, "")))
        print("\n".join("".join(r).rstrip() for r in ch))
        return

    out = sys.stdout
    fd = sys.stdin.fileno()
    old = None
    if termios and sys.stdin.isatty():
        old = termios.tcgetattr(fd)
        tty.setcbreak(fd)
    out.write("\x1b[?1049h\x1b[?25l\x1b[48;2;%d;%d;%dm\x1b[2J" % BG + (MOUSE_ON if old else ""))
    sim, cv, size, paused, last_poke = None, None, None, False, ""
    last = time.monotonic()
    try:
        while True:
            now = time.monotonic()
            dt, last = min(0.1, now - last), now
            W, rows = scene_size()
            if (W, rows) != size:
                size = (W, rows)
                out.write("\x1b[2J")
                if W >= MIN_W and rows >= MIN_H - STATUS_ROWS:
                    sim = new_sim(W, rows)
                    cv = Canvas(W, rows, sim.A)
                    last = time.monotonic()        # building the canvas is not scene time
                else:
                    sim = None
            for k in read_keys(fd) if old else []:
                if isinstance(k, tuple):
                    _, b, x, y, down = k
                    r = y - 1 - STATUS_ROWS
                    if down and not b & 64 and not b & 3 and sim and r >= 0:   # left button press; wheel ignored
                        last_poke = poke(sim, (x - 0.5) * cv.cu, 1 - (r + 0.5) * cv.ru)
                    continue
                if k in ("q", "esc"):
                    return
                if not sim:
                    continue
                if k == " ":
                    paused = not paused
                elif k == "r":
                    sim, last_poke = new_sim(W, rows), ""
                elif k == "w":
                    weather = WEATHERS[(WEATHERS.index(weather) + 1) % len(WEATHERS)]
                    sim.weather = weather
                elif k == "d":
                    time_mode = TIMES[(TIMES.index(time_mode) + 1) % len(TIMES)]
                    sim.time_mode = time_mode
            if not sim:
                out.write("\x1b[H\x1b[38;2;255;255;255mMake the terminal at least %dx%d." % (MIN_W, MIN_H))
                out.flush()
                time.sleep(0.3)
                continue
            if not paused:
                step_sim(sim, dt)
            ch, co, falling = render(sim, cv)
            out.write(to_ansi(ch, co, status_lines(sim, falling, W, paused, last_poke)))
            out.flush()
            time.sleep(max(0.0, 1 / FPS - (time.monotonic() - now)))
    except KeyboardInterrupt:
        pass
    finally:
        if old:
            termios.tcsetattr(fd, termios.TCSADRAIN, old)
        out.write((MOUSE_OFF if old else "") + "\x1b[0m\x1b[2J\x1b[?25h\x1b[?1049l")
        out.flush()


if __name__ == "__main__":
    main()
