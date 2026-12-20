#!/usr/bin/env python3
"""Deny Everything: The Cat on the Keyboard.

A calico cat sits on a keyboard, one paw still frozen on the glowing ENTER
key, the other raised in protest. The monitor behind her reads:
EMAIL SENT / "I QUIT, DAVE." / asdf;lkj;;;;  -- signed, apparently, by a cat.
Her huge innocent eyes stare straight at the viewer. She denies everything.

Pure standard library: hand-written rasterizer (2x supersampling) + PNG
encoder. Deterministic output.
"""
import math
import os
import random
import struct
import zlib

SS = 2                 # supersampling factor
W = H = 1024
CW = CH = W * SS       # canvas size

# ---------------------------------------------------------------- canvas ---
canvas = bytearray(CW * CH * 3)


def _clip(v, lo, hi):
    return lo if v < lo else hi if v > hi else v


def hline(y, x0, x1, col, alpha=255):
    """Horizontal span at canvas row y (canvas coords)."""
    if y < 0 or y >= CH:
        return
    x0 = _clip(x0, 0, CW - 1)
    x1 = _clip(x1, 0, CW - 1)
    if x1 < x0:
        return
    i = (y * CW + x0) * 3
    n = x1 - x0 + 1
    if alpha >= 255:
        canvas[i:i + n * 3] = bytes(col) * n
    else:
        a = alpha / 255.0
        ia = 1.0 - a
        r, g, b = col
        for k in range(i, i + n * 3, 3):
            canvas[k] = int(canvas[k] * ia + r * a)
            canvas[k + 1] = int(canvas[k + 1] * ia + g * a)
            canvas[k + 2] = int(canvas[k + 2] * ia + b * a)


def rect(x, y, w, h, col, alpha=255):
    x0, y0 = int(x * SS), int(y * SS)
    x1, y1 = int((x + w) * SS) - 1, int((y + h) * SS) - 1
    for yy in range(max(0, y0), min(CH - 1, y1) + 1):
        hline(yy, x0, x1, col, alpha)


def ellipse(cx, cy, rx, ry, col, alpha=255):
    cx, cy, rx, ry = cx * SS, cy * SS, rx * SS, ry * SS
    y0, y1 = int(cy - ry), int(cy + ry)
    for yy in range(max(0, y0), min(CH - 1, y1) + 1):
        t = (yy - cy) / ry if ry else 0.0
        if abs(t) > 1:
            continue
        dx = rx * math.sqrt(1.0 - t * t)
        hline(yy, int(cx - dx), int(cx + dx), col, alpha)


def circle(cx, cy, r, col, alpha=255):
    ellipse(cx, cy, r, r, col, alpha)


def polygon(pts, col, alpha=255):
    """Scanline polygon fill; pts in image coords."""
    p = [(x * SS, y * SS) for x, y in pts]
    ys = [q[1] for q in p]
    y0, y1 = int(min(ys)), int(max(ys))
    n = len(p)
    for yy in range(max(0, y0), min(CH - 1, y1) + 1):
        nodes = []
        for i in range(n):
            x1, yy1 = p[i]
            x2, yy2 = p[(i + 1) % n]
            if (yy1 <= yy < yy2) or (yy2 <= yy < yy1):
                nodes.append(x1 + (yy - yy1) / (yy2 - yy1) * (x2 - x1))
        nodes.sort()
        for i in range(0, len(nodes) - 1, 2):
            hline(yy, int(nodes[i]), int(nodes[i + 1]), col, alpha)


def rrect(x, y, w, h, r, col, alpha=255):
    """Rounded rectangle via SDF over its bounding box."""
    x0, y0 = int(x * SS), int(y * SS)
    x1, y1 = int((x + w) * SS), int((y + h) * SS)
    cx, cy = (x + w / 2) * SS, (y + h / 2) * SS
    hx, hy, rr = w / 2 * SS, h / 2 * SS, r * SS
    for yy in range(max(0, y0), min(CH - 1, y1 - 1) + 1):
        dy = abs(yy - cy) - (hy - rr)
        if dy <= 0:
            dx = hx
        elif dy >= rr:
            continue
        else:
            dx = (hx - rr) + math.sqrt(rr * rr - dy * dy)
        hline(yy, int(cx - dx), int(cx + dx), col, alpha)


def line(x1, y1, x2, y2, width, col, alpha=255):
    """Thick line: stamp circles along the segment."""
    dist = math.hypot(x2 - x1, y2 - y1)
    steps = max(1, int(dist / max(1.0, width * 0.35)))
    for i in range(steps + 1):
        t = i / steps
        circle(x1 + (x2 - x1) * t, y1 + (y2 - y1) * t, width / 2, col, alpha)


def arc(cx, cy, rx, ry, a0, a1, width, col, alpha=255):
    steps = max(8, int(abs(a1 - a0) * max(rx, ry) / 4))
    prev = None
    for i in range(steps + 1):
        a = a0 + (a1 - a0) * i / steps
        pt = (cx + rx * math.cos(a), cy + ry * math.sin(a))
        if prev:
            line(prev[0], prev[1], pt[0], pt[1], width, col, alpha)
        prev = pt


def soft_shadow(cx, cy, rx, ry, strength=90):
    for i in range(6, 0, -1):
        ellipse(cx, cy, rx * (0.72 + 0.07 * i), ry * (0.72 + 0.07 * i),
                (18, 10, 6), alpha=int(strength / 6))


def glow(cx, cy, r, col, strength=70):
    for i in range(8, 0, -1):
        circle(cx, cy, r * i / 8, col, alpha=int(strength / 8))


def gradient(col_top, col_bot, y_start=0, y_end=H):
    for yy in range(int(y_start * SS), int(y_end * SS)):
        t = (yy / SS - y_start) / max(1, (y_end - y_start))
        col = tuple(int(col_top[i] + (col_bot[i] - col_top[i]) * t)
                    for i in range(3))
        hline(yy, 0, CW - 1, col)


def lerp(c1, c2, t):
    return tuple(int(c1[i] + (c2[i] - c1[i]) * t) for i in range(3))


# ------------------------------------------------------------------ font ---
# 5x7 bitmap glyphs, rows top->bottom, '#' = ink.
FONT = {
    'A': ".###./#...#/#...#/#####/#...#/#...#/#...#",
    'B': "####./#...#/#...#/####./#...#/#...#/####.",
    'C': ".####/#..../#..../#..../#..../#..../.####",
    'D': "###../#..#./#...#/#...#/#...#/#..#./###..",
    'E': "#####/#..../#..../####./#..../#..../#####",
    'F': "#####/#..../#..../####./#..../#..../#....",
    'G': ".####/#..../#..../#.###/#...#/#...#/.###.",
    'H': "#...#/#...#/#...#/#####/#...#/#...#/#...#",
    'I': ".###./..#../..#../..#../..#../..#../.###.",
    'J': "..###/...#./...#./...#./...#./#..#./.##..",
    'K': "#...#/#..#./#.#../##.../#.#../#..#./#...#",
    'L': "#..../#..../#..../#..../#..../#..../#####",
    'M': "#...#/##.##/#.#.#/#.#.#/#...#/#...#/#...#",
    'N': "#...#/##..#/#.#.#/#..##/#...#/#...#/#...#",
    'O': ".###./#...#/#...#/#...#/#...#/#...#/.###.",
    'P': "####./#...#/#...#/####./#..../#..../#....",
    'Q': ".###./#...#/#...#/#...#/#.#.#/#..#./.##.#",
    'R': "####./#...#/#...#/####./#.#../#..#./#...#",
    'S': ".####/#..../#..../.###./....#/....#/####.",
    'T': "#####/..#../..#../..#../..#../..#../..#..",
    'U': "#...#/#...#/#...#/#...#/#...#/#...#/.###.",
    'V': "#...#/#...#/#...#/#...#/#...#/.#.#./..#..",
    'W': "#...#/#...#/#...#/#.#.#/#.#.#/##.##/#...#",
    'X': "#...#/.#.#./..#../..#../..#../.#.#./#...#",
    'Y': "#...#/#...#/.#.#./..#../..#../..#../..#..",
    'Z': "#####/....#/...#./..#../.#.../#..../#####",
    '0': ".###./#..##/#.#.#/##..#/#...#/#...#/.###.",
    '1': "..#../.##../..#../..#../..#../..#../.###.",
    '2': ".###./#...#/....#/...#./..#../.#.../#####",
    '3': "#####/...#./..#../...#./....#/#...#/.###.",
    '4': "...#./..##./.#.#./#..#./#####/...#./...#.",
    '5': "#####/#..../####./....#/....#/#...#/.###.",
    '6': "..#../.#.../#..../####./#...#/#...#/.###.",
    '7': "#####/....#/...#./..#../..#../..#../..#..",
    '8': ".###./#...#/#...#/.###./#...#/#...#/.###.",
    '9': ".###./#...#/#...#/.####/....#/...#./..#..",
    ' ': "...../...../...../...../...../...../.....",
    '.': "...../...../...../...../...../.##../.##..",
    ',': "...../...../...../...../.##../.##../.#...",
    ':': "...../.##../.##../...../.##../.##../.....",
    ';': "...../.##../.##../...../.##../.##../.#...",
    '!': "..#../..#../..#../..#../..#../...../..#..",
    '?': ".###./#...#/....#/...#./..#../...../..#..",
    "'": "..#../..#../.#.../...../...../...../.....",
    '"': ".#.#./.#.#./.#.#./...../...../...../.....",
    '-': "...../...../...../#####/...../...../.....",
    '(': "...#./..#../.#.../#..../#..../..#../...#.",
    ')': ".#.../..#../...#./....#/....#/..#../.#...",
    '[': ".####/.#.../.#.../.#.../.#.../.#.../.####",
    ']': "####./...#./...#./...#./...#./...#./####.",
    '/': "....#/....#/...#./..#../.#.../#..../#....",
    '+': "...../..#../..#../#####/..#../..#../.....",
    '=': "...../...../#####/...../#####/...../.....",
    '_': "...../...../...../...../...../...../#####",
    '>': "#..../.#.../..#../...#./..#../.#.../#....",
    '<': "....#/...#./..#../.#.../..#../...#./....#",
    '@': ".###./#...#/#.###/#.#.#/#.###/#..../.###.",
    '*': "...../#.#.#/.###./#####/.###./#.#.#/.....",
}


def text_width(s, scale, spacing=1):
    return len(s) * (5 + spacing) * scale - spacing * scale


def draw_text(s, x, y, scale, col, alpha=255, spacing=1, bold=False):
    """Draw text with top-left at (x, y); glyph cell is 5x7 * scale."""
    cx = x
    for ch in s.upper():
        glyph = FONT.get(ch, FONT['?']).split('/')
        for row_i, row in enumerate(glyph):
            for col_i, px in enumerate(row):
                if px == '#':
                    rect(cx + col_i * scale, y + row_i * scale,
                         scale * (1.35 if bold else 1.02), scale * 1.02,
                         col, alpha)
        cx += (5 + spacing) * scale
    return cx


def draw_text_centered(s, cx, y, scale, col, alpha=255, spacing=1,
                       bold=False):
    draw_text(s, cx - text_width(s, scale, spacing) / 2, y, scale, col,
              alpha, spacing, bold)


# ----------------------------------------------------------------- scene ---
rng = random.Random(20261220)

# Room: warm wall, lamplight from upper right, desk below.
gradient((58, 44, 34), (96, 66, 42), 0, 700)
gradient((122, 82, 50), (84, 54, 32), 700, H)
rect(0, 696, W, 6, (140, 98, 60))
for i in range(26):  # wall picture-frame silhouettes / shelf shadows
    x = rng.uniform(0, W)
    rect(x, rng.uniform(0, 640), rng.uniform(2, 5), rng.uniform(30, 90),
         (70, 52, 38), alpha=60)
glow(905, 95, 260, (255, 196, 110), strength=64)
circle(905, 78, 34, (255, 214, 140))
polygon([(862, 30), (948, 30), (972, 96), (838, 96)], (214, 138, 66))
rect(900, 0, 9, 34, (60, 42, 28))
# Clock: 3:47 a.m. energy.
circle(118, 118, 52, (238, 228, 210))
circle(118, 118, 52, (0, 0, 0), alpha=0)
arc(118, 118, 50, 50, 0, math.tau, 7, (52, 38, 28))
for k in range(12):
    a = k * math.tau / 12
    line(118 + 40 * math.cos(a), 118 + 40 * math.sin(a),
         118 + 46 * math.cos(a), 118 + 46 * math.sin(a), 4, (52, 38, 28))
line(118, 118, 118 + 24 * math.cos(-1.15), 118 + 24 * math.sin(-1.15),
     7, (40, 30, 24))
line(118, 118, 118 + 36 * math.cos(2.55), 118 + 36 * math.sin(2.55),
     5, (40, 30, 24))
circle(118, 118, 6, (196, 60, 48))

# ------------------------------------------------------------- monitor ---
soft_shadow(392, 712, 330, 34, 110)
rrect(58, 66, 668, 452, 22, (28, 30, 38))            # bezel
rrect(58, 66, 668, 452, 22, (255, 255, 255), alpha=14)
rrect(80, 88, 624, 408, 12, (246, 244, 238))          # screen
# mail window chrome
rrect(80, 88, 624, 52, 12, (52, 58, 74))
rect(80, 122, 624, 18, (52, 58, 74))
for i, c in enumerate([(238, 96, 84), (246, 190, 82), (110, 204, 120)]):
    circle(112 + i * 34, 114, 11, c)
draw_text("MAIL - SENT", 228, 100, 4.2, (232, 236, 244), bold=True)
# red banner
rrect(104, 160, 576, 62, 10, (206, 48, 42))
draw_text_centered("EMAIL SENT", 392, 172, 6.4, (255, 246, 238), bold=True)
draw_text("TO: BOSS", 112, 240, 4.6, (90, 96, 110), bold=True)
draw_text("3:47 AM", 560, 240, 4.6, (150, 156, 168), bold=True)
line(108, 288, 676, 288, 3, (214, 216, 222))
# the message itself -- huge, thumbnail-readable, kept clear of the cat
draw_text("I QUIT,", 104, 286, 8.6, (30, 32, 44), bold=True)
draw_text("DAVE.", 104, 360, 10.0, (30, 32, 44), bold=True)
# gibberish sign-off, only a cat could type it
draw_text("ASDF;LKJ;;;;", 108, 446, 4.2, (120, 126, 140), bold=True)
rect(408, 444, 14, 32, (206, 48, 42))                 # blinking cursor block
# monitor stand
polygon([(356, 518), (428, 518), (448, 690), (336, 690)], (34, 36, 44))
rrect(282, 682, 220, 22, 10, (34, 36, 44))
# sticky note stuck on the monitor's top-left corner -- ignored, obviously
polygon([(48, 30), (182, 16), (194, 140), (60, 154)], (250, 216, 92))
polygon([(48, 30), (182, 16), (194, 140), (60, 154)], (0, 0, 0), alpha=8)
draw_text_centered("DO NOT", 122, 54, 3.8, (90, 66, 20), bold=True)
draw_text_centered("TOUCH!", 122, 88, 3.8, (196, 48, 40), bold=True)

# desk props: Dave's mug, papers, mouse
soft_shadow(150, 742, 90, 18, 90)
rrect(96, 648, 104, 96, 12, (64, 110, 150))
arc(212, 696, 26, 34, -1.2, 1.2, 13, (64, 110, 150))
draw_text_centered("DAVE", 148, 682, 4.4, (255, 255, 255), bold=True)
ellipse(148, 652, 46, 10, (74, 48, 30))
polygon([(238, 700), (420, 678), (446, 758), (262, 782)], (240, 236, 226))
polygon([(252, 716), (404, 698), (420, 752), (268, 770)], (226, 220, 206))
for i in range(4):
    line(282, 720 + i * 12, 386 - i * 14, 708 + i * 12, 4, (170, 168, 160))
soft_shadow(884, 756, 76, 16, 90)
ellipse(884, 724, 58, 40, (40, 42, 52))
ellipse(884, 716, 50, 32, (58, 62, 76))
line(884, 688, 884, 716, 5, (30, 32, 40))
circle(884, 700, 7, (206, 48, 42))

# ------------------------------------------------------------ keyboard ---
soft_shadow(512, 986, 470, 30, 130)
polygon([(66, 800), (958, 800), (992, 972), (32, 972)], (36, 38, 48))
polygon([(66, 800), (958, 800), (966, 836), (58, 836)], (58, 62, 76))
KEY_ROWS = ["1234567890", "QWERTYUIOP", "ASDFGHJKL", "ZXCVBNM"]
for r, row in enumerate(KEY_ROWS):
    y = 812 + r * 38
    x_start = 96 + r * 22
    for c, ch in enumerate(row):
        x = x_start + c * 74
        if x > 800:
            continue
        rrect(x, y, 64, 30, 7, (74, 80, 96))
        rrect(x, y, 64, 12, 7, (96, 104, 124))
        draw_text_centered(ch, x + 32, y + 7, 2.6, (214, 220, 232), bold=True)
# spacebar + the fateful ENTER key, glowing red under her paw
rrect(300, 928, 330, 32, 9, (74, 80, 96))
rrect(300, 928, 330, 13, 9, (96, 104, 124))
glow(812, 900, 110, (255, 70, 50), strength=90)
rrect(692, 876, 240, 60, 12, (216, 52, 44))
rrect(692, 876, 240, 22, 12, (240, 92, 76))
rrect(824, 928, 104, 32, 9, (74, 80, 96))
draw_text_centered("SHIFT", 876, 936, 2.8, (214, 220, 232), bold=True)

# ----------------------------------------------------------------- cat ---
# Calico: cream base, ginger + charcoal patches. Sitting ON the keyboard,
# body centre-right, huge head, eyes locked on the viewer.
CREAM = (246, 234, 216)
CREAM_SH = (226, 208, 182)
GINGER = (232, 138, 62)
GINGER_D = (204, 108, 44)
CHAR = (62, 58, 62)
PINK = (244, 150, 158)

soft_shadow(618, 952, 300, 36, 120)
# tail curling round the front, striped
arc(452, 906, 150, 58, 2.6, 5.6, 46, GINGER)
arc(452, 906, 150, 58, 2.6, 5.6, 46, (0, 0, 0), alpha=10)
for t in (0.15, 0.38, 0.62, 0.85):
    a = 2.6 + 3.0 * t
    tx, ty = 452 + 150 * math.cos(a), 906 + 58 * math.sin(a)
    line(tx - 8, ty - 20, tx + 8, ty + 20, 13, GINGER_D)
circle(322, 856, 27, CREAM)                            # tail tip
# body
ellipse(626, 776, 196, 178, CREAM)
ellipse(626, 776, 196, 178, (0, 0, 0), alpha=6)
ellipse(540, 700, 108, 118, GINGER)                    # ginger saddle patch
ellipse(724, 726, 96, 112, CHAR)                       # charcoal patch
ellipse(626, 830, 128, 112, (252, 246, 234))           # pale belly
# haunches / back feet on keys
ellipse(452, 902, 92, 52, CREAM)
ellipse(452, 902, 92, 52, (0, 0, 0), alpha=8)
for i in range(3):
    line(398 + i * 34, 884, 398 + i * 34, 912, 5, CREAM_SH)
# raised "who, me?" paw (viewer right), pads showing
line(756, 742, 884, 612, 74, CREAM)
line(756, 742, 884, 612, 74, (0, 0, 0), alpha=8)
ellipse(898, 596, 56, 64, CREAM)
ellipse(898, 610, 30, 34, PINK)                        # main pad
for dx, dy in [(-38, -34), (-13, -48), (14, -48), (38, -32)]:
    ellipse(898 + dx, 596 + dy, 13, 17, PINK)          # toe beans
arc(898, 596, 56, 64, 0, math.tau, 4, CREAM_SH)
# guilty front leg down to ENTER
line(668, 800, 822, 894, 70, CREAM)
ellipse(706, 824, 44, 58, GINGER)                      # ginger forearm patch
# ears (behind head)
polygon([(468, 428), (452, 262), (592, 356)], CHAR)
polygon([(486, 402), (478, 300), (562, 362)], PINK)
polygon([(786, 356), (902, 258), (884, 432)], GINGER)
polygon([(792, 362), (874, 298), (862, 404)], PINK)
# head -- big, close-up, thumbnail-first
ellipse(676, 508, 224, 196, CREAM)
ellipse(540, 416, 118, 96, CHAR)                       # charcoal cap patch
ellipse(824, 430, 104, 104, GINGER)                    # ginger patch
ellipse(676, 600, 150, 104, (252, 246, 234))           # muzzle / chin blaze
ellipse(676, 352, 86, 58, CREAM)                       # cream forehead blaze
# fur strokes (deterministic, short + subtle so they read as fur, not spines)
for _ in range(110):
    a = rng.uniform(0, math.tau)
    rr = rng.uniform(0.94, 1.0)
    fx, fy = 676 + 224 * rr * math.cos(a), 508 + 196 * rr * math.sin(a)
    if fy > 640:
        continue
    ln = rng.uniform(7, 15)
    col = rng.choice([CREAM_SH, (240, 226, 204)])
    line(fx, fy, fx + ln * math.cos(a), fy + ln * math.sin(a), 3.0, col)
for _ in range(80):
    a = rng.uniform(0, math.tau)
    rr = rng.uniform(0.94, 1.0)
    fx, fy = 626 + 196 * rr * math.cos(a), 776 + 178 * rr * math.sin(a)
    ln = rng.uniform(7, 14)
    line(fx, fy, fx + ln * math.cos(a), fy + ln * math.sin(a), 3.0,
         CREAM_SH)
# forehead tabby marks
for dx in (-46, 0, 46):
    line(676 + dx, 330, 676 + dx * 1.15, 386, 9, (198, 172, 140), alpha=170)
# HUGE innocent eyes, locked on viewer, brows raised
for ex in (588, 764):
    ellipse(ex, 500, 58, 66, (255, 255, 255))
    ellipse(ex, 504, 46, 56, (74, 158, 92))            # green iris
    ellipse(ex, 504, 46, 56, (0, 0, 0), alpha=10)
    ellipse(ex, 506, 21, 34, (24, 22, 26))             # dilated pupil
    circle(ex - 16, 478, 13, (255, 255, 255))          # catchlights
    circle(ex + 14, 528, 7, (255, 255, 255), alpha=220)
    arc(ex, 500, 58, 66, math.pi * 1.08, math.pi * 1.92, 7, (90, 70, 54))
    arc(ex, 448, 52, 26, math.pi * 1.15, math.pi * 1.85, 8, (150, 122, 94))
# nose + tiny "o" mouth of pure innocence
polygon([(652, 596), (700, 596), (676, 622)], (232, 110, 124))
line(676, 622, 676, 636, 5, (150, 96, 96))
ellipse(676, 656, 17, 20, (120, 66, 66))
ellipse(676, 650, 10, 9, (226, 140, 140))
# whiskers
for side in (-1, 1):
    for i, dy in enumerate((-16, 2, 20)):
        line(676 + side * 92, 606 + dy,
             676 + side * (268 - i * 18), 588 + dy * 2.1, 4.5,
             (255, 252, 246), alpha=215)
# cheek blush of the falsely accused
ellipse(520, 596, 42, 24, PINK, alpha=70)
ellipse(832, 596, 42, 24, PINK, alpha=70)
# collar + tag: the suspect has a name
arc(676, 672, 150, 74, 0.25, math.pi - 0.25, 26, (206, 48, 42))
circle(676, 742, 30, (246, 196, 84))
arc(676, 742, 30, 30, 0, math.tau, 4, (196, 148, 52))
draw_text_centered("MISO", 676, 730, 3.4, (120, 84, 24), bold=True)
# guilty paw ON the ENTER key, toes spread, key pressed down
ellipse(840, 902, 62, 38, CREAM)
for i, dx in enumerate((-44, -16, 14, 42)):
    ellipse(840 + dx, 876 - (6 if i in (1, 2) else 0), 17, 22, CREAM)
    line(840 + dx, 864, 840 + dx, 880, 4, CREAM_SH)
ellipse(840, 902, 62, 38, (255, 90, 60), alpha=30)     # red key glow on fur
# label chip naming the crime scene, arrow down at the paw
polygon([(884, 828), (916, 828), (900, 862)], (206, 48, 42))
rrect(796, 766, 196, 64, 14, (206, 48, 42))
rrect(796, 766, 196, 24, 14, (232, 84, 70))
draw_text_centered("ENTER!", 894, 782, 5.6, (255, 244, 236), bold=True)
# motion ticks: the key just went down
for dx, dy in [(-108, -44), (-122, 2), (112, -40), (124, 6)]:
    line(796 + dx, 884 + dy, 796 + dx * 1.28, 884 + dy * 1.28, 7,
         (255, 214, 120))
# sweat drop of denial
polygon([(908, 392), (884, 444), (932, 444)], (140, 206, 246))
circle(908, 446, 24, (140, 206, 246))
circle(898, 438, 8, (230, 248, 255))

# thin warm frame instead of a heavy vignette (keeps corners from going muddy)
for i, a in enumerate((46, 30, 16)):
    rect(0, i * 7, W, 7, (30, 20, 12), alpha=a)
    rect(0, H - (i + 1) * 7, W, 7, (30, 20, 12), alpha=a)
    rect(i * 7, 0, 7, H, (30, 20, 12), alpha=a)
    rect(W - (i + 1) * 7, 0, 7, H, (30, 20, 12), alpha=a)

# ------------------------------------------------------------ PNG out ----
def downscale():
    out = bytearray(W * H * 3)
    src = canvas
    stride = CW * 3
    for y in range(H):
        r0 = (2 * y) * stride
        r1 = r0 + stride
        o = y * W * 3
        for x in range(W):
            i0 = r0 + x * 6
            i1 = r1 + x * 6
            out[o] = (src[i0] + src[i0 + 3] + src[i1] + src[i1 + 3]) >> 2
            out[o + 1] = (src[i0 + 1] + src[i0 + 4] + src[i1 + 1]
                          + src[i1 + 4]) >> 2
            out[o + 2] = (src[i0 + 2] + src[i0 + 5] + src[i1 + 2]
                          + src[i1 + 5]) >> 2
            o += 3
    return bytes(out)


def png_bytes(rgb):
    raw = bytearray()
    row = W * 3
    for y in range(H):
        raw.append(0)
        raw += rgb[y * row:(y + 1) * row]

    def chunk(tag, data):
        c = struct.pack(">I", len(data)) + tag + data
        return c + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    ihdr = struct.pack(">IIBBBBB", W, H, 8, 2, 0, 0, 0)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr)
            + chunk(b"IDAT", zlib.compress(bytes(raw), 6))
            + chunk(b"IEND", b""))


def main():
    out_dir = os.environ.get("MAKEFUN_OUTPUT_DIR") or os.path.join(
        os.path.dirname(os.path.abspath(__file__)), "output")
    os.makedirs(out_dir, exist_ok=True)
    path = os.path.join(out_dir, "entry.png")
    with open(path, "wb") as fh:
        fh.write(png_bytes(downscale()))
    os.chmod(path, 0o644)
    print(path)


if __name__ == "__main__":
    main()
