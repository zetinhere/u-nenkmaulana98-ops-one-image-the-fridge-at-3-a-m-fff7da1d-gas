#!/usr/bin/env python3
"""One Image: The Fridge at 3 A.M.

A tiny pure-stdlib rasterizer draws one flat-illustration frame:
the fridge food is having a secret campfire picnic around a
hot-sauce bottle whose nozzle is the fire, while the top shelf
sleeps and the wall clock says 3:00. Writes /output/entry.png
(1024x1024), falling back to ./entry.png when /output is absent.
"""
import math
import os
import struct
import zlib

S = 1024          # final size
SS = 2            # supersampling factor for antialiased edges
W = H = S * SS
buf = bytearray(W * H * 3)
OUTLINE = (16, 34, 46)


def clamp(v, lo, hi):
    return lo if v < lo else hi if v > hi else v


def span(x0, x1, y, color):
    """Fill one horizontal span in supersampled coordinates."""
    if y < 0 or y >= H:
        return
    x0 = clamp(int(x0), 0, W - 1)
    x1 = clamp(int(x1), 0, W - 1)
    if x1 < x0:
        return
    i = (y * W + x0) * 3
    r, g, b = color
    n = x1 - x0 + 1
    buf[i:i + n * 3] = bytes((r, g, b)) * n


def blend_span(x0, x1, y, color, alpha):
    if y < 0 or y >= H:
        return
    x0 = clamp(int(x0), 0, W - 1)
    x1 = clamp(int(x1), 0, W - 1)
    r, g, b = color
    ia = 1.0 - alpha
    i = (y * W + x0) * 3
    for _ in range(x0, x1 + 1):
        buf[i] = int(r * alpha + buf[i] * ia)
        buf[i + 1] = int(g * alpha + buf[i + 1] * ia)
        buf[i + 2] = int(b * alpha + buf[i + 2] * ia)
        i += 3


def rect(x, y, w, h, color):
    for yy in range(int(y * SS), int((y + h) * SS)):
        span(x * SS, (x + w) * SS - 1, yy, color)


def rrect(x, y, w, h, rad, color):
    for yy in range(int(y * SS), int((y + h) * SS)):
        cy = yy / SS
        dy = min(cy - y, y + h - cy)
        inset = 0.0
        if dy < rad:
            inset = rad - math.sqrt(max(0.0, rad * rad - (rad - dy) ** 2))
        span((x + inset) * SS, (x + w - inset) * SS - 1, yy, color)


def orrect(x, y, w, h, rad, color, ow=4):
    rrect(x - ow, y - ow, w + 2 * ow, h + 2 * ow, rad + ow, OUTLINE)
    rrect(x, y, w, h, rad, color)


def ellipse(cx, cy, rx, ry, color):
    for yy in range(int((cy - ry) * SS), int((cy + ry) * SS) + 1):
        t = (yy / SS - cy) / ry
        if abs(t) >= 1:
            continue
        dx = rx * math.sqrt(1 - t * t)
        span((cx - dx) * SS, (cx + dx) * SS - 1, yy, color)


def oellipse(cx, cy, rx, ry, color, ow=4):
    ellipse(cx, cy, rx + ow, ry + ow, OUTLINE)
    ellipse(cx, cy, rx, ry, color)


def circle(cx, cy, r, color):
    ellipse(cx, cy, r, r, color)


def ocircle(cx, cy, r, color, ow=4):
    oellipse(cx, cy, r, r, color, ow)


def poly(points, color):
    ys = [p[1] for p in points]
    for yy in range(int(min(ys) * SS), int(max(ys) * SS) + 1):
        cy = yy / SS
        nodes = []
        n = len(points)
        for i in range(n):
            x1, y1 = points[i]
            x2, y2 = points[(i + 1) % n]
            if (y1 <= cy < y2) or (y2 <= cy < y1):
                nodes.append(x1 + (cy - y1) / (y2 - y1) * (x2 - x1))
        nodes.sort()
        for i in range(0, len(nodes) - 1, 2):
            span(nodes[i] * SS, nodes[i + 1] * SS - 1, yy, color)


def line(x1, y1, x2, y2, width, color):
    """Thick line: offset quad plus round caps."""
    dx, dy = x2 - x1, y2 - y1
    length = math.hypot(dx, dy) or 1.0
    nx, ny = -dy / length * width / 2, dx / length * width / 2
    poly([(x1 + nx, y1 + ny), (x2 + nx, y2 + ny),
          (x2 - nx, y2 - ny), (x1 - nx, y1 - ny)], color)
    circle(x1, y1, width / 2, color)
    circle(x2, y2, width / 2, color)


def oline(x1, y1, x2, y2, width, color, ow=3.5):
    line(x1, y1, x2, y2, width + 2 * ow, OUTLINE)
    line(x1, y1, x2, y2, width, color)


def polyline(points, width, color, closed=False):
    pts = list(points) + ([points[0]] if closed else [])
    for a, b in zip(pts, pts[1:]):
        line(a[0], a[1], b[0], b[1], width, color)


def opoly(points, color, ow=4):
    polyline(points, ow * 2, OUTLINE, closed=True)
    poly(points, color)


def arc(cx, cy, r, a0, a1, width, color):
    steps = max(8, int(abs(a1 - a0) * r / 4))
    pts = [(cx + r * math.cos(a0 + (a1 - a0) * i / steps),
            cy + r * math.sin(a0 + (a1 - a0) * i / steps))
           for i in range(steps + 1)]
    polyline(pts, width, color)


def face(cx, cy, eye_dx=17, eye_r=6.5, smile_r=15, cheek_dx=30):
    for sgn in (-1, 1):
        circle(cx + sgn * eye_dx, cy, eye_r, OUTLINE)
        circle(cx + sgn * eye_dx + 2, cy - 2.5, eye_r * 0.34, (255, 255, 255))
        ellipse(cx + sgn * cheek_dx, cy + 13, 10, 6, (244, 140, 130))
    arc(cx, cy + 4, smile_r, math.radians(25), math.radians(155), 5, OUTLINE)


def sleepy_face(cx, cy, dx=16):
    for sgn in (-1, 1):
        arc(cx + sgn * dx, cy - 4, 9, math.radians(20), math.radians(160), 4.5, OUTLINE)
    circle(cx, cy + 14, 5, OUTLINE)  # little open sleeping mouth


def lerp_color(c1, c2, t):
    return tuple(int(a + (b - a) * t) for a, b in zip(c1, c2))


def vgrad(x, y, w, h, top, bottom):
    for yy in range(int(y * SS), int((y + h) * SS)):
        t = (yy / SS - y) / h
        span(x * SS, (x + w) * SS - 1, yy, lerp_color(top, bottom, t))


def glow(cx, cy, rx, ry, color, alpha):
    """Smooth radial falloff, one pass, dithered to avoid banding."""
    r, g, b = color
    for yy in range(int((cy - ry) * SS), int((cy + ry) * SS) + 1):
        if yy < 0 or yy >= H:
            continue
        ty = (yy / SS - cy) / ry
        if abs(ty) >= 1:
            continue
        dx = rx * math.sqrt(1 - ty * ty)
        x0 = clamp(int((cx - dx) * SS), 0, W - 1)
        x1 = clamp(int((cx + dx) * SS), 0, W - 1)
        i = (yy * W + x0) * 3
        for xx in range(x0, x1 + 1):
            tx = (xx / SS - cx) / rx
            t2 = tx * tx + ty * ty
            a = alpha * (1 - t2) * (1 - t2)
            a += ((xx * 37 + yy * 17) % 7 - 3) * 0.0016  # dither
            if a > 0:
                ia = 1.0 - a
                buf[i] = int(r * a + buf[i] * ia)
                buf[i + 1] = int(g * a + buf[i + 1] * ia)
                buf[i + 2] = int(b * a + buf[i + 2] * ia)
            i += 3


def sparkle(cx, cy, r, color):
    poly([(cx, cy - r), (cx + r * 0.28, cy - r * 0.28), (cx + r, cy),
          (cx + r * 0.28, cy + r * 0.28), (cx, cy + r),
          (cx - r * 0.28, cy + r * 0.28), (cx - r, cy),
          (cx - r * 0.28, cy - r * 0.28)], color)


def draw_fridge():
    rect(0, 0, S, S, (8, 13, 30))
    # fridge shell and dark teal interior
    rrect(46, 24, 932, 976, 40, (196, 218, 230))
    vgrad(88, 64, 848, 896, (38, 78, 98), (18, 44, 60))
    # inner side shading
    rect(88, 64, 26, 896, (24, 56, 74))
    rect(910, 64, 26, 896, (24, 56, 74))
    # condensation sparkles on the back wall
    for cx, cy, r in [(180, 380, 9), (860, 350, 11), (760, 430, 7),
                      (150, 520, 7), (880, 560, 8), (660, 340, 6)]:
        sparkle(cx, cy, r, (170, 220, 235))


def shelf(y):
    rect(104, y, 816, 15, (150, 196, 212))
    rect(104, y, 816, 5, (205, 235, 245))
    rect(104, y + 15, 816, 7, (20, 48, 64))


def draw_top_shelf_sleepers():
    shelf(292)
    # milk carton, leaning asleep
    opoly([(168, 292), (176, 176), (216, 138), (262, 176), (270, 292)],
          (226, 240, 248))
    poly([(176, 176), (216, 138), (262, 176)], (140, 190, 220))
    line(216, 140, 216, 176, 5, (110, 165, 200))
    rect(172, 238, 94, 30, (90, 160, 210))
    circle(219, 253, 10, (240, 248, 252))
    sleepy_face(219, 205)
    # jam jar
    orrect(356, 196, 92, 96, 16, (196, 52, 72))
    orrect(350, 176, 104, 30, 10, (240, 200, 90))
    ellipse(402, 252, 26, 20, (226, 96, 110))
    sleepy_face(402, 228, dx=14)
    # pickle jar with pickles asleep inside
    orrect(640, 168, 118, 124, 18, (168, 216, 205))
    orrect(634, 146, 130, 30, 10, (120, 130, 140))
    for px in (672, 706):
        oellipse(px, 238, 17, 46, (86, 160, 84))
        sleepy_face(px, 222, dx=8)
    # egg carton at the right end
    orrect(796, 240, 112, 52, 12, (214, 196, 168))
    for ex in (822, 852, 882):
        oellipse(ex, 238, 16, 20, (250, 246, 236))
    # floating z's over the milk
    for cx, cy, r in [(296, 150, 9), (322, 124, 12), (352, 94, 15)]:
        polyline([(cx - r, cy - r), (cx + r, cy - r), (cx - r, cy + r),
                  (cx + r, cy + r)], 6, (190, 226, 242))


def draw_clock():
    ocircle(512, 182, 58, (250, 244, 222), ow=7)
    for k in range(12):
        a = k * math.pi / 6
        r1 = 44 if k % 3 else 40
        line(512 + r1 * math.sin(a), 182 - r1 * math.cos(a),
             512 + 50 * math.sin(a), 182 - 50 * math.cos(a), 4, OUTLINE)
    line(512, 182, 512, 144, 7, OUTLINE)      # minute hand up
    line(512, 182, 544, 182, 9, (214, 64, 56))  # hour hand at 3
    circle(512, 182, 7, OUTLINE)


def draw_bunting():
    pts = []
    for i in range(41):
        t = i / 40
        x = 128 + t * 768
        y = 332 + math.sin(t * math.pi) * 42
        pts.append((x, y))
    polyline(pts, 4, (14, 36, 50))
    bulb_colors = [(255, 196, 84), (255, 120, 110), (120, 220, 190),
                   (140, 190, 255), (255, 170, 220)]
    for i in range(1, 16):
        t = i / 16
        x = 128 + t * 768
        y = 332 + math.sin(t * math.pi) * 42
        circle(x, y + 11, 9, bulb_colors[i % len(bulb_colors)])
        circle(x - 3, y + 8, 3, (255, 255, 255))


def draw_blanket():
    cx, cy, rx, ry = 512, 672, 336, 52
    for yy in range(int((cy - ry) * SS), int((cy + ry) * SS) + 1):
        t = (yy / SS - cy) / ry
        if abs(t) >= 1:
            continue
        dx = rx * math.sqrt(1 - t * t)
        row = int((yy / SS - (cy - ry)) // 35)
        x = cx - dx
        while x < cx + dx:
            col = int((x - (cx - rx)) // 64)
            color = (206, 72, 72) if (row + col) % 2 else (248, 238, 220)
            span(x * SS, min(x + 64, cx + dx) * SS - 1, yy, color)
            x += 64


def flame(cx, base_y, h, w, lean, color):
    pts = []
    for i in range(21):
        t = i / 20
        pts.append((cx - w * math.sin(math.pi * (1 - t) * 0.72) + lean * t * t,
                    base_y - h * t))
    for i in range(20, -1, -1):
        t = i / 20
        pts.append((cx + w * math.sin(math.pi * (1 - t) * 0.72) + lean * t * t,
                    base_y - h * t))
    poly(pts, color)


def draw_hot_sauce_fire():
    glow(512, 545, 345, 245, (255, 150, 60), 0.42)
    # bottle body, neck and label
    orrect(468, 574, 88, 116, 20, (206, 44, 40))
    orrect(492, 540, 40, 42, 8, (206, 44, 40))
    rect(492, 540, 40, 12, (150, 26, 26))
    oellipse(512, 636, 32, 40, (250, 240, 214))
    # chili on the label: a curved tapered crescent
    poly([(500, 606), (526, 612), (532, 638), (518, 662), (498, 668),
          (508, 650), (514, 632), (508, 616)], (214, 44, 40))
    line(502, 606, 492, 594, 8, (70, 160, 80))
    # cap tossed aside on the blanket
    orrect(588, 676, 34, 20, 6, (70, 160, 80))
    # the fire itself, roaring out of the nozzle
    flame(512, 548, 128, 46, 14, (240, 96, 32))
    flame(512, 546, 96, 32, 11, (252, 160, 44))
    flame(512, 544, 62, 19, 7, (255, 222, 120))
    for cx, cy, r in [(452, 452, 6), (566, 428, 7), (528, 396, 5),
                      (470, 404, 5), (592, 486, 5)]:
        circle(cx, cy, r, (255, 196, 92))


def marshmallow_stick(x1, y1, x2, y2):
    oline(x1, y1, x2, y2, 8, (166, 112, 66))
    # plump white marshmallow at the fire end, golden on the fire side
    ang = math.atan2(y2 - y1, x2 - x1)
    mx, my = x2 + 16 * math.cos(ang), y2 + 16 * math.sin(ang)
    oline(mx - 13 * math.cos(ang), my - 13 * math.sin(ang),
          mx + 13 * math.cos(ang), my + 13 * math.sin(ang), 40, (253, 248, 236))
    circle(mx + 15 * math.cos(ang), my + 15 * math.sin(ang), 10, (240, 192, 116))
    circle(mx - 4, my - 9, 6, (255, 255, 255))


def draw_cheese():
    ellipse(300, 700, 96, 15, (12, 32, 44))
    # wedge pointing at the fire
    opoly([(218, 692), (218, 540), (392, 648)], (252, 196, 64))
    for cx, cy, r in [(262, 596, 17), (300, 644, 13), (248, 656, 11), (322, 614, 9)]:
        circle(cx, cy, r, (232, 158, 40))
    face(272, 590, eye_dx=16, smile_r=14, cheek_dx=28)
    # arm + stick to a marshmallow over the flame
    marshmallow_stick(338, 614, 430, 524)
    ocircle(334, 616, 11, (252, 196, 64))
    oellipse(246, 702, 21, 10, (214, 64, 56))
    oellipse(318, 704, 21, 10, (214, 64, 56))


def draw_sausage():
    ellipse(724, 700, 74, 15, (12, 32, 44))
    oline(724, 548, 724, 672, 86, (176, 84, 62))
    ellipse(706, 590, 13, 34, (204, 118, 92))
    # striped scarf wrapped round the neck, fringed tail
    orrect(680, 592, 88, 24, 11, (64, 178, 178))
    rect(692, 592, 12, 24, (250, 240, 214))
    rect(722, 592, 12, 24, (250, 240, 214))
    opoly([(742, 614), (770, 618), (764, 668), (738, 660)], (64, 178, 178))
    for fx in (744, 753, 762):
        line(fx, 664, fx - 2, 678, 4, (64, 178, 178))
    face(724, 556, eye_dx=16, smile_r=14, cheek_dx=29)
    marshmallow_stick(688, 620, 596, 526)
    ocircle(690, 622, 11, (176, 84, 62))
    oellipse(696, 700, 23, 11, (64, 110, 190))
    oellipse(754, 700, 23, 11, (64, 110, 190))


def draw_strawberry():
    ellipse(404, 706, 52, 12, (18, 44, 58))
    # heart-shaped berry body
    opoly([(356, 642), (452, 642), (404, 714)], (226, 52, 72))
    oellipse(404, 646, 48, 33, (226, 52, 72))
    ellipse(382, 634, 13, 8, (244, 110, 124))
    for cx, cy in [(372, 664), (404, 690), (436, 664), (388, 676), (420, 676)]:
        ellipse(cx, cy, 3.5, 5, (255, 222, 180))
    # flat leafy cap, not a crown
    for dx in (-30, 0, 30):
        oellipse(404 + dx, 618, 20, 11, (76, 172, 88))
    line(404, 610, 412, 590, 7, (62, 150, 76))
    face(404, 646, eye_dx=14, eye_r=5.5, smile_r=11, cheek_dx=25)


def draw_egg():
    ellipse(624, 706, 54, 12, (12, 32, 44))
    oellipse(624, 652, 46, 56, (252, 248, 238))
    face(624, 640, eye_dx=15, eye_r=6, smile_r=12, cheek_dx=26)
    # tiny mug of cocoa
    orrect(654, 668, 32, 28, 7, (90, 140, 210))
    arc(690, 682, 10, math.radians(-80), math.radians(80), 6, (90, 140, 210))
    arc(670, 654, 8, math.radians(200), math.radians(340), 4, (200, 226, 240))


def draw_broccoli():
    ellipse(848, 700, 62, 14, (12, 32, 44))
    opoly([(826, 700), (836, 612), (862, 612), (872, 700)], (150, 204, 130))
    for cx, cy, r in [(812, 578, 38), (852, 548, 44), (890, 582, 36), (850, 592, 40)]:
        ocircle(cx, cy, r, (62, 158, 84))
    for cx, cy in [(830, 556), (868, 536), (884, 578), (816, 592)]:
        circle(cx, cy, 7, (96, 196, 110))
    face(850, 586, eye_dx=15, smile_r=12, cheek_dx=26)
    oline(882, 642, 912, 600, 16, (150, 204, 130))  # waving arm
    ocircle(914, 596, 12, (150, 204, 130))


def draw_tent():
    # a lettuce-leaf tent pitched behind the picnic, left background
    opoly([(128, 702), (252, 468), (384, 702)], (86, 168, 104))
    opoly([(252, 468), (384, 702), (300, 702)], (66, 142, 88))
    opoly([(252, 556), (318, 702), (196, 702)], (24, 52, 62))
    line(252, 468, 252, 440, 6, (166, 112, 66))
    poly([(252, 440), (288, 450), (252, 462)], (240, 110, 100))
    for cx, cy in [(196, 600), (330, 620), (228, 516)]:
        ellipse(cx, cy, 15, 9, (110, 192, 124))


def draw_crisper():
    # carrots asleep in the crisper drawer
    for cx in (272, 432, 592, 752):
        opoly([(cx - 56, 860), (cx + 56, 860), (cx, 934)], (244, 130, 52))
        for dx in (-16, 0, 16):
            oline(cx + dx, 858, cx + dx * 1.7, 826, 11, (76, 172, 88))
        line(cx - 34, 884, cx - 14, 884, 5, (214, 102, 40))
        line(cx + 16, 900, cx + 32, 900, 5, (214, 102, 40))
        sleepy_face(cx, 880, dx=13)
    # translucent drawer front over them
    for yy in range(int(792 * SS), int(946 * SS)):
        blend_span(150 * SS, 874 * SS, yy, (190, 226, 238), 0.30)
    polyline([(150, 792), (874, 792), (874, 946), (150, 946)], 7, (150, 196, 212),
             closed=True)
    rrect(452, 800, 120, 15, 7, (120, 168, 188))


def draw_scene():
    draw_fridge()
    draw_clock()
    draw_top_shelf_sleepers()
    shelf(714)
    draw_bunting()
    draw_tent()
    draw_blanket()
    draw_broccoli()
    draw_cheese()
    draw_sausage()
    draw_hot_sauce_fire()
    draw_strawberry()
    draw_egg()
    draw_crisper()
    # fridge door handle on the shell's right edge
    orrect(948, 330, 20, 240, 10, (150, 180, 198))


def write_png(path):
    # box-downsample the supersampled buffer
    raw = bytearray()
    for y in range(S):
        raw.append(0)
        row0 = (2 * y) * W * 3
        row1 = (2 * y + 1) * W * 3
        for x in range(S):
            i0 = row0 + 6 * x
            i1 = row1 + 6 * x
            raw.append((buf[i0] + buf[i0 + 3] + buf[i1] + buf[i1 + 3]) >> 2)
            raw.append((buf[i0 + 1] + buf[i0 + 4] + buf[i1 + 1] + buf[i1 + 4]) >> 2)
            raw.append((buf[i0 + 2] + buf[i0 + 5] + buf[i1 + 2] + buf[i1 + 5]) >> 2)

    def chunk(tag, data):
        c = struct.pack(">I", len(data)) + tag + data
        return c + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    png = (b"\x89PNG\r\n\x1a\n"
           + chunk(b"IHDR", struct.pack(">IIBBBBB", S, S, 8, 2, 0, 0, 0))
           + chunk(b"IDAT", zlib.compress(bytes(raw), 9))
           + chunk(b"IEND", b""))
    with open(path, "wb") as f:
        f.write(png)
    return len(png)


def main():
    draw_scene()
    out = "/output/entry.png" if os.path.isdir("/output") else "entry.png"
    size = write_png(out)
    print(f"wrote {out} {S}x{S} {size} bytes")


if __name__ == "__main__":
    main()
