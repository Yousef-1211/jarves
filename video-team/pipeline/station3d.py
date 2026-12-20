#!/usr/bin/env python3
"""station3d.py - لوحات محطة قمرية 3D بأسلوب أنمي (اليوم 10: "بيب").

ثلاث بيئات إجرائية في Blender: وحدة السكن والورشة (module + باب غرفة الضغط)، غرفة التحكم بنافذة كبيرة على الأفق،
وسطح القمر (كثبان رمادية، المحطة بعيدة، مصفوفة ألواح شمسية). نسخ حالة بنفس الكاميرا: *_alarm (ضوء أحمر وشاشات مطفأة)
وarray_broken (لوح مكسور ودخان cel وشرر ثابت). نسخ الحالة ترث seats من لوحتها الأصلية (نفس الكاميرا).

يستورد الدوال من interior3d.py وnature3d.py بـ ast (بلا تشغيل وحدتيهما): toon بخطوتين T، flat، texw، texmat،
الهندسة (box/cyl/ball/quad/ngon/rod)، الكاميرا، plate_layout، setup_render (Cycles CPU + Freestyle + nofs)، وrock.
اللون (إلزام 4): الظل = لون السطح نفسه × 0.7 (لا بنفسجي)؛ المحطة باردة (أزرق مخضر)، الإنذار أحمر، السطح رمادي.
السماء سوداء تمامًا في Blender، ثم النجوم والأرض 2D في post على قناع البكسلات السوداء فقط:
Image.composite(الطبقة, الصورة, القناع) - القناع أبيض حيث تظهر الطبقة.

  python3 video-team/pipeline/station3d.py --out <plates> --jobs 4 --sheet <check.png>
  python3 video-team/pipeline/station3d.py --out <plates> --plates array,array_broken   # إعادة جزئية (layout/timing بالدمج)
  python3 video-team/pipeline/station3d.py --out <tmp> --test                           # 25٪ و4 عينات لكشف الأخطاء
"""
import argparse, ast, json, math, os, random, shutil, subprocess, sys, time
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
ap.add_argument("--test", action="store_true")
ap.add_argument("--worker", action="store_true")
ap.add_argument("--tasks-file", default="")
ap.add_argument("--index", type=int, default=0)
A = ap.parse_args()
OUT = Path(A.out).resolve(); OUT.mkdir(parents=True, exist_ok=True)
TEX = OUT / "_tex"; TEX.mkdir(exist_ok=True)

import bpy, bmesh  # noqa: E402
from mathutils import Vector, Matrix  # noqa: E402
from bpy_extras.object_utils import world_to_camera_view  # noqa: E402

W0, H0 = 1920, 1080
sc = bpy.context.scene
COL = sc.collection
NOFS = bpy.data.collections.new("nofs"); COL.children.link(NOFS)
ST = {"key": None, "room": None, "scene": None, "state": None, "cams": {}, "glows": [], "smoke": [], "sparks": [], "build_s": 0.0, "ls": None}
_M = {}
HERE = Path(__file__).resolve().parent


def borrow(fname, names):
    """ينسخ تعريفات الدوال المطلوبة من وحدة شقيقة وينفذها في globals هذه الوحدة (فترى ROOMS/ST/sc الخاصة بنا)."""
    tree = ast.parse((HERE / fname).read_text(encoding="utf-8"))
    got = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in names]
    exec(compile(ast.Module(body=got, type_ignores=[]), str(HERE / fname), "exec"), globals())
    miss = sorted(set(names) - {n.name for n in got})
    if miss:
        print(f"[borrow] {fname}: missing {miss}", flush=True)
    return [n.name for n in got]


BORROWED = {
    "nature3d.py": borrow("nature3d.py", ["rock"]),
    "interior3d.py": borrow("interior3d.py", ["nv", "hexc", "hexi", "lin", "tint", "_nt", "set_ramp", "T", "flat", "texw", "texmat",
                                              "_obj", "_me", "cyl", "ball", "box", "quad", "ngon", "rod", "aim", "make_cam", "clear",
                                              "proj", "plate_layout", "setup_render"]),
}

# الإضاءة: sh = lit × 0.7 بنفس الصبغة (الظل أغمق 30٪ من لون السطح، لا بنفسجي)
ROOMS = {
    "station": dict(L=nv(0.3, -0.5, 1.0), lit=(0.93, 1.0, 1.03), sh=(0.65, 0.70, 0.72), hi=(1.03, 1.1, 1.13), line="#24343a"),
    "alarm": dict(L=nv(0.3, -0.5, 1.0), lit=(1.0, 0.52, 0.48), sh=(0.70, 0.36, 0.34), hi=(1.1, 0.6, 0.55), line="#3a1416"),
    "surface": dict(L=nv(-0.6, -0.5, 0.62), lit=(1.0, 1.0, 1.0), sh=(0.70, 0.70, 0.72), hi=(1.08, 1.08, 1.1), line="#1e2228"),
}
ROOMS["kitchen"] = ROOMS["station"]  # setup_render المستعار يقرأ هذا المفتاح قبل أول بناء
EARTH = {"surface": (nv(-0.15, 1.0, 0.25), 5.0), "control": (nv(0.12, 1.0, 0.12), 6.0)}  # الاتجاه، نصف القطر الزاوي
_ROCK = {"ok": True}


def sst(a, b, x):
    t = min(1.0, max(0.0, (x - a) / (b - a))); return t * t * (3 - 2 * t)


def mesh_from(name, verts, faces, m, col=None, smooth=False):
    me = bpy.data.meshes.new(name); me.from_pydata([tuple(v) for v in verts], [], faces); me.update()
    if smooth:
        try:
            me.shade_smooth()
        except Exception:
            for p in me.polygons:
                p.use_smooth = True
    return _obj(name, me, m, (0, 0, 0), col=col)


def wall(name, plane, fixed, U, V, m, holes=(), ports=()):
    """جدار شبكة واحدة (nofs) بفتحات مستطيلة ونوافذ دائرية (حلقة تملأ المربع حول الدائرة)."""
    rects = list(holes) + [(uc - s, uc + s, vc - s, vc + s) for uc, vc, s, r in ports]
    us = {U[0], U[1]}; vs = {V[0], V[1]}
    for a, b, c, d in rects:
        us |= {a, b}; vs |= {c, d}
    us, vs = sorted(us), sorted(vs)
    P = (lambda u, v: (u, fixed, v)) if plane == "y" else (lambda u, v: (fixed, u, v))
    verts, idx, faces = [], {}, []

    def vid(u, v):
        k = (round(u, 4), round(v, 4))
        if k not in idx:
            idx[k] = len(verts); verts.append(P(u, v))
        return idx[k]
    for i in range(len(us) - 1):
        for j in range(len(vs) - 1):
            cu, cv = (us[i] + us[i + 1]) / 2, (vs[j] + vs[j + 1]) / 2
            if any(a < cu < b and c < cv < d for a, b, c, d in rects):
                continue
            faces.append((vid(us[i], vs[j]), vid(us[i + 1], vs[j]), vid(us[i + 1], vs[j + 1]), vid(us[i], vs[j + 1])))
    for uc, vc, s, r in ports:
        N = 32; rg = []
        for k in range(N):
            a = 2 * math.pi * k / N; ca, sa = math.cos(a), math.sin(a); f = s / max(abs(ca), abs(sa))
            rg.append((vid(uc + f * ca, vc + f * sa), vid(uc + r * ca, vc + r * sa)))
        for k in range(N):
            o0, i0 = rg[k]; o1, i1 = rg[(k + 1) % N]; faces.append((o0, o1, i1, i0))
    return mesh_from(name, verts, faces, m, col=NOFS)


def ring(name, c, plane, rin, rout, depth, m, N=40):
    def P(u, v, w):
        return (c[0] + u, c[1] + w, c[2] + v) if plane == "y" else (c[0] + w, c[1] + u, c[2] + v)
    verts = []
    for r, w in ((rin, -depth / 2), (rout, -depth / 2), (rin, depth / 2), (rout, depth / 2)):
        verts += [P(r * math.cos(2 * math.pi * k / N), r * math.sin(2 * math.pi * k / N), w) for k in range(N)]
    faces = []
    for a, b in ((0, 1), (2, 3), (0, 2), (1, 3)):
        for k in range(N):
            k1 = (k + 1) % N; faces.append((a * N + k, a * N + k1, b * N + k1, b * N + k))
    return mesh_from(name, verts, faces, m)


def disc(cx, cy, z, rx, ry, m, n=22, name="decal"):
    return ngon([(cx + rx * math.cos(2 * math.pi * k / n), cy + ry * math.sin(2 * math.pi * k / n), z) for k in range(n)], m, col=NOFS, name=name)


def myrock(c, r, scl, seed, m):
    rng = random.Random(seed); bm = bmesh.new(); bmesh.ops.create_icosphere(bm, subdivisions=2, radius=r)
    for v in bm.verts:
        v.co *= rng.uniform(0.82, 1.12); v.co.z = max(v.co.z, -0.3 * r)
    return _obj("rock", _me("rock", bm), m, c, scale=scl)


def place_rock(c, r, scl, seed, m):
    if _ROCK["ok"]:
        try:
            return rock(c, r, scl, seed, m)  # من nature3d.py
        except Exception as e:
            _ROCK["ok"] = False; print("[rock] nature3d.rock unusable, fallback:", repr(e)[:120], flush=True)
    return myrock(c, r, scl, seed, m)


def hfun(x, y):
    near = min(math.hypot(x - 1, (y - 3) * 0.75), math.hypot(x - 16, y - 48) * 1.4)
    k = sst(16, 42, near)
    h = k * (1.1 + 0.9 * math.sin(x * 0.061 + 1.3) * math.sin(y * 0.047 + 0.4) + 0.5 * math.sin(x * 0.13 + y * 0.09))
    d = math.hypot(x, y)
    h += sst(110, 300, d) * (14 + 9 * math.sin(x * 0.011 + 0.7) + 5 * math.sin(x * 0.029 + 2.1) + 4 * math.sin(y * 0.017))
    for cx, cy, R, a in ((-38, 52, 9, 1.6), (40, 20, 7, 1.2), (-25, 95, 14, 2.4), (60, 110, 18, 3.0), (-70, 30, 10, 1.5)):
        h += k * a * math.exp(-((math.hypot(x - cx, y - cy) - R) / (0.28 * R)) ** 2)
    return max(0.0, h)


def terrain(name, xs, ys, m):
    nx = len(xs); verts = [(x, y, hfun(x, y)) for y in ys for x in xs]
    faces = [(j * nx + i, j * nx + i + 1, (j + 1) * nx + i + 1, (j + 1) * nx + i) for j in range(len(ys) - 1) for i in range(nx - 1)]
    return mesh_from(name, verts, faces, m, col=NOFS, smooth=True)


def spread(c, R, n, p=1.8):
    return [c + math.copysign(abs(t) ** p, t) * R for t in (2 * i / (n - 1) - 1 for i in range(n))]


# ---------------------------------------------------------------- عناصر مشتركة
def ceiling_lights(X0, X1, HH, ys, alarm):
    lm = flat("#6a2626") if alarm else flat("#effdff")
    for y in ys:
        box((X0 + 1.0, y - 0.12, HH - 0.06), (X1 - 1.0, y + 0.12, HH - 0.02), lm, name="lightstrip")
    for y in (-1.5, 0.0, 1.5):
        box((X0, y - 0.07, HH - 0.12), (X1, y + 0.07, HH), T("#7d8d93"), name="beam")


def shell(X0, X1, Y0, Y1, HH, back_holes=(), back_ports=(), left_ports=(), right_holes=()):
    L = ROOMS[ST["room"]]["lit"]
    quad([(X0, Y0, 0), (X1, Y0, 0), (X1, Y1, 0), (X0, Y1, 0)], texw(TEX / "floor.png", 1.0, "xy", L), col=NOFS, name="floor")
    quad([(X0, Y0, HH), (X1, Y0, HH), (X1, Y1, HH), (X0, Y1, HH)], texw(TEX / "ceil.png", 1.2, "xy", tint(L, (0.72,) * 3)), col=NOFS, name="ceil")
    wb = texw(TEX / "panel.png", 1.2, "xz", L); ws = texw(TEX / "panel.png", 1.2, "yz", tint(L, (0.84,) * 3))
    wall("wall_back", "y", Y1, (X0, X1), (0, HH), wb, holes=back_holes, ports=back_ports)
    wall("wall_front", "y", Y0, (X0, X1), (0, HH), wb)
    wall("wall_left", "x", X0, (Y0, Y1), (0, HH), ws, ports=left_ports)
    wall("wall_right", "x", X1, (Y0, Y1), (0, HH), ws, holes=right_holes)
    rib = T("#7d8d93")
    for x in (X0 + 0.06, -1.15, 1.15, X1 - 0.06):
        box((x - 0.06, Y1 - 0.07, 0), (x + 0.06, Y1, HH), rib, name="rib")
    for y in (-1.6, 1.9):
        box((X0, y - 0.06, 0), (X0 + 0.07, y + 0.06, HH), rib, name="rib")
    for y in (-1.6, 2.2):
        box((X1 - 0.07, y - 0.06, 0), (X1, y + 0.06, HH), rib, name="rib")
    box((X0, Y1 - 0.05, 2.38), (X1, Y1, 2.46), rib, name="rail")
    box((X0, Y0, 2.38), (X0 + 0.05, Y1, 2.46), rib, name="rail")
    box((X0, Y1 - 0.03, 0), (X1, Y1, 0.1), T("#56636a"), name="kick")
    rod((X0, Y1 - 0.15, 2.6), (X1, Y1 - 0.15, 2.6), 0.045, T("#8c9ca0"))
    rod((X0, Y1 - 0.28, 2.68), (X1, Y1 - 0.28, 2.68), 0.035, T("#d0844c"))


def screen(verts, alarm, tex="ui_main.png"):
    return quad(verts, flat("#121a1d") if alarm else texmat(TEX / tex), name="screen")


def beacons(pts):
    for p in pts:
        ball(p, 0.07, flat("#ff3a30"), name="beacon"); ST["glows"].append((Vector(p), 1.1, (170, 22, 18)))


def stool(x, y, zs, cush, back=-1):
    g = T("#7f8e94")
    cyl((x, y, 0.02), 0.24, 0.04, g, seg=20, name="chair_base")
    rod((x, y, 0.04), (x, y, zs - 0.06), 0.03, g)
    cyl((x, y, zs - 0.035), 0.22, 0.07, T(cush), seg=24, name="chair_seat")
    rod((x, y + back * 0.2, zs), (x, y + back * 0.2, zs + 0.12), 0.02, g)
    box((x - 0.17, y + back * 0.2 - 0.03, zs + 0.12), (x + 0.17, y + back * 0.2 + 0.03, zs + 0.38), T(cush), name="chair_back")


def office_chair(x, y, zs, cush):
    g = T("#6c7b81"); c = T(cush)
    cyl((x, y, 0.02), 0.3, 0.04, g, seg=20, name="chair_base")
    rod((x, y, 0.04), (x, y, zs - 0.08), 0.035, g)
    cyl((x, y, zs - 0.045), 0.26, 0.09, c, seg=24, name="chair_seat")
    box((x - 0.22, y - 0.29, zs + 0.06), (x + 0.22, y - 0.22, zs + 0.6), c, name="chair_back")
    for sx in (-1, 1):
        rod((x + sx * 0.25, y - 0.15, zs + 0.18), (x + sx * 0.25, y + 0.12, zs + 0.18), 0.025, g)
        rod((x + sx * 0.25, y - 0.1, zs), (x + sx * 0.25, y - 0.1, zs + 0.18), 0.02, g)


# ---------------------------------------------------------------- البيئات
def build_module(state):
    al = state == "alarm"; X0, X1, Y0, Y1, HH = -3, 3, -3, 3, 2.8
    shell(X0, X1, Y0, Y1, HH, back_ports=[(-2.05, 1.55, 0.5, 0.4), (2.05, 1.55, 0.5, 0.4)], left_ports=[(0.4, 1.55, 0.5, 0.4)],
          right_holes=[(0.0, 1.3, 0.0, 2.1)])
    fr = T("#5c686e")
    ring("port", (-2.05, Y1, 1.55), "y", 0.4, 0.5, 0.12, fr); ring("port", (2.05, Y1, 1.55), "y", 0.4, 0.5, 0.12, fr)
    ring("port", (X0, 0.4, 1.55), "x", 0.4, 0.5, 0.12, fr)
    ceiling_lights(X0, X1, HH, (-0.75, 0.75, 2.25), al)
    box((-0.98, Y1 - 0.06, 1.28), (0.98, Y1, 2.32), T("#3f4b50"), name="screen_frame")
    screen([(-0.9, Y1 - 0.065, 1.35), (0.9, Y1 - 0.065, 1.35), (0.9, Y1 - 0.065, 2.25), (-0.9, Y1 - 0.065, 2.25)], al)
    box((X0, -1.08, 1.22), (X0 + 0.04, -0.12, 1.88), T("#3f4b50"), name="screen_frame")
    screen([(X0 + 0.045, -1.0, 1.3), (X0 + 0.045, -0.2, 1.3), (X0 + 0.045, -0.2, 1.8), (X0 + 0.045, -1.0, 1.8)], al, "ui_side.png")
    # طاولة الورشة (المنتصف من x=-0.6 إلى 0.4 فارغ لبيب مستلقيًا)
    top = T("#9aa7ae"); leg = T("#56636a")
    box((-1.35, 1.6, 0.86), (1.35, 2.45, 0.94), top, name="bench")
    box((-1.35, 1.58, 0.88), (1.35, 1.6, 0.92), T("#d0844c"), name="bench_edge")
    for x in (-1.3, 1.24):
        for y in (1.64, 2.38):
            box((x, y, 0), (x + 0.06, y + 0.06, 0.86), leg, name="leg")
    box((0.55, 1.72, 0.0), (1.28, 2.4, 0.84), T("#768890"), name="cabinet")
    for z in (0.28, 0.56):
        box((0.56, 1.7, z - 0.01), (1.27, 1.72, z + 0.01), leg, name="drawer")
    for z in (0.17, 0.44, 0.71):
        box((0.84, 1.69, z), (0.99, 1.71, z + 0.03), T("#c9d2d6"), name="handle")
    box((0.75, 2.0, 0.94), (1.2, 2.3, 1.12), T("#d9663a"), name="toolbox")
    rod((0.85, 2.15, 1.12), (1.1, 2.15, 1.12), 0.015, T("#3a4348"))
    box((-1.2, 2.05, 0.94), (-0.8, 2.35, 0.98), T("#5f6f76"), name="tray")
    rng = random.Random(4)
    for _ in range(7):
        ball((rng.uniform(-1.15, -0.85), rng.uniform(2.1, 2.3), 0.99), 0.012, T("#c8cdd0"), sub=1, name="screw")
    rod((-0.55, 1.78, 0.955), (-0.42, 1.8, 0.955), 0.016, T("#e0b840")); rod((-0.42, 1.8, 0.955), (-0.25, 1.83, 0.955), 0.006, T("#b8c2c6"))
    rod((0.42, 1.74, 0.955), (0.58, 1.92, 0.955), 0.013, T("#a8b4ba")); cyl((0.6, 1.94, 0.955), 0.03, 0.012, T("#a8b4ba"), name="wrench_head")
    cyl((0.28, 2.3, 0.99), 0.045, 0.1, T("#e8e2d4"), name="mug")
    cyl((-1.1, 2.3, 0.955), 0.08, 0.03, T("#2f8f9a"), name="lamp_base")
    rod((-1.1, 2.3, 0.97), (-1.0, 2.2, 1.35), 0.015, T("#7f8e94")); rod((-1.0, 2.2, 1.35), (-0.8, 2.02, 1.42), 0.015, T("#7f8e94"))
    sh = cyl((-0.78, 2.0, 1.36), 0.11, 0.12, T("#2f8f9a"), r2=0.04, name="lamp_shade"); sh.rotation_euler = (math.radians(-25), 0, 0)
    ball((-0.78, 2.0, 1.3), 0.035, flat("#5a3030") if al else flat("#fff6d8"), name="bulb")
    stool(-0.7, 1.05, 0.51, "#3f8f9a"); stool(0.75, 1.0, 0.51, "#3f8f9a")
    # خزائن ورف زراعة مائية
    box((2.5, -2.7, 0), (2.95, -1.3, 2.05), T("#5f8e9b"), name="locker")
    for y in (-2.23, -1.77):
        box((2.48, y - 0.01, 0.05), (2.5, y + 0.01, 2.0), T("#3f5a62"), name="locker_div")
    sm = T("#8c9ca0")
    for z in (0.45, 0.95, 1.45):
        box((X0 + 0.02, 1.0, z - 0.03), (X0 + 0.45, 2.4, z), sm, name="shelf")
        for i in range(5):
            ball((X0 + 0.24, 1.15 + i * 0.27, z + 0.07), 0.07 + 0.03 * ((i + int(z * 10)) % 3), T(("#6fb85e", "#5aa04e", "#86c96e")[i % 3]), name="plant")
        box((X0 + 0.02, 1.0, z + 0.36), (X0 + 0.06, 2.4, z + 0.38), flat("#5a2a2a") if al else flat("#fff2c0"), name="growlight")
    for y in (1.0, 2.37):
        box((X0 + 0.02, y, 0), (X0 + 0.45, y + 0.03, 1.85), sm, name="shelf_post")
    # باب غرفة الضغط (الجدار الأيمن)
    box((3.02, 0.0, 0.0), (3.1, 1.3, 2.1), T("#8d9ca3"), name="airlock_door")
    jm = T("#4c585e")
    box((2.9, -0.18, 0), (3.0, 0.0, 2.28), jm, name="jamb"); box((2.9, 1.3, 0), (3.0, 1.48, 2.28), jm, name="jamb")
    box((2.9, -0.18, 2.1), (3.0, 1.48, 2.28), jm, name="jamb")
    wm = texmat(TEX / "warn.png"); x = 2.895
    quad([(x, 0.0, 0), (x, -0.18, 0), (x, -0.18, 2.1), (x, 0.0, 2.1)], wm, name="warn")
    quad([(x, 1.48, 0), (x, 1.3, 0), (x, 1.3, 2.1), (x, 1.48, 2.1)], wm, name="warn")
    quad([(x, 1.48, 2.1), (x, -0.18, 2.1), (x, -0.18, 2.28), (x, 1.48, 2.28)], wm, name="warn")
    quad([(2.25, -0.18, 0.003), (2.9, -0.18, 0.003), (2.9, 1.48, 0.003), (2.25, 1.48, 0.003)], wm, col=NOFS, name="warn_floor")
    g = cyl((3.015, 0.65, 1.55), 0.17, 0.02, flat("#1c3640"), seg=28, name="door_glass"); g.rotation_euler = (0, math.pi / 2, 0)
    ring("door_ring", (3.01, 0.65, 1.55), "x", 0.17, 0.23, 0.04, T("#5c686e"))
    ring("wheel", (2.99, 0.65, 1.0), "x", 0.12, 0.15, 0.03, T("#d0844c"))
    for a in range(0, 360, 90):
        rod((2.99, 0.65, 1.0), (2.99, 0.65 + 0.13 * math.cos(math.radians(a)), 1.0 + 0.13 * math.sin(math.radians(a))), 0.012, T("#d0844c"))
    box((2.96, 1.56, 1.5), (3.0, 1.7, 1.64), flat("#ff2a2a") if al else flat("#4dff9e"), name="door_light")
    box((2.96, -0.55, 1.1), (3.0, -0.27, 1.45), T("#3f4b50"), name="door_panel")
    quad([(2.955, -0.3, 1.25), (2.955, -0.52, 1.25), (2.955, -0.52, 1.42), (2.955, -0.3, 1.42)], flat("#3a1214") if al else flat("#3ee3f0"), name="door_screen")
    if al:
        beacons([(-2.92, 1.0, 2.25), (2.92, -1.0, 2.25), (0.0, 2.9, 2.52)])


def build_control(state):
    al = state == "alarm"; X0, X1, Y0, Y1, HH = -3, 3, -3, 3, 2.8
    shell(X0, X1, Y0, Y1, HH, back_holes=[(-2.3, 2.3, 0.95, 2.45)])
    fm = T("#4c585e")
    box((-2.4, 2.85, 0.85), (2.4, 3.0, 0.95), fm, name="sill"); box((-2.4, 2.85, 2.45), (2.4, 3.0, 2.55), fm, name="header")
    box((-2.4, 2.85, 0.85), (-2.3, 3.0, 2.55), fm, name="jamb"); box((2.3, 2.85, 0.85), (2.4, 3.0, 2.55), fm, name="jamb")
    for x in (-0.77, 0.77):
        box((x - 0.04, 2.88, 0.95), (x + 0.04, 3.0, 2.45), fm, name="mullion")
    ceiling_lights(X0, X1, HH, (-0.75, 0.75), al)
    box((-2.1, 2.2, 0), (2.1, 2.75, 0.72), T("#56666d"), name="console")
    box((-2.1, 2.55, 0.72), (2.1, 2.75, 0.95), T("#56666d"), name="console_back")
    quad([(-2.1, 2.2, 0.76), (2.1, 2.2, 0.76), (2.1, 2.75, 0.95), (-2.1, 2.75, 0.95)], T("#3c494f"), name="console_top")
    box((-2.1, 2.2, 0.72), (2.1, 2.24, 0.76), T("#3c494f"), name="console_lip")
    n = Vector((0, -0.19, 0.55)).normalized()

    def sp(x, t):
        return tuple(Vector((x, 2.2 + 0.55 * t, 0.76 + 0.19 * t)) + n * 0.006)
    for x0, x1 in ((-1.9, -0.75), (-0.55, 0.55), (0.75, 1.9)):
        screen([sp(x0, 0.3), sp(x1, 0.3), sp(x1, 0.9), sp(x0, 0.9)], al, "ui_console.png")
    cols = ("#46e6ff", "#ffcc4d", "#7dff8a", "#ff6b6b")
    for i, x in enumerate([-1.95 + 0.13 * k for k in range(30)]):
        c = ("#ff3030" if i % 5 == 0 else "#2a1416") if al else cols[i % 4]
        box((x, 2.26, 0.77), (x + 0.07, 2.31, 0.79), flat(c), name="button")
    for x0 in (-2.05, 1.45):
        box((x0, 2.6, 0.95), (x0 + 0.6, 2.68, 1.38), T("#3f4b50"), name="monitor")
        screen([(x0 + 0.04, 2.595, 0.99), (x0 + 0.56, 2.595, 0.99), (x0 + 0.56, 2.595, 1.34), (x0 + 0.04, 2.595, 1.34)], al, "ui_side.png")
    office_chair(-0.8, 1.7, 0.54, "#2f7f8c"); office_chair(0.85, 1.65, 0.54, "#2f7f8c")
    box((X0, -2.0, 1.1), (X0 + 0.04, 0.0, 2.1), T("#3f4b50"), name="screen_frame")
    screen([(X0 + 0.045, -1.92, 1.18), (X0 + 0.045, -0.08, 1.18), (X0 + 0.045, -0.08, 2.02), (X0 + 0.045, -1.92, 2.02)], al)
    box((2.5, -2.7, 0), (2.95, -1.0, 2.05), T("#5f8e9b"), name="locker")
    for y in (-2.13, -1.57):
        box((2.48, y - 0.01, 0.05), (2.5, y + 0.01, 2.0), T("#3f5a62"), name="locker_div")
    # الخارج عبر النافذة: أرض القمر (nofs) بإضاءة الشمس الرمادية
    keep = ST["room"]; ST["room"] = "surface"
    terrain("terrain_out", spread(0, 800, 101), [3.25 + (i / 90) ** 1.8 * 900 for i in range(91)], T("#a3a4a8"))
    for i, (x, y, r) in enumerate(((-4, 12, 0.6), (3.5, 9, 0.4), (7, 18, 0.9), (-9, 22, 1.2), (1.5, 30, 1.5))):
        place_rock((x, y, 0.25 * r), r, (1.3, 1.0, 0.7), 40 + i, T("#8e8f93"))
    rod((25, 40, 0), (25, 40, 9), 0.12, T("#c9cfd2")); ball((25, 40, 9.1), 0.25, flat("#ff4040"), name="antenna_light")
    ST["room"] = keep
    if al:
        beacons([(-2.92, -1.0, 2.25), (2.92, 0.5, 2.25), (0.0, 2.85, 2.65)])


def panel(xc, yc, broken, mf, mb):
    M = Matrix.Translation((xc, yc, 1.1)) @ Matrix.Rotation(math.radians(35), 4, "X")
    if broken:
        M = Matrix.Translation((xc, yc - 0.1, 0.85)) @ Matrix.Rotation(math.radians(58), 4, "X") @ Matrix.Rotation(math.radians(-16), 4, "Y")
    o = box((-0.8, -0.5, -0.04), (0.8, 0.5, 0.0), mb, name="panel"); o.matrix_world = M @ Matrix.Translation(o.location)
    quad([tuple(M @ Vector(v)) for v in ((-0.78, -0.48, 0.004), (0.78, -0.48, 0.004), (0.78, 0.48, 0.004), (-0.78, 0.48, 0.004))], mf, name="cells")
    rod((xc, yc + 0.15, 0), (xc, yc + 0.15, 0.92 if broken else 1.05), 0.05, T("#9aa3a8"))


def build_surface(state):
    br = state == "broken"
    terrain("terrain", spread(1, 800, 111), [2 + math.copysign(abs(t) ** 1.8, t) * (900 if t > 0 else 300) for t in (2 * i / 120 - 1 for i in range(121))],
            T("#a3a4a8"))
    for i, (x, y, r) in enumerate(((6, -1, 1.6), (-7, 3, 2.2), (9.5, 5, 1.0), (-6, -7, 1.3), (4, 19, 2.5), (-11, 14, 3.0), (12, -6, 1.8))):
        disc(x, y, 0.004, r * 1.18, r * 1.18 * 0.9, T("#b6b7bb"), name="crater_rim")
        disc(x, y, 0.008, r, r * 0.9, T("#8d8e92"), name="crater")
    rng = random.Random(11); rm = T("#8e8f93")
    for i in range(34):
        x, y = rng.uniform(-30, 34), rng.uniform(-12, 40)
        if -7 < x < 11 and -11 < y < 15:
            continue
        r = rng.uniform(0.3, 1.4); place_rock((x, y, 0.25 * r), r, (rng.uniform(1, 1.6), rng.uniform(0.8, 1.3), rng.uniform(0.5, 0.8)), i, rm)
    for i in range(70):
        x, y = rng.uniform(-9, 13), rng.uniform(-10, 16); r = rng.uniform(0.04, 0.13)
        myrock((x, y, 0.2 * r), r, (1.3, 1.0, 0.7), 300 + i, rm).name = "pebble"
    # المحطة البعيدة
    hm = T("#dfe4e6"); om = T("#d0844c")
    rod((10, 48, 2.2), (22, 48, 2.2), 2.0, hm, seg=28); rod((14, 48, 2.2), (14.5, 48, 2.2), 2.06, om, seg=28)
    rod((16, 40, 2.0), (16, 47, 2.0), 1.4, hm, seg=24)
    ball((22, 56, 0), 3.2, T("#cfd6d9"), scale=(1, 1, 0.75), name="dome")
    for x in [11 + 1.5 * k for k in range(7)]:
        box((x, 45.95, 1.95), (x + 0.6, 46.1, 2.45), flat("#bff6ff"), name="hab_window")
    for x in (10.5, 21.5):
        for y in (46.8, 49.2):
            rod((x, y, 0), (x, y, 1.0), 0.12, T("#8c9ca0"))
    rod((19, 50, 4.0), (19, 50, 10), 0.1, T("#c9cfd2"))
    dsh = cyl((19, 50, 10.3), 1.2, 0.3, T("#e6eaec"), seg=24, r2=0.25, name="dish"); dsh.rotation_euler = (math.radians(60), 0, math.radians(20))
    ball((19, 50, 10.05), 0.18, flat("#ff4040"), name="antenna_light")
    disc(6, 40, 0.004, 5, 5, T("#8a8b8f"), name="pad")
    # مصفوفة الألواح الشمسية
    sm = texmat(TEX / "solar.png"); bm_ = T("#7d878c")
    for row, yc in enumerate((11.0, 13.6)):
        rod((-4.2, yc + 0.15, 0.75), (9.0, yc + 0.15, 0.75), 0.04, bm_)
        for k in range(7):
            xc = -3.2 + 1.75 * k; b = br and row == 0 and k == 3
            panel(xc, yc, b, texmat(TEX / "solar_broken.png") if b else sm, bm_)
    box((9.3, 10.6, 0), (10.1, 11.4, 0.9), om, name="junction")
    box((9.28, 10.8, 0.6), (9.3, 11.0, 0.75), flat("#ff2a2a") if br else flat("#4dff9e"), name="junction_light")
    rod((9.7, 11.4, 0.06), (14, 44, 0.06), 0.05, T("#4a5257"))
    if br:
        xc, yc = 2.05, 11.0
        disc(xc, yc - 0.6, 0.012, 1.0, 0.8, T("#77787c"), name="scorch")
        for i in range(9):
            a = rng.uniform(0, 6.28); d = rng.uniform(0.5, 1.6)
            o = box((-0.09, -0.06, 0), (0.09, 0.06, 0.02), T("#24427c"), name="shard")
            o.location = (xc + d * math.cos(a), yc - 0.5 + d * math.sin(a) * 0.6, 0.012); o.rotation_euler = (0, 0, a)
        ST["smoke"] = [(Vector((xc + 0.15 * math.sin(k * 0.9) + 0.06 * k, yc - 0.05, 1.05 + 0.32 * k)), 0.2 + 0.07 * k) for k in range(10)]
        ST["sparks"] = [Vector((xc - 0.35, yc - 0.32, 0.7)), Vector((xc + 0.4, yc - 0.15, 1.05))]


BUILD = {"module": build_module, "control": build_control, "surface": build_surface}

SEATS_M = [(-0.7, 1.05, 0.51), (0.75, 1.0, 0.51)]
SEATS_C = [(-0.8, 1.7, 0.54), (0.85, 1.65, 0.54)]
PLATES = {
    "module_wide": dict(scene="module", loc=(2.35, -2.65, 1.65), tgt=(-0.4, 2.6, 0.9), lens=20, want=400, seats=SEATS_M,
                        note="habitat/workshop module: panel walls, 3 round windows, wall screen, workbench, 2 stools (seats), airlock door right"),
    "module_eye": dict(scene="module", loc=(-0.9, -1.9, 1.3), tgt=(0.3, 2.6, 0.85), lens=30, want=600, seats=SEATS_M,
                       note="eye level toward workbench and big screen"),
    "module_low": dict(scene="module", loc=(1.1, -0.7, 0.42), tgt=(0.1, 2.6, 1.05), lens=20, want=600, seats=SEATS_M,
                       note="low angle looking up, bench and screen behind"),
    "workbench": dict(scene="module", loc=(0.15, 0.95, 1.6), tgt=(0.0, 2.05, 0.9), lens=30, fixed=(0.0, 2.0),
                      note="workbench top close-up: tools, toolbox, lamp, mug; clear center (x -0.6..0.4) for Pip lying; no full actor"),
    "airlock": dict(scene="module", loc=(-1.3, -0.9, 1.5), tgt=(3.0, 0.65, 1.05), lens=24, want=420,
                    note="airlock door with warning stripes, wheel, status light; actor walks toward the door (right)"),
    "control_wide": dict(scene="control", loc=(2.35, -2.6, 1.7), tgt=(-0.4, 2.8, 0.95), lens=20, want=400, seats=SEATS_C,
                         note="control room: big window on horizon + Earth, console with screens, 2 chairs (seats, backs to camera)"),
    "window_earth": dict(scene="control", loc=(-0.55, -0.95, 1.15), tgt=(0.25, 3.0, 1.2), lens=22, want=420, seats=SEATS_C,
                         note="inside control room toward the big window: Earth rising over the hills (ending)"),
    "surface_wide": dict(scene="surface", loc=(-4.0, -8.0, 1.7), tgt=(6.0, 30.0, 1.5), lens=20, want=400,
                         note="moon surface: grey dunes, black starry sky, Earth upper left, solar array mid, station far right"),
    "surface_low": dict(scene="surface", loc=(2.0, -2.0, 0.35), tgt=(-1.0, 30.0, 4.3), lens=20, want=420,
                        note="low toward the horizon and Earth; array and station in the distance"),
    "array": dict(scene="surface", loc=(-2.5, 6.0, 1.55), tgt=(2.5, 12.5, 1.0), lens=24, want=420,
                  note="solar panel array close (2 rows), junction box right; actor stands in front of the panels"),
}
STATE = {"module_wide_alarm": ("module_wide", "alarm"), "control_wide_alarm": ("control_wide", "alarm"), "array_broken": ("array", "broken")}
STATE_NOTE = {"alarm": "alarm version: red light, screens off, beacons; seats copied from base (same camera)",
              "broken": "broken version: cracked panel, shards, smoke, sparks"}
ORDER = list(PLATES) + list(STATE)


def cfg_of(n):
    base, state = STATE.get(n, (n, None)); return dict(PLATES[base], cam=base, state=state)


def walkable(scene, x, y):
    if scene == "module":
        return -2.6 < x < 2.6 and -2.6 < y < 2.6 and not (abs(x) < 1.45 and y > 1.4) and not (x > 2.4 and y < -1.2) and not (x < -2.5 and y > 0.9)
    if scene == "control":
        return -2.6 < x < 2.6 and -2.6 < y < 2.05 and not (x > 2.4 and y < -0.9)
    return -14 < x < 14 and -12 < y < 9.7


def make_world():
    w = bpy.data.worlds.new("w_space")
    try:
        w.use_nodes = True
    except Exception:
        pass
    nt = w.node_tree; nt.nodes.clear(); bg = nt.nodes.new("ShaderNodeBackground"); out = nt.nodes.new("ShaderNodeOutputWorld")
    bg.inputs["Color"].default_value = (0, 0, 0, 1); nt.links.new(bg.outputs[0], out.inputs["Surface"]); return w


def ensure(scene, state):
    if ST["key"] == (scene, state):
        ST["build_s"] = 0.0; return
    t0 = time.time(); clear()
    room = "alarm" if state == "alarm" else ("surface" if scene == "surface" else "station")
    ST.update(key=(scene, state), room=room, scene=scene, state=state, glows=[], smoke=[], sparks=[])
    BUILD[scene](state)
    sc.world = make_world()
    ST["cams"] = {n: make_cam(n, c["loc"], c["tgt"], c["lens"]) for n, c in PLATES.items() if c["scene"] == scene}
    bpy.context.view_layer.update()
    nof = set(o.name for o in NOFS.objects)
    buried = [o.name for o in bpy.data.objects if o.type == "MESH" and o.name not in nof and not o.name.startswith(("rock", "dome", "pebble"))
              and min((o.matrix_world @ Vector(c)).z for c in o.bound_box) < -0.002]
    ST["build_s"] = time.time() - t0
    print(f"[station3d] built {scene}/{state}: {len(bpy.data.objects)} objects in {ST['build_s']:.1f}s; buried={buried[:8]}", flush=True)


def layout_of(n):
    c = cfg_of(n); cam = ST["cams"][c["cam"]]
    try:
        lay = plate_layout(cam, dict(c, room=c["scene"]))
    except Exception as e:
        print("[layout] failed", n, repr(e), flush=True)
        lay = {"size": [W0, H0], "floor_y": H0, "char_h": 0, "x_range": [0, W0], "note": f"layout search failed; {c['note']}"}
    r = sc.render; r.resolution_x, r.resolution_y, r.resolution_percentage = W0, H0, 100; bpy.context.view_layer.update()
    seats = []
    for p in c.get("seats", []):
        x, y, z = proj(cam, p)
        if z > 0 and 0 <= x <= W0 and 0 <= y <= H0:
            seats.append({"x": int(round(x)), "y": int(round(y))})
    lay["seats"] = seats
    if seats:
        lay["seat_x"], lay["seat_y"] = seats[0]["x"], seats[0]["y"]
        lay["note"] += "; seats = seat-top centers (hip point), chairs face away from camera"
    if c["state"]:
        lay["note"] = f"same camera as {c['cam']} ({STATE_NOTE[c['state']]}); " + lay["note"]
    return lay


# ---------------------------------------------------------------- post (2D)
def earth_layer(Wp, Hp, cx, cy, R):
    B = int(2 * R + 8); c = B / 2; rng = random.Random(3)
    col = Image.new("RGB", (B, B), hexi("#3d7fd0")); d = ImageDraw.Draw(col)
    for k in range(9):
        bx, by, br = c + rng.uniform(-0.8, 0.8) * R, c + rng.uniform(-0.7, 0.8) * R, rng.uniform(0.14, 0.34) * R
        pts = [(bx + br * rng.uniform(0.6, 1.3) * math.cos(a), by + br * rng.uniform(0.6, 1.3) * math.sin(a)) for a in [i * 0.7 for i in range(9)]]
        d.polygon(pts, fill=hexi(("#5fae6b", "#4f9a5d", "#cdb37a")[k % 3]))
    for k in range(12):
        bx, by, br = c + rng.uniform(-0.9, 0.9) * R, c + rng.uniform(-0.9, 0.9) * R, rng.uniform(0.2, 0.5) * R
        a0 = rng.uniform(0, 360); d.arc([bx - br, by - br * 0.5, bx + br, by + br * 0.5], a0, a0 + rng.uniform(60, 160), fill=(244, 248, 255), width=max(1, int(R * 0.06)))
    d.ellipse([c - 0.5 * R, c - 1.05 * R, c + 0.5 * R, c - 0.78 * R], fill=(240, 246, 255))
    dm = Image.new("L", (B, B), 0); ImageDraw.Draw(dm).ellipse([c - R, c - R, c + R, c + R], fill=255)
    lit = Image.new("L", (B, B), 0); ox, oy, rr = -0.45 * R, -0.25 * R, 1.2 * R
    ImageDraw.Draw(lit).ellipse([c + ox - rr, c + oy - rr, c + ox + rr, c + oy + rr], fill=255)
    lit = lit.filter(ImageFilter.GaussianBlur(max(1.0, R * 0.025)))
    e = Image.composite(col, col.point(lambda v: int(v * 0.7)), lit)  # الظل = اللون نفسه × 0.7
    full = Image.new("RGB", (Wp, Hp)); fm = Image.new("L", (Wp, Hp)); pos = (int(cx - c), int(cy - c))
    full.paste(e, pos); fm.paste(dm, pos)
    glow = Image.new("RGB", (Wp, Hp)); ImageDraw.Draw(glow).ellipse([cx - 1.1 * R, cy - 1.1 * R, cx + 1.1 * R, cy + 1.1 * R], fill=(55, 105, 185))
    return full, fm, glow.filter(ImageFilter.GaussianBlur(max(2, R * 0.14)))


def post(path, cam, c):
    im = Image.open(path).convert("RGB"); Wp, Hp = im.size; s = Wp / W0; fpx = cam.data.lens / 36.0 * Wp

    def P2(p):
        v = world_to_camera_view(sc, cam, Vector(p)); return v.x * Wp, (1 - v.y) * Hp, v.z
    sky = im.convert("L").point(lambda v: 255 if v <= 6 else 0)
    black = Image.new("RGB", (Wp, Hp))
    if sky.getbbox():
        rng = random.Random(sum(map(ord, c["cam"]))); st = Image.new("L", (Wp, Hp)); d = ImageDraw.Draw(st)
        for i in range(1500):
            x, y = rng.uniform(0, Wp), rng.uniform(0, Hp); r = rng.choice((0.6, 0.8, 1.0, 1.3)) * 1.5 * s
            d.ellipse([x - r, y - r, x + r, y + r], fill=rng.randint(100, 255))
            if i % 40 == 0:
                L = 7 * s; d.line([(x - L, y), (x + L, y)], fill=200, width=1); d.line([(x, y - L), (x, y + L)], fill=200, width=1)
        st = ImageChops.multiply(st, sky)
        im = Image.composite(Image.new("RGB", (Wp, Hp), (238, 244, 255)), im, st)
        if c["scene"] in EARTH:
            E, deg = EARTH[c["scene"]]; ex, ey, ez = P2(cam.matrix_world.translation + E * 3000.0)
            if ez > 0:
                R = fpx * math.tan(math.radians(deg)); full, fm, glow = earth_layer(Wp, Hp, ex, ey, R)
                im = ImageChops.screen(im, Image.composite(glow, black, sky))
                im = Image.composite(full, im, ImageChops.multiply(fm, sky))
    if ST["glows"]:
        lay = Image.new("RGB", (Wp // 4, Hp // 4)); d = ImageDraw.Draw(lay)
        for p, rad, colr in ST["glows"]:
            x, y, z = P2(p)
            if z > 0.1:
                rp = fpx * rad / z / 4; d.ellipse([x / 4 - rp, y / 4 - rp, x / 4 + rp, y / 4 + rp], fill=colr)
        im = ImageChops.screen(im, lay.filter(ImageFilter.GaussianBlur(10)).resize((Wp, Hp), Image.BILINEAR))
        g = Image.linear_gradient("L").resize((Wp, Hp)).point(lambda v: int(max(0, 150 - v) * 0.45))
        im = ImageChops.screen(im, Image.merge("RGB", (g, g.point(lambda v: v // 8), g.point(lambda v: v // 8))))
    if ST["smoke"]:  # دخان cel: القناع أبيض حيث الدخان، composite(لون_الدخان, الصورة, القناع)
        right = cam.matrix_world.to_3x3() @ Vector((1, 0, 0)); mk = Image.new("L", (Wp, Hp)); d = ImageDraw.Draw(mk)
        for p, r in ST["smoke"]:
            x, y, z = P2(p)
            if z > 0.05:
                rp = abs(P2(p + right * r)[0] - x); d.ellipse([x - rp, y - rp * 0.85, x + rp, y + rp * 0.85], fill=255)
        mk = mk.filter(ImageFilter.GaussianBlur(10 * s)).point(lambda v: 0 if v < 60 else (150 if v < 170 else 205)).filter(ImageFilter.GaussianBlur(1.5 * s))
        im = Image.composite(Image.new("RGB", (Wp, Hp), (92, 92, 98)), im, mk)
    if ST["sparks"]:
        mk = Image.new("L", (Wp, Hp)); d = ImageDraw.Draw(mk); rng = random.Random(9)
        for p in ST["sparks"]:
            x, y, z = P2(p)
            if z <= 0.05:
                continue
            for _ in range(12):
                a = rng.uniform(0, 6.28); l0, l1 = rng.uniform(4, 10) * s, rng.uniform(25, 70) * s
                d.line([(x + l0 * math.cos(a), y + l0 * math.sin(a)), (x + l1 * math.cos(a), y + l1 * math.sin(a))], fill=255, width=max(1, int(3 * s)))
            for _ in range(10):
                a = rng.uniform(0, 6.28); l = rng.uniform(30, 90) * s; rr = 2.5 * s
                d.ellipse([x + l * math.cos(a) - rr, y + l * math.sin(a) - rr, x + l * math.cos(a) + rr, y + l * math.sin(a) + rr], fill=230)
            d.ellipse([x - 7 * s, y - 7 * s, x + 7 * s, y + 7 * s], fill=255)
        im = Image.composite(Image.new("RGB", (Wp, Hp), (255, 228, 140)), im, mk.filter(ImageFilter.GaussianBlur(0.8 * s)))
    thr = 236; lum = im.convert("L").point(lambda v: 0 if v < thr else min(255, (v - thr) * 10))
    br = ImageChops.multiply(im, Image.merge("RGB", (lum, lum, lum)))
    bl = br.resize((Wp // 4, Hp // 4), Image.BILINEAR).filter(ImageFilter.GaussianBlur(6)).resize((Wp, Hp), Image.BILINEAR)
    im = ImageChops.screen(im, bl.point(lambda v: int(v * 0.55)))
    vg = Image.radial_gradient("L").resize((Wp, Hp), Image.BILINEAR).point(lambda v: 255 - int(max(0, v - 120) * 0.28))
    im = ImageChops.multiply(im, Image.merge("RGB", (vg, vg, vg)))
    im.save(path)


def render_plate(n):
    c = cfg_of(n); ensure(c["scene"], c["state"]); cam = ST["cams"][c["cam"]]
    r = sc.render; r.resolution_x, r.resolution_y, r.resolution_percentage = W0, H0, (25 if A.test else 100)
    sc.camera = cam; sc.cycles.samples = 4 if A.test else A.samples
    ST["ls"].thickness = A.line * (0.4 if A.test else 1.0); ST["ls"].color = lin(hexc(ROOMS[ST["room"]]["line"]))
    r.filepath = str(OUT / f"{n}.png"); bpy.ops.render.render(write_still=True)
    try:
        post(OUT / f"{n}.png", cam, c)
    except Exception as e:
        print("[post] failed", n, repr(e), flush=True)


# ---------------------------------------------------------------- الخامات (PIL)
def dkc(c, k):
    return tuple(max(0, min(255, int(v * k))) for v in c)


def paint_panel(path, base, vents=True, S=512):
    b = hexi(base); im = Image.new("RGB", (S, S), b); d = ImageDraw.Draw(im); h = S // 2
    for i in range(2):
        for j in range(2):
            x0, y0 = i * h, j * h
            d.rectangle([x0 + 2, y0 + 2, x0 + h - 3, y0 + h - 3], outline=dkc(b, 0.72), width=4)
            d.line([(x0 + 9, y0 + 9), (x0 + h - 10, y0 + 9)], fill=dkc(b, 1.07), width=2)
            for rx, ry in ((x0 + 16, y0 + 16), (x0 + h - 17, y0 + 16), (x0 + 16, y0 + h - 17), (x0 + h - 17, y0 + h - 17)):
                d.ellipse([rx - 4, ry - 4, rx + 4, ry + 4], fill=dkc(b, 0.78))
    if vents:
        for k in range(6):
            d.rectangle([h + 50, 70 + k * 22, S - 50, 78 + k * 22], fill=dkc(b, 0.75))
    im.save(path)


def paint_floor(path, S=512):
    b = hexi("#5f6c71"); im = Image.new("RGB", (S, S), b); d = ImageDraw.Draw(im); h = S // 2
    for i in range(0, S, 32):
        for j in range(0, S, 32):
            o = 8 if (i // 32 + j // 32) % 2 else 0
            d.line([(i + 6 + o, j + 12), (i + 14 + o, j + 6)], fill=dkc(b, 1.15), width=3)
    for k in (0, h):
        d.line([(k, 0), (k, S)], fill=dkc(b, 0.7), width=6); d.line([(0, k), (S, k)], fill=dkc(b, 0.7), width=6)
    im.save(path)


def paint_warn(path, S=256):
    im = Image.new("RGB", (S, S), hexi("#2d3236")); d = ImageDraw.Draw(im)
    for k in range(-S, 2 * S, 64):
        d.polygon([(k, 0), (k + 32, 0), (k + 32 - S, S), (k - S, S)], fill=hexi("#eab83a"))
    im.save(path)


def paint_ui(path, seed, W=768, H=432):
    rng = random.Random(seed); im = Image.new("RGB", (W, H), hexi("#0b2b33")); d = ImageDraw.Draw(im)
    cy_, gr, am, dim = hexi("#5ef0ff"), hexi("#7dffb0"), hexi("#ffc857"), hexi("#1f5560")
    for x in range(0, W, 32):
        d.line([(x, 0), (x, H)], fill=hexi("#0f3640"))
    for y in range(0, H, 32):
        d.line([(0, y), (W, y)], fill=hexi("#0f3640"))
    d.rectangle([8, 8, W - 9, H - 9], outline=cy_, width=3)
    for i in range(9):
        hh = rng.randint(40, 170); d.rectangle([34 + i * 30, 230 - hh, 54 + i * 30, 230], fill=am if i % 4 == 1 else cy_)
    pts = [(34 + i * 26, 330 + int(36 * math.sin(i * 0.7 + seed)) + rng.randint(-10, 10)) for i in range(12)]
    d.line(pts, fill=gr, width=4)
    cx, cy = W - 175, 150
    d.ellipse([cx - 100, cy - 100, cx + 100, cy + 100], outline=dim, width=16)
    a0 = rng.randint(100, 200); d.arc([cx - 100, cy - 100, cx + 100, cy + 100], a0, a0 + rng.randint(120, 250), fill=cy_, width=16)
    d.ellipse([cx - 28, cy - 28, cx + 28, cy + 28], fill=am)
    for i in range(5):
        d.rectangle([W - 310, 290 + i * 24, W - 310 + rng.randint(60, 250), 302 + i * 24], fill=dim if i % 2 else cy_)
    im.save(path)


def paint_solar(path, broken, W=480, H=300):
    im = Image.new("RGB", (W, H), hexi("#a9bbdc")); d = ImageDraw.Draw(im); nx, ny = 8, 5; cw, ch = W / nx, H / ny
    for i in range(nx):
        for j in range(ny):
            d.rectangle([i * cw + 3, j * ch + 3, (i + 1) * cw - 3, (j + 1) * ch - 3], fill=hexi("#25468a"))
            d.line([(i * cw + 8, (j + 1) * ch - 10), (i * cw + 22, j * ch + 8)], fill=hexi("#3d67b6"), width=4)
    if broken:
        rng = random.Random(2); cx, cy = 0.55 * W, 0.45 * H
        for _ in range(16):
            x, y, a = cx, cy, rng.uniform(0, 6.28); pts = [(x, y)]
            for _ in range(rng.randint(4, 9)):
                a += rng.uniform(-0.5, 0.5); l = rng.uniform(10, 30); x += l * math.cos(a); y += l * math.sin(a); pts.append((x, y))
            d.line(pts, fill=hexi("#dce8ff"), width=2)
        d.polygon([(cx + rng.uniform(24, 46) * math.cos(a), cy + rng.uniform(20, 40) * math.sin(a)) for a in [k * 0.63 for k in range(10)]], fill=hexi("#0e1527"))
    im.save(path)


def make_textures():
    paint_panel(TEX / "panel.png", "#bccac9"); paint_panel(TEX / "ceil.png", "#aab8b9", vents=False)
    paint_floor(TEX / "floor.png"); paint_warn(TEX / "warn.png")
    for i, nme in enumerate(("ui_main", "ui_console", "ui_side")):
        paint_ui(TEX / f"{nme}.png", i + 1)
    paint_solar(TEX / "solar.png", False); paint_solar(TEX / "solar_broken.png", True)


# ---------------------------------------------------------------- العامل
if A.worker:
    setup_render(A.threads)
    tasks = json.loads(Path(A.tasks_file).read_text()); times = {}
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
for scene in ("module", "control", "surface"):
    rn = [n for n in names if cfg_of(n)["scene"] == scene]
    if rn:
        ensure(scene, None)
        for n in rn:
            layout[n] = layout_of(n)
_lp = OUT / "layout.json"
merged = json.loads(_lp.read_text()) if _lp.exists() else {}
merged.update(layout); _lp.write_text(json.dumps(merged, ensure_ascii=False, indent=1))
for n, v in layout.items():
    print(f"[layout] {n}: floor_y={v['floor_y']} char_h={v['char_h']} x_range={v['x_range']} seats={v['seats']}", flush=True)

tasks = sorted(names, key=lambda n: (cfg_of(n)["scene"], cfg_of(n)["state"] or ""))
tf = OUT / "_tasks.json"; tf.write_text(json.dumps(tasks))
for p in OUT.glob("_tasks.json.*"):
    p.unlink()
nj = max(1, min(A.jobs, len(tasks))); thr = A.threads or max(1, (os.cpu_count() or 4) // nj)
cmd = [sys.executable, str(Path(__file__).resolve()), "--out", str(OUT), "--samples", str(A.samples), "--line", str(A.line),
       "--worker", "--tasks-file", str(tf), "--threads", str(thr)] + (["--test"] if A.test else [])
tW = time.time()
rc = [p.wait() for p in [subprocess.Popen(cmd + ["--index", str(i)]) for i in range(nj)]]
wall_s = time.time() - tW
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
               "last_run": {"plates": len(tasks), "workers": nj, "threads_per_worker": thr, "wall_s": round(wall_s, 1), "total_s": round(time.time() - T0, 1),
                            "test": A.test},
               "samples": A.samples, "line_px_1080": A.line, "borrowed": BORROWED, "rock_from_nature3d": _ROCK["ok"],
               "engine": "Cycles CPU, emission toon (2 steps + highlight, shadow = surface x0.7), 0 bounces, OIDN, Freestyle; stars/Earth/smoke/sparks 2D post",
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
                for s_ in ly.get("seats", []):
                    sx, sy = s_["x"] * k, s_["y"] * k; d2.ellipse([sx - 5, sy - 5, sx + 5, sy + 5], outline=(255, 230, 0), width=2)
                label += f"  fy={ly['floor_y']} ch={ly['char_h']} seats={len(ly.get('seats', []))}"
            sheet.paste(im, (x, y + lab))
        d.text((x + 6, y + 5), label, fill="white", font=lf)
    sheet.save(A.sheet)
shutil.rmtree(TEX, ignore_errors=True)
print("[station3d] done wall_s", round(wall_s, 1), flush=True)
