#!/usr/bin/env python3
"""اليوم 4: أجزاء cut-out لشخصيتي أكاي وآوي + rig.json + خلفيات بارالاكس (رسم متجهي cairocffi).
python3 make_chars.py [--scale 1.0] [--check]
--scale 1.0 = مواصفات الواجهة (شخصية ~550px على لوحة 1080p)، 2.0 = 4K (كل القيم بما فيها rig تُضرب).
--check يرسم لوحة الفحص chars_check.png (وقوف + ضربة بذراع 60°) فوق الخلفية.
اصطلاح الزوايا: درجات، الموجب = عكس عقارب الساعة على الشاشة (مثل PIL rotate)؛ للشخصية الناظرة يمينًا
الموجب على الذراع = رفعها للأمام. الأجزاء في وضع الراحة: الأطراف متدلية للأسفل، السيف أفقي للأمام."""
import argparse, json, math, os, random, sys
import cairocffi as cairo

ap = argparse.ArgumentParser()
ap.add_argument("--scale", type=float, default=1.0)
ap.add_argument("--out", default=os.path.dirname(os.path.abspath(__file__)))
ap.add_argument("--check", action="store_true")
A = ap.parse_args()
S, OUT = A.scale, A.out
INK = (0x1E / 255, 0x14 / 255, 0x20 / 255)
LW = 6      # سماكة الخط المحيطي الظاهرة
K = 1.0     # تعتيم الأطراف الخلفية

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

def blob(c, paths, color, lw=LW):
    """خط محيطي داكن تحت التعبئة: كل القطع تُحدَّد أولًا ثم تُملأ، فيتحد الشكل بلا خطوط داخلية."""
    for p in paths:
        c.new_path(); p(c); c.set_source_rgb(*INK); c.set_line_width(2 * lw); c.stroke_preserve(); c.fill()
    c.set_source_rgb(*rgb(color))
    for p in paths:
        c.new_path(); p(c); c.fill()

def inside(c, paths, color, region, alpha=1.0):
    """يلوّن region مقصوصًا داخل الشكل (الظل الواحد) دون لمس الخط المحيطي."""
    for p in paths:
        c.save(); c.new_path(); p(c); c.clip(); c.new_path(); region(c)
        c.set_source_rgba(*rgb(color), alpha); c.fill(); c.restore()

def line(c, pts, w, color=None):
    c.new_path(); c.move_to(*pts[0])
    for p in pts[1:]: c.line_to(*p)
    c.set_source_rgb(*(rgb(color) if color else INK)); c.set_line_width(w); c.stroke()

CH = {
    "akai": dict(main="#D7263D", shd="#9E1B2F", pants="#3D3247", pshd="#2A2233", obi="#E9B949", collar="#F3E6C8", wrap="#8E1B2B"),
    "aoi": dict(main="#2F6FC0", shd="#1F4E8C", pants="#CBD2DC", pshd="#A2ACBA", obi="#1B2A44", collar="#EEF1F5", wrap="#1F4F8A"),
}
SKIN, SKIN_S = "#F3C9A1", "#D9A27B"
HAIR, HAIR_S = "#3A2B45", "#261C2F"
STEEL, STEEL_S, GOLD = "#E3EAF1", "#9FB0C2", "#E0B040"
SOCK, SOCK_S = "#F1EBDD", "#CFC6B2"
STRAW, STRAW_S, STRAW_L = "#E2B45E", "#B98A3C", "#A8792E"

def limb(path, length, r1, r2, color, shd, rw=None, hx=0, extra=None, under=None):
    """طرف متدلٍّ للأسفل: pivot = مركز دائرة المفصل العلوية، end = مركز الدائرة السفلية (نقطة ربط الابن)."""
    pad = LW + 6; R = rw or max(r1, r2)
    w, h = 2 * R + 2 * pad, length + r1 + r2 + 2 * pad + hx
    cx, py = R + pad, pad + r1; ey = py + length
    cv = Canvas(w, h); c = cv.c
    if under: under(c, cx, py, ey)
    shape = [circ(cx, py, r1), circ(cx, ey, r2), poly([(cx - r1, py), (cx + r1, py), (cx + r2, ey), (cx - r2, ey)])]
    blob(c, shape, color)
    inside(c, shape, shd, rect(0, 0, cx - 0.35 * max(r1, r2), h))
    if extra: extra(c, cx, py, ey)
    cv.save(path)
    return (cx, py), (cx, ey)

def arm_lower_extra(p):
    def f(c, cx, py, ey):
        sl = [circ(cx, py, 23)]; blob(c, sl, p["main"]); inside(c, sl, p["shd"], rect(0, 0, cx - 8, 400))
        hd = [circ(cx, ey, 19)]; blob(c, hd, SKIN); inside(c, hd, SKIN_S, rect(0, 0, cx - 7, 400))
    return f

def foot_under(p):
    def f(c, cx, py, ey):
        ft = [ell(cx + 14, ey + 14, 30, 13)]; blob(c, ft, SOCK); inside(c, ft, SOCK_S, rect(0, ey + 17, 400, 40))
        line(c, [(cx + 22, ey + 6), (cx + 34, ey + 12)], 4, p["main"])
    return f

def torso(path, p):
    cv = Canvas(200, 250); c = cv.c
    body = [poly([(54, 50), (146, 50), (158, 122), (148, 214), (52, 214), (42, 122)])]
    blob(c, body, p["main"])
    inside(c, body, p["shd"], rect(0, 0, 72, 250))
    inside(c, body, p["pants"], rect(0, 172, 200, 80))
    inside(c, body, p["pshd"], rect(0, 172, 72, 80))
    inside(c, body, p["obi"], rect(0, 150, 200, 22))
    c.save(); c.new_path(); body[0](c); c.clip()
    line(c, [(30, 150), (170, 150)], 4); line(c, [(30, 172), (170, 172)], 4); line(c, [(124, 52), (96, 150)], 4)
    c.restore()
    blob(c, [poly([(84, 50), (124, 50), (110, 104)])], p["collar"], lw=3)
    cv.save(path)
    return {"pivot": (100, 200), "neck": (100, 56), "sh_f": (114, 80), "sh_b": (86, 80), "hip_f": (118, 192), "hip_b": (82, 192)}

def head_base(c, cx, cy, r):
    hd = circ(cx, cy, r); blob(c, [hd], SKIN)
    c.save(); c.new_path(); hd(c); c.clip(); c.set_source_rgb(*rgb(SKIN_S)); c.paint()
    c.new_path(); circ(cx + 12, cy - 14, r - 1)(c); c.set_source_rgb(*rgb(SKIN)); c.fill(); c.restore()

def eye(c, x, y, rx, ry, lid=False):
    e = ell(x, y, rx, ry); blob(c, [e], "#FFFFFF", lw=4)
    c.save(); c.new_path(); e(c); c.clip()
    c.new_path(); circ(x + 4, y + 3, 7.5)(c); c.set_source_rgb(*INK); c.fill()
    c.new_path(); circ(x + 6.5, y - 0.5, 2.6)(c); c.set_source_rgb(1, 1, 1); c.fill()
    if lid:
        c.new_path(); c.rectangle(x - rx - 2, y - ry - 2, 2 * rx + 4, ry - 2); c.set_source_rgb(*rgb(SKIN_S)); c.fill()
    c.restore()
    if lid: line(c, [(x - rx - 2, y - 4), (x + rx + 2, y - 4)], 5)

def head_akai(path, p):
    cx, cy, r = 185, 175, 92
    cv = Canvas(320, 290); c = cv.c
    P = lambda a, R: (cx + R * math.cos(math.radians(a)), cy - R * math.sin(math.radians(a)))
    bx, by = cx - r + 6, cy - 22
    tails = [poly([(bx, by - 8), (bx - 80, by - 40), (bx - 66, by - 12), (bx, by + 4)]),
             poly([(bx, by), (bx - 70, by + 24), (bx - 52, by + 40), (bx + 2, by + 12)])]
    blob(c, tails, p["main"]); inside(c, tails, p["shd"], rect(0, by + 2, 400, 100))
    head_base(c, cx, cy, r)
    outer = [P(a, r + (24 if i % 2 else 2)) for i, a in enumerate(range(215, 34, -15))]
    inner = [(cx + .45 * r, cy - .5 * r), (cx + .15 * r, cy - .36 * r), (cx - .1 * r, cy - .45 * r),
             (cx - .25 * r, cy - .1 * r), (cx - .38 * r, cy + .3 * r), (cx - .6 * r, cy + .62 * r)]
    hair = [poly(outer + inner)]
    blob(c, hair, HAIR); inside(c, hair, HAIR_S, rect(0, 0, cx - .45 * r, 400))
    c.save(); c.new_path(); circ(cx, cy, r + 6)(c); c.clip()
    for w, col in ((34, None), (22, p["main"])):
        c.new_path(); c.move_to(cx - r - 12, cy - 18)
        c.curve_to(cx - .4 * r, cy - .62 * r, cx + .4 * r, cy - .62 * r, cx + r + 12, cy - .3 * r)
        c.set_source_rgb(*(rgb(col) if col else INK)); c.set_line_width(w); c.stroke()
    c.restore()
    blob(c, [circ(bx, by, 13)], p["main"])
    blob(c, [circ(cx - .22 * r, cy + .12 * r, 15)], SKIN, lw=4)
    e1, e2 = (cx + .30 * r, cy + .12 * r), (cx + .70 * r, cy + .10 * r)
    eye(c, *e1, 13, 18); eye(c, *e2, 10, 17)
    line(c, [(e1[0] - 16, e1[1] - 34), (e1[0] + 13, e1[1] - 23)], 8)
    line(c, [(e2[0] - 9, e2[1] - 23), (e2[0] + 12, e2[1] - 31)], 8)
    mx, my = cx + .52 * r, cy + .55 * r
    c.new_path(); c.move_to(mx - 12, my + 4); c.curve_to(mx - 4, my - 3, mx + 4, my - 3, mx + 12, my + 4)
    c.set_source_rgb(*INK); c.set_line_width(4); c.stroke()
    cv.save(path)
    return (cx - 6, cy + 80)

def head_aoi(path, p):
    cx, cy, r = 180, 205, 92
    cv = Canvas(362, 310); c = cv.c
    head_base(c, cx, cy, r)
    hd = circ(cx, cy, r)
    c.save(); c.new_path(); hd(c); c.clip()
    c.new_path(); poly([(cx - r - 12, cy - r - 12), (cx - .2 * r, cy - r - 12), (cx - .32 * r, cy + .05 * r), (cx - .55 * r, cy + .6 * r),
                        (cx - .3 * r, cy + r + 12), (cx - r - 12, cy + r + 12)])(c)
    c.set_source_rgb(*rgb(HAIR)); c.fill_preserve(); c.set_source_rgb(*INK); c.set_line_width(8); c.stroke()
    c.new_path(); c.rectangle(cx - .3 * r, cy - r, 2 * r, r * .97); c.set_source_rgb(*rgb(SKIN_S)); c.fill()
    c.restore()
    blob(c, [circ(cx - .22 * r, cy + .2 * r, 15)], SKIN, lw=4)
    eye(c, cx + .32 * r, cy + .22 * r, 13, 15, lid=True); eye(c, cx + .70 * r, cy + .20 * r, 10, 14, lid=True)
    line(c, [(cx + .48 * r, cy + .6 * r), (cx + .66 * r, cy + .57 * r)], 4)
    ax, ay, by = cx + 6, cy - r - 60, cy - .1 * r
    L, Rt = (cx - r - 76, by), (cx + r + 76, by)
    def hat(c):
        c.move_to(ax, ay); c.line_to(*Rt); c.curve_to(cx + .5 * r, by + 26, cx - .5 * r, by + 26, *L); c.close_path()
    blob(c, [hat], STRAW)
    inside(c, [hat], STRAW_S, poly([(ax, ay), (ax - 40, by + 40), (0, by + 40), (0, ay)]))
    c.save(); c.new_path(); hat(c); c.clip()
    for t in (-.62, -.3, .05, .38, .7): line(c, [(ax, ay), (cx + t * (r + 76), by + 22)], 3, STRAW_L)
    c.new_path(); c.rectangle(0, ay + 40, 400, 14); c.set_source_rgb(*rgb(p["main"])); c.fill()
    c.new_path(); c.rectangle(0, ay + 40, ax - 22, 14); c.set_source_rgb(*rgb(p["shd"])); c.fill()
    line(c, [(0, ay + 40), (400, ay + 40)], 4); line(c, [(0, ay + 54), (400, ay + 54)], 4)
    c.restore()
    cv.save(path)
    return (cx - 6, cy + 80)

def sword(path, p):
    cv = Canvas(430, 80); c = cv.c; gx, gy = 55, 40
    off = lambda t: -12 * t * t
    x0, x1, N = 116, 396, 16
    X = lambda i: x0 + (x1 - x0) * i / N
    top = [(X(i), gy - 7 + off(i / N)) for i in range(N + 1)]
    bot = [(X(i), gy + 7 + off(i / N)) for i in reversed(range(N + 1))]
    blade = [poly(top + [(x1 + 20, gy - 5 + off(1))] + bot)]
    blob(c, blade, STEEL, lw=5)
    inside(c, blade, STEEL_S, poly([(X(i), gy + 1 + off(i / N)) for i in range(N + 1)] + [(x1 + 20, gy - 3 + off(1))] + bot))
    blob(c, [ell(108, gy, 9, 24)], GOLD, lw=5)
    hd = [circ(18, gy, 10), poly([(18, gy - 10), (100, gy - 10), (100, gy + 10), (18, gy + 10)])]
    blob(c, hd, p["wrap"], lw=5)
    for x in range(26, 96, 13):
        c.new_path(); poly([(x, gy), (x + 5, gy - 6), (x + 10, gy), (x + 5, gy + 6)])(c); c.set_source_rgb(*rgb("#E9D9B0")); c.fill()
    blob(c, [ell(9, gy, 6, 11)], GOLD, lw=4)
    cv.save(path)
    return (gx, gy)

def build(name):
    global K
    p = CH[name]; d = os.path.join(OUT, "chars", name); parts = {}
    sc = lambda v: [round(v[0] * S, 2), round(v[1] * S, 2)]
    def add(part, pivot, parent, attach, z):
        parts[part] = {"file": part + ".png", "pivot": sc(pivot), "parent": parent, "attach": sc(attach), "z": z}
    K = 1.0
    t = torso(f"{d}/torso.png", p)
    hp = (head_akai if name == "akai" else head_aoi)(f"{d}/head.png", p)
    sp = sword(f"{d}/sword.png", p)
    e = {}
    for sd in "fb":
        K = 1.0 if sd == "f" else 0.78
        e["aU" + sd] = limb(f"{d}/arm_upper_{sd}.png", 66, 25, 22, p["main"], p["shd"])
        e["aL" + sd] = limb(f"{d}/arm_lower_{sd}.png", 66, 14, 13, SKIN, SKIN_S, rw=23, hx=10, extra=arm_lower_extra(p))
        e["lU" + sd] = limb(f"{d}/leg_upper_{sd}.png", 78, 30, 27, p["pants"], p["pshd"])
        e["lL" + sd] = limb(f"{d}/leg_lower_{sd}.png", 80, 27, 20, p["pants"], p["pshd"], rw=50, hx=36, under=foot_under(p))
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

def backgrounds():
    W, H = 2880, 1080; d = os.path.join(OUT, "bg"); rnd = random.Random(4)
    cv = Canvas(W, H); c = cv.c
    g = cairo.LinearGradient(0, 0, 0, H)
    for o, h in ((0, "#2B1A4F"), (.38, "#6E2F72"), (.6, "#C9486A"), (.78, "#F08A3E"), (1, "#FFC46B")): g.add_color_stop_rgb(o, *rgb(h))
    c.set_source(g); c.paint()
    sx, sy = 1700, 470
    rg = cairo.RadialGradient(sx, sy, 110, sx, sy, 560); rg.add_color_stop_rgba(0, 1, .86, .6, .5); rg.add_color_stop_rgba(1, 1, .7, .4, 0)
    c.set_source(rg); c.paint()
    c.new_path(); circ(sx, sy, 125)(c); c.set_source_rgb(*rgb("#FFE7A8")); c.fill()
    for x, y, Ln, t in [(260, 250, 520, 30), (760, 330, 380, 24), (1250, 200, 600, 28), (1950, 290, 460, 26), (2330, 180, 520, 30), (1480, 420, 440, 20), (2480, 420, 300, 18)]:
        line(c, [(x + 10, y + 12), (x + Ln - 10, y + 12)], 2 * t, "#A94E7E")
        line(c, [(x + Ln * .2, y - t * .8), (x + Ln * .55, y - t * .8)], 1.6 * t, "#E48AA6")
        line(c, [(x, y), (x + Ln, y)], 2 * t, "#E48AA6")
    cv.save(f"{d}/sky.png")
    cv = Canvas(W, H); c = cv.c
    for base, amp, col, shd, cap, step in ((560, 120, "#8E5288", "#6E3C6C", True, 260), (690, 90, "#5A3562", "#432849", False, 200)):
        pts = []
        for i, x in enumerate(range(-200, W + 400, step)):
            y = base - amp * rnd.uniform(.6, 1.2) if i % 2 == 0 else base + amp * rnd.uniform(0, .45)
            pts.append((x + rnd.randint(-50, 50), y))
        mp = poly(pts + [(W + 400, H), (-200, H)])
        c.new_path(); mp(c); c.set_source_rgb(*rgb(col)); c.fill()
        c.save(); c.new_path(); mp(c); c.clip()
        for i in range(2, len(pts) - 1, 2):
            (px_, py_), (vx, vy) = pts[i], pts[i - 1]
            c.new_path(); poly([(px_, py_), (vx, vy), (px_ - (px_ - vx) * .15, H)])(c); c.set_source_rgb(*rgb(shd)); c.fill()
            if cap and py_ < base - amp * .75:
                c.new_path(); poly([(px_, py_ - 2), (px_ + 40, py_ + 50), (px_ + 20, py_ + 40), (px_ + 4, py_ + 56), (px_ - 14, py_ + 42), (px_ - 36, py_ + 52)])(c)
                c.set_source_rgb(*rgb("#F2BFCB")); c.fill()
        if cap:
            mg = cairo.LinearGradient(0, base - 40, 0, base + 170); mg.add_color_stop_rgba(0, .95, .6, .45, 0); mg.add_color_stop_rgba(1, .95, .6, .45, .6)
            c.set_source(mg); c.paint()
        c.restore()
    cv.save(f"{d}/mountains.png")
    cv = Canvas(W, H); c = cv.c
    top = [(x, 770 + 16 * math.sin(x / 310) + 8 * math.sin(x / 97 + 1)) for x in range(0, W + 1, 20)]
    gp = poly(top + [(W, H), (0, H)])
    c.new_path(); gp(c); c.set_source_rgb(*rgb("#6F8A3B")); c.fill()
    c.save(); c.new_path(); gp(c); c.clip()
    for _ in range(16):
        c.new_path(); ell(rnd.uniform(0, W), rnd.uniform(900, 1100), rnd.uniform(200, 420), rnd.uniform(30, 60))(c); c.set_source_rgb(*rgb("#58712F")); c.fill()
    line(c, top, 10, "#A9A84A")
    c.restore()
    for _ in range(120):
        x, y = rnd.uniform(0, W), rnd.uniform(800, 1075); s = .6 + (y - 800) / 275
        for k in (-2, -1, 0, 1, 2):
            bx_ = x + k * 5 * s; hgt = (26 + rnd.uniform(0, 14)) * s * (1 - abs(k) * .2)
            c.new_path(); poly([(bx_ - 3 * s, y), (bx_ + k * 6 * s + rnd.uniform(-3, 3), y - hgt), (bx_ + 3 * s, y)])(c)
            c.set_source_rgb(*rgb("#46622B")); c.fill()
    for _ in range(55):
        x, y = rnd.uniform(0, W), rnd.uniform(790, 1075); s = .7 + (y - 790) / 285
        c.new_path(); ell(x, y, 7 * s, 3.8 * s, rnd.uniform(0, 180))(c); c.set_source_rgb(*rgb(rnd.choice(["#F7B5C8", "#F2A0BA", "#FBD3DE"]))); c.fill()
    cv.save(f"{d}/ground.png")

# ---------- الفحص: تركيب الهيكل من rig.json (نفس منطق المحرّك المتوقع) ----------
from PIL import Image, ImageDraw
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
    return bad

STAND = {"arm_upper_f": 15, "arm_lower_f": 25, "arm_upper_b": 5}
STRIKE = {"torso": -8, "head": 6, "arm_upper_f": 60, "arm_lower_f": 30, "sword": -50, "arm_upper_b": 50, "arm_lower_b": 35,
          "leg_upper_f": 43, "leg_lower_f": -38, "leg_upper_b": -22, "leg_lower_b": -12}

def check():
    W, H = round(1920 * S), round(1080 * S); x0 = round(480 * S)
    feet = {}
    for n in CH:
        tmp = Image.new("RGBA", (round(1200 * S), round(1100 * S))); render(tmp, n, 600 * S, 650 * S)
        b = tmp.getbbox(); feet[n] = b[3] - 650 * S
        print(f"{n}: height {(b[3] - b[1]) / S:.0f}px@1080p, feet = hip + {feet[n] / S:.0f}, width {(b[2] - b[0]) / S:.0f}")
    cv = Image.new("RGBA", (W, H))
    for L in ("sky", "mountains", "ground"):
        cv.alpha_composite(Image.open(f"{OUT}/bg/{L}.png").convert("RGBA").crop((x0, 0, x0 + W, H)))
    G = 965 * S
    render(cv, "akai", 300 * S, G - feet["akai"], pose=STAND)
    render(cv, "akai", 720 * S, G - feet["akai"] + 18 * S, pose=STRIKE, dots=True)
    render(cv, "aoi", 1200 * S, G - feet["aoi"] + 18 * S, flip=True, pose=STRIKE, dots=True)
    render(cv, "aoi", 1620 * S, G - feet["aoi"], flip=True, pose=STAND)
    cv.convert("RGB").save(f"{OUT}/chars_check.png"); print("check ->", f"{OUT}/chars_check.png")

for n in CH: build(n)
backgrounds()
bad = joint_check()
print("joint check:", "OK (all pivots/attach inside opaque joint discs r=8)" if not bad else bad[:12])
if A.check: check()
sys.exit(1 if bad else 0)
