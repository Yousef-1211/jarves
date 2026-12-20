#!/usr/bin/env python3
"""اليوم 7 (أ): "هانا" بأربع زوايا + "كايتو" (بائع شاب، شخصية أصلية) بثلاث زوايا + أيدٍ قابلة للتبديل + props.
python3 make_chars.py [--scale 1.0] [--check] [--stats PATH]
مبني على training/day06/media/make_chars.py (نفس صيغة rig.json: file/pivot/parent/attach/z + "meta").
الواجهة: media/chars/<hana|kaito>/<side|q34|front|back>/rig.json (back لهانا فقط).
  side وq34: الوجه نحو يمين الشاشة؛ _f القريبة و_b البعيدة (أفتح من اليوم 6: ذراع x0.85، ساق x0.92).
  front/back: _l/_r = يسار/يمين الشاشة. الزوايا بالدرجات، الموجب = عكس عقارب الساعة على الشاشة.
  الوجوه head_<calm|talk|smile|shock|laugh|wide_shock|angry|cry|big_laugh|embarrassed>.png (back: head.png فقط). الحواجب داخل كل وجه.
  الأيدي أجزاء مستقلة hand_<side> (ابن arm_lower عند الرسغ، تحته في z) وملفاتها hand_<side>_<open|fist|point>.png
  بنفس المقاس والـpivot؛ التبديل = تغيير "file" فقط.
props: media/props/*.png + props.json (grip = نقطة المقبض توضع على pivot اليد).
الشخصية بيانات: PAL (ألوان) + HVS (رأس لكل زاوية) + LIMBS (أطوال) + TATT (مفاصل الجذع)؛ الكود مشترك."""
import argparse, copy, json, math, os, shutil, sys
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
MOODS = ("calm", "talk", "smile", "shock", "laugh", "wide_shock", "angry", "cry", "big_laugh", "embarrassed", "worried"); SPLIT = False; HANDS = ("open", "fist", "point")
NECK_ATT, COLLAR, PELVIS, HIP_Y = 122, 132, 310, 336
HC, HPY, TOFF = (170, 140), 70, (130, -100)
KB_ARM, KB_LEG = .85, {"q34": .92, "side": .88}
CHARS = {"hana": dict(views=("side", "q34", "front", "back")), "kaito": dict(views=("side", "q34", "front", "back"))}
HEADS = {"hana": (6.3, 6.7), "kaito": (6.3, 7.0)}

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
def taper(cx, py, ey, r1, r2, bl=0.0, br=0.0, m=0.0):
    L = ey - py; mu = m * r1
    def f(c):
        c.move_to(cx - r1, py)
        c.curve_to(cx - r1 - bl - mu, py + .32 * L, cx - r2 - bl * .7 - mu * .3, py + .72 * L, cx - r2, ey)
        c.line_to(cx + r2, ey)
        c.curve_to(cx + r2 + br * .7 + mu * .3, py + .72 * L, cx + r1 + br + mu, py + .32 * L, cx + r1, py)
        c.close_path()
    return f
def q2c(p0, q, p2):
    return (p0[0] + 2 / 3 * (q[0] - p0[0]), p0[1] + 2 / 3 * (q[1] - p0[1]), p2[0] + 2 / 3 * (q[0] - p2[0]), p2[1] + 2 / 3 * (q[1] - p2[1]), p2[0], p2[1])
def smooth(pts):
    """منحنى مغلق ناعم (Catmull-Rom) يمر بكل النقاط: يلغي حواف المضلّع."""
    n = len(pts)
    def f(c):
        c.move_to(*pts[0])
        for i in range(n):
            p0, p1, p2, p3 = pts[i - 1], pts[i], pts[(i + 1) % n], pts[(i + 2) % n]
            c.curve_to(p1[0] + (p2[0] - p0[0]) / 6, p1[1] + (p2[1] - p0[1]) / 6, p2[0] - (p3[0] - p1[0]) / 6, p2[1] - (p3[1] - p1[1]) / 6, *p2)
        c.close_path()
    return f
def _frame(r, t, bend):
    dx, dy = t[0] - r[0], t[1] - r[1]; L = math.hypot(dx, dy) or 1; nx_, ny_ = -dy / L, dx / L
    return nx_, ny_, (r[0] + dx * .5 + nx_ * bend, r[1] + dy * .5 + ny_ * bend)
def strand(r, t, w, bend=0.0):
    """خصلة عدسية: حادة عند الجذر والطرف، عرضها الأقصى w، منحنية بمقدار bend."""
    nx_, ny_, m = _frame(r, t, bend)
    qa, qb = (m[0] + nx_ * w, m[1] + ny_ * w), (m[0] - nx_ * w, m[1] - ny_ * w)
    def f(c):
        c.move_to(*r); c.curve_to(*q2c(r, qa, t)); c.curve_to(*q2c(t, qb, r)); c.close_path()
    return f
def sline(c, r, t, bend, w, color, k=.75, alpha=1.0):
    nx_, ny_, m = _frame(r, t, bend)
    e = tuple((1 - k) ** 2 * r[i] + 2 * (1 - k) * k * m[i] + k * k * t[i] for i in (0, 1)); q = tuple((1 - k) * r[i] + k * m[i] for i in (0, 1))
    c.new_path(); c.move_to(*r); c.curve_to(*q2c(r, q, e))
    c.set_source_rgba(*rgb(color), alpha); c.set_line_width(w * LWK); c.stroke()
def shifted(p, dx, dy):
    def f(c): c.save(); c.translate(dx, dy); p(c); c.restore()
    return f
def band_path(B):
    lt, rt, rb, lb, qt, qb = B
    def f(c):
        c.move_to(*lt); c.curve_to(*q2c(lt, qt, rt)); c.line_to(*rb); c.curve_to(*q2c(rb, qb, lb)); c.close_path()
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

PAL = {
 "hana": dict(skin=("#F6D9C4", "#E2B29A", "#C58E7C"), hair=("#C9935E", "#A5703F", "#7C4F2B"), hair_hi="#F0C995",
     iris="#38A866", iris_d="#0F5A33", iris_l="#B5F0B8", pupil="#08301A", lash=True, brow_w=1.0,
     blazer=("#2E3D68", "#212D50", "#151D36"), shirt=("#F7F7FB", "#D5D9E6", "#B3B9CC"), tie=("#D02F43", "#9A1F30"),
     skirt=("#2B355A", "#1F2745", "#141A30"), sock=("#262C4A", "#1B2038", "#11152A"), shoe=("#6B4430", "#4E301F", "#33200F"),
     gold="#E2BC5E", scrunch=("#D02F43", "#9A1F30", "#6E1522")),
 "kaito": dict(skin=("#F1CBAE", "#D9A688", "#B9846B"), hair=("#34313F", "#24212E", "#15131C"), hair_hi="#6E7194",
     iris="#C07A2C", iris_d="#5E3110", iris_l="#F4CB86", pupil="#2A1406", lash=False, brow_w=1.35,
     shirt=("#F2A93B", "#D38A26", "#AD6A17"), apron=("#3E9A5B", "#2E7A47", "#1F5A33"), pants=("#56688C", "#435372", "#323E57"),
     shoe=("#F0EFEA", "#CFCDC6", "#A5A39C"), band=("#FBFBF7", "#DCE0E8", "#BFC5D0"), cream="#F3E2B6"),
}
PAL["hana"].update(arm=PAL["hana"]["blazer"], sleeve=PAL["hana"]["blazer"], cuff=PAL["hana"]["shirt"], legu=PAL["hana"]["skin"], legl=PAL["hana"]["skin"])
PAL["kaito"].update(arm=PAL["kaito"]["skin"], sleeve=PAL["kaito"]["shirt"], cuff=PAL["kaito"]["shirt"], legu=PAL["kaito"]["pants"], legl=PAL["kaito"]["pants"])
P, CH = PAL["hana"], "hana"
LIMBS = {"hana": dict(UARM=116, FARM=100, THIGH=175, SHIN=149, au=(16, 11), al=(11, 7.5), lu=(22, 13), ll=(13, 8)),
         "kaito": dict(UARM=124, FARM=106, THIGH=190, SHIN=162, au=(17, 12), al=(12, 8), lu=(23, 14), ll=(14, 9))}
EYE_M = {"calm": dict(to=1.0, ti=.95, ii=.05, bot=.95, ir=1, pu=1), "talk": dict(to=1.0, ti=.95, ii=.05, bot=.95, ir=1, pu=1),
         "smile": dict(to=.85, ti=.8, ii=.12, bot=.42, ir=1, pu=1), "shock": dict(to=1.3, ti=1.3, ii=0, bot=1.2, ir=.55, pu=.35)}
EYE_M["laugh"] = EYE_M["smile"]
GAZE = None
BROW = {"calm": (-1, -5, -3), "talk": (-2, -7, -5), "smile": (-3, -8, -6), "shock": (-7, -14, -11), "laugh": (-4, -10, -9)}

EYE_M["blink"] = EYE_M["calm"]; BROW["blink"] = BROW["calm"]
EYES = ("calm", "smile", "laugh", "shock", "blink", "look_l", "look_r")
def mirror(pts): return [(-x, y) for x, y in pts]
HVH = {
 "front": dict(skull=(0, 0), hc=(0, -4), top_r=47,
     jaw=[(-41, 10), (-38, 28), (-28, 42), (-12, 50), (0, 53), (12, 50), (28, 42), (38, 28), (41, 10)],
     eyes=[(-17, 19, 10, 10.5, -1), (17, 19, 10, 10.5, 1)], mouth=(0, 43), nose=[(1.5, 32), (-.5, 35.5), (1.5, 36)],
     ear=None, ears=[], neck=[(-11, 34), (11, 34), (12.5, 84), (-12.5, 84)], nx=0, gaze=0,
     cap=arcpts((0, -4), 47, 198, -18, 12, 0) + [(42, 8), (26, -6), (10, -10), (-10, -10), (-26, -6), (-42, 8)],
     strands=[((-30, -34), (-40, 18), 14, -3), ((30, -34), (40, 18), 14, 3), ((-22, -40), (-30, 8), 15, -3), ((22, -40), (31, 8), 15, 3),
              ((-12, -44), (-19, 3), 15, -2), ((12, -44), (20, 4), 15, 2), ((-2, -46), (-7, 6), 15, -3), ((6, -46), (9, 4), 14, 3)],
     locks=[((38, -2), (46, 66), 12, 5), ((-38, -2), (-46, 66), 12, -5)], ahoge=((2, -49), (10, -58), 5, -3),
     back=arcpts((0, -4), 47, 215, -35, 25, 0) + [(44, 40), (-44, 40)],
     tail=[(40, 24), (56, 46), (62, 80), (55, 112), (50, 86), (44, 60), (36, 40)], tie=None, band=None, knot=None,
     shade=[(-90, -90), (-24, -90), (-26, 10), (-18, 44), (-4, 90), (-90, 90)], deep=[(-90, -90), (-37, -90), (-36, 30), (-22, 90), (-90, 90)],
     blush=[(-22, 33), (22, 33)], drop=(50, 0)),
 "q34": dict(skull=(0, 0), hc=(-4, -4), top_r=47,
     jaw=[(-40, 10), (-34, 32), (-16, 48), (4, 54), (16, 53), (32, 42), (42, 24), (44, 0), (40, -14)],
     eyes=[(8, 19, 10, 10.5, -1), (33, 18, 6.5, 10, 1)], mouth=(27, 44), nose=[(40, 29), (43.5, 34), (39, 35)],
     ear=(-20, 21), ears=[], neck=[(-16, 34), (10, 36), (12, 84), (-16, 84)], nx=-2, gaze=.15,
     cap=arcpts((-4, -4), 47, 210, -10, 12, 0) + [(40, 2), (26, -6), (8, -10), (-12, -8), (-30, 4)],
     strands=[((-26, -34), (-36, 10), 14, -3), ((-14, -42), (-21, 2), 15, -2), ((-4, -46), (-6, 5), 15, -2), ((8, -44), (8, 6), 15, 2),
              ((18, -40), (22, 6), 14, 3), ((26, -34), (34, 6), 13, 3), ((30, -26), (43, 12), 11, 4)],
     locks=[((-8, 2), (-12, 58), 11, -3), ((40, 4), (46, 48), 9, 4)], ahoge=((-4, -49), (4, -58), 5, -3),
     back=arcpts((-4, -4), 47, 235, 25, 30, 0) + [(-30, 40), (-46, 34)],
     tail=[(-30, -36), (-58, -42), (-80, -22), (-90, 14), (-86, 50), (-94, 86), (-78, 72), (-72, 100), (-62, 64), (-54, 30), (-46, 4), (-34, -12)],
     tie=(-36, -30, -30), band=None, knot=None,
     shade=[(-90, -90), (-14, -90), (-10, 20), (2, 48), (20, 90), (-90, 90)], deep=[(-90, -90), (-34, -90), (-30, 40), (-10, 90), (-90, 90)],
     blush=[(10, 34), (36, 33)], drop=(52, -2)),
 "side": dict(skull=(-4, 0), hc=(-6, -4), top_r=47,
     jaw=[(24, -30), (36, -12), (40, 2), (39, 14), (46, 27), (41, 31), (41, 36), (43, 39), (40, 42), (41, 45), (37, 49), (32, 55), (18, 56), (0, 50), (-16, 36), (-20, 10)],
     eyes=[(28, 19, 6, 10.5, 1)], mouth=(40, 40), nose=None,
     ear=(-6, 21), ears=[], neck=[(-14, 34), (10, 40), (12, 84), (-14, 84)], nx=-1, gaze=.15,
     cap=arcpts((-6, -4), 47, 225, 12, 12, 0) + [(38, -10), (24, -14), (6, -14), (-12, -10), (-24, 2), (-32, 20)],
     strands=[((-12, -44), (-6, 0), 15, -3), ((0, -46), (12, 2), 15, 3), ((10, -42), (25, 2), 14, 3), ((18, -36), (35, -2), 12, 4), ((24, -28), (43, -6), 10, 4)],
     locks=[((2, -4), (6, 50), 11, 3)], ahoge=((-10, -49), (-2, -58), 5, -3),
     back=arcpts((-6, -4), 47, 250, 60, 30, 0) + [(-30, 40), (-46, 30)],
     tail=[(-34, -40), (-62, -46), (-86, -26), (-96, 10), (-92, 48), (-100, 86), (-84, 74), (-78, 102), (-68, 66), (-60, 30), (-52, 2), (-40, -16)],
     tie=(-40, -34, -40), band=None, knot=None,
     shade=[(-90, -90), (6, -90), (10, 30), (16, 90), (-90, 90)], deep=[(-90, -90), (-20, -90), (-16, 90), (-90, 90)],
     blush=[(30, 33)], drop=(44, -24)),
}
def kaito_hv():
    H = {v: copy.deepcopy(HVH[v]) for v in ("front", "q34", "side")}
    off = dict(ahoge=None, back=None, tail=None, tie=None, top_r=51)
    H["front"].update(off, eyes=[(-17, 21, 9.5, 8.5, -1), (17, 21, 9.5, 8.5, 1)], ears=[(-44, 24), (44, 24)],
        cap=arcpts((0, -4), 46, 200, -20, 11, 0) + [(44, 18), (38, 0), (0, -10), (-38, 0), (-44, 18)],
        strands=[((-30, -26), (-40, 20), 13, -4), ((-18, -32), (-26, 13), 13, -3), ((-6, -34), (-10, 12), 13, -2), ((7, -34), (9, 12), 13, 2), ((19, -32), (25, 13), 13, 3), ((31, -26), (40, 19), 13, 4)],
        locks=[((-42, 2), (-43, 24), 7, -1), ((42, 2), (43, 24), 7, 1)], band=((-47, -4), (47, -4), (47, 8), (-47, 8), (0, -28), (0, -14)), knot=None)
    H["q34"].update(off, eyes=[(8, 21, 9.5, 8.5, -1), (33, 20, 6.2, 8.2, 1)],
        cap=arcpts((-4, -4), 46, 215, 5, 10, 0) + [(36, -8), (10, -12), (-20, -8), (-34, 8), (-40, 22)],
        strands=[((-28, -24), (-36, 18), 12, -3), ((-17, -32), (-22, 13), 13, -2), ((-5, -35), (-6, 12), 13, -2), ((8, -33), (10, 12), 13, 2), ((20, -29), (26, 12), 12, 3), ((30, -22), (42, 12), 10, 4)],
        locks=[((-14, 2), (-14, 22), 7, -1)], band=((-50, 2), (44, -6), (44, 6), (-50, 14), (-4, -30), (-4, -16)), knot=(-50, 6))
    H["side"].update(off, eyes=[(28, 21, 5.8, 8.5, 1)],
        cap=arcpts((-6, -4), 46, 235, 14, 13, 0) + [(36, -14), (20, -16), (0, -14), (-14, -6), (-22, 10), (-26, 28)],
        strands=[((-8, -34), (-4, 12), 12, 2), ((4, -36), (13, 8), 13, 3), ((14, -34), (25, 6), 12, 3), ((23, -30), (35, 3), 11, 4), ((30, -24), (43, -3), 9, 4)],
        locks=[((-4, 0), (-2, 22), 7, 1)], band=((-52, -2), (42, -16), (42, -4), (-52, 10), (-8, -34), (-8, -20)), knot=(-54, 2))
    return H
HVS = {"hana": HVH, "kaito": kaito_hv()}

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
    c.new_path(); c.rectangle(x - 2 * rx, y - 2 * ry, 4 * rx, 1.3 * ry); c.set_source_rgb(*rgb("#E6EAF4")); c.fill()  # ظل جفن أخف
    irx, iry = .66 * rx * m["ir"], .82 * ry * m["ir"]; ix, iy = x + gz * rx, y + .12 * ry
    g = cairo.LinearGradient(0, iy - iry, 0, iy + iry)
    for off, col in ((0, P["iris_d"]), (.5, P["iris"]), (1, P["iris_l"])): g.add_color_stop_rgb(off, *rgb(col))
    c.new_path(); ell(ix, iy, irx, iry)(c); c.set_source(g); c.fill_preserve()
    c.set_source_rgb(*INK); c.set_line_width(1.1 * LWK); c.stroke()
    c.new_path(); ell(ix, iy + .05 * iry, .46 * irx * m["pu"], .5 * iry * m["pu"])(c); c.set_source_rgb(*rgb(P["pupil"])); c.fill()
    c.new_path(); c.rectangle(x - 2 * rx, y - 2 * ry, 4 * rx, 1.5 * ry); c.set_source_rgba(*rgb("#1A1430"), .13); c.fill()
    c.new_path(); ell(ix - .32 * irx, iy - .36 * iry, .34 * irx, .27 * iry, -20)(c); c.set_source_rgb(1, 1, 1); c.fill()
    c.new_path(); circ(ix + .38 * irx, iy + .42 * iry, .15 * irx + .3)(c); c.fill()
    c.restore()
    c.new_path(); eye_curves(c, x, y, rx, ry, o, m, "top"); c.set_source_rgb(*INK); c.set_line_width((2.6 if P["lash"] else 2.3) * LWK); c.stroke()
    if P["lash"]:
        c.new_path(); poly([O, (O[0] + o * rx * .45, O[1] - ry * .5), (O[0] - o * rx * .25, O[1] - ry * .55)])(c); c.fill()
    c.new_path(); eye_curves(c, x, y, rx, ry, o, m, "bot"); c.set_source_rgba(*INK, .8); c.set_line_width(1.0 * LWK); c.stroke()

def closed_eye(c, x, y, rx, ry, o):
    c.new_path(); c.move_to(x - rx * .95, y + ry * .05); c.curve_to(x - rx * .45, y + ry * .72, x + rx * .45, y + ry * .72, x + rx * .95, y + ry * .05)
    c.set_source_rgb(*INK); c.set_line_width(2.6 * LWK); c.stroke()
    if P["lash"]:
        c.new_path(); c.move_to(x + o * rx * .9, y + ry * .1); c.line_to(x + o * rx * 1.22, y - ry * .22); c.set_line_width(1.8 * LWK); c.stroke()
    c.new_path(); c.move_to(x - rx * .5, y + ry * .62); c.curve_to(x - rx * .2, y + ry * .9, x + rx * .2, y + ry * .9, x + rx * .5, y + ry * .62)
    c.set_source_rgba(*rgb("#C58E7C"), .6); c.set_line_width(1.0 * LWK); c.stroke()

def happy_eye(c, x, y, rx, ry, w=2.8):
    c.new_path(); c.move_to(x - rx * .95, y + ry * .3); c.curve_to(x - rx * .5, y - ry * .75, x + rx * .5, y - ry * .75, x + rx * .95, y + ry * .3)
    c.set_source_rgb(*INK); c.set_line_width(w * LWK); c.stroke()

def brow(c, ex, ey, rx, ry, o, mood):
    """حاجب مخروطي (رفيع عند الطرف الخارجي، سميك عند الداخلي) بخمس حالات."""
    top = ey - ry * 1.3; a, mm_, b = BROW[mood]; wk = P.get("brow_w", 1.0)
    A_, M_, B_ = (ex + o * rx * 1.05, top + a), (ex, top + mm_), (ex - o * rx * 1.1, top + b)
    pts = [tuple((1 - t) ** 2 * A_[i] + 2 * (1 - t) * t * M_[i] + t * t * B_[i] for i in (0, 1)) for t in [k / 8 for k in range(9)]]
    L1, L2 = [], []
    for i, (x, y) in enumerate(pts):
        j0, j1 = max(i - 1, 0), min(i + 1, 8); dx, dy = pts[j1][0] - pts[j0][0], pts[j1][1] - pts[j0][1]; L = math.hypot(dx, dy) or 1
        w = (.55 + 1.35 * i / 8) * wk * (1.2 if mood in ("shock", "wide_shock", "angry") else 1.0)
        L1.append((x - dy / L * w, y + dx / L * w)); L2.append((x + dy / L * w, y - dx / L * w))
    c.new_path(); poly(L1 + L2[::-1])(c); c.set_source_rgb(*rgb(P["hair"][2])); c.fill()

def mouth(c, v, mood, mx, my):
    D, T = "#5E1F2C", "#DC7482"
    if mood == "blink": mood = "calm"
    if v == "side":
        if mood == "calm": line(c, [(mx + 1, my), (mx - 5, my + 1)], 1.3)
        elif mood == "embarrassed": line(c, [(mx + 1, my), (mx - 1.5, my + 1.2), (mx - 3.5, my - .4), (mx - 6, my + 1)], 1.3)
        elif mood == "smile":
            c.new_path(); c.move_to(mx + 1, my); c.curve_to(mx - 2, my + 1.2, mx - 5, my + .5, mx - 7, my - 2.2)
            c.set_source_rgb(*INK); c.set_line_width(1.4 * LWK); c.stroke()
        else:
            h, dd = {"talk": (3.4, 7), "shock": (6, 9), "laugh": (8, 11), "wide_shock": (12, 9), "angry": (7, 11), "cry": (8, 9), "big_laugh": (11, 12)}[mood]
            mo = [poly([(mx + 2.5, my - 1.2), (mx - dd, my + (-1.5 if mood in ("laugh", "big_laugh") else .4)), (mx + 2.5, my + h)])]
            blob(c, mo, D, lw=.9); inside(c, mo, T, rect(mx - 20, my + h * .5, 40, 20))
        return
    w = .82 if v == "q34" else 1.0
    X = lambda dx: mx + dx * w
    if mood in BIGM: big_mouth(c, mood, mx - (3 if v == "q34" else 0), my, w * (.85 if v == "q34" else 1)); return
    if mood == "calm":
        c.new_path(); c.move_to(X(-5), my); c.curve_to(X(-2), my + 1.7, X(2), my + 1.7, X(5), my - .4)
        c.set_source_rgb(*INK); c.set_line_width(1.5 * LWK); c.stroke(); return
    if mood == "talk": mo, ty = [ell(mx, my + 1.5, 4.4 * w, 3.4)], my + 2.6
    elif mood == "smile":
        mo = [lambda cc: (cc.move_to(X(-7), my - 1), cc.line_to(X(7), my - 1.6), cc.curve_to(X(5.5), my + 7.5, X(-5.5), my + 7.5, X(-7), my - 1), cc.close_path())]
        ty = my + 3.6
    elif mood == "laugh":
        mo = [lambda cc: (cc.move_to(X(-9), my - 2), cc.line_to(X(9), my - 2.5), cc.curve_to(X(8), my + 12, X(-8), my + 12, X(-9), my - 2), cc.close_path())]
        ty = my + 5
    else: mo, ty = [ell(mx, my + 3, 5.2 * w, 7)], my + 5.5
    blob(c, mo, D, lw=1.1); inside(c, mo, T, rect(mx - 20, ty, 40, 20))
    if mood in ("smile", "laugh"): inside(c, mo, "#FFFFFF", rect(mx - 20, my - 4, 40, 4.2))

def hair_piece(c, path, sreg, dreg, band, lw=1.0, rimit=False):
    hb, hs, hd = P["hair"]
    blob(c, [path], hb, lw); inside(c, [path], hs, sreg); inside(c, [path], hd, dreg, .8)
    if band: inside(c, [path], P["hair_hi"], band, .85)
    if rimit: rim(c, [path])

def draw_head(c, v, mood):
    """الرأس بإحداثيات محلية: مركز الجمجمة (0,0)، الذقن ≈ 53، pivot الرقبة (nx, 70)."""
    G = HVS[CH][v]; m = EYE_M[mood]; hb, hs, hd = P["hair"]; o = G["hc"]; SK = P["skin"]
    sreg = poly([(-300, -300), (o[0] - 12, -300), (o[0] - 12, o[1] - 24), (o[0] + 200, o[1] + 4), (300, 300), (-300, 300)])
    dreg = rect(-300, -300, o[0] - 34 + 300, 900)
    ring = smooth([polar(o, a, 38) for a in range(150, 29, -12)] + [polar(o, a, 31) for a in range(30, 151, 12)])
    if G.get("back"):
        bk = [smooth(G["back"])]; cel(c, bk, hs, hs, hd, NONE, rect(-300, 8, 600, 300), rimit=False)
    if G.get("tail") and not SPLIT: draw_tail(c, G)
    neck = [poly(G["neck"])]
    cel(c, neck, SK[1], SK[1], SK[2], NONE, poly([(-60, 28), (60, 28), (60, 58), (-60, 50)]), rimit=False)
    for ex, ey in G.get("ears") or []:
        ear = [ell(ex, ey, 6, 9.5)]; sg = 1 if ex < 0 else -1
        cel(c, ear, *SK, rect(-300, -300, ex + 300, 900) if ex < 0 else NONE, rect(-300, ey + 6, 900, 300), lw=1.5, rimit=False)
        line(c, [(ex + 2 * sg, ey - 5), (ex - 2 * sg, ey), (ex + 2 * sg, ey + 5)], 1.1, SK[2])
    sx, sy = G["skull"]
    D = JD.get(mood, 0); jaw = [(x, y + D * min(1, max(0, (y - 20) / 25))) for x, y in G["jaw"]]
    face = [circ(sx, sy, 42), poly(jaw)]
    blob(c, face, SK[0])
    inside(c, face, SK[1], poly(G["shade"])); inside(c, face, SK[2], poly(G["deep"]), .5)
    hp = [smooth(G["cap"])] + [strand(*s_) for s_ in G["strands"]] + ([band_path(G["band"])] if G.get("band") else [])
    for p in hp: inside(c, face, SK[1], shifted(p, 0, 6), .9)
    rim(c, face)
    if G["ear"]:
        ex, ey = G["ear"]; ear = [ell(ex, ey, 6, 9.5)]
        cel(c, ear, *SK, rect(-300, -300, ex + 300, 900), rect(-300, ey + 6, 900, 300), lw=1.5, rimit=False)
        line(c, [(ex + 2, ey - 5), (ex - 2, ey), (ex + 2, ey + 5)], 1.1, SK[2])
    happy = mood in ("smile", "laugh", "big_laugh")
    for bx, by in G["blush"]:
        c.new_path(); ell(bx, by, 7, 3)(c); c.set_source_rgba(*rgb("#F2909A"), .55 if happy else .25); c.fill()
        if happy:
            for k in (-3, 0, 3): line(c, [(bx + k + 1.5, by - 2), (bx + k - 1, by + 2)], .8, "#D86A78", .8)
    if G["nose"]: line(c, G["nose"], 1.3, SK[2])
    for ex, ey, rx, ry, oo in G["eyes"]:
        if mood == "laugh": happy_eye(c, ex, ey, rx, ry)
        elif mood == "big_laugh": happy_eye(c, ex, ey + 1, rx * 1.12, ry * 1.1, 3.4)
        elif mood == "blink": closed_eye(c, ex, ey, rx, ry, oo)
        elif mood == "cry": cry_eye(c, ex, ey, rx, ry, oo)
        elif mood == "wide_shock": white_eye(c, ex, ey, rx, ry)
        else: anime_eye(c, ex, ey, rx, ry, m, oo, (G["gaze"] if GAZE is None else GAZE) + (-.4 if mood == "embarrassed" else 0))
    mouth(c, v, mood, G["mouth"][0], G["mouth"][1] + D * .45)
    for r, t, w, b in G["locks"]:
        hair_piece(c, strand(r, t, w, b), NONE, rect(-300, 36, 600, 300), None, lw=.9); sline(c, r, t, b, .8, hd, k=.8)
    cp = smooth(G["cap"]); hair_piece(c, cp, sreg, dreg, ring, lw=1.0, rimit=True)
    c.save(); clipto(c, [cp])
    for a in (140, 115, 90, 65, 40): sline(c, polar(o, a, 16), polar(o, a + 8, 46), 3, .9, hd, k=1.0)
    c.restore()
    for r, t, w, b in G["strands"]:
        hair_piece(c, strand(r, t, w, b), sreg, dreg, ring, lw=.9); sline(c, r, t, b, .8, hd, k=.8)
    if G.get("band"):
        bd = [band_path(G["band"])]; W3 = P["band"]
        cel(c, bd, *W3, rect(-300, -300, o[0] - 18 + 300, 900), rect(-300, -300, o[0] - 38 + 300, 900), lw=1.1)
        inside(c, bd, W3[1], shifted(band_path(G["band"]), 0, 8), .7)
    if G.get("knot"):
        kx, ky = G["knot"]; W3 = P["band"]
        for r, t, w, b in (((kx, ky), (kx - 15, ky + 30), 7, -3), ((kx, ky), (kx - 5, ky + 34), 6, 3)):
            cel(c, [strand(r, t, w, b)], *W3, rect(-300, -300, kx - 4 + 300, 900), NONE, lw=1.0, rimit=False)
        lo = [ell(kx - 6, ky - 4, 6, 4, -30), ell(kx + 3, ky - 6, 5, 3.5, 30)]
        cel(c, lo, *W3, rect(-300, ky - 3, 600, 40), NONE, lw=1.0, rimit=False)
        cel(c, [circ(kx, ky, 3.5)], *W3, NONE, NONE, lw=1.0, rimit=False)
    if G.get("ahoge"):
        r, t, w, b = G["ahoge"]; hair_piece(c, strand(r, t, w, b), NONE, NONE, None, lw=.9)
    if G.get("tie"):
        tx, ty, ta = G["tie"]; tie = [ell(tx, ty, 7, 10, ta)]
        cel(c, tie, *P["scrunch"], rect(-300, ty, 600, 50), rect(-300, ty + 5, 600, 50), lw=1.5)
    for ex, ey, rx, ry, oo in G["eyes"]: brow(c, ex, ey, rx, ry, oo, mood)
    x, y = G["drop"]
    if mood == "shock":
        dr = [circ(x, y, 4.5), poly([(x - 4, y + 1), (x + 4, y + 1), (x, y - 12)])]
        cel(c, dr, "#CFEBFF", "#9DCBF0", "#7DB0DC", rect(-300, y + 1, 600, 50), rect(-300, y + 2.5, 600, 50), lw=1.3, rimit=False)
    if mood == "laugh":
        for k in (-1, 0, 1): line(c, [polar((x - 4, y + 2), 50 + k * 28, 6), polar((x - 4, y + 2), 50 + k * 28, 14)], 1.8)
    if mood in BIGM: comic_fx(c, G, mood, o)

def draw_back(c, part):
    if CH == "kaito": return draw_back_kaito(c, part)
    """هانا من الخلف: كتلة شعر بخصلات عند النقرة + ذيل حصان (يُرسم بعد قطع الرقبة)."""
    hb, hs, hd = P["hair"]; SK = P["skin"]; o = (0, -4)
    ring = smooth([polar(o, a, 38) for a in range(150, 29, -12)] + [polar(o, a, 31) for a in range(30, 151, 12)])
    sreg, dreg = rect(-300, -300, 286, 900), rect(-300, -300, 264, 900)
    if part == "base":
        neck = [poly([(-12, 30), (12, 30), (12.5, 84), (-12.5, 84)])]
        cel(c, neck, SK[1], SK[1], SK[2], NONE, rect(-60, 30, 120, 22), rimit=False)
        for ex in (-44, 44):
            cel(c, [ell(ex, 20, 5.5, 9)], *SK, rect(-300, -300, 300 + ex, 900), NONE, lw=1.4, rimit=False)
        mass = smooth(arcpts(o, 47, 200, -20, 10, 0) + [(44, 24), (40, 40), (28, 48), (14, 44), (0, 50), (-14, 44), (-28, 48), (-40, 40), (-44, 24)])
        hair_piece(c, mass, sreg, dreg, ring, lw=1.0, rimit=True)
        c.save(); clipto(c, [mass])
        for a in (160, 140, 120, 100, 80, 60, 40, 20): sline(c, (0, -26), polar(o, a, 52), 4 if a < 90 else -4, .9, hd, k=.9)
        c.restore()
        for r, t, w, b in (((-30, 4), (-38, 42), 12, -3), ((30, 4), (38, 42), 12, 3), ((-17, 8), (-22, 48), 13, -2), ((17, 8), (22, 48), 13, 2),
                           ((-5, 10), (-8, 52), 12, -2), ((6, 10), (9, 52), 12, 2)):
            hair_piece(c, strand(r, t, w, b), sreg, dreg, None, lw=.9); sline(c, r, t, b, .8, hd, k=.8)
    else:
        tail = [smooth([(-9, -30), (9, -30), (17, -6), (21, 30), (17, 70), (11, 100), (5, 120), (0, 110), (-6, 122), (-12, 100), (-18, 68), (-21, 28), (-17, -6)])]
        cel(c, tail, hb, hs, hd, rect(-300, -300, 296, 900), rect(-300, -300, 286, 900))
        inside(c, tail, P["hair_hi"], ell(4, 4, 7, 16), .8)
        c.save(); clipto(c, tail)
        for tx, b in ((-12, -9), (-4, -3), (6, 6), (13, 9)): sline(c, (0, -24), (tx, 114), b, .9, hd, k=.92)
        c.restore()
        cel(c, [ell(0, -28, 13, 8)], *P["scrunch"], rect(-300, -27, 600, 40), rect(-300, -23, 600, 40), lw=1.3)

def draw_back_kaito(c, part):
    """كايتو من الخلف: كتلة شعر + 6 خصل ناعمة عند النقرة + العصابة وعقدتها."""
    if part != "base": return
    hb, hs, hd = P["hair"]; SK = P["skin"]; o = (0, -4); W3 = P["band"]
    ring = smooth([polar(o, a, 39) for a in range(150, 29, -12)] + [polar(o, a, 32) for a in range(30, 151, 12)])
    sreg, dreg = rect(-300, -300, 286, 900), rect(-300, -300, 266, 900)
    neck = [poly([(-13, 30), (13, 30), (13.5, 84), (-13.5, 84)])]
    cel(c, neck, SK[1], SK[1], SK[2], NONE, rect(-60, 30, 120, 22), rimit=False)
    for ex in (-45, 45):
        cel(c, [ell(ex, 22, 5.5, 9)], *SK, rect(-300, -300, 300 + ex, 900), NONE, lw=1.4, rimit=False)
    mass = smooth(arcpts(o, 48, 200, -20, 10, 0) + [(46, 20), (42, 34), (30, 40), (15, 37), (0, 41), (-15, 37), (-30, 40), (-42, 34), (-46, 20)])
    hair_piece(c, mass, sreg, dreg, ring, lw=1.0, rimit=True)
    c.save(); clipto(c, [mass])
    for a in (160, 135, 110, 70, 45, 20): sline(c, (0, -30), polar(o, a, 52), 4 if a < 90 else -4, .9, hd, k=.9)
    c.restore()
    for r, t, w, b in (((-33, 2), (-38, 38), 11, -3), ((-20, 6), (-23, 46), 12, -2), ((-7, 8), (-8, 50), 12, -2),
                       ((7, 8), (9, 50), 12, 2), ((20, 6), (24, 46), 12, 2), ((33, 2), (39, 38), 11, 3)):
        hair_piece(c, strand(r, t, w, b), sreg, dreg, None, lw=.9); sline(c, r, t, b, .8, hd, k=.8)
    bd = [band_path(((-48, -6), (48, -6), (48, 7), (-48, 7), (0, 2), (0, 16)))]
    cel(c, bd, *W3, rect(-300, -300, 286, 900), rect(-300, -300, 262, 900), lw=1.1)
    kx, ky = 4, 7
    for r, t, w, b in (((kx, ky), (kx - 10, ky + 32), 7, -3), ((kx, ky), (kx + 8, ky + 36), 6, 3)):
        cel(c, [strand(r, t, w, b)], *W3, rect(-300, -300, kx - 3 + 300, 900), NONE, lw=1.0, rimit=False)
    cel(c, [ell(kx - 7, ky - 3, 7, 4.5, -25), ell(kx + 7, ky - 4, 6.5, 4, 25)], *W3, rect(-300, ky - 2, 600, 40), NONE, lw=1.0, rimit=False)
    cel(c, [circ(kx, ky, 3.8)], *W3, NONE, NONE, lw=1.0, rimit=False)

def apron_back(c, Ap, sreg, dreg):
    for a, b in (((-40, 140), (30, 258)), ((40, 140), (-30, 258))):
        line(c, [a, b], 8.6); line(c, [a, b], 5.6, Ap[1])
    cel(c, [poly([(-58, 254), (58, 254), (58, 268), (-58, 268)])], *Ap, sreg, dreg, lw=1.1, rimit=False)
    for r, t, w, b in (((0, 262), (-8, 300), 6, -3), ((0, 262), (7, 304), 6, 3)):
        cel(c, [strand(r, t, w, b)], *Ap, NONE, NONE, lw=1.0, rimit=False)
    cel(c, [ell(-9, 260, 9, 6, -15), ell(9, 260, 9, 6, 15)], *Ap, rect(-200, 261, 400, 20), NONE, lw=1.0, rimit=False)
    cel(c, [circ(0, 261, 4)], Ap[1], Ap[2], Ap[2], NONE, NONE, lw=1.0, rimit=False)

def head_part(path, v, mood):
    cv = Canvas(320, 320); c = cv.c; nx = 0 if v == "back" else HVS[CH][v]["nx"]
    c.save(); c.translate(*HC)
    if v == "back": draw_back(c, "base")
    else: draw_head(c, v, mood)
    c.new_path(); c.rectangle(nx - 22, HPY + 9, 44, 200); c.set_operator(cairo.OPERATOR_CLEAR); c.fill(); c.set_operator(cairo.OPERATOR_OVER)
    if v == "back" and not (SPLIT and CH == "hana"): draw_back(c, "tail")
    c.restore(); cv.save(path)
    return (HC[0] + nx, HC[1] + HPY)

def limb(path, L, r1, r2, cols, bl=0, br=0, rw=None, hx=0, extra=None, under=None, bump=None, mu=.2):
    pad = 10; R = rw or max(r1, r2) + max(bl, br, 0)
    w, h = 2 * R + 2 * pad, L + r1 + r2 + 2 * pad + hx
    cx, py = R + pad, pad + r1; ey = py + L
    cv = Canvas(w, h); c = cv.c
    shape = [circ(cx, py, r1), circ(cx, ey, r2), taper(cx, py, ey, r1, r2, bl, br, mu)] + ([bump(cx, py, ey, r1)] if bump else [])
    if under: under(c, cx, py, ey)
    band = lambda f1, f2: poly([(-9, -9), (cx - f1 * r1, -9), (cx - f1 * r1, py), (cx - f2 * r2, ey), (cx - f2 * r2, h + 9), (-9, h + 9)])
    cel(c, shape, *cols, band(.15, .3), band(.62, .66))
    if extra: extra(c, cx, py, ey, shape)
    cv.save(path)
    return (cx, py), (cx, ey)

def sleeve_up(c, cx, py, ey, shape):
    B = P["sleeve"]
    line(c, [(cx - 6, ey - 26), (cx + 3, ey - 14)], 1.2, B[2]); line(c, [(cx + 5, ey - 36), (cx + 8, ey - 24)], 1.0, B[2])
    line(c, [(cx - 3, py + 30), (cx + 1, py + 52)], 1.0, B[2])
def cuff(c, cx, py, ey, shape):
    B = P["sleeve"]
    line(c, [(cx - 4, py + 22), (cx + 4, py + 38)], 1.0, B[2]); line(c, [(cx + 3, py + 48), (cx + 6, py + 60)], 1.0, B[2])
    cel(c, [ell(cx, ey + 4, 8.5, 3.8)], *P["cuff"], rect(-50, ey + 5, 300, 40), NONE, lw=1.2, rimit=False)
def knee(c, cx, py, ey, shape): line(c, [(cx - 4, ey - 3), (cx + 2, ey - 1)], 1.0, P["legu"][2], .7)
def crease(c, cx, py, ey, shape): line(c, [(cx + 4, py + 24), (cx + 3, ey - 10)], 1.0, P["pants"][2], .8)
def hem(c, cx, py, ey, shape):
    c.save(); clipto(c, shape); line(c, [(-60, ey - 4), (400, ey - 2)], 1.4); c.restore()
    line(c, [(cx + 3, py + 20), (cx + 2, ey - 12)], 1.0, P["pants"][2], .8)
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
        if v in ("front", "back"): sh = [ell(cx, ey + 13, 10, 11), ell(cx, ey + 19, 12, 6.5)]
        elif v == "side": sh = [ell(cx + 8, ey + 16, 20, 10)]
        else: sh = [ell(cx + 5, ey + 16, 15, 10)]
        cel(c, sh, *P["shoe"], rect(-50, ey + 17, 300, 40), rect(-50, ey + 22, 300, 40), lw=1.8, rimit=False)
        line(c, [(cx - 6, ey + 11), (cx + 8, ey + 12)], 1.2, P["shoe"][2])
    return f

def tcap(x1, y1, x2, y2, r1, r2):
    """إصبع مستدق: دائرتان + رباعي مماس (قائمة مسارات)."""
    L = math.hypot(x2 - x1, y2 - y1) or 1; nx_, ny_ = -(y2 - y1) / L, (x2 - x1) / L
    return [poly([(x1 + nx_ * r1, y1 + ny_ * r1), (x2 + nx_ * r2, y2 + ny_ * r2), (x2 - nx_ * r2, y2 - ny_ * r2), (x1 - nx_ * r1, y1 - ny_ * r1)]),
            circ(x1, y1, r1), circ(x2, y2, r2)]
def hand(path, shape, th):
    """يد متدلية (الأصابع نحو +y)، pivot = مركز الرسغ (32,12)؛ th = جهة الإبهام على الشاشة."""
    cv = Canvas(64, 70); hand_draw(cv.c, shape, th); cv.save(path)
    return (32, 12)

def hand_draw(c, shape, th):
    cx, py = 32, 12; SK = P["skin"]
    sreg, dreg = rect(-9, -9, cx - 3 + 9, 400), rect(-9, -9, cx - 9 + 9, 400)
    if shape == "open":
        fing = sum([tcap(cx + r0, py + 18, cx + tp, py + ty, 2.3, 1.5) for r0, tp, ty in ((-6, -15, 35), (-2, -5, 38), (2, 5, 38), (6, 15, 35))], [])
        sh = [circ(cx, py, 9), ell(cx, py + 14, 9, 11), *fing, cap(cx + th * 7, py + 8, cx + th * 16, py + 17, 2.8)]
        cel(c, sh, *SK, sreg, dreg, lw=1.4, rimit=False)
        line(c, [(cx - th * 4, py + 13), (cx + th * 3, py + 19)], .8, SK[2], .8)
    else:
        if shape == "point":
            idx = [cap(cx + th * 4.5, py + 16, cx + th * 5, py + 43, 2.8)]
            cel(c, idx, *SK, sreg, NONE, lw=1.3, rimit=False)
            line(c, [(cx + th * 4.2, py + 36), (cx + th * 5.8, py + 36)], .8, SK[2])
            kn = [circ(cx - th * .5, py + 22, 3.3), circ(cx - th * 4.6, py + 22, 3.3), circ(cx - th * 8.2, py + 20.5, 3.1)]
        else:
            kn = [circ(cx + dx, py + 22, 3.4) for dx in (-6.3, -2.1, 2.1, 6.3)]
        sh = [circ(cx, py, 9), ell(cx, py + 14, 10.5, 9.5), *kn]
        cel(c, sh, *SK, sreg, dreg, lw=1.4, rimit=False)
        ks = sorted(k_x for k_x in [(-6.3 + 2.1) / 2, 0, (6.3 - 2.1) / 2 + 2.1 * 0] )
        for dx in ((-4.2, 0, 4.2) if shape == "fist" else (-th * 2.6, -th * 6.4)):
            line(c, [(cx + dx, py + 25), (cx + dx, py + 19)], .9, SK[2])
        thumb = [cap(cx + th * 9, py + 9, cx - th * 1, py + 16, 3.2)]
        cel(c, thumb, *SK, sreg, NONE, lw=1.2, rimit=False)

# ---------- اليوم 9: ملابس البيت، كوع/ركبة، وجوه كوميدية، شعر ثانوي، props المطبخ ----------
SECS = {}
def SET_SPLIT(b):
    global SPLIT
    SPLIT = b
EYE_M.update(wide_shock=EYE_M["shock"], angry=dict(to=.78, ti=.5, ii=.08, bot=.85, ir=.9, pu=.55), cry=EYE_M["calm"], big_laugh=EYE_M["smile"],
             embarrassed=dict(to=.92, ti=.9, ii=.1, bot=.72, ir=.95, pu=.85))
BROW.update(wide_shock=(-9, -18, -14), angry=(-9, -3, 5), cry=(1, -5, -12), big_laugh=(-5, -11, -10), embarrassed=(0, -5, -10))
JD = {"wide_shock": 8, "big_laugh": 6, "cry": 5, "angry": 4}
BIGM = ("wide_shock", "angry", "cry", "big_laugh", "embarrassed")
KF = ("calm", "smile", "wide_shock", "angry", "cry", "big_laugh", "embarrassed"); HF = ("calm", "smile", "big_laugh", "wide_shock", "embarrassed")
KHB = {"front": [((-36, 8), (-53, 38), 8, -3), ((36, 8), (53, 38), 8, 3)],
       "q34": [((-38, -6), (-65, 14), 10, -3), ((-36, 10), (-59, 36), 9, -2), ((-30, 24), (-47, 50), 7, -2)],
       "side": [((-42, -8), (-71, 10), 10, -3), ((-40, 8), (-65, 32), 9, -2), ((-34, 22), (-51, 48), 7, -2)]}

def draw_tail(c, G):
    hb, hs, hd = P["hair"]; tail = [smooth(G["tail"])]
    cel(c, tail, hb, hs, hd, rect(-300, 10, 600, 300), rect(-300, 64, 600, 300))
    c.save(); clipto(c, tail); r0 = G["tail"][0]
    for tx, ty in sorted(G["tail"], key=lambda p: p[1])[-4:]: sline(c, r0, (tx, ty), 6, 1.0, hd, k=.85)
    c.restore()

def secondary(d, v):
    """أجزاء شعر ثانوية أبناء head: pivot = attach = جذر الخصلة بإحداثيات صورة الرأس (نفس اللوحة 320x320)."""
    if CH == "hana":
        cv = Canvas(320, 320); c = cv.c; c.save(); c.translate(*HC)
        if v == "back": draw_back(c, "tail")
        else: draw_tail(c, HVS["hana"][v])
        c.restore(); cv.save(f"{d}/ponytail.png")
        if v == "back":
            im = Image.open(f"{d}/ponytail.png").convert("RGBA"); b = im.getbbox(); yy = b[1] + round(3 * S)
            xs = [x for x in range(b[0], b[2]) if im.getpixel((x, yy))[3] > 128] or [b[0], b[2]]
            SECS["ponytail"] = ((xs[0] + xs[-1]) / 2 / S, yy / S + 6)
        else:
            r0 = HVS["hana"][v]["tail"][0]; SECS["ponytail"] = (HC[0] + r0[0], HC[1] + r0[1])
    elif v in KHB:
        G = KHB[v]; cv = Canvas(320, 320); c = cv.c; c.save(); c.translate(*HC)
        for r, t, w, b in G:
            hair_piece(c, strand(r, t, w, b), NONE, rect(-300, r[1] + 10, 600, 300), None, lw=.9); sline(c, r, t, b, .8, P["hair"][2], k=.8)
        c.restore(); cv.save(f"{d}/hair_back.png")
        SECS["hair_back"] = (HC[0] + sum(s_[0][0] for s_ in G) / len(G), HC[1] + sum(s_[0][1] for s_ in G) / len(G))

def white_eye(c, x, y, rx, ry):
    """صدمة كوميدية: عين بيضاء مستديرة جاحظة بحدقة نقطة."""
    R_ = max(rx, ry) * 1.15; sq = max(rx / max(rx, ry), .62)
    blob(c, [ell(x, y - ry * .1, R_ * sq, R_)], "#FFFFFF", lw=1.7)
    c.new_path(); circ(x, y - ry * .05, R_ * .14)(c); c.set_source_rgb(*INK); c.fill()

def cry_eye(c, x, y, rx, ry, o):
    """جفن مضغوط متموّج + تيار دموع عريض نحو الأسفل."""
    sx_ = x + o * rx * .1
    st = [poly([(sx_ - rx * .5, y + ry * .2), (sx_ + rx * .5, y + ry * .2), (sx_ + rx * .95, y + ry * 4.0), (sx_ - rx * .95, y + ry * 4.0)]),
          ell(sx_, y + ry * 4.0, rx * .95, ry * .35)]
    cel(c, st, "#BFE6FF", "#8CCBF2", "#6FB2E3", rect(sx_ - 99, -300, 99 - rx * .2, 900), rect(-300, y + ry * 3.4, 900, 99), lw=1.1, rimit=False)
    line(c, [(sx_ - rx * .1, y + ry * .7), (sx_ - rx * .3, y + ry * 3.5)], 1.3, "#FFFFFF", .9)
    pts = [(x - rx + 2 * rx * k / 8, y + ry * (.1 + .16 * math.sin(k * 1.6))) for k in range(9)]
    line(c, pts, 3.0)
    for k in (-1, 1): line(c, [(x + k * rx * 1.0, y - ry * .05), (x + k * rx * 1.3, y - ry * .3)], 1.4)

def big_mouth(c, mood, mx, my, w):
    D, T = "#5E1F2C", "#DC7482"; X = lambda dx: mx + dx * w
    if mood == "embarrassed":
        line(c, [(X(-7), my), (X(-4), my - 1.6), (X(-1), my + .8), (X(2), my - 1.4), (X(5), my + .8), (X(7), my - .6)], 1.5); return
    if mood == "wide_shock": mo = [ell(mx, my + 4, 7 * w, 8.5)]
    elif mood == "angry": mo = [poly([(X(-11), my - 2), (X(11), my - 3.5), (X(8), my + 9), (X(-8), my + 9.5)])]
    elif mood == "cry": mo = [lambda cc: (cc.move_to(X(-8), my + 1), cc.curve_to(X(-3), my - 3, X(3), my - 3, X(8), my + 1), cc.curve_to(X(7), my + 11, X(-7), my + 11, X(-8), my + 1), cc.close_path())]
    else: mo = [lambda cc: (cc.move_to(X(-12), my - 3), cc.line_to(X(12), my - 3.5), cc.curve_to(X(10), my + 16, X(-10), my + 16, X(-12), my - 3), cc.close_path())]
    blob(c, mo, D, lw=1.2)
    inside(c, mo, T, ell(mx + 1.5 * w, my + {"wide_shock": 11, "angry": 9, "cry": 9, "big_laugh": 12}[mood], 7 * w, 4.5))
    if mood == "big_laugh": inside(c, mo, "#FFFFFF", rect(mx - 30, my - 6, 60, 3.6))
    if mood == "angry": inside(c, mo, "#FFFFFF", rect(mx - 30, my - 6, 60, 4.2)); inside(c, mo, "#FFFFFF", rect(mx - 30, my + 5.5, 60, 6))
    if mood == "wide_shock": inside(c, mo, "#FFFFFF", rect(mx - 30, my - 8, 60, 4.5))

def sweat(c, x, y, s=1.0):
    dr = [circ(x, y, 4.5 * s), poly([(x - 4 * s, y + s), (x + 4 * s, y + s), (x, y - 12 * s)])]
    cel(c, dr, "#CFEBFF", "#9DCBF0", "#7DB0DC", rect(-300, y + s, 600, 50), rect(-300, y + 2.5 * s, 600, 50), lw=1.3, rimit=False)

def vein(c, x, y, s=1.0):
    """عرق الغضب: أربعة أقواس محدّبة نحو المركز."""
    for q in range(4):
        a_c = 45 + 90 * q; cen = polar((x, y), a_c, 6.5 * s)
        pts = [polar(cen, a_c + 180 + d_, 5 * s) for d_ in range(-55, 56, 11)]
        line(c, pts, 4.4); line(c, pts, 2.6, "#E5323F")

def comic_fx(c, G, mood, o):
    x, y = G["drop"]
    if mood == "wide_shock":
        for a in (25, 45, 135, 155): line(c, [polar(o, a, 60), polar(o, a, 75)], 2.4)
        sweat(c, x, y); sweat(c, x - 9, y + 15, .7)
    elif mood == "angry": vein(c, x - 14, y - 24)
    elif mood == "big_laugh":
        for k in (-1, 0, 1): line(c, [polar((x - 4, y + 2), 50 + k * 28, 7), polar((x - 4, y + 2), 50 + k * 28, 17)], 2.0)
        for ex, ey, rx, ry, oo in G["eyes"]: sweat(c, ex + oo * rx * 1.25, ey + 4, .45)
    elif mood == "embarrassed":
        for bx, by in G["blush"]:
            c.new_path(); ell(bx, by + 1, 10, 4.6)(c); c.set_source_rgba(*rgb("#F06A7A"), .5); c.fill()
            for k in range(-2, 3): line(c, [(bx + 4 * k + 2, by - 3), (bx + 4 * k - 1.5, by + 4.5)], 1.1, "#D8404F", .9)
        sweat(c, x, y)

def tsleeve(c, cx, py, ey, shape):
    """كم التيشيرت القصير على العضد (كايتو)."""
    Sh = P["shirt"]; L = ey - py; y1 = py + .44 * L; r = LIMBS[CH]["au"][0] + 2.6
    sl = [circ(cx, py, r), taper(cx, py, y1, r, r - .6)]
    cel(c, sl, *Sh, rect(-9, -9, cx - .1 * r + 9, 900), rect(-9, -9, cx - .6 * r + 9, 900), lw=1.2, rimit=False)
    line(c, [(cx - r + 2.5, y1 - 3), (cx + r - 2.5, y1 - 1.5)], .9, Sh[2]); line(c, [(cx - 3, py + 14), (cx + 1, y1 - 9)], 1.0, Sh[2], .8)
def wrist(c, cx, py, ey, shape):
    SK = P["skin"]
    line(c, [(cx - 2, py + 5), (cx + 3, py + 9)], .9, SK[2], .8); line(c, [(cx + 3, py + 16), (cx + 2.5, py + 40)], .8, SK[2], .5)
    line(c, [(cx - 5, ey - 2), (cx + 5, ey - 1)], .8, SK[2], .6)
def cuff_elbow(c, cx, py, ey, shape):
    cuff(c, cx, py, ey, shape); line(c, [(cx - 5, py + 4), (cx + 1, py + 8)], 1.0, P["sleeve"][2]); line(c, [(cx - 2, py + 11), (cx + 3, py + 13)], .9, P["sleeve"][2])
def kneecap(c, cx, py, ey, shape, kn):
    x0 = cx + (5 if kn else 0); line(c, [(x0 - 5, py + 9), (x0 - 2, py + 13), (x0 + 2, py + 13), (x0 + 5, py + 9)], .9, P["skin"][2], .75)
def kfold(c, cx, py, ey, shape, kn):
    x0 = cx + (5 if kn else 0)
    line(c, [(x0 - 6, py + 6), (x0, py + 10)], 1.0, P["pants"][2], .85); line(c, [(x0 - 4, py + 15), (x0 + 3, py + 17)], 1.0, P["pants"][2], .85)
def shirt_extra(c, XX, side, back, Sh):
    if side: line(c, [(-33, 295), (29, 295)], 1.0, Sh[2]); return
    line(c, XX([(-55, 295), (55, 295)]), 1.0, Sh[2])
    if not back:
        for s_ in (-1, 1): line(c, XX([(s_ * 6, 300), (s_ * 9, 322)]), 2.6); line(c, XX([(s_ * 6, 300), (s_ * 9, 322)]), 1.3, "#F5F2EA")

# props المطبخ (دوال رسم بإحداثيات محلية: نفسها للـprop وللإدراجات المكبّرة)
BOWL3 = ("#BFE3EF", "#93C5D9", "#6BA2BB"); WOOD3 = ("#E0A868", "#C0874A", "#9A6632"); METAL3 = ("#E4E6EC", "#B9BDC8", "#8E93A1")
CREAM3 = ("#F6E7C1", "#E5CD98", "#CDB178"); SPONGE3 = ("#F4C77C", "#DDA65A", "#B9833C"); RED3 = ("#E4513F", "#BF3A2D", "#962A20")
TEAL3 = ("#3FAEA3", "#2E8C83", "#216A63"); GOLD3 = ("#F4CE5C", "#D9AE3A", "#B58C24"); WHITE3 = ("#FFFFFF", "#ECE9E2", "#D9D4CA")
def wire(c, fn, w=3.0, col="#E9ECF2"):
    for w_, cl in ((w, None), (w * .5, col)):
        c.new_path(); fn(c); c.set_source_rgb(*(rgb(cl) if cl else INK)); c.set_line_width(w_ * LWK); c.stroke()
def draw_bowl(c, fill=None):
    body = [lambda cc: (cc.move_to(4, 16), cc.curve_to(6, 50, 30, 62, 60, 62), cc.curve_to(90, 62, 114, 50, 116, 16), cc.close_path())]
    cel(c, body, *BOWL3, rect(-9, -9, 55, 99), rect(-9, -9, 33, 99), lw=1.6)
    cel(c, [ell(60, 16, 56, 11)], *BOWL3, NONE, NONE, lw=1.6, rimit=False)
    blob(c, [ell(60, 17, 50, 8)], BOWL3[2], lw=.8)
    if fill == "batter": cel(c, [ell(60, 19, 45, 6)], *CREAM3, rect(-9, 21, 200, 9), NONE, lw=.8, rimit=False)
    elif fill == "flour": cel(c, [ell(60, 18, 44, 6), ell(60, 13, 22, 8)], *WHITE3, rect(-9, 16, 200, 20), NONE, lw=.8, rimit=False)
    line(c, [(100, 28), (94, 44)], 1.8, "#FFFFFF", .75)
def draw_whisk(c):
    for k in (-16, -7, 7, 16): wire(c, lambda cc, k=k: (cc.move_to(20, 84), cc.curve_to(20 + k * 1.15, 62, 20 + k * 1.15, 12, 20, 6)))
    cel(c, [cap(20, 80, 20, 90, 4.2)], *METAL3, rect(-9, -9, 27, 99), NONE, lw=1.2, rimit=False)
    cel(c, [cap(20, 92, 20, 118, 5)], *WOOD3, rect(-9, -9, 27, 199), rect(-9, -9, 23, 199), lw=1.4)
    cel(c, [circ(20, 114, 1.6)], *METAL3, NONE, NONE, lw=.6, rimit=False)
def draw_flour(c):
    bag = [poly([(6, 16), (48, 16), (51, 80), (3, 80)])]
    cel(c, bag, "#F6EFE2", "#E3D8C4", "#CBBEA6", rect(-9, -9, 18, 99), rect(-9, -9, 10, 99), lw=1.5)
    cel(c, [poly([(7, 4), (47, 4), (48, 17), (6, 17)])], "#E9DFCB", "#D6C9B0", "#D6C9B0", rect(-9, 12, 99, 9), NONE, lw=1.3, rimit=False)
    for x_ in (16, 27, 38): line(c, [(x_, 5), (x_, 16)], .8, "#C2B397", .8)
    line(c, [(27, 68), (27, 34)], 1.4, "#C99A3B")
    for k in range(4):
        for s_ in (-1, 1): cel(c, [ell(27 + s_ * 4.5, 60 - k * 7, 2.6, 4.6, s_ * -30)], *GOLD3, NONE, NONE, lw=.6, rimit=False)
    for x_, y_ in ((14, 7), (22, 6), (34, 7), (41, 8)): cel(c, [circ(x_, y_, 1.8)], *WHITE3, NONE, NONE, lw=.4, rimit=False)
def draw_mixer(c):
    for x_ in (40, 54):
        wire(c, lambda cc, x_=x_: (cc.move_to(x_, 40), cc.line_to(x_, 60))); wire(c, ell(x_, 63, 4.5, 6.5), 2.6)
    wire(c, lambda cc: (cc.move_to(22, 26), cc.curve_to(24, 3, 66, 3, 70, 26)), 10, CORAL[0])
    body = [smooth([(10, 30), (30, 22), (70, 22), (90, 30), (84, 42), (50, 46), (16, 42)])]
    cel(c, body, *CORAL, rect(-9, 35, 199, 20), rect(-9, 41, 199, 20), lw=1.5)
    cel(c, [circ(72, 31, 3.2)], *WHITE3, NONE, NONE, lw=.8, rimit=False)
    for k in range(3): line(c, [(17 + k * 4, 29), (15 + k * 4, 37)], .9, CORAL[2])
def draw_cake_flat(c):
    cel(c, [ell(50, 38, 48, 5.5)], "#FFFFFF", "#E2E4EA", "#C9CCD6", rect(-9, 39, 199, 9), NONE, lw=1.3, rimit=False)
    body = [lambda cc: (cc.move_to(8, 12), cc.curve_to(30, 26, 70, 26, 92, 12), cc.line_to(90, 36), cc.curve_to(70, 39, 30, 39, 10, 36), cc.close_path())]
    cel(c, body, *SPONGE3, rect(-9, -9, 30, 99), rect(-9, -9, 16, 99), lw=1.5)
    fr = [lambda cc: (cc.move_to(8, 12), cc.curve_to(30, 26, 70, 26, 92, 12), cc.line_to(91, 18), cc.curve_to(84, 26, 80, 22, 76, 25), cc.curve_to(70, 30, 62, 27, 56, 28),
                      cc.curve_to(48, 32, 40, 27, 34, 28), cc.curve_to(24, 28, 20, 26, 14, 22), cc.line_to(9, 19), cc.close_path())]
    cel(c, fr, "#F7B3C4", "#E58EA4", "#C96E86", rect(-9, -9, 26, 99), NONE, lw=1.2, rimit=False)
def draw_cake_tray(c):
    cel(c, [poly([(6, 18), (102, 18), (98, 42), (10, 42)])], *METAL3, rect(-9, -9, 34, 99), rect(-9, -9, 18, 99), lw=1.5)
    cel(c, [ell(54, 18, 48, 8)], *METAL3, NONE, NONE, lw=1.4, rimit=False)
    cel(c, [ell(54, 16, 42, 9)], *SPONGE3, rect(-9, 18, 199, 20), rect(-9, -9, 30, 99), lw=1.2)
    for x_ in (32, 54, 76): line(c, [(x_ - 6, 13), (x_ + 4, 15)], .9, SPONGE3[2], .8)
def draw_mitt(c):
    m = [smooth([(16, 84), (10, 50), (12, 22), (24, 6), (40, 8), (46, 28), (46, 50), (54, 38), (58, 46), (50, 66), (46, 84)])]
    cel(c, m, *RED3, rect(-9, -9, 22, 199), rect(-9, -9, 15, 199), lw=1.6)
    c.save(); clipto(c, m)
    for k in range(-3, 6): line(c, [(0, 20 + k * 12), (60, 50 + k * 12)], .8, RED3[2], .6); line(c, [(0, 60 + k * 12), (60, 30 + k * 12)], .8, RED3[2], .6)
    c.restore(); cel(c, [poly([(13, 80), (49, 80), (50, 96), (12, 96)])], "#FBF6EE", "#E6DDD0", "#E6DDD0", rect(-9, -9, 22, 199), NONE, lw=1.4, rimit=False)
def draw_gift(c):
    cel(c, [rect(10, 40, 80, 56)], *TEAL3, rect(-9, -9, 30, 199), rect(-9, -9, 18, 199), lw=1.6)
    for x_, y_ in ((22, 58), (72, 80), (30, 84), (70, 54)): cel(c, [circ(x_, y_, 3)], "#E6F7F4", "#CDEDE8", "#CDEDE8", NONE, NONE, lw=.5, rimit=False)
    cel(c, [rect(6, 30, 88, 14)], *TEAL3, rect(-9, 40, 199, 9), NONE, lw=1.5, rimit=False)
    cel(c, [rect(44, 30, 12, 66)], *GOLD3, rect(-9, -9, 48, 199), NONE, lw=1.1, rimit=False)
    for s_ in (-1, 1): cel(c, [ell(50 + s_ * 13, 21, 13, 8, s_ * 25)], *GOLD3, rect(-9, 24, 199, 9), NONE, lw=1.3, rimit=False)
    for s_ in (-1, 1): cel(c, [strand((50, 28), (50 + s_ * 14, 44), 4, s_ * 2)], *GOLD3, NONE, NONE, lw=1.0, rimit=False)
    cel(c, [circ(50, 24, 5)], *GOLD3, NONE, NONE, lw=1.1, rimit=False)
def draw_candle(c):
    g = cairo.RadialGradient(10, 12, 0, 10, 12, 10); g.add_color_stop_rgba(0, 1, .9, .5, .7); g.add_color_stop_rgba(1, 1, .8, .4, 0); c.set_source(g); c.paint()
    body = [rect(6, 20, 8, 32)]; cel(c, body, "#FFFFFF", "#E6E2EA", "#E6E2EA", rect(-9, -9, 9, 99), NONE, lw=1.2, rimit=False)
    c.save(); clipto(c, body)
    for k in range(5): line(c, [(4, 23 + k * 7), (16, 19 + k * 7)], 2.2, "#F08AA5")
    c.restore(); line(c, [(10, 20), (10, 16)], 1.0)
    cel(c, [circ(10, 12, 3.2), poly([(7, 12), (13, 12), (10, 3)])], "#FFD24A", "#FF9F2E", "#FF9F2E", rect(-9, 12.5, 99, 9), NONE, lw=.8, rimit=False)
PROPS9 = [("bowl", (120, 66), lambda c: draw_bowl(c, "batter"), (60, 40), (60, 62), "وعاء خلط بعجين؛ grip = منتصف البطن (يُحضن بذراع) أو حافة؛ base = القاع"),
          ("whisk", (40, 124), draw_whisk, (20, 106), (20, 118), "خفّاقة؛ grip = المقبض الخشبي (يد fist)؛ الرأس للأعلى، للخفق دوّر ~150°"),
          ("flour_bag", (54, 84), draw_flour, (27, 48), (27, 80), "كيس طحين بلا نص (رمز سنبلة)؛ grip = منتصف الكيس؛ فوهة الصب = (27,4)"),
          ("mixer", (96, 74), draw_mixer, (46, 9), (47, 70), "خلاط يدوي؛ grip = أعلى المقبض (fist)؛ المضربان للأسفل"),
          ("cake_flat", (100, 46), draw_cake_flat, (50, 30), (50, 43), "كعكة هابطة بكريمة سائلة على صحن"),
          ("cake_tray", (108, 50), draw_cake_tray, (8, 30), (54, 44), "كعكة في قالب معدني؛ grip = الحافة اليسرى (مع oven_mitt)"),
          ("oven_mitt", (62, 100), draw_mitt, (31, 90), None, "قفاز فرن يُلبس: ضع grip (منتصف الكُم) على pivot اليد واخفِ اليد"),
          ("gift_box", (100, 100), draw_gift, (50, 64), (50, 96), "علبة هدية بشريط ذهبي"),
          ("candle", (20, 56), draw_candle, (10, 40), (10, 52), "شمعة مخططة بلهب وهالة")]
def new_props(save):
    for nm, size, fn, grip, base, note in PROPS9:
        cv = Canvas(*size); fn(cv.c); save(nm, cv, size, grip, note, base)

def kitchen_bg(W_, H_, seed):
    from PIL import ImageFilter
    import random; rnd = random.Random(seed)
    im = Image.new("RGB", (W_, H_)); dr = ImageDraw.Draw(im)
    for yy in range(H_):
        t = yy / H_; dr.line((0, yy, W_, yy), fill=(int(250 - 40 * t), int(214 - 60 * t), int(160 - 50 * t)))
    dr.rectangle((0, 0, W_, int(H_ * .3)), fill=(196, 128, 86)); dr.rectangle((int(W_ * .64), int(H_ * .1), int(W_ * .92), int(H_ * .56)), fill=(255, 241, 205))
    dr.rectangle((0, int(H_ * .74), W_, H_), fill=(214, 150, 98)); dr.rectangle((int(W_ * .05), int(H_ * .36), int(W_ * .2), int(H_ * .7)), fill=(232, 236, 230))
    for _ in range(16):
        r_ = rnd.randint(W_ // 60, W_ // 20); cx_, cy_ = rnd.randint(0, W_), rnd.randint(0, int(H_ * .7))
        dr.ellipse((cx_ - r_, cy_ - r_, cx_ + r_, cy_ + r_), fill=(255, 228, 175))
    return im.filter(ImageFilter.GaussianBlur(W_ / 64))
def _surf(W_, H_):
    surf = cairo.ImageSurface(cairo.FORMAT_ARGB32, W_, H_); c = cairo.Context(surf)
    c.set_line_join(cairo.LINE_JOIN_ROUND); c.set_line_cap(cairo.LINE_CAP_ROUND); return surf, c
def _comp(surf, path, seed):
    import io
    buf = io.BytesIO(); surf.write_to_png(buf); buf.seek(0)
    bg = kitchen_bg(surf.get_width(), surf.get_height(), seed).convert("RGBA"); bg.alpha_composite(Image.open(buf).convert("RGBA")); bg.convert("RGB").save(path)
def face_closeup(path, ch, mood, Z=8.2, cy=4):
    """كلوز-أب وجه مرسوم بدقته (draw_head بتكبير Z، الخط LWK=0.34) فوق مطبخ دافئ مضبّب."""
    global P, CH, K, LWK, RIMF, GAZE, SPLIT
    P, CH, K, SPLIT, GAZE = PAL[ch], ch, 1.0, False, None
    surf, c = _surf(1920, 1080); LWK = RIMF = .34
    c.save(); c.translate(960, 540); c.scale(Z, Z); c.translate(0, -cy); draw_head(c, "front", mood); c.restore()
    LWK = RIMF = 1.0; _comp(surf, path, 7 if ch == "kaito" else 11)
def arm_hand(c, shape, th):
    """يد + ساعد بإحداثيات اليد (الرسغ 32,12؛ الأصابع نحو +y؛ الساعد نحو -y)."""
    SK = P["skin"]; hand_draw(c, shape, th)
    fa = [circ(32, -104, 13), circ(32, 14, 9), taper(32, -104, 14, 13, 9, m=.2)]
    cel(c, fa, *SK, rect(-99, -300, 99 + 30, 600), rect(-99, -300, 99 + 23, 600), lw=1.4, rimit=False)
    line(c, [(28, 4), (37, 5)], .8, SK[2], .6); line(c, [(35, -60), (36, -20)], .8, SK[2], .5)
def hand_insert(path, kind):
    global P, CH, K, LWK, RIMF
    import random; rnd = random.Random(3)
    P, CH, K = PAL["kaito"], "kaito", 1.0; W_, H_, Z = 1920, 1080, 7.0
    surf, c = _surf(W_, H_); LWK = RIMF = .32
    def at(x, y, ang, ax, ay, fn):
        c.save(); c.translate(x, y); c.rotate(math.radians(ang)); c.scale(Z, Z); c.translate(-ax, -ay); fn(c); c.restore()
    def dot(x, y, r, col, a): c.new_path(); c.arc(x, y, r, 0, 2 * math.pi); c.set_source_rgba(*rgb(col), a); c.fill()
    if kind == "whisk":
        at(960, 700, 0, 60, 16, lambda cc: draw_bowl(cc, "batter"))
        c.save(); c.new_path(); c.move_to(0, 0); c.line_to(W_, 0); c.line_to(W_, 714)
        for a in range(0, 181, 6): c.line_to(960 + 308 * math.cos(math.radians(a)), 714 + 42 * math.sin(math.radians(a)))
        c.line_to(0, 714); c.close_path(); c.clip()
        at(1180, 380, -144.7, 20, 106, draw_whisk); c.restore()
        for i in range(3):
            c.new_path(); c.arc(944, 700, 150 + 34 * i, math.radians(195), math.radians(250)); c.set_source_rgba(*INK, .55); c.set_line_width(6); c.stroke()
        for _ in range(14):
            x_, y_ = 944 + rnd.gauss(0, 120), 690 - abs(rnd.gauss(0, 90)); r_ = rnd.uniform(6, 16)
            dot(x_, y_, r_ + 3, "#5A4632", 1); dot(x_, y_, r_, CREAM3[0], 1)
        at(1180, 380, 143, 32, 26, lambda cc: arm_hand(cc, "fist", -1))
        at(610, 690, -143, 32, 30, lambda cc: arm_hand(cc, "open", 1))
    else:
        at(1040, 720, 0, 60, 16, lambda cc: draw_bowl(cc, "flour"))
        at(560, 400, 126, 27, 48, draw_flour)
        c.new_path(); c.move_to(821, 590); c.curve_to(900, 610, 960, 650, 1010, 712); c.set_source_rgba(1, 1, 1, .9); c.set_line_width(30); c.stroke()
        for _ in range(9): dot(1040 + rnd.gauss(0, 160), 660 + rnd.gauss(0, 50), rnd.uniform(60, 120), "#FFFFFF", .22)
        for _ in range(170): dot(rnd.gauss(1040, 230), rnd.gauss(630, 100), rnd.uniform(3, 12), "#FFFFFF", rnd.uniform(.4, .95))
        at(560, 400, -143, 32, 26, lambda cc: arm_hand(cc, "fist", 1))
        at(1500, 650, 150, 32, 30, lambda cc: arm_hand(cc, "open", -1))
        for _ in range(40): dot(rnd.gauss(1440, 70), rnd.gauss(560, 60), rnd.uniform(3, 9), "#FFFFFF", .85)
    LWK = RIMF = 1.0; _comp(surf, path, 5)
def closeups():
    global SPLIT
    SPLIT = False; d = os.path.join(OUT, "closeups"); os.makedirs(d, exist_ok=True)
    for ch, moods in (("kaito", KF), ("hana", HF)):
        for m_ in moods + ("blink",): face_closeup(f"{d}/{ch}_face_{m_}.png", ch, m_)
    for kind in ("whisk", "flour"): hand_insert(f"{d}/kaito_hands_{kind}.png", kind)
    eyes_closeups()
def layers_ok():
    need = [f"{OUT}/closeups/{c_}_face_{m_}.png" for c_, ms in (("kaito", KF), ("hana", HF)) for m_ in ms + ("blink",)] + [f"{OUT}/closeups/kaito_hands_{k}.png" for k in ("whisk", "flour")]
    need += [f"{OUT}/chars/kaito/{v}/apron.png" for v in CHARS["kaito"]["views"]] + [f"{OUT}/chars/hana/{v}/ponytail.png" for v in CHARS["hana"]["views"]]
    need += [f"{OUT}/chars/kaito/{v}/hair_back.png" for v in KHB] + [f"{OUT}/chars/{c_}/{v}/head_{m_}.png" for c_ in CHARS for v in ("side", "q34", "front") for m_ in BIGM]
    miss = [p for p in need if not os.path.exists(p)]; n = len(json.load(open(f"{OUT}/props/props.json")))
    print("layers/closeups checked:", len(need), "missing:", miss or "none", "| props:", n)
    return not miss and n == 9
def DAY9_README():
    return ["## اليوم 9: ملابس البيت، تشريح، وجوه كوميدية، شعر ثانوي",
        "- كايتو بملابس بيت في الزوايا الأربع: تيشيرت خردلي بكم قصير (الكم مرسوم على `arm_upper`، والساعد جلد بكوع ظاهر) وبنطال قطني رمادي مزرق برباطين. المريلة طبقة مستقلة `apron.png` ابن `torso` (pivot = attach = pivot الجذع، z=6، `\"optional\": true`)؛ لإخفائها: `del parts[\"apron\"]`.",
        "- التشريح: الأطراف `taper(..., m=0.2)` بانتفاخ عضلي في الثلث العلوي؛ نتوء كوع في رأس الساعد (للخلف في side/q34 وللخارج في front/back)؛ رضفة ركبة أسفل مفصل الركبة في side/q34، مع خط رضفة (هانا) أو طيّتي بنطال (كايتو). المقاسات الكلية والـpivots كما في الجدول أعلاه.",
        "- الوجوه الكوميدية لكل زاوية غير back: `head_wide_shock` (عينان بيضاوان مستديرتان بحدقة نقطة، فك نازل وفم كبير بلسان، خطوط صدمة وعرق)، `head_angry` (حاجبان منخفضان من الداخل، فم صارخ بأسنان، عرق غضب بأربعة أقواس)، `head_cry` (جفن مضغوط وتيار دموع وفم باكٍ بلسان)، `head_big_laugh` (عينان مقوستان، فم D كبير بأسنان ولسان، دموع فرح)، `head_embarrassed` (نظرة جانبية، فم متموّج، احمرار بخطوط وعرق). نفس المقاس والـpivot؛ التبديل بتغيير `file` فقط.",
        "- شعر بحركة ثانوية: هانا `ponytail.png` (4 زوايا) وكايتو `hair_back.png` (side/q34/front، 2-3 خصل عند القفا) أبناء `head`، z=7.5، `\"secondary\": true`، pivot = attach = جذر الخصلة. دوّرها متأخرة عن الرأس بإطارين إلى أربعة (follow-through). فحص الأقراص يتجاوز الأجزاء الثانوية والاختيارية.",
        f"- فجوة الأصابع في اليد المفتوحة: {FG} بكسل عند scale 1 (الشرط 2-4، يفحصه --check).", "",
        "## كلوز-أب الوجوه والأيدي (`media/closeups/`، 1920x1080، مرسومة بدقتها لا مكبّرة)",
        "- `kaito_face_<calm|smile|wide_shock|angry|cry|big_laugh|embarrassed>.png` و`hana_face_<calm|smile|big_laugh|wide_shock|embarrassed>.png` ونسخة رمش `kaito_face_blink.png` و`hana_face_blink.png`: `draw_head` بتكبير 8.2 وخط LWK=0.34 فوق مطبخ دافئ مضبّب. الرمش: calm ← blink ← calm (2-3 إطارات).",
        "- إدراجا يد: `kaito_hands_whisk.png` (يد تخفق في الوعاء بخطوط حركة ورذاذ عجين) و`kaito_hands_flour.png` (صب الطحين وسحابة غبار)، من نفس دوال اليد والـprops بتكبير 7.",
        "- `hana_eyes_*` (اليوم 8) ما زالت تُنتج بـ1080 فقط. لا نسخ 4K اليوم (4K مؤجَّل).", ""]

BZ_F = [(-15, 130), (-44, 138), (-62, 148), (-70, 166), (-66, 196), (-56, 228), (-48, 264), (-52, 292), (-57, 314), (-8, 316), (0, 324),
        (8, 316), (57, 314), (52, 292), (48, 264), (56, 228), (66, 196), (70, 166), (62, 148), (44, 138), (15, 130)]
BZ_S = [(-10, 128), (14, 130), (20, 140), (28, 160), (36, 188), (34, 212), (26, 238), (22, 264), (28, 292), (31, 318),
        (-34, 318), (-32, 292), (-26, 264), (-30, 222), (-34, 182), (-30, 152), (-20, 134)]

def torso_hana(path, v):
    cv = Canvas(260, 330); c = cv.c; c.translate(*TOFF)
    B, Kc, Sh, T, SK = P["blazer"], P["skirt"], P["shirt"], P["tie"], P["skin"]; nx = 0 if v == "back" else HVS["hana"][v]["nx"]
    stub = [rect(nx - 12, 104, 24, 42)]
    blob(c, stub, SK[1], lw=1.2); inside(c, stub, SK[2], rect(-200, 100, 400, 24))
    if v == "side":
        X = lambda p: (p[0], p[1]); tw, hw, n, BZ = (26, -28), (52, -62), 8, BZ_S
    else:
        c0, sr = (6, .72) if v == "q34" else (0, 1.0)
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
    elif v == "back":
        inside(c, bz, B[1], poly([(-200, 0), (-24, 0), (-30, 340), (-200, 340)])); inside(c, bz, B[2], poly([(-200, 0), (-56, 0), (-58, 340), (-200, 340)]))
        c.save(); clipto(c, bz)
        line(c, [(0, 142), (0, 300)], 1.3, B[2]); line(c, [(0, 300), (0, 324)], 1.6)
        for s_ in (-1, 1): line(c, [(s_ * 36, 192), (s_ * 30, 292)], 1.1, B[2])
        c.restore(); rim(c, bz)
        col = [poly([(-22, 127), (22, 127), (19, 141), (0, 144), (-19, 141)])]
        cel(c, col, *B, rect(-200, 0, 192, 400), NONE, lw=1.3, rimit=False)
        btns = []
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

KS_F = [(-16, 128), (-46, 136), (-66, 146), (-74, 166), (-70, 198), (-62, 232), (-56, 266), (-56, 300), (56, 300), (56, 266), (62, 232), (70, 198), (74, 166), (66, 146), (46, 136), (16, 128)]
KP_F = [(-56, 288), (56, 288), (58, 330), (56, 358), (0, 362), (-56, 358), (-58, 330)]
KA_F = [(-34, 178), (34, 178), (36, 258), (54, 266), (58, 420), (0, 424), (-58, 420), (-54, 266), (-36, 258)]
KS_S = [(-12, 128), (14, 130), (22, 140), (30, 160), (38, 188), (36, 214), (30, 240), (28, 266), (30, 300), (-34, 300), (-34, 264), (-36, 222), (-38, 182), (-34, 152), (-22, 134)]
KP_S = [(-34, 288), (30, 288), (34, 330), (32, 358), (-34, 358), (-36, 320)]
KA_S = [(10, 178), (28, 180), (36, 200), (34, 230), (30, 262), (36, 300), (42, 360), (44, 420), (0, 422), (-4, 360), (0, 300), (2, 262), (4, 220), (4, 190)]

def torso_kaito(path, v):
    cv = Canvas(260, 330); c = cv.c; c.translate(*TOFF)
    Sh, Ap, Pn, SK = P["shirt"], P["apron"], P["pants"], P["skin"]; back = v == "back"; nx = 0 if back else HVS["kaito"][v]["nx"]
    stub = [rect(nx - 13, 104, 26, 42)]
    blob(c, stub, SK[1], lw=1.2); inside(c, stub, SK[2], rect(-200, 100, 400, 24))
    side = v == "side"
    if side:
        X = lambda p: (p[0], p[1]); SH, PN, AP = KS_S, KP_S, KA_S
    else:
        c0, sr = (6, .72) if v == "q34" else (0, 1.0)
        X = lambda p: (c0 + p[0] * (1 if p[0] < 0 else sr), p[1]); SH, PN, AP = KS_F, KP_F, KA_F
    XX = lambda pts: [X(p) for p in pts]
    if side: sreg, dreg = rect(-200, 0, 190, 500), rect(-200, 0, 176, 500)
    else: sreg, dreg = poly(XX([(-200, 0), (-24, 0), (-30, 440), (-200, 440)])), poly(XX([(-200, 0), (-52, 0), (-56, 440), (-200, 440)]))
    cel(c, [poly(XX(PN))], *Pn, sreg, dreg)
    sh = [poly(XX(SH))]; cel(c, sh, *Sh, sreg, dreg)
    c.save(); clipto(c, sh)
    if side: line(c, [(-10, 131), (4, 139), (14, 131)], 1.5); line(c, [(-24, 200), (-20, 240)], 1.1, Sh[2])
    else:
        line(c, XX([(-16, 129), (0, 133), (16, 129)] if back else [(-16, 129), (-8, 139), (0, 141), (8, 139), (16, 129)]), 1.6)
        line(c, XX([(-42, 200), (-36, 236)]), 1.1, Sh[2]); line(c, XX([(42, 204), (37, 240)]), 1.1, Sh[2])
    c.restore()
    shirt_extra(c, XX, side, back, Sh)
    cv.save(path); return  # اليوم 10: لا مريلة
    cv = Canvas(260, 330); c = cv.c; c.translate(*TOFF); ap_path = os.path.join(os.path.dirname(path), "apron.png")
    if back: apron_back(c, Ap, sreg, dreg); cv.save(ap_path); return
    straps = [cap(14, 182, 2, 132, 3.2)] if side else [cap(*X((s_ * 30, 182)), *X((s_ * 15, 131)), 3.4) for s_ in (-1, 1)]
    cel(c, straps, *Ap, NONE, NONE, lw=1.1, rimit=False)
    apn = [poly(XX(AP))]; cel(c, apn, *Ap, sreg, dreg)
    c.save(); clipto(c, apn)
    if side:
        line(c, [(-10, 262), (40, 262)], 1.3); line(c, [(6, 300), (38, 302)], 1.2); line(c, [(20, 360), (22, 418)], 1.0, Ap[2])
    else:
        line(c, XX([(-60, 262), (60, 262)]), 1.3)
        pk = [poly(XX([(-26, 300), (26, 300), (24, 346), (-24, 346)]))]
        cel(c, pk, Ap[1], Ap[2], Ap[2], NONE, NONE, lw=1.0, rimit=False); line(c, XX([(0, 300), (0, 346)]), 1.1, Ap[2])
        line(c, XX([(-30, 360), (-34, 418)]), 1.0, Ap[2]); line(c, XX([(24, 370), (28, 418)]), 1.0, Ap[2])
    c.restore(); rim(c, apn)
    if side:
        line(c, [(-32, 266), (-44, 292)], 5); line(c, [(-32, 266), (-44, 292)], 3, Ap[1])
        cel(c, [ell(-38, 266, 6, 4), ell(-30, 266, 5, 3.5)], *Ap, NONE, NONE, lw=1.0, rimit=False)
    else:
        for s_ in (-1, 1):
            line(c, [X((s_ * 55, 266)), X((s_ * 60, 292))], 5); line(c, [X((s_ * 55, 266)), X((s_ * 60, 292))], 3, Ap[1])
        ex_, ey_ = X((0, 214))
        cel(c, [ell(ex_, ey_, 11 * (1 if v == "front" else .8), 7)], P["cream"], "#D9BE84", "#D9BE84", rect(-200, 216, 400, 20), NONE, lw=1.1, rimit=False)
        for k in (-4, 0, 4): line(c, [X((k - 2, 218)), X((k + 2, 210))], 1.0, "#B98A3A")
    cv.save(ap_path)

TATT = {"hana": {"front": dict(pivot=(0, 310), neck=(0, 122), sh_l=(-56, 160), sh_r=(56, 160), hip_l=(-22, 336), hip_r=(22, 336)),
                 "q34": dict(pivot=(4, 310), neck=(-2, 122), sh_f=(-50, 160), sh_b=(40, 162), hip_f=(-14, 336), hip_b=(24, 334)),
                 "side": dict(pivot=(-2, 310), neck=(-1, 122), sh_f=(-4, 160), sh_b=(-2, 158), hip_f=(2, 336), hip_b=(-6, 334))},
        "kaito": {"front": dict(pivot=(0, 310), neck=(0, 122), sh_l=(-58, 160), sh_r=(58, 160), hip_l=(-24, 336), hip_r=(24, 336)),
                  "q34": dict(pivot=(4, 310), neck=(-2, 122), sh_f=(-52, 160), sh_b=(42, 162), hip_f=(-16, 336), hip_b=(26, 334)),
                  "side": dict(pivot=(-2, 310), neck=(-1, 122), sh_f=(-4, 160), sh_b=(-2, 158), hip_f=(2, 336), hip_b=(-6, 334))}}
TATT["hana"]["back"] = dict(TATT["hana"]["front"]); TATT["kaito"]["back"] = dict(TATT["kaito"]["front"])
BUL = {"front": dict(au=(1.5, 1.5), al=(1.5, 1.5), lu=(2, 2), ll=(2.5, 2.5)),
       "q34": dict(au=(2, 1.5), al=(1.5, 2), lu=(2, 3), ll=(4, 1.5)),
       "side": dict(au=(2, 1.5), al=(1.5, 2), lu=(2, 4), ll=(5, 1))}
BUL["back"] = BUL["front"]

def build(ch, v):
    global K, P, CH
    CH, P = ch, PAL[ch]; Lm = LIMBS[ch]; T = TATT[ch][v]; bu = BUL[v]
    d = os.path.join(OUT, "chars", ch, v); parts = {}
    sc = lambda q: [round(q[0] * S, 2), round(q[1] * S, 2)]
    tc = lambda q: (q[0] + TOFF[0], q[1] + TOFF[1])
    def add(part, pivot, parent, attach, z, file=None):
        parts[part] = {"file": file or part + ".png", "pivot": sc(pivot), "parent": parent, "attach": sc(attach), "z": z}
    K = 1.0; SECS.clear(); SET_SPLIT(True)
    (torso_hana if ch == "hana" else torso_kaito)(f"{d}/torso.png", v)
    if v == "back": hp = head_part(f"{d}/head.png", v, None)
    else:
        for mood in MOODS: hp = head_part(f"{d}/head_{mood}.png", v, mood)
        shutil.copyfile(f"{d}/head_calm.png", f"{d}/head.png")
    secondary(d, v)
    add("torso", tc(T["pivot"]), None, (0, 0), 5)
    add("head", hp, "torso", tc(T["neck"]), 8)
    for sec in ("ponytail", "hair_back"):
        if sec in SECS: add(sec, SECS[sec], "head", SECS[sec], 7.5); parts[sec]["secondary"] = True
    day10_parts(ch, v, d, add, tc, T, hp, parts)
    Z = {"l": (10, 11, 4, 3), "r": (10, 11, 4, 3), "f": (10, 11, 4, 3), "b": (1, 0, 2, 1)}
    for sd in (("l", "r") if v in ("front", "back") else ("f", "b")):
        th = -1 if sd == "r" else 1
        K = KB_ARM if sd == "b" else 1.0
        ED = 1 if sd == "r" else -1; KN = 0 if v in ("front", "back") else 1
        aU = limb(f"{d}/arm_upper_{sd}.png", Lm["UARM"], *Lm["au"], P["arm"], *bu["au"], extra=tsleeve if ch == "kaito" else sleeve_up)
        aL = limb(f"{d}/arm_lower_{sd}.png", Lm["FARM"], *Lm["al"], P["arm"], *bu["al"], rw=Lm["al"][0] + 6, hx=6, extra=wrist if ch == "kaito" else cuff_elbow,
                  bump=lambda cx, py, ey, r1: ell(cx + ED * r1 * .55, py + r1 * .25, r1 * .5, r1 * .7))
        for shp in HANDS: hpv = hand(f"{d}/hand_{sd}_{shp}.png", shp, th)
        K = KB_LEG.get(v, 1.0) if sd == "b" else 1.0
        lU = limb(f"{d}/leg_upper_{sd}.png", Lm["THIGH"], *Lm["lu"], P["legu"], *bu["lu"], extra=knee if ch == "hana" else crease)
        lL = limb(f"{d}/leg_lower_{sd}.png", Lm["SHIN"], *Lm["ll"], P["legl"], *bu["ll"], rw=Lm["ll"][0] + 3 if v in ("front", "back") else 31,
                  hx=30, extra=(lambda *a: (sock(*a), kneecap(*a, KN))) if ch == "hana" else (lambda *a: (hem(*a), kfold(*a, KN))), under=shoe(v),
                  bump=(lambda cx, py, ey, r1: ell(cx + r1 * .5, py + r1 * .9, r1 * .5, r1 * .75)) if KN else None)
        zu, zl, zlu, zll = Z[sd]
        add(f"arm_upper_{sd}", aU[0], "torso", tc(T["sh_" + sd]), zu)
        add(f"arm_lower_{sd}", aL[0], f"arm_upper_{sd}", aU[1], zl)
        add(f"hand_{sd}", hpv, f"arm_lower_{sd}", aL[1], zl - .5, file=f"hand_{sd}_open.png")
        add(f"leg_upper_{sd}", lU[0], "torso", tc(T["hip_" + sd]), zlu)
        add(f"leg_lower_{sd}", lL[0], f"leg_upper_{sd}", lU[1], zll)
    K = 1.0
    meta = dict(char=ch, view=v, lr="screen" if v in ("front", "back") else None, faces=[] if v == "back" else list(MOODS),
                hands=list(HANDS), hand_file="hand_<side>_<shape>.png", hip_to_feet=HIP_Y + Lm["THIGH"] + Lm["SHIN"] + 26 - PELVIS, floor_y=GY, scale=S)
    json.dump({"root": "torso", "parts": parts, "meta": meta}, open(f"{d}/rig.json", "w"), indent=1)

# ---------- props ----------
CORAL = ("#F2867A", "#D8665C", "#B44C45"); GRAY = ("#9A96A0", "#77737E", "#5E5A66")
def props():
    d = os.path.join(OUT, "props"); meta = {}
    def save(name, cv, size, grip, note, base=None):
        cv.save(f"{d}/{name}.png")
        meta[name] = dict(file=f"{name}.png", size=[math.ceil(size[0] * S), math.ceil(size[1] * S)], grip=[round(grip[0] * S, 1), round(grip[1] * S, 1)], note=note)
        if base: meta[name]["base"] = [round(base[0] * S, 1), round(base[1] * S, 1)]
    # bread_bag
    cv = Canvas(150, 200); c = cv.c
    cel(c, [ell(56, 64, 13, 56, -16)], "#E3A65A", "#C98840", "#A86B2C", rect(0, 0, 50, 300), rect(0, 0, 44, 300), lw=1.8)
    ax, ay = .276, .961
    for t in (-.62, -.36, -.1):
        px, py = 56 + t * 56 * ax, 64 + t * 56 * ay; line(c, [(px - 6, py + 3), (px + 6, py - 3)], 1.3, "#8A5420")
    cel(c, [circ(98, 80, 20)], "#E8B26A", "#CF9245", "#B0732E", rect(0, 0, 90, 300), rect(0, 90, 300, 40), lw=1.8)
    bag = [poly([(28 + i * 9.4, 80 if i % 2 else 85) for i in range(11)] + [(128, 192), (22, 192)])]
    cel(c, bag, "#D8AE74", "#BF9259", "#A27844", rect(0, 0, 52, 300), rect(0, 0, 36, 300), lw=2.0)
    line(c, [(25, 104), (125, 104)], 1.2, "#A27844")
    cel(c, [rect(52, 124, 46, 40)], "#F6EBD2", "#E6D6B4", "#E6D6B4", rect(0, 156, 300, 20), NONE, lw=1.2, rimit=False)
    line(c, [(75, 158), (75, 132)], 1.4, "#B98A3A")
    for k in range(3): cel(c, [ell(71, 151 - k * 7, 2.6, 4.2, -30), ell(79, 151 - k * 7, 2.6, 4.2, 30)], "#D6A64A", "#C08E36", "#C08E36", NONE, NONE, lw=.7, rimit=False)
    save("bread_bag", cv, (150, 200), (75, 100), "grip = منتصف الحافة العليا للكيس؛ يُحمل بيد fist أو يُحضن أمام الصدر (z فوق الجذع)")
    # umbrella_open
    cv = Canvas(380, 340); c = cv.c; cx = 190
    cel(c, [cap(cx, 40, cx, 292, 3.2)], *GRAY, rect(0, 0, cx - 1, 400), NONE, lw=1.4, rimit=False)
    c.new_path(); c.arc(cx - 13, 292, 13, 0, math.pi); c.set_source_rgb(*INK); c.set_line_width(10); c.stroke()
    c.new_path(); c.arc(cx - 13, 292, 13, 0, math.pi); c.set_source_rgb(*rgb("#7B4A2A")); c.set_line_width(6); c.stroke()
    def can(c):
        c.move_to(cx - 170, 132); c.curve_to(cx - 170, 52, cx - 96, 24, cx, 24); c.curve_to(cx + 96, 24, cx + 170, 52, cx + 170, 132)
        for i in range(8):
            x0 = cx + 170 - i * 42.5; x1 = x0 - 42.5; c.curve_to(x0 - 12, 116, x1 + 12, 116, x1, 132)
        c.close_path()
    cel(c, [can], *CORAL, rect(0, 0, cx - 70, 400), rect(0, 0, cx - 140, 400), lw=2.2)
    for i in range(0, 8, 2):
        inside(c, [can], "#FAB9AE", poly([(cx, 24), (cx + 170 - i * 42.5, 140), (cx + 170 - (i + 1) * 42.5, 140)]), .5)
    c.save(); clipto(c, [can])
    for i in range(9):
        x = cx + 170 - i * 42.5; c.new_path(); c.move_to(cx, 26); c.curve_to(*q2c((cx, 26), (cx + (x - cx) * .95, 34), (x, 132)))
        c.set_source_rgb(*rgb(CORAL[2])); c.set_line_width(1.3); c.stroke()
    c.restore()
    for i in range(9): cel(c, [circ(cx + 170 - i * 42.5, 133, 2.4)], *GRAY, NONE, NONE, lw=.8, rimit=False)
    cel(c, [cap(cx, 24, cx, 8, 2.6)], *GRAY, NONE, NONE, lw=1.0, rimit=False)
    save("umbrella_open", cv, (380, 340), (cx, 272), "grip على العصا فوق الخطاف؛ عرض القبة 340 عند scale 1 (تغطي شخصين)")
    # umbrella_closed
    cv = Canvas(80, 290); c = cv.c; cx = 40
    cel(c, [cap(cx, 6, cx, 24, 2.2)], *GRAY, NONE, NONE, lw=1.0, rimit=False)
    cel(c, [cap(cx, 170, cx, 238, 3)], *GRAY, rect(0, 0, cx - 1, 400), NONE, lw=1.3, rimit=False)
    c.new_path(); c.arc(cx - 13, 240, 13, 0, math.pi); c.set_source_rgb(*INK); c.set_line_width(10); c.stroke()
    c.new_path(); c.arc(cx - 13, 240, 13, 0, math.pi); c.set_source_rgb(*rgb("#7B4A2A")); c.set_line_width(6); c.stroke()
    def fold(c):
        c.move_to(cx, 18); c.curve_to(cx + 13, 60, cx + 16, 130, cx + 10, 176); c.line_to(cx - 10, 176); c.curve_to(cx - 16, 130, cx - 13, 60, cx, 18); c.close_path()
    cel(c, [fold], *CORAL, rect(0, 0, cx - 3, 400), rect(0, 0, cx - 9, 400), lw=1.8)
    c.save(); clipto(c, [fold]); line(c, [(cx, 24), (cx + 4, 170)], 1.1, CORAL[2]); line(c, [(cx - 2, 40), (cx - 7, 168)], 1.0, CORAL[2]); c.restore()
    cel(c, [rect(cx - 14, 116, 28, 9)], CORAL[2], "#8E3A34", "#8E3A34", NONE, NONE, lw=1.1, rimit=False)
    cel(c, [circ(cx + 7, 120.5, 2.4)], "#E2BC5E", "#B08A38", "#B08A38", NONE, NONE, lw=.8, rimit=False)
    save("umbrella_closed", cv, (80, 290), (cx, 226), "grip على العصا فوق الخطاف؛ يُحمل متدليًا (الطرف للأسفل = تدوير 180)")
    # coffee_cup
    cv = Canvas(110, 90); c = cv.c
    cel(c, [ell(52, 80, 42, 7)], "#FBF7F0", "#E4DCCD", "#C9BEA9", rect(0, 81, 200, 20), NONE, lw=1.6, rimit=False)
    c.new_path(); c.arc(82, 48, 12, -math.pi / 2, math.pi / 2); c.set_source_rgb(*INK); c.set_line_width(9); c.stroke()
    c.new_path(); c.arc(82, 48, 12, -math.pi / 2, math.pi / 2); c.set_source_rgb(*rgb("#FBF7F0")); c.set_line_width(5); c.stroke()
    def body(c):
        c.move_to(22, 28); c.line_to(80, 28); c.curve_to(80, 62, 70, 78, 51, 78); c.curve_to(32, 78, 22, 62, 22, 28); c.close_path()
    cel(c, [body], "#FBF7F0", "#E4DCCD", "#C9BEA9", rect(0, 0, 40, 200), rect(0, 0, 30, 200), lw=1.8)
    inside(c, [body], "#3E9A5B", rect(0, 44, 200, 8))
    cel(c, [ell(51, 28, 29, 6)], "#6B3E22", "#5A321A", "#5A321A", NONE, NONE, lw=1.4, rimit=False)
    c.new_path(); ell(56, 27, 12, 2.6)(c); c.set_source_rgba(*rgb("#C89A6A"), .8); c.fill()
    save("coffee_cup", cv, (110, 90), (92, 48), "grip = مقبض الفنجان؛ base = منتصف قاع الصحن (للوضع على طاولة)", base=(52, 86))
    # scarf (وشاح أصلي تركوازي بخطين كريميين)
    SC = ("#5DB7AC", "#3F948A", "#2A6E66"); CR = "#FFF3DA"
    cv = Canvas(120, 220); c = cv.c
    tl = [smooth([(50, 16), (62, 14), (58, 70), (54, 130), (50, 192), (32, 196), (36, 132), (42, 70)])]
    tr = [smooth([(60, 14), (72, 18), (78, 76), (84, 140), (90, 178), (72, 184), (66, 124), (62, 66)])]
    for sh in (tr, tl):
        cel(c, sh, *SC, rect(0, 0, 52, 300), rect(0, 0, 44, 300), lw=1.6)
        for yy in (148, 160): inside(c, sh, CR, rect(0, yy, 200, 5))
    for x0, y0 in ((35, 193), (73, 181)):
        for k in range(4): line(c, [(x0 + k * 4.5, y0), (x0 + k * 4.5 - 1, y0 + 9)], 1.6, SC[2])
    cel(c, [ell(60, 18, 13, 9)], *SC, rect(0, 0, 56, 60), rect(0, 22, 200, 20), lw=1.6)
    save("scarf_hold", cv, (120, 220), (60, 18), "وشاح متدلٍّ؛ grip = العقدة العليا (يد fist)")
    cv = Canvas(320, 130); c = cv.c; N = 48; top, bot = [], []
    wave = lambda t: 58 + 16 * math.sin(t * 2.4 * math.pi) * (.35 + .65 * t)
    for i in range(N + 1):
        t = i / N; x = 24 + t * 268; y = wave(t); w = 22 - 8 * t
        top.append((x, y - w / 2)); bot.append((x + 4 * t, y + w / 2))
    rib = [poly(top + bot[::-1])]
    cel(c, rib, *SC, NONE, NONE, lw=1.6)
    for k in range(3):
        x0 = 24 + 268 * (k + .5) / 2.4; inside(c, rib, SC[1], rect(x0, 0, 268 / 4.8, 200)); inside(c, rib, SC[2], rect(x0, 0, 10, 200), .7)
    for xx in (246, 258): inside(c, rib, CR, rect(xx, 0, 5, 200))
    for k in range(4): line(c, [(294, 50 + k * 5.5), (304, 51 + k * 5.5)], 1.5, SC[2])
    cel(c, [ell(24, 58, 9, 13)], *SC, rect(0, 0, 22, 200), NONE, lw=1.6)
    save("scarf_fly", cv, (320, 130), (24, 58), "نفس الوشاح يطير مع الريح نحو +x؛ grip = العقدة (اقلب أفقيًا لريح معاكسة)")
    # lantern (فانوس ورقي مضيء)
    cv = Canvas(130, 180); c = cv.c
    gl = cairo.RadialGradient(65, 98, 10, 65, 98, 64); gl.add_color_stop_rgba(0, 1, .85, .5, .55); gl.add_color_stop_rgba(1, 1, .7, .3, 0)
    c.new_path(); c.arc(65, 98, 64, 0, 2 * math.pi); c.set_source(gl); c.fill()
    c.new_path(); c.move_to(65, 40); c.line_to(65, 12); c.set_source_rgb(*INK); c.set_line_width(1.6); c.stroke()
    c.new_path(); c.arc(65, 9, 5, 0, 2 * math.pi); c.set_line_width(2.2); c.stroke()
    body = [ell(65, 98, 44, 54)]
    cel(c, body, "#FFE7A6", "#F7BE5E", "#E0913C", ell(22, 98, 30, 70), ell(14, 98, 20, 70), lw=1.6, rimit=False)
    inside(c, body, "#FFF8DC", ell(72, 92, 20, 30), .85)
    c.save(); clipto(c, body)
    for yk in range(56, 146, 11):
        wk = 44 * math.sqrt(max(0, 1 - ((yk - 98) / 54) ** 2))
        c.new_path(); c.move_to(65 - wk, yk); c.curve_to(65 - wk * .5, yk + 4, 65 + wk * .5, yk + 4, 65 + wk, yk)
        c.set_source_rgba(*rgb("#C9853A"), .75); c.set_line_width(1.0); c.stroke()
    c.restore()
    for y_, w_ in ((38, 40), (148, 36)): cel(c, [rect(65 - w_ / 2, y_, w_, 9)], "#5A4450", "#45343E", "#34262F", NONE, NONE, lw=1.4, rimit=False)
    line(c, [(65, 157), (65, 174)], 3.2, "#C9443F")
    save("lantern", cv, (130, 180), (65, 9), "فانوس ورقي مضيء (هالة شفافة حوله)؛ grip = حلقة الخيط؛ base = منتصف القاعدة", base=(65, 157))
    # seashell (صدفة مروحية)
    cv = Canvas(110, 100); c = cv.c; o_ = (55, 86); SH3 = ("#FBE3D3", "#EDBBA3", "#CF907A")
    cel(c, [poly([(40, 78), (70, 78), (78, 94), (32, 94)])], *SH3, rect(0, 0, 48, 200), rect(0, 89, 200, 20), lw=1.4, rimit=False)
    fan = [poly([o_] + [polar(o_, a, 46 + 2.6 * math.cos(math.radians((a - 18) * 20))) for a in range(18, 163, 2)])]
    cel(c, fan, *SH3, poly([(0, 0), (34, 0), (55, 86), (0, 100)]), rect(0, 74, 200, 30), lw=1.6)
    c.save(); clipto(c, fan)
    for a in range(27, 163, 18): line(c, [o_, polar(o_, a, 50)], 1.0, SH3[2], .8)
    c.restore(); inside(c, fan, "#FFF6EE", poly([o_, polar(o_, 66, 44), polar(o_, 96, 44)]), .6)
    save("seashell", cv, (110, 100), (55, 84), "صدفة شاطئ؛ grip = عند المفصل (قرصة بين إصبعين أو كف مفتوحة)", base=(55, 94))
    for nm in list(meta): os.remove(f"{d}/{nm}.png")
    meta.clear(); new_props(save)
    json.dump(meta, open(f"{d}/props.json", "w"), indent=1, ensure_ascii=False)

def eyes_closeups():
    """hana_eyes_<EYES> بمقاس 1920x1080 و3840x2160 (_4k) من draw_head نفسها فوق غروب دافئ."""
    global P, CH, K, LWK, RIMF, GAZE
    P, CH, K = PAL["hana"], "hana", 1.0
    d = os.path.join(OUT, "closeups"); os.makedirs(d, exist_ok=True); Z, CY = 24, 16
    for W_, suf in ((1920, ""),):
        H_ = W_ * 9 // 16; f = W_ / 1920
        for nm in EYES:
            mood = "calm" if nm.startswith("look") else nm; GAZE = {"look_l": -.34, "look_r": .34}.get(nm)
            surf = cairo.ImageSurface(cairo.FORMAT_ARGB32, W_, H_); c = cairo.Context(surf)
            c.set_line_join(cairo.LINE_JOIN_ROUND); c.set_line_cap(cairo.LINE_CAP_ROUND)
            g = cairo.LinearGradient(0, 0, 0, H_)
            for o_, col in ((0, "#FFB56B"), (.55, "#F48A5C"), (1, "#C9566A")): g.add_color_stop_rgb(o_, *rgb(col))
            c.set_source(g); c.paint()
            sun = cairo.RadialGradient(W_ * .86, H_ * .18, 0, W_ * .86, H_ * .18, W_ * .35)
            sun.add_color_stop_rgba(0, 1, .95, .8, .9); sun.add_color_stop_rgba(1, 1, .8, .5, 0); c.set_source(sun); c.paint()
            LWK = RIMF = .16
            c.save(); c.translate(W_ / 2, H_ / 2); c.scale(Z * f, Z * f); c.translate(0, -CY); draw_head(c, "front", mood); c.restore()
            warm = cairo.LinearGradient(W_, 0, 0, H_); warm.add_color_stop_rgba(0, 1, .6, .3, .16); warm.add_color_stop_rgba(1, .6, .2, .4, .08)
            c.set_source(warm); c.paint(); surf.write_to_png(f"{d}/hana_eyes_{nm}{suf}.png")
    LWK, RIMF, GAZE = 1.0, 1.0, None

FG = {}
def finger_gap(sc=.5):
    """أوسع فجوة شفافة (بكسل) بين الأصابع الأربعة لليد المفتوحة عند scale 0.5."""
    global S, P, CH, K
    S0 = S; S = sc; res = {}
    for ch in ("hana", "kaito"):
        P, CH, K = PAL[ch], ch, 1.0; fp = os.path.join(OUT, f".gap_{ch}.png"); hand(fp, "open", -1)
        im = Image.open(fp).convert("RGBA"); best = 0
        for y in range(im.height):
            gaps, inr, last, runs = [], False, None, 0
            for x in range(im.width):
                a = im.getpixel((x, y))[3] > 128
                if a and not inr:
                    runs += 1
                    if last is not None: gaps.append(x - last)
                if not a and inr: last = x
                inr = a
            if runs == 4: best = max(best, min(gaps))
        res[ch] = best; os.remove(fp)
    S = S0; P, CH = PAL["hana"], "hana"
    return res

# ---------- التركيب والفحص ----------
def mm(A_, B_): return [[sum(A_[i][k] * B_[k][j] for k in range(3)) for j in range(3)] for i in range(3)]
def Tm(x, y): return [[1, 0, x], [0, 1, y], [0, 0, 1]]
def Rm(dg):
    a = math.radians(dg); co, si = math.cos(a), math.sin(a); return [[co, si, 0], [-si, co, 0], [0, 0, 1]]
def Fm(f): return [[f, 0, 0], [0, 1, 0], [0, 0, 1]]
def inv(M):
    a, b, c, d, e, f = M[0][0], M[0][1], M[0][2], M[1][0], M[1][1], M[1][2]; det = a * e - b * d
    return (e / det, -b / det, (b * f - c * e) / det, -d / det, a / det, (c * d - a * f) / det)

def render(canvas, ch, v, x, y, flip=False, pose=None, hands=None, show=()):
    """hands: {"hand_r": "point"} يبدّل ملف اليد فقط."""
    pose, hands = pose or {}, hands or {}; d = os.path.join(OUT, "chars", ch, v)
    parts = json.load(open(f"{d}/rig.json"))["parts"]; Wd = {}
    def wm(n):
        if n not in Wd:
            p = parts[n]; px, py = p["pivot"]
            base = mm(Tm(x, y), Fm(-1 if flip else 1)) if p["parent"] is None else mm(wm(p["parent"]), Tm(*p["attach"]))
            Wd[n] = mm(base, mm(Rm(pose.get(n, 0)), Tm(-px, -py)))
        return Wd[n]
    hid = {h for n in parts if n in show for h in parts[n].get("hides", [])}
    for n in sorted(parts, key=lambda n: parts[n]["z"]):
        if (parts[n].get("default") == "hidden" and n not in show) or n in hid: continue
        fn = f"{n}_{hands[n]}.png" if n in hands else parts[n]["file"]
        im = Image.open(f"{d}/{fn}").convert("RGBA")
        canvas.alpha_composite(im.transform(canvas.size, Image.Transform.AFFINE, inv(wm(n)), resample=Image.Resampling.BICUBIC))

def joint_check():
    bad = []
    for ch, cfg in CHARS.items():
        for v in cfg["views"]:
            d = os.path.join(OUT, "chars", ch, v); parts = json.load(open(f"{d}/rig.json"))["parts"]
            img = {n: Image.open(f"{d}/{p['file']}").convert("RGBA") for n, p in parts.items()}
            def disc(im, jx, jy, tag):
                for a in range(0, 360, 45):
                    q = (int(jx + 8 * S * math.cos(math.radians(a))), int(jy + 8 * S * math.sin(math.radians(a))))
                    if not (0 <= q[0] < im.width and 0 <= q[1] < im.height) or im.getpixel(q)[3] < 250: bad.append(f"{ch}/{v}:{tag}@{q}")
            for n, p in parts.items():
                if p.get("optional") or p.get("secondary") or p.get("overlay"): continue
                disc(img[n], *p["pivot"], n)
                if p["parent"]: disc(img[p["parent"]], *p["attach"], f"{n}->{p['parent']}")
            for n in [n for n in parts if n.startswith("hand_")]:
                for shp in HANDS:
                    im = Image.open(f"{d}/{n}_{shp}.png").convert("RGBA")
                    if im.size != img[n].size: bad.append(f"{ch}/{v}:{n}_{shp} size")
                    disc(im, *parts[n]["pivot"], f"{n}_{shp}")
            if v != "back":
                for mood in MOODS:
                    im = Image.open(f"{d}/head_{mood}.png").convert("RGBA")
                    if im.size != img["head"].size: bad.append(f"{ch}/{v}:head_{mood} size")
                    disc(im, *parts["head"]["pivot"], f"head_{mood}")
    return bad

def row_w(im, y):
    xs = [x for x in range(im.width) if im.getpixel((x, y))[3] > 128]
    return round((xs[-1] - xs[0] + 1) / S, 1) if xs else 0.0

def measure(ch, v):
    d = os.path.join(OUT, "chars", ch, v); rig = json.load(open(f"{d}/rig.json"))["parts"]; Lm = LIMBS[ch]
    tmp = Image.new("RGBA", (round(1400 * S), round(1300 * S))); HIP = 700 * S
    render(tmp, ch, v, 700 * S, HIP); b = tmp.getbbox()
    height = (b[3] - b[1]) / S
    s = dict(height=round(height), pelvis_to_soles=round((b[3] - HIP) / S), top_above_pelvis=round((HIP - b[1]) / S))
    s["hipjoint_to_soles"] = s["pelvis_to_soles"] - (HIP_Y - PELVIS)
    good = True
    if v != "back":
        G = HVS[ch][v]; chin_l = max(y for _, y in G["jaw"])
        head_h = chin_l - (G["hc"][1] - G["top_r"] - 2)
        s.update(head_h=round(head_h, 1), heads=round(height / head_h, 2), neck_ratio=round((COLLAR - (NECK_ATT - (HPY - chin_l))) / head_h, 2))
        ti = Image.open(f"{d}/torso.png"); cy = lambda yb: round((yb + TOFF[1]) * S)
        s.update(shoulder_w=row_w(ti, cy(166)), waist_w=row_w(ti, cy(264)), hip_w=row_w(ti, cy(340)))
        tap = {}
        for part, Ln in (("arm_upper", Lm["UARM"]), ("arm_lower", Lm["FARM"]), ("leg_upper", Lm["THIGH"]), ("leg_lower", Lm["SHIN"])):
            nm = part + ("_l" if v == "front" else "_f"); im = Image.open(f"{d}/{nm}.png"); py = rig[nm]["pivot"][1]
            tap[part] = round(row_w(im, round(py + .2 * Ln * S)) / max(row_w(im, round(py + .8 * Ln * S)), 1e-6), 2)
        s["taper"] = tap
        lo, hi = HEADS[ch]
        good = lo <= s["heads"] <= hi and s["neck_ratio"] <= .35 and min(tap.values()) >= 1.1
    s["ok"] = good
    return s

STAND = {"side": {"arm_upper_f": 3, "arm_lower_f": 10, "arm_upper_b": -4, "arm_lower_b": 8},
         "q34": {"arm_upper_f": -4, "arm_lower_f": 8, "arm_upper_b": 4, "arm_lower_b": 6, "leg_upper_f": -2, "leg_upper_b": 2},
         "front": {"arm_upper_l": -5, "arm_lower_l": 5, "arm_upper_r": 5, "arm_lower_r": -5, "leg_upper_l": -1.5, "leg_upper_r": 1.5}}
STAND["back"] = dict(STAND["front"])
POINT = {"q34": dict(STAND["q34"], arm_upper_f=95, arm_lower_f=10, head=3),
         "front": dict(STAND["front"], arm_upper_r=100, arm_lower_r=8, head=-4)}

def font(sz):
    try: return ImageFont.truetype(FONT, sz)
    except OSError: return ImageFont.load_default()

def check():
    st, ok = {}, True
    for ch, cfg in CHARS.items():
        for v in cfg["views"]:
            s = measure(ch, v); st[f"{ch}/{v}"] = s; ok = ok and s["ok"]; print(ch, v, s)
    global FG
    FG = finger_gap(1.0); FG5 = finger_gap(.5); print("finger gap px @1.0 (need 2-4):", FG, "@0.5:", FG5); ok = ok and all(2 <= g <= 4 for g in FG.values()) and min(FG5.values()) >= 1
    ok = ok and layers_ok()
    W, H = 2400, 3720
    board = Image.new("RGBA", (W, H), (230, 231, 235, 255))
    sc = Image.new("RGBA", (round(W * S), round(1660 * S)), (230, 231, 235, 255)); ds = ImageDraw.Draw(sc)
    fl, fs_ = font(round(24 * S)), font(17)
    rows = [("hana", 790, [("side", 170, 0, {"hand_f": "fist", "hand_b": "fist"}), ("q34", 470, 0, {}), ("front", 780, 0, {}), ("back", 1080, 0, {}),
                           ("q34", 1430, 1, {"hand_f": "point", "hand_b": "fist"}), ("front", 1870, 1, {"hand_r": "point", "hand_l": "fist"})]),
            ("kaito", 1610, [("side", 170, 0, {"hand_f": "fist", "hand_b": "fist"}), ("q34", 470, 0, {}), ("front", 780, 0, {}), ("back", 1080, 0, {}),
                             ("q34", 1430, 1, {"hand_f": "point", "hand_b": "fist"}), ("front", 1870, 1, {"hand_r": "point", "hand_l": "fist"})])]
    for ch, floor, items in rows:
        ds.line((20 * S, floor * S, (W - 20) * S, floor * S), fill=(150, 150, 165, 255), width=max(1, round(2 * S)))
        for v, x, pt, hands in items:
            p2s = st[f"{ch}/{v}"]["pelvis_to_soles"]
            render(sc, ch, v, x * S, (floor - p2s) * S, pose=(POINT[v] if pt else STAND[v]), hands=hands)
            ds.text(((x - 70) * S, (floor + 8) * S), f"{ch} {v}{' point' if pt else ''}", font=fl, fill=(40, 40, 60, 255))
        fsd = st[f"{ch}/front"]; top = floor - fsd["height"]; hh = fsd["head_h"]
        ds.line((40 * S, top * S, 40 * S, floor * S), fill=(30, 30, 70, 255), width=max(1, round(2 * S)))
        k = 0
        while k * hh <= fsd["height"] + 1:
            y = top + k * hh; ds.line((30 * S, y * S, 52 * S, y * S), fill=(220, 40, 40, 255), width=max(1, round(3 * S)))
            ds.text((56 * S, (y - 12) * S), str(k), font=fl, fill=(30, 30, 70, 255)); k += 1
        ds.text((56 * S, (floor - 40) * S), f"{fsd['heads']}", font=fl, fill=(220, 40, 40, 255))
    board.alpha_composite(sc.resize((W, 1660), Image.Resampling.LANCZOS) if S != 1 else sc, (0, 0))
    dr = ImageDraw.Draw(board)
    y0 = 1680; tiles = []
    for ch, cfg in CHARS.items():
        for v in cfg["views"]:
            if v == "back": tiles.append((f"{OUT}/chars/{ch}/back/head.png", f"{ch} back"))
            else: tiles += [(f"{OUT}/chars/{ch}/{v}/head_{m}.png", f"{ch} {v} {m}") for m in ("calm",) + MOODS[5:]]
    for i, (fp, lab) in enumerate(tiles):
        tx, ty = (i % 12) * 200, y0 + (i // 12) * 200
        dr.rectangle((tx + 4, ty + 4, tx + 196, ty + 196), fill=(212, 215, 222, 255))
        im = Image.open(fp).convert("RGBA"); im = im.crop(im.getbbox()); im.thumbnail((180, 160))
        board.alpha_composite(im, (tx + (200 - im.width) // 2, ty + 32 + (160 - im.height) // 2))
        dr.text((tx + 10, ty + 6), lab, font=fs_, fill=(40, 40, 60, 255))
    y1, hx = 2490, 0
    for ch in ("hana", "kaito"):
        for shp in HANDS:
            dr.rectangle((hx + 4, y1 + 4, hx + 196, y1 + 296), fill=(212, 215, 222, 255))
            im = Image.open(f"{OUT}/chars/{ch}/front/hand_r_{shp}.png").convert("RGBA"); k3 = 3 / S
            im = im.resize((round(im.width * k3), round(im.height * k3)), Image.Resampling.LANCZOS)
            board.alpha_composite(im, (hx + (200 - im.width) // 2, y1 + 50))
            dr.text((hx + 10, y1 + 8), f"{ch} hand {shp} (x3)", font=fs_, fill=(40, 40, 60, 255)); hx += 200
    pj = json.load(open(f"{OUT}/props/props.json")); y1 = 2800
    for j, (nm, meta) in enumerate(pj.items()):
        px = j * 266
        dr.rectangle((px + 4, y1 + 4, px + 262, y1 + 296), fill=(212, 215, 222, 255))
        im = Image.open(f"{OUT}/props/{meta['file']}").convert("RGBA"); w0 = im.width
        k2 = 220 / max(im.width, im.height); im = im.resize((max(1, round(im.width * k2)), max(1, round(im.height * k2))), Image.Resampling.LANCZOS); r = im.width / w0
        ox, oy = px + (266 - im.width) // 2, y1 + 50 + (230 - im.height) // 2
        board.alpha_composite(im, (ox, oy))
        gx, gy = ox + meta["grip"][0] * r, oy + meta["grip"][1] * r
        dr.ellipse((gx - 6, gy - 6, gx + 6, gy + 6), outline=(0, 150, 210, 255), width=3)
        dr.text((px + 10, y1 + 8), f"{nm} (o = grip)", font=fs_, fill=(40, 40, 60, 255))
    cl = [f for f in sorted(os.listdir(f"{OUT}/closeups")) if f.startswith(("kaito_face", "hana_face", "kaito_hands", "hana_hands", "pip_face"))]
    for i, nm in enumerate(cl):
        x_, y_ = (i % 8) * 300 + 6, 3130 + (i // 8) * 190
        im = Image.open(f"{OUT}/closeups/{nm}").convert("RGBA").resize((288, 162), Image.Resampling.LANCZOS)
        board.alpha_composite(im, (x_, y_)); dr.text((x_, y_ - 20), nm[:-4], font=fs_, fill=(40, 40, 60, 255))
    board.convert("RGB").save(f"{OUT}/chars_check.png"); print("check ->", f"{OUT}/chars_check.png")
    return st, ok

def readme(st):
    pj = json.load(open(f"{OUT}/props/props.json"))
    L = ["# الشخصيات - اليوم 9 (هانا + كايتو، أربع زوايا لكليهما)", "",
         "كلها مرسومة محليًا بـ `media/make_chars.py` (cairocffi، صرف 0). إعادة التوليد بأي مقياس: `python3 make_chars.py --scale 1.0 --check`.", "",
         "## اصطلاح الزوايا",
         "- المجلدات: `hana/<side|q34|front|back>/` و`kaito/<side|q34|front|back>/`، وفي كل منها `rig.json` بنفس صيغة اليوم 6 (`file/pivot/parent/attach/z` + `meta`).",
         "- `side` و`q34`: الوجه نحو **يمين الشاشة**؛ للنظر يسارًا اقلب الجذر أفقيًا (flip). الأطراف `_f` القريبة (فوق الجذع) و`_b` البعيدة (خلفه، ألوانها ×0.85 للذراع و×0.92 للساق في q34).",
         "- `front` و`back`: الأطراف `_l`/`_r` = يسار/يمين **الشاشة** لا يسار الشخصية. `back` لكليهما وبلا وجوه: `head.png` (هانا: خصلات عند النقرة + ذيل حصان؛ كايتو: 6 خصل ناعمة عند النقرة + العصابة وعقدتها، وفي جذعه حمالتا المريلة متقاطعتين وعقدة الخصر).",
         "- زوايا الـpose بالدرجات حول pivot كل جزء، الموجب = عكس عقارب الساعة على الشاشة (الطرف المتدلي يتحرك نحو اليمين). الأكبر `z` فوق، وقد تكون كسرية (اليد = z الساعد − 0.5).",
         "- الوجوه: `head_<calm|talk|smile|shock|laugh|wide_shock|angry|cry|big_laugh|embarrassed>.png` بنفس المقاس والـpivot، و`head.png` = calm. الحواجب مرسومة داخل كل وجه (talk مرفوعة قليلًا، shock عالية وسميكة، laugh مرفوعة من الداخل مع عينين مغمضتين).", "",
         "## تبديل اليد (الخيار المعتمد: أجزاء يد مستقلة)",
         "- `hand_<side>` ابن `arm_lower_<side>`؛ `attach` = نهاية الساعد عند الرسغ، `pivot` = مركز الرسغ في صورة اليد. اليد تحت الساعد في z فيغطي الكمُّ الرسغ.",
         "- الملفات `hand_<side>_<open|fist|point>.png` بنفس المقاس والـpivot، والافتراضي في `rig.json` هو `_open`. التبديل = تغيير `file` فقط:",
         "```python", "parts['hand_r']['file'] = 'hand_r_point.png'   # أو hand_r_fist.png / hand_r_open.png", "```",
         "- إصبع `point` يمتد على محور الساعد: وجّه `arm_upper` نحو الهدف (مثال اللوحة: front `arm_upper_r=100, arm_lower_r=8`، q34 `arm_upper_f=95, arm_lower_f=10`).", "",
         "## المقاسات المرجعية بمقياس 1 (بكسل)",
         "وحدات الجسم: قمة الشعر ≈ 0، الذقن 105، الكتف 160، pivot الجذع (الحوض) 310، مفصل الورك 336.", "",
         "| الشخصية/الزاوية | الطول | الرأس | الطول بالرؤوس | الحوض (pivot الجذع) ← باطن القدم | مفصل الورك ← باطن القدم | من الحوض إلى القمة |", "|---|---|---|---|---|---|---|"]
    for k, s in st.items():
        L.append(f"| {k} | {s['height']} | {s.get('head_h', '-')} | {s.get('heads', '-')} | {s['pelvis_to_soles']} | {s['hipjoint_to_soles']} | {s['top_above_pelvis']} |")
    L += ["", "- الوقوف على لوحة: `scale = char_h / الطول`، ثم ضع pivot الجذع عند `y = floor_y - (الحوض←القدم) × scale`.",
          "- كايتو أطول من هانا بنحو 3-4٪ (عضد 124/ساعد 106/فخذ 190/ساق 162 مقابل 116/100/175/149، وكتفان أعرض).", "",
          "## props (`media/props/`)", "| الملف | المقاس | grip | ملاحظة |", "|---|---|---|---|"]
    for nm, m in pj.items(): L.append(f"| {m['file']} | {m['size'][0]}x{m['size'][1]} | {m['grip']} | {m['note']} |")
    L += ["", "لصق prop في يد: ضع نقطة `grip` على pivot اليد (`hand_<side>`) وطبّق نفس مصفوفة اليد، ويُفضّل `hand_<side>_fist.png` للإمساك.", ""]
    L += ["## اليد المفتوحة", f"- الأصابع الأربعة مستدقة ومفرودة بمروحة؛ أوسع فجوة شفافة مقيسة آليًا عند scale 0.5: {FG} بكسل (الشرط ≥ 2، يفحصه --check).", "",
          "## شعر كايتو", "- 6 خصل عدسية ناعمة في front/q34 و5 في side تنزل من التاج تحت العصابة إلى فوق العينين، و6 خصل عند النقرة في back؛ لمعة شعر (حلقة hair_hi) وظل cel بخطوتين.", "",
          "## كلوز-أب العيون (`media/closeups/`)",
          "- `hana_eyes_<calm|smile|laugh|shock|blink|look_l|look_r>.png` بمقاس 1920x1080، ونسخ `_4k` (3840x2160) بنفس الأسماء. مرسومة من `draw_head` نفسها (تكبير 24، مركز y=16 بوحدات الرأس) فوق غروب دافئ، وتُنتج في تشغيل scale 1.",
          "- look_l/look_r = الحدقتان نحو يسار/يمين **الشاشة**؛ blink = جفنان مغمضان؛ laugh = عينان مقوّستان. للرمش في الموشن: calm ← blink ← calm (2-3 إطارات).", "",
          "## مجموعة 4K (`media/chars_4k/`)",
          "- نفس البنية (`hana/…`، `kaito/…`، `props/`) بمقياس 2: كل pivot/attach/grip وأبعاد الصور ×2 (`meta.scale = 2`). إعادة التوليد: `python3 make_chars.py --scale 2 --out <tmp>` ثم نقل `chars/*` و`props/` إلى `chars_4k/`.", ""]
    L = [l for l in L if "4K" not in l and "_4k" not in l]; L += DAY9_README()
    open(f"{OUT}/chars/README.md", "w").write("\n".join(L))

# ======================= اليوم 10 =======================
# بدلات المحطة (جمبسوت) + badge/helmet/pack حسب الزاوية + وجه worried + الروبوت "بيب" (chars/pip) + props المحطة
# + كلوز-أب بخلفية محطة باردة + إدراجا يد (اليد >= ثلث الإطار) + delivery/thumbnail.png. كل الأحجام بوحدات scale 1.
from PIL import ImageChops, ImageFilter, features
import random, io
def dk(h, f):
    h = h.lstrip("#"); return "#" + "".join(f"{max(0, min(255, round(int(h[i:i + 2], 16) * f))):02X}" for i in (0, 2, 4))
def tri(h): return (h, dk(h, .72), dk(h, .52))   # الظل = نفس اللون أغمق ~30٪
SUIT = {"hana": dict(suit=tri("#36A3B0"), acc=tri("#DCE3EA"), boot=tri("#4A505E")),
        "kaito": dict(suit=tri("#E8873A"), acc=tri("#596173"), boot=tri("#4A505E"))}
_h, _k = SUIT["hana"], SUIT["kaito"]
PAL["hana"].update(blazer=_h["suit"], arm=_h["suit"], sleeve=_h["suit"], skirt=_h["suit"], shirt=_h["acc"], cuff=_h["acc"], tie=_h["acc"][1:],
                   legu=_h["suit"], legl=_h["suit"], sock=_h["boot"], shoe=_h["boot"])
PAL["kaito"].update(shirt=_k["suit"], pants=_k["suit"], legu=_k["suit"], legl=_k["suit"], arm=_k["suit"], sleeve=_k["acc"], cuff=_k["acc"], shoe=_k["boot"])
EYE_M["worried"] = dict(to=.9, ti=1.0, ii=.12, bot=.9, ir=.95, pu=.8)
BROW["worried"] = (2, -6, -13)
_mouth9 = mouth
def mouth(c, v, mood, mx, my):
    if mood != "worried": return _mouth9(c, v, mood, mx, my)
    w = 6 if v == "side" else 8
    line(c, [(mx - w, my + 1.5), (mx - w * .5, my - .8), (mx, my + 1), (mx + w * .5, my - .8), (mx + w, my + 1.5)], 1.5)
KF = HF = ("calm", "smile", "wide_shock", "worried", "big_laugh")
DARK3 = tri("#2E3846"); ORNG3 = tri("#E8873A"); YEL3 = tri("#FFD34D"); GLOWC = "#7CFFC4"; CYAN = "#7DF2FF"
D10, HANDH, PIPM = {}, {}, {}

def rrect(x, y, w, h, r):
    def f(c):
        c.new_sub_path(); c.arc(x + w - r, y + r, r, -math.pi / 2, 0); c.arc(x + w - r, y + h - r, r, 0, math.pi / 2)
        c.arc(x + r, y + h - r, r, math.pi / 2, math.pi); c.arc(x + r, y + r, r, math.pi, 1.5 * math.pi); c.close_path()
    return f
def halo(c, x, y, r, col, a=.14, n=4):
    for i in range(n): c.new_path(); c.arc(x, y, r * (1 - i / (n + 1)), 0, 2 * math.pi); c.set_source_rgba(*rgb(col), a); c.fill()
def gline(c, pts, w, col, a=1.0):
    for ww, aa in ((w * 3.2, .22 * a), (w, a)):
        c.new_path(); c.move_to(*pts[0])
        for p in pts[1:]: c.line_to(*p)
        c.set_source_rgba(*rgb(col), aa); c.set_line_width(ww); c.stroke()
def gfill(c, path, col, a=1.0):
    c.new_path(); path(c); c.set_source_rgba(*rgb(col), .25 * a); c.set_line_width(5); c.stroke_preserve(); c.set_source_rgba(*rgb(col), a); c.fill()
def star_pts(cx, cy, R, r, n=5):
    return [(cx + (R if i % 2 == 0 else r) * math.sin(i * math.pi / n), cy - (R if i % 2 == 0 else r) * math.cos(i * math.pi / n)) for i in range(2 * n)]
def heart(cx, cy, s):
    return poly([(cx + s * math.sin(t) ** 3, cy - s * (13 * math.cos(t) - 5 * math.cos(2 * t) - 2 * math.cos(3 * t) - math.cos(4 * t)) / 16) for t in [i * math.pi / 18 for i in range(36)]])
def circpts(x, y, rx, ry=None): return [(x + rx * math.cos(math.radians(a)), y + (ry or rx) * math.sin(math.radians(a))) for a in range(0, 361, 15)]

# ---------- خلفية الكلوز-أب: محطة باردة مضبّبة (الاسم القديم لأن _comp يستدعيه) ----------
def kitchen_bg(W_, H_, seed):
    rnd = random.Random(seed); im = Image.new("RGB", (W_, H_)); dr = ImageDraw.Draw(im); u = W_ / 1920
    for yy in range(H_):
        t = yy / H_; dr.line((0, yy, W_, yy), fill=(int(16 + 12 * t), int(36 + 20 * t), int(52 + 16 * t)))
    for i in range(8):
        x0 = int((i * 290 - 60) * u); dr.rectangle((x0, int(80 * u), x0 + int(270 * u), int(820 * u)), fill=(42, 70, 86))
        dr.rectangle((x0 + int(20 * u), int(110 * u), x0 + int(250 * u), int(136 * u)), fill=(56, 88, 104))
    cx, cy, r = 1450 * u, 330 * u, 210 * u
    dr.ellipse((cx - r - 24 * u, cy - r - 24 * u, cx + r + 24 * u, cy + r + 24 * u), fill=(92, 116, 130)); dr.ellipse((cx - r, cy - r, cx + r, cy + r), fill=(4, 8, 16))
    for _ in range(70):
        a = rnd.uniform(0, 6.283); rr = r * math.sqrt(rnd.random()); s_ = rnd.uniform(1, 3) * u; x_, y_ = cx + rr * math.cos(a), cy + rr * math.sin(a)
        dr.ellipse((x_ - s_, y_ - s_, x_ + s_, y_ + s_), fill=(230, 240, 255))
    for x0, y0 in ((240, 360), (600, 300)): dr.rectangle((int(x0 * u), int(y0 * u), int((x0 + 260) * u), int((y0 + 160) * u)), fill=(70, 196, 210))
    dr.rectangle((0, int(860 * u), W_, H_), fill=(28, 44, 56)); dr.rectangle((0, int(848 * u), W_, int(866 * u)), fill=(110, 220, 228))
    for _ in range(14):
        r_ = rnd.randint(W_ // 50, W_ // 18); cx_, cy_ = rnd.randint(0, W_), rnd.randint(0, int(H_ * .8))
        dr.ellipse((cx_ - r_, cy_ - r_, cx_ + r_, cy_ + r_), fill=rnd.choice(((90, 190, 204), (60, 130, 150), (120, 210, 220))))
    return im.filter(ImageFilter.GaussianBlur(W_ / 64))

# ---------- props المحطة (نفس الدوال للـprop وللإدراج المكبّر) ----------
def draw_wrench(c):
    cel(c, [cap(10, 24, 10, 74, 4.2)], *METAL3, rect(11, -9, 40, 99), rect(13, -9, 40, 99), lw=1.4)
    jaw = poly([(1, 15), (1, 8), (4, 1), (7.5, 1), (7.5, 8), (12.5, 8), (12.5, 1), (16, 1), (19, 8), (19, 15), (15, 22), (5, 22)])
    cel(c, [jaw], *METAL3, rect(11, -9, 40, 99), rect(15, -9, 40, 99), lw=1.4)
    cel(c, [cap(10, 50, 10, 74, 5.4)], *ORNG3, rect(11, -9, 40, 99), rect(13, -9, 40, 99), lw=1.4, rimit=False)
    for yy in (56, 62, 68): line(c, [(6, yy), (14, yy)], .8, ORNG3[2])
def draw_tablet(c):
    cel(c, [rrect(2, 3, 56, 38, 5)], *DARK3, rect(40, -9, 99, 99), rect(50, -9, 99, 99), lw=1.4)
    scr = rrect(6, 7, 48, 30, 2); c.new_path(); scr(c); c.set_source_rgb(*rgb("#103C4A")); c.fill()
    c.save(); clipto(c, [scr]); gline(c, [(9, 30), (17, 24), (24, 27), (32, 16), (40, 20), (50, 11)], 1.4, CYAN)
    for i in range(4): c.new_path(); c.rectangle(10 + i * 9, 34 - (i + 1) * 2.5, 5, (i + 1) * 2.5); c.set_source_rgba(*rgb(GLOWC), .7); c.fill()
    c.restore(); line(c, [(8, 9), (20, 9)], 1.0, "#FFFFFF", .35)
def draw_battery(c):
    halo(c, 25, 37, 26, GLOWC, .12, 4)
    cel(c, [rrect(19, 8, 12, 8, 2)], *METAL3, rect(26, -9, 99, 99), NONE, lw=1.2, rimit=False)
    cel(c, [rrect(11, 14, 28, 46, 6)], *DARK3, rect(31, -9, 99, 99), rect(35, -9, 99, 99), lw=1.6)
    win = rrect(15, 19, 20, 36, 4); gfill(c, win, GLOWC)
    c.save(); clipto(c, [win]); c.new_path(); c.rectangle(15, 19, 6, 36); c.set_source_rgba(1, 1, 1, .35); c.fill(); c.restore()
    blob(c, [poly([(27, 23), (19, 39), (25, 39), (22, 51), (31, 34), (25, 34), (29, 23)])], "#FFFFFF", lw=.8)
def draw_glow_rock(c):
    halo(c, 22, 20, 22, CYAN, .11, 4)
    cel(c, [poly([(4, 22), (8, 10), (18, 5), (30, 6), (39, 14), (40, 25), (32, 32), (14, 33)])], "#8B8F98", "#64676D", "#484A4F", rect(24, -9, 99, 99), rect(32, -9, 99, 99), lw=1.4)
    for pts in ([(14, 24), (17, 10), (21, 23)], [(22, 25), (27, 8), (31, 24)], [(28, 27), (35, 15), (36, 27)]):
        gfill(c, poly(pts), CYAN); line(c, [pts[0], pts[1]], .7, "#FFFFFF", .8)
def draw_toolbox(c):
    line(c, [(30, 22), (30, 8), (60, 8), (60, 22)], 7); line(c, [(30, 22), (30, 8), (60, 8), (60, 22)], 4, "#5C6878")
    cel(c, [rrect(4, 20, 82, 40, 4)], *ORNG3, rect(60, -9, 99, 99), rect(72, -9, 99, 99), lw=1.6)
    line(c, [(5, 32), (85, 32)], 1.3); line(c, [(10, 50), (80, 50)], 1.0, ORNG3[2])
    for x_ in (18, 72): cel(c, [rrect(x_ - 4, 28, 8, 8, 1.5)], *METAL3, NONE, NONE, lw=1.0, rimit=False)
def draw_mug(c):
    pts = [(26 + 7 * math.cos(math.radians(a)), 19 + 7 * math.sin(math.radians(a))) for a in range(-90, 91, 15)]
    line(c, pts, 5.4); line(c, pts, 3, WHITE3[1])
    cel(c, [rrect(4, 6, 22, 26, 3)], *WHITE3, rect(18, -9, 99, 99), rect(23, -9, 99, 99), lw=1.4)
    cel(c, [ell(15, 7.5, 10, 2.4)], "#6B4430", "#4D3022", "#382319", NONE, NONE, lw=.8, rimit=False)
    blob(c, [poly(star_pts(15, 20, 5.5, 2.3))], YEL3[0], lw=.8)
def draw_star_sticker(c):
    blob(c, [poly(star_pts(14, 15, 13, 6.2))], "#FFFFFF", lw=1.4)
    cel(c, [poly(star_pts(14, 15, 10, 4.6))], *YEL3, rect(15, -9, 99, 99), NONE, lw=.9, rimit=False)
def draw_panel(c):
    cel(c, [rrect(2, 2, 116, 76, 3)], *METAL3, rect(90, -9, 99, 99), NONE, lw=1.6, rimit=False)
    for i in range(4):
        for j in range(3):
            c.new_path(); c.rectangle(7 + i * 27.5, 7 + j * 22.5, 25, 20.5); c.set_source_rgb(*rgb("#2D5FA8" if (i + j) % 2 else "#2A58A0")); c.fill()
            line(c, [(8 + i * 27.5, 17 + j * 22.5), (31 + i * 27.5, 17 + j * 22.5)], .6, "#5D8CD6", .8)
    c.new_path(); poly([(40, 7), (58, 7), (30, 73), (12, 73)])(c); c.set_source_rgba(1, 1, 1, .14); c.fill()
PROPS10 = [
    ("wrench", (20, 80), draw_wrench, (10, 60), None, "مفتاح ربط؛ grip = المقبض البرتقالي (يد fist)، الفك للأعلى", {"hold": 0, "turn": -40, "carry": 90, "rest": 90}),
    ("tablet", (60, 44), draw_tablet, (6, 22), (30, 44), "لوح بيانات بشاشة مضيئة بلا نص؛ grip = الحافة اليسرى", {"hold": -10, "show": 25, "carry": 80, "rest": 0}),
    ("battery_cell", (50, 70), draw_battery, (25, 40), (25, 60), "خلية طاقة تضيء (الوهج مخبوز شفافًا)؛ grip = منتصف الجسم", {"hold": 0, "carry": 0, "insert": 90, "rest": 0}),
    ("glow_rock", (44, 36), draw_glow_rock, (22, 20), (22, 33), "صخرة قمرية ببلورات مضيئة", {"hold": 0, "show": -20, "carry": 0, "rest": 0}),
    ("toolbox", (90, 64), draw_toolbox, (45, 9), (45, 60), "صندوق عدة؛ grip = المقبض (يد fist)، base = القاع", {"carry": 0, "swing": 8, "open": 0, "rest": 0}),
    ("mug", (36, 36), draw_mug, (30, 19), (15, 32), "كوب بنجمة؛ grip = العروة", {"hold": 0, "drink": -35, "rest": 0}),
    ("star_sticker", (28, 28), draw_star_sticker, (14, 15), None, "ملصق نجمة يُلصق على بيب", {"hold": 0, "stick": 15, "rest": 0}),
    ("panel_piece", (120, 80), draw_panel, (8, 40), (60, 80), "قطعة لوح شمسي؛ grip = الحافة اليسرى، تُحمل بيدين", {"carry": 90, "hold": 0, "install": -20, "rest": 0})]
def props():
    d = os.path.join(OUT, "props"); os.makedirs(d, exist_ok=True); meta = {}
    for f in os.listdir(d):
        if f.endswith(".png"): os.remove(os.path.join(d, f))
    for nm, size, fn, grip, base, note, rot in PROPS10:
        cv = Canvas(*size); fn(cv.c); cv.save(f"{d}/{nm}.png")
        meta[nm] = dict(file=f"{nm}.png", size=[math.ceil(size[0] * S), math.ceil(size[1] * S)], grip=[round(grip[0] * S, 1), round(grip[1] * S, 1)], note=note, rot=rot)
        if base: meta[nm]["base"] = [round(base[0] * S, 1), round(base[1] * S, 1)]
    json.dump(meta, open(f"{d}/props.json", "w"), indent=1, ensure_ascii=False)

# ---------- البدلة: طبقة فوق torso + badge + helmet + pack ----------
PACKZ = {"front": 4, "q34": 4, "side": 6, "back": 6.5}
def _xf(v):
    if v == "side": return lambda p: (p[0], p[1])
    c0, sr = (6, .72) if v == "q34" else (0, 1.0)
    return lambda p: (c0 + p[0] * (1 if p[0] < 0 else sr), p[1])
def suit_overlay(ch, v, d):
    X = _xf(v); XX = lambda pts: [X(p) for p in pts]; su, ac = SUIT[ch]["suit"], SUIT[ch]["acc"]; side, back = v == "side", v == "back"
    cv = Canvas(260, 330); c = cv.c; c.translate(*TOFF)
    if back: yoke = [(-64, 126), (64, 126), (66, 178), (-66, 178)]
    elif side: yoke = [(-36, 126), (24, 126), (34, 188), (-38, 188)]
    else: yoke = [(-44, 126), (44, 126), (50, 192), (0, 204), (-50, 192)]
    sreg = rect(-200, 0, 190, 500) if side else poly(XX([(-200, 0), (-24, 0), (-30, 440), (-200, 440)]))
    cel(c, [poly(XX(yoke))], *ac, sreg, NONE, lw=1.3, rimit=False)
    if not back and not side:
        line(c, XX([(0, 136), (0, 300)]), 1.5); cel(c, [poly(XX([(-3, 146), (3, 146), (3, 157), (-3, 157)]))], *METAL3, NONE, NONE, lw=.8, rimit=False)
        cel(c, [poly(XX([(14, 214), (40, 214), (39, 238), (15, 238)]))], *su, NONE, NONE, lw=1.1, rimit=False); line(c, XX([(14, 221), (40, 221)]), 1.0, su[2])
        for p_, q_ in (((-34, 236), (-30, 266)), ((34, 248), (30, 272))): line(c, [X(p_), X(q_)], 1.0, su[2])
    elif side:
        line(c, [(24, 140), (30, 296)], 1.3); cel(c, [poly([(-4, 212), (18, 212), (17, 236), (-3, 236)])], *su, NONE, NONE, lw=1.1, rimit=False)
        line(c, [(-4, 219), (18, 219)], 1.0, su[2])
    else: line(c, [(0, 180), (0, 282)], 1.1, su[2])
    belt = [(-40, 282), (40, 282), (40, 296), (-40, 296)] if side else [(-62, 282), (62, 282), (62, 296), (-62, 296)]
    cel(c, [poly(XX(belt))], *SUIT[ch]["boot"], NONE, NONE, lw=1.2, rimit=False)
    if not back:
        bx = (14, 289) if side else X((0, 289)); cel(c, [rrect(bx[0] - 6, 284, 12, 10, 2)], *METAL3, NONE, NONE, lw=.9, rimit=False)
    tp = f"{d}/_ov.png"; cv.save(tp); t = Image.open(f"{d}/torso.png").convert("RGBA"); ov = Image.open(tp).convert("RGBA"); os.remove(tp)
    ov.putalpha(ImageChops.multiply(ov.getchannel("A"), t.getchannel("A"))); t.alpha_composite(ov); t.save(f"{d}/torso.png")
def draw_badge(c, x, y, sx=1.0):
    c.save(); c.translate(x, y); c.scale(sx, 1)
    cel(c, [circ(0, 0, 11)], "#1F2A44", "#161E31", "#10162A", NONE, NONE, lw=1.2, rimit=False)
    c.new_path(); c.arc(0, 0, 8.6, 0, 2 * math.pi); c.set_source_rgb(*rgb("#DCE3EA")); c.set_line_width(1.3); c.stroke()
    c.new_path(); c.arc(-1.5, 1, 5.2, 0, 2 * math.pi); c.set_source_rgb(*rgb("#F2F5F8")); c.fill()
    c.new_path(); c.arc(1, -.6, 4.4, 0, 2 * math.pi); c.set_source_rgb(*rgb("#1F2A44")); c.fill()
    c.new_path(); poly(star_pts(4.2, 3.6, 2.6, 1.1))(c); c.set_source_rgb(*rgb("#FFD34D")); c.fill(); c.restore()
def draw_helmet(d):
    b = Image.open(f"{d}/head.png").getchannel("A").getbbox(); x0, y0, x1, y1 = [q / S for q in b]
    bw = x1 - x0; cx = (x0 + x1) / 2; r = .6 * bw + 4; cy = y0 + r - 10
    cv = Canvas(320, 320); c = cv.c
    c.new_path(); c.arc(cx, cy, r, 0, 2 * math.pi); c.set_source_rgba(.85, .95, 1, .13); c.fill()
    c.new_path(); c.arc(cx, cy, r, 0, 2 * math.pi); c.set_source_rgb(*INK); c.set_line_width(3.2); c.stroke()
    c.new_path(); c.arc(cx, cy, r - 1.6, 0, 2 * math.pi); c.set_source_rgba(.8, .93, 1, .9); c.set_line_width(1.4); c.stroke()
    c.new_path(); c.arc(cx, cy, r * .82, math.radians(200), math.radians(250)); c.set_source_rgba(1, 1, 1, .75); c.set_line_width(5); c.stroke()
    c.new_path(); c.arc(cx, cy, r * .86, math.radians(20), math.radians(45)); c.set_source_rgba(1, 1, 1, .45); c.set_line_width(3); c.stroke()
    c.new_path(); c.arc(cx - r * .36, cy - r * .64, 3, 0, 2 * math.pi); c.set_source_rgba(1, 1, 1, .85); c.fill()
    cel(c, [ell(cx, cy + r * .9, r * .58, r * .15)], *tri("#B9C3CE"), rect(cx + r * .2, 0, 400, 400), NONE, lw=1.4, rimit=False)
    cv.save(f"{d}/helmet.png")
def draw_pack(c, ch, v):
    PK = tri("#C3CCD6"); DS = "#4A505E"
    def strap(pts): line(c, pts, 7); line(c, pts, 4.4, DS)
    if v == "back":
        for s_ in (-1, 1): cel(c, [cap(s_ * 26, 118, s_ * 26, 170, 12)], *PK, NONE, NONE, lw=1.4); strap([(s_ * 44, 150), (s_ * 50, 132)])
        cel(c, [rrect(-50, 138, 100, 146, 12)], *PK, rect(10, 0, 200, 400), rect(32, 0, 200, 400), lw=1.8)
        cel(c, [rrect(-30, 160, 60, 46, 6)], *SUIT[ch]["acc"], NONE, NONE, lw=1.2, rimit=False)
        for i in range(3): line(c, [(-22, 226 + i * 10), (22, 226 + i * 10)], 2.2, DS)
        gfill(c, circ(0, 183, 5), GLOWC)
    elif v == "side":
        cel(c, [cap(-54, 116, -54, 190, 10)], *PK, NONE, NONE, lw=1.3)
        cel(c, [rrect(-72, 136, 42, 150, 10)], *PK, rect(-200, 0, 150, 400), NONE, lw=1.6)
        for i in range(3): line(c, [(-66, 230 + i * 10), (-40, 230 + i * 10)], 2, DS)
        strap([(-34, 150), (-6, 136), (16, 142), (24, 200)])
    elif v == "q34":
        for x_, y_ in ((-66, 116), (-32, 112)): cel(c, [cap(x_, y_, x_, 186, 10)], *PK, NONE, NONE, lw=1.3)
        cel(c, [rrect(-92, 136, 50, 150, 10)], *PK, rect(-200, 0, 130, 400), NONE, lw=1.6)
    else:
        for s_ in (-1, 1): cel(c, [cap(s_ * 36, 108, s_ * 36, 200, 11)], *PK, NONE, NONE, lw=1.4)
        cel(c, [rrect(-66, 136, 132, 150, 12)], *PK, rect(20, 0, 200, 400), NONE, lw=1.6)
def draw_straps(c, v):
    X = _xf(v)
    for s_ in (-1, 1):
        pts = [X((s_ * 40, 130)), X((s_ * 38, 190)), X((s_ * 36, 256))]; line(c, pts, 8); line(c, pts, 5, "#4A505E")
    cel(c, [poly([X((-30, 222)), X((30, 222)), X((30, 230)), X((-30, 230))])], *tri("#4A505E"), NONE, NONE, lw=1.0, rimit=False)
def day10_parts(ch, v, d, add, tc, T, hp, parts):
    for f in ("apron.png", "badge.png", "pack_straps.png"):
        if os.path.exists(f"{d}/{f}"): os.remove(f"{d}/{f}")
    suit_overlay(ch, v, d); pv = tc(T["pivot"])
    def canvas(fn):
        cv = Canvas(260, 330); c = cv.c; c.translate(*TOFF); fn(c); return cv
    if v != "back":
        bx = {"front": (-30, 176, 1.0), "q34": (-24, 176, 1.0), "side": (14, 178, .55)}[v]
        canvas(lambda c: draw_badge(c, *bx)).save(f"{d}/badge.png"); add("badge", pv, "torso", pv, 5.5); parts["badge"]["overlay"] = True
    draw_helmet(d); add("helmet", hp, "head", hp, 8.6)
    parts["helmet"].update(optional=True, default="hidden", hides=[s_ for s_ in ("ponytail", "hair_back") if s_ in parts])
    canvas(lambda c: draw_pack(c, ch, v)).save(f"{d}/pack.png"); add("pack", pv, "torso", pv, PACKZ[v]); parts["pack"].update(optional=True, default="hidden", group="pack")
    if v in ("front", "q34"):
        canvas(lambda c: draw_straps(c, v)).save(f"{d}/pack_straps.png"); add("pack_straps", pv, "torso", pv, 5.6)
        parts["pack_straps"].update(optional=True, default="hidden", group="pack")

# ---------- بيب ----------
PSH = tri("#E8EDF1"); PAC = tri("#2BB3C7"); PDK = tri("#2E3846"); SCR_BG = "#0B1820"
PFACE = {"calm": CYAN, "happy": CYAN, "worried": "#FFD166", "error": "#FF5252", "love": "#FF7EB9", "wide_shock": "#E8FFFF"}
PIP_FACES = tuple(PFACE); PIP_VIEWS = ("side", "q34", "front", "back")
PIP_STAND = {"front": {"arm_upper_l": -8, "arm_upper_r": 8}, "back": {"arm_upper_l": -8, "arm_upper_r": 8}, "q34": {}, "side": {}}
SCR = {"front": (43, 48, 94, 66, 90, 1.0), "q34": (63, 48, 76, 66, 101, .8), "side": (131, 48, 7, 66, 134.5, .1)}
def pip_body(v):
    def f(c):
        x0, y0, x1, y1, cx, rx, ry = 32, 30, 128, 158, 80, 48, 9; A_ = range(0, 181, 10)
        pts = [(x0, y0 + ry)] + [(cx - rx * math.cos(math.radians(a)), y1 - ry + ry * math.sin(math.radians(a))) for a in A_] + [(x1, y0 + ry)] + \
              [(cx + rx * math.cos(math.radians(a)), y0 + ry - ry * math.sin(math.radians(a))) for a in A_]
        body = poly(pts); cel(c, [body], *PSH, rect(cx + 18, -9, 99, 300), rect(cx + 34, -9, 99, 300), lw=1.8)
        band = poly([(cx - rx * math.cos(math.radians(a)), 106 + 5 * math.sin(math.radians(a))) for a in A_] + [(cx + rx * math.cos(math.radians(a)), 118 + 5 * math.sin(math.radians(a))) for a in A_])
        c.save(); clipto(c, [body]); cel(c, [band], *PAC, rect(cx + 18, -9, 99, 300), NONE, lw=1.2, rimit=False); c.restore()
        line(c, [(cx - rx * math.cos(math.radians(a)), y0 + ry + ry * math.sin(math.radians(a))) for a in A_], 1.2, PSH[2])
        cel(c, [ell(cx, 34, 28, 10)], *PDK, NONE, NONE, lw=1.2, rimit=False)
        if v == "back":
            cel(c, [rrect(56, 56, 48, 40, 6)], *PDK, NONE, NONE, lw=1.2, rimit=False)
            for sx_, sy_ in ((61, 61), (99, 61), (61, 91), (99, 91)): c.new_path(); c.arc(sx_, sy_, 1.6, 0, 2 * math.pi); c.set_source_rgb(*rgb(PSH[1])); c.fill()
        else:
            lx, lrx = {"front": (80, 12), "q34": (96, 10), "side": (122, 4)}[v]
            cel(c, [ell(lx, 72, lrx, 12)], *PAC, NONE, NONE, lw=1.4, rimit=False); gfill(c, ell(lx, 72, lrx * .55, 7), CYAN)
        for sx_, sy_ in {"front": [(34, 58), (126, 58)], "back": [(34, 58), (126, 58)], "q34": [(118, 58), (40, 60)], "side": [(80, 60)]}[v]:
            cel(c, [circ(sx_, sy_, 9)], *PDK, NONE, NONE, lw=1.3, rimit=False)
    return f
def pip_head(v):
    def f(c):
        cel(c, [cap(90, 156, 90, 128, 9)], *PDK, NONE, NONE, lw=1.4, rimit=False)
        if v in ("front", "back"):
            cel(c, [rrect(25, 30, 130, 102, 24)], *PSH, rect(118, -9, 99, 300), rect(140, -9, 99, 300), lw=1.8)
            for ex in (25, 155): cel(c, [ell(ex, 81, 6, 13)], *PAC, NONE, NONE, lw=1.2, rimit=False)
            if v == "back":
                for i in range(3): cel(c, [rrect(55, 58 + i * 14, 70, 7, 3.5)], *PDK, NONE, NONE, lw=1.0, rimit=False)
                gfill(c, circ(90, 114, 4), CYAN); return
            bez = rrect(37, 42, 106, 78, 15)
        elif v == "q34":
            cel(c, [poly([(30, 40), (52, 32), (52, 130), (30, 122)])], PSH[1], PSH[2], PSH[2], NONE, NONE, lw=1.6, rimit=False)
            cel(c, [rrect(48, 30, 104, 102, 22)], *PSH, rect(122, -9, 99, 300), rect(140, -9, 99, 300), lw=1.8)
            cel(c, [ell(39, 81, 5, 12)], *PAC, NONE, NONE, lw=1.2, rimit=False); bez = rrect(58, 42, 86, 78, 14)
        else:
            cel(c, [rrect(44, 30, 92, 102, 22)], *PSH, rect(110, -9, 99, 300), rect(124, -9, 99, 300), lw=1.8)
            cel(c, [circ(84, 81, 14)], *PAC, NONE, NONE, lw=1.3, rimit=False); cel(c, [circ(84, 81, 7)], *PDK, NONE, NONE, lw=1.0, rimit=False)
            bez = rrect(128, 42, 12, 78, 5)
        cel(c, [bez], *PDK, NONE, NONE, lw=1.4, rimit=False)
        x, y, w, h, cx, sx = SCR[v]; c.new_path(); rrect(x, y, w, h, min(10, w / 2))(c); c.set_source_rgb(*rgb(SCR_BG)); c.fill()
        if w > 20: line(c, [(x + 6, y + 6), (x + w * .4, y + 6)], 1.2, "#FFFFFF", .25)
    return f
def pip_features(c, face, col):
    E, ey = (-20, 20), -6
    if face == "calm":
        for ex in E: gfill(c, rrect(ex - 5, ey - 9, 10, 18, 5), col)
        gline(c, [(-8, 17), (8, 17)], 2.6, col)
    elif face == "happy":
        for ex in E: gline(c, [(ex - 10, ey + 3), (ex - 6, ey - 5), (ex, ey - 8), (ex + 6, ey - 5), (ex + 10, ey + 3)], 3, col)
        gline(c, [(-14, 11), (-8, 18), (0, 21), (8, 18), (14, 11)], 3, col)
    elif face == "worried":
        for ex, s_ in ((-20, 1), (20, -1)):
            gfill(c, rrect(ex - 4.5, ey - 4, 9, 14, 4.5), col); gline(c, [(ex - 11 * s_, -16), (ex + 9 * s_, -22)], 2.4, col)
        gline(c, [(-13, 19), (-6.5, 15), (0, 19), (6.5, 15), (13, 19)], 2.6, col); gfill(c, ell(37, -14, 3, 4.5), CYAN)
    elif face == "error":
        for ex in E: gline(c, [(ex - 8, ey - 8), (ex + 8, ey + 8)], 3, col); gline(c, [(ex - 8, ey + 8), (ex + 8, ey - 8)], 3, col)
        gline(c, [(-15, 18), (-9, 13), (-3, 19), (3, 13), (9, 19), (15, 13)], 2.6, col)
        for yy, x_, w_ in ((-26, -40, 34), (25, 8, 30), (5, -46, 12)): c.new_path(); c.rectangle(x_, yy, w_, 2.4); c.set_source_rgba(*rgb(col), .45); c.fill()
    elif face == "love":
        for ex in E: gfill(c, heart(ex, ey, 9), col)
        gline(c, [(-12, 12), (-6, 18), (0, 20), (6, 18), (12, 12)], 2.8, col)
    else:
        for ex in E: gline(c, circpts(ex, ey, 12), 2.6, col); gfill(c, circ(ex, ey, 3), col)
        gline(c, circpts(0, 19, 6, 8), 2.6, col)
def pip_screen(v, face):
    def f(c):
        x, y, w, h, cx, sx = SCR[v]; col = PFACE[face]; sr = rrect(x, y, w, h, min(10, w / 2))
        c.save(); clipto(c, [sr]); c.new_path(); sr(c); c.set_source_rgba(*rgb(col), .22 if face == "error" else .1); c.fill()
        for yy in range(int(y) + 3, int(y + h), 4): c.new_path(); c.rectangle(x, yy, w, 1); c.set_source_rgba(1, 1, 1, .04); c.fill()
        c.translate(cx, y + h / 2); c.scale(sx, 1); pip_features(c, face, col); c.restore()
    return f
def pip_arm_u(c):
    cel(c, [cap(15, 12, 15, 46, 5)], *PSH, rect(16, -9, 99, 99), NONE, lw=1.4, rimit=False)
    cel(c, [circ(15, 12, 9)], *PDK, NONE, NONE, lw=1.4, rimit=False); cel(c, [circ(15, 46, 7)], *PAC, NONE, NONE, lw=1.3, rimit=False)
def pip_arm_l(c):
    cel(c, [cap(20, 10, 20, 44, 4.5)], *PSH, rect(21, -9, 99, 99), NONE, lw=1.4, rimit=False)
    cel(c, [poly([(19, 46), (10, 51), (8, 61), (13, 66), (14, 57), (19, 53)]), poly([(21, 46), (30, 51), (32, 61), (27, 66), (26, 57), (21, 53)])], *PSH, rect(21, -9, 99, 99), NONE, lw=1.3, rimit=False)
    cel(c, [circ(20, 47, 5.5)], *PDK, NONE, NONE, lw=1.2, rimit=False); cel(c, [circ(20, 10, 7)], *PAC, NONE, NONE, lw=1.3, rimit=False)
def pip_hover(c):
    for i in range(5): c.new_path(); ell(60, 40 + i * 9, 26 - i * 3, 7 + i)(c); c.set_source_rgba(*rgb(CYAN), .3 - i * .05); c.fill()
    cel(c, [poly([(20, 2), (100, 2), (88, 32), (32, 32)])], *PDK, rect(72, -9, 99, 99), NONE, lw=1.6, rimit=False)
    cel(c, [ell(60, 32, 28, 5)], *PAC, NONE, NONE, lw=1.2, rimit=False)
    for x_ in (40, 60, 80): gfill(c, circ(x_, 17, 3), CYAN)
def pip_antenna(c):
    cel(c, [cap(20, 50, 20, 16, 2.4)], *PDK, NONE, NONE, lw=1.2, rimit=False); halo(c, 20, 12, 13, CYAN, .13, 3)
    cel(c, [circ(20, 12, 7)], *PAC, NONE, NONE, lw=1.3, rimit=False); c.new_path(); c.arc(18, 10, 2.2, 0, 2 * math.pi); c.set_source_rgba(1, 1, 1, .9); c.fill()
    cel(c, [circ(20, 50, 6.5)], *PDK, NONE, NONE, lw=1.2, rimit=False)
def pip_spec(v):
    sp = {}
    def P_(n, size, pivot, parent, attach, z, fn, **kw): sp[n] = dict(size=size, pivot=pivot, parent=parent, attach=attach, z=z, fn=fn, **kw)
    P_("body", (160, 200), (80, 90), None, (0, 0), 5, pip_body(v))
    P_("hover", (120, 90), (60, 10), "body", (80, 150), 4, pip_hover)
    P_("head", (180, 176), (90, 156), "body", (80, 32), 8, pip_head(v))
    if v != "back": P_("screen", (180, 176), (90, 156), "head", (90, 156), 8.5, None)
    P_("antenna", (40, 60), (20, 50), "head", ({"q34": 101}.get(v, 90), 38), 7.5, pip_antenna, secondary=True)
    SH = {"front": (("l", (34, 58), 10), ("r", (126, 58), 10)), "q34": (("f", (40, 60), 10), ("b", (118, 58), 3)), "side": (("f", (80, 60), 10), ("b", (76, 58), 3))}
    SH["back"] = SH["front"]
    for sd, at_, z in SH[v]:
        k = .85 if sd == "b" else 1.0
        P_(f"arm_upper_{sd}", (30, 60), (15, 12), "body", at_, z, pip_arm_u, k=k)
        P_(f"arm_lower_{sd}", (40, 72), (20, 10), f"arm_upper_{sd}", (15, 46), z + (1 if z > 5 else -1), pip_arm_l, k=k)
    return sp
def pip_compose(c, v, face="calm", pose=None):
    """يرسم بيب كاملًا على context (جذر body عند الأصل) من نفس مواصفات الـrig: للكلوز-أب والـthumbnail."""
    global K
    sp = pip_spec(v); pose = pose or {}
    def chain(n): return (chain(sp[n]["parent"]) if sp[n]["parent"] else []) + [n]
    for n in sorted(sp, key=lambda n: sp[n]["z"]):
        c.save()
        for m in chain(n):
            p = sp[m]
            if p["parent"]: c.translate(*p["attach"])
            c.rotate(-math.radians(pose.get(m, 0))); c.translate(-p["pivot"][0], -p["pivot"][1])
        K = sp[n].get("k", 1.0); (sp[n]["fn"] or pip_screen(v, face))(c); K = 1.0; c.restore()
def build_pip(v):
    global K
    d = os.path.join(OUT, "chars", "pip", v); os.makedirs(d, exist_ok=True)
    for f in os.listdir(d): os.remove(os.path.join(d, f))
    sp = pip_spec(v); parts = {}; sc = lambda q: [round(q[0] * S, 2), round(q[1] * S, 2)]
    for n, p in sp.items():
        K = p.get("k", 1.0)
        if p["fn"] is None:
            for fc in PIP_FACES: cv = Canvas(*p["size"]); pip_screen(v, fc)(cv.c); cv.save(f"{d}/screen_{fc}.png")
            fn = "screen_calm.png"
        else: cv = Canvas(*p["size"]); p["fn"](cv.c); cv.save(f"{d}/{n}.png"); fn = n + ".png"
        K = 1.0
        parts[n] = {"file": fn, "pivot": sc(p["pivot"]), "parent": p["parent"], "attach": sc(p["attach"]), "z": p["z"]}
        if p.get("secondary"): parts[n]["secondary"] = True
    meta = dict(char="pip", view=v, lr="screen" if v in ("front", "back") else None, faces=[] if v == "back" else list(PIP_FACES), face_file="screen_<face>.png",
                grip_local=[20, 58], hover_gap=18, floor_y=GY, scale=S)
    rig = {"root": "body", "parts": parts, "meta": meta}; json.dump(rig, open(f"{d}/rig.json", "w"), indent=1)
    tmp = Image.new("RGBA", (round(900 * S), round(900 * S))); render(tmp, "pip", v, 450 * S, 600 * S)
    b = tmp.getchannel("A").point(lambda a: 255 if a > 128 else 0).getbbox()
    meta.update(height=round((b[3] - b[1]) / S, 1), top_above_body=round(600 - b[1] / S, 1), body_to_floor=round(b[3] / S - 600 + 18, 1))
    json.dump(rig, open(f"{d}/rig.json", "w"), indent=1); PIPM[v] = dict(meta)
def pip_joint_check():
    bad = []
    for v in PIP_VIEWS:
        d = f"{OUT}/chars/pip/{v}"; parts = json.load(open(f"{d}/rig.json"))["parts"]
        img = {n: Image.open(f"{d}/{p['file']}").convert("RGBA") for n, p in parts.items()}
        def disc(im, jx, jy, tag):
            for a in range(0, 360, 45):
                q = (int(jx + 6 * S * math.cos(math.radians(a))), int(jy + 6 * S * math.sin(math.radians(a))))
                if not (0 <= q[0] < im.width and 0 <= q[1] < im.height) or im.getpixel(q)[3] < 250: bad.append(f"pip/{v}:{tag}@{q}")
        for n, p in parts.items():
            if n == "screen": continue
            disc(img[n], *p["pivot"], n)
            if p["parent"]: disc(img[p["parent"]], *p["attach"], f"{n}->{p['parent']}")
    return bad

# ---------- الكلوز-أب والإدراجات ----------
def arm_sleeve(c, shape, th):
    hand_draw(c, shape, th); Ar, Cf = P["arm"], P["cuff"]
    fa = [circ(32, -110, 15), circ(32, 4, 11.5), taper(32, -110, 4, 15, 11.5, m=.1)]
    cel(c, fa, *Ar, rect(-99, -300, 99 + 32, 600), rect(-99, -300, 99 + 24, 600), lw=1.4, rimit=False)
    cel(c, [rrect(19.5, -8, 25, 13, 4)], *Cf, rect(-99, -300, 99 + 30, 600), NONE, lw=1.2, rimit=False)
def hand_h(Z, x, y, ang, ax, ay, shape, th):
    surf, c = _surf(1920, 1080); c.translate(x, y); c.rotate(math.radians(ang)); c.scale(Z, Z); c.translate(-ax, -ay); hand_draw(c, shape, th)
    buf = io.BytesIO(); surf.write_to_png(buf); buf.seek(0); b = Image.open(buf).getchannel("A").point(lambda a: 255 if a > 128 else 0).getbbox()
    return (b[3] - b[1]) if b else 0
def hand_insert10(path, kind):
    global P, CH, K, LWK, RIMF
    rnd = random.Random(4); W_, H_ = 1920, 1080; ch = "kaito" if kind == "wrench" else "hana"; P, CH, K = PAL[ch], ch, 1.0
    ha = 150 if kind == "wrench" else -110
    Z = min(22.0, max(12.0, .37 * H_ / max(1, hand_h(4, 960, 540, ha, 32, 26, "fist", -1 if kind == "wrench" else 1) / 4)))
    surf, c = _surf(W_, H_); LWK = RIMF = 2.6 / Z; hands = []
    def at(x, y, ang, ax, ay, fn, z=Z): c.save(); c.translate(x, y); c.rotate(math.radians(ang)); c.scale(z, z); c.translate(-ax, -ay); fn(c); c.restore()
    def wpt(x, y, ang, ax, ay, px, py, z=Z):
        a = math.radians(ang); dx, dy = (px - ax) * z, (py - ay) * z; return x + dx * math.cos(a) - dy * math.sin(a), y + dx * math.sin(a) + dy * math.cos(a)
    def wl(pts, w, col, a=1.0):
        c.new_path(); c.move_to(*pts[0]); [c.line_to(*p) for p in pts[1:]]; c.set_source_rgba(*(rgb(col) if col else INK), a); c.set_line_width(w); c.stroke()
    if kind == "wrench":
        wa = ha + 72.3; bx, by = 700, 880; gx, gy = bx + 33 * Z, by - 36.2 * Z
        at(bx + 60, by - 60, -6, 60, 40, draw_panel, z=Z * .55)
        hexp = [(bx + 3.4 * Z * math.cos(math.radians(a + 15)), by + 3.4 * Z * math.sin(math.radians(a + 15))) for a in range(0, 360, 60)]
        cel(c, [poly(hexp)], *METAL3, NONE, NONE, lw=1.6, rimit=False)
        for i in range(3):
            c.new_path(); c.arc(bx, by, (7 + 2.4 * i) * Z, math.radians(195), math.radians(255)); c.set_source_rgba(*INK, .55); c.set_line_width(6); c.stroke()
        at(gx, gy, wa, 10, 60, draw_wrench)
        for _ in range(7):
            a = rnd.uniform(0, 6.28); r0 = rnd.uniform(4, 5) * Z; wl([(bx + r0 * math.cos(a), by + r0 * math.sin(a)), (bx + (r0 + 40) * math.cos(a), by + (r0 + 40) * math.sin(a))], 5, "#FFD34D")
        hands = [(gx, gy, ha, 32, 26, "fist", -1), (330, 560, -150, 32, 30, "open", 1)]
    else:
        cx, cy = 960, 560
        for i in range(6): c.new_path(); c.arc(cx, cy - 4 * Z, (40 - 5 * i) * Z, 0, 2 * math.pi); c.set_source_rgba(*rgb(GLOWC), .06); c.fill()
        at(cx, cy, 0, 25, 40, draw_battery)
        L_ = wpt(cx, cy, 0, 25, 40, 11, 44); R_ = wpt(cx, cy, 0, 25, 40, 39, 44)
        for _ in range(24):
            x_, y_ = rnd.gauss(cx, 260), rnd.gauss(cy - 80, 200); r_ = rnd.uniform(3, 8); c.new_path(); c.arc(x_, y_, r_, 0, 6.29); c.set_source_rgba(*rgb(GLOWC), .7); c.fill()
        hands = [(L_[0], L_[1], -110, 32, 26, "fist", 1), (R_[0], R_[1], 110, 32, 26, "fist", -1)]
    for h_ in hands: at(h_[0], h_[1], h_[2], h_[3], h_[4], lambda cc, h_=h_: arm_sleeve(cc, h_[5], h_[6]))
    HANDH[os.path.basename(path)[:-4]] = round(max(hand_h(Z, *h_) for h_ in hands) / H_, 3)
    LWK = RIMF = 1.0; _comp(surf, path, 5)
def pip_closeup(path, face):
    global LWK, RIMF
    surf, c = _surf(1920, 1080); Z = 5.0; LWK = RIMF = 2.6 / Z
    c.save(); c.translate(960, 560); c.scale(Z, Z); c.translate(0, 133); pip_compose(c, "front", face, PIP_STAND["front"]); c.restore()
    LWK = RIMF = 1.0; _comp(surf, path, 13)
def closeups():
    global SPLIT
    SPLIT = False; d = os.path.join(OUT, "closeups"); os.makedirs(d, exist_ok=True)
    for f in os.listdir(d):
        if f.startswith(("kaito_face_", "hana_face_", "kaito_hands_", "hana_hands_", "pip_face_")): os.remove(os.path.join(d, f))
    for ch, moods in (("kaito", KF), ("hana", HF)):
        for m_ in moods + ("blink",): face_closeup(f"{d}/{ch}_face_{m_}.png", ch, m_)
    hand_insert10(f"{d}/kaito_hands_wrench.png", "wrench"); hand_insert10(f"{d}/hana_hands_battery.png", "battery")
    for fc in ("happy", "worried", "error", "love"): pip_closeup(f"{d}/pip_face_{fc}.png", fc)

# ---------- thumbnail ----------
def lum(c3):
    ch_ = lambda v: (v / 255) / 12.92 if v / 255 <= 0.03928 else ((v / 255 + 0.055) / 1.055) ** 2.4
    r, g, b = (ch_(v) for v in c3[:3]); return 0.2126 * r + 0.7152 * g + 0.0722 * b
def cr(a, b): la, lb = lum(a), lum(b); return (max(la, lb) + .05) / (min(la, lb) + .05)
def thumbnail():
    global LWK, RIMF
    W_, H_ = 1280, 720; dd = os.path.normpath(os.path.join(OUT, "..", "delivery")); os.makedirs(dd, exist_ok=True)
    surf, c = _surf(W_, H_); rnd = random.Random(21)
    g = cairo.LinearGradient(0, 0, 0, H_); g.add_color_stop_rgb(0, .02, .03, .07); g.add_color_stop_rgb(1, .05, .08, .16); c.set_source(g); c.paint()
    for _ in range(170):
        x_, y_, r_ = rnd.uniform(0, W_), rnd.uniform(0, 600), rnd.choice((.8, 1.1, 1.6, 2.2)); c.new_path(); c.arc(x_, y_, r_, 0, 6.29); c.set_source_rgba(1, 1, 1, rnd.uniform(.4, 1)); c.fill()
    ex, ey, er = 700, 290, 215
    rg0 = cairo.RadialGradient(ex, ey, er * .9, ex, ey, er + 40); rg0.add_color_stop_rgba(0, .45, .75, 1, .55); rg0.add_color_stop_rgba(1, .45, .75, 1, 0)
    c.new_path(); c.arc(ex, ey, er + 40, 0, 6.29); c.set_source(rg0); c.fill()
    rg = cairo.RadialGradient(ex - 70, ey - 80, 10, ex, ey, er); rg.add_color_stop_rgb(0, .36, .62, .95); rg.add_color_stop_rgb(1, .10, .26, .62)
    c.new_path(); c.arc(ex, ey, er, 0, 6.29); c.set_source(rg); c.fill_preserve(); c.save(); c.clip()
    for dx, dy, rx, ry, an in ((-80, -60, 70, 40, 20), (40, 30, 90, 50, -30), (-30, 115, 60, 30, 10), (110, -90, 40, 25, 40), (-150, 40, 35, 60, 0)):
        c.new_path(); ell(ex + dx, ey + dy, rx, ry, an)(c); c.set_source_rgb(.32, .62, .36); c.fill()
    for i in range(6):
        y_ = ey - 160 + i * 60; c.new_path(); c.move_to(ex - 220, y_); c.curve_to(ex - 80, y_ - 30, ex + 40, y_ + 30, ex + 220, y_ - 10); c.set_source_rgba(1, 1, 1, .45); c.set_line_width(9); c.stroke()
    c.new_path(); c.arc(ex + 120, ey + 80, er * 1.05, 0, 6.29); c.set_source_rgba(.01, .02, .06, .5); c.fill(); c.restore()
    c.new_path(); c.move_to(0, 600); c.curve_to(400, 572, 900, 622, W_, 590); c.line_to(W_, H_); c.line_to(0, H_); c.close_path()
    g2 = cairo.LinearGradient(0, 580, 0, H_); g2.add_color_stop_rgb(0, .56, .58, .61); g2.add_color_stop_rgb(1, .33, .34, .37); c.set_source(g2); c.fill()
    for x_, y_, rx in ((180, 660, 70), (1080, 640, 50), (900, 690, 34), (420, 700, 40)):
        c.new_path(); ell(x_, y_, rx, rx * .22)(c); c.set_source_rgba(.22, .23, .26, .7); c.fill()
    c.new_path(); ell(660, 662, 110, 16)(c); c.set_source_rgba(0, 0, 0, .35); c.fill()
    Z = 1.75; LWK = RIMF = 1.5 / Z
    c.save(); c.translate(660, 462); c.scale(Z, Z); pip_compose(c, "front", "happy", dict(arm_upper_l=-10, arm_upper_r=140, arm_lower_r=30)); c.restore(); LWK = RIMF = 1.0
    buf = io.BytesIO(); surf.write_to_png(buf); buf.seek(0); im = Image.open(buf).convert("RGB")
    raqm = features.check("raqm"); LR = ImageFont.Layout.RAQM if hasattr(ImageFont, "Layout") else ImageFont.LAYOUT_RAQM
    fnt = ImageFont.truetype(FONT, 250, layout_engine=LR) if raqm else ImageFont.truetype(FONT, 250)
    txt, pos, FILL, STK = "بِيب", (305, 330), (255, 216, 77), (11, 21, 48); dr = ImageDraw.Draw(im)
    bb = dr.textbbox(pos, txt, font=fnt, anchor="mm", stroke_width=12)
    ls = sorted(lum(p) for p in im.crop(bb).getdata()); med = ls[len(ls) // 2]
    r_bg = (lum(FILL) + .05) / (med + .05) if lum(FILL) > med else (med + .05) / (lum(FILL) + .05)
    dr.text(pos, txt, font=fnt, anchor="mm", fill=FILL, stroke_width=12, stroke_fill=STK)
    im.save(f"{dd}/thumbnail.png")
    D10["thumb"] = dict(raqm=raqm, bbox=bb, fill_vs_stroke=round(cr(FILL, STK), 2), fill_vs_bg_median=round(r_bg, 2),
                        margin_ok=bb[0] >= .05 * W_ and bb[1] >= .05 * H_ and bb[2] <= .95 * W_ and bb[3] <= .95 * H_)

# ---------- الفحوص ----------
def layers_ok():
    need = [f"{OUT}/closeups/{c_}_face_{m_}.png" for c_, ms in (("kaito", KF), ("hana", HF)) for m_ in ms + ("blink",)]
    need += [f"{OUT}/closeups/{n}.png" for n in ("kaito_hands_wrench", "hana_hands_battery")] + [f"{OUT}/closeups/pip_face_{f}.png" for f in ("happy", "worried", "error", "love")]
    need += [f"{OUT}/chars/hana/{v}/ponytail.png" for v in CHARS["hana"]["views"]] + [f"{OUT}/chars/kaito/{v}/hair_back.png" for v in KHB]
    need += [f"{OUT}/chars/{c_}/{v}/head_{m_}.png" for c_ in CHARS for v in ("side", "q34", "front") for m_ in BIGM + ("worried",)]
    need += [f"{OUT}/chars/{c_}/{v}/{p_}.png" for c_ in CHARS for v in CHARS[c_]["views"] for p_ in ("helmet", "pack")]
    miss = [p for p in need if not os.path.exists(p)]; n = len(json.load(open(f"{OUT}/props/props.json")))
    print("layers/closeups checked:", len(need), "missing:", miss or "none", "| props:", n)
    return not miss and n == len(PROPS10)
def check_day10(st):
    fails = []; hh, kh = st["hana/front"]["height"], st["kaito/front"]["height"]
    def need(cond, tag): (fails.append(tag) if not cond else None)
    for ch in ("hana", "kaito"):
        for v in CHARS[ch]["views"]:
            d = f"{OUT}/chars/{ch}/{v}"; parts = json.load(open(f"{d}/rig.json"))["parts"]; tz = parts["torso"]["z"]; t = f"{ch}/{v}"
            need("apron" not in parts and not os.path.exists(f"{d}/apron.png"), t + " apron gone")
            need(("badge" in parts) == (v != "back") and os.path.exists(f"{d}/badge.png") == (v != "back"), t + " badge only front/q34/side")
            need(parts.get("helmet", {}).get("parent") == "head" and parts["helmet"].get("default") == "hidden", t + " helmet hidden child of head")
            need("pack" in parts and parts["pack"].get("default") == "hidden" and (parts["pack"]["z"] > tz) == (v in ("side", "back")), t + " pack z by view")
            need(("pack_straps" in parts) == (v in ("front", "q34")), t + " straps front/q34")
            need(v == "back" or os.path.exists(f"{d}/head_worried.png"), t + " worried face")
    for v in PIP_VIEWS:
        d = f"{OUT}/chars/pip/{v}"; rig = json.load(open(f"{d}/rig.json")); parts, m = rig["parts"], rig["meta"]
        scr = [f for f in os.listdir(d) if f.startswith("screen_")]; r = m["height"] / hh
        print(f"pip {v}: height {m['height']} = {r:.3f} x hana ({hh}); body_to_floor {m['body_to_floor']}; screens {len(scr)}")
        need(.40 <= r <= .50, f"pip/{v} height ratio"); need(("screen" in parts) == (v != "back") and len(scr) == (0 if v == "back" else 6), f"pip/{v} screen by view")
        need(sum(1 for n in parts if n.startswith("arm_")) == 4, f"pip/{v} arms 2 joints")
    pj = json.load(open(f"{OUT}/props/props.json")); names = [p[0] for p in PROPS10]
    need(sorted(pj) == sorted(names) and sorted(f for f in os.listdir(f"{OUT}/props") if f.endswith(".png")) == sorted(n + ".png" for n in names), "props = 8 station props")
    need(all(len(set(pj[n]["rot"].values())) >= 2 for n in pj), "prop rot per action")
    if S == 1.0:
        print("hand height / frame (need >= 0.333):", HANDH); need(len(HANDH) == 2 and min(HANDH.values()) >= 1 / 3, "hand insert >= 1/3")
        th = D10.get("thumb", {}); print("thumbnail:", th)
        tp = os.path.normpath(os.path.join(OUT, "..", "delivery", "thumbnail.png"))
        need(os.path.exists(tp) and Image.open(tp).size == (1280, 720) and th.get("raqm") and min(th["fill_vs_stroke"], th["fill_vs_bg_median"]) >= 4.5 and th["margin_ok"], "thumbnail")
    bd = Image.open(f"{OUT}/chars_check.png").convert("RGBA"); W = bd.width; ext = Image.new("RGBA", (W, bd.height + 770), (230, 231, 235, 255)); ext.alpha_composite(bd, (0, 0)); y0 = bd.height
    tmp = Image.new("RGBA", (round(4000 * S), round(800 * S)), (222, 230, 236, 255)); dt = ImageDraw.Draw(tmp); floor = 770; fl = font(round(30 * S))
    items = [("hana", "front", 160, {"head": "worried"}, ("helmet", "pack", "pack_straps")), ("hana", "back", 470, {}, ("pack",)), ("hana", "side", 760, {}, ("helmet", "pack")),
             ("kaito", "q34", 1060, {"head": "worried"}, ("helmet", "pack", "pack_straps")), ("kaito", "back", 1380, {}, ("pack", "helmet")), ("kaito", "side", 1660, {"head": "worried"}, ())]
    for ch, v, x, hd, show in items:
        render(tmp, ch, v, x * S, (floor - st[f"{ch}/{v}"]["pelvis_to_soles"]) * S, pose=STAND[v], hands=hd, show=show)
        dt.text(((x - 90) * S, 6 * S), f"{ch} {v} {'+'.join(show) or 'worried'}", font=fl, fill=(30, 30, 60, 255))
    for i, (v, fc) in enumerate((("front", "happy"), ("q34", "calm"), ("side", "worried"), ("back", None))):
        x = 1950 + i * 240; render(tmp, "pip", v, x * S, (floor - PIPM[v]["body_to_floor"]) * S, pose=PIP_STAND[v], hands={"screen": fc} if fc else {})
        dt.text(((x - 70) * S, 300 * S), f"pip {v}", font=fl, fill=(30, 30, 60, 255))
    for i, fc in enumerate(PIP_FACES):
        hd_ = Image.open(f"{OUT}/chars/pip/front/head.png").convert("RGBA"); hd_.alpha_composite(Image.open(f"{OUT}/chars/pip/front/screen_{fc}.png").convert("RGBA"))
        hd_ = hd_.resize((round(hd_.width * 1.7), round(hd_.height * 1.7)), Image.Resampling.LANCZOS); x_, y_ = round((2950 + (i % 3) * 350) * S), round((40 + (i // 3) * 380) * S)
        tmp.alpha_composite(hd_, (x_, y_)); dt.text((x_ + 10, y_), fc, font=fl, fill=(30, 30, 60, 255))
    dt.line((0, floor * S, tmp.width, floor * S), fill=(120, 120, 140, 255), width=2)
    ext.alpha_composite(tmp.resize((W, round(W * tmp.height / tmp.width)), Image.Resampling.LANCZOS), (0, y0))
    tp = os.path.normpath(os.path.join(OUT, "..", "delivery", "thumbnail.png"))
    if os.path.exists(tp): ext.alpha_composite(Image.open(tp).convert("RGBA").resize((480, 270)), (0, y0 + 492))
    ext.convert("RGB").save(f"{OUT}/chars_check.png")
    print("day10 checks:", "OK" if not fails else "FAIL " + str(fails)); return not fails
_readme9 = readme
def readme(st):
    _readme9(st); p = f"{OUT}/chars/README.md"; L = open(p).read().split("\n")
    L = [l.replace("اليوم 9 (هانا + كايتو، أربع زوايا لكليهما)", "اليوم 10 (هانا + كايتو ببدلات المحطة + الروبوت بيب)").replace("، وفي جذعه حمالتا المريلة متقاطعتين وعقدة الخصر", "") for l in L]
    L = [l for l in L if not any(k in l for k in ("المريلة", "apron", "kaito_face_<calm|smile|wide_shock|angry", "kaito_hands_whisk"))]
    hh, kh = st["hana/front"]["height"], st["kaito/front"]["height"]; pm = PIPM.get("front", {})
    L += ["", "## اليوم 10: بدلات المحطة",
          f"- كايتو بجمبسوت برتقالي ({SUIT['kaito']['suit'][0]}) بكتفين وصدر رمادي داكن، وهانا بجمبسوت تركوازي ({SUIT['hana']['suit'][0]}) بصدر رمادي فاتح. السحّاب وجيب الصدر والحزام والطيّات داخل `torso.png`، والأكمام والساقان بلون البدلة، والحذاء بوت رمادي. حُذفت المريلة من rig.json ومن الملفات.",
          "- `head_worried.png` جديد في side وq34 وfront (حاجبان مرفوعان من الداخل وفم متموّج)، بنفس المقاس والـpivot.", "",
          "### أجزاء تتغير حسب الزاوية", "| الجزء | الأب | z | front | q34 | side | back | يظهر افتراضيًا |", "|---|---|---|---|---|---|---|---|",
          "| `badge` (الشارة الدائرية) | torso | 5.5 | نعم | نعم | نعم، مضغوطة | غير موجود في rig | نعم |",
          "| `helmet` (خوذة زجاج بانعكاس) | head | 8.6 | نعم | نعم | نعم | نعم | لا |",
          "| `pack` (حقيبة ظهر) | torso | 4 / 4 / 6 / 6.5 | خلف الجذع، تظهر قمتا الأسطوانتين | خلف الجذع | فوق الجذع مع حمالة | فوق الجذع | لا |",
          "| `pack_straps` | torso | 5.6 | نعم | نعم | الحمالة داخل pack | لا يوجد | لا، يتبع pack |", "",
          "### الإظهار والإخفاء (للموشن)",
          "- الجزء الذي فيه `\"default\": \"hidden\"` لا يُرسم إلا إذا طلبته اللقطة. `pack` و`pack_straps` لهما `\"group\": \"pack\"`، فأظهرهما معًا.",
          "- `helmet` فيه قائمة `\"hides\"`: عند إظهار الخوذة أخفِ ما فيها (ذيل حصان هانا وخصل قفا كايتو) لأنها لا تخرج من الزجاج.",
          "- `badge` فيه `\"overlay\": true` وغير موجود في back أصلًا، فلا يحتاج شرطًا.",
          "- نفس منطق `render()` في `make_chars.py`:", "```python",
          "show = {\"helmet\", \"pack\", \"pack_straps\"}   # مثال: لقطة على السطح",
          "hid = {h for n in parts if n in show for h in parts[n].get(\"hides\", [])}",
          "for n in sorted(parts, key=lambda n: parts[n][\"z\"]):",
          "    if (parts[n].get(\"default\") == \"hidden\" and n not in show) or n in hid: continue", "```",
          "- props.json: لكل prop مفتاح `rot` بزاوية الدوران لكل فعل (hold/carry/turn/drink...)، بالدرجات وبنفس اصطلاح الـpose. زاوية الـprop في اليد = زاوية اليد + `rot[الفعل]`.", "",
          "## بيب (`pip/<side|q34|front|back>/rig.json`)",
          f"- الطول {pm.get('height')} بكسل = {round(pm.get('height', 0) / hh, 3)} من طول هانا ({hh})، وكايتو {kh}. استعمل scale البشر نفسه في اللوحة: `scale = char_h / {hh}`.",
          f"- الجذر `body` (pivot = مركز الأسطوانة). الموضع: `y_body = floor_y - body_to_floor × scale`، وbody_to_floor = {pm.get('body_to_floor')} (يشمل فجوة تحويم 18). اهتزاز التحويم المقترح ±6 بكسل بدورة 1.2 ث. وهج `hover.png` شفاف تحت 50٪ فلا يدخل في الطول.",
          "- الأجزاء: `hover` (z 4) ابن body؛ `head` (z 8) ابن body؛ `screen` (z 8.5) ابن head بنفس pivot الرأس؛ `antenna` (z 7.5، secondary، تتأخر عن الرأس إطارين إلى أربعة) ابن head؛ `arm_upper_<sd>` ابن body و`arm_lower_<sd>` ابن arm_upper (مفصلا الكتف والكوع). sd = l/r في front/back (يسار/يمين الشاشة) وf/b في side/q34، و`_b` خلف الجسم (z 3/2) وأغمق ×0.85.",
          "- وجوه الشاشة `screen_<calm|happy|worried|error|love|wide_shock>.png` بنفس مقاس الرأس والـpivot؛ التبديل بتغيير `file` لجزء screen. back بلا screen (ظهر الرأس فتحات تهوية).",
          "- الإمساك بالمخلب: `meta.grip_local` = (20, 58) في صورة `arm_lower`؛ ضع grip الـprop عليها. وضع راحة مقترح في front/back: `arm_upper_l=-8, arm_upper_r=8`.",
          "- `beep`: بدّل screen بين الوجه الحالي و`screen_wide_shock` لإطارين، مع وميض على كرة الهوائي.", "",
          "## كلوز-أب اليوم 10 (`media/closeups/`، 1920x1080، مرسومة بدقتها فوق محطة باردة مضبّبة)",
          "- `kaito_face_<calm|smile|wide_shock|worried|big_laugh>.png` و`hana_face_<calm|smile|wide_shock|worried|big_laugh>.png`، ونسخة `_blink` لكل منهما (calm ثم blink ثم calm في 2-3 إطارات).",
          "- `pip_face_<happy|worried|error|love>.png`: رأس بيب وجسمه بتكبير 5.",
          f"- إدراجا اليد: `kaito_hands_wrench.png` (مفتاح يدير برغيًا في لوح شمسي) و`hana_hands_battery.png` (يدان تمسكان خلية الطاقة المضيئة). ارتفاع اليد إلى الإطار مقيسًا: {HANDH} (الشرط 0.333 على الأقل، يفحصه --check).", ""]
    open(p, "w").write("\n".join(L))
# ======================= نهاية اليوم 10 =======================


for ch, cfg in CHARS.items():
    for v in cfg["views"]: build(ch, v)
P, CH, K = PAL["hana"], "hana", 1.0
props()
for _v in PIP_VIEWS: build_pip(_v)
if S == 1.0: closeups(); thumbnail()
P, CH, K = PAL["hana"], "hana", 1.0
bad = joint_check() + pip_joint_check()
print("joint check:", "OK (pivots/attach + 10 faces + 3 hands, all views, opaque discs r=8)" if not bad else bad[:12])
ok = True
if A.check:
    st, ok = check(); ok = check_day10(st) and ok; readme(st)
    if A.stats: json.dump(dict(st=st, bad=bad, scale=S), open(A.stats, "w"), indent=1)
sys.exit(1 if bad or not ok else 0)
