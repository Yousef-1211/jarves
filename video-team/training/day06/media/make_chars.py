#!/usr/bin/env python3
"""اليوم 6: "هانا" (شخصية أصلية) بثلاث زوايا cut-out + 4 وجوه لكل زاوية + فصل نهاري + كلوز-أب العيون.
python3 make_chars.py [--scale 1.0] [--check] [--stats PATH]
الواجهة: media/chars/hana/<side|q34|front>/rig.json + أجزاؤه (نفس صيغة الأيام 4-5: file/pivot/parent/attach/z، و"meta" إضافي).
  side وq34: الوجه نحو يمين الشاشة؛ الأطراف _f (القريبة؛ الذراع فوق الجذع) و_b (البعيدة، أغمق، خلف الجذع).
  front: الأطراف _l/_r = يسار/يمين **الشاشة** (لا يسار الشخصية).
  زوايا pose بالدرجات، الموجب = عكس عقارب الساعة على الشاشة (الطرف المتدلي يتحرك نحو اليمين).
  head_<calm|talk|smile|shock>.png بنفس المقاس والـpivot؛ head.png = calm؛ talk = فم مفتوح يُبدَّل مع calm.
التشريح (وحدات "جسم" عند scale 1، قمة الشعر = 0): الذقن 105، الياقة 132 (رقبة مرئية 27 ≈ 0.25 رأس)، الكتف 160،
  الخصر 266، pivot الجذع 310، مفصل الورك 336، الركبة 511، الكاحل 660، باطن الحذاء 686 => ~6.5 رأس.
  الأطراف taper(): منحنيات bezier بين دائرتي المفصل (أعرض عند الكتف/الفخذ)، ودوائر المفاصل بلون القطعة؛
  الأفخاذ تحت الجذع (التنورة) في z، والذراعان داخل كمّ السترة حتى الرسغ، ويدان بأربع أصابع وإبهام.
الخلفيات (2880x1080 x scale): bg/wall.png (جدار+نوافذ مشمسة+أرضية، معتم)، bg/board.png (سبورة خضراء، شفاف)،
  bg/desks.png (صف مقاعد أمامي، شفاف)، bg/outside.png (فناء وأشجار)، bg/layout.json (داخل السبورة، خط الأرضية).
الكلوز-أب: closeups/hana_eyes.png 1920x1080 بإعادة رسم الرأس الأمامي (shock) مكبّرًا x15."""
import argparse, json, math, os, random, shutil, sys
import cairocffi as cairo
from PIL import Image, ImageDraw, ImageFont

ap = argparse.ArgumentParser()
ap.add_argument("--scale", type=float, default=1.0)
ap.add_argument("--out", default=os.path.dirname(os.path.abspath(__file__)))
ap.add_argument("--check", action="store_true")
ap.add_argument("--stats", default="")
A = ap.parse_args()
S, OUT = A.scale, A.out
FONT = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "../../../assets/fonts/Tajawal-Bold.ttf"))
INK = (0x1E / 255, 0x14 / 255, 0x22 / 255)
LW, OFF = 2.0, (-1.1, 1.1)
RIM = "#FFF1CC"
K, LWK, RIMF = 1.0, 1.0, 1.0
GY = 720
VIEWS = ("side", "q34", "front"); MOODS = ("calm", "talk", "smile", "shock")
NECK_ATT, COLLAR, PELVIS, HIP_Y = 122, 132, 310, 336
UARM, FARM, THIGH, SHIN = 116, 100, 175, 149
HC, HPY, TOFF = (170, 140), 70, (130, -100)
WINS = [(90, 610), (2270, 2790)]
BOARD = (782, 162, 2098, 578)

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
def cap(x1, y1, x2, y2, r):
    def f(c):
        a = math.atan2(y2 - y1, x2 - x1)
        c.new_sub_path(); c.arc(x2, y2, r, a - math.pi / 2, a + math.pi / 2); c.arc(x1, y1, r, a + math.pi / 2, a + 3 * math.pi / 2); c.close_path()
    return f
def taper(cx, py, ey, r1, r2, bl=0.0, br=0.0):
    """طرف مستدق بمنحنيين: bl/br = انتفاخ العضلة يسارًا/يمينًا (لا مستطيل)."""
    L = ey - py
    def f(c):
        c.move_to(cx - r1, py)
        c.curve_to(cx - r1 - bl, py + .35 * L, cx - r2 - bl * .7, py + .7 * L, cx - r2, ey)
        c.line_to(cx + r2, ey)
        c.curve_to(cx + r2 + br * .7, py + .7 * L, cx + r1 + br, py + .35 * L, cx + r1, py)
        c.close_path()
    return f
def clipto(c, paths):
    c.new_path()
    for p in paths: p(c)
    c.clip()

def blob(c, paths, color, lw=LW):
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

def rim(c, paths, d=2.4, up=1.6, color=RIM, alpha=.9):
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
def arcpts(o, r, a0, a1, step, wob=2.0):
    pts, a, i = [], a0, 0
    while a >= a1 - 1e-6:
        pts.append(polar(o, a, r + (wob if i % 2 else 0))); a -= step; i += 1
    return pts

SKIN3 = ("#F6D9C4", "#E2B29A", "#C58E7C")
P = dict(hair=("#C9935E", "#A5703F", "#7C4F2B"), hair_hi="#F0C995",
         iris="#38A866", iris_d="#0F5A33", iris_l="#B5F0B8", pupil="#08301A",
         blazer=("#2E3D68", "#212D50", "#151D36"), shirt=("#F7F7FB", "#D5D9E6", "#B3B9CC"),
         tie=("#D02F43", "#9A1F30"), skirt=("#2B355A", "#1F2745", "#141A30"),
         sock=("#262C4A", "#1B2038", "#11152A"), shoe=("#6B4430", "#4E301F", "#33200F"),
         gold="#E2BC5E", scrunch=("#D02F43", "#9A1F30", "#6E1522"))
EYE_M = {"calm": dict(to=1.0, ti=.95, ii=.05, bot=.95, ir=1, pu=1), "talk": dict(to=1.0, ti=.95, ii=.05, bot=.95, ir=1, pu=1),
         "smile": dict(to=.85, ti=.8, ii=.12, bot=.42, ir=1, pu=1), "shock": dict(to=1.3, ti=1.3, ii=0, bot=1.2, ir=.55, pu=.35)}

def mirror(pts): return [(-x, y) for x, y in pts]
FR_LOCK = [(34, 0), (46, 6), (48, 30), (45, 52), (41, 66), (36, 50), (32, 30), (30, 10)]
HV = {
 "front": dict(skull=(0, 0), hc=(0, -4), arc=(200, -20),
     jaw=[(-41, 10), (-38, 28), (-28, 42), (-12, 50), (0, 53), (12, 50), (28, 42), (38, 28), (41, 10)],
     eyes=[(-17, 19, 10, 10.5, -1), (17, 19, 10, 10.5, 1)], mouth=(0, 43), nose=[(1.5, 32), (-.5, 35.5), (1.5, 36)],
     ear=None, neck=[(-11, 34), (11, 34), (12.5, 84), (-12.5, 84)], nx=0, gaze=0,
     bangs=[(40, 14), (32, 10), (28, -6), (22, 1), (16, -8), (9, 3), (4, -6), (-1, 8), (-6, -6), (-12, 3), (-18, -8), (-24, 1), (-28, -6), (-32, 10), (-40, 14)],
     locks=[FR_LOCK, mirror(FR_LOCK)], back=arcpts((0, -4), 47, 215, -35, 25, 0) + [(44, 40), (-44, 40)],
     tail=[(40, 24), (56, 46), (62, 80), (55, 112), (50, 86), (44, 60), (36, 40)], tie=None,
     shade=[(-90, -90), (-24, -90), (-26, 10), (-18, 44), (-4, 90), (-90, 90)], deep=[(-90, -90), (-37, -90), (-36, 30), (-22, 90), (-90, 90)],
     blush=[(-22, 33), (22, 33)], drop=(50, 0)),
 "q34": dict(skull=(0, 0), hc=(-4, -4), arc=(205, -25),
     jaw=[(-40, 10), (-34, 32), (-16, 48), (4, 54), (16, 53), (32, 42), (42, 24), (44, 0), (40, -14)],
     eyes=[(8, 19, 10, 10.5, -1), (33, 18, 6.5, 10, 1)], mouth=(27, 44), nose=[(40, 29), (43.5, 34), (39, 35)],
     ear=(-20, 21), neck=[(-16, 34), (10, 36), (12, 84), (-16, 84)], nx=-2, gaze=.15,
     bangs=[(44, 10), (40, -4), (36, 2), (31, -8), (25, 3), (19, -8), (12, 4), (6, -6), (0, 2), (-6, -8), (-12, -2), (-18, -10), (-26, -4), (-32, 6), (-40, 10)],
     locks=[[(-6, 0), (-4, 26), (-7, 48), (-11, 58), (-14, 40), (-14, 8)], [(42, 4), (48, 16), (47, 36), (44, 48), (42, 30), (41, 14)]],
     back=arcpts((-4, -4), 47, 235, 25, 30, 0) + [(-30, 40), (-46, 34)],
     tail=[(-30, -36), (-58, -42), (-80, -22), (-90, 14), (-86, 50), (-94, 86), (-78, 72), (-72, 100), (-62, 64), (-54, 30), (-46, 4), (-34, -12)],
     tie=(-36, -30, -30),
     shade=[(-90, -90), (-14, -90), (-10, 20), (2, 48), (20, 90), (-90, 90)], deep=[(-90, -90), (-34, -90), (-30, 40), (-10, 90), (-90, 90)],
     blush=[(10, 34), (36, 33)], drop=(52, -2)),
 "side": dict(skull=(-4, 0), hc=(-6, -4), arc=(215, 15),
     jaw=[(24, -30), (36, -12), (40, 2), (39, 14), (46, 27), (41, 31), (41, 36), (43, 39), (40, 42), (41, 45), (37, 49), (32, 55), (18, 56), (0, 50), (-16, 36), (-20, 10)],
     eyes=[(28, 19, 6, 10.5, 1)], mouth=(40, 40), nose=None,
     ear=(-6, 21), neck=[(-14, 34), (10, 40), (12, 84), (-14, 84)], nx=-1, gaze=.15,
     bangs=[(42, -10), (38, 2), (33, -4), (28, 3), (22, -6), (14, 2), (8, -8), (2, 0), (-8, -6), (-16, -2), (-26, 8), (-34, 20)],
     locks=[[(4, -2), (8, 20), (7, 40), (4, 50), (0, 36), (-2, 10)]], back=arcpts((-6, -4), 47, 250, 60, 30, 0) + [(-30, 40), (-46, 30)],
     tail=[(-34, -40), (-62, -46), (-86, -26), (-96, 10), (-92, 48), (-100, 86), (-84, 74), (-78, 102), (-68, 66), (-60, 30), (-52, 2), (-40, -16)],
     tie=(-40, -34, -40),
     shade=[(-90, -90), (6, -90), (10, 30), (16, 90), (-90, 90)], deep=[(-90, -90), (-20, -90), (-16, 90), (-90, 90)],
     blush=[(30, 33)], drop=(44, -24)),
}

def eye_curves(c, x, y, rx, ry, o, m, part):
    O = (x + o * rx, y + .05 * ry); I = (x - o * rx, y + m["ii"] * ry)
    top = (x + o * rx * .6, y - m["to"] * ry * 1.3, x - o * rx * .5, y - m["ti"] * ry * 1.3)
    bot = (x - o * rx * .5, y + m["bot"] * ry * 1.25, x + o * rx * .6, y + m["bot"] * ry * 1.25)
    if part == "all": c.move_to(*O); c.curve_to(*top, *I); c.curve_to(*bot, *O); c.close_path()
    elif part == "top": c.move_to(*O); c.curve_to(*top, *I)
    else: c.move_to(*I); c.curve_to(*bot, *O)
    return O, I

def anime_eye(c, x, y, rx, ry, m, o, gz):
    c.save(); c.new_path(); O, I = eye_curves(c, x, y, rx, ry, o, m, "all"); c.clip()
    c.set_source_rgb(*rgb("#F7F8FF")); c.paint()
    c.new_path(); c.rectangle(x - 2 * rx, y - 2 * ry, 4 * rx, 1.45 * ry); c.set_source_rgb(*rgb("#D2D8EA")); c.fill()
    irx, iry = .66 * rx * m["ir"], .82 * ry * m["ir"]; ix, iy = x + gz * rx, y + .12 * ry
    g = cairo.LinearGradient(0, iy - iry, 0, iy + iry)
    for off, col in ((0, P["iris_d"]), (.5, P["iris"]), (1, P["iris_l"])): g.add_color_stop_rgb(off, *rgb(col))
    c.new_path(); ell(ix, iy, irx, iry)(c); c.set_source(g); c.fill_preserve()
    c.set_source_rgb(*INK); c.set_line_width(1.1 * LWK); c.stroke()
    c.new_path(); ell(ix, iy + .05 * iry, .46 * irx * m["pu"], .5 * iry * m["pu"])(c); c.set_source_rgb(*rgb(P["pupil"])); c.fill()
    c.new_path(); c.rectangle(x - 2 * rx, y - 2 * ry, 4 * rx, 1.62 * ry); c.set_source_rgba(*rgb("#1A1430"), .28); c.fill()
    c.new_path(); ell(ix - .32 * irx, iy - .36 * iry, .34 * irx, .27 * iry, -20)(c); c.set_source_rgb(1, 1, 1); c.fill()
    c.new_path(); circ(ix + .38 * irx, iy + .42 * iry, .15 * irx + .3)(c); c.fill()
    c.restore()
    c.new_path(); eye_curves(c, x, y, rx, ry, o, m, "top"); c.set_source_rgb(*INK); c.set_line_width(2.8 * LWK); c.stroke()
    c.new_path(); poly([O, (O[0] + o * rx * .45, O[1] - ry * .5), (O[0] - o * rx * .25, O[1] - ry * .55)])(c); c.fill()
    c.new_path(); eye_curves(c, x, y, rx, ry, o, m, "bot"); c.set_source_rgba(*INK, .8); c.set_line_width(1.0 * LWK); c.stroke()

def brow(c, ex, ey, rx, ry, o, mood):
    top = ey - ry * 1.3
    if mood == "shock": A_, M_, B_ = (ex + o * rx, top - 5), (ex, top - 11), (ex - o * rx, top - 8)
    elif mood == "smile": A_, M_, B_ = (ex + o * rx * 1.05, top - 2), (ex, top - 7), (ex - o * rx * 1.1, top - 4)
    else: A_, M_, B_ = (ex + o * rx * 1.05, top - 1), (ex, top - 5), (ex - o * rx * 1.1, top - 3)
    c.new_path(); c.move_to(*A_); c.curve_to(*M_, *M_, *B_); c.set_source_rgb(*rgb(P["hair"][2]))
    c.set_line_width((2.4 if mood == "shock" else 2.0) * LWK); c.stroke()

def mouth(c, v, mood, mx, my):
    D, T = "#5E1F2C", "#DC7482"
    if v == "side":
        if mood == "calm": line(c, [(mx + 1, my), (mx - 5, my + 1)], 1.3)
        elif mood == "smile":
            c.new_path(); c.move_to(mx + 1, my); c.curve_to(mx - 2, my + 1.2, mx - 5, my + .5, mx - 7, my - 2.2)
            c.set_source_rgb(*INK); c.set_line_width(1.4 * LWK); c.stroke()
        else:
            h, dd = (3.4, 7) if mood == "talk" else (6, 9)
            mo = [poly([(mx + 2.5, my - 1.2), (mx - dd, my + .4), (mx + 2.5, my + h)])]
            blob(c, mo, D, lw=.9); inside(c, mo, T, rect(mx - 20, my + h * .5, 40, 20))
        return
    w = .82 if v == "q34" else 1.0
    X = lambda dx: mx + dx * w
    if mood == "calm":
        c.new_path(); c.move_to(X(-5), my); c.curve_to(X(-2), my + 1.7, X(2), my + 1.7, X(5), my - .4)
        c.set_source_rgb(*INK); c.set_line_width(1.5 * LWK); c.stroke(); return
    if mood == "talk": mo, ty = [ell(mx, my + 1.5, 4.4 * w, 3.4)], my + 2.6
    elif mood == "smile":
        mo = [lambda cc: (cc.move_to(X(-7), my - 1), cc.line_to(X(7), my - 1.6), cc.curve_to(X(5.5), my + 7.5, X(-5.5), my + 7.5, X(-7), my - 1), cc.close_path())]
        ty = my + 3.6
    else: mo, ty = [ell(mx, my + 3, 5.2 * w, 7)], my + 5.5
    blob(c, mo, D, lw=1.1); inside(c, mo, T, rect(mx - 20, ty, 40, 20))
    if mood == "smile": inside(c, mo, "#FFFFFF", rect(mx - 20, my - 3, 40, 3.2))

def draw_head(c, v, mood):
    """الرأس بإحداثيات محلية: مركز الجمجمة (0,0)، قمة الشعر ≈ -53، الذقن ≈ 53، pivot الرقبة (nx, 70)."""
    G = HV[v]; m = EYE_M[mood]; hb, hs, hd = P["hair"]; o = G["hc"]
    back = [poly(G["back"])]
    cel(c, back, hs, hs, hd, NONE, rect(-300, 8, 600, 300), rimit=False)
    tail = [poly(G["tail"])]
    cel(c, tail, hb, hs, hd, rect(-300, 10, 600, 300), rect(-300, 64, 600, 300))
    c.save(); clipto(c, tail)
    r0 = G["tail"][0]
    for tx, ty in sorted(G["tail"], key=lambda p: p[1])[-3:]:
        line(c, [r0, (r0[0] + (tx - r0[0]) * .8, r0[1] + (ty - r0[1]) * .8)], 1.0, hd)
    c.restore()
    neck = [poly(G["neck"])]
    cel(c, neck, SKIN3[1], SKIN3[1], SKIN3[2], NONE, poly([(-60, 28), (60, 28), (60, 58), (-60, 50)]), rimit=False)
    sx, sy = G["skull"]
    face = [circ(sx, sy, 42), poly(G["jaw"])]
    blob(c, face, SKIN3[0])
    inside(c, face, SKIN3[1], poly(G["shade"])); inside(c, face, SKIN3[2], poly(G["deep"]), .5)
    bg_ = G["bangs"]
    inside(c, face, SKIN3[1], poly([(x, y + 7) for x, y in bg_] + [(bg_[-1][0], -120), (bg_[0][0], -120)]))
    rim(c, face)
    if G["ear"]:
        ex, ey = G["ear"]; ear = [ell(ex, ey, 6, 9.5)]
        cel(c, ear, *SKIN3, rect(-300, -300, ex + 300, 900), rect(-300, ey + 6, 900, 300), lw=1.5, rimit=False)
        line(c, [(ex + 2, ey - 5), (ex - 2, ey), (ex + 2, ey + 5)], 1.1, SKIN3[2])
    for bx, by in G["blush"]:
        c.new_path(); ell(bx, by, 7, 3)(c); c.set_source_rgba(*rgb("#F2909A"), .5 if mood == "smile" else .25); c.fill()
        if mood == "smile":
            for k in (-3, 0, 3): line(c, [(bx + k + 1.5, by - 2), (bx + k - 1, by + 2)], .8, "#D86A78", .8)
    if G["nose"]: line(c, G["nose"], 1.3, SKIN3[2])
    for ex, ey, rx, ry, oo in G["eyes"]: anime_eye(c, ex, ey, rx, ry, m, oo, G["gaze"])
    mouth(c, v, mood, *G["mouth"])
    locks = [poly(L) for L in G["locks"]]
    cel(c, locks, hs, hs, hd, NONE, rect(-300, 36, 600, 300), lw=1.7)
    fh = [poly(arcpts(o, 45, G["arc"][0], G["arc"][1], 12, 2) + bg_)]
    cel(c, fh, hb, hs, hd, poly([(-300, -300), (o[0] - 12, -300), (o[0] - 12, o[1] - 24), (o[0] + 200, o[1] + 4), (300, 300), (-300, 300)]),
        rect(-300, -300, o[0] - 34 + 300, 900))
    band = [polar(o, a, 39 if i % 2 == 0 else 33) for i, a in enumerate(range(150, 34, -8))] + [polar(o, a, 29) for a in range(38, 151, 10)]
    inside(c, fh, P["hair_hi"], poly(band))
    c.save(); clipto(c, fh)
    for a in (140, 118, 96, 74, 52): line(c, [polar(o, a, 20), polar(o, a + 8, 50)], 1.0, hd)
    for i in range(1, len(bg_) - 1):
        x, y = bg_[i]
        if y < bg_[i - 1][1] and y < bg_[i + 1][1]: line(c, [(x, y), (x + (o[0] - x) * .3, y + (o[1] - y) * .3 - 4)], 1.1, hd)
    c.restore()
    if G["tie"]:
        tx, ty, ta = G["tie"]; tie = [ell(tx, ty, 7, 10, ta)]
        cel(c, tie, *P["scrunch"], rect(-300, ty, 600, 50), rect(-300, ty + 5, 600, 50), lw=1.5)
    for ex, ey, rx, ry, oo in G["eyes"]: brow(c, ex, ey, rx, ry, oo, mood)
    if mood == "shock":
        x, y = G["drop"]; dr = [circ(x, y, 4.5), poly([(x - 4, y + 1), (x + 4, y + 1), (x, y - 12)])]
        cel(c, dr, "#CFEBFF", "#9DCBF0", "#7DB0DC", rect(-300, y + 1, 600, 50), rect(-300, y + 2.5, 600, 50), lw=1.3, rimit=False)

def head_part(path, v, mood):
    cv = Canvas(320, 320); c = cv.c; nx = HV[v]["nx"]
    c.save(); c.translate(*HC); draw_head(c, v, mood)
    c.new_path(); c.rectangle(nx - 22, HPY + 9, 44, 200); c.set_operator(cairo.OPERATOR_CLEAR); c.fill(); c.restore()
    cv.save(path)
    return (HC[0] + nx, HC[1] + HPY)

def limb(path, L, r1, r2, cols, bl=0, br=0, rw=None, hx=0, extra=None, under=None):
    pad = 10; R = rw or max(r1, r2) + max(bl, br, 0)
    w, h = 2 * R + 2 * pad, L + r1 + r2 + 2 * pad + hx
    cx, py = R + pad, pad + r1; ey = py + L
    cv = Canvas(w, h); c = cv.c
    shape = [circ(cx, py, r1), circ(cx, ey, r2), taper(cx, py, ey, r1, r2, bl, br)]
    if under: under(c, cx, py, ey)
    band = lambda f1, f2: poly([(-9, -9), (cx - f1 * r1, -9), (cx - f1 * r1, py), (cx - f2 * r2, ey), (cx - f2 * r2, h + 9), (-9, h + 9)])
    cel(c, shape, *cols, band(.15, .3), band(.62, .66))
    if extra: extra(c, cx, py, ey, shape)
    cv.save(path)
    return (cx, py), (cx, ey)

def sleeve_up(c, cx, py, ey, shape):
    B = P["blazer"]
    line(c, [(cx - 6, ey - 26), (cx + 3, ey - 14)], 1.2, B[2]); line(c, [(cx + 5, ey - 36), (cx + 8, ey - 24)], 1.0, B[2])
    line(c, [(cx - 3, py + 30), (cx + 1, py + 52)], 1.0, B[2])
def cuff(c, cx, py, ey, shape):
    B = P["blazer"]
    line(c, [(cx - 4, py + 22), (cx + 4, py + 38)], 1.0, B[2]); line(c, [(cx + 3, py + 48), (cx + 6, py + 60)], 1.0, B[2])
    cf = [ell(cx, ey + 4, 8, 3.6)]
    cel(c, cf, *P["shirt"], rect(-50, ey + 5, 300, 40), NONE, lw=1.2, rimit=False)
def hand_under(th):
    def f(c, cx, py, ey):
        fing = [cap(cx + dx, ey + 18, cx + dx * 1.15, ey + 33 - abs(dx) * .5, 2.5) for dx in (-6.3, -2.1, 2.1, 6.3)]
        sh = [ell(cx, ey + 13, 8.5, 10.5), *fing, cap(cx + th * 6.5, ey + 9, cx + th * 10, ey + 22, 2.8)]
        cel(c, sh, *SKIN3, rect(-9, -9, cx - 3 + 9, 400), rect(-9, -9, cx - 8 + 9, 400), lw=1.4, rimit=False)
        for dx in (-4.2, 0, 4.2): line(c, [(cx + dx * 1.07, ey + 22), (cx + dx * 1.12, ey + 30 - abs(dx) * .4)], .8, SKIN3[2])
        line(c, [(cx + th * 4, ey + 9), (cx + th * 7.5, ey + 20)], .9, SKIN3[2])
    return f
def knee(c, cx, py, ey, shape): line(c, [(cx - 4, ey - 3), (cx + 2, ey - 1)], 1.0, SKIN3[2], .7)
def sock(c, cx, py, ey, shape):
    S3 = P["sock"]; y0 = py + 26
    c.save(); clipto(c, shape); c.new_path(); c.rectangle(-60, y0, 400, 600); c.clip()
    c.set_source_rgb(*rgb(S3[0])); c.paint()
    c.new_path(); c.rectangle(-60, -60, cx - 2 + 60, 900); c.set_source_rgb(*rgb(S3[1])); c.fill()
    c.new_path(); c.rectangle(-60, -60, cx - 7 + 60, 900); c.set_source_rgb(*rgb(S3[2])); c.fill()
    line(c, [(-60, y0 + 6), (400, y0 + 6)], 1.2, S3[2])
    c.restore()
    c.save(); clipto(c, shape); line(c, [(-60, y0), (400, y0)], 1.8); c.restore()
def shoe(v):
    def f(c, cx, py, ey):
        if v == "front": sh = [ell(cx, ey + 13, 10, 11), ell(cx, ey + 19, 12, 6.5)]
        elif v == "side": sh = [ell(cx + 8, ey + 16, 20, 10)]
        else: sh = [ell(cx + 5, ey + 16, 15, 10)]
        cel(c, sh, *P["shoe"], rect(-50, ey + 17, 300, 40), rect(-50, ey + 22, 300, 40), lw=1.8, rimit=False)
        line(c, [(cx - 6, ey + 11), (cx + 8, ey + 12)], 1.2, P["shoe"][2])
    return f

BZ_F = [(-15, 130), (-44, 138), (-62, 148), (-70, 166), (-66, 196), (-56, 228), (-48, 264), (-52, 292), (-57, 314), (-8, 316), (0, 324),
        (8, 316), (57, 314), (52, 292), (48, 264), (56, 228), (66, 196), (70, 166), (62, 148), (44, 138), (15, 130)]
BZ_S = [(-10, 128), (14, 130), (20, 140), (28, 160), (36, 188), (34, 212), (26, 238), (22, 264), (28, 292), (31, 318),
        (-34, 318), (-32, 292), (-26, 264), (-30, 222), (-34, 182), (-30, 152), (-20, 134)]

def torso(path, v):
    cv = Canvas(260, 330); c = cv.c; c.translate(*TOFF)
    B, Kc, Sh, T = P["blazer"], P["skirt"], P["shirt"], P["tie"]; nx = HV[v]["nx"]
    stub = [rect(nx - 12, 104, 24, 42)]
    blob(c, stub, SKIN3[1], lw=1.2); inside(c, stub, SKIN3[2], rect(-200, 100, 400, 24))
    if v == "side":
        X = lambda p: (p[0], p[1]); tw, hw, n, BZ = (26, -28), (52, -62), 8, BZ_S
    else:
        c0, sr = (0, 1.0) if v == "front" else (6, .72)
        X = lambda p: (c0 + p[0] * (1 if p[0] < 0 else sr), p[1]); tw, hw, n, BZ = (48, -48), (80, -80), 10, BZ_F
    XX = lambda pts: [X(p) for p in pts]
    tops = [X((tw[0] + (tw[1] - tw[0]) * i / n, 262)) for i in range(n + 1)]
    hems = [X((hw[0] + (hw[1] - hw[0]) * i / n, 410 - (6 if i % 2 else 0))) for i in range(n + 1)]
    sk = [poly(tops + hems[::-1])]
    blob(c, sk, Kc[0])
    for i in range(n):
        if i % 2: inside(c, sk, Kc[1], poly([tops[i], tops[i + 1], hems[i + 1], hems[i]]), .6)
    inside(c, sk, Kc[1], poly(XX([(-300, 200), (-30, 200), (-46, 430), (-300, 430)])), .85)
    inside(c, sk, Kc[2], poly(XX([(-300, 200), (-44, 200), (-66, 430), (-300, 430)])), .85)
    c.save(); clipto(c, sk)
    for i in range(1, n): line(c, [tops[i], hems[i]], 1.1, Kc[2])
    c.restore(); rim(c, sk)
    bz = [poly(XX(BZ))]
    blob(c, bz, B[0])
    if v == "side":
        inside(c, bz, B[1], rect(-200, 0, 190, 400)); inside(c, bz, B[2], rect(-200, 0, 176, 400))
        c.save(); clipto(c, bz)
        line(c, [(14, 130), (10, 162), (22, 204)], 1.6); line(c, [(-22, 200), (-18, 240)], 1.1, B[2]); line(c, [(0, 292), (22, 293)], 1.2)
        c.restore(); rim(c, bz)
        col = [poly([(12, 127), (23, 137), (15, 141)])]; cel(c, col, *Sh, NONE, NONE, lw=1.2, rimit=False)
        tie = [poly([(16, 133), (22, 136), (24, 142), (37, 190), (32, 207), (27, 192), (17, 142)])]
        cel(c, tie, T[0], T[1], T[1], rect(-200, 0, 226, 400), NONE, lw=1.3, rimit=False)
        btns = [(21, 252), (25, 290)]
    else:
        inside(c, bz, B[1], poly(XX([(-200, 0), (-24, 0), (-30, 340), (-200, 340)])))
        inside(c, bz, B[2], poly(XX([(-200, 0), (-56, 0), (-58, 340), (-200, 340)])))
        vee = [poly(XX([(-15, 130), (15, 130), (0, 236)]))]
        c.new_path(); vee[0](c); c.set_source_rgb(*rgb(Sh[0])); c.fill()
        inside(c, vee, Sh[1], poly(XX([(-30, 120), (-3, 120), (-6, 240), (-30, 240)])))
        tie = [poly(XX([(-6, 133), (6, 133), (4.5, 144), (-4.5, 144)])), poly(XX([(-4.5, 144), (4.5, 144), (9, 216), (0, 228), (-9, 216)]))]
        cel(c, tie, T[0], T[1], T[1], poly(XX([(-50, 0), (-1, 0), (-1, 300), (-50, 300)])), NONE, lw=1.3, rimit=False)
        line(c, XX([(-4.5, 144), (4.5, 144)]), 1.0)
        for s_ in (-1, 1):
            col = [poly(XX([(s_ * 15, 129), (s_ * 1.5, 136), (s_ * 11, 149)]))]; cel(c, col, *Sh, NONE, NONE, lw=1.2, rimit=False)
        c.save(); clipto(c, bz)
        for s_ in (-1, 1):
            line(c, XX([(s_ * 15, 130), (s_ * 27, 152), (s_ * 20, 160), (s_ * 27, 172), (0, 236)]), 1.6)
            line(c, XX([(s_ * 46, 292), (s_ * 24, 294)]), 1.2); line(c, XX([(s_ * 40, 204), (s_ * 35, 238)]), 1.1, B[2])
        line(c, XX([(0, 236), (0, 324)]), 1.4)
        c.restore(); rim(c, bz)
        em = [poly(XX([(30, 186), (42, 186), (42, 196), (36, 203), (30, 196)]))]
        cel(c, em, P["gold"], "#B08A38", "#B08A38", rect(-200, 197, 400, 20), NONE, lw=1.1, rimit=False)
        btns = XX([(0, 250), (0, 288)])
    for bx, by in btns:
        bt = [circ(bx, by, 3.4)]; cel(c, bt, P["gold"], "#B08A38", "#B08A38", rect(-200, by + .5, 400, 10), NONE, lw=1.0, rimit=False)
    cv.save(path)

TATT = {"front": dict(pivot=(0, 310), neck=(0, 122), sh_l=(-56, 160), sh_r=(56, 160), hip_l=(-22, 336), hip_r=(22, 336)),
        "q34": dict(pivot=(4, 310), neck=(-2, 122), sh_f=(-50, 160), sh_b=(40, 162), hip_f=(-14, 336), hip_b=(24, 334)),
        "side": dict(pivot=(-2, 310), neck=(-1, 122), sh_f=(-4, 160), sh_b=(-2, 158), hip_f=(2, 336), hip_b=(-6, 334))}
BUL = {"front": dict(au=(1.5, 1.5), al=(1.5, 1.5), lu=(2, 2), ll=(2.5, 2.5)),
       "q34": dict(au=(2, 1.5), al=(1.5, 2), lu=(2, 3), ll=(4, 1.5)),
       "side": dict(au=(2, 1.5), al=(1.5, 2), lu=(2, 4), ll=(5, 1))}

def build(v):
    global K
    d = os.path.join(OUT, "chars", "hana", v); parts = {}
    sc = lambda q: [round(q[0] * S, 2), round(q[1] * S, 2)]
    tc = lambda q: (q[0] + TOFF[0], q[1] + TOFF[1])
    def add(part, pivot, parent, attach, z):
        parts[part] = {"file": part + ".png", "pivot": sc(pivot), "parent": parent, "attach": sc(attach), "z": z}
    K = 1.0; T = TATT[v]
    torso(f"{d}/torso.png", v)
    for mood in MOODS: hp = head_part(f"{d}/head_{mood}.png", v, mood)
    shutil.copyfile(f"{d}/head_calm.png", f"{d}/head.png")
    add("torso", tc(T["pivot"]), None, (0, 0), 5)
    add("head", hp, "torso", tc(T["neck"]), 8)
    bu = BUL[v]; Z = {"l": (10, 11, 4, 3), "r": (10, 11, 4, 3), "f": (10, 11, 4, 3), "b": (1, 0, 2, 1)}
    for sd in (("l", "r") if v == "front" else ("f", "b")):
        K = .8 if sd == "b" else 1.0
        th = -1 if sd == "r" else 1
        aU = limb(f"{d}/arm_upper_{sd}.png", UARM, 16, 11, P["blazer"], *bu["au"], extra=sleeve_up)
        aL = limb(f"{d}/arm_lower_{sd}.png", FARM, 11, 7.5, P["blazer"], *bu["al"], rw=17, hx=36, extra=cuff, under=hand_under(th))
        lU = limb(f"{d}/leg_upper_{sd}.png", THIGH, 22, 13, SKIN3, *bu["lu"], extra=knee)
        lL = limb(f"{d}/leg_lower_{sd}.png", SHIN, 13, 8, SKIN3, *bu["ll"], rw=16 if v == "front" else 31, hx=30, extra=sock, under=shoe(v))
        zu, zl, zlu, zll = Z[sd]
        add(f"arm_upper_{sd}", aU[0], "torso", tc(T["sh_" + sd]), zu)
        add(f"arm_lower_{sd}", aL[0], f"arm_upper_{sd}", aU[1], zl)
        add(f"leg_upper_{sd}", lU[0], "torso", tc(T["hip_" + sd]), zlu)
        add(f"leg_lower_{sd}", lL[0], f"leg_upper_{sd}", lU[1], zll)
    K = 1.0
    meta = dict(view=v, lr="screen" if v == "front" else None, faces=list(MOODS), hip_to_feet=HIP_Y + THIGH + SHIN + 26 - PELVIS,
                floor_y=GY, scale=S)
    json.dump({"root": "torso", "parts": parts, "meta": meta}, open(f"{d}/rig.json", "w"), indent=1)

# ---------- الخلفيات 2880x1080 ----------
def dcloud(c, x, y, w, rnd, s=1.0):
    parts = [rect(x, y - 6 * s, w, 26 * s), circ(x, y + 7 * s, 13 * s), circ(x + w, y + 7 * s, 13 * s)]
    n = max(3, int(w / (60 * s)))
    for i in range(n):
        bx = x + w * (i + .5) / n + rnd.uniform(-10, 10) * s
        r = max(14 * s, rnd.uniform(26, 46) * s * (1 - abs(i - (n - 1) / 2) / (n * .9)))
        parts.append(circ(bx, y + 4 * s - r * .4, r))
    for p in parts: c.new_path(); p(c); c.set_source_rgb(1, 1, 1); c.fill()
    inside(c, parts, "#E4EDF7", rect(x - 80 * s, y + 3 * s, w + 160 * s, 80 * s))
    inside(c, parts, "#CEDCEC", rect(x - 80 * s, y + 14 * s, w + 160 * s, 80 * s))

def curtain(c, x, y0, y1, w):
    pts = [(x, y0), (x + w, y0)] + [(x + w + 5 * math.sin(k * .9), y) for k, y in enumerate(range(int(y0) + 20, int(y1), 24))] + [(x + w - 6, y1), (x + 4, y1)]
    cu = [poly(pts)]
    cel(c, cu, "#F8F2E4", "#E8DDC6", "#D3C5A8", rect(x - 10, y0, w * .45 + 10, y1 - y0 + 20), rect(x - 10, y0, w * .18 + 10, y1 - y0 + 20), lw=1.6)
    c.save(); clipto(c, cu)
    for k in range(1, 4): line(c, [(x + w * k / 4, y0 + 6), (x + w * k / 4 + 3, y1)], 1.0, "#CDBF9F", .8)
    c.restore()

def window(c, x0, x1, rnd, y0=110, y1=560):
    gl = [rect(x0, y0, x1 - x0, y1 - y0)]
    c.save(); clipto(c, gl)
    g = cairo.LinearGradient(0, y0, 0, y1)
    for o_, h in ((0, "#6FB8EE"), (.65, "#C2E6FA"), (1, "#E2F4FC")): g.add_color_stop_rgb(o_, *rgb(h))
    c.set_source(g); c.paint()
    for _ in range(3): dcloud(c, rnd.uniform(x0 - 60, x1 - 140), rnd.uniform(y0 + 50, y0 + 220), rnd.uniform(110, 190), rnd, .7)
    for i in range(int((x1 - x0) / 30) + 3):
        bx = x0 - 20 + i * 30 + rnd.uniform(-8, 8)
        c.new_path(); circ(bx, y1 - 36 + rnd.uniform(-16, 16), rnd.uniform(30, 52))(c); c.set_source_rgb(*rgb("#7DB868" if i % 2 else "#6AA85A")); c.fill()
    for gx in (x0 + 60, x0 + 220):
        c.new_path(); poly([(gx, y0), (gx + 70, y0), (gx - 90, y1), (gx - 160, y1)])(c); c.set_source_rgba(1, 1, 1, .16); c.fill()
    c.restore()
    mx, my = (x0 + x1) / 2, y0 + (y1 - y0) * .45
    for p in ([(x0, y0), (x1, y0), (x1, y1), (x0, y1), (x0, y0)], [(mx, y0), (mx, y1)], [(x0, my), (x1, my)]):
        line(c, p, 16, "#2A1F1A"); line(c, p, 12, "#F3E8D2")
    sill = [rect(x0 - 24, y1 + 4, x1 - x0 + 48, 16)]
    cel(c, sill, "#E9DCC2", "#CDBB98", "#CDBB98", rect(x0 - 40, y1 + 14, x1 - x0 + 80, 20), NONE, lw=1.8, rimit=False)
    line(c, [(x0 - 70, y0 - 26), (x1 + 70, y0 - 26)], 5, "#8B5E36")
    curtain(c, x0 - 64, y0 - 26, y1 + 30, 74); curtain(c, x1 - 10, y0 - 26, y1 + 30, 74)

def desk(c, x, rnd, item):
    top = [poly([(x + 20, 866), (x + 420, 866), (x + 446, 898), (x - 6, 898)])]
    cel(c, top, "#E0B983", "#C99E66", "#B0854F", rect(x - 20, 886, 500, 40), rect(x - 20, 894, 500, 10), lw=2.2)
    if item:
        nb = [poly([(x + 80, 870), (x + 170, 870), (x + 176, 890), (x + 74, 890)])]; cel(c, nb, "#4C7CC4", "#3A62A0", "#3A62A0", rect(x, 884, 300, 10), NONE, lw=1.4, rimit=False)
        line(c, [(x + 220, 884), (x + 290, 876)], 3.5, "#F2C230")
    edge = [rect(x - 6, 898, 452, 9)]; cel(c, edge, "#B98A55", "#9C7040", "#9C7040", NONE, NONE, lw=2, rimit=False)
    pan = [rect(x + 8, 907, 424, 62)]; cel(c, pan, "#8E9AA8", "#76828F", "#5E6874", rect(x, 940, 500, 40), rect(x, 960, 500, 20), lw=2, rimit=False)
    for lx in (x + 14, x + 414):
        lg = [rect(lx, 969, 12, 120)]; cel(c, lg, "#8C95A2", "#6E7783", "#6E7783", rect(lx, 0, 4, 2000), NONE, lw=1.8, rimit=False)
    for px in (x + 140, x + 300):
        po = [rect(px, 1040, 10, 60)]; cel(c, po, "#8C95A2", "#6E7783", "#6E7783", rect(px, 0, 4, 2000), NONE, lw=1.8, rimit=False)
    cb = [poly([(x + 120, 1000), (x + 320, 1000), (x + 316, 1052), (x + 124, 1052)])]
    cel(c, cb, "#D2A673", "#B88B58", "#9E7444", rect(x, 1030, 500, 40), rect(x, 1044, 500, 20), lw=2.2)

def tree(c, x, gy, s, rnd):
    c.new_path(); ell(x - 20 * s, gy + 4 * s, 120 * s, 15 * s)(c); c.set_source_rgba(*rgb("#5E6B3A"), .25); c.fill()
    cy = gy - 190 * s
    tr = [poly([(x - 10 * s, gy + 2 * s), (x - 7 * s, cy), (x + 7 * s, cy), (x + 10 * s, gy + 2 * s)])]
    cel(c, tr, "#7C5537", "#60402A", "#462E1D", rect(x - 500 * s, -10, 498 * s, 3000), rect(x - 500 * s, -10, 494 * s, 3000), lw=2, rimit=False)
    bl = [(0, -70, 62), (-58, -28, 52), (58, -30, 54), (-30, 18, 50), (34, 20, 48), (0, -14, 60), (-80, 12, 36), (82, 10, 38)]
    can = [circ(x + dx * s, cy + dy * s, r * s) for dx, dy, r in bl]
    cel(c, can, "#67B055", "#4C9042", "#357433", poly([(x - 300 * s, cy - 30 * s), (x + 200 * s, cy + 50 * s), (x + 200 * s, cy + 300 * s), (x - 300 * s, cy + 300 * s)]),
        rect(x - 300 * s, cy + 44 * s, 600 * s, 300 * s), lw=2.2, rimit=False)
    c.save(); clipto(c, can)
    for _ in range(16):
        px, py = x + rnd.uniform(-90, 90) * s, cy + rnd.uniform(-110, 50) * s
        c.new_path(); c.arc(px, py, 11 * s, math.pi * 1.05, math.pi * 1.95); c.set_source_rgba(*rgb("#2F662C"), .55); c.set_line_width(1.6); c.stroke()
    c.restore()
    rim(c, can, d=3 * s, up=2 * s, color="#DDF7A8", alpha=.9)

def backgrounds():
    W, H = 2880, 1080; d = os.path.join(OUT, "bg"); rnd = random.Random(6)
    cv = Canvas(W, H); c = cv.c
    g = cairo.LinearGradient(0, 0, 0, GY)
    for o_, h in ((0, "#E4D3B4"), (.45, "#F2E7CF"), (1, "#EADCC0")): g.add_color_stop_rgb(o_, *rgb(h))
    c.rectangle(0, 0, W, GY); c.set_source(g); c.fill()
    c.rectangle(0, 0, W, 34); c.set_source_rgb(*rgb("#D6C29E")); c.fill(); line(c, [(0, 35), (W, 35)], 4, "#B39A72")
    for x0, x1 in WINS: window(c, x0, x1, rnd)
    for px, py, pw, ph, col in ((650, 250, 84, 112, "#FBF7EE"), (2150, 270, 88, 104, "#E8F0FA")):
        pp = [rect(px, py, pw, ph)]; cel(c, pp, col, "#E0DACB", "#E0DACB", rect(px, py + ph - 14, pw, 20), NONE, lw=1.4, rimit=False)
        for k in range(4): line(c, [(px + 12, py + 24 + k * 18), (px + pw - 14, py + 24 + k * 18)], 2, "#B7B2A6")
        for qx in (px + 10, px + pw - 10): c.new_path(); circ(qx, py + 8, 4)(c); c.set_source_rgb(*rgb("#D84A4A")); c.fill()
    cl = [circ(1440, 84, 32)]
    cel(c, cl, "#FFFFFF", "#ECECF2", "#ECECF2", rect(1400, 98, 100, 30), NONE, lw=2.2, rimit=False)
    c.new_path(); c.arc(1440, 84, 29, 0, 2 * math.pi); c.set_source_rgb(*rgb("#8B5E36")); c.set_line_width(5); c.stroke()
    for i in range(12): line(c, [polar((1440, 84), i * 30, 24), polar((1440, 84), i * 30, 19 if i % 3 else 17)], 2)
    line(c, [(1440, 84), polar((1440, 84), 60, 15)], 3.2); line(c, [(1440, 84), polar((1440, 84), -50, 21)], 2.2)
    wg = cairo.LinearGradient(0, 572, 0, GY); wg.add_color_stop_rgb(0, *rgb("#BC8E5D")); wg.add_color_stop_rgb(1, *rgb("#A57749"))
    c.rectangle(0, 572, W, GY - 572); c.set_source(wg); c.fill()
    for x in range(10, W, 240):
        line(c, [(x + 14, 598), (x + 226, 598), (x + 226, 690), (x + 14, 690), (x + 14, 598)], 2.4, "#86592F")
        line(c, [(x + 17, 688), (x + 17, 601), (x + 223, 601)], 1.4, "#D7AE7E", .7)
    c.rectangle(0, 564, W, 12); c.set_source_rgb(*rgb("#8E623A")); c.fill(); line(c, [(0, 565), (W, 565)], 2, "#D5AE7E")
    c.rectangle(0, GY - 14, W, 14); c.set_source_rgb(*rgb("#6B4528")); c.fill()
    fg = cairo.LinearGradient(0, GY, 0, H); fg.add_color_stop_rgb(0, *rgb("#CFA26C")); fg.add_color_stop_rgb(1, *rgb("#B07A48"))
    c.rectangle(0, GY, W, H - GY); c.set_source(fg); c.fill()
    for i in range(-40, 41): line(c, [(1440 + i * 96, GY), (1440 + i * 96 * 2.6, H)], 2.2, "#93633A", .5)
    for y in (GY + 24, GY + 58, GY + 104, GY + 164, GY + 240, GY + 330): line(c, [(0, y), (W, y)], 1.3, "#93633A", .22)
    ao = cairo.LinearGradient(0, GY, 0, GY + 46); ao.add_color_stop_rgba(0, .2, .12, .05, .35); ao.add_color_stop_rgba(1, .2, .12, .05, 0)
    c.rectangle(0, GY, W, 46); c.set_source(ao); c.fill()
    for x0, x1 in WINS:
        xm = (x0 + x1) / 2
        for a, b in ((x0 + 14, xm - 6), (xm + 6, x1 - 14)):
            c.new_path(); poly([(a - 30, GY + 22), (b - 30, GY + 22), (b - 340, H), (a - 340, H)])(c); c.set_source_rgba(*rgb("#FFF4D4"), .28); c.fill()
        c.new_path(); poly([(x0 + 30, 112), (x1 - 10, 112), (x1 - 300, GY), (x0 - 330, GY)])(c); c.set_source_rgba(*rgb("#FFF6DC"), .08); c.fill()
    cv.save(f"{d}/wall.png")
    # board
    cv = Canvas(W, H); c = cv.c
    fr = [rect(760, 140, 1360, 460)]
    cel(c, fr, "#9A6A3E", "#7E5330", "#64401F", rect(0, 588, W, 40), rect(0, 596, W, 20), lw=2.4)
    bx0, by0, bx1, by1 = BOARD
    g = cairo.LinearGradient(0, by0, 0, by1)
    for o_, h in ((0, "#285744"), (.6, "#1F4636"), (1, "#1A3B2E")): g.add_color_stop_rgb(o_, *rgb(h))
    c.rectangle(bx0, by0, bx1 - bx0, by1 - by0); c.set_source(g); c.fill()
    c.save(); c.rectangle(bx0, by0, bx1 - bx0, by1 - by0); c.clip()
    for _ in range(26):
        c.new_path(); ell(rnd.uniform(bx0, bx1), rnd.uniform(by0, by1), rnd.uniform(90, 210), rnd.uniform(12, 36), rnd.uniform(-8, 8))(c)
        c.set_source_rgba(1, 1, 1, rnd.uniform(.02, .05)); c.fill()
    c.restore()
    line(c, [(bx0, by1), (bx0, by0), (bx1, by0)], 3, "#12291F"); line(c, [(bx0, by0), (bx1, by0), (bx1, by1), (bx0, by1), (bx0, by0)], 1.6)
    tr = [rect(750, 598, 1380, 16)]; cel(c, tr, "#A87445", "#8A5C33", "#8A5C33", rect(0, 608, W, 20), NONE, lw=2, rimit=False)
    for x, col in ((900, "#FFFFFF"), (940, "#F6E27A"), (980, "#F7A8C0"), (1700, "#FFFFFF")):
        ch = [rect(x, 590, 28, 8)]; cel(c, ch, col, col, col, NONE, NONE, lw=1.2, rimit=False)
    er = [rect(1500, 582, 70, 16)]; cel(c, er, "#D8C9A8", "#4A4A58", "#4A4A58", rect(0, 590, W, 20), NONE, lw=1.6, rimit=False)
    cv.save(f"{d}/board.png")
    # desks
    cv = Canvas(W, H); c = cv.c
    for i, x in enumerate(range(-100, W, 600)): desk(c, x, rnd, i % 2 == 1)
    cv.save(f"{d}/desks.png")
    # outside
    cv = Canvas(W, H); c = cv.c; rnd = random.Random(8)
    g = cairo.LinearGradient(0, 0, 0, H)
    for o_, h in ((0, "#4F9FE2"), (.5, "#9CD1F3"), (.72, "#D6EEF9"), (1, "#D6EEF9")): g.add_color_stop_rgb(o_, *rgb(h))
    c.set_source(g); c.paint()
    rg = cairo.RadialGradient(2450, 110, 20, 2450, 110, 700); rg.add_color_stop_rgba(0, 1, .97, .85, .7); rg.add_color_stop_rgba(1, 1, .97, .85, 0)
    c.set_source(rg); c.paint()
    for x, y, w in ((140, 170, 420), (760, 300, 300), (1250, 120, 520), (1980, 260, 380), (2500, 380, 260)): dcloud(c, x, y, w, rnd, 1.5)
    for yb, amp, col in ((610, 26, "#A9D0A3"), (655, 20, "#88BC84")):
        pts = [(x, yb - amp * math.sin(x / 260 + yb) - amp * .5 * math.sin(x / 97)) for x in range(0, W + 1, 20)] + [(W, H), (0, H)]
        c.new_path(); poly(pts)(c); c.set_source_rgb(*rgb(col)); c.fill()
    gg = cairo.LinearGradient(0, 700, 0, H); gg.add_color_stop_rgb(0, *rgb("#E3D0A6")); gg.add_color_stop_rgb(1, *rgb("#CDB383"))
    c.rectangle(0, 700, W, H - 700); c.set_source(gg); c.fill()
    c.new_path(); poly([(1300, 700), (1560, 700), (2100, H), (900, H)])(c); c.set_source_rgba(*rgb("#EEDFBD"), .8); c.fill()
    for y in (686, 704): line(c, [(0, y), (W, y)], 7, "#2A2230"); line(c, [(0, y), (W, y)], 4, "#F1F1F5")
    for x in range(10, W, 70): line(c, [(x, 676), (x, 716)], 7, "#2A2230"); line(c, [(x, 676), (x, 716)], 4, "#F1F1F5")
    for x, s, gy in sorted(((260, 1.5, 880), (720, 1.1, 800), (1180, 1.7, 930), (1700, 1.2, 810), (2150, 1.6, 900), (2620, 1.15, 800)), key=lambda t: t[2]):
        tree(c, x, gy, s, rnd)
    cv.save(f"{d}/outside.png")
    json.dump(dict(size=[W * S, H * S], floor_y=GY * S, board_inner=[q * S for q in BOARD], board_frame=[760 * S, 140 * S, 2120 * S, 600 * S],
                   windows=[[a * S, 110 * S, b * S, 560 * S] for a, b in WINS], desks_top_y=866 * S, layers=["wall", "board", "<chars>", "desks"]),
              open(f"{d}/layout.json", "w"), indent=1)

def closeup_eyes(path):
    global LWK, RIMF
    cv = Canvas(1920, 1080); c = cv.c; rnd = random.Random(3)
    g = cairo.LinearGradient(0, 0, 0, 1080)
    for o_, h in ((0, "#F7E9CC"), (.6, "#EED7AE"), (1, "#DDBF90")): g.add_color_stop_rgb(o_, *rgb(h))
    c.set_source(g); c.paint()
    k = 15; LWK, RIMF = 6 / (LW * k), 1.6
    c.save(); c.translate(960, 560); c.scale(k, k); c.translate(0, -19); draw_head(c, "front", "shock"); c.restore()
    LWK, RIMF = 1.0, 1.0
    for _ in range(80):
        a = rnd.uniform(0, 2 * math.pi); r0 = rnd.uniform(.82, .98); da = rnd.uniform(.004, .012)
        P1 = (960 + math.cos(a) * 1100 * r0, 540 + math.sin(a) * 640 * r0)
        P2 = (960 + math.cos(a - da) * 2000, 540 + math.sin(a - da) * 1200); P3 = (960 + math.cos(a + da) * 2000, 540 + math.sin(a + da) * 1200)
        c.new_path(); poly([P1, P2, P3])(c); c.set_source_rgba(*rgb("#1C2340"), .5); c.fill()
    rg = cairo.RadialGradient(960, 540, 420, 960, 540, 1150); rg.add_color_stop_rgba(0, 0, 0, 0, 0); rg.add_color_stop_rgba(1, .1, .05, 0, .35)
    c.set_source(rg); c.paint()
    cv.save(path)

# ---------- الفحص ----------
def mm(A_, B_): return [[sum(A_[i][k] * B_[k][j] for k in range(3)) for j in range(3)] for i in range(3)]
def Tm(x, y): return [[1, 0, x], [0, 1, y], [0, 0, 1]]
def Rm(dg):
    a = math.radians(dg); co, si = math.cos(a), math.sin(a); return [[co, si, 0], [-si, co, 0], [0, 0, 1]]
def Fm(f): return [[f, 0, 0], [0, 1, 0], [0, 0, 1]]
def inv(M):
    a, b, c, d, e, f = M[0][0], M[0][1], M[0][2], M[1][0], M[1][1], M[1][2]; det = a * e - b * d
    return (e / det, -b / det, (b * f - c * e) / det, -d / det, a / det, (c * d - a * f) / det)

def render(canvas, v, x, y, flip=False, pose=None, dots=False):
    pose = pose or {}; d = os.path.join(OUT, "chars", "hana", v)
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
    for v in VIEWS:
        d = os.path.join(OUT, "chars", "hana", v); parts = json.load(open(f"{d}/rig.json"))["parts"]
        img = {n: Image.open(f"{d}/{p['file']}").convert("RGBA") for n, p in parts.items()}
        def disc(im, jx, jy, tag):
            for a in range(0, 360, 45):
                q = (int(jx + 8 * S * math.cos(math.radians(a))), int(jy + 8 * S * math.sin(math.radians(a))))
                if im.getpixel(q)[3] < 250: bad.append(f"{v}:{tag}@{q}")
        for n, p in parts.items():
            disc(img[n], *p["pivot"], n)
            if p["parent"]: disc(img[p["parent"]], *p["attach"], f"{n}->{p['parent']}")
        for mood in MOODS:
            im = Image.open(f"{d}/head_{mood}.png").convert("RGBA")
            if im.size != img["head"].size: bad.append(f"{v}:head_{mood} size")
            disc(im, *parts["head"]["pivot"], f"head_{mood}")
    return bad

def row_w(im, y):
    xs = [x for x in range(im.width) if im.getpixel((x, y))[3] > 128]
    return round((xs[-1] - xs[0] + 1) / S, 1) if xs else 0.0

STAND = {"side": {"arm_upper_f": 3, "arm_lower_f": 10, "arm_upper_b": -4, "arm_lower_b": 8},
         "q34": {"arm_upper_f": -4, "arm_lower_f": 8, "arm_upper_b": 4, "arm_lower_b": 6, "leg_upper_f": -2, "leg_upper_b": 2},
         "front": {"arm_upper_l": -5, "arm_lower_l": 5, "arm_upper_r": 5, "arm_lower_r": -5, "leg_upper_l": -1.5, "leg_upper_r": 1.5}}
POINT = {"q34": dict(STAND["q34"], arm_upper_f=-135, arm_lower_f=-25, head=3),
         "front": dict(STAND["front"], arm_upper_r=140, arm_lower_r=22, head=-3)}

def check():
    st, ok = {}, True
    for v in VIEWS:
        d = f"{OUT}/chars/hana/{v}"; rig = json.load(open(f"{d}/rig.json"))["parts"]
        tmp = Image.new("RGBA", (round(1200 * S), round(1200 * S))); HIP = 650 * S
        render(tmp, v, 600 * S, HIP); b = tmp.getbbox()
        hy0 = Image.open(f"{d}/head_calm.png").getbbox()[1]
        chin_l = max(y for _, y in HV[v]["jaw"])
        head_h = (rig["head"]["pivot"][1] - (HPY - chin_l) * S - hy0) / S
        height = (b[3] - b[1]) / S; chin_body = NECK_ATT - (HPY - chin_l)
        s = dict(height=round(height), head_h=round(head_h, 1), heads=round(height / head_h, 2), neck_ratio=round((COLLAR - chin_body) / head_h, 2),
                 hip_to_feet=round((b[3] - HIP) / S), top_above_hip=round((HIP - b[1]) / S))
        ti = Image.open(f"{d}/torso.png"); cy = lambda yb: round((yb + TOFF[1]) * S)
        s.update(shoulder_w=row_w(ti, cy(166)), waist_w=row_w(ti, cy(264)), hip_w=row_w(ti, cy(340)))
        tap = {}
        for part, L in (("arm_upper", UARM), ("arm_lower", FARM), ("leg_upper", THIGH), ("leg_lower", SHIN)):
            nm = part + ("_l" if v == "front" else "_f"); im = Image.open(f"{d}/{nm}.png"); py = rig[nm]["pivot"][1]
            tap[part] = round(row_w(im, round(py + .2 * L * S)) / row_w(im, round(py + .8 * L * S)), 2)
        s["taper_w20/w80"] = tap
        s["leg_len_ratio"] = round((s["hip_to_feet"] - (HIP_Y - PELVIS)) / height, 2)
        s["shoulder_in_heads"] = round(s["shoulder_w"] / head_h, 2); s["hip_over_shoulder"] = round(s["hip_w"] / s["shoulder_w"], 2)
        good = 6.3 <= s["heads"] <= 6.7 and s["neck_ratio"] <= .35 and min(tap.values()) >= 1.1
        s["ok"] = good; ok = ok and good; st[v] = s; print(v, s)
    W, H = round(1920 * S), round(1080 * S); x0 = round(480 * S)
    sc = Image.new("RGBA", (W, H))
    for L in ("wall", "board"): sc.alpha_composite(Image.open(f"{OUT}/bg/{L}.png").convert("RGBA").crop((x0, 0, x0 + W, H)))
    FEET = 900; HIPc = (FEET - st["front"]["hip_to_feet"]) * S
    for v, x, pose, dots in (("side", 200, STAND["side"], False), ("q34", 460, STAND["q34"], False), ("front", 730, STAND["front"], False),
                             ("q34", 1210, POINT["q34"], True), ("front", 1500, POINT["front"], True)):
        render(sc, v, x * S, HIPc, pose=pose, dots=dots)
    dr = ImageDraw.Draw(sc)
    try: font = ImageFont.truetype(FONT, round(22 * S))
    except OSError: font = ImageFont.load_default()
    top = HIPc - st["front"]["top_above_hip"] * S; hh = st["front"]["head_h"] * S
    dr.line((60 * S, top, 60 * S, FEET * S), fill=(30, 30, 70, 255), width=max(1, round(2 * S)))
    for k in (0, 1, 2, 3, 4, 5, 6, 6.5):
        y = top + k * hh; dr.line((48 * S, y, 72 * S, y), fill=(230, 40, 40, 255), width=max(1, round(3 * S)))
        dr.text((76 * S, y - 12 * S), f"{k:g}", font=font, fill=(30, 30, 70, 255))
    dr.line((0, GY * S, 90 * S, GY * S), fill=(255, 140, 0, 255), width=max(1, round(3 * S)))
    dr.line((110 * S, FEET * S, 1700 * S, FEET * S), fill=(255, 210, 0, 255), width=max(1, round(2 * S)))
    board = Image.new("RGB", (1920, 2080), (14, 16, 24))
    board.paste(sc.convert("RGB").resize((1920, 1080), Image.Resampling.LANCZOS), (0, 0))
    try: f2 = ImageFont.truetype(FONT, 22)
    except OSError: f2 = ImageFont.load_default()
    i = 0
    for v in VIEWS:
        jx, jy = json.load(open(f"{OUT}/chars/hana/{v}/rig.json"))["parts"]["head"]["pivot"]
        for mood in MOODS:
            im = Image.open(f"{OUT}/chars/hana/{v}/head_{mood}.png").convert("RGBA"); w0 = im.width
            im.thumbnail((300, 300)); r = im.width / w0
            tile = Image.new("RGBA", (320, 320), (58, 66, 90, 255)); ox, oy = (320 - im.width) // 2, 16
            tile.alpha_composite(im, (ox, oy)); td = ImageDraw.Draw(tile)
            td.ellipse((ox + jx * r - 4, oy + jy * r - 4, ox + jx * r + 4, oy + jy * r + 4), fill=(0, 255, 255, 255))
            td.text((10, 6), f"{v} / {mood}", font=f2, fill=(240, 244, 252, 255))
            board.paste(tile.convert("RGB"), ((i % 6) * 320, 1080 + (i // 6) * 320)); i += 1
    board.paste(Image.open(f"{OUT}/closeups/hana_eyes.png").convert("RGB").resize((640, 360), Image.Resampling.LANCZOS), (0, 1720))
    board.paste(Image.open(f"{OUT}/bg/outside.png").convert("RGB").resize((640, 240), Image.Resampling.LANCZOS), (640, 1720))
    full = Image.new("RGBA", (round(2880 * S), round(1080 * S)))
    for L in ("wall", "board", "desks"): full.alpha_composite(Image.open(f"{OUT}/bg/{L}.png").convert("RGBA"))
    board.paste(full.convert("RGB").resize((640, 240), Image.Resampling.LANCZOS), (1280, 1720))
    board.save(f"{OUT}/chars_check.png"); print("check ->", f"{OUT}/chars_check.png")
    return st, ok

for v in VIEWS: build(v)
backgrounds()
closeup_eyes(os.path.join(OUT, "closeups", "hana_eyes.png"))
bad = joint_check()
print("joint check:", "OK (all pivots/attach + 4 faces x 3 views inside opaque discs r=8)" if not bad else bad[:12])
ok = True
if A.check:
    st, ok = check()
    if A.stats: json.dump(dict(st, floor_y=GY, board_inner=BOARD, scale=S), open(A.stats, "w"), indent=1)
sys.exit(1 if bad or not ok else 0)
