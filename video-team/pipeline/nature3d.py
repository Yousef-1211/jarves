#!/usr/bin/env python3
"""nature3d.py - لوحات طبيعة ثلاثية الأبعاد بأسلوب أنمي: درب غابة وشاطئ عند الغروب، والدرب نفسه وقت الشفق.

Cycles CPU بمواد toon ذاتية الإضاءة (ثلاث درجات: ظل / ضوء / حافة ذهبية) + خطوط Freestyle.
البحر وحده فيه لمعان حقيقي (Glossy + مصباح شمس) فيظهر عمود انعكاس الشمس صحيحًا لكل كاميرا.
السماء تدرج برتقالي-وردي-بنفسجي + توهج وقرص شمس، غيوم كتلية مضاءة من الأسفل (بلا خطوط).
الأرض والرمل نسيج Pillow: بقع ضوء بين الأشجار، ظلال طويلة، خط شاطئ متموج وزبد وخطوط موج.
بعد التصيير: أشعة شمس مائلة بإسقاط الكاميرا الحقيقي (طبقة screen)، توهج حول الشمس، bloom، vignette.

  python3 video-team/pipeline/nature3d.py --out <dir> [--plates all|a,b] [--no-dolly] [--jobs 4] [--sheet check.png]
الناتج: <plate>.png 1920x1080، beach_wide_4k.png وrock_4k.png 3840x2160 (نفس الكاميرا)، beach_dolly/0001..0150.png
+ beach_dolly.mp4، layout.json وrender_timing.json (بالدمج: تشغيل جزئي لا يمحو بقية اللوحات).
layout: floor_y وchar_h بإسقاط القدم ونقطة على 1.6م بالكاميرا الحقيقية؛ يُبحث عن أبعد موضع وقوف يحقق want.
"""
import argparse, json, math, os, random, shutil, subprocess, sys, time
from pathlib import Path
from PIL import Image, ImageDraw, ImageFilter, ImageChops, ImageFont

ap = argparse.ArgumentParser()
ap.add_argument("--out", required=True)
ap.add_argument("--plates", default="all")
ap.add_argument("--no-dolly", action="store_true")
ap.add_argument("--samples", type=int, default=16)
ap.add_argument("--dolly-samples", type=int, default=10)
ap.add_argument("--dolly-fps", default="15", choices=["15", "30"])
ap.add_argument("--line", type=float, default=1.7)
ap.add_argument("--jobs", type=int, default=4)
ap.add_argument("--threads", type=int, default=0)
ap.add_argument("--sheet", default="")
ap.add_argument("--worker", action="store_true")
ap.add_argument("--tasks-file", default="")
ap.add_argument("--index", type=int, default=0)
A = ap.parse_args()
OUT = Path(A.out).resolve(); OUT.mkdir(parents=True, exist_ok=True)
TEX = OUT / "_tex"; TEX.mkdir(exist_ok=True)
DD = OUT / "beach_dolly"

import bpy, bmesh  # noqa: E402
from mathutils import Vector, noise  # noqa: E402
from bpy_extras.object_utils import world_to_camera_view  # noqa: E402

W0, H0 = 1920, 1080
sc = bpy.context.scene
COL = sc.collection
NOFS = bpy.data.collections.new("nofs"); COL.children.link(NOFS)
ST = {"key": None, "group": None, "mode": None, "rays": [], "cams": {}, "dcam": None, "build_s": 0.0, "ls": None}
_M = {}


def norm(*v):
    return Vector(v).normalized()


def hex3(h):
    h = h.lstrip("#"); return tuple(int(h[i:i + 2], 16) / 255 for i in (0, 2, 4))


def hexi(h):
    return tuple(int(round(c * 255)) for c in hex3(h))


def C(v):
    return hex3(v) if isinstance(v, str) else tuple(v)


def lin(rgb):
    return tuple((c / 12.92) if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in (min(1, max(0, x)) for x in rgb))


def mul(rgb, t):
    return tuple(min(1.0, a * b) for a, b in zip(rgb, t))


SUN = {"forest": norm(-0.75, 0.55, 0.30), "beach": norm(0.22, 1.0, 0.07)}
LTOON = {("forest", "sunset"): norm(-0.75, 0.55, 0.45), ("beach", "sunset"): norm(0.35, 0.8, 0.5),
         ("forest", "dusk"): norm(-0.3, 0.4, 0.85)}
LCLOUD = {("forest", "sunset"): norm(-0.75, 0.55, -0.2), ("beach", "sunset"): norm(0.22, 1.0, -0.3),
          ("forest", "dusk"): norm(-0.75, 0.55, -0.4)}
MODES = {"sunset": dict(lit=(1.05, 0.92, 0.74), sh=(0.62, 0.55, 0.76), hi=(1.35, 1.12, 0.72), line="#3A2634"),
         "dusk": dict(lit=(0.52, 0.58, 0.90), sh=(0.30, 0.31, 0.55), hi=(0.64, 0.68, 1.0), line="#181834")}
SKY = {("forest", "sunset"): [(0, "#FFD9A0"), (0.06, "#FFB585"), (0.16, "#F49393"), (0.32, "#B877A8"), (0.6, "#6C64AE"), (1, "#3B4790")],
       ("beach", "sunset"): [(0, "#FFE2A6"), (0.025, "#FFBE83"), (0.07, "#F99A8E"), (0.17, "#D07AA2"), (0.34, "#8D66AC"),
                             (0.62, "#4C4F98"), (1, "#2D3672")],
       ("forest", "dusk"): [(0, "#E3A3B0"), (0.07, "#B08CC0"), (0.2, "#7470B8"), (0.45, "#41488F"), (1, "#1C2252")]}
# (اتجاه التوهج، لون خطي، أس1، شدة1، أس2، شدة2، قرص)
GLOW = {("forest", "sunset"): (SUN["forest"], (1.0, 0.62, 0.32), 24, 0.75, 5, 0.25, 2.0),
        ("beach", "sunset"): (SUN["beach"], (1.0, 0.60, 0.28), 28, 0.9, 4, 0.35, 3.0),
        ("forest", "dusk"): (norm(-0.75, 0.55, -0.06), (0.55, 0.30, 0.45), 6, 0.30, 2, 0.1, 0.0)}
CLOUD_ST = {"sunset": [(0, (0.55, 0.46, 0.70)), (0.10, (0.92, 0.58, 0.64)), (0.32, (1.0, 0.72, 0.50)), (0.6, (1.0, 0.88, 0.64))],
            "dusk": [(0, (0.30, 0.28, 0.50)), (0.12, (0.55, 0.42, 0.62)), (0.4, (0.80, 0.55, 0.66))]}
FAR_ST = {"sunset": [(0, (0.40, 0.38, 0.50)), (0.1, (0.55, 0.50, 0.54))], "dusk": [(0, (0.17, 0.19, 0.33)), (0.1, (0.24, 0.26, 0.42))]}
TREE_PAL = ["#5E9A4E", "#4E8C4C", "#6FA457", "#7DA24A"]

PLATES = {
    "forest_wide": dict(group="forest", mode="sunset", loc=(0.3, -6.0, 1.8), tgt=(0.6, 30, 1.2), lens=20, want=400,
                        note="wide establishing on the path, slanted sun rays from the left"),
    "forest_eye": dict(group="forest", mode="sunset", loc=(-0.6, 2.0, 1.55), tgt=(0.8, 30, 1.5), lens=30, want=460, note="eye level on the path"),
    "forest_low": dict(group="forest", mode="sunset", loc=(0.3, 4.0, 0.3), tgt=(0.0, 14, 3.2), lens=18, want=600,
                       note="low angle looking up into the branches"),
    "beach_wide": dict(group="beach", mode="sunset", loc=(-3.0, -15, 1.8), tgt=(2, 30, 0.6), lens=22, want=400,
                       note="sea, horizon, setting sun, sand; sitting rock at right"),
    "beach_eye": dict(group="beach", mode="sunset", loc=(1.5, -7.0, 1.55), tgt=(-0.5, 20, 1.2), lens=32, want=460, note="eye level toward the shore"),
    "beach_low": dict(group="beach", mode="sunset", loc=(0.5, -6.0, 0.3), tgt=(0.2, 10, 2.6), lens=18, want=600, note="low angle, sun and sky"),
    "rock": dict(group="beach", mode="sunset", loc=(1.0, -8.8, 1.2), tgt=(3.4, -3.0, 0.9), lens=40, want=580, lat=-1.9,
                 note="sitting rock in front of the sea, medium shot"),
    "forest_dusk": dict(group="forest", mode="dusk", loc=(-0.5, 12, 1.6), tgt=(0.8, 42, 1.3), lens=24, want=420,
                        note="same path at dusk, blue-violet"),
}
P4K = {"beach_wide_4k": "beach_wide", "rock_4k": "rock"}
ORDER = ["beach_wide_4k", "rock_4k"] + list(PLATES)
DOLLY = dict(loc0=(-5.5, -9.5, 1.6), loc1=(0.5, -8.5, 1.6), tgt0=(-2.5, 20, 1.3), tgt1=(3.5, 20, 1.3), lens=28, frames=150)
ROCKS = [(3.5, -3.2, 1.0, (1.5, 1.1, 0.62)), (4.65, -2.7, 0.7, (1.0, 1.0, 0.8)), (2.35, -3.9, 0.42, (1.1, 1.0, 0.8)),
         (-6.5, -1.8, 0.35, (1.3, 1.0, 0.6)), (9.0, -5.0, 0.5, (1.2, 1.0, 0.7)), (6.2, -1.6, 0.3, (1.2, 1.0, 0.7))]


def cfg_of(n):
    c = dict(PLATES[P4K.get(n, n)]); c["s"] = 2 if n in P4K else 1; c["cam"] = P4K.get(n, n); return c


def cx(y):
    return 1.2 * math.sin(y / 16.0)


def path_r(y):
    return 1.15 + 0.15 * math.sin(0.7 * y)


def shore_y(x):
    return 0.35 * math.sin(x * 0.45) + 0.25 * math.sin(x * 1.3 + 1.0) + 0.15 * math.sin(x * 0.17)


# ---------------------------------------------------------------- الخطط (حتمية، يشاركها النسيج والبناء)
def forest_plan():
    rng = random.Random(8); trees = []

    def row(lo, hi, step, ylo, yhi, fs_ylim, sub, side):
        y = ylo + rng.uniform(0, step)
        while y < yhi:
            h = rng.uniform(7.0, 10.5); fs = y < fs_ylim
            trees.append(dict(x=cx(y) + side * rng.uniform(lo, hi), y=y, h=h, R=rng.uniform(1.9, 2.8) * h / 8.5, pal=rng.randrange(4),
                              fs=fs, sub=sub if fs else 1, seed=rng.randrange(10 ** 6)))
            y += step * rng.uniform(0.75, 1.25)
    for side in (-1, 1):
        row(3.4, 5.8, 3.4, -10, 112, 85, 2, side)
        row(6.5, 11.0, 4.2, -10, 118, 40, 1, side)
        row(11.5, 24.0, 4.0, -10, 122, -99, 1, side)
        row(11.5, 24.0, 4.0, -10, 122, -99, 1, side)
    bushes = []
    y = -8.0
    while y < 100:
        for side in (-1, 1):
            if rng.random() < 0.65:
                bushes.append(dict(x=cx(y) + side * rng.uniform(1.9, 3.3), y=y + rng.uniform(-0.8, 0.8), r=rng.uniform(0.35, 0.7),
                                   seed=rng.randrange(10 ** 6)))
        y += 2.4
    return trees, bushes


def beach_plan():
    rng = random.Random(21); trees = []
    for i in range(26):
        x = rng.uniform(-30, -11.5); y = rng.uniform(-34, 3.0); h = rng.uniform(6.5, 10.0)
        trees.append(dict(x=x, y=y, h=h, R=rng.uniform(1.9, 2.7) * h / 8.5, pal=rng.randrange(4), fs=x > -20, sub=2 if x > -20 else 1,
                          seed=rng.randrange(10 ** 6)))
    bushes = [dict(x=rng.uniform(-24, -10.5), y=rng.uniform(-30, 1.5), r=rng.uniform(0.4, 0.8), seed=rng.randrange(10 ** 6)) for _ in range(22)]
    return trees, bushes


# ---------------------------------------------------------------- نسيج Pillow
def ell(d, c, a, b, ang, fill, n=20):
    ca, sa = math.cos(ang), math.sin(ang)
    d.polygon([(c[0] + a * math.cos(t) * ca - b * math.sin(t) * sa, c[1] + a * math.cos(t) * sa + b * math.sin(t) * ca)
               for t in (2 * math.pi * i / n for i in range(n))], fill=fill)


def strokes_layer(size, base, n, rng, length=(3, 9), width=2):
    im = Image.new("RGB", size, base); d = ImageDraw.Draw(im); b = hexi(base)
    for _ in range(n):
        x, y = rng.uniform(0, size[0]), rng.uniform(0, size[1]); k = rng.uniform(0.86, 1.12)
        d.line([(x, y), (x + rng.uniform(-1.5, 1.5), y - rng.uniform(*length))], fill=tuple(max(0, min(255, int(v * k))) for v in b), width=width)
    return im


def paint_forest(mode, path):
    X0, X1, Y0, Y1, ppm = -25, 25, -12, 120, 26
    w, h = int((X1 - X0) * ppm), int((Y1 - Y0) * ppm)
    P = lambda x, y: ((x - X0) * ppm, (Y1 - y) * ppm)
    rng = random.Random(4); trees, _ = forest_plan(); sun = mode == "sunset"
    pal = dict(g_sh="#45704F", g_lit="#94B45E", p_sh="#9C7E88", p_lit="#EDC48E") if sun else \
        dict(g_sh="#26384F", g_lit="#33496A", p_sh="#4E4E70", p_lit="#5E5C82")
    pm = Image.new("L", (w, h), 0); d = ImageDraw.Draw(pm); y = Y0
    while y < Y1:
        px, py = P(cx(y), y); r = path_r(y) * ppm
        d.ellipse([px - r, py - r, px + r, py + r], fill=255); y += 0.12
    pm = pm.filter(ImageFilter.GaussianBlur(1.0))
    lm = Image.new("L", (w, h), 255 if sun else 0); d = ImageDraw.Draw(lm)
    if sun:
        s = SUN["forest"]; hor = Vector((s.x, s.y)); f = hor.length / s.z; sd = -hor.normalized()
        ang = math.atan2(-sd.y, sd.x)
        for t in trees:
            off = t["h"] * 0.74 * f
            ell(d, P(t["x"] + sd.x * off, t["y"] + sd.y * off), t["R"] * 2.6 * ppm, t["R"] * 1.0 * ppm, ang, 0)
            L = t["h"] * 0.62 * f; pp = Vector((-sd.y, sd.x)) * 0.16
            b0 = Vector((t["x"], t["y"])); b1 = b0 + sd * L
            d.polygon([P(*(b0 + pp)), P(*(b0 - pp)), P(*(b1 - pp * 0.6)), P(*(b1 + pp * 0.6))], fill=0)
        for _ in range(2600):
            a = rng.uniform(0.12, 0.45)
            ell(d, P(rng.uniform(X0, X1), rng.uniform(Y0, Y1)), a * ppm * 1.8, a * ppm * 0.7, ang, 255, n=12)
        lm = lm.filter(ImageFilter.GaussianBlur(1.2))
    else:
        for _ in range(300):
            a = rng.uniform(0.6, 2.5) * ppm; x, y = rng.uniform(0, w), rng.uniform(0, h)
            d.ellipse([x - a, y - a * 0.6, x + a, y + a * 0.6], fill=70)
        lm = lm.filter(ImageFilter.GaussianBlur(16))
    grass = Image.composite(strokes_layer((w, h), pal["g_lit"], 9000, rng), strokes_layer((w, h), pal["g_sh"], 9000, rng), lm)
    dirt = Image.composite(strokes_layer((w, h), pal["p_lit"], 2500, rng, (2, 5)), strokes_layer((w, h), pal["p_sh"], 2500, rng, (2, 5)), lm)
    out = Image.composite(dirt, grass, pm); d = ImageDraw.Draw(out); y = Y0
    while y < Y1:  # خصل عشب تكسر حافة الدرب
        for side in (-1, 1):
            px, py = P(cx(y) + side * (path_r(y) + rng.uniform(-0.15, 0.05)), y)
            if 0 <= px < w and 0 <= py < h:
                lit = lm.getpixel((int(px), int(py))) > 128
                d.line([(px, py), (px + rng.uniform(-3, 3), py - rng.uniform(5, 12))], fill=pal["g_lit"] if lit else pal["g_sh"], width=3)
        y += 0.05
    out.save(path)


def paint_beach(path):
    X0, X1, Y0, Y1, ppm = -60, 60, -45, 12, 20
    w, h = int((X1 - X0) * ppm), int((Y1 - Y0) * ppm)
    P = lambda x, y: ((x - X0) * ppm, (Y1 - y) * ppm)
    rng = random.Random(9); trees, _ = beach_plan()
    dry = strokes_layer((w, h), "#EEBB90", 7000, rng, (1, 3), 3)
    dd = ImageDraw.Draw(dry)
    for _ in range(900):  # تموجات رمل
        x, y = rng.uniform(X0, X1), rng.uniform(Y0, -3)
        px, py = P(x, y); L = rng.uniform(15, 50)
        dd.arc([px - L, py - 4, px + L, py + 4], 200, 340, fill=rng.choice(["#F7D0A8", "#DCA681"]), width=2)
    wet = strokes_layer((w, h), "#B68388", 4000, rng, (1, 3), 3)
    wm = Image.new("L", (w, h), 0); am = Image.new("L", (w, h), 0); sm = Image.new("L", (w, h), 0)
    dw, da, ds = ImageDraw.Draw(wm), ImageDraw.Draw(am), ImageDraw.Draw(sm)
    for px in range(w):
        x = X0 + (px + 0.5) / ppm; ys = shore_y(x)
        dw.line([(px, P(x, ys - 3.2 + 0.4 * math.sin(x * 0.8))[1]), (px, 0)], fill=255)
        da.line([(px, P(x, ys)[1]), (px, h)], fill=255)
        ds.line([(px, P(x, ys)[1]), (px, h)], fill=255)
        for k in range(12):  # ماء ضحل شفاف يتلاشى
            ya, yb = ys + k * 0.5, ys + (k + 1) * 0.5
            da.line([(px, P(x, yb)[1]), (px, P(x, ya)[1])], fill=int(150 * (1 - k / 12)))
    wm = wm.filter(ImageFilter.GaussianBlur(14))
    sand = Image.composite(wet, dry, wm)
    shm = Image.new("L", (w, h), 0); d = ImageDraw.Draw(shm)
    s = SUN["beach"]; hor = Vector((s.x, s.y)); f = hor.length / s.z; sd = -hor.normalized(); pp = Vector((-sd.y, sd.x))
    for rx, ry, rr, scl in ROCKS:
        c = Vector((rx, ry)); wdt = rr * scl[0] * 0.9; L = (0.35 + rr * scl[2]) * f * 0.8
        d.polygon([P(*(c + pp * wdt)), P(*(c - pp * wdt)), P(*(c + sd * L - pp * wdt * 0.4)), P(*(c + sd * L + pp * wdt * 0.4))], fill=255)
        ell(d, P(*c), wdt * ppm, rr * scl[1] * 0.8 * ppm, 0, 255)
    for t in trees:
        b0 = Vector((t["x"], t["y"])); b1 = b0 + sd * t["h"] * 0.62 * f; q = pp * 0.15
        d.polygon([P(*(b0 + q)), P(*(b0 - q)), P(*(b1 - q * 0.5)), P(*(b1 + q * 0.5))], fill=255)
    shm = shm.filter(ImageFilter.GaussianBlur(2))
    sand = Image.composite(ImageChops.multiply(sand, Image.new("RGB", (w, h), (190, 160, 205))), sand, shm)
    water = Image.new("RGB", (w, h), "#9A96CC")
    rgb = Image.composite(sand, water, sm); dr = ImageDraw.Draw(rgb)

    def wline(fn, width, col, a, gaps=0.0, seed=1):
        r2 = random.Random(seed); x = X0; chunk = []
        while x <= X1:
            chunk.append(P(x, fn(x))); x += 0.1
            if gaps and r2.random() < gaps * 0.1 and len(chunk) > 3:
                dr.line(chunk, fill=col, width=width); da.line(chunk, fill=a, width=width); chunk = []
                x += r2.uniform(0.3, 2.5)
        if len(chunk) > 1:
            dr.line(chunk, fill=col, width=width); da.line(chunk, fill=a, width=width)
    wline(lambda x: shore_y(x) - 1.0 + 0.3 * math.sin(x * 0.6), 2, "#F3D9CC", 255, 0.4, 2)
    wline(lambda x: shore_y(x), 5, "#FFF4E8", 255, 0.0, 3)
    wline(lambda x: shore_y(x) + 0.35, 2, "#FFF4E8", 200, 0.6, 4)
    for k in range(1, 6):
        wline(lambda x, k=k: shore_y(x) + k * 2.0 + 0.4 * math.sin(x * 0.3 + k), 3 if k < 3 else 2, "#FFF1E6", 230 - k * 35, 0.8, 10 + k)
    for _ in range(160):  # حصى صغيرة
        x, y = rng.uniform(X0, X1), rng.uniform(Y0, -1.5); px, py = P(x, y); r = rng.uniform(1.5, 3.5)
        dr.ellipse([px - r, py - r * 0.6, px + r, py + r * 0.6], fill=rng.choice(["#C99A86", "#A98293", "#F5D7BE"]))
    out = rgb.convert("RGBA"); out.putalpha(am); out.save(path)


# ---------------------------------------------------------------- المواد
def _nt(m):
    try:
        m.use_nodes = True
    except Exception:
        pass
    nt = m.node_tree; nt.nodes.clear(); return nt


def set_ramp(ramp, stops, interp="LINEAR"):
    cr = ramp.color_ramp; cr.interpolation = interp; els = cr.elements
    els[0].position = stops[0][0]; els[0].color = (*lin(C(stops[0][1])), 1)
    els[1].position = stops[-1][0]; els[1].color = (*lin(C(stops[-1][1])), 1)
    for p, c in stops[1:-1]:
        e = els.new(p); e.color = (*lin(C(c)), 1)


def toon(base, stops=None, L=None):
    md = MODES[ST["mode"]]; L = Vector(L) if L is not None else LTOON[ST["key"]]
    if stops is None:
        b = C(base); stops = [(0.0, mul(b, md["sh"])), (0.07, mul(b, md["lit"])), (0.62, mul(b, md["hi"]))]
    k = ("T", str(stops), tuple(round(v, 3) for v in L))
    if k in _M:
        return _M[k]
    m = bpy.data.materials.new("toon"); nt = _nt(m); N = nt.nodes.new; Lk = nt.links.new
    geo = N("ShaderNodeNewGeometry"); dot = N("ShaderNodeVectorMath"); dot.operation = "DOT_PRODUCT"; dot.inputs[1].default_value = L
    ramp = N("ShaderNodeValToRGB"); set_ramp(ramp, stops, "CONSTANT")
    em = N("ShaderNodeEmission"); em.inputs[1].default_value = 1.0; out = N("ShaderNodeOutputMaterial")
    Lk(geo.outputs["Normal"], dot.inputs[0]); Lk(dot.outputs["Value"], ramp.inputs[0]); Lk(ramp.outputs[0], em.inputs[0])
    Lk(em.outputs[0], out.inputs[0])
    _M[k] = m
    return m


def flat(base):
    k = ("F", base)
    if k in _M:
        return _M[k]
    m = bpy.data.materials.new("flat"); nt = _nt(m)
    em = nt.nodes.new("ShaderNodeEmission"); em.inputs[0].default_value = (*lin(C(base)), 1)
    out = nt.nodes.new("ShaderNodeOutputMaterial"); nt.links.new(em.outputs[0], out.inputs[0])
    _M[k] = m
    return m


def texmat(path, alpha=False):
    m = bpy.data.materials.new("tex"); nt = _nt(m); N = nt.nodes.new; Lk = nt.links.new
    tx = N("ShaderNodeTexImage"); tx.image = bpy.data.images.load(str(path), check_existing=True); tx.interpolation = "Cubic"
    em = N("ShaderNodeEmission"); Lk(tx.outputs["Color"], em.inputs[0]); out = N("ShaderNodeOutputMaterial")
    if alpha:
        tr = N("ShaderNodeBsdfTransparent"); mx = N("ShaderNodeMixShader")
        Lk(tx.outputs["Alpha"], mx.inputs[0]); Lk(tr.outputs[0], mx.inputs[1]); Lk(em.outputs[0], mx.inputs[2]); Lk(mx.outputs[0], out.inputs[0])
    else:
        Lk(em.outputs[0], out.inputs[0])
    return m


def sea_mat():
    m = bpy.data.materials.new("sea"); nt = _nt(m); N = nt.nodes.new; Lk = nt.links.new
    geo = N("ShaderNodeNewGeometry"); sep = N("ShaderNodeSeparateXYZ"); Lk(geo.outputs["Position"], sep.inputs[0])
    mx = N("ShaderNodeMath"); mx.operation = "MAXIMUM"; Lk(sep.outputs["Y"], mx.inputs[0]); mx.inputs[1].default_value = 0.0
    ad = N("ShaderNodeMath"); ad.operation = "ADD"; Lk(mx.outputs[0], ad.inputs[0]); ad.inputs[1].default_value = 1.0
    lg = N("ShaderNodeMath"); lg.operation = "LOGARITHM"; Lk(ad.outputs[0], lg.inputs[0]); lg.inputs[1].default_value = 8001.0
    ramp = N("ShaderNodeValToRGB"); Lk(lg.outputs[0], ramp.inputs[0])
    set_ramp(ramp, [(0, "#2B3168"), (0.3, "#3C3F80"), (0.5, "#5A4C8E"), (0.68, "#8A5E99"), (0.82, "#C97A95"), (0.93, "#F2A08C"), (1, "#FFCB98")])
    tc = N("ShaderNodeTexCoord")
    mp = N("ShaderNodeMapping"); mp.inputs["Scale"].default_value = (0.06, 0.15, 0.15); Lk(tc.outputs["Object"], mp.inputs["Vector"])
    wv = N("ShaderNodeTexWave"); wv.wave_type = "BANDS"; wv.bands_direction = "Y"
    wv.inputs["Scale"].default_value = 1.0; wv.inputs["Distortion"].default_value = 5.0; wv.inputs["Detail"].default_value = 2.0
    Lk(mp.outputs["Vector"], wv.inputs["Vector"])
    wr = N("ShaderNodeValToRGB"); set_ramp(wr, [(0.0, (0, 0, 0)), (0.9, (0.30, 0.24, 0.38))], "CONSTANT"); Lk(wv.outputs["Fac"], wr.inputs[0])
    add = N("ShaderNodeVectorMath"); add.operation = "ADD"; Lk(ramp.outputs[0], add.inputs[0]); Lk(wr.outputs[0], add.inputs[1])
    em = N("ShaderNodeEmission"); Lk(add.outputs["Vector"], em.inputs[0])
    mp2 = N("ShaderNodeMapping"); mp2.inputs["Scale"].default_value = (0.08, 1.4, 1.0); Lk(tc.outputs["Object"], mp2.inputs["Vector"])
    nz = N("ShaderNodeTexNoise"); nz.inputs["Scale"].default_value = 2.0; nz.inputs["Detail"].default_value = 3.0
    Lk(mp2.outputs["Vector"], nz.inputs["Vector"])
    gr = N("ShaderNodeValToRGB"); set_ramp(gr, [(0.0, (0.16, 0.12, 0.08)), (0.56, (1.0, 0.82, 0.52))], "CONSTANT"); Lk(nz.outputs["Fac"], gr.inputs[0])
    try:
        gl = N("ShaderNodeBsdfGlossy")
    except Exception:
        gl = N("ShaderNodeBsdfAnisotropic")
    gl.inputs["Roughness"].default_value = 0.15; Lk(gr.outputs[0], gl.inputs["Color"])
    sh = N("ShaderNodeAddShader"); Lk(em.outputs[0], sh.inputs[0]); Lk(gl.outputs[0], sh.inputs[1])
    out = N("ShaderNodeOutputMaterial"); Lk(sh.outputs[0], out.inputs[0])
    return m


def make_world(key):
    name = f"w_{key[0]}_{key[1]}"
    if name in bpy.data.worlds:
        return bpy.data.worlds[name]
    w = bpy.data.worlds.new(name)
    try:
        w.use_nodes = True
    except Exception:
        pass
    nt = w.node_tree; nt.nodes.clear(); N = nt.nodes.new; Lk = nt.links.new
    gdir, gcol, e1, k1, e2, k2, k3 = GLOW[key]
    tc = N("ShaderNodeTexCoord"); nrm = N("ShaderNodeVectorMath"); nrm.operation = "NORMALIZE"; Lk(tc.outputs["Generated"], nrm.inputs[0])
    sep = N("ShaderNodeSeparateXYZ"); Lk(nrm.outputs["Vector"], sep.inputs[0])
    ramp = N("ShaderNodeValToRGB"); set_ramp(ramp, SKY[key]); Lk(sep.outputs["Z"], ramp.inputs[0])
    dot = N("ShaderNodeVectorMath"); dot.operation = "DOT_PRODUCT"; Lk(nrm.outputs["Vector"], dot.inputs[0]); dot.inputs[1].default_value = gdir

    def math_(op, a, b):
        n = N("ShaderNodeMath"); n.operation = op
        for i, v in enumerate((a, b)):
            if isinstance(v, (int, float)):
                n.inputs[i].default_value = v
            else:
                Lk(v, n.inputs[i])
        return n.outputs[0]
    s = math_("MAXIMUM", dot.outputs["Value"], 0.0)
    g = math_("ADD", math_("MULTIPLY", math_("POWER", s, float(e1)), k1), math_("MULTIPLY", math_("POWER", s, float(e2)), k2))
    g = math_("ADD", g, math_("MULTIPLY", math_("GREATER_THAN", s, math.cos(math.radians(1.4))), k3))
    gc = N("ShaderNodeVectorMath"); gc.operation = "SCALE"; gc.inputs[0].default_value = gcol; Lk(g, gc.inputs["Scale"])
    sky = N("ShaderNodeVectorMath"); sky.operation = "ADD"; Lk(ramp.outputs[0], sky.inputs[0]); Lk(gc.outputs["Vector"], sky.inputs[1])
    lp = N("ShaderNodeLightPath")  # السماء للكاميرا فقط: البحر اللامع يعكس الشمس وحدها
    fin = N("ShaderNodeVectorMath"); fin.operation = "SCALE"; Lk(sky.outputs["Vector"], fin.inputs[0]); Lk(lp.outputs["Is Camera Ray"], fin.inputs["Scale"])
    bg = N("ShaderNodeBackground"); out = N("ShaderNodeOutputWorld")
    Lk(fin.outputs["Vector"], bg.inputs["Color"]); Lk(bg.outputs[0], out.inputs["Surface"])
    return w


# ---------------------------------------------------------------- الهندسة
def _obj(name, data, m, loc, rot=None, scale=None, col=None):
    o = bpy.data.objects.new(name, data); (col or COL).objects.link(o)
    o.location = loc
    if rot:
        o.rotation_euler = rot
    if scale:
        o.scale = scale
    if m is not None:
        data.materials.append(m)
    return o


def _me(name, bm):
    me = bpy.data.meshes.new(name); bm.to_mesh(me); bm.free(); return me


def cyl(c, r, h, m, seg=12, r2=None, col=None, name="cyl"):
    bm = bmesh.new()
    bmesh.ops.create_cone(bm, cap_ends=True, cap_tris=False, segments=seg, radius1=r, radius2=(r if r2 is None else r2), depth=h)
    for f in bm.faces:
        f.smooth = len(f.verts) == 4
    return _obj(name, _me(name, bm), m, c, col=col)


def ball(c, r, m, scale=None, sub=2, col=None, name="ball"):
    bm = bmesh.new(); bmesh.ops.create_icosphere(bm, subdivisions=sub, radius=r)
    for f in bm.faces:
        f.smooth = True
    return _obj(name, _me(name, bm), m, c, scale=scale, col=col)


def quad(verts, m, col=None, name="quad"):
    me = bpy.data.meshes.new(name); me.from_pydata([tuple(v) for v in verts], [], [(0, 1, 2, 3)]); me.update()
    uvl = me.uv_layers.new(name="UVMap")
    for i, uv in enumerate(((0, 0), (1, 0), (1, 1), (0, 1))):
        uvl.data[i].uv = uv
    return _obj(name, me, m, (0, 0, 0), col=col)


def limb(p0, p1, r, m, col):
    d = p1 - p0
    o = cyl(tuple((p0 + p1) / 2), r, d.length, m, seg=8, r2=r * 0.6, col=col)
    o.rotation_euler = d.to_track_quat("Z", "Y").to_euler()


def tree(t, trunk_m, pals):
    rng = random.Random(t["seed"]); col = COL if t["fs"] else NOFS
    x, y, h, R = t["x"], t["y"], t["h"], t["R"]
    th = h * 0.62; r = rng.uniform(0.17, 0.27) * h / 8.5
    cyl((x, y, th / 2), r, th, trunk_m, seg=10, r2=r * 0.68, col=col)
    c = Vector((x, y, h * 0.74))
    if t["fs"]:
        for _ in range(rng.randint(2, 3)):
            a = rng.uniform(0, 2 * math.pi)
            limb(Vector((x, y, th * rng.uniform(0.55, 0.85))), c + Vector((math.cos(a) * R * 0.65, math.sin(a) * R * 0.65, -R * 0.2)), r * 0.45, trunk_m, col)
    m = pals[t["pal"]]; sub = t["sub"]
    ball(c, R * 0.85, m, scale=(1, 1, 0.86), sub=sub, col=col)
    n = rng.randint(6, 8); a0 = rng.uniform(0, 6.28)
    for i in range(n):
        a = a0 + 2 * math.pi * i / n + rng.uniform(-0.25, 0.25)
        ball(c + Vector((math.cos(a) * R * 0.78, math.sin(a) * R * 0.78, R * rng.uniform(-0.4, 0.3))), R * rng.uniform(0.48, 0.64), m,
             scale=(1, 1, 0.86), sub=sub, col=col)
    for _ in range(2):
        ball(c + Vector((rng.uniform(-0.35, 0.35) * R, rng.uniform(-0.35, 0.35) * R, R * rng.uniform(0.5, 0.7))), R * rng.uniform(0.5, 0.62), m,
             sub=sub, col=col)


def bush(b, m):
    rng = random.Random(b["seed"]); r = b["r"]
    for _ in range(rng.randint(3, 5)):
        ball((b["x"] + rng.uniform(-r, r) * 0.9, b["y"] + rng.uniform(-r, r) * 0.6, r * rng.uniform(0.35, 0.7)), r * rng.uniform(0.6, 1.0), m,
             scale=(1, 1, 0.8), sub=2)


def cloud(c, size, rng, m, stretch=(1.0, 0.7, 0.45)):
    for _ in range(rng.randint(5, 9)):
        ball((c[0] + rng.uniform(-1.3, 1.3) * size, c[1] + rng.uniform(-0.3, 0.3) * size, c[2] + rng.uniform(-0.12, 0.22) * size),
             size * rng.uniform(0.45, 0.8), m, scale=stretch, sub=2, col=NOFS)


def rock(c, r, scl, seed, m):
    bm = bmesh.new(); bmesh.ops.create_icosphere(bm, subdivisions=3, radius=r)
    off = Vector((seed * 7.1, seed * 3.3, seed * 5.7))
    for v in bm.verts:
        v.co *= 1 + 0.16 * noise.noise(v.co * 1.3 / r + off)
        v.co.x *= scl[0]; v.co.y *= scl[1]; v.co.z *= scl[2]
        top = r * scl[2]
        if v.co.z > top * 0.75:
            v.co.z = top * 0.75 + (v.co.z - top * 0.75) * 0.3
    # cut everything under the ground plane so Freestyle draws no buried outline
    geom = bm.verts[:] + bm.edges[:] + bm.faces[:]
    bmesh.ops.bisect_plane(bm, geom=geom, plane_co=(0, 0, -c[2] + 0.01), plane_no=(0, 0, 1), clear_inner=True)
    for f in bm.faces:
        f.smooth = True
    return _obj("rock", _me("rock", bm), m, c)


def build_forest():
    mode = ST["mode"]; trees, bushes = forest_plan()
    quad([(-25, -12, 0), (25, -12, 0), (25, 120, 0), (-25, 120, 0)], texmat(TEX / f"ground_{mode}.png"), col=NOFS)
    quad([(-600, -300, -0.02), (600, -300, -0.02), (600, 900, -0.02), (-600, 900, -0.02)], flat("#456A50" if mode == "sunset" else "#24334D"), col=NOFS)
    trunk = toon("#7A5A4A"); pals = [toon(h) for h in TREE_PAL]
    for t in trees:
        tree(t, trunk, pals)
    bm = toon("#4E8A4C")
    for b in bushes:
        bush(b, bm)
    fw = toon(None, stops=FAR_ST[mode]); rng = random.Random(5)
    for _ in range(40):
        ball((rng.uniform(-60, 60), rng.uniform(124, 150), rng.uniform(3, 8)), rng.uniform(5, 9), fw, scale=(1, 0.8, 1.1), sub=1, col=NOFS)
    for side in (-1, 1):
        y = -15.0
        while y < 125:
            ball((cx(y) + side * rng.uniform(26, 34), y, rng.uniform(4, 8)), rng.uniform(5, 8), fw, sub=1, col=NOFS); y += rng.uniform(4, 7)
    cm = toon(None, stops=CLOUD_ST[mode], L=LCLOUD[ST["key"]])
    for _ in range(9):
        cloud((rng.uniform(-300, 200), rng.uniform(200, 500), rng.uniform(70, 200)), rng.uniform(25, 50), rng, cm)
    rng = random.Random(11); dv = -SUN["forest"]; ST["rays"] = []
    if mode == "sunset":
        for _ in range(26):
            p0 = Vector((rng.uniform(-16, 5), rng.uniform(6, 75), rng.uniform(6.5, 10.5)))
            ST["rays"].append((p0, dv, p0.z / -dv.z, rng.uniform(0.35, 1.4), rng.uniform(0.6, 1.0)))


def build_beach():
    trees, bushes = beach_plan()
    quad([(-60, -45, 0), (60, -45, 0), (60, 12, 0), (-60, 12, 0)], texmat(TEX / "sand.png", alpha=True), col=NOFS)
    quad([(-6000, -2, -0.03), (6000, -2, -0.03), (6000, 8000, -0.03), (-6000, 8000, -0.03)], sea_mat(), col=NOFS)
    ld = bpy.data.lights.new(name="sun", type="SUN"); ld.energy = 0.08; ld.angle = math.radians(3.0); ld.color = (1.0, 0.78, 0.5)
    lo = bpy.data.objects.new("sun", ld); NOFS.objects.link(lo); lo.rotation_euler = (-SUN["beach"]).to_track_quat("-Z", "Y").to_euler()
    trunk = toon("#7A5A4A"); pals = [toon(h) for h in TREE_PAL]
    for t in trees:
        tree(t, trunk, pals)
    bm = toon("#4E8A4C")
    for b in bushes:
        bush(b, bm)
    rm = toon("#A08C98")
    for i, (rx, ry, rr, scl) in enumerate(ROCKS):
        rock((rx, ry, rr * scl[2] * 0.55), rr, scl, i + 1, rm)
    hm = toon(None, stops=[(0, (0.36, 0.30, 0.50)), (0.1, (0.50, 0.40, 0.58))])
    for c, r, s in (((-1500, 2200, -60), 380, (1.6, 1, 0.28)), ((-900, 2600, -40), 260, (1.4, 1, 0.3)), ((1700, 3000, -30), 200, (2, 1, 0.18))):
        ball(c, r, hm, scale=s, sub=3, col=NOFS)
    cm = toon(None, stops=CLOUD_ST["sunset"], L=LCLOUD[ST["key"]]); rng = random.Random(31)
    for _ in range(16):
        y = rng.uniform(900, 2600); x = rng.uniform(-1.1, 1.1) * y * 0.9; z = y * math.tan(math.radians(rng.uniform(1.5, 11)))
        if Vector((x, y, z)).normalized().angle(SUN["beach"]) < math.radians(5):
            x += 450
        cloud((x, y, z), rng.uniform(45, 130) * y / 1500, rng, cm)
    for _ in range(4):
        y = rng.uniform(1500, 3000)
        cloud((rng.uniform(-1, 1) * y * 0.7, y, y * math.tan(math.radians(rng.uniform(12, 20)))), rng.uniform(60, 110) * y / 1500, rng, cm,
              stretch=(4.0, 0.6, 0.15))


def aim(o, loc, tgt):
    o.location = loc
    o.rotation_euler = (Vector(tgt) - Vector(loc)).to_track_quat("-Z", "Y").to_euler()


def make_cam(name, loc, tgt, lens):
    cd = bpy.data.cameras.new(name); cd.lens = lens; cd.clip_start = 0.05; cd.clip_end = 12000
    o = bpy.data.objects.new(name, cd); COL.objects.link(o); aim(o, loc, tgt); return o


def dolly_pose(f):
    t = (f - 1) / (DOLLY["frames"] - 1); t = t * t * (3 - 2 * t)
    L = lambda a, b: tuple(x + (y - x) * t for x, y in zip(DOLLY[a], DOLLY[b]))
    return L("loc0", "loc1"), L("tgt0", "tgt1")


def clear():
    for o in list(bpy.data.objects):
        bpy.data.objects.remove(o, do_unlink=True)
    for coll in (bpy.data.meshes, bpy.data.materials, bpy.data.lights, bpy.data.cameras):
        for d in list(coll):
            coll.remove(d)
    _M.clear()


def ensure(group, mode):
    if ST["key"] == (group, mode):
        ST["build_s"] = 0.0; return
    t0 = time.time(); clear(); ST.update(key=(group, mode), group=group, mode=mode)
    build_forest() if group == "forest" else build_beach()
    sc.world = make_world((group, mode))
    ST["cams"] = {n: make_cam(n, c["loc"], c["tgt"], c["lens"]) for n, c in PLATES.items() if c["group"] == group}
    ST["dcam"] = make_cam("beach_dolly", *dolly_pose(1), DOLLY["lens"]) if group == "beach" else None
    if ST["ls"] is not None:
        ST["ls"].color = lin(hex3(MODES[mode]["line"]))
    bpy.context.view_layer.update()
    ST["build_s"] = time.time() - t0
    print(f"[nature3d] built {group}/{mode}: {len(bpy.data.objects)} objects in {ST['build_s']:.1f}s", flush=True)


# ---------------------------------------------------------------- layout
def walkable(group, x, y):
    if group == "forest":
        return -10 < y < 110 and abs(x - cx(y)) < 3.0
    if not (-40 < y < -0.9 and abs(x) < 40):
        return False
    return all((x - rx) ** 2 + (y - ry) ** 2 > (rr * s[0] + 0.5) ** 2 for rx, ry, rr, s in ROCKS[:3])


def proj(cam, p):
    v = world_to_camera_view(sc, cam, Vector(p)); return v.x * W0, (1 - v.y) * H0, v.z


def plate_layout(cam, cfg):
    g = cfg["group"]; sc.render.resolution_x, sc.render.resolution_y, sc.render.resolution_percentage = W0, H0, 100
    bpy.context.view_layer.update()
    loc = Vector(cfg["loc"]); fwd = Vector(cfg["tgt"]) - loc; fwd.z = 0; fwd.normalize(); right = Vector((fwd.y, -fwd.x, 0))
    best = fb = None; d = 40.0
    while d > 0.5:
        p = loc + fwd * d + right * cfg.get("lat", 0.0)
        if walkable(g, p.x, p.y):
            fx, fy, fz = proj(cam, (p.x, p.y, 0.0)); hx, hy, hz = proj(cam, (p.x, p.y, 1.6))
            if fz > 0 and 0 <= fx <= W0 and fy <= H0 - 12 and hy >= 12:
                c = (d, p.copy(), fy, fy - hy)
                if fb is None or c[3] > fb[3]:
                    fb = c
                if c[3] >= cfg["want"]:
                    best = c; break
        d -= 0.05
    d, p, fy, ch = best or fb
    xs = []; t = -25.0
    while t <= 25.0:
        q = p + right * t
        if walkable(g, q.x, q.y):
            qx, qy, qz = proj(cam, (q.x, q.y, 0.0))
            if qz > 0 and 0 <= qx <= W0:
                xs.append(qx)
        t += 0.05
    note = f"stand ({p.x:.1f},{p.y:.1f}) dist {d:.1f}m; {cfg.get('note', '')}"
    if cfg.get("cam") == "rock" or cfg.get("note", "").startswith("sitting rock"):
        sx, sy, _ = proj(cam, (ROCKS[0][0], ROCKS[0][1], ROCKS[0][2] * ROCKS[0][3][2] * 0.35 + ROCKS[0][2] * ROCKS[0][3][2] * 0.8))
        note += f"; rock seat top at x={int(sx)} y={int(sy)} (1080p px)"
    return {"size": [W0, H0], "floor_y": int(round(fy)), "char_h": int(round(ch)),
            "x_range": [int(max(0, min(xs))), int(min(W0, max(xs)))], "note": note}


# ---------------------------------------------------------------- التصيير
def setup_render(threads):
    r = sc.render; r.engine = "CYCLES"
    cy = sc.cycles; cy.device = "CPU"
    for k, v in (("use_adaptive_sampling", False), ("use_denoising", True), ("denoiser", "OPENIMAGEDENOISE"), ("max_bounces", 0),
                 ("diffuse_bounces", 0), ("glossy_bounces", 0), ("transmission_bounces", 0), ("transparent_max_bounces", 6)):
        try:
            setattr(cy, k, v)
        except Exception as e:
            print("[cycles]", k, e, flush=True)
    r.film_transparent = False
    if threads:
        r.threads_mode = "FIXED"; r.threads = threads
    sc.view_settings.view_transform = "Standard"
    try:
        sc.view_settings.look = "None"
    except Exception:
        pass
    r.image_settings.file_format = "PNG"; r.image_settings.color_mode = "RGB"
    r.use_freestyle = True; r.line_thickness_mode = "ABSOLUTE"; r.line_thickness = 1.0
    vl = sc.view_layers[0]; vl.use_freestyle = True; fs = vl.freestyle_settings
    try:
        fs.use_culling = True
    except Exception:
        pass
    fs.crease_angle = math.radians(134)
    ls = fs.linesets[0] if len(fs.linesets) else fs.linesets.new("lines")
    ls.select_by_visibility = True; ls.select_by_edge_types = True
    ls.select_silhouette = ls.select_border = ls.select_crease = True
    try:
        ls.select_by_collection = True; ls.collection = NOFS; ls.collection_negation = "EXCLUSIVE"
    except Exception as e:
        print("[freestyle] collection filter:", e, flush=True)
    st = ls.linestyle; st.color = lin(hex3(MODES[ST["mode"] or "sunset"]["line"])); st.thickness = A.line
    try:
        st.caps = "ROUND"
    except Exception:
        pass
    try:
        if not any(m.type == "DISTANCE_FROM_CAMERA" for m in st.thickness_modifiers):
            tm = st.thickness_modifiers.new(name="dist", type="DISTANCE_FROM_CAMERA")
            tm.blend = "MULTIPLY"; tm.range_min = 5.0; tm.range_max = 60.0; tm.value_min = 1.0; tm.value_max = 0.45
    except Exception as e:
        print("[freestyle] thickness modifier:", e, flush=True)
    ST["ls"] = st


def post(path, cam, s):
    im = Image.open(path).convert("RGB"); Wp, Hp = im.size; g, mode = ST["group"], ST["mode"]

    def P2(p):
        v = world_to_camera_view(sc, cam, p); return v.x * Wp, (1 - v.y) * Hp, v.z
    if mode == "sunset":  # توهج دافئ حول موضع الشمس (حتى خارج الإطار)
        sx, sy, sz = P2(cam.location + SUN[g] * 400.0)
        if sz > 0:
            sw, sh_ = Wp // 8, Hp // 8; small = Image.new("RGB", (sw, sh_)); d = ImageDraw.Draw(small); R = 0.32 * sw
            d.ellipse([sx / 8 - R, sy / 8 - R, sx / 8 + R, sy / 8 + R], fill=(120, 70, 30) if g == "forest" else (110, 62, 34))
            im = ImageChops.screen(im, small.filter(ImageFilter.GaussianBlur(R * 0.7)).resize((Wp, Hp), Image.BILINEAR))
    if ST["rays"] and mode == "sunset":  # أشعة مائلة بين الأشجار
        lay = Image.new("RGB", (Wp, Hp))
        for p0, dv, L, w0, k in ST["rays"]:
            tmp = Image.new("RGB", (Wp, Hp)); d = ImageDraw.Draw(tmp); perp = dv.cross(Vector((0, 1, 0))).normalized(); drawn = False
            for j in range(8):
                a, b = j / 8, (j + 1) / 8; it = math.sin(math.pi * (a + b) / 2) * k
                q0, q1 = p0 + dv * L * a, p0 + dv * L * b; wa, wb = w0 * (1 + 0.9 * a), w0 * (1 + 0.9 * b)
                pts = [P2(q0 - perp * wa / 2), P2(q0 + perp * wa / 2), P2(q1 + perp * wb / 2), P2(q1 - perp * wb / 2)]
                if min(z for _, _, z in pts) < 0.3:
                    continue
                d.polygon([(x, y) for x, y, _ in pts], fill=(int(70 * it), int(48 * it), int(22 * it))); drawn = True
            if drawn:
                lay = ImageChops.add(lay, tmp)
        im = ImageChops.screen(im, lay.filter(ImageFilter.GaussianBlur(7 * s)))
    lum = im.convert("L").point(lambda v: 0 if v < 190 else min(255, (v - 190) * 4))
    br = ImageChops.multiply(im, Image.merge("RGB", (lum, lum, lum)))
    bl = br.resize((Wp // 4, Hp // 4), Image.BILINEAR).filter(ImageFilter.GaussianBlur(6)).resize((Wp, Hp), Image.BILINEAR)
    im = ImageChops.screen(im, bl.point(lambda v: int(v * 0.6)))
    k = 0.25 if mode == "sunset" else 0.4
    vg = Image.radial_gradient("L").resize((Wp, Hp), Image.BILINEAR).point(lambda v: 255 - int(max(0, v - 120) * k))
    im = ImageChops.multiply(im, Image.merge("RGB", (vg, vg, vg)))
    im.save(path)


def shoot(cam, path, samples, s):
    r = sc.render; r.resolution_x, r.resolution_y, r.resolution_percentage = W0 * s, H0 * s, 100
    sc.camera = cam; sc.cycles.samples = samples; ST["ls"].thickness = A.line * s
    r.filepath = str(path); bpy.ops.render.render(write_still=True)
    try:
        post(path, cam, s)
    except Exception as e:
        print("[post] failed", path, e, flush=True)


def render_still(n, samples):
    c = cfg_of(n); ensure(c["group"], c["mode"]); shoot(ST["cams"][c["cam"]], OUT / f"{n}.png", samples, c["s"])


def render_dolly(f, samples):
    ensure("beach", "sunset"); aim(ST["dcam"], *dolly_pose(f)); bpy.context.view_layer.update()
    shoot(ST["dcam"], DD / f"{f:04d}.png", samples, 1)


clear()
if A.worker:
    tasks = json.loads(Path(A.tasks_file).read_text())
    setup_render(A.threads)
    times = {}
    for i, (kind, key) in enumerate(tasks):
        try:
            fd = os.open(f"{A.tasks_file}.c{i}", os.O_CREAT | os.O_EXCL | os.O_WRONLY); os.close(fd)
        except FileExistsError:
            continue
        t1 = time.time()
        render_still(key, A.samples) if kind == "still" else render_dolly(int(key), A.dolly_samples)
        times[f"{kind}:{key}"] = round(time.time() - t1 - ST["build_s"], 2)
        print(f"[w{A.index}] {kind}:{key} {times[f'{kind}:{key}']}s (+build {ST['build_s']:.1f}s)", flush=True)
        Path(f"{A.tasks_file}.t{A.index}").write_text(json.dumps(times))
    sys.exit(0)

# ---------------------------------------------------------------- الرئيسي
T0 = time.time()
for nm, fn in (("ground_sunset.png", lambda p: paint_forest("sunset", p)), ("ground_dusk.png", lambda p: paint_forest("dusk", p)),
               ("sand.png", paint_beach)):
    if not (TEX / nm).exists():
        t1 = time.time(); fn(TEX / nm); print(f"[tex] {nm} {time.time() - t1:.1f}s", flush=True)
names = ORDER if A.plates == "all" else [n for n in A.plates.split(",") if n]
dolly = not A.no_dolly
layout = {}
for grp in ("forest", "beach"):
    gn = [n for n in names if cfg_of(n)["group"] == grp]
    if not gn and not (grp == "beach" and dolly):
        continue
    ensure(grp, "sunset")
    for n in gn:
        c = cfg_of(n); lay = plate_layout(ST["cams"][c["cam"]], c)
        if c["s"] == 2:
            lay = dict(lay, size=[W0 * 2, H0 * 2], floor_y=lay["floor_y"] * 2, char_h=lay["char_h"] * 2,
                       x_range=[v * 2 for v in lay["x_range"]], note=lay["note"].replace("(1080p px)", "(1080p px; double for 4K)") + "; 4K, same camera")
        layout[n] = lay
    if grp == "beach" and dolly:
        aim(ST["dcam"], *dolly_pose(1))
        layout["beach_dolly"] = plate_layout(ST["dcam"], dict(group="beach", loc=DOLLY["loc0"], tgt=DOLLY["tgt0"], want=420,
                                                              note="frame 1 only; camera trucks 6m to the right along the beach over 5s"))
_lp = OUT / "layout.json"
merged = json.loads(_lp.read_text()) if _lp.exists() else {}
merged.update(layout); _lp.write_text(json.dumps(merged, ensure_ascii=False, indent=1))
for n, v in layout.items():
    print(f"[layout] {n}: floor_y={v['floor_y']} char_h={v['char_h']} x_range={v['x_range']}", flush=True)

if dolly:
    shutil.rmtree(DD, ignore_errors=True); DD.mkdir()
tasks = [["still", n] for n in names]
if dolly:
    tasks += [["dolly", f] for f in range(1, DOLLY["frames"] + 1, 1 if A.dolly_fps == "30" else 2)]
tf = OUT / "_tasks.json"; tf.write_text(json.dumps(tasks))
for p in OUT.glob("_tasks.json.*"):
    p.unlink()
nj = max(1, min(A.jobs, len(tasks))); thr = A.threads or max(1, (os.cpu_count() or 4) // nj)
cmd = [sys.executable, str(Path(__file__).resolve()), "--out", str(OUT), "--samples", str(A.samples), "--dolly-samples", str(A.dolly_samples),
       "--line", str(A.line), "--worker", "--tasks-file", str(tf), "--threads", str(thr)]
tW = time.time()
rc = [p.wait() for p in [subprocess.Popen(cmd + ["--index", str(i)]) for i in range(nj)]]
wall = time.time() - tW
times = {}
for i in range(nj):
    p = Path(f"{tf}.t{i}")
    if p.exists():
        times.update(json.loads(p.read_text()))
for p in OUT.glob("_tasks.json*"):
    p.unlink()
if any(rc):
    raise SystemExit(f"worker failed: {rc}")
dmode = "none"
if dolly:
    if A.dolly_fps == "15":
        for f in range(2, DOLLY["frames"] + 1, 2):
            shutil.copy(DD / f"{f - 1:04d}.png", DD / f"{f:04d}.png")
        dmode = "15fps rendered (odd frames), each doubled to 30fps"
    else:
        dmode = "30fps rendered"
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-framerate", "30", "-i", str(DD / "%04d.png"), "-c:v", "libx264", "-pix_fmt", "yuv420p",
                    "-crf", "18", str(OUT / "beach_dolly.mp4")], check=True)

_tp = OUT / "render_timing.json"
timing = json.loads(_tp.read_text()) if _tp.exists() else {}
st1 = timing.get("stills_1080_s", {}); st4 = timing.get("stills_4k_s", {})
for k, v in times.items():
    if k.startswith("still:"):
        n = k.split(":", 1)[1]; (st4 if n in P4K else st1)[n] = v
dts = [v for k, v in times.items() if k.startswith("dolly:")]
timing.update({"stills_1080_s": st1, "stills_4k_s": st4, "still_1080_mean_s": round(sum(st1.values()) / max(1, len(st1)), 1)})
if dts:
    timing.update({"dolly_frames_rendered": len(dts), "dolly_mean_s": round(sum(dts) / len(dts), 1), "dolly_mode": dmode,
                   "dolly_samples": A.dolly_samples})
timing.update({"last_run": {"tasks": len(tasks), "workers": nj, "threads_per_worker": thr, "wall_s": round(wall, 1),
                            "total_s": round(time.time() - T0, 1)},
               "samples": A.samples, "line_px_1080": A.line, "engine": "Cycles CPU, emission toon, 0 bounces, OIDN", "note":
               "per-task seconds exclude scene build; 4K = 3840x2160 with doubled line width"})
_tp.write_text(json.dumps(timing, ensure_ascii=False, indent=1))

if A.sheet:
    lay = merged
    items = [(n, OUT / f"{n}.png", lay.get(n)) for n in PLATES] + [("beach_dolly f1", DD / "0001.png", lay.get("beach_dolly"))]
    tw, th, lab, cols = 640, 360, 26, 3
    rows = (len(items) + cols - 1) // cols
    sheet = Image.new("RGB", (cols * tw, rows * (th + lab)), "#202020"); d = ImageDraw.Draw(sheet)
    lf = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 15); k = tw / W0
    for i, (n, p, ly) in enumerate(items):
        x, y = (i % cols) * tw, (i // cols) * (th + lab); label = n
        if p.exists():
            im = Image.open(p).convert("RGB").resize((tw, th), Image.LANCZOS); d2 = ImageDraw.Draw(im)
            if ly:
                fy = ly["floor_y"] * k; x0, x1 = ly["x_range"]; cxp = (x0 + x1) / 2 * k
                d2.line([(0, fy), (tw, fy)], fill=(255, 40, 40), width=2)
                d2.line([(cxp, fy), (cxp, fy - ly["char_h"] * k)], fill=(40, 255, 80), width=3)
                label += f"  floor_y={ly['floor_y']} char_h={ly['char_h']}"
            sheet.paste(im, (x, y + lab))
        d.text((x + 6, y + 5), label, fill="white", font=lf)
    sheet.save(A.sheet)
shutil.rmtree(TEX, ignore_errors=True)
print("[nature3d] done", json.dumps(timing, ensure_ascii=False), flush=True)
