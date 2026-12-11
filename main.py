#!/usr/bin/env python3
"""One Image: The Fridge at 3 A.M.

Pure standard library. Hand-coded vector-style illustration rendered at 2x
and box-downsampled for anti-aliasing: inside a dark fridge at 3 a.m. the
leftovers are running a secret poker game, gambling with peas, while the
milk carton stands guard with a flashlight. Writes a deterministic
1024x1024 PNG to $MAKEFUN_OUTPUT_DIR/entry.png (default /output/entry.png).
"""

import math
import os
import struct
import zlib

SS = 2                      # supersample factor
W = H = 1024
SW = SH = W * SS

INK = (26, 22, 38)          # cartoon outline


def C(hexs):
    return tuple(int(hexs[i:i + 2], 16) for i in (0, 2, 4))


class Canvas:
    def __init__(self):
        self.px = bytearray(SW * SH * 3)
        self._tables = {}

    # -- low level ------------------------------------------------------
    def _blend_tables(self, color, alpha):
        key = (color, alpha)
        t = self._tables.get(key)
        if t is None:
            a = alpha / 255.0
            t = tuple(bytes(min(255, int(v * (1 - a) + color[ch] * a + 0.5))
                            for v in range(256)) for ch in range(3))
            self._tables[key] = t
        return t

    def span(self, x0, x1, y, color, alpha=255):
        """Fill horizontal span [x0, x1) on row y (supersampled coords)."""
        if y < 0 or y >= SH:
            return
        x0 = max(0, int(x0)); x1 = min(SW, int(x1))
        if x1 <= x0:
            return
        i0 = (y * SW + x0) * 3
        i1 = (y * SW + x1) * 3
        if alpha >= 255:
            self.px[i0:i1] = bytes(color) * (x1 - x0)
        elif alpha > 0:
            t = self._blend_tables(color, alpha)
            seg = bytes(self.px[i0:i1])
            out = bytearray(len(seg))
            out[0::3] = seg[0::3].translate(t[0])
            out[1::3] = seg[1::3].translate(t[1])
            out[2::3] = seg[2::3].translate(t[2])
            self.px[i0:i1] = out

    # -- shapes (coords in 1024 space) ----------------------------------
    def rect(self, x, y, w, h, color, alpha=255):
        for yy in range(int(y * SS), int((y + h) * SS)):
            self.span(x * SS, (x + w) * SS, yy, color, alpha)

    def rrect(self, x, y, w, h, r, color, alpha=255):
        self.ellipse(x + r, y + r, r, r, color, alpha)
        self.ellipse(x + w - r, y + r, r, r, color, alpha)
        self.ellipse(x + r, y + h - r, r, r, color, alpha)
        self.ellipse(x + w - r, y + h - r, r, r, color, alpha)
        self.rect(x + r, y, w - 2 * r, h, color, alpha)
        self.rect(x, y + r, w, h - 2 * r, color, alpha)

    def ellipse(self, cx, cy, rx, ry, color, alpha=255):
        y0 = int((cy - ry) * SS); y1 = int((cy + ry) * SS)
        for yy in range(y0, y1 + 1):
            t = ((yy / SS) - cy) / ry
            if abs(t) >= 1:
                continue
            dx = rx * math.sqrt(1 - t * t)
            self.span((cx - dx) * SS, (cx + dx) * SS, yy, color, alpha)

    def poly(self, pts, color, alpha=255):
        ys = [p[1] for p in pts]
        y0 = int(min(ys) * SS); y1 = int(max(ys) * SS)
        n = len(pts)
        for yy in range(y0, y1 + 1):
            y = yy / SS
            xs = []
            for i in range(n):
                x1, y1p = pts[i]; x2, y2p = pts[(i + 1) % n]
                if (y1p <= y < y2p) or (y2p <= y < y1p):
                    xs.append(x1 + (y - y1p) * (x2 - x1) / (y2p - y1p))
            xs.sort()
            for i in range(0, len(xs) - 1, 2):
                self.span(xs[i] * SS, xs[i + 1] * SS, yy, color, alpha)

    def line(self, x0, y0, x1, y1, color, thick=4, alpha=255):
        dx, dy = x1 - x0, y1 - y0
        ln = math.hypot(dx, dy) or 1
        nx, ny = -dy / ln * thick / 2, dx / ln * thick / 2
        self.poly([(x0 + nx, y0 + ny), (x1 + nx, y1 + ny),
                   (x1 - nx, y1 - ny), (x0 - nx, y0 - ny)], color, alpha)
        self.ellipse(x0, y0, thick / 2, thick / 2, color, alpha)
        self.ellipse(x1, y1, thick / 2, thick / 2, color, alpha)

    def polyline(self, pts, color, thick=4, alpha=255, close=False):
        seq = list(pts) + ([pts[0]] if close else [])
        for a, b in zip(seq, seq[1:]):
            self.line(a[0], a[1], b[0], b[1], color, thick, alpha)

    def arc(self, cx, cy, rx, ry, a0, a1, color, thick=4, alpha=255):
        steps = max(8, int(abs(a1 - a0) * max(rx, ry) / 4))
        prev = None
        for i in range(steps + 1):
            a = a0 + (a1 - a0) * i / steps
            p = (cx + rx * math.cos(a), cy + ry * math.sin(a))
            if prev:
                self.line(prev[0], prev[1], p[0], p[1], color, thick, alpha)
            prev = p

    def ellipse_outline(self, cx, cy, rx, ry, color, thick=5, alpha=255):
        self.arc(cx, cy, rx, ry, 0, 2 * math.pi, color, thick, alpha)

    def bezier(self, p0, p1, p2, color, thick=4, alpha=255):
        prev = p0
        for i in range(1, 25):
            t = i / 24
            x = (1 - t) ** 2 * p0[0] + 2 * (1 - t) * t * p1[0] + t * t * p2[0]
            y = (1 - t) ** 2 * p0[1] + 2 * (1 - t) * t * p1[1] + t * t * p2[1]
            self.line(prev[0], prev[1], x, y, color, thick, alpha)
            prev = (x, y)

    def vgrad(self, x, y, w, h, top, bottom):
        for i in range(int(h * SS)):
            t = i / (h * SS)
            col = tuple(int(top[ch] + (bottom[ch] - top[ch]) * t)
                        for ch in range(3))
            self.span(x * SS, (x + w) * SS, int(y * SS) + i, col)

    def glow(self, cx, cy, r, color, alpha):
        for i in range(10, 0, -1):
            self.ellipse(cx, cy, r * i / 10, r * i / 10, color,
                         max(1, alpha // 10))


# ---------------------------------------------------------------------------
# Scene helpers
# ---------------------------------------------------------------------------

def eye(cv, cx, cy, r, look=(0, 0), lid=0.0):
    cv.ellipse(cx, cy, r, r * 1.15, C("ffffff"))
    cv.ellipse_outline(cx, cy, r, r * 1.15, INK, 4)
    px, py = cx + look[0] * r * 0.45, cy + look[1] * r * 0.45
    cv.ellipse(px, py, r * 0.42, r * 0.42, INK)
    cv.ellipse(px - r * 0.15, py - r * 0.15, r * 0.14, r * 0.14, C("ffffff"))
    if lid > 0:  # heavy eyelid for smug / sleepy
        cv.poly([(cx - r, cy - r * 1.2), (cx + r, cy - r * 1.2),
                 (cx + r, cy - r * 1.2 + lid * r * 2),
                 (cx - r, cy - r * 1.2 + lid * r * 2)], C("000000"), 0)


def card(cv, cx, cy, ang, suit):
    """A playing card rotated by ang radians, centred at cx, cy."""
    w, h = 34, 50
    ca, sa = math.cos(ang), math.sin(ang)
    pts = []
    for dx, dy in ((-w, -h), (w, -h), (w, h), (-w, h)):
        pts.append((cx + dx * ca - dy * sa, cy + dx * sa + dy * ca))
    cv.poly([(x + 3, y + 5) for x, y in pts], C("0a1428"), 120)
    cv.poly(pts, C("fdfbf2"))
    cv.polyline(pts, INK, 4, close=True)
    # suit pip: heart-ish (two lobes + triangle) or diamond
    if suit == "heart":
        for dx in (-9, 9):
            cv.ellipse(cx + dx * ca, cy + dx * sa - 6, 10, 10, C("e63950"))
        tri = [(cx - 17 * ca + 2 * sa, cy - 17 * sa - 2 * ca),
               (cx + 17 * ca + 2 * sa, cy + 17 * sa - 2 * ca),
               (cx - 22 * sa, cy + 22 * ca)]
        cv.poly(tri, C("e63950"))
    else:
        dia = [(cx, cy - 20), (cx + 14, cy), (cx, cy + 20), (cx - 14, cy)]
        dia = [(cx + (x - cx) * ca - (y - cy) * sa,
                cy + (x - cx) * sa + (y - cy) * ca) for x, y in dia]
        cv.poly(dia, C("26355e"))


def pea_stack(cv, cx, cy, n, seed=0):
    for i in range(n):
        x = cx + ((i * 37 + seed * 13) % 17) - 8
        y = cy - i * 13
        cv.ellipse(x, y, 17, 14, C("57b83e"))
        cv.ellipse_outline(x, y, 17, 14, C("2c6e1e"), 3)
        cv.ellipse(x - 6, y - 5, 5, 4, C("a8e063"))


def sweat(cv, cx, cy, s=1.0):
    pts = [(cx, cy - 16 * s), (cx + 9 * s, cy + 4 * s), (cx - 9 * s, cy + 4 * s)]
    cv.poly(pts, C("7fd4ff"))
    cv.ellipse(cx, cy + 6 * s, 9 * s, 8 * s, C("7fd4ff"))
    cv.ellipse(cx - 3 * s, cy + 3 * s, 3 * s, 4 * s, C("e8fbff"))


# ---------------------------------------------------------------------------
# The picture
# ---------------------------------------------------------------------------

def build():
    cv = Canvas()

    # --- fridge interior -------------------------------------------------
    cv.vgrad(0, 0, 1024, 1024, C("0d2148"), C("071228"))
    # back panel + side walls (perspective)
    cv.poly([(70, 60), (954, 60), (954, 880), (70, 880)], C("14315f"))
    cv.poly([(0, 0), (70, 60), (70, 880), (0, 1024)], C("0a1a38"))
    cv.poly([(1024, 0), (954, 60), (954, 880), (1024, 1024)], C("0a1a38"))
    cv.poly([(0, 0), (1024, 0), (954, 60), (70, 60)], C("0e2450"))
    # back-panel vent slits + frost speckles
    for i in range(5):
        cv.rrect(452, 120 + i * 16, 120, 7, 3, C("0d2148"))
    for i in range(90):
        x = (i * 173) % 900 + 60
        y = (i * 269) % 780 + 70
        cv.ellipse(x, y, 2.5, 2.5, C("bfe3ff"), 70)
    # shelf the game sits on + top shelf with sleeping jars
    cv.vgrad(0, 880, 1024, 144, C("1b3d72"), C("0a1c3c"))
    cv.rect(0, 872, 1024, 10, C("7fb2e8"))
    cv.rect(70, 238, 884, 12, C("2a4d86"))
    cv.rect(70, 238, 884, 4, C("8fc0f2"))
    for jx, jw, jh, col in ((300, 58, 80, "3f6ea8"), (380, 48, 62, "7a4a68"),
                            (716, 58, 84, "4a7a5e"), (800, 66, 96, "8a6a3a"),
                            (886, 50, 66, "5a5a9e")):
        cv.rrect(jx, 238 - jh, jw, jh, 10, C(col))
        cv.rrect(jx + 4, 238 - jh - 12, jw - 8, 16, 5, C("22355c"))
        # sleeping Zzz eyes: closed arcs
        cv.arc(jx + jw * 0.32, 238 - jh * 0.55, 7, 5, 0.15 * math.pi,
               0.85 * math.pi, INK, 3)
        cv.arc(jx + jw * 0.68, 238 - jh * 0.55, 7, 5, 0.15 * math.pi,
               0.85 * math.pi, INK, 3)

    # pickle jar spectator on a side shelf, wide awake
    cv.rect(70, 452, 150, 10, C("2a4d86"))
    cv.rrect(96, 348, 84, 104, 14, C("2e6e4e"))
    cv.rrect(104, 334, 68, 18, 6, C("22355c"))
    for px2, py2 in ((118, 392), (152, 380), (136, 424)):
        cv.ellipse(px2, py2, 15, 26, C("57b83e"))
    eye(cv, 122, 402, 11, look=(1, 0.4))
    eye(cv, 154, 402, 11, look=(1, 0.4))
    cv.ellipse(138, 432, 8, 10, C("123524"))
    # ketchup bottle right, pretending to sleep
    cv.rect(820, 452, 134, 10, C("2a4d86"))
    cv.rrect(856, 356, 58, 96, 16, C("c1272d"))
    cv.poly([(866, 356), (904, 356), (894, 322), (876, 322)], C("e63950"))
    cv.rrect(872, 306, 26, 18, 5, C("fdf6e3"))
    cv.arc(874, 398, 8, 6, 0.15 * math.pi, 0.85 * math.pi, INK, 3)
    cv.arc(898, 398, 8, 6, 0.15 * math.pi, 0.85 * math.pi, INK, 3)

    # --- clock: 3:00 ------------------------------------------------------
    cv.ellipse(168, 150, 76, 76, C("e63950"))
    cv.ellipse(168, 150, 64, 64, C("fdf6e3"))
    cv.ellipse_outline(168, 150, 76, 76, INK, 5)
    for k in range(12):
        a = k * math.pi / 6
        cv.line(168 + 52 * math.cos(a), 150 + 52 * math.sin(a),
                168 + 60 * math.cos(a), 150 + 60 * math.sin(a), INK, 4)
    cv.line(168, 150, 168, 102, INK, 8)          # minute hand up
    cv.line(168, 150, 206, 150, INK, 10)         # hour hand at 3
    cv.ellipse(168, 150, 8, 8, C("e63950"))

    # --- fridge bulb + warm cone -----------------------------------------
    cv.poly([(512, 96), (190, 800), (834, 800)], C("ffd98a"), 46)
    cv.poly([(512, 96), (320, 800), (704, 800)], C("ffe9b0"), 40)
    cv.glow(512, 104, 150, C("ffca66"), 80)
    cv.rect(492, 56, 40, 26, C("33415e"))
    cv.ellipse(512, 112, 34, 40, C("fff3c4"))
    cv.ellipse_outline(512, 112, 34, 40, C("c98a2e"), 4)
    cv.ellipse(500, 98, 10, 14, C("ffffff"))

    # --- milk carton guard (left, flashlight on the door slit) -----------
    # door crack of light at far left edge
    cv.poly([(1024, 300), (998, 330), (998, 900), (1024, 960)], C("ffe9b0"), 200)
    mx, my = 902, 696                      # carton centre
    cv.ellipse(mx, my + 168, 78, 20, C("04101f"), 140)   # shadow
    # flashlight beam toward the crack
    cv.poly([(mx + 78, my + 52), (1024, my - 96), (1024, my + 210)],
            C("fff0b3"), 64)
    # body
    cv.poly([(mx - 58, my - 110), (mx + 58, my - 110), (mx + 58, my + 160),
             (mx - 58, my + 160)], C("f4f8ff"))
    cv.poly([(mx - 58, my - 110), (mx, my - 168), (mx + 58, my - 110)],
            C("dbe9fb"))                                   # gable top
    cv.poly([(mx - 58, my - 110), (mx, my - 168), (mx, my - 110)],
            C("bcd4f2"))
    cv.polyline([(mx - 58, my - 110), (mx, my - 168), (mx + 58, my - 110),
                 (mx + 58, my + 160), (mx - 58, my + 160)], INK, 6,
                close=True)
    cv.rect(mx - 58, my + 78, 116, 34, C("3a7bd5"))        # blue stripe
    cv.ellipse(mx, my + 95, 17, 13, C("ffffff"))           # cow spot badge
    cv.ellipse(mx - 6, my + 92, 6, 5, INK)
    # stern guard face, eyes locked on the crack
    eye(cv, mx - 26, my - 44, 15, look=(1, 0))
    eye(cv, mx + 24, my - 44, 15, look=(1, 0))
    cv.line(mx - 44, my - 76, mx - 10, my - 64, INK, 7)    # brows
    cv.line(mx + 42, my - 76, mx + 8, my - 64, INK, 7)
    cv.line(mx - 16, my + 8, mx + 16, my + 8, INK, 6)      # flat mouth
    cv.ellipse(mx - 40, my - 8, 11, 7, C("ffb3c1"), 160)
    # arm + flashlight
    cv.bezier((mx + 52, my + 30), (mx + 86, my + 44), (mx + 70, my + 62),
              C("f4f8ff"), 20)
    cv.poly([(mx + 54, my + 38), (mx + 92, my + 26), (mx + 92, my + 88),
             (mx + 54, my + 80)], C("e63950"))
    cv.polyline([(mx + 54, my + 38), (mx + 92, my + 26), (mx + 92, my + 88),
                 (mx + 54, my + 80)], INK, 4, close=True)
    cv.ellipse(mx + 92, my + 57, 7, 30, C("ffe9b0"))
    # little feet
    cv.ellipse(mx - 32, my + 166, 24, 11, INK)
    cv.ellipse(mx + 32, my + 166, 24, 11, INK)

    # --- cheese wedge dealer (back centre, sunglasses) -------------------
    chx, chy = 512, 452
    cv.ellipse(chx, chy + 128, 150, 26, C("04101f"), 130)
    wedge = [(chx - 164, chy + 96), (chx + 164, chy + 96), (chx + 6, chy - 168)]
    cv.poly(wedge, C("ffc93c"))
    cv.poly([(chx - 158, chy + 96), (chx + 158, chy + 96), (chx + 140, chy + 52),
             (chx - 140, chy + 52)], C("f0a81e"))           # rind shade
    cv.polyline(wedge, INK, 7, close=True)
    for hx, hy, hr in ((-96, 30, 26), (86, -6, 20), (-18, -78, 16),
                       (118, 58, 15), (-128, 70, 14)):
        cv.ellipse(chx + hx, chy + hy, hr, hr * 0.85, C("e89b1c"))
        cv.arc(chx + hx, chy + hy, hr, hr * 0.85, 0.1 * math.pi,
               0.9 * math.pi, C("c97e10"), 4)
    # sunglasses: cool dealer
    cv.rrect(chx - 96, chy - 52, 78, 46, 16, C("141824"))
    cv.rrect(chx + 18, chy - 52, 78, 46, 16, C("141824"))
    cv.line(chx - 18, chy - 36, chx + 18, chy - 36, INK, 8)
    cv.line(chx - 84, chy - 44, chx - 52, chy - 14, C("9fd8ff"), 7, 200)
    cv.line(chx + 30, chy - 44, chx + 62, chy - 14, C("9fd8ff"), 7, 200)
    cv.arc(chx, chy + 6, 44, 30, 0.15 * math.pi, 0.85 * math.pi, INK, 7)
    cv.ellipse(chx - 118, chy + 2, 16, 10, C("ff9d5c"), 170)
    cv.ellipse(chx + 118, chy + 2, 16, 10, C("ff9d5c"), 170)
    # arms dealing: one fanning cards, one pushing peas
    cv.bezier((chx - 140, chy + 60), (chx - 210, chy + 96),
              (chx - 196, chy + 150), C("ffc93c"), 26)
    cv.bezier((chx + 140, chy + 60), (chx + 216, chy + 92),
              (chx + 200, chy + 148), C("ffc93c"), 26)

    # --- table -------------------------------------------------------------
    cv.ellipse(512, 726, 372, 168, C("04101f"), 150)       # shadow
    cv.ellipse(512, 706, 366, 164, C("6b3f22"))            # wooden rim
    cv.ellipse_outline(512, 706, 366, 164, INK, 7)
    cv.ellipse(512, 692, 330, 142, C("1e7a4f"))            # felt
    cv.ellipse(512, 684, 300, 124, C("27a065"))
    cv.ellipse_outline(512, 692, 330, 142, C("14532f"), 5)
    # dealer's deck + a face-down card on the felt
    cv.rrect(596, 616, 62, 44, 8, C("26355e"))
    cv.rrect(600, 612, 62, 44, 8, C("35508c"))
    cv.ellipse(631, 634, 12, 12, C("fdfbf2"))
    card(cv, 408, 788, 0.62, "diamond")
    for i in range(7):
        x = 330 + (i * 61) % 380
        y = 762 + (i * 37) % 56
        cv.ellipse(x, y, 13, 10, C("57b83e"))
        cv.ellipse_outline(x, y, 13, 10, C("2c6e1e"), 3)
    # the pot: a mountain of peas
    for i in range(26):
        x = 512 + ((i * 53) % 150) - 75
        y = 742 - (i % 5) * 12 - abs(x - 512) // 6
        cv.ellipse(x, y, 16, 13, C("57b83e"))
        cv.ellipse_outline(x, y, 16, 13, C("2c6e1e"), 3)
        cv.ellipse(x - 5, y - 4, 5, 4, C("a8e063"))
    pea_stack(cv, 330, 700, 5, 1)
    pea_stack(cv, 700, 706, 3, 2)
    pea_stack(cv, 512, 612, 6, 3)

    # --- roast chicken (left player, smug) --------------------------------
    kx, ky = 272, 592
    cv.ellipse(kx, ky + 196, 128, 24, C("04101f"), 140)
    # drumsticks up like a crown of leftovers
    for sx in (-1, 1):
        cv.line(kx + sx * 70, ky - 84, kx + sx * 118, ky - 140,
                C("b85c1e"), 52)
        cv.ellipse(kx + sx * 128, ky - 152, 21, 21, C("fdf6e3"))
        cv.ellipse(kx + sx * 146, ky - 132, 18, 18, C("fdf6e3"))
        cv.ellipse_outline(kx + sx * 128, ky - 152, 21, 21, INK, 4)
        cv.ellipse_outline(kx + sx * 146, ky - 132, 18, 18, INK, 4)
    cv.ellipse(kx, ky + 36, 148, 146, C("d97b2f"))         # body
    cv.ellipse(kx - 34, ky - 30, 84, 104, C("eda24e"))     # belly light
    cv.ellipse_outline(kx, ky + 36, 148, 146, INK, 7)
    for i in range(16):                                    # crispy speckles
        x = kx + ((i * 71) % 190) - 95
        y = ky + ((i * 47) % 220) - 70
        cv.ellipse(x, y, 5, 3.5, C("a34d14"), 150)
    # smug half-lidded eyes glancing at the cake
    eye(cv, kx - 42, ky - 66, 21, look=(0.8, 0.2))
    eye(cv, kx + 40, ky - 66, 21, look=(0.8, 0.2))
    cv.line(kx - 66, ky - 88, kx - 18, ky - 92, INK, 8)    # one brow raised
    cv.line(kx + 16, ky - 100, kx + 64, ky - 106, INK, 8)
    cv.arc(kx + 6, ky - 34, 36, 24, 0.05 * math.pi, 0.75 * math.pi, INK, 7)
    cv.ellipse(kx - 82, ky - 26, 17, 11, C("ff8f5c"), 170)
    # wing holding a fan of cards toward the table
    cv.bezier((kx + 96, ky + 60), (kx + 168, ky + 84), (kx + 176, ky + 34),
              C("c96a24"), 34)
    card(cv, kx + 196, ky - 6, -0.34, "diamond")
    card(cv, kx + 222, ky + 8, 0.05, "heart")
    # other wing resting smugly on its pea stack side
    cv.bezier((kx - 104, ky + 70), (kx - 158, ky + 130), (kx - 118, ky + 168),
              C("c96a24"), 32)
    cv.ellipse(kx - 44, ky + 196, 30, 12, INK)
    cv.ellipse(kx + 48, ky + 196, 30, 12, INK)

    # --- cake slice (right player, losing badly) ---------------------------
    gx, gy = 736, 586
    cv.ellipse(gx, gy + 196, 124, 24, C("04101f"), 140)
    # slice: tall wedge, layers, frosting cap, bite taken out
    body = [(gx - 104, gy + 168), (gx + 104, gy + 168), (gx + 84, gy - 118),
            (gx - 30, gy - 152)]
    cv.poly(body, C("fff1d6"))
    cv.poly([(gx - 100, gy + 96), (gx + 100, gy + 96), (gx + 96, gy + 48),
             (gx - 88, gy + 48)], C("ff8fab"))             # jam layer
    cv.poly([(gx - 92, gy + 6), (gx + 92, gy + 6), (gx + 88, gy - 38),
             (gx - 66, gy - 38)], C("ff8fab"))
    cv.poly([(gx - 30, gy - 152), (gx + 84, gy - 118), (gx + 80, gy - 76),
             (gx + 40, gy - 96), (gx + 6, gy - 72), (gx - 30, gy - 98),
             (gx - 58, gy - 74)], C("ff5d8f"))             # dripping frosting
    cv.polyline(body, INK, 7, close=True)
    # the bite: scalloped notch top-left, crumbs
    for bx, by, br in ((-34, -156, 25), (-62, -134, 20)):
        cv.ellipse(gx + bx, gy + by, br, br, C("16335f"))
    for i in range(7):
        cv.ellipse(gx - 96 + (i * 23) % 60, gy - 60 + (i * 31) % 44,
                   4, 4, C("ffe3ae"))
    # cherry on top, wobbling
    cv.bezier((gx + 44, gy - 138), (gx + 66, gy - 178), (gx + 92, gy - 184),
              C("2c6e1e"), 6)
    cv.ellipse(gx + 40, gy - 126, 30, 28, C("d90429"))
    cv.ellipse_outline(gx + 40, gy - 126, 30, 28, INK, 5)
    cv.ellipse(gx + 28, gy - 138, 9, 7, C("ffb3c1"))
    # panicked face staring at the pea pot
    eye(cv, gx - 34, gy - 6, 20, look=(-0.9, 0.5))
    eye(cv, gx + 38, gy - 6, 20, look=(-0.9, 0.5))
    cv.line(gx - 56, gy - 34, gx - 16, gy - 48, INK, 7)    # worried brows
    cv.line(gx + 60, gy - 34, gx + 20, gy - 48, INK, 7)
    cv.ellipse(gx + 2, gy + 40, 15, 19, C("7a1f2b"))       # open gulp mouth
    cv.ellipse(gx + 2, gy + 48, 9, 8, C("ff8fab"))
    sweat(cv, gx - 92, gy - 30, 1.15)
    sweat(cv, gx + 98, gy - 52, 0.95)
    sweat(cv, gx + 82, gy + 6, 0.8)
    # trembling cards (motion arcs) + last two peas
    cv.arc(gx - 168, gy + 30, 56, 56, 2.6, 3.6, C("bfe3ff"), 5, 190)
    cv.arc(gx - 168, gy + 30, 74, 74, 2.7, 3.5, C("bfe3ff"), 5, 140)
    card(cv, gx - 176, gy + 18, 0.3, "heart")
    card(cv, gx - 150, gy + 44, -0.12, "diamond")
    pea_stack(cv, gx - 118, gy + 158, 2, 4)
    cv.ellipse(gx - 42, gy + 196, 28, 12, INK)
    cv.ellipse(gx + 46, gy + 196, 28, 12, INK)

    # --- cold mist + vignette ---------------------------------------------
    for i, (mx2, my2, mr) in enumerate(((180, 936, 220), (520, 962, 280),
                                        (860, 936, 220), (340, 900, 170),
                                        (700, 904, 180))):
        cv.ellipse(mx2, my2, mr, 30, C("cfeaff"), 13)
    for i in range(46):
        a = 120 - i * 2.4
        if a <= 0:
            break
        cv.rect(0, i * 2, 1024, 2, C("02060f"), int(a * 0.55))
        cv.rect(0, 1022 - i * 2, 1024, 2, C("02060f"), int(a * 0.55))
        cv.rect(i * 2, 0, 2, 1024, C("02060f"), int(a * 0.55))
        cv.rect(1022 - i * 2, 0, 2, 1024, C("02060f"), int(a * 0.55))
    return cv


def downsample(cv):
    """2x box downsample to 1024x1024 RGB bytes."""
    src = cv.px
    out = bytearray(W * H * 3)
    row = SW * 3
    for y in range(H):
        r0 = (2 * y) * row
        r1 = r0 + row
        o = y * W * 3
        for x in range(W):
            i = r0 + x * 6
            j = r1 + x * 6
            out[o] = (src[i] + src[i + 3] + src[j] + src[j + 3] + 2) >> 2
            out[o + 1] = (src[i + 1] + src[i + 4] + src[j + 1] + src[j + 4]
                          + 2) >> 2
            out[o + 2] = (src[i + 2] + src[i + 5] + src[j + 2] + src[j + 5]
                          + 2) >> 2
            o += 3
    return bytes(out)


def _chunk(kind, data):
    return (struct.pack(">I", len(data)) + kind + data
            + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF))


def png_bytes(rgb):
    raw = bytearray()
    stride = W * 3
    for y in range(H):
        raw.append(0)
        raw += rgb[y * stride:(y + 1) * stride]
    ihdr = struct.pack(">IIBBBBB", W, H, 8, 2, 0, 0, 0)
    return (b"\x89PNG\r\n\x1a\n" + _chunk(b"IHDR", ihdr)
            + _chunk(b"IDAT", zlib.compress(bytes(raw), 9))
            + _chunk(b"IEND", b""))


def main():
    out_dir = os.environ.get("MAKEFUN_OUTPUT_DIR") or "/output"
    os.makedirs(out_dir, exist_ok=True)
    data = png_bytes(downsample(build()))
    tmp = os.path.join(out_dir, ".entry.png.tmp")
    with open(tmp, "wb") as f:
        f.write(data)
    os.chmod(tmp, 0o644)
    os.replace(tmp, os.path.join(out_dir, "entry.png"))


if __name__ == "__main__":
    main()
