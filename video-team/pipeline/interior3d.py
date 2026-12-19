#!/usr/bin/env python3
"""interior3d.py - لوحات داخلية 3D بأسلوب أنمي (اليوم 9: "كعكة عيد الميلاد").

مطبخ شقة صغيرة + غرفة معيشة + ممر خارج باب الشقة + شرفة غروب على مدينة، كلها إجرائية في Blender:
Cycles CPU بمواد toon ذاتية الإضاءة (ظل/ضوء/لمعة، الاتجاه من النافذة) + خطوط Freestyle (مجموعة nofs مستثناة).
بقع شمس النافذة على الأرض والسجادة هندسة مسطحة (nofs)، وأشعة النافذة طبقة 2D بإسقاط الكاميرا الحقيقي.
نسخ الفوضى (kitchen_wide_mess, kitchen_eye_mess, counter_mess): طحين، رشاش عجين على الجدار والسقف، فرن متوهج،
ودخان cel ثنائي الدرجة 2D فوق الفرن، بنفس الكاميرا.

  python3 video-team/pipeline/interior3d.py --out <plates> --jobs 4 --sheet <check.png>
  python3 video-team/pipeline/interior3d.py --out <plates> --plates oven,counter_mess     # إعادة جزئية (layout/timing بالدمج)

layout.json: floor_y وchar_h بإسقاط القدم ونقطة 1.6م (world_to_camera_view)؛ أبعد موضع وقوف يحقق want.
oven/counter بلا ممثل كامل: floor_y = 1080 وchar_h = 1.6م بمقياس عمق الشيء المصوَّر (تقديري للنصف العلوي).
لا جسم غير nofs تحت z=0 (فحص "buried" يُطبع بعد كل بناء) كي لا يرسم Freestyle خطًا مدفونًا.
"""
import argparse, json, math, os, random, shutil, subprocess, sys, time
from pathlib import Path
from PIL import Image, ImageDraw, ImageFilter, ImageChops, ImageFont

ap = argparse.ArgumentParser()
ap.add_argument("--out", required=True)
ap.add_argument("--plates", default="all")
ap.add_argument("--samples", type=int, default=16)
ap.add_argument("--line", type=float, default=1.8)
ap.add_argument("--jobs", type=int, default=4)
ap.add_argument("--threads", type=int, default=0)
ap.add_argument("--sheet", default="")
ap.add_argument("--worker", action="store_true")
ap.add_argument("--tasks-file", default="")
ap.add_argument("--index", type=int, default=0)
A = ap.parse_args()
OUT = Path(A.out).resolve(); OUT.mkdir(parents=True, exist_ok=True)
TEX = OUT / "_tex"; TEX.mkdir(exist_ok=True)

import bpy, bmesh  # noqa: E402
from mathutils import Vector  # noqa: E402
from bpy_extras.object_utils import world_to_camera_view  # noqa: E402

W0, H0 = 1920, 1080
sc = bpy.context.scene
COL = sc.collection
NOFS = bpy.data.collections.new("nofs"); COL.children.link(NOFS)
ST = {"key": None, "room": None, "mess": False, "cams": {}, "beams": [], "smoke": [], "specks": [], "build_s": 0.0, "ls": None}
_M = {}


def nv(*v):
    x = Vector(v); x.normalize(); return x


def hexc(h):
    h = h.lstrip("#"); return tuple(int(h[i:i + 2], 16) / 255 for i in (0, 2, 4))


def hexi(h):
    return tuple(int(round(c * 255)) for c in hexc(h))


def lin(rgb):
    return tuple((c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4) for c in (max(0.0, min(1.0, v)) for v in rgb))


def tint(rgb, t):
    return tuple(a * b for a, b in zip(rgb, t))


SUN = nv(-0.25, 1.0, 0.12)  # اتجاه الشمس في الشرفة (نحو الشمس)
ROOMS = {
    "kitchen": dict(L=nv(-1, -0.15, 0.55), sh=(0.70, 0.62, 0.80), lit=(1.0, 0.98, 0.94), hi=(1.07, 1.02, 0.92), line="#4a3029", beam=(48, 36, 20)),
    "living": dict(L=nv(-1, -0.2, 0.5), sh=(0.70, 0.62, 0.80), lit=(1.0, 0.98, 0.94), hi=(1.07, 1.02, 0.92), line="#4a3029", beam=(46, 34, 18)),
    "hall": dict(L=nv(0.35, 0.6, 0.7), sh=(0.72, 0.64, 0.80), lit=(1.0, 0.96, 0.90), hi=(1.06, 1.0, 0.9), line="#42302b", beam=(52, 30, 18)),
    "balcony": dict(L=SUN, sh=(0.56, 0.47, 0.72), lit=(1.06, 0.82, 0.66), hi=(1.12, 0.9, 0.68), line="#3a2638", beam=(0, 0, 0)),
}


# ---------------------------------------------------------------- المواد
def _nt(m):
    try:
        m.use_nodes = True
    except Exception:
        pass
    nt = m.node_tree; nt.nodes.clear(); return nt


def set_ramp(ramp, stops, interp="LINEAR"):
    cr = ramp.color_ramp; cr.interpolation = interp; els = cr.elements
    els[0].position = stops[0][0]; els[0].color = (*lin(stops[0][1]), 1)
    els[1].position = stops[-1][0]; els[1].color = (*lin(stops[-1][1]), 1)
    for p, c in stops[1:-1]:
        e = els.new(p); e.color = (*lin(c), 1)


def T(h):
    """toon بخطوتين (ظل/ضوء) + لمعة، الاتجاه من مصدر ضوء الغرفة."""
    P = ROOMS[ST["room"]]; k = ("T", ST["room"], h)
    if k in _M:
        return _M[k]
    b = hexc(h); stops = [(0.0, tint(b, P["sh"])), (0.08, tint(b, P["lit"])), (0.8, tint(b, P["hi"]))]
    m = bpy.data.materials.new("toon"); nt = _nt(m); N = nt.nodes.new; Lk = nt.links.new
    geo = N("ShaderNodeNewGeometry"); dot = N("ShaderNodeVectorMath"); dot.operation = "DOT_PRODUCT"; dot.inputs[1].default_value = P["L"]
    ramp = N("ShaderNodeValToRGB"); set_ramp(ramp, stops, "CONSTANT")
    em = N("ShaderNodeEmission"); out = N("ShaderNodeOutputMaterial")
    Lk(geo.outputs["Normal"], dot.inputs[0]); Lk(dot.outputs["Value"], ramp.inputs[0]); Lk(ramp.outputs[0], em.inputs[0]); Lk(em.outputs[0], out.inputs[0])
    _M[k] = m
    return m


def flat(h, t=(1, 1, 1)):
    k = ("F", h, tuple(t))
    if k in _M:
        return _M[k]
    m = bpy.data.materials.new("flat"); nt = _nt(m)
    em = nt.nodes.new("ShaderNodeEmission"); em.inputs[0].default_value = (*lin(tint(hexc(h), t)), 1)
    out = nt.nodes.new("ShaderNodeOutputMaterial"); nt.links.new(em.outputs[0], out.inputs[0])
    _M[k] = m
    return m


def texw(path, tile, axes="xy", t=(1, 1, 1)):
    """خامة صورة بإحداثيات العالم (الكائن عند الأصل) مضروبة بلون: الأرض وبقع الشمس تتطابق."""
    k = ("W", str(path), tile, axes, tuple(t))
    if k in _M:
        return _M[k]
    m = bpy.data.materials.new("texw"); nt = _nt(m); N = nt.nodes.new; Lk = nt.links.new
    tc = N("ShaderNodeTexCoord"); sep = N("ShaderNodeSeparateXYZ"); Lk(tc.outputs["Object"], sep.inputs[0])
    cmb = N("ShaderNodeCombineXYZ"); Lk(sep.outputs[axes[0].upper()], cmb.inputs[0]); Lk(sep.outputs[axes[1].upper()], cmb.inputs[1])
    sv = N("ShaderNodeVectorMath"); sv.operation = "SCALE"; Lk(cmb.outputs[0], sv.inputs[0]); sv.inputs["Scale"].default_value = 1.0 / tile
    tx = N("ShaderNodeTexImage"); tx.image = bpy.data.images.load(str(path), check_existing=True); tx.interpolation = "Cubic"
    Lk(sv.outputs["Vector"], tx.inputs[0])
    mx = N("ShaderNodeVectorMath"); mx.operation = "MULTIPLY"; Lk(tx.outputs["Color"], mx.inputs[0]); mx.inputs[1].default_value = tuple(t)
    em = N("ShaderNodeEmission"); Lk(mx.outputs["Vector"], em.inputs[0]); out = N("ShaderNodeOutputMaterial"); Lk(em.outputs[0], out.inputs[0])
    _M[k] = m
    return m


def texmat(path, alpha=False):
    m = bpy.data.materials.new("tex"); nt = _nt(m); N = nt.nodes.new; Lk = nt.links.new
    tx = N("ShaderNodeTexImage"); tx.image = bpy.data.images.load(str(path), check_existing=True); tx.interpolation = "Cubic"
    tx.extension = "EXTEND"
    em = N("ShaderNodeEmission"); Lk(tx.outputs["Color"], em.inputs[0]); out = N("ShaderNodeOutputMaterial")
    if alpha:
        tr = N("ShaderNodeBsdfTransparent"); mx = N("ShaderNodeMixShader")
        Lk(tx.outputs["Alpha"], mx.inputs[0]); Lk(tr.outputs[0], mx.inputs[1]); Lk(em.outputs[0], mx.inputs[2]); Lk(mx.outputs[0], out.inputs[0])
    else:
        Lk(em.outputs[0], out.inputs[0])
    return m


def make_world(room):
    w = bpy.data.worlds.new("w_" + room)
    try:
        w.use_nodes = True
    except Exception:
        pass
    nt = w.node_tree; nt.nodes.clear(); N = nt.nodes.new; Lk = nt.links.new
    bg = N("ShaderNodeBackground"); out = N("ShaderNodeOutputWorld"); Lk(bg.outputs[0], out.inputs["Surface"])
    if room != "balcony":
        bg.inputs["Color"].default_value = (0.35, 0.28, 0.22, 1); return w
    tc = N("ShaderNodeTexCoord"); nrm = N("ShaderNodeVectorMath"); nrm.operation = "NORMALIZE"; Lk(tc.outputs["Generated"], nrm.inputs[0])
    sep = N("ShaderNodeSeparateXYZ"); Lk(nrm.outputs["Vector"], sep.inputs[0])
    ramp = N("ShaderNodeValToRGB")
    set_ramp(ramp, [(0.0, hexc("#ffb36b")), (0.05, hexc("#ff9272")), (0.13, hexc("#ee7590")), (0.27, hexc("#ad64a0")),
                    (0.47, hexc("#5c4f93")), (0.85, hexc("#2c3466"))])
    Lk(sep.outputs["Z"], ramp.inputs[0])
    dot = N("ShaderNodeVectorMath"); dot.operation = "DOT_PRODUCT"; Lk(nrm.outputs["Vector"], dot.inputs[0]); dot.inputs[1].default_value = SUN

    def mth(op, a, b):
        n = N("ShaderNodeMath"); n.operation = op
        for i, v in enumerate((a, b)):
            if isinstance(v, (int, float)):
                n.inputs[i].default_value = v
            else:
                Lk(v, n.inputs[i])
        return n.outputs[0]
    s = mth("MAXIMUM", dot.outputs["Value"], 0.0)
    g = mth("ADD", mth("MULTIPLY", mth("POWER", s, 6.0), 0.35), mth("MULTIPLY", mth("POWER", s, 90.0), 1.0))
    g = mth("ADD", g, mth("MULTIPLY", mth("GREATER_THAN", s, math.cos(math.radians(1.3))), 4.0))
    gc = N("ShaderNodeVectorMath"); gc.operation = "SCALE"; gc.inputs[0].default_value = (1.0, 0.6, 0.3); Lk(g, gc.inputs["Scale"])
    sky = N("ShaderNodeVectorMath"); sky.operation = "ADD"; Lk(ramp.outputs[0], sky.inputs[0]); Lk(gc.outputs["Vector"], sky.inputs[1])
    Lk(sky.outputs["Vector"], bg.inputs["Color"])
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


def cyl(c, r, h, m, seg=16, r2=None, col=None, name="cyl"):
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


def box(p0, p1, m, col=None, name="box"):
    s = Vector([p1[i] - p0[i] for i in range(3)]); c = Vector([(p1[i] + p0[i]) / 2 for i in range(3)])
    bm = bmesh.new(); bmesh.ops.create_cube(bm, size=1.0); bmesh.ops.scale(bm, vec=s, verts=bm.verts)
    return _obj(name, _me(name, bm), m, c, col=col)


def quad(verts, m, col=None, name="quad"):
    me = bpy.data.meshes.new(name); me.from_pydata([tuple(v) for v in verts], [], [(0, 1, 2, 3)]); me.update()
    uvl = me.uv_layers.new(name="UVMap")
    for i, uv in enumerate(((0, 0), (1, 0), (1, 1), (0, 1))):
        uvl.data[i].uv = uv
    return _obj(name, me, m, (0, 0, 0), col=col)


def ngon(pts, m, col=None, name="ngon"):
    me = bpy.data.meshes.new(name); me.from_pydata([tuple(p) for p in pts], [], [tuple(range(len(pts)))]); me.update()
    return _obj(name, me, m, (0, 0, 0), col=col)


def rod(p0, p1, r, m, col=None, seg=10, r2=None):
    p0, p1 = Vector(p0), Vector(p1); d = p1 - p0
    o = cyl(tuple((p0 + p1) / 2), r, d.length, m, seg=seg, r2=r2, col=col)
    o.rotation_euler = d.to_track_quat("Z", "Y").to_euler(); return o


def wallgrid(axis, c, us, vs, skip, m, name="wall"):
    verts, idx = [], {}
    for i, u in enumerate(us):
        for j, v in enumerate(vs):
            idx[i, j] = len(verts); verts.append((c, u, v) if axis == "x" else (u, c, v))
    faces = [(idx[i, j], idx[i + 1, j], idx[i + 1, j + 1], idx[i, j + 1]) for i in range(len(us) - 1) for j in range(len(vs) - 1) if (i, j) not in skip]
    me = bpy.data.meshes.new(name); me.from_pydata(verts, [], faces); me.update()
    return _obj(name, me, m, (0, 0, 0))


def shell(X0, X1, Y0, Y1, HH, wall, ceil, floor, holes, name):
    """صندوق الغرفة: الجدران شبكة واحدة لكل جدار بفتحة (لا خطوط Freestyle على الدرزات)."""
    def side(axis, c, a, b, key):
        h = holes.get(key)
        if not h:
            us, vs, skip = [a, b], [0.0, HH], set()
        else:
            u0, u1, v0, v1 = h; us = [a, u0, u1, b]
            vs, skip = ([0.0, v1, HH], {(1, 0)}) if v0 <= 0.0 else ([0.0, v0, v1, HH], {(1, 1)})
        wallgrid(axis, c, us, vs, skip, wall, name=f"{name}_{key}")
    side("x", X0, Y0, Y1, "L"); side("x", X1, Y0, Y1, "R"); side("y", Y1, X0, X1, "B"); side("y", Y0, X0, X1, "F")
    quad([(X0, Y0, 0), (X1, Y0, 0), (X1, Y1, 0), (X0, Y1, 0)], floor, name=f"{name}_floor")
    quad([(X0, Y0, HH), (X1, Y0, HH), (X1, Y1, HH), (X0, Y1, HH)], ceil, name=f"{name}_ceil")


def baseboards(X0, X1, Y0, Y1, m, h=0.09):
    box((X0, Y0, 0), (X0 + 0.02, Y1, h), m); box((X1 - 0.02, Y0, 0), (X1, Y1, h), m)
    box((X0, Y1 - 0.02, 0), (X1, Y1, h), m); box((X0, Y0, 0), (X1, Y0 + 0.02, h), m)


def W_(side, c, u, v, w=0.0):
    """(u على الجدار، v ارتفاع، w للخارج) ← العالم."""
    if side == "L":
        return Vector((c - w, u, v))
    if side == "R":
        return Vector((c + w, u, v))
    if side == "B":
        return Vector((u, c + w, v))
    return Vector((u, c - w, v))


def ubox(side, c, a, b, m, col=None):
    p, q = W_(side, c, *a), W_(side, c, *b)
    return box(tuple(min(p[i], q[i]) for i in range(3)), tuple(max(p[i], q[i]) for i in range(3)), m, col=col)


def window(side, c, u0, u1, v0, v1, frame, view, d=None, layers=(), curtain=None):
    t = 0.06
    ubox(side, c, (u0 - t, v0 - t, -0.03), (u1 + t, v0, 0.12), frame); ubox(side, c, (u0 - t, v1, -0.03), (u1 + t, v1 + t, 0.12), frame)
    ubox(side, c, (u0 - t, v0, -0.03), (u0, v1, 0.12), frame); ubox(side, c, (u1, v0, -0.03), (u1 + t, v1, 0.12), frame)
    um, vm = (u0 + u1) / 2, (v0 + v1) / 2
    ubox(side, c, (um - 0.018, v0, 0.04), (um + 0.018, v1, 0.08), frame); ubox(side, c, (u0, vm - 0.018, 0.04), (u1, vm + 0.018, 0.08), frame)
    ubox(side, c, (u0 - 0.1, v0 - 0.05, -0.16), (u1 + 0.1, v0, 0.02), frame)  # عتبة
    quad([W_(side, c, u0 - 4, v0 - 2.5, 2.0), W_(side, c, u1 + 4, v0 - 2.5, 2.0), W_(side, c, u1 + 4, v1 + 2.5, 2.0), W_(side, c, u0 - 4, v1 + 2.5, 2.0)],
         texmat(view), col=NOFS, name="view")
    if curtain is not None:
        for ua, ub in ((u0 - 0.44, u0 - 0.06), (u1 + 0.06, u1 + 0.44)):
            for k in range(4):
                u = ua + (ub - ua) * (k + 0.5) / 4; zc = (v0 - 0.15 + v1 + 0.2) / 2
                o = cyl(tuple(W_(side, c, u, zc, -0.12)), 0.05, (v1 + 0.2) - (v0 - 0.15), curtain, seg=12)
                o.scale = (0.6, 1.0, 1.0) if side in ("L", "R") else (1.0, 0.6, 1.0)
        rod(W_(side, c, u0 - 0.5, v1 + 0.24, -0.12), W_(side, c, u1 + 0.5, v1 + 0.24, -0.12), 0.013, T("#a8754a"))
    if d is not None:
        d = Vector(d).normalized(); ins = 0.03
        panes = [(a, b, e, f) for (a, b) in ((u0 + ins, um - 0.02), (um + 0.02, u1 - ins)) for (e, f) in ((v0 + ins, vm - 0.02), (vm + 0.02, v1 - ins))]
        for mat, zf, clip in layers:
            def fl(p, zf=zf, clip=clip):
                q = p + d * ((zf - p.z) / d.z)
                q.x = min(max(q.x, clip[0]), clip[1]); q.y = min(max(q.y, clip[2]), clip[3]); q.z = zf; return q
            for a, b, e, f in panes:
                pts = [fl(W_(side, c, a, e)), fl(W_(side, c, b, e)), fl(W_(side, c, b, f)), fl(W_(side, c, a, f))]
                if (max(p.x for p in pts) - min(p.x for p in pts)) > 0.02 and (max(p.y for p in pts) - min(p.y for p in pts)) > 0.02:
                    quad(pts, mat, col=NOFS, name="sunpatch")
        wc = [W_(side, c, u0, v0), W_(side, c, u1, v0), W_(side, c, u1, v1), W_(side, c, u0, v1)]
        z0, clip0 = layers[0][1], layers[0][2]
        fc = []
        for p in wc:
            q = p + d * ((z0 - p.z) / d.z); q.x = min(max(q.x, clip0[0]), clip0[1]); q.y = min(max(q.y, clip0[2]), clip0[3]); fc.append(q)
        ST["beams"].append((wc, fc))


def plant(x, y, z, r, rng, pot="#d9805a", leaf=("#6fae5e", "#5b9a50", "#7fbf68"), flowers=None):
    cyl((x, y, z + r * 0.45), r * 0.7, r * 0.9, T(pot), seg=16, r2=r * 0.85)
    for k in range(7):
        a = k * 2.4; rr = r * rng.uniform(0.45, 0.75)
        ball((x + math.cos(a) * r * 0.55, y + math.sin(a) * r * 0.55, z + r * 0.9 + rr * 0.8 + rng.uniform(0, r * 0.6)), rr, T(leaf[k % len(leaf)]), scale=(1, 1, 0.8))
    if flowers:
        for k in range(6):
            a = k * 1.9 + 0.5
            ball((x + math.cos(a) * r * 0.6, y + math.sin(a) * r * 0.6, z + r * 1.9 + rng.uniform(-0.1, 0.25) * r), r * 0.16, T(flowers[k % len(flowers)]))


# ---------------------------------------------------------------- المطبخ
def build_kitchen(mess):
    rng = random.Random(9)
    X1, Y0, Y1, HH = 4.4, -2.6, 3.2, 2.6
    trim, wood, steel, brass = T("#fbf5ea"), T("#c58a55"), T("#c4ccd3"), T("#cfa868")
    planks = TEX / "planks.png"
    shell(0.0, X1, Y0, Y1, HH, T("#f3e2c4"), T("#f7efe0"), texw(planks, 2.0), {"L": (0.9, 2.2, 1.0, 2.15)}, "kit")
    baseboards(0.0, X1, Y0, Y1, trim)
    rug, rugc = (2.45, 1.95, 3.3, 2.5), "#d9776a"
    window("L", 0.0, 0.9, 2.2, 1.0, 2.15, T("#fbf6ec"), TEX / "view_day.png", d=(1, 0.15, -0.55),
           layers=[(texw(planks, 2.0, t=(1.35, 1.12, 0.84)), 0.004, (0.02, X1 - 0.02, Y0, 2.54)),
                   (flat(rugc, (1.3, 1.1, 0.85)), 0.016, (rug[0], rug[2], rug[1], rug[3]))], curtain=T("#f2b49c"))
    box((rug[0], rug[1], 0), (rug[2], rug[3], 0.012), T(rugc))
    for yy in (2.08, 2.36):
        box((rug[0], yy, 0.012), (rug[2], yy + 0.04, 0.014), T("#f6dfae"))
    # الخزائن السفلية + الفرن
    mint, mint2 = T("#97c2aa"), T("#a8d0ba")
    box((0.36, 2.66, 0.0), (3.34, 3.2, 0.08), T("#5d4a44"))
    for xa, xb, nd in ((0.35, 1.7, 3), (2.3, 3.35, 2)):
        box((xa, 2.6, 0.08), (xb, 3.2, 0.86), mint); w = (xb - xa) / nd
        for i in range(nd):
            a, b = xa + i * w + 0.008, xa + (i + 1) * w - 0.008
            box((a, 2.582, 0.1), (b, 2.6, 0.64), mint2); box((a, 2.582, 0.67), (b, 2.6, 0.84), mint2)
            box(((a + b) / 2 - 0.06, 2.566, 0.745), ((a + b) / 2 + 0.06, 2.582, 0.765), brass)
            kx = b - 0.06 if i % 2 == 0 else a + 0.045
            box((kx, 2.566, 0.47), (kx + 0.015, 2.582, 0.6), brass)
    ov = T("#efebe3")
    box((1.7, 2.6, 0.08), (2.3, 3.2, 0.86), ov); box((1.72, 2.585, 0.1), (2.28, 2.6, 0.7), ov)
    box((1.79, 2.578, 0.24), (2.21, 2.585, 0.6), flat("#f08a3a") if mess else T("#3b3242"))
    if mess:
        box((1.82, 2.576, 0.27), (2.18, 2.578, 0.4), flat("#ffc061"))
    rod((1.76, 2.552, 0.655), (2.24, 2.552, 0.655), 0.012, steel)
    box((1.775, 2.552, 0.645), (1.79, 2.585, 0.665), steel); box((2.21, 2.552, 0.645), (2.225, 2.585, 0.665), steel)
    box((1.72, 2.585, 0.72), (2.28, 2.6, 0.84), T("#e2ddd3"))
    for kx in (1.78, 1.86, 2.14, 2.22):
        rod((kx, 2.585, 0.78), (kx, 2.565, 0.78), 0.02, T("#4a4448"), seg=14)
    box((1.95, 2.582, 0.758), (2.05, 2.585, 0.802), flat("#2c3b3c"))
    box((1.93, 2.538, 0.4), (2.07, 2.55, 0.645), T("#e7836f")); box((1.93, 2.535, 0.46), (2.07, 2.538, 0.49), T("#fbefd9"))
    # سطح المنضدة والموقد والحوض
    box((0.32, 2.56, 0.86), (3.38, 3.2, 0.92), T("#d6a467"))
    box((1.72, 2.66, 0.92), (2.28, 3.12, 0.928), T("#34303a"))
    for bx, by, br in ((1.86, 2.8, 0.08), (2.14, 2.8, 0.065), (1.86, 3.0, 0.065), (2.14, 3.0, 0.08)):
        cyl((bx, by, 0.931), br, 0.006, T("#6a6470"), seg=20)
    box((2.6, 2.68, 0.92), (3.12, 3.08, 0.926), steel); box((2.65, 2.72, 0.926), (3.07, 3.04, 0.928), T("#8f9aa3"))
    rod((2.86, 3.12, 0.92), (2.86, 3.12, 1.17), 0.016, steel); rod((2.86, 3.12, 1.16), (2.86, 2.95, 1.12), 0.013, steel)
    rod((2.96, 3.12, 0.92), (2.96, 3.12, 1.0), 0.012, steel)
    quad([(0.32, 3.195, 0.92), (3.38, 3.195, 0.92), (3.38, 3.195, 1.55), (0.32, 3.195, 1.55)], texw(TEX / "tiles.png", 0.6, "xz"), name="backsplash")
    # الخزائن العلوية والشفاط
    cream, cream2 = T("#f4eadb"), T("#fbf3e6")
    for xa, xb in ((0.35, 1.62), (2.38, 3.35)):
        box((xa, 2.86, 1.55), (xb, 3.2, 2.3), cream); w = (xb - xa) / 2
        for i in range(2):
            a, b = xa + i * w + 0.008, xa + (i + 1) * w - 0.008
            box((a, 2.842, 1.57), (b, 2.86, 2.28), cream2)
            kx = b - 0.06 if i == 0 else a + 0.045
            box((kx, 2.826, 1.6), (kx + 0.015, 2.842, 1.72), brass)
        box((xa + 0.05, 2.88, 1.535), (xb - 0.05, 2.92, 1.55), flat("#fff1cc"), col=NOFS)
    box((1.65, 2.72, 1.72), (2.35, 3.2, 1.88), T("#e8e2d6")); box((1.85, 2.95, 1.88), (2.15, 3.2, 2.6), T("#e8e2d6"))
    box((0.5, 2.95, 2.3), (0.85, 3.18, 2.45), T("#c9955c")); cyl((1.1, 3.05, 2.38), 0.06, 0.16, T("#e9f1ee")); cyl((1.35, 3.05, 2.36), 0.05, 0.12, T("#f3c98b"))
    # الثلاجة وصورها
    box((3.45, 2.47, 0.0), (4.25, 3.15, 1.95), T("#e4ece8"))
    box((3.46, 2.44, 1.36), (4.24, 2.47, 1.93), T("#eef4f0")); box((3.46, 2.44, 0.03), (4.24, 2.47, 1.33), T("#eef4f0"))
    box((3.52, 2.4, 1.42), (3.55, 2.44, 1.75), steel); box((3.52, 2.4, 0.95), (3.55, 2.44, 1.28), steel)
    for px, pz, pw, ph, c in ((3.62, 1.06, 0.16, 0.12, "#8cc8e8"), (3.86, 1.1, 0.12, 0.15, "#f3b4a8"), (3.66, 0.8, 0.18, 0.13, "#b8dc9a"), (4.02, 0.86, 0.14, 0.18, "#ffe08a")):
        box((px, 2.433, pz), (px + pw, 2.44, pz + ph), T("#fffdf8")); box((px + 0.012, 2.429, pz + 0.012), (px + pw - 0.012, 2.433, pz + ph - 0.026), T(c))
        ball((px + pw * 0.35, 2.428, pz + ph * 0.58), 0.016, T("#fff3c0"), scale=(1, 0.2, 1))
        rod((px + pw / 2, 2.433, pz + ph - 0.01), (px + pw / 2, 2.418, pz + ph - 0.01), 0.018, T(rng.choice(["#e2635a", "#5f8fb3", "#f2c14e"])), seg=12)
    box((3.75, 2.433, 1.5), (3.98, 2.44, 1.72), T("#fffdf8")); box((3.8, 2.429, 1.54), (3.93, 2.433, 1.6), T("#f4a0b4"))
    box((3.8, 2.429, 1.6), (3.93, 2.433, 1.62), T("#fff6e8")); box((3.86, 2.429, 1.62), (3.87, 2.433, 1.66), T("#7cc6e6"))
    ball((3.865, 2.428, 1.675), 0.009, flat("#ffb347"))
    box((3.55, 2.6, 1.95), (3.95, 3.05, 2.12), T("#c9955c")); plant(4.08, 2.85, 1.95, 0.08, rng)
    # الساعة والتقويم والرف على الجدار الأيمن
    rod((4.4, 0.5, 1.95), (4.375, 0.5, 1.95), 0.19, T("#a8754a"), seg=28); rod((4.38, 0.5, 1.95), (4.368, 0.5, 1.95), 0.165, T("#fffaf0"), seg=28)
    box((4.36, 0.495, 1.95), (4.366, 0.505, 2.07), T("#3c3030")); box((4.36, 0.5, 1.945), (4.366, 0.59, 1.955), T("#3c3030"))
    box((4.385, -0.75, 1.1), (4.4, -0.25, 1.72), T("#fffdf6")); box((4.38, -0.75, 1.62), (4.385, -0.25, 1.72), T("#e2635a"))
    for r_ in range(4):
        for c_ in range(5):
            y0_, z0_ = -0.72 + c_ * 0.095, 1.18 + r_ * 0.105
            box((4.381, y0_, z0_), (4.385, y0_ + 0.07, z0_ + 0.075), T("#f1e6d2"))
    ball((4.379, -0.72 + 3 * 0.095 + 0.035, 1.18 + 2 * 0.105 + 0.037), 0.042, T("#e2635a"), scale=(0.08, 1, 1))
    box((4.22, -1.7, 1.45), (4.4, -0.95, 1.48), wood)
    for i, c in enumerate(("#e9f1ee", "#f3c98b", "#e9f1ee")):
        cyl((4.31, -1.6 + i * 0.16, 1.55), 0.05, 0.14, T(c)); cyl((4.31, -1.6 + i * 0.16, 1.63), 0.052, 0.02, T("#a8754a"))
    # طاولة صغيرة ومقعدان
    cyl((3.85, 0.3, 0.72), 0.45, 0.04, wood, seg=32); cyl((3.85, 0.3, 0.36), 0.05, 0.66, wood); cyl((3.85, 0.3, 0.015), 0.25, 0.03, wood, seg=24)
    for sx, sy in ((3.25, 0.05), (3.85, 1.0)):
        cyl((sx, sy, 0.46), 0.17, 0.04, T("#e58b5e"), seg=24)
        for k in range(3):
            a = k * 2.094 + 0.3
            rod((sx + 0.13 * math.cos(a), sy + 0.13 * math.sin(a), 0.004), (sx + 0.08 * math.cos(a), sy + 0.08 * math.sin(a), 0.44), 0.014, wood, seg=8)
    cyl((3.75, 0.35, 0.77), 0.08, 0.06, T("#f3efe6"), seg=24, r2=0.13)
    for k, c in enumerate(("#f39a3a", "#f39a3a", "#e2574c", "#f39a3a")):
        ball((3.75 + 0.06 * math.cos(k * 1.6), 0.35 + 0.06 * math.sin(k * 1.6), 0.83), 0.045, T(c))
    cyl((4.05, 0.15, 0.82), 0.035, 0.16, T("#7fb6d6"))
    for k, c in enumerate(("#f6a5c0", "#fff1a8", "#f6a5c0", "#ffffff")):
        rod((4.05, 0.15, 0.88), (4.05 + 0.05 * math.cos(k * 1.7), 0.15 + 0.05 * math.sin(k * 1.7), 1.0), 0.004, T("#5b9a50"), seg=6)
        ball((4.05 + 0.05 * math.cos(k * 1.7), 0.15 + 0.05 * math.sin(k * 1.7), 1.0), 0.028, T(c))
    # مصباح السقف
    rod((2.0, 1.2, 2.6), (2.0, 1.2, 2.09), 0.006, T("#3c3030"), seg=6)
    cyl((2.0, 1.2, 2.0), 0.24, 0.18, T("#e9a04a"), seg=24, r2=0.06); ball((2.0, 1.2, 1.92), 0.05, flat("#fff2c8"), col=NOFS)
    # نباتات العتبة وأدوات معلقة ورف التوابل
    plant(0.08, 1.2, 1.0, 0.07, rng); plant(0.08, 1.95, 1.0, 0.05, rng, pot="#e9c46a")
    rod((0.5, 3.165, 1.42), (1.55, 3.165, 1.42), 0.008, steel, seg=8)
    rod((0.7, 3.155, 1.41), (0.7, 3.155, 1.22), 0.006, steel, seg=6); ball((0.7, 3.15, 1.2), 0.035, steel, scale=(1, 0.6, 0.6))
    rod((0.95, 3.155, 1.41), (0.95, 3.155, 1.24), 0.006, T("#a8754a"), seg=6); box((0.92, 3.148, 1.14), (0.98, 3.16, 1.24), T("#d96f4f"))
    rod((1.15, 3.155, 1.41), (1.15, 3.155, 1.3), 0.006, steel, seg=6); ball((1.15, 3.155, 1.24), 0.03, steel, scale=(0.6, 0.6, 1.3))
    rod((1.38, 3.155, 1.41), (1.38, 3.155, 1.3), 0.008, T("#3d3940"), seg=6); rod((1.38, 3.15, 1.21), (1.38, 3.175, 1.21), 0.085, T("#3d3940"), seg=24)
    box((2.45, 3.08, 1.25), (3.25, 3.2, 1.27), wood)
    for i, c in enumerate(("#e2635a", "#f2c14e", "#7aa65a", "#c97b4a", "#e2635a", "#f2e6c8")):
        cyl((2.52 + i * 0.13, 3.14, 1.315), 0.035, 0.09, T("#eef3f2"), seg=14); cyl((2.52 + i * 0.13, 3.14, 1.37), 0.037, 0.02, T(c), seg=14)
    # أدوات الخَبز على المنضدة
    cyl((0.47, 3.06, 0.99), 0.055, 0.14, T("#5f8fb3"), seg=16)
    for k in range(3):
        rod((0.47 + 0.02 * (k - 1), 3.06, 1.0), (0.47 + 0.05 * (k - 1), 3.06 - 0.02 * k, 1.21), 0.006, T("#b98252"), seg=6)
    cyl((1.15, 2.85, 0.98), 0.09, 0.12, T("#f3efe6"), seg=28, r2=0.17)
    cyl((1.15, 2.85, 1.042), 0.15, 0.004, T("#f2dca4"), seg=28)
    rod((1.2, 2.85, 1.04), (1.32, 2.76, 1.24), 0.008, T("#d96f4f"), seg=8); ball((1.19, 2.86, 1.02), 0.03, steel, scale=(0.8, 0.8, 1.4))
    if not mess:
        box((0.64, 2.89, 0.92), (0.8, 3.0, 1.18), T("#f4ead8")); box((0.637, 2.887, 1.0), (0.803, 3.003, 1.06), T("#e5a65a"))
        box((0.65, 2.9, 1.18), (0.79, 2.99, 1.21), T("#efe2cc"))
    box((1.38, 2.62, 0.92), (1.62, 2.76, 0.97), T("#d9c3a0"))
    for k in range(6):
        ball((1.42 + (k % 3) * 0.08, 2.655 + (k // 3) * 0.07, 0.985), 0.024, T("#fbf3e4"), scale=(1, 1, 1.25))
    box((1.35, 2.92, 0.92), (1.6, 3.15, 0.96), T("#8fd1c0")); box((1.52, 3.05, 0.96), (1.6, 3.15, 1.25), T("#8fd1c0"))
    ball((1.47, 3.08, 1.28), 0.07, T("#8fd1c0"), scale=(1.9, 1, 0.9)); cyl((1.42, 3.0, 1.01), 0.05, 0.1, steel, seg=20, r2=0.08)
    rod((1.42, 3.03, 1.06), (1.42, 3.03, 1.2), 0.007, steel, seg=6)
    cyl((0.88, 2.66, 0.955), 0.035, 0.07, T("#e8a0b0"), seg=16); box((0.84, 2.65, 0.96), (0.85, 2.67, 0.98), T("#e8a0b0"))
    cyl((0.58, 2.72, 0.98), 0.05, 0.12, T("#eaf3f3"), seg=16); cyl((0.58, 2.72, 1.046), 0.052, 0.012, T("#d48a5a"), seg=16)
    box((2.35, 2.68, 0.92), (2.58, 2.98, 0.935), T("#e0b47a"))
    for k in range(5):
        ball((2.4 + (k % 3) * 0.06, 2.75 + (k // 3) * 0.1, 0.953), 0.02, T("#e5484d"), scale=(1, 1, 1.1))
    cyl((1.86, 2.8, 0.95), 0.11, 0.045, T("#46424a"), seg=28)
    cyl((2.14, 3.0, 0.94), 0.07, 0.02, T("#d9533b"), seg=20); ball((2.14, 3.0, 1.02), 0.09, T("#d9533b"), scale=(1, 1, 0.85))
    ball((2.14, 3.0, 1.1), 0.02, T("#3c3030")); rod((2.06, 3.0, 1.0), (1.98, 2.98, 1.07), 0.014, T("#d9533b"), r2=0.008)
    rod((2.08, 3.0, 1.08), (2.14, 3.0, 1.15), 0.01, T("#3c3030"), seg=6); rod((2.14, 3.0, 1.15), (2.2, 3.0, 1.08), 0.01, T("#3c3030"), seg=6)
    for k in range(4):
        rod((3.2 + k * 0.035, 2.75, 0.925), (3.2 + k * 0.035, 2.85, 0.925), 0.07, T("#f6f2ea"), seg=20)
    if mess:
        kitchen_mess(rng)


def splat(x, z, yp, r, m, rng, axis="y"):
    def P(dx, dz, dy=0.0):
        return (x + dx, yp + dy, z + dz) if axis == "y" else (x + dx, z + dz, yp + dy)
    sc_ = (lambda a, b: (a, 0.04, b)) if axis == "y" else (lambda a, b: (a, b, 0.04))
    ball(P(0, 0), r, m, scale=sc_(1, 0.85))
    for k in range(7):
        a = rng.uniform(0, 6.28); dd = r * rng.uniform(1.15, 1.9)
        ball(P(math.cos(a) * dd, math.sin(a) * dd * 0.85), r * rng.uniform(0.1, 0.26), m, scale=sc_(1, 1), col=NOFS)
    if axis == "y":
        for k in range(2):
            dx = rng.uniform(-0.5, 0.5) * r; L = r * rng.uniform(0.6, 1.3)
            ball(P(dx, -r * 0.7 - L * 0.5), r * 0.2, m, scale=(1, 0.04, L / (r * 0.2) * 0.5))


def kitchen_mess(rng):
    fl, dough = flat("#fffcf4"), T("#f1d49a")
    for i in range(34):
        x, y, r = rng.uniform(0.45, 1.68), rng.uniform(2.6, 3.15), rng.uniform(0.02, 0.1)
        if (x - 1.15) ** 2 + (y - 2.85) ** 2 < 0.18 ** 2:
            continue
        o = cyl((x, y, 0.922), r, 0.004, fl, seg=14, col=None if r > 0.05 else NOFS); o.scale = (1, rng.uniform(0.5, 1.0), 1)
    for i in range(14):
        x, y, r = rng.uniform(0.5, 2.3), rng.uniform(1.5, 2.5), rng.uniform(0.06, 0.3)
        o = cyl((x, y, 0.008), r, 0.004, fl, seg=18, col=None if r > 0.12 else NOFS); o.scale = (1, rng.uniform(0.45, 0.9), 1); o.rotation_euler = (0, 0, rng.uniform(0, 3))
    for i in range(6):
        ball((rng.uniform(0.45, 1.6), 2.577, rng.uniform(0.3, 0.8)), rng.uniform(0.03, 0.07), fl, scale=(1, 0.05, 0.8))
    for x, z, yp, r in ((1.25, 1.3, 3.19, 0.12), (1.6, 1.12, 3.19, 0.07), (0.92, 1.43, 3.19, 0.06), (1.2, 1.85, 2.838, 0.1), (0.72, 1.7, 2.838, 0.06),
                        (2.05, 1.8, 2.714, 0.06), (1.0, 2.42, 3.19, 0.07), (3.6, 1.5, 2.437, 0.05), (1.45, 0.45, 2.578, 0.07)):
        splat(x, z, yp, r, dough, rng)
    splat(1.45, 2.7, 2.596, 0.14, dough, rng, axis="z")  # على السقف
    ball((1.3, 2.35, 0.008), 0.12, dough, scale=(1, 0.7, 0.05))
    o = box((-0.13, -0.08, -0.055), (0.13, 0.08, 0.055), T("#f4ead8")); o.location = (0.8, 2.82, 0.975); o.rotation_euler = (0, 0, 0.5)
    o = box((-0.035, -0.083, -0.058), (0.035, 0.083, 0.058), T("#e5a65a")); o.location = (0.8, 2.82, 0.975); o.rotation_euler = (0, 0, 0.5)
    ball((0.98, 2.7, 0.925), 0.12, fl, scale=(1, 0.7, 0.25))
    for k in range(3):
        ball((0.52 + k * 0.05, 2.62 + 0.01 * k, 0.935), 0.025, T("#fbf3e4"), scale=(1, 1, 0.6))
    cyl((0.6, 2.645, 0.923), 0.03, 0.003, T("#f6b93b"), seg=14)
    rod((1.6, 1.9, 0.012), (1.85, 2.05, 0.012), 0.009, T("#d96f4f"), seg=8); ball((1.92, 2.09, 0.03), 0.03, T("#c4ccd3"), scale=(1.6, 0.8, 0.8))
    for i in range(16):
        t = i / 15
        ST["smoke"].append((Vector((2.0 - 0.75 * t + 0.08 * math.sin(i * 1.7), 2.55 - 0.3 * t, 0.72 + 1.72 * t)), 0.08 + 0.3 * t))
    for _ in range(5):
        ST["smoke"].append((Vector((2.0 + rng.uniform(-0.18, 0.18), 2.85, 1.0 + rng.uniform(0, 0.45))), rng.uniform(0.07, 0.12)))
    ST["specks"] = [Vector((rng.uniform(0.4, 1.9), rng.uniform(2.2, 3.0), rng.uniform(0.95, 1.9))) for _ in range(150)]


# ---------------------------------------------------------------- غرفة المعيشة
def build_living(mess):
    rng = random.Random(19)
    X1, Y0, Y1, HH = 5.0, -2.6, 3.4, 2.6
    trim, wood, brass, steel = T("#fbf5ea"), T("#b07a4d"), T("#d8b26a"), T("#c4ccd3")
    planks = TEX / "planks.png"; ft = (0.9, 0.82, 0.78)
    shell(0.0, X1, Y0, Y1, HH, T("#efd8bb"), T("#f7eedf"), texw(planks, 2.0, t=ft), {"L": (0.0, 1.9, 0.55, 2.2), "R": (-0.6, 0.4, 0.0, 2.1)}, "liv")
    baseboards(0.0, X1, Y0, Y1, trim)
    rug, rugc = (1.2, 0.8, 3.9, 2.55), "#c8735c"
    window("L", 0.0, 0.0, 1.9, 0.55, 2.2, T("#fbf6ec"), TEX / "view_day.png", d=(1, 0.2, -0.5),
           layers=[(texw(planks, 2.0, t=(1.22, 0.92, 0.66)), 0.004, (0.02, X1 - 0.02, Y0, Y1 - 0.02)),
                   (flat(rugc, (1.3, 1.1, 0.85)), 0.018, (rug[0], rug[2], rug[1], rug[3]))], curtain=T("#e9c46a"))
    box((rug[0], rug[1], 0), (rug[2], rug[3], 0.014), T(rugc))
    for a, b, c, d in ((rug[0] + 0.1, rug[1] + 0.1, rug[2] - 0.1, rug[1] + 0.14), (rug[0] + 0.1, rug[3] - 0.14, rug[2] - 0.1, rug[3] - 0.1),
                       (rug[0] + 0.1, rug[1] + 0.1, rug[0] + 0.14, rug[3] - 0.1), (rug[2] - 0.14, rug[1] + 0.1, rug[2] - 0.1, rug[3] - 0.1)):
        box((a, b, 0.014), (c, d, 0.016), T("#f1d9a8"))
    sofa, sofa2 = T("#6f97b0"), T("#7ca4bd")
    box((1.4, 2.6, 0.1), (3.6, 3.35, 0.42), sofa)
    for lx, ly in ((1.48, 2.68), (3.52, 2.68), (1.48, 3.27), (3.52, 3.27)):
        cyl((lx, ly, 0.05), 0.025, 0.1, wood, seg=10)
    for i in range(3):
        x0 = 1.42 + i * 0.72
        box((x0 + 0.01, 2.56, 0.42), (x0 + 0.71, 3.1, 0.56), sofa2); box((x0 + 0.01, 3.02, 0.56), (x0 + 0.71, 3.33, 1.02), sofa2)
    box((1.22, 2.6, 0.1), (1.42, 3.35, 0.72), sofa); box((3.58, 2.6, 0.1), (3.78, 3.35, 0.72), sofa)
    ball((1.75, 2.96, 0.74), 0.17, T("#f0a35e"), scale=(1, 0.45, 1)); ball((3.25, 2.96, 0.74), 0.16, T("#f2dcae"), scale=(1, 0.45, 1))
    box((3.58, 2.56, 0.5), (3.82, 3.0, 0.75), T("#d9776a"))
    box((1.7, 1.2, 0.38), (2.9, 1.85, 0.43), wood)
    for lx, ly in ((1.74, 1.24), (2.82, 1.24), (1.74, 1.77), (2.82, 1.77)):
        box((lx, ly, 0.0), (lx + 0.05, ly + 0.05, 0.38), wood)
    cyl((2.0, 1.45, 0.475), 0.04, 0.09, T("#f6f0e6"), seg=16); rod((2.04, 1.45, 0.5), (2.065, 1.45, 0.46), 0.008, T("#f6f0e6"), seg=6)
    o = box((-0.15, -0.11, 0), (0.15, 0.11, 0.01), T("#8fc3d9")); o.location = (2.45, 1.5, 0.43); o.rotation_euler = (0, 0, 0.3)
    plant(2.7, 1.6, 0.43, 0.05, rng)
    box((3.95, 3.0, 0.0), (4.85, 3.4, 0.03), T("#c08a58")); box((3.95, 3.36, 0.0), (4.85, 3.4, 1.85), T("#c08a58"))
    box((3.95, 3.0, 0.0), (3.99, 3.4, 1.85), T("#c08a58")); box((4.81, 3.0, 0.0), (4.85, 3.4, 1.85), T("#c08a58"))
    for zs in (0.45, 0.9, 1.35, 1.82):
        box((3.95, 3.0, zs), (4.85, 3.4, zs + 0.03), T("#c08a58"))
    bc = ["#e2635a", "#5f8fb3", "#f2c14e", "#7aa65a", "#f6efe2", "#a86c9a", "#e58b5e"]
    for zs in (0.03, 0.48, 0.93, 1.38):
        x = 4.0
        while x < 4.75:
            bw, bh = rng.uniform(0.03, 0.06), rng.uniform(0.24, 0.38)
            if rng.random() < 0.12:
                x += 0.08; continue
            box((x, 3.08, zs), (x + bw, 3.34, zs + bh), T(rng.choice(bc))); x += bw + 0.004
    cyl((1.0, 3.0, 0.015), 0.15, 0.03, T("#3c3030"), seg=20); rod((1.0, 3.0, 0.03), (1.0, 3.0, 1.5), 0.015, T("#3c3030"), seg=8)
    cyl((1.0, 3.0, 1.6), 0.2, 0.26, T("#f6e3c0"), seg=24, r2=0.14)
    for x0, x1, z0, z1, c in ((1.6, 2.1, 1.3, 1.8, "#8cc8e8"), (2.25, 2.95, 1.25, 1.85, "#f3b4a8"), (3.1, 3.5, 1.35, 1.75, "#b8dc9a")):
        box((x0, 3.37, z0), (x1, 3.4, z1), wood); box((x0 + 0.04, 3.364, z0 + 0.04), (x1 - 0.04, 3.37, z1 - 0.04), T(c))
        ball(((x0 + x1) / 2 + 0.06, 3.362, z1 - 0.15), 0.05, T("#fff3c0"), scale=(1, 0.08, 1))
        box((x0 + 0.04, 3.362, z0 + 0.04), (x1 - 0.04, 3.364, z0 + 0.14), T("#7aa65a"))
    cyl((0.45, 3.0, 0.2), 0.18, 0.4, T("#d9805a"), seg=20, r2=0.22)
    for k in range(9):
        a = k * 2.3; h = 0.6 + k * 0.08
        rod((0.45, 3.0, 0.38), (0.45 + 0.25 * math.cos(a), 3.0 + 0.18 * math.sin(a), h), 0.008, T("#5b9a50"), seg=6)
        ball((0.45 + 0.27 * math.cos(a), 3.0 + 0.2 * math.sin(a), h + 0.06), 0.16, T(("#6fae5e", "#5b9a50", "#7fbf68")[k % 3]), scale=(1, 0.6, 0.5))
    door = T("#9c6b45")
    box((4.97, -0.6, 0.0), (5.02, 0.4, 2.08), door)
    box((4.955, -0.5, 0.2), (4.97, 0.3, 0.95), T("#a8774f")); box((4.955, -0.5, 1.1), (4.97, 0.3, 1.9), T("#a8774f"))
    ball((4.93, 0.27, 1.0), 0.035, brass); box((4.95, 0.24, 0.94), (4.97, 0.3, 1.06), brass)
    rod((4.97, -0.1, 1.55), (4.952, -0.1, 1.55), 0.012, steel, seg=10)
    box((4.94, -0.7, 0.0), (5.0, -0.6, 2.2), trim); box((4.94, 0.4, 0.0), (5.0, 0.5, 2.2), trim); box((4.94, -0.7, 2.1), (5.0, 0.5, 2.2), trim)
    box((4.35, -0.95, 0.0), (5.0, 0.6, 0.03), T("#cbbfae"))
    for sx, sy, c in ((4.5, -0.45, "#e2635a"), (4.66, -0.45, "#e2635a"), (4.55, 0.1, "#5f8fb3"), (4.7, 0.1, "#5f8fb3")):
        box((sx, sy, 0.03), (sx + 0.1, sy + 0.26, 0.1), T(c))
    box((4.6, 0.75, 0.0), (4.98, 1.6, 0.9), T("#c9955c"))
    for zz in (0.3, 0.6):
        box((4.58, 0.77, zz), (4.6, 1.58, zz + 0.02), T("#b07a4d"))
    plant(4.8, 1.4, 0.9, 0.06, rng, pot="#5f8fb3"); cyl((4.78, 0.95, 0.92), 0.06, 0.04, T("#e9c46a"), seg=16, r2=0.08)
    for k, yy in enumerate((0.85, 1.15, 1.45)):
        rod((5.0, yy, 1.7), (4.92, yy, 1.74), 0.012, brass, seg=8)
    o = box((-0.03, -0.14, -0.2), (0.03, 0.14, 0.2), T("#e9c46a")); o.location = (4.94, 0.86, 1.5); o.rotation_euler = (0.08, 0, 0)
    rod((4.75, 1.65, 0.02), (4.95, 1.75, 0.95), 0.015, T("#5f8fb3"), seg=8)
    cyl((2.5, 0.5, 2.58), 0.3, 0.04, flat("#fff3d6"), seg=28, col=NOFS)


# ---------------------------------------------------------------- الممر
def build_hall(mess):
    rng = random.Random(29)
    X0, X1, Y0, Y1, HH = -1.0, 1.0, 0.0, 14.0, 2.5
    trim, brass = T("#f4efe6"), T("#d8b26a")
    tiles = TEX / "tiles_hall.png"
    shell(X0, X1, Y0, Y1, HH, T("#e9dfcc"), T("#f3ebdd"), texw(tiles, 1.2), {"B": (-0.6, 0.6, 0.9, 2.1)}, "hall")
    wain = T("#a07e63")
    box((X0, Y0, 0), (X0 + 0.02, Y1, 0.95), wain); box((X1 - 0.02, Y0, 0), (X1, Y1, 0.95), wain)
    box((X0, Y0, 0.95), (X0 + 0.04, Y1, 0.99), trim); box((X1 - 0.04, Y0, 0.95), (X1, Y1, 0.99), trim)
    box((X0, Y1 - 0.02, 0), (X1, Y1, 0.82), wain)
    window("B", Y1, -0.6, 0.6, 0.9, 2.1, trim, TEX / "view_sunset.png", d=(0.1, -1, -0.45),
           layers=[(texw(tiles, 1.2, t=(1.32, 1.0, 0.74)), 0.004, (X0 + 0.02, X1 - 0.02, 0.2, Y1 - 0.02))])
    for sx, ya, yb, col in ((-1, 2.4, 3.3, "#a0663f"), (-1, 6.4, 7.3, "#7d6a5a"), (-1, 10.2, 11.1, "#7d6a5a"), (1, 4.4, 5.3, "#7d6a5a"), (1, 8.3, 9.2, "#7d6a5a")):
        xw = sx * 1.0

        def bx(a, b, y0_, y1_, z0_, z1_, m):
            return box((min(a, b), y0_, z0_), (max(a, b), y1_, z1_), m)
        bx(xw, xw - sx * 0.05, ya, yb, 0.0, 2.05, T(col))
        bx(xw, xw - sx * 0.07, ya - 0.08, ya, 0.0, 2.13, trim); bx(xw, xw - sx * 0.07, yb, yb + 0.08, 0.0, 2.13, trim)
        bx(xw, xw - sx * 0.07, ya - 0.08, yb + 0.08, 2.05, 2.13, trim)
        c2 = T("#b47a52" if sx < 0 and ya < 3 else "#8c796a")
        bx(xw - sx * 0.05, xw - sx * 0.06, ya + 0.12, yb - 0.12, 0.25, 0.95, c2); bx(xw - sx * 0.05, xw - sx * 0.06, ya + 0.12, yb - 0.12, 1.1, 1.85, c2)
        ball((xw - sx * 0.09, yb - 0.1 if sx < 0 else ya + 0.1, 1.0), 0.035, brass)
        bx(xw - sx * 0.05, xw - sx * 0.058, (ya + yb) / 2 - 0.08, (ya + yb) / 2 + 0.08, 1.92, 1.99, T("#d9cdb4"))
        bx(xw - sx * 0.07, xw - sx * 0.6, ya + 0.05, yb - 0.05, 0.0, 0.012, T("#6f9a6a" if ya < 3 else "#8a7a6a"))
    for y in (2.0, 5.0, 8.0, 11.0):
        box((-0.25, y - 0.15, 2.46), (0.25, y + 0.15, 2.5), flat("#fff4d6"), col=NOFS)
        ngon([(0.85 * math.cos(a), y + 1.05 * math.sin(a), 0.003) for a in (k * math.tau / 24 for k in range(24))],
             texw(tiles, 1.2, t=(1.14, 1.08, 0.97)), col=NOFS, name="pool")
    box((0.9, 6.3, 0.5), (1.0, 6.7, 1.1), T("#d4473f")); box((0.895, 6.35, 0.55), (0.9, 6.65, 1.05), T("#f3e3c4"))
    plant(0.65, 13.5, 0.0, 0.18, rng); plant(-0.75, 3.7, 0.0, 0.12, rng, pot="#e9c46a", flowers=["#f6a5c0", "#ffffff"])
    cyl((-0.8, 2.15, 0.25), 0.1, 0.5, T("#5f8fb3"), seg=16)
    rod((-0.8, 2.15, 0.3), (-0.77, 2.1, 0.85), 0.014, T("#e2635a"), seg=8)
    box((0.96, 1.2, 1.1), (1.0, 1.28, 1.22), T("#f6f0e6"))


# ---------------------------------------------------------------- الشرفة
def build_balcony(mess):
    rng = random.Random(39)
    tiles = TEX / "tiles_balc.png"
    railc, wood = T("#5a5870"), T("#b98252")
    quad([(-2.4, 0, 0), (2.4, 0, 0), (2.4, 2.6, 0), (-2.4, 2.6, 0)], texw(tiles, 0.9, t=(1.05, 0.8, 0.64)), name="bfloor")
    shm = texw(tiles, 0.9, t=(0.5, 0.42, 0.6))
    sxy = Vector((SUN.x, SUN.y)) / SUN.z

    def shadow_pt(x, y, z):
        return Vector((x - sxy.x * z, y - sxy.y * z))
    box((-2.4, 2.55, 0), (2.4, 2.7, 0.05), T("#d8c6b8"))
    box((-2.4, 2.6, 0.05), (2.4, 2.65, 0.08), railc); box((-2.4, 2.58, 1.0), (2.4, 2.67, 1.06), railc)
    a, b = shadow_pt(0, 2.55, 0.08), shadow_pt(0, 2.55, 0.0)
    ngon([(-2.4 + a.x, a.y, 0.003), (2.4, a.y, 0.003), (2.4, 2.55, 0.003), (-2.4, 2.55, 0.003)], shm, col=NOFS, name="shd")
    x = -2.35
    while x <= 2.36:
        post_ = abs(round((x + 2.35) / 0.11) % 8) == 0
        if post_:
            box((x - 0.025, 2.6, 0.08), (x + 0.025, 2.65, 1.0), railc)
        else:
            rod((x, 2.625, 0.08), (x, 2.625, 1.0), 0.009, railc, seg=6)
        w = 0.05 if post_ else 0.022
        p0, p1 = shadow_pt(x, 2.625, 0.08), shadow_pt(x, 2.625, 1.0)
        if p1.y < 0:
            k = (p0.y - 0.0) / (p0.y - p1.y); p1 = p0 + (p1 - p0) * k
        if p0.y > 0:
            ngon([(p0.x - w / 2, p0.y, 0.003), (p0.x + w / 2, p0.y, 0.003), (min(2.4, p1.x + w / 2), p1.y, 0.003), (min(2.4, p1.x - w / 2), p1.y, 0.003)],
                 shm, col=NOFS, name="shd")
        x += 0.11
    tri_x = -2.4 + (SUN.x / SUN.y) * -2.65
    ngon([(-2.4, 0.0, 0.003), (tri_x, 0.0, 0.003), (-2.4, 2.65, 0.003)], shm, col=NOFS, name="shd")
    box((-2.5, 0.0, 0.0), (-2.4, 2.75, 2.6), T("#e7d9cc")); box((2.4, 0.0, 0.0), (2.5, 2.75, 2.6), T("#e7d9cc"))
    box((-2.5, -0.8, 2.6), (2.5, 2.75, 2.8), T("#cdbdb8"))
    pts = []
    for k in range(12):
        t = k / 11; pts.append(Vector((-2.2 + 4.4 * t, 2.66, 2.56 - 0.13 * math.sin(math.pi * t))))
    for p, q in zip(pts, pts[1:]):
        rod(p, q, 0.004, flat("#3a2638"), col=NOFS, seg=5)
    for p in pts[1:-1]:
        ball(p - Vector((0, 0, 0.04)), 0.028, flat("#ffd98a"), col=NOFS)
    cyl((-1.55, 1.05, 0.7), 0.34, 0.03, T("#f4efe6"), seg=28); cyl((-1.55, 1.05, 0.35), 0.03, 0.68, T("#5a5870"), seg=10)
    cyl((-1.55, 1.05, 0.012), 0.2, 0.024, T("#5a5870"), seg=20)
    cyl((-1.65, 1.0, 0.745), 0.035, 0.06, T("#f6f0e6"), seg=14); cyl((-1.45, 1.12, 0.745), 0.035, 0.06, T("#f6f0e6"), seg=14)
    cyl((-1.55, 0.92, 0.76), 0.03, 0.09, flat("#ffd27a"), seg=14)
    for cx_, cy_, rot in ((-1.55, 0.45, 0.0), (-0.95, 1.35, 1.57)):
        o = box((-0.2, -0.2, -0.02), (0.2, 0.2, 0.02), wood); o.location = (cx_, cy_, 0.45); o.rotation_euler = (0, 0, rot)
        o = box((-0.2, -0.015, -0.19), (0.2, 0.015, 0.19), wood); o.location = (cx_ + 0.205 * math.sin(rot), cy_ - 0.205 * math.cos(rot), 0.66); o.rotation_euler = (0, 0, rot)
        for lx, ly in ((-0.17, -0.17), (0.17, -0.17), (-0.17, 0.17), (0.17, 0.17)):
            c, s_ = math.cos(rot), math.sin(rot)
            box((cx_ + lx * c - ly * s_ - 0.015, cy_ + lx * s_ + ly * c - 0.015, 0.0), (cx_ + lx * c - ly * s_ + 0.015, cy_ + lx * s_ + ly * c + 0.015, 0.43), wood)
    plant(0.65, 2.32, 0.0, 0.2, rng); plant(1.15, 2.38, 0.0, 0.13, rng, pot="#e9c46a", flowers=["#f6a5c0", "#ffffff", "#ffd27a"])
    plant(-0.45, 2.38, 0.0, 0.14, rng, pot="#c96e4b", flowers=["#e2635a", "#ffd27a"]); plant(-2.15, 2.35, 0.0, 0.24, rng)
    box((1.65, 1.95, 0.0), (2.35, 2.42, 0.6), T("#dcdad2")); rod((1.85, 1.95, 0.3), (1.85, 1.935, 0.3), 0.2, T("#7d7a86"), seg=24)
    for zz in (0.18, 0.26, 0.34, 0.42):
        box((1.67, 1.93, zz), (2.03, 1.94, zz + 0.012), T("#cfcbc2"))
    rod((1.2, 1.7, 0.02), (1.4, 1.75, 0.02), 0.01, T("#7aa65a"), seg=6)
    cyl((1.0, 1.8, 0.1), 0.08, 0.2, T("#7aa65a"), seg=16); rod((1.07, 1.8, 0.12), (1.2, 1.8, 0.22), 0.012, T("#7aa65a"), seg=6)
    quad([(-120, 60, -36), (90, 60, -36), (90, 60, 14), (-120, 60, 14)], texmat(TEX / "sky_near.png", True), col=NOFS, name="city_n")
    quad([(-260, 170, -95), (200, 170, -95), (200, 170, 30), (-260, 170, 30)], texmat(TEX / "sky_mid.png", True), col=NOFS, name="city_m")
    quad([(-600, 420, -70), (420, 420, -70), (420, 420, 50), (-600, 420, 50)], texmat(TEX / "sky_far.png", True), col=NOFS, name="city_f")
    quad([(-3000, 30, -60), (3000, 30, -60), (3000, 3000, -60), (-3000, 3000, -60)], flat("#2a2040"), col=NOFS, name="ground")


BUILD = {"kitchen": build_kitchen, "living": build_living, "hall": build_hall, "balcony": build_balcony}

# ---------------------------------------------------------------- الكاميرات
PLATES = {
    "kitchen_wide": dict(room="kitchen", loc=(3.4, -2.3, 1.62), tgt=(1.7, 2.4, 1.0), lens=22, want=430, note="full kitchen: counter, oven, fridge, window (left)"),
    "kitchen_eye": dict(room="kitchen", loc=(0.7, -1.6, 1.45), tgt=(2.4, 2.0, 1.0), lens=32, want=600, note="eye level toward counter/oven/fridge"),
    "kitchen_low": dict(room="kitchen", loc=(2.9, -0.5, 0.9), tgt=(2.0, 2.4, 1.33), lens=20, want=600, note="low from counter height looking up to the face"),
    "kitchen_high": dict(room="kitchen", loc=(4.0, -2.2, 2.45), tgt=(1.6, 1.9, 0.2), lens=24, want=430, note="high from the ceiling corner looking down"),
    "oven": dict(room="kitchen", loc=(2.05, 1.25, 0.8), tgt=(2.0, 3.2, 0.55), lens=30, fixed=(2.0, 2.45), note="oven front close-up; no full actor"),
    "counter": dict(room="kitchen", loc=(1.15, 1.75, 1.5), tgt=(1.15, 2.95, 0.9), lens=35, fixed=(1.15, 2.85), note="counter top close-up: bowl, flour, mixer; no full actor"),
    "living": dict(room="living", loc=(0.9, -2.2, 1.5), tgt=(3.3, 2.2, 1.0), lens=22, want=430, note="sofa, coffee table, apartment door on the right wall"),
    "door_out": dict(room="hall", loc=(0.55, 0.6, 1.45), tgt=(-0.1, 10.0, 1.15), lens=26, want=420, note="corridor outside; Kaito's door on the left near camera; Hana walks toward camera"),
    "balcony": dict(room="balcony", loc=(0.6, -0.9, 1.3), tgt=(-0.3, 3.0, 1.2), lens=20, want=600, note="sunset balcony over the city; table+chairs on the left"),
}
MESS = {"kitchen_wide_mess": "kitchen_wide", "kitchen_eye_mess": "kitchen_eye", "counter_mess": "counter"}
ORDER = list(PLATES) + list(MESS)


def cfg_of(n):
    base = MESS.get(n, n); return dict(PLATES[base], cam=base, mess=n in MESS)


def aim(o, loc, tgt):
    o.location = loc; o.rotation_euler = (Vector(tgt) - Vector(loc)).to_track_quat("-Z", "Y").to_euler()


def make_cam(name, loc, tgt, lens):
    cd = bpy.data.cameras.new(name); cd.lens = lens; cd.clip_start = 0.05; cd.clip_end = 12000
    o = bpy.data.objects.new(name, cd); COL.objects.link(o); aim(o, loc, tgt); return o


def clear():
    for o in list(bpy.data.objects):
        bpy.data.objects.remove(o, do_unlink=True)
    for coll in (bpy.data.meshes, bpy.data.materials, bpy.data.lights, bpy.data.cameras):
        for d in list(coll):
            coll.remove(d)
    _M.clear()


def ensure(room, mess):
    if ST["key"] == (room, mess):
        ST["build_s"] = 0.0; return
    t0 = time.time(); clear(); ST.update(key=(room, mess), room=room, mess=mess, beams=[], smoke=[], specks=[])
    BUILD[room](mess)
    sc.world = make_world(room)
    ST["cams"] = {n: make_cam(n, c["loc"], c["tgt"], c["lens"]) for n, c in PLATES.items() if c["room"] == room}
    if ST["ls"] is not None:
        ST["ls"].color = lin(hexc(ROOMS[room]["line"]))
    bpy.context.view_layer.update()
    nof = set(o.name for o in NOFS.objects)
    buried = [o.name for o in bpy.data.objects if o.type == "MESH" and o.name not in nof
              and min((o.matrix_world @ Vector(c)).z for c in o.bound_box) < -0.002]
    ST["build_s"] = time.time() - t0
    print(f"[interior3d] built {room}{'/mess' if mess else ''}: {len(bpy.data.objects)} objects in {ST['build_s']:.1f}s; buried={buried[:8]}", flush=True)


# ---------------------------------------------------------------- layout
def walkable(room, x, y):
    if room == "kitchen":
        return 0.35 < x < 4.05 and -1.8 < y < 2.35 and not (x > 3.05 and -0.35 < y < 1.35)
    if room == "living":
        return 0.4 < x < 4.3 and -1.8 < y < 2.4 and not (1.6 < x < 3.0 and 1.1 < y < 1.95)
    if room == "hall":
        return -0.75 < x < 0.75 and 0.5 < y < 13.5
    return -2.2 < x < 2.2 and 0.2 < y < 2.45 and not (x < -0.7 and 0.15 < y < 1.8) and not (x > 1.5 and y > 1.8)


def proj(cam, p):
    v = world_to_camera_view(sc, cam, Vector(p)); return v.x * W0, (1 - v.y) * H0, v.z


def plate_layout(cam, cfg):
    g = cfg["room"]; sc.render.resolution_x, sc.render.resolution_y, sc.render.resolution_percentage = W0, H0, 100
    bpy.context.view_layer.update()
    if "fixed" in cfg:
        fx_, fy_ = cfg["fixed"]; a = proj(cam, (fx_, fy_, 0.9)); b = proj(cam, (fx_, fy_, 1.4)); ppm = abs(a[1] - b[1]) / 0.5
        return {"size": [W0, H0], "floor_y": H0, "char_h": int(round(1.6 * ppm)), "x_range": [0, W0],
                "note": f"{cfg['note']}; scale at ({fx_},{fy_}): 1 m = {ppm:.0f}px; char_h = 1.6 m figure at that depth, upper body only, enters from bottom edge"}
    loc = Vector(cfg["loc"]); fwd = Vector(cfg["tgt"]) - loc; fwd.z = 0; fwd.normalize(); right = Vector((fwd.y, -fwd.x, 0))
    best = fb = None; d = 20.0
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
        d -= 0.02
    d, p, fy, ch = best or fb
    xs = []; t = -10.0
    while t <= 10.0:
        q = p + right * t
        if walkable(g, q.x, q.y):
            qx, qy, qz = proj(cam, (q.x, q.y, 0.0))
            if qz > 0 and 0 <= qx <= W0:
                xs.append(qx)
        t += 0.02
    return {"size": [W0, H0], "floor_y": int(round(fy)), "char_h": int(round(ch)),
            "x_range": [int(max(0, min(xs))), int(min(W0, max(xs)))], "note": f"stand ({p.x:.2f},{p.y:.2f}) dist {d:.2f}m; {cfg['note']}"}


# ---------------------------------------------------------------- التصيير
def setup_render(threads):
    r = sc.render; r.engine = "CYCLES"
    cy = sc.cycles; cy.device = "CPU"
    for k, v in (("use_adaptive_sampling", False), ("use_denoising", True), ("denoiser", "OPENIMAGEDENOISE"), ("max_bounces", 0),
                 ("diffuse_bounces", 0), ("glossy_bounces", 0), ("transmission_bounces", 0), ("transparent_max_bounces", 8)):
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
    st = ls.linestyle; st.color = lin(hexc(ROOMS[ST["room"] or "kitchen"]["line"])); st.thickness = A.line
    try:
        st.caps = "ROUND"
    except Exception:
        pass
    try:
        if not any(m.type == "DISTANCE_FROM_CAMERA" for m in st.thickness_modifiers):
            tm = st.thickness_modifiers.new(name="dist", type="DISTANCE_FROM_CAMERA")
            tm.blend = "MULTIPLY"; tm.range_min = 2.5; tm.range_max = 14.0; tm.value_min = 1.0; tm.value_max = 0.6
    except Exception as e:
        print("[freestyle] thickness modifier:", e, flush=True)
    ST["ls"] = st


def hull(pts):
    pts = sorted(set(pts))
    if len(pts) < 3:
        return pts

    def cr(o, a, b):
        return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])
    lo, up = [], []
    for p in pts:
        while len(lo) >= 2 and cr(lo[-2], lo[-1], p) <= 0:
            lo.pop()
        lo.append(p)
    for p in reversed(pts):
        while len(up) >= 2 and cr(up[-2], up[-1], p) <= 0:
            up.pop()
        up.append(p)
    return lo[:-1] + up[:-1]


def post(path, cam):
    im = Image.open(path).convert("RGB"); Wp, Hp = im.size; s = Wp / W0; room = ST["room"]
    fpx = cam.data.lens / 36.0 * Wp; right = cam.matrix_world.to_3x3() @ Vector((1, 0, 0))

    def P2(p):
        v = world_to_camera_view(sc, cam, Vector(p)); return v.x * Wp, (1 - v.y) * Hp, v.z
    if ST["beams"]:  # أشعة النافذة (ضباب ضوئي) بإسقاط الكاميرا
        lay = Image.new("RGB", (Wp, Hp))
        for wc, fc in ST["beams"]:
            pts = [P2(p) for p in list(wc) + list(fc)]
            if min(z for _, _, z in pts) < 0.05:
                continue
            tmp = Image.new("RGB", (Wp, Hp)); ImageDraw.Draw(tmp).polygon(hull([(x, y) for x, y, _ in pts]), fill=ROOMS[room]["beam"])
            lay = ImageChops.add(lay, tmp)
        im = ImageChops.screen(im, lay.filter(ImageFilter.GaussianBlur(26 * s)))
    if room == "balcony":
        sx, sy, sz = P2(cam.location + SUN * 400.0)
        if sz > 0:
            sw, sh_ = Wp // 8, Hp // 8; small = Image.new("RGB", (sw, sh_)); d = ImageDraw.Draw(small); R = 0.3 * sw
            d.ellipse([sx / 8 - R, sy / 8 - R, sx / 8 + R, sy / 8 + R], fill=(125, 66, 30))
            im = ImageChops.screen(im, small.filter(ImageFilter.GaussianBlur(R * 0.7)).resize((Wp, Hp), Image.BILINEAR))
    if ST["smoke"]:  # دخان cel بدرجتين: القناع أبيض حيث الدخان، وcomposite(لون_الدخان, الصورة, القناع)
        mk = Image.new("L", (Wp, Hp)); d = ImageDraw.Draw(mk)
        for p, r in ST["smoke"]:
            x, y, z = P2(p)
            if z <= 0.05:
                continue
            rp = abs(P2(p + right * r)[0] - x)
            d.ellipse([x - rp, y - rp * 0.85, x + rp, y + rp * 0.85], fill=255)
        mk = mk.filter(ImageFilter.GaussianBlur(10 * s)).point(lambda v: 0 if v < 60 else (120 if v < 170 else 175)).filter(ImageFilter.GaussianBlur(1.5 * s))
        im = Image.composite(Image.new("RGB", (Wp, Hp), (214, 206, 204)), im, mk)
    if ST["specks"]:
        mk = Image.new("L", (Wp, Hp)); d = ImageDraw.Draw(mk); rng = random.Random(5)
        for p in ST["specks"]:
            x, y, z = P2(p)
            if z > 0.05:
                rp = max(1.2, 3.2 * s * 1.5 / z) * rng.uniform(0.6, 1.2); d.ellipse([x - rp, y - rp, x + rp, y + rp], fill=200)
        im = Image.composite(Image.new("RGB", (Wp, Hp), (255, 253, 246)), im, mk.filter(ImageFilter.GaussianBlur(0.8 * s)))
    thr = 200 if room == "balcony" else 236
    lum = im.convert("L").point(lambda v: 0 if v < thr else min(255, (v - thr) * 10))
    br = ImageChops.multiply(im, Image.merge("RGB", (lum, lum, lum)))
    bl = br.resize((Wp // 4, Hp // 4), Image.BILINEAR).filter(ImageFilter.GaussianBlur(6)).resize((Wp, Hp), Image.BILINEAR)
    im = ImageChops.screen(im, bl.point(lambda v: int(v * 0.55)))
    vg = Image.radial_gradient("L").resize((Wp, Hp), Image.BILINEAR).point(lambda v: 255 - int(max(0, v - 120) * 0.28))
    im = ImageChops.multiply(im, Image.merge("RGB", (vg, vg, vg)))
    im.save(path)


def render_plate(n):
    c = cfg_of(n); ensure(c["room"], c["mess"]); cam = ST["cams"][c["cam"]]
    r = sc.render; r.resolution_x, r.resolution_y, r.resolution_percentage = W0, H0, 100
    sc.camera = cam; sc.cycles.samples = A.samples; ST["ls"].thickness = A.line
    ST["ls"].color = lin(hexc(ROOMS[c["room"]]["line"]))
    r.filepath = str(OUT / f"{n}.png"); bpy.ops.render.render(write_still=True)
    try:
        post(OUT / f"{n}.png", cam)
    except Exception as e:
        print("[post] failed", n, repr(e), flush=True)


# ---------------------------------------------------------------- الرسم المسبق (PIL)
def grad_img(W, H, stops):
    im = Image.new("RGB", (W, H)); d = ImageDraw.Draw(im)
    for y in range(H):
        t = y / (H - 1); c = hexi(stops[-1][1])
        for (t0, c0), (t1, c1) in zip(stops, stops[1:]):
            if t0 <= t <= t1:
                k = (t - t0) / max(1e-6, t1 - t0); c = tuple(int(a + (b - a) * k) for a, b in zip(hexi(c0), hexi(c1))); break
        d.line([(0, y), (W, y)], fill=c)
    return im


def dk(c, k=0.78):
    return tuple(int(v * k) for v in hexi(c))


def paint_planks(path, base="#c8915c"):
    rng = random.Random(1); S = 1024; ph = 64; im = Image.new("RGB", (S, S)); d = ImageDraw.Draw(im); b = hexi(base)
    for y in range(0, S, ph):
        x = -rng.randint(0, 400)
        while x < S:
            L = rng.randint(260, 620); j = rng.randint(-14, 10); c = tuple(max(0, min(255, v + j)) for v in b)
            d.rectangle([x, y, x + L, y + ph - 1], fill=c)
            for g in range(3):
                gy = y + rng.randint(8, ph - 8); d.line([(x + 10, gy), (x + L - 10, gy + rng.randint(-3, 3))], fill=tuple(max(0, v - 10) for v in c), width=1)
            d.line([(x, y), (x, y + ph)], fill=dk(base, 0.62), width=2); x += L
        d.line([(0, y), (S, y)], fill=dk(base, 0.6), width=2)
    im.save(path)


def paint_tiles(path, base, grout, n, alt=None, S=512):
    rng = random.Random(2); im = Image.new("RGB", (S, S), hexi(grout)); d = ImageDraw.Draw(im); w = S / n
    for i in range(n):
        for j in range(n):
            c = hexi(alt if (alt and (i + j) % 2) else base); jj = rng.randint(-5, 5); c = tuple(max(0, min(255, v + jj)) for v in c)
            d.rectangle([i * w + 2, j * w + 2, (i + 1) * w - 2, (j + 1) * w - 2], fill=c)
            d.line([(i * w + 6, j * w + 6), (i * w + w * 0.35, j * w + 6)], fill=tuple(min(255, v + 18) for v in c), width=3)
    im.save(path)


def paint_view(path, mode):
    W, H = 2400, 1500; rng = random.Random(3 if mode == "day" else 4)
    if mode == "day":
        im = grad_img(W, H, [(0, "#6fb6e6"), (0.4, "#bfe0f2"), (0.5, "#fde6c0"), (1, "#fde6c0")]); cl = ("#ffffff", "#f1d6cc")
        layers = [(0.34, 0.47, ["#b4c2da", "#c3cde0"], "#dbe6f2", 1.0), (0.42, 0.56, ["#e4c6a6", "#d9b796", "#ecd3b4"], "#a3c3d9", 1.0)]
    else:
        im = grad_img(W, H, [(0, "#3d3a78"), (0.24, "#8a5f9c"), (0.38, "#e0789a"), (0.5, "#ffb56a"), (1, "#ffb56a")]); cl = ("#ffcfb0", "#c4708e")
        layers = [(0.36, 0.48, ["#8a5d8c", "#93678f"], "#ffd49a", 0.12), (0.43, 0.58, ["#4a3a62", "#54406a"], "#ffcf7a", 0.38)]
    d = ImageDraw.Draw(im)
    if mode == "sunset":
        for R, c in ((260, (255, 190, 120)), (150, (255, 215, 150)), (70, (255, 240, 200))):
            d.ellipse([W * 0.45 - R, H * 0.46 - R, W * 0.45 + R, H * 0.46 + R], fill=c)
    for i in range(8):
        cx, cy, w = rng.uniform(0, W), rng.uniform(0.05, 0.3) * H, rng.uniform(220, 480)
        blobs = [(cx + rng.uniform(-w / 2, w / 2), cy + rng.uniform(-w * 0.07, w * 0.05), rng.uniform(w * 0.16, w * 0.3)) for _ in range(6)]
        for ex, ey, er in blobs:
            d.ellipse([ex - er, ey - er * 0.55 + er * 0.22, ex + er, ey + er * 0.55 + er * 0.22], fill=cl[1])
        for ex, ey, er in blobs:
            d.ellipse([ex - er, ey - er * 0.55, ex + er, ey + er * 0.55 - er * 0.12], fill=cl[0])
    for t0, t1, cols, wc, litp in layers:
        x = -40
        while x < W:
            bw = rng.uniform(110, 300); top = rng.uniform(t0, t1) * H; c = rng.choice(cols)
            d.rectangle([x, top, x + bw, H], fill=c)
            if rng.random() < 0.4:
                d.rectangle([x + bw * 0.3, top - 30, x + bw * 0.5, top], fill=c)
            for yy in range(int(top + 22), H, 40):
                for xx in range(int(x + 16), int(x + bw - 26), 34):
                    d.rectangle([xx, yy, xx + 16, yy + 20], fill=hexi(wc) if rng.random() < litp else dk(c, 0.8))
            x += bw - 2
    if mode == "day":
        for k in range(46):
            side = k % 2; cx = rng.uniform(0, 0.22) * W if side == 0 else rng.uniform(0.78, 1.0) * W; cy = rng.uniform(0.62, 1.0) * H; r = rng.uniform(60, 140)
            d.ellipse([cx - r, cy - r * 0.8, cx + r, cy + r * 0.8], fill=hexi(("#5f9e52", "#73b363", "#4f8c46")[k % 3]))
    im.save(path)


def paint_skyline(path, Wm, zb, zt, tops, cols, win, litp, rim, seed, W=4096, haze=None):
    rng = random.Random(seed); H = int(round(W * (zt - zb) / Wm)); ppm = W / Wm
    im = Image.new("RGBA", (W, H), (0, 0, 0, 0)); d = ImageDraw.Draw(im)

    def yp(z):
        return (zt - z) / (zt - zb) * H
    x = 0.0
    while x < W:
        bw = rng.uniform(9, 30) * ppm; top = yp(rng.uniform(*tops)); c = hexi(rng.choice(cols))
        x1 = min(W, x + bw); d.rectangle([x, top, x1, H], fill=c + (255,))
        if rng.random() < 0.45:
            tw = bw * rng.uniform(0.15, 0.3); tx = x + bw * rng.uniform(0.15, 0.6)
            d.rectangle([tx, top - 2.5 * ppm, tx + tw, top], fill=c + (255,))
        if rng.random() < 0.3:
            ax = x + bw * rng.uniform(0.2, 0.8); d.line([(ax, top), (ax, top - 6 * ppm)], fill=c + (255,), width=max(1, int(0.3 * ppm)))
        if win:
            wy = top + 2.2 * ppm
            while wy < H:
                wx = x + 1.5 * ppm
                while wx < x1 - 2.4 * ppm:
                    col = hexi(win) if rng.random() < litp else tuple(int(v * 0.8) for v in c)
                    d.rectangle([wx, wy, wx + 1.3 * ppm, wy + 1.1 * ppm], fill=col + (255,)); wx += 3.3 * ppm
                wy += 3.2 * ppm
        if rim:
            d.rectangle([x, top, x + 0.7 * ppm, H], fill=hexi(rim) + (255,)); d.rectangle([x, top, x1, top + 0.35 * ppm], fill=hexi(rim) + (255,))
        if x1 >= W:
            break
        x = x1 - 1
    if haze:
        hz = Image.new("RGBA", (W, H), hexi(haze) + (0,)); hd = ImageDraw.Draw(hz)
        for y in range(H):
            hd.line([(0, y), (W, y)], fill=hexi(haze) + (int(150 * y / H),))
        im = Image.composite(Image.alpha_composite(im, hz), im, im.getchannel("A"))
    im.save(path)


def make_textures():
    jobs = [("planks.png", lambda p: paint_planks(p)), ("tiles.png", lambda p: paint_tiles(p, "#e6eef0", "#b8c6cc", 4)),
            ("tiles_hall.png", lambda p: paint_tiles(p, "#cdbb9f", "#9c8a72", 2, alt="#bba78b")),
            ("tiles_balc.png", lambda p: paint_tiles(p, "#c7a995", "#9d8170", 3)),
            ("view_day.png", lambda p: paint_view(p, "day")), ("view_sunset.png", lambda p: paint_view(p, "sunset")),
            ("sky_near.png", lambda p: paint_skyline(p, 210, -36, 14, (-16, 5), ["#3d2f55", "#46365e", "#3a3050"], "#ffcf7a", 0.3, "#d9826a", 11)),
            ("sky_mid.png", lambda p: paint_skyline(p, 460, -95, 30, (-22, 22), ["#6a4f7e", "#77598a", "#6f5585"], "#ffd38a", 0.16, "#ec9c7a", 12, haze="#8a6390")),
            ("sky_far.png", lambda p: paint_skyline(p, 1020, -70, 50, (-12, 44), ["#b07a9a", "#bc86a2", "#a8789a"], "#ffd9a0", 0.05, None, 13, haze="#d08a9a"))]
    for nm, fn in jobs:
        if not (TEX / nm).exists():
            t1 = time.time(); fn(TEX / nm); print(f"[tex] {nm} {time.time() - t1:.1f}s", flush=True)


# ---------------------------------------------------------------- العامل
clear()
if A.worker:
    tasks = json.loads(Path(A.tasks_file).read_text())
    ST["room"] = "kitchen"; setup_render(A.threads)
    times = {}
    for i, n in enumerate(tasks):
        try:
            fd = os.open(f"{A.tasks_file}.c{i}", os.O_CREAT | os.O_EXCL | os.O_WRONLY); os.close(fd)
        except FileExistsError:
            continue
        t1 = time.time(); render_plate(n)
        times[n] = round(time.time() - t1 - ST["build_s"], 2)
        print(f"[w{A.index}] {n} {times[n]}s (+build {ST['build_s']:.1f}s)", flush=True)
        Path(f"{A.tasks_file}.t{A.index}").write_text(json.dumps(times))
    sys.exit(0)

# ---------------------------------------------------------------- الرئيسي
T0 = time.time()
make_textures()
names = ORDER if A.plates == "all" else [n for n in A.plates.split(",") if n]
layout = {}
for room in ("kitchen", "living", "hall", "balcony"):
    rn = [n for n in names if cfg_of(n)["room"] == room]
    if not rn:
        continue
    ensure(room, False)
    for n in rn:
        c = cfg_of(n); lay = plate_layout(ST["cams"][c["cam"]], c)
        if c["mess"]:
            lay = dict(lay, note=f"same camera as {c['cam']} (mess version: flour, batter splats, oven smoke); " + lay["note"])
        layout[n] = lay
_lp = OUT / "layout.json"
merged = json.loads(_lp.read_text()) if _lp.exists() else {}
merged.update(layout); _lp.write_text(json.dumps(merged, ensure_ascii=False, indent=1))
for n, v in layout.items():
    print(f"[layout] {n}: floor_y={v['floor_y']} char_h={v['char_h']} x_range={v['x_range']}", flush=True)

tasks = sorted(names, key=lambda n: (cfg_of(n)["room"], cfg_of(n)["mess"]))
tf = OUT / "_tasks.json"; tf.write_text(json.dumps(tasks))
for p in OUT.glob("_tasks.json.*"):
    p.unlink()
nj = max(1, min(A.jobs, len(tasks))); thr = A.threads or max(1, (os.cpu_count() or 4) // nj)
cmd = [sys.executable, str(Path(__file__).resolve()), "--out", str(OUT), "--samples", str(A.samples), "--line", str(A.line),
       "--worker", "--tasks-file", str(tf), "--threads", str(thr)]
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
_tp = OUT / "render_timing.json"
timing = json.loads(_tp.read_text()) if _tp.exists() else {}
st1 = timing.get("stills_1080_s", {}); st1.update(times)
timing.update({"stills_1080_s": st1, "still_1080_mean_s": round(sum(st1.values()) / max(1, len(st1)), 1),
               "last_run": {"plates": len(tasks), "workers": nj, "threads_per_worker": thr, "wall_s": round(wall, 1), "total_s": round(time.time() - T0, 1)},
               "samples": A.samples, "line_px_1080": A.line, "engine": "Cycles CPU, emission toon (2 steps + highlight), 0 bounces, OIDN, Freestyle",
               "note": "per-plate seconds exclude scene build; 1920x1080 only (4K deferred)"})
_tp.write_text(json.dumps(timing, ensure_ascii=False, indent=1))

if A.sheet:
    items = [(n, OUT / f"{n}.png", merged.get(n)) for n in ORDER]
    tw, th, lab, cols = 480, 270, 24, 4
    rows = (len(items) + cols - 1) // cols
    sheet = Image.new("RGB", (cols * tw, rows * (th + lab)), "#202020"); d = ImageDraw.Draw(sheet)
    lf = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 13); k = tw / W0
    for i, (n, p, ly) in enumerate(items):
        x, y = (i % cols) * tw, (i // cols) * (th + lab); label = n
        if p.exists():
            im = Image.open(p).convert("RGB").resize((tw, th), Image.LANCZOS); d2 = ImageDraw.Draw(im)
            if ly:
                fy = min(th - 2, ly["floor_y"] * k); x0, x1 = ly["x_range"]; cxp = (x0 + x1) / 2 * k
                d2.line([(0, fy), (tw, fy)], fill=(255, 40, 40), width=2)
                d2.line([(cxp, ly["floor_y"] * k), (cxp, ly["floor_y"] * k - ly["char_h"] * k)], fill=(40, 255, 80), width=3)
                label += f"  floor_y={ly['floor_y']} char_h={ly['char_h']}"
            sheet.paste(im, (x, y + lab))
        d.text((x + 6, y + 5), label, fill="white", font=lf)
    sheet.save(A.sheet)
shutil.rmtree(TEX, ignore_errors=True)
print("[interior3d] done", json.dumps(timing, ensure_ascii=False), flush=True)
