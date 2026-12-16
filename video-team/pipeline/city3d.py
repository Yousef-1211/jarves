#!/usr/bin/env python3
"""city3d.py - شارع تسوّق في مدينة أنمي يُبنى إجرائيًا (bpy) ويُصيَّر لوحاتٍ خلفية بأسماء كاميرات.

لا شخصيات: الناتج خلفيات فقط تُركَّب فوقها شخصيات cut-out.
تظليل toon بخطوتين: dot(N, L) ثم ColorRamp ثابت إلى Emission (Shader to RGB لا يعمل في Cycles)،
وخطوط Freestyle (سمك مطلق بالبكسل، تنحف مع المسافة). اللافتات العربية تُرسم بـ Pillow
(arabic_reshaper + bidi) وتُطبَّق صورةً على مستوٍ، لأن نص Blender لا يشكّل العربية.

الاستعمال:
  python3 city3d.py --out media/plates --sheet media/plates_check.png      # كل اللوحات + street_dolly
  python3 city3d.py --out media/plates --plates bakery,cafe --no-dolly       # لوحات بعينها
  python3 city3d.py --out media/plates --test bakery,street_low --test-dir /tmp/t   # تصيير صغير سريع للفحص
خيارات: --size 1920x1080 --samples 16 --dolly-samples 10 --dolly-fps auto|30|15 --jobs 4 --line 3.5 --deadline 540
  auto: تُصيَّر الإطارات الفردية أولًا (15fps)، ثم الزوجية إن كان الوقت المقدّر ضمن --deadline، وإلا يُكرَّر كل إطار.
الناتج: <out>/<plate>.png، <out>/street_dolly/0001..0150.png، street_dolly.mp4، layout.json، render_timing.json.
layout.json: floor_y وchar_h محسوبان بإسقاط نقطة القدم ونقطة على ارتفاع 1.6م بالكاميرا الحقيقية
(world_to_camera_view)؛ للوحات REQUIRED يُبحث عن أبعد موضع وقوف يعطي char_h >= 560 والقدمان والرأس داخل الإطار.
"""
import argparse, glob, json, math, os, random, shutil, subprocess, sys, time
from pathlib import Path

HERE = Path(__file__).resolve().parent
VT = HERE.parent

ap = argparse.ArgumentParser()
ap.add_argument("--out", required=True)
ap.add_argument("--plates", default="all")
ap.add_argument("--no-dolly", action="store_true")
ap.add_argument("--size", default="1920x1080")
ap.add_argument("--samples", type=int, default=16)
ap.add_argument("--dolly-samples", type=int, default=10)
ap.add_argument("--dolly-fps", default="auto", choices=["auto", "30", "15"])
ap.add_argument("--jobs", type=int, default=4)
ap.add_argument("--threads", type=int, default=0)
ap.add_argument("--line", type=float, default=3.5)
ap.add_argument("--deadline", type=float, default=540.0)
ap.add_argument("--sheet", default="")
ap.add_argument("--test", default="")
ap.add_argument("--test-dir", default="")
ap.add_argument("--worker", action="store_true")
ap.add_argument("--tasks-file", default="")
ap.add_argument("--index", type=int, default=0)
ap.add_argument("--n", type=int, default=1)
A = ap.parse_args()
W, H = map(int, A.size.lower().split("x"))
OUT = Path(A.out).resolve()
OUT.mkdir(parents=True, exist_ok=True)
TEX = OUT / "_tex"
if not A.worker and TEX.exists():
    shutil.rmtree(TEX)
TEX.mkdir(exist_ok=True)

# ---------------------------------------------------------------- نص عربي (Pillow)
from PIL import Image, ImageDraw, ImageFont, ImageChops  # noqa: E402

try:
    import arabic_reshaper
    try:
        from bidi.algorithm import get_display
    except Exception:
        from bidi import get_display
except Exception:  # بلا تشكيل
    arabic_reshaper = None


from PIL import features as _feat
RAQM_OK = _feat.check("raqm")


def shape(t):
    if RAQM_OK:  # raqm shapes Arabic itself; reshaper presentation forms break Tajawal
        return t
    if arabic_reshaper is None:
        return t
    return get_display(arabic_reshaper.reshape(t))


BASIC = getattr(getattr(ImageFont, "Layout", None), "BASIC", getattr(ImageFont, "LAYOUT_BASIC", 0))


def _arabic_ok(p):
    try:
        f = ImageFont.truetype(p, 48, layout_engine=BASIC)
        t = shape("مخبز")
        a = Image.new("L", (400, 100)); ImageDraw.Draw(a).text((10, 10), t, font=f, fill=255)
        b = Image.new("L", (400, 100)); ImageDraw.Draw(b).text((10, 10), "" * len(t), font=f, fill=255)
        return a.getbbox() is not None and ImageChops.difference(a, b).getbbox() is not None
    except Exception:
        return False


def find_font():
    c = glob.glob(str(VT / "**" / "*.ttf"), recursive=True) + glob.glob("/usr/share/fonts/**/*.[ot]tf", recursive=True)
    key = lambda p: (0 if any(k in p.lower() for k in ("arab", "amiri", "cairo", "tajawal", "naskh", "kufi", "almarai")) else 1,
                     0 if "bold" in p.lower() else 1, "mono" in p.lower(), p)
    for p in sorted(set(c), key=key):
        if _arabic_ok(p):
            return p
    return "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"


FONT = find_font()


def font(size):
    if RAQM_OK:
        return ImageFont.truetype(FONT, size, layout_engine=ImageFont.Layout.RAQM)
    return ImageFont.truetype(FONT, size, layout_engine=BASIC)


def tex_sign(key, lines, wpx, hpx, bg, fg, border=True):
    p = TEX / f"{key}.png"
    if p.exists():
        return p
    im = Image.new("RGB", (wpx, hpx), bg); d = ImageDraw.Draw(im)
    if border:
        d.rounded_rectangle([8, 8, wpx - 9, hpx - 9], radius=14, outline=fg, width=6)
    lh = (hpx - 30) / len(lines)
    for i, t in enumerate(lines):
        s = shape(t); size = int(lh * 0.8)
        while True:
            f = font(size); bb = d.textbbox((0, 0), s, font=f)
            if (bb[2] - bb[0] <= wpx * 0.84 and bb[3] - bb[1] <= lh * 0.8) or size <= 10:
                break
            size -= 3
        x = (wpx - (bb[2] - bb[0])) / 2 - bb[0]
        y = 15 + i * lh + (lh - (bb[3] - bb[1])) / 2 - bb[1]
        d.text((x, y), s, font=f, fill=fg)
    im.save(p)
    return p


def _grad(im, stops):
    d = ImageDraw.Draw(im); w, h = im.size
    cols = [(p, tuple(int(c[i:i + 2], 16) for i in (1, 3, 5))) for p, c in stops]
    for y in range(h):
        t = y / (h - 1)
        for (p0, c0), (p1, c1) in zip(cols, cols[1:]):
            if p0 <= t <= p1:
                k = (t - p0) / max(1e-6, p1 - p0)
                d.line([(0, y), (w, y)], fill=tuple(int(a + (b - a) * k) for a, b in zip(c0, c1)))
                break


def tex_sunset():
    p = TEX / "sunset.png"
    if p.exists():
        return p
    w, h = 2000, 600
    im = Image.new("RGB", (w, h)); _grad(im, [(0, "#5B4B9A"), (0.45, "#E9788A"), (0.75, "#FFA66B"), (1.0, "#FFD38A")])
    d = ImageDraw.Draw(im); d.ellipse([1180, 330, 1320, 470], fill="#FFF0B8")
    r = random.Random(3)
    for col, hmin, hmax, win in (("#9A6E96", 120, 300, None), ("#6A4F80", 60, 230, "#FFD98A")):
        x = -20
        while x < w:
            bw, bh = r.randint(70, 170), r.randint(hmin, hmax)
            d.rectangle([x, h - bh, x + bw, h], fill=col)
            if win:
                for _ in range(r.randint(0, 5)):
                    wx, wy = r.randint(x + 8, x + bw - 18), r.randint(h - bh + 10, h - 12)
                    d.rectangle([wx, wy, wx + 10, wy + 12], fill=win)
            x += bw + r.randint(0, 25)
    im.save(p)
    return p


def tex_wood():
    p = TEX / "wood.png"
    if p.exists():
        return p
    im = Image.new("RGB", (512, 512), "#B9824F"); d = ImageDraw.Draw(im); r = random.Random(5)
    for row in range(8):
        y0 = row * 64; x = -r.randint(0, 200)
        while x < 512:
            L = r.randint(160, 300)
            d.rectangle([x, y0, x + L, y0 + 63], fill=r.choice(["#B9824F", "#A87443", "#C38E5A", "#B07A49"]))
            d.line([(x, y0), (x, y0 + 63)], fill="#7A4F2E", width=3)
            x += L
        d.line([(0, y0), (512, y0)], fill="#7A4F2E", width=3)
    im.save(p)
    return p


# ---------------------------------------------------------------- bpy
import bpy, bmesh  # noqa: E402
from mathutils import Vector  # noqa: E402
from bpy_extras.object_utils import world_to_camera_view  # noqa: E402

sc = bpy.context.scene
for o in list(bpy.data.objects):
    bpy.data.objects.remove(o, do_unlink=True)
COL = sc.collection
CLOUDS = bpy.data.collections.new("clouds"); COL.children.link(CLOUDS)


def hex3(h):
    h = h.lstrip("#"); return tuple(int(h[i:i + 2], 16) / 255 for i in (0, 2, 4))


def lin(rgb):
    return tuple((c / 12.92) if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in (min(1, max(0, x)) for x in rgb))


def mul(rgb, t):
    return tuple(min(1.0, a * b) for a, b in zip(rgb, t))


MODES = {"day": dict(L=(-0.5, 0.3, 0.8), lit=(1, 1, 1), sh=(0.70, 0.72, 0.88)),
         "sunset": dict(L=(-0.5, 0.6, 0.62), lit=(1.0, 0.93, 0.82), sh=(0.60, 0.47, 0.56))}
MODE = ["day"]
_M = {}


def _nodes(m):
    try:
        m.use_nodes = True
    except Exception:
        pass
    nt = m.node_tree; nt.nodes.clear(); return nt


def M(h, shadow=None):
    """مادة toon بخطوتين (ظل/ضوء) بحسب MODE الحالي."""
    key = (h, shadow, MODE[0])
    if key in _M:
        return _M[key]
    md = MODES[MODE[0]]
    lit = mul(hex3(h), md["lit"]); shc = hex3(shadow) if shadow else mul(hex3(h), md["sh"])
    m = bpy.data.materials.new(f"t{h}{MODE[0]}"); nt = _nodes(m)
    geo = nt.nodes.new("ShaderNodeNewGeometry")
    dot = nt.nodes.new("ShaderNodeVectorMath"); dot.operation = "DOT_PRODUCT"
    dot.inputs[1].default_value = Vector(md["L"]).normalized()
    ramp = nt.nodes.new("ShaderNodeValToRGB"); cr = ramp.color_ramp; cr.interpolation = "CONSTANT"
    cr.elements[0].position = 0.0; cr.elements[0].color = (*lin(shc), 1)
    cr.elements[1].position = 0.06; cr.elements[1].color = (*lin(lit), 1)
    em = nt.nodes.new("ShaderNodeEmission"); em.inputs[1].default_value = 1.0
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    nt.links.new(geo.outputs["Normal"], dot.inputs[0])
    nt.links.new(dot.outputs["Value"], ramp.inputs[0])
    nt.links.new(ramp.outputs[0], em.inputs[0])
    nt.links.new(em.outputs[0], out.inputs[0])
    _M[key] = m
    return m


def E(h, strength=1.0):
    key = ("E", h, strength)
    if key in _M:
        return _M[key]
    m = bpy.data.materials.new(f"e{h}"); nt = _nodes(m)
    em = nt.nodes.new("ShaderNodeEmission"); em.inputs[0].default_value = (*lin(hex3(h)), 1); em.inputs[1].default_value = strength
    out = nt.nodes.new("ShaderNodeOutputMaterial"); nt.links.new(em.outputs[0], out.inputs[0])
    _M[key] = m
    return m


def IM(path, strength=1.0):
    key = ("I", str(path), strength)
    if key in _M:
        return _M[key]
    m = bpy.data.materials.new(f"i{Path(path).stem}"); nt = _nodes(m)
    tx = nt.nodes.new("ShaderNodeTexImage"); tx.image = bpy.data.images.load(str(path), check_existing=True)
    tx.extension = "REPEAT"
    em = nt.nodes.new("ShaderNodeEmission"); em.inputs[1].default_value = strength
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    nt.links.new(tx.outputs["Color"], em.inputs[0]); nt.links.new(em.outputs[0], out.inputs[0])
    _M[key] = m
    return m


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


def box(c, s, m, rot=None, col=None, name="box"):
    bm = bmesh.new(); bmesh.ops.create_cube(bm, size=1.0)
    for v in bm.verts:
        v.co = Vector((v.co.x * s[0], v.co.y * s[1], v.co.z * s[2]))
    return _obj(name, _me(name, bm), m, c, rot, col=col)


def cyl(c, r, h, m, seg=16, r2=None, rot=None, col=None, name="cyl"):
    bm = bmesh.new()
    bmesh.ops.create_cone(bm, cap_ends=True, cap_tris=False, segments=seg, radius1=r, radius2=(r if r2 is None else r2), depth=h)
    for f in bm.faces:
        f.smooth = len(f.verts) == 4
    return _obj(name, _me(name, bm), m, c, rot, col=col)


def ball(c, r, m, scale=None, sub=2, col=None, name="ball"):
    bm = bmesh.new(); bmesh.ops.create_icosphere(bm, subdivisions=sub, radius=r)
    for f in bm.faces:
        f.smooth = True
    return _obj(name, _me(name, bm), m, c, scale=scale, col=col)


def quad(verts, m, uvs=((0, 0), (1, 0), (1, 1), (0, 1)), loc=(0, 0, 0), rot=None, name="quad"):
    me = bpy.data.meshes.new(name); me.from_pydata([tuple(v) for v in verts], [], [(0, 1, 2, 3)]); me.update()
    uvl = me.uv_layers.new(name="UVMap")
    for i, uv in enumerate(uvs):
        uvl.data[i].uv = uv
    return _obj(name, me, m, loc, rot)


def img_plane(c, w, h, yaw, path, strength=None):
    """مستوٍ عمودي بصورة؛ العمودي على وجهه = (sin yaw, -cos yaw). يُعتَم قليلًا إن كان في جهة الظل."""
    n = Vector((math.sin(yaw), -math.cos(yaw), 0))
    strength = strength or (1.0 if n.dot(Vector(MODES[MODE[0]]["L"]).normalized()) > 0.05 else 0.8)
    v = [(-w / 2, 0, -h / 2), (w / 2, 0, -h / 2), (w / 2, 0, h / 2), (-w / 2, 0, h / 2)]
    return quad(v, IM(path, strength), loc=c, rot=(0, 0, yaw), name="sign")


def wire(p0, p1, sag, m, n=12):
    cu = bpy.data.curves.new("wire", "CURVE"); cu.dimensions = "3D"; cu.bevel_depth = 0.02; cu.bevel_resolution = 1
    sp = cu.splines.new("POLY"); sp.points.add(n)
    for i in range(n + 1):
        t = i / n; p = Vector(p0).lerp(Vector(p1), t); p.z -= 4 * sag * t * (1 - t)
        sp.points[i].co = (p.x, p.y, p.z, 1.0)
    cu.materials.append(m)
    o = bpy.data.objects.new("wire", cu); COL.objects.link(o); return o


# ---------------------------------------------------------------- البيئة
rng = random.Random(7)
WALLS = ["#F6E7C8", "#F7CDBA", "#CFE4F2", "#E6D8F2", "#FFF1B8", "#D7EFD5", "#F4BFA8", "#EAD9C6", "#BFD9EA", "#F9DCE4"]
TRIMS = ["#7B8DB8", "#B8695A", "#8E7BB0", "#5E9C8F", "#C9A15A", "#6F86A6"]
AWNS = ["#E5554C", "#3FA87C", "#3E7FD0", "#F2B23B", "#F07F4A", "#9A63C9", "#2FB3B8"]
ROOFS = ["#C0584B", "#4F6E9E", "#6A7F5A", "#7D5BA6"]
SHOPS = {
    "مخبز": dict(board="#8B5A3C", fg="#FFF3D6", awn="#E5554C", wall="#FFF1D6", kind="bakery", floors=2),
    "مقهى": dict(board="#2E4A47", fg="#F7E7C9", awn="#2F8F6F", wall="#F2D7C4", kind="cafe", floors=3),
    "زهور": dict(board="#FFFFFF", fg="#D9467A", awn="#F28AB0", wall="#E9F4E4", kind="flowers"),
    "فواكه": dict(board="#FFF4D2", fg="#E0602F", awn="#F2B23B", kind="fruit"),
    "كتب": dict(board="#3D5A8A", fg="#FFFFFF"), "ملابس": dict(board="#FFFFFF", fg="#6A4FA0"),
    "حلويات": dict(board="#FFD6E2", fg="#C2416C"), "صيدلية": dict(board="#FFFFFF", fg="#2E9E6A"),
    "شاي": dict(board="#5B3A29", fg="#F7E7C9"),
}
RIGHT = [(-17, 6.5, "ملابس"), (-10.5, 6.5, None), (-4, 6.0, "فواكه"), (2, 8, None), (10, 8, "مخبز"), (18, 7, "حلويات"),
         (25, 6, None), (31, 8, "كتب"), (39, 7, None), (46, 8, "صيدلية"), (54, 7, None), (61, 8, None), (69, 7, None), (76, 9, None)]
LEFT = [(-17, 6, None), (-11, 7.5, "شاي"), (-3.5, 7, None), (3.5, 8, "زهور"), (11.5, 6.5, None), (18, 7, "ملابس"), (25, 8, "مقهى"),
        (33, 7, None), (40, 8, "كتب"), (48, 6, None), (54, 8, "فواكه"), (62, 7, None), (69, 8, None), (77, 8, None)]


def building(s, y0, w, word=None):
    sh = SHOPS.get(word, {})
    floors = sh.get("floors") or rng.choice([2, 3, 3])
    wall = sh.get("wall") or rng.choice(WALLS); trim = rng.choice(TRIMS); awn = sh.get("awn") or rng.choice(AWNS)
    off = 0.0 if word else rng.choice([0.0, 0.0, 0.3, 0.5])
    fx, depth = 7.0 + off, 9.0
    Hb = 4.3 + (floors - 1) * 3.2
    X = lambda out: s * (fx - out)
    yc = y0 + w / 2
    box((s * (fx + depth / 2), yc, Hb / 2), (depth, w - 0.04, Hb), M(wall), name="bld")
    box((s * (fx + (depth - 0.25) / 2), yc, Hb + 0.15), (depth + 0.25, w, 0.3), M(trim))
    if rng.random() < 0.3:  # سقف مائل
        a, b = fx - 0.3, fx + depth
        vs = [(s * a, y0, Hb + 0.3), (s * b, y0, Hb + 0.3), (s * (a + b) / 2, y0, Hb + 2.2),
              (s * a, y0 + w, Hb + 0.3), (s * b, y0 + w, Hb + 0.3), (s * (a + b) / 2, y0 + w, Hb + 2.2)]
        me = bpy.data.meshes.new("roof"); me.from_pydata(vs, [], [(0, 1, 2), (3, 5, 4), (0, 3, 4, 1), (1, 4, 5, 2), (2, 5, 3, 0)])
        me.update(); _obj("roof", me, M(rng.choice(ROOFS)), (0, 0, 0))
    else:
        if rng.random() < 0.3:
            cyl((s * (fx + depth * 0.6), y0 + w * 0.6, Hb + 1.0), 0.7, 1.4, M("#DDE3EA"))
        if rng.random() < 0.25:
            cyl((s * (fx + 2), y0 + w * 0.3, Hb + 1.3), 0.03, 2.0, M("#6B7280"))
    box((X(0.06), yc, 4.2), (0.12, w - 0.04, 0.18), M(trim))
    shop = bool(word) or rng.random() < 0.5
    if shop:
        box((X(0.02), yc, 1.42), (0.04, w - 1.0, 2.55), E("#FFE8BE") if word else M("#6F7FA6"))
        n = max(1, int((w - 1.0) / 1.6))
        for i in range(n + 1):
            box((X(0.07), y0 + 0.5 + i * (w - 1.0) / n, 1.42), (0.1, 0.1, 2.55), M(trim))
        box((X(0.07), yc, 2.25), (0.1, w - 1.0, 0.08), M(trim))
        box((X(0.08), yc, 0.45), (0.16, w - 1.0, 0.6), M(trim))
        box((X(0.78), yc, 2.85), (1.5, w - 0.5, 0.07), M(awn), rot=(0, -s * 0.32, 0))
        box((X(1.5), yc, 2.5), (0.05, w - 0.5, 0.28), M(awn))
        k = 0
        while 0.25 + (k + 1) * 0.5 <= w - 0.25:
            if k % 2:
                box((X(1.53), y0 + 0.5 + k * 0.5, 2.5), (0.02, 0.5, 0.28), M("#FFFFFF"))
            k += 1
        if word:
            bw = min(w - 1.4, 4.5)
            box((X(0.08), yc, 3.58), (0.14, bw, 0.78), M(sh.get("board", "#FFFFFF")))
            p = tex_sign(f"sign_{word}", [word], int(160 * (bw - 0.16) / 0.64), 160, sh.get("board", "#FFFFFF"), sh.get("fg", "#333333"))
            img_plane((X(0.16), yc, 3.58), bw - 0.16, 0.64, -s * math.pi / 2, p)
    else:
        box((X(0.04), y0 + w * 0.38, 1.45), (0.08, w * 0.55, 2.6), M("#C9CFD9"))
        for k in range(6):
            box((X(0.09), y0 + w * 0.38, 0.4 + k * 0.4), (0.02, w * 0.55, 0.04), M("#A9B1BF"))
        box((X(0.04), y0 + w * 0.82, 1.15), (0.08, 1.0, 2.0), M(rng.choice(["#8B5A3C", "#5E7BA6"])))
        box((X(0.4), y0 + w * 0.82, 2.3), (0.8, 1.4, 0.08), M(trim))
    glass = "#A9D8F2"
    for f in range(1, floors):
        zc = 4.3 + (f - 1) * 3.2 + 1.55
        nwin = max(1, int((w - 0.6) / 2.2)); sp = w / nwin
        balcony = rng.random() < 0.28
        for i in range(nwin):
            u = y0 + (i + 0.5) * sp
            box((X(0.03), u, zc), (0.06, 1.3, 1.55), M(trim))
            box((X(0.06), u, zc), (0.06, 1.08, 1.33), M(glass))
            if rng.random() < 0.45:
                box((X(0.1), u - 0.28, zc + 0.2), (0.03, 0.5, 0.85), M(rng.choice(["#FFF6E0", "#F7C6C6", "#FFF0B0"])))
            box((X(0.12), u, zc - 0.82), (0.24, 1.45, 0.08), M(trim))
            if not balcony and rng.random() < 0.25:
                box((X(0.3), u + 0.2, zc - 1.25), (0.5, 0.75, 0.45), M("#E6E9EE"))
        if balcony:
            box((X(0.5), yc, zc - 1.0), (1.0, w - 0.8, 0.12), M(trim))
            box((X(0.97), yc, zc - 0.5), (0.06, w - 0.8, 0.9), M(rng.choice(["#FFFFFF", wall])))
    kind = sh.get("kind")
    if kind == "bakery":
        box((X(0.45), yc, 0.6), (0.6, w - 3.0, 0.9), M("#B5835A"))
        box((X(0.45), yc, 1.07), (0.66, w - 2.9, 0.04), M("#FFFFFF"))
        for i in range(7):
            ball((X(0.45), y0 + 1.8 + i * (w - 3.6) / 6, 1.17), 0.16, M(rng.choice(["#D9934A", "#C77A34", "#E6B06A"])), scale=(1, 1.7, 0.65))
        for u in (y0 + 1.0, y0 + w - 1.0):
            cyl((X(0.45), u, 0.95), 0.25, 0.22, M("#C9A06A"))
        box((X(1.7), y0 + w - 0.9, 0.62), (0.06, 0.62, 0.9), M("#5B3A29"))
        img_plane((X(1.74), y0 + w - 0.9, 0.66), 0.52, 0.75, -s * math.pi / 2,
                  tex_sign("aboard_bread", ["خبز", "طازج"], 280, 400, "#2F3B33", "#F7F1DC"))
    elif kind == "flowers":
        box((X(0.5), yc, 0.45), (0.8, w - 2.5, 0.6), M("#9C7A5B"))
        for i in range(8):
            u = y0 + 1.6 + i * (w - 3.2) / 7
            cyl((X(0.5), u, 0.88), 0.17, 0.26, M("#8FA3B8"))
            ball((X(0.5), u, 1.08), 0.16, M("#5DBB63"), sub=1)
            for j in range(3):
                ball((X(0.5 + rng.uniform(-0.1, 0.1)), u + rng.uniform(-0.1, 0.1), 1.15 + j * 0.06), rng.uniform(0.08, 0.11),
                     M(rng.choice(["#FF7FA8", "#FFD34D", "#FF5A5A", "#FFFFFF", "#B48CFF", "#FF9F45"])), sub=1)
    elif kind == "fruit":
        for i in range(5):
            u = y0 + 1.2 + i * (w - 2.4) / 4
            box((X(0.5), u, 0.55), (0.6, 0.6, 0.8), M("#C9A06A"))
            fc = rng.choice(["#FF8C1A", "#E8322E", "#9BD44A", "#FFD23F"])
            for j in range(6):
                ball((X(0.4 + (j % 2) * 0.2), u - 0.18 + (j // 2) * 0.18, 1.02), 0.09, M(fc), sub=1)
    elif kind == "cafe":
        tx = X(1.9)
        cyl((tx, yc, 0.88), 0.4, 0.04, M("#FFFFFF")); cyl((tx, yc, 0.52), 0.04, 0.72, M("#5A5F6B"))
        for du in (-0.75, 0.75):
            box((tx, yc + du, 0.62), (0.42, 0.42, 0.05), M("#3F6E5C"))
            box((tx, yc + du * 1.25, 0.88), (0.42, 0.05, 0.5), M("#3F6E5C"))
            box((tx, yc + du, 0.38), (0.06, 0.06, 0.46), M("#5A5F6B"))
        box((X(1.5), y0 + 0.9, 0.62), (0.06, 0.62, 0.9), M("#5B3A29"))
        img_plane((X(1.54), y0 + 0.9, 0.66), 0.52, 0.75, -s * math.pi / 2,
                  tex_sign("aboard_coffee", ["قهوة"], 280, 400, "#2F3B33", "#F7F1DC"))


def lamp(x, y, s):
    pc = M("#4B5468")
    cyl((x, y, 0.15 + 2.3), 0.07, 4.6, pc)
    box((x - s * 0.45, y, 4.7), (0.9, 0.08, 0.08), pc)
    cyl((x - s * 0.85, y, 4.55), 0.22, 0.25, pc, r2=0.1)
    ball((x - s * 0.85, y, 4.4), 0.12, E("#FFF3C4"), sub=1)


def tree(x, y, z=0.15, k=1.0):
    box((x, y, z + 0.25), (0.9, 0.9, 0.5), M("#B98C64"))
    cyl((x, y, z + 0.5 + 1.1 * k), 0.09, 2.2 * k, M("#7A5638"))
    for dx, dy, dz, r in [(0, 0, 2.6, 0.85), (0.45, 0.2, 2.3, 0.6), (-0.4, -0.25, 2.35, 0.62), (0.05, -0.1, 3.05, 0.6)]:
        ball((x + dx * k, y + dy * k, z + dz * k), r * k, M("#5DBB63", shadow="#3F9A62"))


def upole(x, y, transformer=False):
    cyl((x, y, 0.15 + 4.25), 0.13, 8.5, M("#9AA1AE"), r2=0.1)
    box((x, y, 8.0), (1.8, 0.12, 0.12), M("#6B7280"))
    for dx in (-0.8, 0.8):
        cyl((x + dx, y, 8.12), 0.04, 0.14, M("#E8E8E8"))
    if transformer:
        cyl((x + 0.35, y + 0.25, 6.6), 0.3, 1.0, M("#8E96A3"))
    return [(x - 0.8, y, 8.15), (x + 0.8, y, 8.15), (x, y, 7.7)]


def cloud(cx, cy, cz, k):
    r = random.Random(int(cx * 7 + cy * 3 + cz))
    for _ in range(6):
        ball((cx + r.uniform(-1.6, 1.6) * k, cy + r.uniform(-0.6, 0.6) * k, cz + r.uniform(-0.3, 0.7) * k), r.uniform(0.9, 1.5) * k,
             M("#FFFFFF", shadow="#C9D7EF"), scale=(1.4, 1, 0.8), col=CLOUDS)


def station():
    wallc, trim = "#EFE6D2", "#5D74A8"
    box((0, -29.75, 4.25), (26, 5.5, 8.5), M(wallc))
    for s in (-1, 1):
        box((s * 8.25, -24.75, 4.25), (9.5, 4.5, 8.5), M(wallc))
        for xc in (5.0, 7.0, 9.0, 11.0):
            for zc in (2.0, 6.6):
                if zc == 6.6 and s * xc * s < 6.0 and abs(s * xc) < 6.0:
                    continue
                box((s * xc, -22.48, zc), (1.3, 0.08, 1.4), M(trim))
                box((s * xc, -22.44, zc), (1.08, 0.08, 1.18), M("#A9D8F2"))
    box((0, -24.75, 6.15), (7, 4.5, 4.7), M(wallc))
    box((0, -27.25, 8.65), (26.6, 10.6, 0.3), M(trim))
    box((0, -24.75, 0.075), (7, 4.5, 0.15), M("#D9D2C6"))
    box((0, -26.95, 1.95), (6.8, 0.1, 3.6), M("#7F8DB5"))
    box((0, -26.88, 2.7), (3.2, 0.06, 0.8), E("#2B3550"))
    for xg in (-2.6, -0.9, 0.9, 2.6):
        box((xg, -24.8, 0.65), (0.3, 1.4, 1.0), M("#C5CFE3"))
        box((xg, -24.3, 1.18), (0.3, 0.25, 0.06), E("#7FE3A0"))
    for yl in (-23.5, -25.5):
        box((0, yl, 3.75), (5.5, 0.25, 0.05), E("#FFF5D6"))
    box((0, -20.4, 4.0), (13, 3.8, 0.22), M(trim))
    for xp in (-6.0, 6.0):
        cyl((xp, -18.9, 2.05), 0.14, 3.8, M("#DDE3EA"))
    box((0, -22.42, 5.6), (7.6, 0.15, 1.5), M("#2F6DB5"))
    img_plane((0, -22.33, 5.6), 7.3, 1.25, math.pi, tex_sign("sign_station", ["محطة"], 1168, 200, "#2F6DB5", "#FFFFFF"))
    cyl((8.5, -22.42, 5.6), 0.8, 0.12, M("#3B4563"), rot=(math.pi / 2, 0, 0))
    cyl((8.5, -22.36, 5.6), 0.68, 0.12, M("#FFFFFF"), rot=(math.pi / 2, 0, 0))
    box((8.5, -22.28, 5.85), (0.06, 0.02, 0.5), M("#222222"))
    box((8.68, -22.28, 5.6), (0.36, 0.02, 0.07), M("#222222"))
    box((0, -19.8, 0.075), (28, 5.6, 0.15), M("#E2D6C3"))
    for i, c in enumerate(("#D9443F", "#3C7CD6")):
        x = 10.0 + i * 1.1
        box((x, -22.15, 1.05), (1.0, 0.7, 1.8), M(c))
        box((x, -21.79, 1.3), (0.8, 0.02, 0.8), E("#EAF4FF"))
    box((-9, -21.4, 0.62), (2.2, 0.5, 0.08), M("#B5835A"))
    for dx in (-0.9, 0.9):
        box((-9 + dx, -21.4, 0.38), (0.08, 0.4, 0.46), M("#4B5468"))
    for xt in (-12.0, 12.0):
        tree(xt, -18.6)


def cafe_interior():
    MODE[0] = "sunset"
    x0 = 200.0
    quad([(195, 0, 0), (205, 0, 0), (205, 8, 0), (195, 8, 0)], IM(tex_wood(), 0.95), uvs=((0, 0), (5, 0), (5, 4), (0, 4)), name="floor")
    box((x0, 4, -0.12), (10.4, 8.4, 0.2), M("#8B5A3C"))
    for sx in (-1, 1):
        box((x0 + sx * 5.15, 4, 1.6), (0.3, 8.4, 3.5), M("#F3D9B1"))
        box((x0 + sx * 4.97, 4, 0.5), (0.06, 8, 1.0), M("#9C6B4A"))
    box((x0, 4, 3.35), (10.6, 8.4, 0.3), M("#F6E6CC"))
    for yb in (2.0, 4.0, 6.0):
        box((x0, yb, 3.12), (10, 0.2, 0.2), M("#8B5A3C"))
    box((x0, 8.15, 0.45), (10, 0.3, 0.9), M("#F3D9B1")); box((x0, 8.15, 2.9), (10, 0.3, 0.6), M("#F3D9B1"))
    for a, b in ((195, 195.8), (198.2, 198.8), (201.2, 201.8), (204.2, 205)):
        box(((a + b) / 2, 8.15, 1.75), (b - a, 0.3, 1.7), M("#F3D9B1"))
    for a, b in ((195.8, 198.2), (198.8, 201.2), (201.8, 204.2)):
        box(((a + b) / 2, 8.05, 1.75), (0.06, 0.08, 1.7), M("#6B4A35"))
        box(((a + b) / 2, 8.05, 1.95), (b - a, 0.08, 0.06), M("#6B4A35"))
    box((x0, 7.9, 0.92), (10, 0.25, 0.06), M("#C99A6B"))
    img_plane((x0, 8.9, 1.8), 12, 3.6, 0.0, tex_sunset(), 1.0)
    img_plane((x0, 7.98, 2.9), 1.6, 0.42, 0.0, tex_sign("sign_cafe_in", ["مقهى"], 610, 160, "#5B3A29", "#FFE9B8"))
    box((195.8, 3.0, 0.5), (1.0, 4.0, 1.0), M("#8B5A3C")); box((195.8, 3.0, 1.03), (1.1, 4.1, 0.06), M("#EADBC4"))
    box((195.7, 2.0, 1.31), (0.5, 0.6, 0.5), M("#C2C8D0"))
    for i in range(4):
        cyl((195.8, 2.8 + i * 0.25, 1.11), 0.05, 0.1, M("#FFFFFF"))
    cyl((195.8, 4.4, 1.12), 0.15, 0.12, M("#F4C2C2"))
    for z in (1.8, 2.3):
        box((195.15, 3.0, z), (0.3, 3.0, 0.05), M("#8B5A3C"))
        for i in range(6):
            cyl((195.15, 1.8 + i * 0.48, z + 0.1), 0.07, 0.16, M(rng.choice(["#E7B75F", "#C9E4F2", "#F2A07B", "#9CCB8A"])))
    box((195.03, 6.3, 1.9), (0.04, 1.55, 1.25), M("#8B5A3C"))
    img_plane((195.07, 6.3, 1.9), 1.4, 1.1, math.pi / 2, tex_sign("menu", ["قهوة", "شاي", "كعك"], 500, 400, "#2E4A47", "#F7E7C9"))
    box((204.97, 4.5, 1.9), (0.04, 1.0, 0.7), M("#F2B880")); box((204.94, 4.5, 1.9), (0.05, 0.85, 0.55), M("#7FB3C9"))
    for tx, ty in ((198.3, 3.3), (201.6, 2.6), (198.6, 6.0), (202.0, 5.8)):
        cyl((tx, ty, 0.74), 0.45, 0.05, M("#C99A6B")); cyl((tx, ty, 0.37), 0.05, 0.72, M("#5A3E2E")); cyl((tx, ty, 0.015), 0.25, 0.03, M("#5A3E2E"))
        for dx in (-0.75, 0.75):
            box((tx + dx, ty, 0.46), (0.42, 0.42, 0.05), M("#D9A066"))
            box((tx + dx, ty, 0.22), (0.3, 0.3, 0.44), M("#5A3E2E"))
            box((tx + dx * 1.25, ty, 0.73), (0.05, 0.42, 0.5), M("#3F6E5C"))
        cyl((tx, ty, 2.95), 0.01, 0.8, M("#333333"))
        cyl((tx, ty, 2.45), 0.25, 0.22, M("#2F4F4F"), r2=0.08)
        ball((tx, ty, 2.33), 0.09, E("#FFE7A6"), sub=1)
    for px in (195.6, 204.4):
        cyl((px, 7.4, 0.25), 0.25, 0.5, M("#C26A4A"))
        for dz, r in ((0.75, 0.35), (1.05, 0.28)):
            ball((px, 7.4, dz), r, M("#5DBB63"))
    MODE[0] = "day"


def build_city():
    MODE[0] = "day"
    box((0, 40, -0.06), (400, 400, 0.1), M("#C9CFD6"))
    box((0, 36.5, -0.05), (7, 107, 0.1), M("#8C93A6"))
    for s in (-1, 1):
        box((s * 5.55, 36.5, 0.075), (4.1, 107, 0.15), M("#E3D3BC"))
        box((s * 3.6, 36.5, 0.085), (0.2, 107, 0.17), M("#F1EEE8"))
        box((s * 3.25, 36.5, 0.005), (0.12, 107, 0.01), M("#FFFFFF"))
    x = -3.0
    while x <= 3.01:
        box((x, -14.0, 0.006), (0.45, 2.0, 0.012), M("#FFFFFF")); x += 0.8
    for y0, w, word in RIGHT:
        building(1, y0, w, word)
    for y0, w, word in LEFT:
        building(-1, y0, w, word)
    poles = {1: [], -1: []}
    for s, base in ((1, -12.0), (-1, -1.5)):
        y = base; i = 0
        while y < 86:
            poles[s].append(upole(s * 3.75, y, transformer=(i % 2 == 1))); y += 21; i += 1
    for s in (1, -1):
        for a, b in zip(poles[s], poles[s][1:]):
            for i in range(3):
                wire(a[i], b[i], 0.35, M("#2E3440"))
    for a, b in zip(poles[1], poles[-1]):
        wire(a[2], b[2], 0.6, M("#2E3440"))
    pole_y = {s: [p[2][1] for p in poles[s]] for s in poles}
    clear = lambda s, y: all(abs(y - py) > 2.0 for py in pole_y[s])
    for s, base in ((1, -10.0), (-1, -3.0)):
        y = base
        while y < 86:
            if clear(s, y):
                lamp(s * 3.85, y, s)
            y += 14
    for s, base in ((1, -3.0), (-1, 4.0)):
        y = base
        while y < 86:
            if clear(s, y) and not (s == 1 and 8 <= y <= 20):
                tree(s * 4.1, y)
            y += 14
    box((-5.0, -8.0, 0.75), (0.5, 0.5, 1.2), M("#E2463F"))
    box((-6.2, 20.0, 1.05), (0.7, 1.0, 1.8), M("#3C7CD6")); box((-5.84, 20.0, 1.3), (0.02, 0.8, 0.8), E("#EAF4FF"))
    station()
    r = random.Random(11); x = -70.0
    while x < 70:
        w = r.uniform(6, 14); h = r.uniform(10, 28); y = r.uniform(100, 122)
        box((x + w / 2, y + 6, h / 2), (w, 12, h), M(r.choice(["#B9CCE6", "#C6D5EC", "#AFC3E0", "#D0DCEF"]), shadow="#A9BCD9"))
        x += w + r.uniform(0, 2)
    ball((0, 190, -30), 70, M("#A4D1A8", shadow="#8FC0A0"), scale=(2.2, 1, 0.75), sub=3)
    for c in ((-40, 170, 55, 8), (25, 190, 68, 10), (70, 160, 45, 7), (-85, 210, 75, 12), (5, 150, 42, 6),
              (-30, -150, 50, 9), (40, -170, 62, 10)):
        cloud(*c)


def make_world(name, stops):
    w = bpy.data.worlds.new(name)
    try:
        w.use_nodes = True
    except Exception:
        pass
    nt = w.node_tree; nt.nodes.clear()
    tc = nt.nodes.new("ShaderNodeTexCoord"); sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    ramp = nt.nodes.new("ShaderNodeValToRGB"); bg = nt.nodes.new("ShaderNodeBackground"); out = nt.nodes.new("ShaderNodeOutputWorld")
    els = ramp.color_ramp.elements
    els[0].position = stops[0][0]; els[0].color = (*lin(hex3(stops[0][1])), 1)
    els[1].position = stops[-1][0]; els[1].color = (*lin(hex3(stops[-1][1])), 1)
    for p, c in stops[1:-1]:
        e = els.new(p); e.color = (*lin(hex3(c)), 1)
    nt.links.new(tc.outputs["Generated"], sep.inputs[0]); nt.links.new(sep.outputs["Z"], ramp.inputs[0])
    nt.links.new(ramp.outputs[0], bg.inputs[0]); nt.links.new(bg.outputs[0], out.inputs[0])
    return w


WORLDS = {"day": make_world("day", [(0.0, "#E4F3FF"), (0.12, "#BFE2FF"), (0.45, "#6FB6F2"), (1.0, "#3D8FE0")]),
          "sunset": make_world("sunset", [(0.0, "#FFC98A"), (0.2, "#F2907A"), (0.6, "#7A63AA"), (1.0, "#4A4A8A")])}

# ---------------------------------------------------------------- الكاميرات
PLATES = {
    "street_wide": dict(loc=(0.6, -15.5, 4.0), tgt=(0.0, 25.0, 2.4), lens=20, want=230, note="wide establishing, camera 4m"),
    "street_eye": dict(loc=(-2.6, -1.0, 1.5), tgt=(3.2, 16.0, 2.0), lens=30, want=420, note="eye level 1.5m toward bakery side"),
    "street_high": dict(loc=(-4.0, 1.0, 12.5), tgt=(1.5, 20.0, 0.0), lens=22, want=240, note="high angle looking down"),
    "street_low": dict(loc=(-1.0, 4.0, 0.32), tgt=(0.6, 16.0, 2.6), lens=18, want=560, note="low angle looking up, wires and sky"),
    "bakery": dict(loc=(0.3, 13.8, 1.1), tgt=(7.0, 14.2, 1.7), lens=26, want=560, note="bakery facade, display table and A-board"),
    "cafe": dict(loc=(203.7, 0.55, 1.3), tgt=(199.0, 7.6, 1.2), lens=24, want=560, area="cafe", mode="sunset",
                 note="cafe interior at sunset, warm light"),
    "station": dict(loc=(2.5, -8.5, 1.6), tgt=(-0.5, -22.0, 3.4), lens=24, want=400, note="station exit plaza"),
}
DOLLY = dict(loc0=(-1.2, -5.0, 1.6), loc1=(-0.8, 3.0, 1.6), tgt0=(1.6, 28.0, 2.6), tgt1=(2.2, 36.0, 2.6), lens=26, frames=150)


def aim(o, loc, tgt):
    o.location = loc
    o.rotation_euler = (Vector(tgt) - Vector(loc)).to_track_quat("-Z", "Y").to_euler()


def make_cam(name, loc, tgt, lens):
    cd = bpy.data.cameras.new(name); cd.lens = lens; cd.clip_start = 0.05; cd.clip_end = 800
    o = bpy.data.objects.new(name, cd); COL.objects.link(o); aim(o, loc, tgt); return o


def dolly_pose(f):
    t = (f - 1) / (DOLLY["frames"] - 1); t = t * t * (3 - 2 * t)
    L = lambda a, b: tuple(x + (y - x) * t for x, y in zip(DOLLY[a], DOLLY[b]))
    return L("loc0", "loc1"), L("tgt0", "tgt1")


def walkable(area, x, y):
    if area == "cafe":
        return 196.7 < x < 204.6 and 0.4 < y < 7.4
    if y < -17:
        return -21.6 < y and abs(x) < 11.5
    return y < 88 and abs(x) < 6.4


def ground_z(area, x, y):
    if area == "cafe":
        return 0.0
    return 0.15 if (y < -17 or abs(x) > 3.5) else 0.0


def proj(cam, p):
    v = world_to_camera_view(sc, cam, Vector(p)); return v.x * W, (1 - v.y) * H, v.z


def plate_layout(cam, cfg):
    area = cfg.get("area", "street")
    bpy.context.view_layer.update()
    loc = Vector(cfg["loc"]); fwd = Vector(cfg["tgt"]) - loc; fwd.z = 0; fwd.normalize()
    right = Vector((fwd.y, -fwd.x, 0))
    best = fb = None
    d = 40.0
    while d > 0.5:
        p = loc + fwd * d + right * cfg.get("lat", 0.0)
        if walkable(area, p.x, p.y):
            gz = ground_z(area, p.x, p.y)
            fx, fy, fz = proj(cam, (p.x, p.y, gz)); hx, hy, hz = proj(cam, (p.x, p.y, gz + 1.6))
            if fz > 0 and 0 <= fx <= W and fy <= H - 12 and hy >= 12:
                c = (d, p.copy(), gz, fy, fy - hy)
                if fb is None or c[4] > fb[4]:
                    fb = c
                if c[4] >= cfg["want"]:
                    best = c; break
        d -= 0.05
    if best is None:
        best = fb
    d, p, gz, fy, ch = best
    xs = []
    t = -25.0
    while t <= 25.0:
        q = p + right * t
        if walkable(area, q.x, q.y):
            qx, qy, qz = proj(cam, (q.x, q.y, ground_z(area, q.x, q.y)))
            if qz > 0 and 0 <= qx <= W:
                xs.append(qx)
        t += 0.05
    note = (f"stand ({p.x:.1f},{p.y:.1f}) ground_z {gz:.2f} dist {d:.1f}m; floor_y shifts a little between road (z0) "
            f"and sidewalk (z0.15); {cfg.get('note', '')}")
    return {"size": [W, H], "floor_y": int(round(fy)), "char_h": int(round(ch)),
            "x_range": [int(max(0, min(xs))), int(min(W, max(xs)))], "note": note}


def setup_render(samples, threads):
    r = sc.render; r.engine = "CYCLES"
    cy = sc.cycles; cy.device = "CPU"; cy.samples = samples
    for k, v in (("use_adaptive_sampling", False), ("use_denoising", True), ("denoiser", "OPENIMAGEDENOISE"), ("max_bounces", 0),
                 ("diffuse_bounces", 0), ("glossy_bounces", 0), ("transmission_bounces", 0), ("transparent_max_bounces", 2)):
        try:
            setattr(cy, k, v)
        except Exception as e:
            print("[cycles]", k, e, flush=True)
    r.resolution_x, r.resolution_y, r.resolution_percentage = W, H, 100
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
        ls.select_by_collection = True; ls.collection = CLOUDS; ls.collection_negation = "EXCLUSIVE"
    except Exception as e:
        print("[freestyle] collection filter:", e, flush=True)
    st = ls.linestyle; st.color = lin(hex3("#2A2438")); st.thickness = A.line
    try:
        if not any(m.type == "DISTANCE_FROM_CAMERA" for m in st.thickness_modifiers):
            tm = st.thickness_modifiers.new(name="dist", type="DISTANCE_FROM_CAMERA")
            tm.blend = "MULTIPLY"; tm.range_min = 10.0; tm.range_max = 80.0; tm.value_min = 1.0; tm.value_max = 0.5
    except Exception as e:
        print("[freestyle] thickness modifier:", e, flush=True)


def render_to(cam, path, samples, mode="day"):
    sc.world = WORLDS[mode]; sc.camera = cam; sc.cycles.samples = samples
    sc.render.filepath = str(path)
    bpy.ops.render.render(write_still=True)


# ---------------------------------------------------------------- البناء
t_build = time.time()
build_city()
cafe_interior()
CAMS = {n: make_cam(n, c["loc"], c["tgt"], c["lens"]) for n, c in PLATES.items()}
l0, t0 = dolly_pose(1)
DCAM = make_cam("street_dolly", l0, t0, DOLLY["lens"])
sc.render.resolution_x, sc.render.resolution_y, sc.render.resolution_percentage = W, H, 100
print(f"[city3d] built {len(bpy.data.objects)} objects in {time.time() - t_build:.1f}s; font={FONT}", flush=True)


def render_plate(n, path, samples):
    render_to(CAMS[n], path, samples, PLATES[n].get("mode", "day"))


def render_dolly(f, path, samples):
    l, t = dolly_pose(f); aim(DCAM, l, t); render_to(DCAM, path, samples, "day")


if A.worker:
    tasks = json.loads(Path(A.tasks_file).read_text())[A.index::A.n]
    setup_render(A.samples, A.threads)
    times = {}
    for kind, key in tasks:
        t1 = time.time()
        if kind == "still":
            render_plate(key, OUT / f"{key}.png", A.samples)
        else:
            render_dolly(key, OUT / "street_dolly" / f"{key:04d}.png", A.dolly_samples)
        times[f"{kind}:{key}"] = round(time.time() - t1, 2)
        print(f"[w{A.index}] {kind}:{key} {times[f'{kind}:{key}']}s", flush=True)
        Path(f"{A.tasks_file}.t{A.index}").write_text(json.dumps(times))
    sys.exit(0)

names = list(PLATES) if A.plates == "all" else [n for n in A.plates.split(",") if n]
layout = {n: plate_layout(CAMS[n], PLATES[n]) for n in names}
if not A.no_dolly:
    dl = dict(PLATES["street_eye"]); dl.update(loc=DOLLY["loc0"], tgt=DOLLY["tgt0"], want=420, note="frame 1 only; camera dollies 8m forward over 5s")
    aim(DCAM, *dolly_pose(1)); layout["street_dolly"] = plate_layout(DCAM, dl)
_lp = OUT / "layout.json"  # merge: a partial --plates run must not drop other plates
_merged = json.loads(_lp.read_text()) if _lp.exists() else {}
_merged.update(layout)
_lp.write_text(json.dumps(_merged, ensure_ascii=False, indent=1))
for n, v in layout.items():
    print(f"[layout] {n}: floor_y={v['floor_y']} char_h={v['char_h']} x_range={v['x_range']}", flush=True)

if A.test:
    td = Path(A.test_dir or OUT / "_test"); td.mkdir(parents=True, exist_ok=True)
    setup_render(4, A.threads); sc.render.resolution_percentage = 33
    for n in A.test.split(","):
        t1 = time.time(); render_plate(n, td / f"{n}.png", 4); print(f"[test] {n} {time.time() - t1:.1f}s", flush=True)
    t1 = time.time(); render_dolly(75, td / "dolly075.png", 4); print(f"[test] dolly75 {time.time() - t1:.1f}s", flush=True)
    sys.exit(0)

T0 = time.time()
DD = OUT / "street_dolly"
if not A.no_dolly:
    if DD.exists():
        shutil.rmtree(DD)
    DD.mkdir()


def run_workers(tasks, tag):
    tf = OUT / f"_tasks_{tag}.json"; tf.write_text(json.dumps(tasks))
    n = max(1, min(A.jobs, len(tasks)))
    thr = A.threads or max(1, (os.cpu_count() or 4) // n)
    cmd = [sys.executable, str(Path(__file__).resolve()), "--out", str(OUT), "--size", A.size, "--samples", str(A.samples),
           "--dolly-samples", str(A.dolly_samples), "--line", str(A.line), "--worker", "--tasks-file", str(tf), "--n", str(n),
           "--threads", str(thr)]
    procs = [subprocess.Popen(cmd + ["--index", str(i)]) for i in range(n)]
    rc = [p.wait() for p in procs]
    times = {}
    for i in range(n):
        p = Path(f"{tf}.t{i}")
        if p.exists():
            times.update(json.loads(p.read_text())); p.unlink()
    tf.unlink()
    if any(rc):
        raise SystemExit(f"worker failed: {rc}")
    return times


tasksA = [["still", n] for n in names]
if not A.no_dolly:
    tasksA += [["dolly", f] for f in range(1, DOLLY["frames"] + 1, 1 if A.dolly_fps == "30" else 2)]
tA = time.time(); times = run_workers(tasksA, "A"); wallA = time.time() - tA
dmode = "none"
wallB = 0.0
if not A.no_dolly:
    dmode = "30fps rendered"
    if A.dolly_fps != "30":
        evens = list(range(2, DOLLY["frames"] + 1, 2))
        estB = wallA / len(tasksA) * len(evens)
        if A.dolly_fps == "auto" and (time.time() - T0) + estB <= A.deadline:
            tB = time.time(); times.update(run_workers([["dolly", f] for f in evens], "B")); wallB = time.time() - tB
            dmode = "30fps rendered in two passes"
        else:
            for f in evens:
                shutil.copy(DD / f"{f - 1:04d}.png", DD / f"{f:04d}.png")
            dmode = f"15fps rendered, each frame doubled to 30fps (est. second pass {estB:.0f}s over deadline)"
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-framerate", "30", "-i", str(DD / "%04d.png"), "-c:v", "libx264",
                    "-pix_fmt", "yuv420p", "-crf", "18", str(OUT / "street_dolly.mp4")], check=True)

if A.sheet:
    items = [(n, OUT / f"{n}.png", layout.get(n)) for n in names]
    if not A.no_dolly:
        items += [(f"dolly f{f}", DD / f"{f:04d}.png", layout.get("street_dolly") if f == 1 else None) for f in (1, 75, 150)]
    tw, th, lab, cols = 480, 270, 26, 4
    rows = (len(items) + cols - 1) // cols
    sheet = Image.new("RGB", (cols * tw, rows * (th + lab)), "#202020"); d = ImageDraw.Draw(sheet)
    lf = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 15)
    k = tw / W
    for i, (n, p, lay) in enumerate(items):
        x, y = (i % cols) * tw, (i // cols) * (th + lab)
        label = n
        if p.exists():
            im = Image.open(p).convert("RGB").resize((tw, th)); d2 = ImageDraw.Draw(im)
            if lay:
                fy = lay["floor_y"] * k; x0, x1 = lay["x_range"]
                d2.line([(0, fy), (tw, fy)], fill=(255, 40, 40), width=2)
                cx = (x0 + x1) / 2 * k
                d2.line([(cx, fy), (cx, fy - lay["char_h"] * k)], fill=(40, 255, 80), width=3)
                d2.line([(x0 * k, fy - 6), (x0 * k, fy + 6)], fill=(255, 220, 0), width=2)
                d2.line([(x1 * k, fy - 6), (x1 * k, fy + 6)], fill=(255, 220, 0), width=2)
                label += f"  floor_y={lay['floor_y']} char_h={lay['char_h']}"
            sheet.paste(im, (x, y + lab))
        d.text((x + 6, y + 5), label, fill="white", font=lf)
    sheet.save(A.sheet)

stills = {k.split(":")[1]: v for k, v in times.items() if k.startswith("still:")}
dts = [v for k, v in times.items() if k.startswith("dolly:")]
timing = {"stills_s": stills, "still_mean_s": round(sum(stills.values()) / max(1, len(stills)), 1),
          "dolly_frames_rendered": len(dts), "dolly_mean_s": round(sum(dts) / max(1, len(dts)), 1), "dolly_mode": dmode,
          "phaseA_wall_s": round(wallA, 1), "phaseB_wall_s": round(wallB, 1), "total_wall_s": round(time.time() - T0, 1),
          "jobs": A.jobs, "samples": A.samples, "dolly_samples": A.dolly_samples, "size": [W, H], "line_px": A.line,
          "objects": len(bpy.data.objects), "font": FONT}
(OUT / "render_timing.json").write_text(json.dumps(timing, ensure_ascii=False, indent=1))
shutil.rmtree(TEX, ignore_errors=True)
print("[city3d] done", json.dumps(timing, ensure_ascii=False), flush=True)
