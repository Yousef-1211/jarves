#!/usr/bin/env python3
"""اليوم 5: رين وكاغي بأسلوب أنمي (أجزاء cut-out + rig.json) + 3 وجوه لكل شخصية + كلوز-أب + خلفيات ليلية.
python3 make_chars.py [--scale 1.0] [--check] [--stats PATH]
امتداد لـ day04/media/make_chars.py: نفس أسماء الأجزاء وصيغة rig.json؛ زوايا الفحص بدرجات والموجب = عكس عقارب
الساعة على الشاشة (PIL rotate). الأجزاء في وضع الراحة والمفاصل = مراكز دوائر (pivot/attach).
الأسلوب: cel بظلّين حادّين (shd + deep)، rim light سماوي على الحافة العليا-اليمنى (جهة القمر)، خط محيطي
2.2px من جهة الضوء و~3.9px من جهة الظل (ستروك ثانٍ مُزاح)، نسب ~6 رؤوس.
الوجوه: chars/<n>/head_<calm|fierce|shock>.png بنفس المقاس والـpivot؛ head.png = calm.
الكلوز-أب: closeups/*.png 1920x1080 (x scale) بإعادة رسم الرأس نفسه مكبّرًا (LWK يقسم عرض الخط على التكبير)."""
import argparse, json, math, os, random, shutil, sys
import cairocffi as cairo

ap = argparse.ArgumentParser()
ap.add_argument("--scale", type=float, default=1.0)
ap.add_argument("--out", default=os.path.dirname(os.path.abspath(__file__)))
ap.add_argument("--check", action="store_true")
ap.add_argument("--stats", default="")
A = ap.parse_args()
S, OUT = A.scale, A.out
FONT = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "../../../assets/fonts/Tajawal-Bold.ttf"))
INK = (0x12 / 255, 0x0F / 255, 0x1C / 255)
LW, OFF = 2.2, (-1.2, 1.2)
RIM = "#86DDFF"
K, LWK, RIMF = 1.0, 1.0, 1.0
GY, MOON = 780, (1560, 250)
HX, HY, HS = 150, 120, 0.9
HPIV = (HX - 3, HY + 100)
MOODS = ("calm", "fierce", "shock")

def rgb(h):
    h = h.lstrip("#")
    return tuple(min(1.0, int(h[i:i + 2], 16) / 255 * K) for i in (0, 2, 4))

class Canvas:
    def __init__(s, w, h):
        s.surf = cairo.ImageSurface(cairo.FORMAT_ARGB32, math.ceil(w * S), math.ceil(h * S))
        s.c = cairo.Context(s.surf); s.c.scale(S, S)
        s.c.set_line_join(cairo.LINE_JOIN_ROUND); s.c.set_line_cap(cairo.LINE_CAP_ROUND)
    def save(s, path):
        os.makedirs(os.path.dirname(path), exist_ok=True); s.surf.write_to_png(path)

def circ(x, y, r):
    def f(c): c.new_sub_path(); c.arc(x, y, r, 0, 2 * math.pi)
    return f
def ell(x, y, rx, ry, ang=0):
    def f(c):
        c.new_sub_path(); c.save(); c.translate(x, y); c.rotate(math.radians(ang)); c.scale(rx, ry)
        c.arc(0, 0, 1, 0, 2 * math.pi); c.restore()
    return f
def poly(pts):
    def f(c):
        c.move_to(*pts[0])
        for p in pts[1:]: c.line_to(*p)
        c.close_path()
    return f
def rect(x, y, w, h): return lambda c: c.rectangle(x, y, w, h)
NONE = rect(0, 0, 0, 0)

def blob(c, paths, color, lw=LW):
    """خط متفاوت: ستروك عادي + ستروك مُزاح نحو أسفل-يسار (جهة الظل) ثم تعبئة متحدة فوقهما."""
    w = 2 * lw * LWK
    for ox, oy in ((0, 0), (OFF[0] * LWK, OFF[1] * LWK)):
        c.save(); c.translate(ox, oy)
        for p in paths:
            c.new_path(); p(c); c.set_source_rgb(*INK); c.set_line_width(w); c.stroke_preserve(); c.fill()
        c.restore()
    c.set_source_rgb(*rgb(color))
    for p in paths:
        c.new_path(); p(c); c.fill()

def inside(c, paths, color, region, alpha=1.0):
    for p in paths:
        c.save(); c.new_path(); p(c); c.clip(); c.new_path(); region(c)
        c.set_source_rgba(*rgb(color), alpha); c.fill(); c.restore()

def rim(c, paths, d=2.4, up=1.6, color=RIM, alpha=0.95):
    """rim light: الشكل ناقص نفسه مُزاحًا لليسار/للأسفل = شريط على الحافة اليمنى/العليا (جهة القمر)."""
    dx, dy = d * LWK * RIMF, up * LWK * RIMF
    c.push_group(); c.set_source_rgb(1, 1, 1)
    for p in paths: c.new_path(); p(c); c.fill()
    c.save(); c.set_operator(cairo.OPERATOR_DEST_OUT); c.translate(-dx, dy)
    for p in paths: c.new_path(); p(c); c.fill()
    c.restore(); pat = c.pop_group()
    c.set_source_rgba(*rgb(color), alpha); c.mask(pat)

def cel(c, paths, base, shd, deep, sreg, dreg, lw=LW, rimit=True):
    blob(c, paths, base, lw); inside(c, paths, shd, sreg); inside(c, paths, deep, dreg)
    if rimit: rim(c, paths)

def line(c, pts, w, color=None, alpha=1.0):
    c.new_path(); c.move_to(*pts[0])
    for p in pts[1:]: c.line_to(*p)
    c.set_source_rgba(*(rgb(color) if color else INK), alpha); c.set_line_width(w * LWK); c.stroke()

def polar(o, a, r): return (o[0] + r * math.cos(math.radians(a)), o[1] - r * math.sin(math.radians(a)))
def spikes(o, a0, a1, step, rv, rt, sweep, rnd):
    pts, a, i = [], a0, 0
    while a >= a1:
        pts.append(polar(o, a, rv + rnd.uniform(-2, 2)) if i % 2 == 0 else polar(o, a + sweep, rt + rnd.uniform(-7, 7)))
        a -= step; i += 1
    return pts

SKIN3 = ("#F1CFB5", "#D7A88E", "#B98472")
CH = {
    "rin": dict(top=("#41608F", "#2D4770", "#1D2F4E"), pants=("#3B3F50", "#2A2D3B", "#1A1C26"), obi=("#D6DAE3", "#A3A9B8"),
                inner="#E3E7EF", scarf=("#F4F6FA", "#C2CCDC", "#8E9AB2"), fore=SKIN3, hand=SKIN3,
                bracer=("#2B2F3E", "#1E2130", "#12141D"), tabi=("#ECEFF4", "#B9C1CF", "#8A93A6"), strap="#8B5A2B",
                hair=("#2A2E40", "#1A1D2A", "#0E0F18"), hair_hi="#55678C",
                iris="#F0A63A", iris_d="#7A3E0C", iris_l="#FFE39A", pupil="#2E1404",
                steel=("#D7E1EE", "#8EA0B8", "#5B6B84"), wrap="#22385C", diam="#E6E1D2", guard="#C9A045"),
    "kage": dict(top=("#45305C", "#2F2042", "#1C1229"), pants=("#2C2436", "#1F1927", "#120E18"), obi=("#B8283E", "#7E1628"),
                 inner="#1A1222", scarf=None, fore=("#2A2232", "#1D1724", "#110D16"), hand=("#2A2232", "#1D1724", "#110D16"),
                 bracer=("#B8283E", "#861A2C", "#5A0F1D"), tabi=("#221B2A", "#17121D", "#0D0A11"), strap="#B8283E",
                 hair=("#4D4763", "#35314A", "#201D2F"), hair_hi="#78739A",
                 iris="#E0405E", iris_d="#6A0C22", iris_l="#FFA3B5", pupil="#22030C",
                 steel=("#CCC7DA", "#8B86A2", "#58536E"), wrap="#C0283F", diam="#2A1418", guard="#3A3442",
                 mask=("#ECE7DD", "#BDB5A8", "#8C8478"), mline="#B8283E"),
}
EYE_M = {"calm": dict(to=1.05, ti=0.95, ii=0.05, bot=0.95, ir=1.0, pu=1.0),
         "fierce": dict(to=1.0, ti=0.3, ii=0.28, bot=0.78, ir=0.95, pu=0.7),
         "shock": dict(to=1.3, ti=1.3, ii=0.0, bot=1.2, ir=0.55, pu=0.35)}
EYES = {"rin": [(12, 14, 10.5, 12.5, -1), (38, 13, 6.5, 11.5, 1)], "kage": [(12, 13, 10.5, 10, -1), (38, 12, 6.5, 9.5, 1)]}
BANGS = {"rin": [(56, -6), (50, 5), (42, -10), (27, 9), (20, -12), (9, -4), (2, -14), (-9, 7), (-16, -8), (-22, 14), (-28, 6), (-27, 40), (-42, 54)],
         "kage": [(52, -12), (40, -14), (29, 22), (24, -16), (8, -20), (-6, -12), (-20, 10), (-28, 4), (-28, 40), (-42, 52)]}

def eye_curves(c, x, y, rx, ry, o, m, part):
    O = (x + o * rx, y + 0.05 * ry); I = (x - o * rx, y + m["ii"] * ry)
    top = (x + o * rx * 0.6, y - m["to"] * ry * 1.3, x - o * rx * 0.5, y - m["ti"] * ry * 1.3)
    bot = (x - o * rx * 0.5, y + m["bot"] * ry * 1.25, x + o * rx * 0.6, y + m["bot"] * ry * 1.25)
    if part == "all":
        c.move_to(*O); c.curve_to(*top, *I); c.curve_to(*bot, *O); c.close_path()
    elif part == "top":
        c.move_to(*O); c.curve_to(*top, *I)
    else:
        c.move_to(*I); c.curve_to(*bot, *O)
    return O, I

def anime_eye(c, x, y, rx, ry, P, m, o):
    c.save(); c.new_path(); O, I = eye_curves(c, x, y, rx, ry, o, m, "all"); c.clip()
    c.set_source_rgb(*rgb("#F5F7FF")); c.paint()
    c.new_path(); c.rectangle(x - 2 * rx, y - 2 * ry, 4 * rx, 1.45 * ry); c.set_source_rgb(*rgb("#C3CCE4")); c.fill()
    irx, iry = 0.66 * rx * m["ir"], 0.82 * ry * m["ir"]; ix, iy = x + 0.15 * rx, y + 0.12 * ry
    g = cairo.LinearGradient(0, iy - iry, 0, iy + iry)
    for off, col in ((0, P["iris_d"]), (0.5, P["iris"]), (1, P["iris_l"])): g.add_color_stop_rgb(off, *rgb(col))
    c.new_path(); ell(ix, iy, irx, iry)(c); c.set_source(g); c.fill_preserve()
    c.set_source_rgb(*INK); c.set_line_width(1.1 * LWK); c.stroke()
    c.new_path(); ell(ix, iy + 0.05 * iry, 0.46 * irx * m["pu"], 0.5 * iry * m["pu"])(c); c.set_source_rgb(*rgb(P["pupil"])); c.fill()
    c.new_path(); c.rectangle(x - 2 * rx, y - 2 * ry, 4 * rx, 1.62 * ry); c.set_source_rgba(*rgb("#1A1430"), 0.33); c.fill()
    c.new_path(); ell(ix - 0.32 * irx, iy - 0.36 * iry, 0.34 * irx, 0.27 * iry, -20)(c); c.set_source_rgb(1, 1, 1); c.fill()
    c.new_path(); circ(ix + 0.38 * irx, iy + 0.42 * iry, 0.15 * irx + 0.3)(c); c.fill()
    c.restore()
    c.new_path(); eye_curves(c, x, y, rx, ry, o, m, "top"); c.set_source_rgb(*INK); c.set_line_width(2.8 * LWK); c.stroke()
    c.new_path(); poly([O, (O[0] + o * rx * 0.45, O[1] - ry * 0.5), (O[0] - o * rx * 0.25, O[1] - ry * 0.55)])(c); c.fill()
    c.new_path(); eye_curves(c, x, y, rx, ry, o, m, "bot"); c.set_source_rgba(*INK, 0.8); c.set_line_width(1.0 * LWK); c.stroke()

def brow(c, ex, ey, rx, ry, o, mood, w):
    top = ey - ry
    if mood == "calm": A_, M_, B_ = (ex + o * rx * 1.05, top - 1), (ex, top - 6), (ex - o * rx * 1.1, top - 4)
    elif mood == "fierce": A_, M_, B_ = (ex + o * rx * 1.05, top - 7), (ex, top - 4), (ex - o * rx * 1.2, top + 2.5)
    else: A_, M_, B_ = (ex + o * rx * 1.0, top - 6), (ex, top - 13), (ex - o * rx * 1.0, top - 10)
    c.new_path(); c.move_to(*A_); c.curve_to(*M_, *M_, *B_); c.set_source_rgb(*INK); c.set_line_width(w * LWK); c.stroke()

def mouth(c, cx, cy, mood):
    if mood == "calm":
        c.new_path(); c.move_to(cx + 21, cy + 46.5); c.curve_to(cx + 25, cy + 48, cx + 28, cy + 48, cx + 31, cy + 46)
        c.set_source_rgb(*INK); c.set_line_width(1.5 * LWK); c.stroke()
    elif mood == "fierce":
        t = [poly([(cx + 18, cy + 44), (cx + 33, cy + 42.5), (cx + 31, cy + 50), (cx + 20, cy + 51)])]
        blob(c, t, "#FFFFFF", lw=1.3); line(c, [(cx + 19, cy + 47.3), (cx + 32, cy + 46.3)], 0.9); line(c, [(cx + 25.5, cy + 43.5), (cx + 25.5, cy + 50.5)], 0.8)
    else:
        mo = [ell(cx + 26, cy + 49, 5, 7)]
        blob(c, mo, "#4A1620", lw=1.3); inside(c, mo, "#C8566A", rect(cx + 15, cy + 52, 30, 20))

def draw_head(c, name, mood):
    P = CH[name]; cx, cy = HX, HY; m = dict(EYE_M[mood]); rnd = random.Random(11 if name == "rin" else 23)
    if name == "kage" and mood == "calm": m.update(to=0.72, ti=0.62)
    o = (cx - 4, cy - 4); hb, hs, hd = P["hair"]
    bangs = [(cx + x, cy + y) for x, y in BANGS[name]]
    if name == "rin":
        back = [poly(spikes(o, 250, 30, 13, 48, 80, 14, rnd) + [(cx + 20, cy - 6), (cx - 6, cy + 40)])]
    else:
        tail = poly([(cx - 36, cy - 26), (cx - 88, cy - 34), (cx - 70, cy - 18), (cx - 128, cy - 8), (cx - 92, cy + 2),
                     (cx - 122, cy + 28), (cx - 84, cy + 18), (cx - 98, cy + 50), (cx - 60, cy + 22), (cx - 36, cy + 8)])
        back = [tail, poly(spikes(o, 240, 40, 14, 47, 64, 22, rnd) + [(cx + 20, cy - 6), (cx - 6, cy + 36)])]
    cel(c, back, hs, hs, hd, NONE, rect(-300, cy + 4, 900, 400))
    neck = [poly([(cx - 16, cy + 40), (cx + 10, cy + 44), (cx + 12, cy + 114), (cx - 17, cy + 114)])]
    cel(c, neck, SKIN3[1], SKIN3[1], SKIN3[2], NONE, poly([(cx - 40, cy + 30), (cx + 30, cy + 30), (cx + 30, cy + 72), (cx - 40, cy + 64)]))
    jaw = [(cx - 42, cy + 10), (cx - 30, cy + 44), (cx + 6, cy + 66), (cx + 18, cy + 65), (cx + 40, cy + 42), (cx + 50, cy + 14), (cx + 44, cy - 12)]
    face = [circ(cx, cy, 46), poly(jaw)]
    blob(c, face, SKIN3[0])
    inside(c, face, SKIN3[1], poly([(cx - 90, cy - 90), (cx - 12, cy - 90), (cx - 8, cy + 20), (cx + 6, cy + 50), (cx + 24, cy + 90), (cx - 90, cy + 90)]))
    inside(c, face, SKIN3[2], poly([(cx - 90, cy - 90), (cx - 36, cy - 90), (cx - 32, cy + 50), (cx - 10, cy + 90), (cx - 90, cy + 90)]))
    inside(c, face, SKIN3[1], poly([(x, y + 6) for x, y in bangs] + [(bangs[-1][0], cy - 120), (bangs[0][0], cy - 120)]))
    rim(c, face)
    ear = [ell(cx - 18, cy + 18, 7, 10)]
    cel(c, ear, SKIN3[0], SKIN3[1], SKIN3[2], rect(-300, -300, cx - 18 + 300, 900), rect(-300, cy + 24, 900, 300), lw=1.6)
    line(c, [(cx - 16, cy + 12), (cx - 20, cy + 18), (cx - 16, cy + 24)], 1.2, SKIN3[2])
    if name == "rin":
        for k in range(3): line(c, [(cx + 4 + 4 * k, cy + 30), (cx + 1 + 4 * k, cy + 35)], 1.0, "#E0868A", 0.8)
    else:
        line(c, [(cx - 20, cy + 32), (cx - 34, cy + 20)], 3)
        mk = [poly([(cx - 22, cy + 30), (cx - 4, cy + 27), (cx + 20, cy + 25), (cx + 46, cy + 23), (cx + 50, cy + 30), (cx + 44, cy + 44),
                    (cx + 26, cy + 68), (cx + 6, cy + 68), (cx - 18, cy + 52)])]
        cel(c, mk, *P["mask"], poly([(-300, -300), (cx + 8, -300), (cx + 14, cy + 90), (-300, cy + 90)]), rect(-300, cy + 58, 900, 100))
        line(c, [(cx + 2, cy + 36), (cx + 15, cy + 46)], 2.6, P["mline"]); line(c, [(cx, cy + 45), (cx + 13, cy + 55)], 2.6, P["mline"])
        for k in range(4): line(c, [(cx + 22 + 3.5 * k, cy + 47), (cx + 21 + 3.5 * k, cy + 56)], 1.0)
        line(c, [(cx + 44, cy + 26), (cx + 46, cy + 34)], 1.2, P["mask"][2])
        if mood == "shock":
            line(c, [(cx + 47, cy + 29), (cx + 40, cy + 37), (cx + 43, cy + 43), (cx + 33, cy + 52), (cx + 35, cy + 60)], 1.5)
    for ex, ey, rx, ry, oo in EYES[name]: anime_eye(c, cx + ex, cy + ey, rx, ry, P, m, oo)
    if name == "rin":
        line(c, [(cx + 41, cy + 24), (cx + 44, cy + 30), (cx + 41, cy + 31.5)], 1.4, SKIN3[2]); mouth(c, cx, cy, mood)
    outer = spikes(o, 158, 14, 13, 50, 76, 12, rnd) if name == "rin" else spikes(o, 160, 18, 14, 49, 62, 20, rnd)
    fh = [poly(outer + bangs)]
    cel(c, fh, hb, hs, hd, poly([(-300, -300), (cx - 12, -300), (cx - 12, cy - 30), (cx + 200, cy - 4), (cx + 200, 600), (-300, 600)]),
        rect(-300, -300, cx - 34 + 300, 900))
    band = [polar(o, a, 40 if i % 2 == 0 else 33) for i, a in enumerate(range(140, 36, -8))] + [polar(o, a, 29) for a in range(40, 141, 10)]
    inside(c, fh, P["hair_hi"], poly(band))
    c.save(); c.new_path(); fh[0](c); c.clip()
    for a in (130, 105, 80, 55): line(c, [polar(o, a, 26), polar(o, a + 9, 62)], 1.0, hd)
    c.restore()
    if name == "kage":
        tie = [ell(cx - 52, cy - 10, 6, 12, -10)]
        cel(c, tie, P["obi"][0], P["obi"][1], P["obi"][1], rect(-300, cy - 8, 900, 99), NONE, lw=1.6)
    for ex, ey, rx, ry, oo in EYES[name]: brow(c, cx + ex, cy + ey, rx, ry, oo, mood, 2.5 if mood == "calm" else 3.0)
    if mood == "shock":
        dr = [circ(cx + 58, cy - 6, 4.5), poly([(cx + 54, cy - 5), (cx + 62, cy - 5), (cx + 58, cy - 18)])]
        cel(c, dr, "#BFE3FF", "#8CC3EE", "#6FA6D6", rect(-300, cy - 4, 900, 50), rect(-300, cy - 2.5, 900, 50), lw=1.4)

def head_part(path, name, mood):
    cv = Canvas(300, 280); c = cv.c
    c.save(); c.translate(*HPIV); c.scale(HS, HS); c.translate(-HPIV[0], -HPIV[1]); draw_head(c, name, mood); c.restore()
    c.save(); c.new_path(); c.rectangle(0, HPIV[1] + 9, 300, 100); c.set_operator(cairo.OPERATOR_CLEAR); c.fill(); c.restore()
    cv.save(path)
    return HPIV

def limb(path, length, r1, r2, cols, rw=None, hx=0, extra=None, under=None):
    pad = 10; R = rw or max(r1, r2)
    w, h = 2 * R + 2 * pad, length + r1 + r2 + 2 * pad + hx
    cx, py = R + pad, pad + r1; ey = py + length
    cv = Canvas(w, h); c = cv.c
    if under: under(c, cx, py, ey)
    shape = [circ(cx, py, r1), circ(cx, ey, r2), poly([(cx - r1, py), (cx + r1, py), (cx + r2, ey), (cx - r2, ey)])]
    band = lambda f1, f2: poly([(-9, -9), (cx - f1 * r1, -9), (cx - f1 * r1, py), (cx - f2 * r2, ey), (cx - f2 * r2, h + 9), (-9, h + 9)])
    cel(c, shape, *cols, band(.1, .25), band(.62, .68))
    if extra: extra(c, cx, py, ey)
    cv.save(path)
    return (cx, py), (cx, ey)

def sleeve_extra(P):
    def f(c, cx, py, ey):
        line(c, [(cx - 7, py + 34), (cx + 3, py + 60)], 1.3, P["top"][2]); line(c, [(cx + 6, py + 70), (cx + 9, py + 96)], 1.1, P["top"][2])
    return f
def pleat(P):
    def f(c, cx, py, ey):
        line(c, [(cx - 6, py + 12), (cx - 5, ey + 6)], 1.3, P["pants"][2]); line(c, [(cx + 7, py + 8), (cx + 9, ey + 10)], 1.1, P["pants"][2])
    return f
def forearm_extra(P):
    def f(c, cx, py, ey):
        bd = [poly([(cx - 11.2, ey - 34), (cx + 11.2, ey - 34), (cx + 10.6, ey - 8), (cx - 10.6, ey - 8)])]
        cel(c, bd, *P["bracer"], rect(-9, -9, cx - 2 + 9, 400), rect(-9, -9, cx - 7 + 9, 400), lw=1.8)
        for yy in (ey - 27, ey - 19): line(c, [(cx - 10, yy), (cx + 10, yy - 4)], 1.1, P["bracer"][2])
        hd = [circ(cx, ey, 12)]
        cel(c, hd, *P["hand"], rect(-9, -9, cx - 1 + 9, 400), rect(-9, -9, cx - 7 + 9, 400), lw=1.8)
        line(c, [(cx + 2, ey - 4), (cx + 9, ey + 2)], 1.1, P["hand"][2])
        sl = [circ(cx, py, 18)]
        cel(c, sl, *P["top"], rect(-9, -9, cx - 2 + 9, 400), rect(-9, -9, cx - 11 + 9, 400))
        line(c, [(cx - 8, py + 8), (cx + 4, py + 13)], 1.1, P["top"][2])
    return f
def foot_under(P):
    def f(c, cx, py, ey):
        ft = [ell(cx + 14, ey + 16, 24, 9.5)]
        cel(c, ft, *P["tabi"], rect(-9, ey + 18, 200, 40), rect(-9, ey + 22, 200, 40), lw=1.8)
        line(c, [(cx + 6, ey + 12), (cx + 18, ey + 20)], 2, P["strap"])
    return f

def torso(path, P, name):
    cv = Canvas(240, 280); c = cv.c
    if P["scarf"]:
        tail = [poly([(104, 50), (70, 56), (34, 66), (8, 92), (32, 86), (16, 120), (48, 94), (44, 114), (74, 84), (104, 70)])]
        cel(c, tail, *P["scarf"], rect(-9, 84, 300, 200), rect(-9, 100, 300, 200))
    neck = [poly([(108, 18), (132, 18), (134, 64), (106, 64)])]
    blob(c, neck, SKIN3[1]); inside(c, neck, SKIN3[2], rect(-9, -9, 300, 40))
    body = [poly([(96, 52), (144, 52), (170, 80), (164, 150), (152, 196), (156, 234), (84, 234), (88, 196), (76, 150), (70, 80)])]
    blob(c, body, P["top"][0])
    inside(c, body, P["pants"][0], rect(-9, 196, 300, 100))
    inside(c, body, P["top"][1], poly([(-9, -9), (112, -9), (106, 196), (-9, 196)]))
    inside(c, body, P["pants"][1], poly([(-9, 196), (110, 196), (114, 300), (-9, 300)]))
    inside(c, body, P["top"][2], rect(-9, -9, 97, 205))
    inside(c, body, P["pants"][2], rect(-9, 196, 104, 100))
    inside(c, body, P["inner"], poly([(104, 52), (140, 52), (122, 102)]))
    inside(c, body, P["obi"][0], rect(-9, 178, 300, 20))
    inside(c, body, P["obi"][1], rect(-9, 178, 113, 20))
    c.save(); c.new_path(); body[0](c); c.clip()
    line(c, [(104, 52), (128, 130)], 2.0); line(c, [(140, 52), (118, 104)], 2.0)
    line(c, [(60, 178), (180, 178)], 1.8); line(c, [(60, 198), (180, 198)], 1.8)
    line(c, [(150, 112), (158, 146)], 1.3, P["top"][2]); line(c, [(98, 130), (92, 166)], 1.3, P["top"][2])
    line(c, [(120, 200), (118, 234)], 1.3, P["pants"][2]); line(c, [(140, 202), (144, 234)], 1.3, P["pants"][2])
    c.restore()
    rim(c, body)
    if name == "rin":
        bd = [poly([(98, 46), (146, 46), (152, 62), (124, 74), (94, 64)])]
        cel(c, bd, *P["scarf"], rect(-9, 60, 300, 40), rect(-9, -9, 115, 200))
    else:
        col = [poly([(98, 46), (142, 46), (152, 64), (120, 72), (90, 64)])]
        cel(c, col, *P["top"], rect(-9, -9, 123, 200), rect(-9, 62, 300, 40))
        line(c, [(92, 62), (120, 70), (150, 62)], 2, P["obi"][0])
        knot = [poly([(150, 182), (164, 196), (160, 228), (150, 222), (146, 198)])]
        cel(c, knot, P["obi"][0], P["obi"][1], P["obi"][1], rect(-9, 206, 300, 60), rect(-9, 222, 300, 60), lw=1.8)
    cv.save(path)
    return {"pivot": (120, 214), "neck": (120, 36), "sh_f": (148, 82), "sh_b": (92, 82), "hip_f": (134, 210), "hip_b": (106, 210)}

def sword(path, P):
    cv = Canvas(380, 70); c = cv.c; gx, gy = 50, 35
    off = lambda t: -10 * t * t; x0, x1, N = 108, 350, 16
    X = lambda i: x0 + (x1 - x0) * i / N
    top = [(X(i), gy - 6 + off(i / N)) for i in range(N + 1)]
    bot = [(X(i), gy + 6 + off(i / N)) for i in reversed(range(N + 1))]
    tip = (x1 + 18, gy - 3 + off(1))
    blade = [poly(top + [tip] + bot)]
    s0, s1, s2 = P["steel"]
    blob(c, blade, s0, lw=1.8)
    inside(c, blade, s1, poly(top + [tip] + [(X(i), gy - 1.5 + off(i / N)) for i in reversed(range(N + 1))]))
    inside(c, blade, s2, poly(top + [tip] + [(X(i), gy - 4 + off(i / N)) for i in reversed(range(N + 1))]))
    inside(c, blade, "#F6FAFF", poly([(X(i), gy + 2.2 + 1.2 * math.sin(i * 1.7) + off(i / N)) for i in range(N + 1)] + [tip] + bot))
    rim(c, blade, d=0, up=1.5)
    hb = [rect(x0 - 7, gy - 7, 9, 14)]; cel(c, hb, "#D9B45A", "#A8843A", "#A8843A", rect(0, gy + 2, 400, 40), NONE, lw=1.4)
    ts = [ell(98, gy, 6, 17)]; cel(c, ts, P["guard"], "#00000000"[0:7] if False else P["guard"], P["guard"], NONE, NONE, lw=1.6)
    inside(c, ts, "#000000", rect(0, gy + 4, 400, 40), 0.35)
    hd = [circ(16, gy, 10), rect(16, gy - 10, 76, 20)]
    blob(c, hd, P["wrap"], lw=1.8)
    for x in range(24, 88, 12):
        c.new_path(); poly([(x, gy), (x + 5, gy - 6), (x + 10, gy), (x + 5, gy + 6)])(c); c.set_source_rgb(*rgb(P["diam"])); c.fill()
    inside(c, hd, "#000000", rect(0, gy + 4, 400, 40), 0.3)
    rim(c, hd, d=0, up=1.4)
    pm = [ell(8, gy, 5, 10)]; cel(c, pm, P["guard"], P["guard"], P["guard"], NONE, NONE, lw=1.4)
    cv.save(path)
    return (gx, gy)

def build(name):
    global K
    P = CH[name]; d = os.path.join(OUT, "chars", name); parts = {}
    sc = lambda v: [round(v[0] * S, 2), round(v[1] * S, 2)]
    def add(part, pivot, parent, attach, z):
        parts[part] = {"file": part + ".png", "pivot": sc(pivot), "parent": parent, "attach": sc(attach), "z": z}
    K = 1.0
    t = torso(f"{d}/torso.png", P, name)
    for mood in MOODS: hp = head_part(f"{d}/head_{mood}.png", name, mood)
    shutil.copyfile(f"{d}/head_calm.png", f"{d}/head.png")
    sp = sword(f"{d}/sword.png", P)
    e = {}
    for sd in "fb":
        K = 1.0 if sd == "f" else 0.78
        e["aU" + sd] = limb(f"{d}/arm_upper_{sd}.png", 110, 18, 15, P["top"], extra=sleeve_extra(P))
        e["aL" + sd] = limb(f"{d}/arm_lower_{sd}.png", 98, 12, 10, P["fore"], rw=19, hx=4, extra=forearm_extra(P))
        e["lU" + sd] = limb(f"{d}/leg_upper_{sd}.png", 145, 21, 18, P["pants"], extra=pleat(P))
        e["lL" + sd] = limb(f"{d}/leg_lower_{sd}.png", 140, 18, 19, P["pants"], rw=42, hx=8, under=foot_under(P), extra=pleat(P))
    K = 1.0
    add("torso", t["pivot"], None, (0, 0), 5)
    add("head", hp, "torso", t["neck"], 8)
    Z = {"f": (10, 11, 7, 6), "b": (1, 0, 3, 2)}
    for sd in "fb":
        zu, zl, zlu, zll = Z[sd]
        add(f"arm_upper_{sd}", e["aU" + sd][0], "torso", t["sh_" + sd], zu)
        add(f"arm_lower_{sd}", e["aL" + sd][0], f"arm_upper_{sd}", e["aU" + sd][1], zl)
        add(f"leg_upper_{sd}", e["lU" + sd][0], "torso", t["hip_" + sd], zlu)
        add(f"leg_lower_{sd}", e["lL" + sd][0], f"leg_upper_{sd}", e["lU" + sd][1], zll)
    add("sword", sp, "arm_lower_f", e["aLf"][1], 9)
    json.dump({"root": "torso", "parts": parts}, open(f"{d}/rig.json", "w"), indent=1)

# ---------- الخلفيات (2880x1080، نفس مقاسات اليوم 4) ----------
def leaf(c, x, y, ang, L, col, alpha=1.0):
    a = math.radians(ang); ux, uy = math.cos(a), -math.sin(a); vx, vy = -uy, ux; wd = L * 0.13
    pts = [(x, y), (x + ux * L * .35 + vx * wd, y + uy * L * .35 + vy * wd), (x + ux * L, y + uy * L), (x + ux * L * .35 - vx * wd, y + uy * L * .35 - vy * wd)]
    c.new_path(); poly(pts)(c); c.set_source_rgba(*rgb(col), alpha); c.fill()

def stalk(c, x, w, lean, cols, rimc, rnd, lw=0, gap=(120, 170), y1=GY + 30):
    base, shd, deep = cols
    st = [poly([(x - w / 2, y1), (x - w / 2 + lean, -30), (x + w / 2 + lean, -30), (x + w / 2, y1)])]
    X = lambda y, f: x + f * w + lean * (y1 - y) / (y1 + 30)
    reg = lambda f: poly([(X(y1, -2), y1), (X(-30, -2), -30), (X(-30, f), -30), (X(y1, f), y1)])
    if lw: cel(c, st, base, shd, deep, reg(-.05), reg(-.32), lw=lw, rimit=False)
    else:
        c.new_path(); st[0](c); c.set_source_rgb(*rgb(base)); c.fill(); inside(c, st, shd, reg(-.05)); inside(c, st, deep, reg(-.32))
    rim(c, st, d=max(1.5, w * .1), up=0, color=rimc, alpha=.9)
    nodes, y = [], y1 - rnd.uniform(40, 120)
    while y > 0:
        xx = X(y, 0)
        line(c, [(xx - w / 2 + 1, y), (xx + w / 2 - 1, y)], max(1.5, w * .09), deep)
        line(c, [(xx - w / 2 + 2, y - max(2, w * .08)), (xx + w / 2 - 2, y - max(2, w * .08))], max(1, w * .05), rimc, .45)
        nodes.append((xx, y)); y -= rnd.uniform(*gap)
    return nodes

def fog(c, H, a):
    g = cairo.LinearGradient(0, 0, 0, H)
    for o_, al in ((0, 0), (.4, 0), (.8, a), (1, a)): g.add_color_stop_rgba(o_, .3, .45, .68, al)
    c.set_source(g); c.paint()

def cloud(c, x, y, w, rnd):
    parts = [rect(x, y - 6, w, 30), circ(x, y + 9, 15), circ(x + w, y + 9, 15)]
    n = max(3, int(w / 70))
    for i in range(n):
        bx = x + w * (i + .5) / n + rnd.uniform(-15, 15); r = max(16, rnd.uniform(26, 52) * (1 - abs(i - (n - 1) / 2) / (n * .9)))
        parts.append(circ(bx, y + 4 - r * .35, r))
    for p in parts: c.new_path(); p(c); c.set_source_rgb(*rgb("#1C2A48")); c.fill()
    inside(c, parts, "#131E36", rect(x - 80, y + 8, w + 160, 60)); inside(c, parts, "#0E172B", rect(x - 80, y + 18, w + 160, 60))
    rim(c, parts, d=0, up=5, color="#9CC4F0", alpha=.85)

def backgrounds():
    W, H = 2880, 1080; d = os.path.join(OUT, "bg"); rnd = random.Random(5)
    cv = Canvas(W, H); c = cv.c
    g = cairo.LinearGradient(0, 0, 0, H)
    for o_, h in ((0, "#050916"), (.4, "#0C1730"), (.72, "#182B4C"), (1, "#24395E")): g.add_color_stop_rgb(o_, *rgb(h))
    c.set_source(g); c.paint()
    for _ in range(170):
        c.new_path(); circ(rnd.uniform(0, W), rnd.uniform(0, H * .6), rnd.uniform(.6, 1.8))(c); c.set_source_rgba(.85, .92, 1, rnd.uniform(.3, .9)); c.fill()
    mx, my = MOON
    rg = cairo.RadialGradient(mx, my, 80, mx, my, 620)
    rg.add_color_stop_rgba(0, .62, .8, 1, .38); rg.add_color_stop_rgba(.35, .45, .62, .9, .14); rg.add_color_stop_rgba(1, .3, .45, .8, 0)
    c.set_source(rg); c.paint()
    mo = [circ(mx, my, 92)]
    c.new_path(); mo[0](c); c.set_source_rgb(*rgb("#C6D3EC")); c.fill()
    inside(c, mo, "#EEF4FF", circ(mx + 16, my - 12, 90))
    for dx, dy, r in ((-30, 10, 16), (20, 34, 10), (-6, -40, 12), (36, -8, 8), (-48, -22, 7)): inside(c, mo, "#B4C3E0", ell(mx + dx, my + dy, r, r * .8))
    for x, y, w in ((120, 180, 420), (620, 420, 300), (900, 140, 360), (1380, 330, 380), (2000, 200, 480), (2350, 470, 340),
                    (1750, 560, 260), (300, 600, 380), (2600, 120, 250), (1100, 620, 300)): cloud(c, x, y, w, rnd)
    cv.save(f"{d}/sky.png")
    cv = Canvas(W, H); c = cv.c
    for n, cols, rimc, wr, gapm, lcol in ((58, ("#22375C", "#1C2F50", "#172843"), "#4F74A6", (7, 14), 230, "#203457"),
                                          (30, ("#122039", "#0E192E", "#0A1324"), "#6C9AD3", (14, 22), 300, "#111D34")):
        for _ in range(n):
            x = rnd.uniform(0, W)
            if abs(x - MOON[0]) < gapm: x += 2 * gapm * rnd.choice((-1, 1))
            nodes = stalk(c, x, rnd.uniform(*wr), rnd.uniform(-25, 25), cols, rimc, rnd, gap=(80, 130), y1=GY + 40)
            for nx, ny in nodes:
                if ny < 520 and rnd.random() < .45:
                    for _ in range(rnd.randint(3, 6)):
                        leaf(c, nx, ny, rnd.uniform(160, 220) if rnd.random() < .5 else rnd.uniform(-40, 20), rnd.uniform(28, 50), lcol)
        fog(c, H, .42 if lcol == "#203457" else .22)
    cv.save(f"{d}/mountains.png")
    cv = Canvas(W, H); c = cv.c
    xs = [(x, rnd.uniform(40, 54)) for x in (150, 430, 700, 2200, 2480, 2760)]
    for x, w in xs:
        nodes = stalk(c, x, w, rnd.uniform(-18, 18), ("#1B2B47", "#121E34", "#0A1222"), "#9AD8FF", rnd, lw=2.2, gap=(150, 200), y1=GY + 20)
        for nx, ny in nodes[1:3]:
            sd = rnd.choice((-1, 1))
            line(c, [(nx, ny), (nx + sd * 70, ny - 40)], 3, "#16243C")
            for _ in range(4): leaf(c, nx + sd * 70, ny - 40, (200 if sd < 0 else -20) + rnd.uniform(-35, 35), rnd.uniform(60, 95), "#15233B")
    ty = lambda x: GY + 5 * math.sin(x / 380)
    top = [(x, ty(x)) for x in range(0, W + 1, 20)]
    gp = poly(top + [(W, H), (0, H)])
    gg = cairo.LinearGradient(0, GY, 0, H); gg.add_color_stop_rgb(0, *rgb("#16253D")); gg.add_color_stop_rgb(1, *rgb("#0A111E"))
    c.new_path(); gp(c); c.set_source(gg); c.fill()
    c.save(); c.new_path(); gp(c); c.clip()
    for _ in range(50):
        x = rnd.uniform(0, W); line(c, [(x, GY), (x, GY + rnd.uniform(60, 180))], rnd.uniform(3, 8), "#2A4268", .25)
    for x, w in xs:
        rg = cairo.LinearGradient(0, GY, 0, GY + 280); rg.add_color_stop_rgba(0, *rgb("#3A5884"), .6); rg.add_color_stop_rgba(1, *rgb("#3A5884"), 0)
        c.new_path(); c.rectangle(x - w / 2, GY, w, 280); c.set_source(rg); c.fill()
        line(c, [(x + w * .35, GY + 4), (x + w * .35, GY + 200)], w * .12, "#9AD8FF", .25)
    for k in range(26):
        y = GY + 8 + k * k * .45 + k * 6
        c.new_path(); c.move_to(0, y); c.line_to(W, y); c.set_source(gg); c.set_line_width(2 + k * .15); c.stroke()
    for k in range(16):
        y = GY + 10 + k * 14 + k * k * .6; wd = 140 - k * 7 + rnd.uniform(-20, 20)
        line(c, [(MOON[0] - wd / 2 + rnd.uniform(-10, 10), y), (MOON[0] + wd / 2, y)], 3 + k * .15, "#CFE3FF", max(.08, .8 - k * .05))
    for _ in range(9):
        x, y = rnd.uniform(100, W - 100), rnd.uniform(GY + 60, H - 40); rx = rnd.uniform(90, 220); ry = rx * rnd.uniform(.12, .18)
        pd = [ell(x, y, rx, ry)]
        c.new_path(); pd[0](c); c.set_source_rgba(*rgb("#223A5E"), .85); c.fill()
        inside(c, pd, "#4C73A6", ell(x + rx * .2, y - ry * .9, rx * .7, ry * .5), .6)
        c.new_path(); ell(x - rx * .2, y, rx * .35, ry * .45)(c); c.set_source_rgba(*rgb("#7FA6D8"), .45); c.set_line_width(1.5); c.stroke()
    c.restore()
    line(c, top, 3, "#3E5C86")
    for _ in range(170):
        x = rnd.uniform(0, W); y = ty(x) + 2
        for k in (-1, 0, 1):
            c.new_path(); poly([(x + k * 4 - 2, y), (x + k * 7 + rnd.uniform(-2, 2), y - rnd.uniform(8, 22)), (x + k * 4 + 2, y)])(c)
            c.set_source_rgb(*rgb("#0A1322")); c.fill()
    cv.save(f"{d}/ground.png")

# ---------- الكلوز-أب 1920x1080 ----------
def vignette(c):
    rg = cairo.RadialGradient(960, 540, 320, 960, 540, 1150); rg.add_color_stop_rgba(0, 0, 0, 0, 0); rg.add_color_stop_rgba(1, 0, 0, 0, .6)
    c.set_source(rg); c.paint()

def closeup_head(path, name, mood, k, focus, tint):
    global LWK, RIMF
    cv = Canvas(1920, 1080); c = cv.c; rnd = random.Random(5)
    g = cairo.LinearGradient(0, 0, 0, 1080)
    for o_, h in zip((0, .6, 1), tint): g.add_color_stop_rgb(o_, *rgb(h))
    c.set_source(g); c.paint()
    rg = cairo.RadialGradient(1700, 120, 40, 1700, 120, 900); rg.add_color_stop_rgba(0, .7, .85, 1, .45); rg.add_color_stop_rgba(1, .4, .6, .9, 0)
    c.set_source(rg); c.paint()
    for _ in range(9):
        c.new_path(); c.rectangle(rnd.uniform(0, 1920), 0, rnd.uniform(30, 80), 1080); c.set_source_rgba(*rgb(tint[0]), .55); c.fill()
    LWK, RIMF = 8 / (LW * k), 1.8
    c.save(); c.translate(960, 540); c.scale(k, k); c.translate(-(HX + focus[0]), -(HY + focus[1])); draw_head(c, name, mood); c.restore()
    LWK, RIMF = 1.0, 1.0
    vignette(c); cv.save(path)

def closeup_blade(path):
    global LWK, RIMF
    cv = Canvas(1920, 1080); c = cv.c; rnd = random.Random(9); P = CH["rin"]
    g = cairo.LinearGradient(0, 0, 0, 1080)
    for o_, h in ((0, "#070D1C"), (.55, "#132446"), (1, "#081022")): g.add_color_stop_rgb(o_, *rgb(h))
    c.set_source(g); c.paint()
    for _ in range(30):
        x, y, r = rnd.uniform(0, 1920), rnd.uniform(0, 1080), rnd.uniform(18, 90); a = rnd.uniform(.08, .3)
        rg = cairo.RadialGradient(x, y, 0, x, y, r)
        rg.add_color_stop_rgba(0, .6, .78, 1, a); rg.add_color_stop_rgba(.85, .6, .78, 1, a * .7); rg.add_color_stop_rgba(1, .6, .78, 1, 0)
        c.new_path(); circ(x, y, r)(c); c.set_source(rg); c.fill()
    rg = cairo.RadialGradient(1650, 80, 30, 1650, 80, 800); rg.add_color_stop_rgba(0, .7, .85, 1, .35); rg.add_color_stop_rgba(1, .4, .6, .9, 0)
    c.set_source(rg); c.paint()
    LWK, RIMF = 1.8, 1.0
    c.save(); c.translate(960, 560); c.rotate(math.radians(-7))
    L0, L1, T, N = -800, 900, 46, 40
    off = lambda t: -36 * t * t; X = lambda i: L0 + (L1 - L0) * i / N
    top = [(X(i), -T + off(i / N)) for i in range(N + 1)]
    bot = [(X(i), T + off(i / N)) for i in reversed(range(N + 1))]
    tip = (L1 + 90, -T * .5 + off(1))
    hd = [rect(L0 - 420, -40, 340, 80)]
    blob(c, hd, P["wrap"])
    for x in range(L0 - 410, L0 - 90, 44):
        c.new_path(); poly([(x, 0), (x + 20, -26), (x + 40, 0), (x + 20, 26)])(c); c.set_source_rgb(*rgb(P["diam"])); c.fill()
    inside(c, hd, "#000000", rect(L0 - 500, 12, 600, 60), .35)
    ts = [ell(L0 - 64, 0, 22, 150)]; cel(c, ts, P["guard"], "#A8843A", "#7E6128", rect(-2000, 40, 4000, 400), rect(-2000, 100, 4000, 400))
    blade = [poly(top + [tip] + bot)]
    s0, s1, s2 = P["steel"]
    blob(c, blade, s0)
    inside(c, blade, s1, poly(top + [tip] + [(X(i), -T * .2 + off(i / N)) for i in reversed(range(N + 1))]))
    inside(c, blade, s2, poly(top + [tip] + [(X(i), -T * .7 + off(i / N)) for i in reversed(range(N + 1))]))
    inside(c, blade, "#F4F8FF", poly([(X(i), T * .3 + 7 * math.sin(i * 1.3) + off(i / N)) for i in range(N + 1)] + [tip] + bot))
    for a, b in ((-300, -230), (420, 470)): inside(c, blade, "#FFFFFF", poly([(a, -200), (b, -200), (b - 120, 200), (a - 120, 200)]), .28)
    line(c, [(X(i), T - 6 + off(i / N)) for i in range(N + 1)], 1.2, "#FFFFFF", .8)
    rim(c, blade, d=0, up=3)
    hb = [rect(L0 - 44, -T - 8, 46, 2 * T + 16)]; cel(c, hb, "#D9B45A", "#A8843A", "#7E6128", rect(-2000, 10, 4000, 400), rect(-2000, 40, 4000, 400))
    dx_ = 300; dy_ = T + off((dx_ - L0) / (L1 - L0)) - 4
    for drop in ([circ(dx_, dy_ + 58, 30), poly([(dx_ - 8, dy_), (dx_ + 8, dy_), (dx_ + 29, dy_ + 50), (dx_ - 29, dy_ + 50)])],
                 [circ(dx_, dy_ + 200, 13), poly([(dx_, dy_ + 168), (dx_ + 12, dy_ + 196), (dx_ - 12, dy_ + 196)])]):
        blob(c, drop, "#9CC2EC")
        inside(c, drop, "#5E86BA", poly([(dx_ - 40, dy_), (dx_ - 4, dy_), (dx_ - 12, dy_ + 230), (dx_ - 40, dy_ + 230)]))
        inside(c, drop, "#DCEEFF", rect(dx_ - 40, dy_ + 70, 80, 40)); inside(c, drop, "#DCEEFF", rect(dx_ - 40, dy_ + 205, 80, 20))
        inside(c, drop, "#FFFFFF", ell(dx_ - 11, dy_ + 50, 7, 11, 20)); inside(c, drop, "#FFFFFF", circ(dx_ + 12, dy_ + 72, 4))
        inside(c, drop, "#FFFFFF", ell(dx_ - 4, dy_ + 194, 3, 5))
        rim(c, drop, d=2, up=0)
    sx = -150; sy = -T + off((sx - L0) / (L1 - L0))
    dm = [ell(sx, sy - 4, 26, 13)]; blob(c, dm, "#9CC2EC"); inside(c, dm, "#5E86BA", rect(sx - 40, sy - 2, 80, 30)); inside(c, dm, "#FFFFFF", ell(sx - 8, sy - 10, 7, 3))
    for _ in range(7):
        sp = [circ(sx + rnd.uniform(-110, 110), sy - rnd.uniform(30, 140), rnd.uniform(3, 7))]; blob(c, sp, "#BFE0FF", lw=1)
    c.restore()
    LWK, RIMF = 1.0, 1.0
    vignette(c); cv.save(path)

def closeups():
    d = os.path.join(OUT, "closeups")
    closeup_head(f"{d}/rin_eyes.png", "rin", "fierce", 28, (24, 11), ("#060B18", "#13213F", "#0A1224"))
    closeup_head(f"{d}/kage_mask.png", "kage", "fierce", 13, (22, 30), ("#0E0716", "#1F1233", "#120A1E"))
    closeup_blade(f"{d}/blade_drop.png")

# ---------- الفحص: تركيب الهيكل من rig.json ----------
from PIL import Image, ImageDraw, ImageFont
def mm(A_, B_): return [[sum(A_[i][k] * B_[k][j] for k in range(3)) for j in range(3)] for i in range(3)]
def Tm(x, y): return [[1, 0, x], [0, 1, y], [0, 0, 1]]
def Rm(dg):
    a = math.radians(dg); co, si = math.cos(a), math.sin(a); return [[co, si, 0], [-si, co, 0], [0, 0, 1]]
def Fm(f): return [[f, 0, 0], [0, 1, 0], [0, 0, 1]]
def inv(M):
    a, b, c, d, e, f = M[0][0], M[0][1], M[0][2], M[1][0], M[1][1], M[1][2]; det = a * e - b * d
    return (e / det, -b / det, (b * f - c * e) / det, -d / det, a / det, (c * d - a * f) / det)

def render(canvas, name, x, y, flip=False, pose=None, dots=False):
    pose = pose or {}; d = os.path.join(OUT, "chars", name)
    parts = json.load(open(f"{d}/rig.json"))["parts"]; Wd = {}
    def wm(n):
        if n not in Wd:
            p = parts[n]; px, py = p["pivot"]
            base = mm(Tm(x, y), Fm(-1 if flip else 1)) if p["parent"] is None else mm(wm(p["parent"]), Tm(*p["attach"]))
            Wd[n] = mm(base, mm(Rm(pose.get(n, 0)), Tm(-px, -py)))
        return Wd[n]
    for n in sorted(parts, key=lambda n: parts[n]["z"]):
        im = Image.open(f"{d}/{parts[n]['file']}").convert("RGBA")
        canvas.alpha_composite(im.transform(canvas.size, Image.Transform.AFFINE, inv(wm(n)), resample=Image.Resampling.BICUBIC))
    if dots:
        dr = ImageDraw.Draw(canvas)
        for n, p in parts.items():
            if p["parent"]:
                M = wm(n); px, py = p["pivot"]
                jx, jy = M[0][0] * px + M[0][1] * py + M[0][2], M[1][0] * px + M[1][1] * py + M[1][2]
                dr.ellipse((jx - 4 * S, jy - 4 * S, jx + 4 * S, jy + 4 * S), fill=(0, 255, 255, 255))

def joint_check():
    bad = []
    for name in CH:
        d = os.path.join(OUT, "chars", name); parts = json.load(open(f"{d}/rig.json"))["parts"]
        img = {n: Image.open(f"{d}/{p['file']}").convert("RGBA") for n, p in parts.items()}
        for n, p in parts.items():
            pairs = [(n, p["pivot"])] + ([(p["parent"], p["attach"])] if p["parent"] else [])
            for who, (jx, jy) in pairs:
                for a in range(0, 360, 45):
                    q = (int(jx + 8 * S * math.cos(math.radians(a))), int(jy + 8 * S * math.sin(math.radians(a))))
                    if img[who].getpixel(q)[3] < 250: bad.append(f"{name}:{n}->{who}@{q}")
        jx, jy = parts["head"]["pivot"]
        for mood in MOODS:
            im = Image.open(f"{d}/head_{mood}.png").convert("RGBA")
            if im.size != img["head"].size: bad.append(f"{name}:head_{mood} size {im.size}")
            for a in range(0, 360, 45):
                q = (int(jx + 8 * S * math.cos(math.radians(a))), int(jy + 8 * S * math.sin(math.radians(a))))
                if im.getpixel(q)[3] < 250: bad.append(f"{name}:head_{mood}@{q}")
    return bad

STAND = {"arm_upper_f": 15, "arm_lower_f": 25, "arm_upper_b": 5}
STRIKE = {"torso": -8, "head": 6, "arm_upper_f": 60, "arm_lower_f": 30, "sword": -50, "arm_upper_b": 50, "arm_lower_b": 35,
          "leg_upper_f": 43, "leg_lower_f": -38, "leg_upper_b": -22, "leg_lower_b": -12}

def check():
    W, H = round(1920 * S), round(1080 * S); x0 = round(480 * S); HIP = 650 * S; st = {}
    for n in CH:
        tmp = Image.new("RGBA", (round(1200 * S), round(1200 * S))); render(tmp, n, 600 * S, HIP)
        b = tmp.getbbox()
        st[n] = dict(height=round((b[3] - b[1]) / S), hip_to_feet=round((b[3] - HIP) / S), top_above_hip=round((HIP - b[1]) / S),
                     width=round((b[2] - b[0]) / S), heads=round((b[3] - b[1]) / S / ((46 + 66) * HS), 2), feet_y_at_hip650=round(650 + (b[3] - HIP) / S))
        print(n, st[n])
    sc = Image.new("RGBA", (W, H))
    for L in ("sky", "mountains", "ground"): sc.alpha_composite(Image.open(f"{OUT}/bg/{L}.png").convert("RGBA").crop((x0, 0, x0 + W, H)))
    render(sc, "rin", 330 * S, HIP, pose=STAND)
    render(sc, "rin", 740 * S, HIP + 18 * S, pose=STRIKE, dots=True)
    render(sc, "kage", 1180 * S, HIP + 18 * S, flip=True, pose=STRIKE, dots=True)
    render(sc, "kage", 1590 * S, HIP, flip=True, pose=STAND)
    dr = ImageDraw.Draw(sc)
    dr.line((0, GY * S, 70 * S, GY * S), fill=(255, 140, 0, 255), width=max(1, round(3 * S)))
    for n, x in (("rin", 330), ("kage", 1590)):
        fy = HIP + st[n]["hip_to_feet"] * S; dr.line(((x - 90) * S, fy, (x + 90) * S, fy), fill=(255, 220, 0, 255), width=max(1, round(2 * S)))
    board = Image.new("RGB", (1920, 1780), (14, 16, 24))
    board.paste(sc.convert("RGB").resize((1920, 1080), Image.Resampling.LANCZOS), (0, 0))
    try: font = ImageFont.truetype(FONT, 22)
    except OSError: font = ImageFont.load_default()
    i = 0
    for n in CH:
        jx, jy = json.load(open(f"{OUT}/chars/{n}/rig.json"))["parts"]["head"]["pivot"]
        for mood in MOODS:
            im = Image.open(f"{OUT}/chars/{n}/head_{mood}.png").convert("RGBA"); w0 = im.width
            im.thumbnail((310, 290)); r = im.width / w0
            tile = Image.new("RGBA", (320, 340), (36, 44, 64, 255)); ox, oy = (320 - im.width) // 2, 44
            tile.alpha_composite(im, (ox, oy)); td = ImageDraw.Draw(tile)
            td.ellipse((ox + jx * r - 4, oy + jy * r - 4, ox + jx * r + 4, oy + jy * r + 4), fill=(0, 255, 255, 255))
            td.text((10, 8), f"{n} / {mood}", font=font, fill=(235, 240, 250, 255))
            board.paste(tile.convert("RGB"), (i * 320, 1080)); i += 1
    for j, cl in enumerate(("rin_eyes", "kage_mask", "blade_drop")):
        board.paste(Image.open(f"{OUT}/closeups/{cl}.png").convert("RGB").resize((640, 360), Image.Resampling.LANCZOS), (j * 640, 1420))
    board.save(f"{OUT}/chars_check.png"); print("check ->", f"{OUT}/chars_check.png")
    return st

for n in CH: build(n)
backgrounds()
closeups()
bad = joint_check()
print("joint check:", "OK (all pivots/attach + 3 faces inside opaque discs r=8)" if not bad else bad[:12])
if A.check:
    st = check()
    if A.stats: json.dump(dict(st, ground_edge_y=GY, ground_wave=5, scale=S), open(A.stats, "w"), indent=1)
sys.exit(1 if bad else 0)
