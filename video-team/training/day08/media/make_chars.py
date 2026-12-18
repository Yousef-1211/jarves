#!/usr/bin/env python3
"""اليوم 7 (أ): "هانا" بأربع زوايا + "كايتو" (بائع شاب، شخصية أصلية) بثلاث زوايا + أيدٍ قابلة للتبديل + props.
python3 make_chars.py [--scale 1.0] [--check] [--stats PATH]
مبني على training/day06/media/make_chars.py (نفس صيغة rig.json: file/pivot/parent/attach/z + "meta").
الواجهة: media/chars/<hana|kaito>/<side|q34|front|back>/rig.json (back لهانا فقط).
  side وq34: الوجه نحو يمين الشاشة؛ _f القريبة و_b البعيدة (أفتح من اليوم 6: ذراع x0.85، ساق x0.92).
  front/back: _l/_r = يسار/يمين الشاشة. الزوايا بالدرجات، الموجب = عكس عقارب الساعة على الشاشة.
  الوجوه head_<calm|talk|smile|shock|laugh>.png (back: head.png فقط). الحواجب داخل كل وجه.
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
MOODS = ("calm", "talk", "smile", "shock", "laugh"); HANDS = ("open", "fist", "point")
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
def taper(cx, py, ey, r1, r2, bl=0.0, br=0.0):
    L = ey - py
    def f(c):
        c.move_to(cx - r1, py)
        c.curve_to(cx - r1 - bl, py + .35 * L, cx - r2 - bl * .7, py + .7 * L, cx - r2, ey)
        c.line_to(cx + r2, ey)
        c.curve_to(cx + r2 + br * .7, py + .7 * L, cx + r1 + br, py + .35 * L, cx + r1, py)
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
     shirt=("#F5F2EA", "#DDD6C6", "#C3BBA8"), apron=("#3E9A5B", "#2E7A47", "#1F5A33"), pants=("#424656", "#30333F", "#22242D"),
     shoe=("#F0EFEA", "#CFCDC6", "#A5A39C"), band=("#FBFBF7", "#DCE0E8", "#BFC5D0"), cream="#F3E2B6"),
}
PAL["hana"].update(arm=PAL["hana"]["blazer"], sleeve=PAL["hana"]["blazer"], cuff=PAL["hana"]["shirt"], legu=PAL["hana"]["skin"], legl=PAL["hana"]["skin"])
PAL["kaito"].update(arm=PAL["kaito"]["shirt"], sleeve=PAL["kaito"]["shirt"], cuff=PAL["kaito"]["shirt"], legu=PAL["kaito"]["pants"], legl=PAL["kaito"]["pants"])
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

def happy_eye(c, x, y, rx, ry):
    c.new_path(); c.move_to(x - rx * .95, y + ry * .3); c.curve_to(x - rx * .5, y - ry * .75, x + rx * .5, y - ry * .75, x + rx * .95, y + ry * .3)
    c.set_source_rgb(*INK); c.set_line_width(2.8 * LWK); c.stroke()

def brow(c, ex, ey, rx, ry, o, mood):
    """حاجب مخروطي (رفيع عند الطرف الخارجي، سميك عند الداخلي) بخمس حالات."""
    top = ey - ry * 1.3; a, mm_, b = BROW[mood]; wk = P.get("brow_w", 1.0)
    A_, M_, B_ = (ex + o * rx * 1.05, top + a), (ex, top + mm_), (ex - o * rx * 1.1, top + b)
    pts = [tuple((1 - t) ** 2 * A_[i] + 2 * (1 - t) * t * M_[i] + t * t * B_[i] for i in (0, 1)) for t in [k / 8 for k in range(9)]]
    L1, L2 = [], []
    for i, (x, y) in enumerate(pts):
        j0, j1 = max(i - 1, 0), min(i + 1, 8); dx, dy = pts[j1][0] - pts[j0][0], pts[j1][1] - pts[j0][1]; L = math.hypot(dx, dy) or 1
        w = (.55 + 1.35 * i / 8) * wk * (1.15 if mood == "shock" else 1.0)
        L1.append((x - dy / L * w, y + dx / L * w)); L2.append((x + dy / L * w, y - dx / L * w))
    c.new_path(); poly(L1 + L2[::-1])(c); c.set_source_rgb(*rgb(P["hair"][2])); c.fill()

def mouth(c, v, mood, mx, my):
    D, T = "#5E1F2C", "#DC7482"
    if mood == "blink": mood = "calm"
    if v == "side":
        if mood == "calm": line(c, [(mx + 1, my), (mx - 5, my + 1)], 1.3)
        elif mood == "smile":
            c.new_path(); c.move_to(mx + 1, my); c.curve_to(mx - 2, my + 1.2, mx - 5, my + .5, mx - 7, my - 2.2)
            c.set_source_rgb(*INK); c.set_line_width(1.4 * LWK); c.stroke()
        else:
            h, dd = {"talk": (3.4, 7), "shock": (6, 9), "laugh": (8, 11)}[mood]
            mo = [poly([(mx + 2.5, my - 1.2), (mx - dd, my + (-1.5 if mood == "laugh" else .4)), (mx + 2.5, my + h)])]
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
    if G.get("tail"):
        tail = [smooth(G["tail"])]
        cel(c, tail, hb, hs, hd, rect(-300, 10, 600, 300), rect(-300, 64, 600, 300))
        c.save(); clipto(c, tail); r0 = G["tail"][0]
        for tx, ty in sorted(G["tail"], key=lambda p: p[1])[-4:]: sline(c, r0, (tx, ty), 6, 1.0, hd, k=.85)
        c.restore()
    neck = [poly(G["neck"])]
    cel(c, neck, SK[1], SK[1], SK[2], NONE, poly([(-60, 28), (60, 28), (60, 58), (-60, 50)]), rimit=False)
    for ex, ey in G.get("ears") or []:
        ear = [ell(ex, ey, 6, 9.5)]; sg = 1 if ex < 0 else -1
        cel(c, ear, *SK, rect(-300, -300, ex + 300, 900) if ex < 0 else NONE, rect(-300, ey + 6, 900, 300), lw=1.5, rimit=False)
        line(c, [(ex + 2 * sg, ey - 5), (ex - 2 * sg, ey), (ex + 2 * sg, ey + 5)], 1.1, SK[2])
    sx, sy = G["skull"]
    face = [circ(sx, sy, 42), poly(G["jaw"])]
    blob(c, face, SK[0])
    inside(c, face, SK[1], poly(G["shade"])); inside(c, face, SK[2], poly(G["deep"]), .5)
    hp = [smooth(G["cap"])] + [strand(*s_) for s_ in G["strands"]] + ([band_path(G["band"])] if G.get("band") else [])
    for p in hp: inside(c, face, SK[1], shifted(p, 0, 6), .9)
    rim(c, face)
    if G["ear"]:
        ex, ey = G["ear"]; ear = [ell(ex, ey, 6, 9.5)]
        cel(c, ear, *SK, rect(-300, -300, ex + 300, 900), rect(-300, ey + 6, 900, 300), lw=1.5, rimit=False)
        line(c, [(ex + 2, ey - 5), (ex - 2, ey), (ex + 2, ey + 5)], 1.1, SK[2])
    happy = mood in ("smile", "laugh")
    for bx, by in G["blush"]:
        c.new_path(); ell(bx, by, 7, 3)(c); c.set_source_rgba(*rgb("#F2909A"), .55 if happy else .25); c.fill()
        if happy:
            for k in (-3, 0, 3): line(c, [(bx + k + 1.5, by - 2), (bx + k - 1, by + 2)], .8, "#D86A78", .8)
    if G["nose"]: line(c, G["nose"], 1.3, SK[2])
    for ex, ey, rx, ry, oo in G["eyes"]:
        if mood == "laugh": happy_eye(c, ex, ey, rx, ry)
        elif mood == "blink": closed_eye(c, ex, ey, rx, ry, oo)
        else: anime_eye(c, ex, ey, rx, ry, m, oo, G["gaze"] if GAZE is None else GAZE)
    mouth(c, v, mood, *G["mouth"])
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
    if v == "back": draw_back(c, "tail")
    c.restore(); cv.save(path)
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
    B = P["sleeve"]
    line(c, [(cx - 6, ey - 26), (cx + 3, ey - 14)], 1.2, B[2]); line(c, [(cx + 5, ey - 36), (cx + 8, ey - 24)], 1.0, B[2])
    line(c, [(cx - 3, py + 30), (cx + 1, py + 52)], 1.0, B[2])
def cuff(c, cx, py, ey, shape):
    B = P["sleeve"]
    line(c, [(cx - 4, py + 22), (cx + 4, py + 38)], 1.0, B[2]); line(c, [(cx + 3, py + 48), (cx + 6, py + 60)], 1.0, B[2])
    cel(c, [ell(cx, ey + 4, 8.5, 3.8)], *P["cuff"], rect(-50, ey + 5, 300, 40), NONE, lw=1.2, rimit=False)
def knee(c, cx, py, ey, shape): line(c, [(cx - 4, ey - 3), (cx + 2, ey - 1)], 1.0, P["skin"][2], .7)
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
    cv = Canvas(64, 70); c = cv.c; cx, py = 32, 12; SK = P["skin"]
    sreg, dreg = rect(-9, -9, cx - 3 + 9, 400), rect(-9, -9, cx - 9 + 9, 400)
    if shape == "open":
        fing = sum([tcap(cx + r0, py + 18, cx + tp, py + ty, 2.3, 1.5) for r0, tp, ty in ((-6, -18, 35), (-2, -6, 38), (2, 6, 38), (6, 18, 35))], [])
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
    cv.save(path)
    return (cx, py)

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
    if back: apron_back(c, Ap, sreg, dreg); cv.save(path); return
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
    cv.save(path)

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
    K = 1.0
    (torso_hana if ch == "hana" else torso_kaito)(f"{d}/torso.png", v)
    if v == "back": hp = head_part(f"{d}/head.png", v, None)
    else:
        for mood in MOODS: hp = head_part(f"{d}/head_{mood}.png", v, mood)
        shutil.copyfile(f"{d}/head_calm.png", f"{d}/head.png")
    add("torso", tc(T["pivot"]), None, (0, 0), 5)
    add("head", hp, "torso", tc(T["neck"]), 8)
    Z = {"l": (10, 11, 4, 3), "r": (10, 11, 4, 3), "f": (10, 11, 4, 3), "b": (1, 0, 2, 1)}
    for sd in (("l", "r") if v in ("front", "back") else ("f", "b")):
        th = -1 if sd == "r" else 1
        K = KB_ARM if sd == "b" else 1.0
        aU = limb(f"{d}/arm_upper_{sd}.png", Lm["UARM"], *Lm["au"], P["arm"], *bu["au"], extra=sleeve_up)
        aL = limb(f"{d}/arm_lower_{sd}.png", Lm["FARM"], *Lm["al"], P["arm"], *bu["al"], rw=Lm["al"][0] + 6, hx=6, extra=cuff)
        for shp in HANDS: hpv = hand(f"{d}/hand_{sd}_{shp}.png", shp, th)
        K = KB_LEG.get(v, 1.0) if sd == "b" else 1.0
        lU = limb(f"{d}/leg_upper_{sd}.png", Lm["THIGH"], *Lm["lu"], P["legu"], *bu["lu"], extra=knee if ch == "hana" else crease)
        lL = limb(f"{d}/leg_lower_{sd}.png", Lm["SHIN"], *Lm["ll"], P["legl"], *bu["ll"], rw=Lm["ll"][0] + 3 if v in ("front", "back") else 31,
                  hx=30, extra=sock if ch == "hana" else hem, under=shoe(v))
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
    json.dump(meta, open(f"{d}/props.json", "w"), indent=1, ensure_ascii=False)

def closeups():
    """hana_eyes_<EYES> بمقاس 1920x1080 و3840x2160 (_4k) من draw_head نفسها فوق غروب دافئ."""
    global P, CH, K, LWK, RIMF, GAZE
    P, CH, K = PAL["hana"], "hana", 1.0
    d = os.path.join(OUT, "closeups"); os.makedirs(d, exist_ok=True); Z, CY = 24, 16
    for W_, suf in ((1920, ""), (3840, "_4k")):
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
def finger_gap():
    """أوسع فجوة شفافة (بكسل) بين الأصابع الأربعة لليد المفتوحة عند scale 0.5."""
    global S, P, CH, K
    S0 = S; S = .5; res = {}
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

def render(canvas, ch, v, x, y, flip=False, pose=None, hands=None):
    """hands: {"hand_r": "point"} يبدّل ملف اليد فقط."""
    pose, hands = pose or {}, hands or {}; d = os.path.join(OUT, "chars", ch, v)
    parts = json.load(open(f"{d}/rig.json"))["parts"]; Wd = {}
    def wm(n):
        if n not in Wd:
            p = parts[n]; px, py = p["pivot"]
            base = mm(Tm(x, y), Fm(-1 if flip else 1)) if p["parent"] is None else mm(wm(p["parent"]), Tm(*p["attach"]))
            Wd[n] = mm(base, mm(Rm(pose.get(n, 0)), Tm(-px, -py)))
        return Wd[n]
    for n in sorted(parts, key=lambda n: parts[n]["z"]):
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
    FG = finger_gap(); print("finger gap px @0.5:", FG); ok = ok and min(FG.values()) >= 2
    W, H = 2400, 3140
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
            else: tiles += [(f"{OUT}/chars/{ch}/{v}/head_{m}.png", f"{ch} {v} {m}") for m in MOODS]
    for i, (fp, lab) in enumerate(tiles):
        tx, ty = (i % 12) * 200, y0 + (i // 12) * 200
        dr.rectangle((tx + 4, ty + 4, tx + 196, ty + 196), fill=(212, 215, 222, 255))
        im = Image.open(fp).convert("RGBA"); im = im.crop(im.getbbox()); im.thumbnail((180, 160))
        board.alpha_composite(im, (tx + (200 - im.width) // 2, ty + 32 + (160 - im.height) // 2))
        dr.text((tx + 10, ty + 6), lab, font=fs_, fill=(40, 40, 60, 255))
    y1, hx = 2290, 0
    for ch in ("hana", "kaito"):
        for shp in HANDS:
            dr.rectangle((hx + 4, y1 + 4, hx + 196, y1 + 296), fill=(212, 215, 222, 255))
            im = Image.open(f"{OUT}/chars/{ch}/front/hand_r_{shp}.png").convert("RGBA"); k3 = 3 / S
            im = im.resize((round(im.width * k3), round(im.height * k3)), Image.Resampling.LANCZOS)
            board.alpha_composite(im, (hx + (200 - im.width) // 2, y1 + 50))
            dr.text((hx + 10, y1 + 8), f"{ch} hand {shp} (x3)", font=fs_, fill=(40, 40, 60, 255)); hx += 200
    pj = json.load(open(f"{OUT}/props/props.json")); y1 = 2600
    for j, (nm, meta) in enumerate(pj.items()):
        px = j * 300
        dr.rectangle((px + 4, y1 + 4, px + 296, y1 + 296), fill=(212, 215, 222, 255))
        im = Image.open(f"{OUT}/props/{meta['file']}").convert("RGBA"); w0 = im.width
        if im.width < 135: im = im.resize((im.width * 2, im.height * 2), Image.Resampling.LANCZOS)
        im.thumbnail((270, 240)); r = im.width / w0
        ox, oy = px + (300 - im.width) // 2, y1 + 44 + (240 - im.height) // 2
        board.alpha_composite(im, (ox, oy))
        gx, gy = ox + meta["grip"][0] * r, oy + meta["grip"][1] * r
        dr.ellipse((gx - 6, gy - 6, gx + 6, gy + 6), outline=(0, 150, 210, 255), width=3)
        dr.text((px + 10, y1 + 8), f"{nm} (o = grip)", font=fs_, fill=(40, 40, 60, 255))
    for i, nm in enumerate(EYES):
        fp = f"{OUT}/closeups/hana_eyes_{nm}.png"
        if not os.path.exists(fp): continue
        im = Image.open(fp).convert("RGBA").resize((320, 180), Image.Resampling.LANCZOS)
        board.alpha_composite(im, (i * 340 + 8, 2948)); dr.text((i * 340 + 10, 2922), f"hana_eyes_{nm}", font=fs_, fill=(40, 40, 60, 255))
    board.convert("RGB").save(f"{OUT}/chars_check.png"); print("check ->", f"{OUT}/chars_check.png")
    return st, ok

def readme(st):
    pj = json.load(open(f"{OUT}/props/props.json"))
    L = ["# الشخصيات - اليوم 8 (هانا + كايتو، أربع زوايا لكليهما)", "",
         "كلها مرسومة محليًا بـ `media/make_chars.py` (cairocffi، صرف 0). إعادة التوليد بأي مقياس: `python3 make_chars.py --scale 1.0 --check`.", "",
         "## اصطلاح الزوايا",
         "- المجلدات: `hana/<side|q34|front|back>/` و`kaito/<side|q34|front|back>/`، وفي كل منها `rig.json` بنفس صيغة اليوم 6 (`file/pivot/parent/attach/z` + `meta`).",
         "- `side` و`q34`: الوجه نحو **يمين الشاشة**؛ للنظر يسارًا اقلب الجذر أفقيًا (flip). الأطراف `_f` القريبة (فوق الجذع) و`_b` البعيدة (خلفه، ألوانها ×0.85 للذراع و×0.92 للساق في q34).",
         "- `front` و`back`: الأطراف `_l`/`_r` = يسار/يمين **الشاشة** لا يسار الشخصية. `back` لكليهما وبلا وجوه: `head.png` (هانا: خصلات عند النقرة + ذيل حصان؛ كايتو: 6 خصل ناعمة عند النقرة + العصابة وعقدتها، وفي جذعه حمالتا المريلة متقاطعتين وعقدة الخصر).",
         "- زوايا الـpose بالدرجات حول pivot كل جزء، الموجب = عكس عقارب الساعة على الشاشة (الطرف المتدلي يتحرك نحو اليمين). الأكبر `z` فوق، وقد تكون كسرية (اليد = z الساعد − 0.5).",
         "- الوجوه: `head_<calm|talk|smile|shock|laugh>.png` بنفس المقاس والـpivot، و`head.png` = calm. الحواجب مرسومة داخل كل وجه (talk مرفوعة قليلًا، shock عالية وسميكة، laugh مرفوعة من الداخل مع عينين مغمضتين).", "",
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
    open(f"{OUT}/chars/README.md", "w").write("\n".join(L))

for ch, cfg in CHARS.items():
    for v in cfg["views"]: build(ch, v)
P, CH, K = PAL["hana"], "hana", 1.0
props()
if S == 1.0: closeups()
P, CH, K = PAL["hana"], "hana", 1.0
bad = joint_check()
print("joint check:", "OK (pivots/attach + 5 faces + 3 hands, all views, opaque discs r=8)" if not bad else bad[:12])
ok = True
if A.check:
    st, ok = check(); readme(st)
    if A.stats: json.dump(dict(st=st, bad=bad, scale=S), open(A.stats, "w"), indent=1)
sys.exit(1 if bad or not ok else 0)
