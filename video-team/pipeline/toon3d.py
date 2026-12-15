#!/usr/bin/env python3
"""toon3d.py - مشهد أنمي 3D toon مبسّط بـ bpy (أشكال أولية + cel shading + خطوط) إلى MP4.

python3 video-team/pipeline/toon3d.py --out media/test3d.mp4 --seconds 3 --size 1280x720 --engine auto
--engine: auto | eevee | workbench | cycles
  auto = يجرّب إطارًا واحدًا (probe) لكل محرك بالترتيب ويختار أول محرك ينجح وتقديره ضمن --budget-min.
cel: eevee = Diffuse -> Shader to RGB -> ColorRamp ثابت بخطوتين؛ cycles = dot(N, L) -> نفس الـ ColorRamp
     (Shader to RGB غير مدعوم في Cycles)؛ workbench = FLAT + outline.
خطوط: Freestyle (silhouette/border/crease) سوداء، والأرضية مستثناة؛ إن تعذّر Freestyle = inverted hull.
السماء تُركّب في ffmpeg (film_transparent) فلا تؤثر الإضاءة المحيطة على عتبة الظل.
يكتب بجانب الفيديو <stem>.timing.json بزمن كل إطار.
"""
import argparse, json, math, os, shutil, statistics, subprocess, sys, tempfile, time

ap = argparse.ArgumentParser()
ap.add_argument("--out", default="test3d.mp4")
ap.add_argument("--seconds", type=float, default=3.0)
ap.add_argument("--size", default="1280x720")
ap.add_argument("--fps", type=int, default=24)
ap.add_argument("--engine", default="auto", choices=["auto", "eevee", "workbench", "cycles"])
ap.add_argument("--samples", type=int, default=12)
ap.add_argument("--orbit", type=float, default=90.0, help="درجات دوران الكاميرا")
ap.add_argument("--sky", default="BFE3FF")
ap.add_argument("--outline", default="auto", choices=["auto", "freestyle", "hull"])
ap.add_argument("--budget-min", type=float, default=7.0)
ap.add_argument("--probe-timeout", type=int, default=100)
ap.add_argument("--probe", action="store_true", help=argparse.SUPPRESS)
ap.add_argument("--keep-frames", action="store_true")
A = ap.parse_args()
W, H = (int(v) for v in A.size.lower().split("x"))
NF = max(2, round(A.seconds * A.fps))


def probe_all():
    res = {}
    for eng in ["eevee", "workbench", "cycles"]:
        cmd = [sys.executable, os.path.abspath(__file__), "--probe", "--engine", eng, "--size", A.size,
               "--seconds", str(A.seconds), "--fps", str(A.fps), "--samples", str(A.samples), "--outline", A.outline]
        try:
            p = subprocess.run(cmd, capture_output=True, text=True, timeout=A.probe_timeout)
            line = [l for l in p.stdout.splitlines() if l.startswith("PROBE ")]
            if p.returncode == 0 and line:
                t, mean = (float(x) for x in line[-1].split()[1:3])
                res[eng] = (t, mean)
                print(f"[probe] {eng}: {t:.2f}s/frame mean={mean:.1f}", flush=True)
                if mean > 3 and t * NF <= A.budget_min * 60:
                    return eng, res
            else:
                print(f"[probe] {eng}: FAIL rc={p.returncode} {(p.stderr or p.stdout)[-300:]!r}", flush=True)
        except subprocess.TimeoutExpired:
            print(f"[probe] {eng}: TIMEOUT {A.probe_timeout}s", flush=True)
    ok = {k: v for k, v in res.items() if v[1] > 3}
    if not ok:
        sys.exit("no engine works")
    return min(ok, key=lambda k: ok[k][0]), res


if A.engine == "auto" and not A.probe:
    ENGINE, PROBES = probe_all()
    print(f"[auto] engine = {ENGINE}", flush=True)
else:
    ENGINE, PROBES = A.engine, {}

import bpy  # noqa: E402
from mathutils import Vector, Euler, Matrix  # noqa: E402

bpy.ops.wm.read_factory_settings(use_empty=True)
sc = bpy.context.scene
vl = bpy.context.view_layer
R = math.radians


def lin(h):
    h = h.lstrip("#")
    c = [int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    return tuple(x / 12.92 if x <= 0.04045 else ((x + 0.055) / 1.055) ** 2.4 for x in c)


# ---------- light ----------
SUN_ROT = Euler((R(52), 0, R(-38)))
L = -(SUN_ROT.to_matrix() @ Vector((0, 0, -1)))
sun_d = bpy.data.lights.new("Sun", "SUN")
sun_d.energy = 2.0
sun_d.angle = R(1.5)
sun = bpy.data.objects.new("Sun", sun_d)
sun.rotation_euler = SUN_ROT
sc.collection.objects.link(sun)

world = bpy.data.worlds.new("W")
sc.world = world
try:
    world.use_nodes = True
except Exception:
    pass
bg = world.node_tree.nodes.get("Background") or world.node_tree.nodes.new("ShaderNodeBackground")
bg.inputs[0].default_value = (0.75, 0.82, 1.0, 1)
bg.inputs[1].default_value = 0.12
if not bg.outputs[0].links:
    wo = world.node_tree.nodes.get("World Output") or world.node_tree.nodes.new("ShaderNodeOutputWorld")
    world.node_tree.links.new(bg.outputs[0], wo.inputs["Surface"])

THR = 0.35  # عتبة Shader to RGB (eevee)
MATS = {}


def toon(name, hexcol):
    if name in MATS:
        return MATS[name]
    base = lin(hexcol)
    shade = (base[0] * 0.55, base[1] * 0.58, base[2] * 0.75)
    m = bpy.data.materials.new(name)
    try:
        m.use_nodes = True
    except Exception:
        pass
    m.diffuse_color = (*base, 1)
    nt = m.node_tree
    N, Lk = nt.nodes, nt.links.new
    N.clear()
    out = N.new("ShaderNodeOutputMaterial")
    em = N.new("ShaderNodeEmission")
    ramp = N.new("ShaderNodeValToRGB")
    cr = ramp.color_ramp
    cr.interpolation = "CONSTANT"
    e0, e1 = cr.elements[0], cr.elements[1]
    e0.position, e0.color = 0.0, (*shade, 1)
    if ENGINE == "eevee":
        d = N.new("ShaderNodeBsdfDiffuse")
        d.inputs["Color"].default_value = (1, 1, 1, 1)
        s2r = N.new("ShaderNodeShaderToRGB")
        Lk(d.outputs[0], s2r.inputs[0])
        Lk(s2r.outputs["Color"], ramp.inputs["Fac"])
        e1.position = THR
    else:
        g = N.new("ShaderNodeNewGeometry")
        dp = N.new("ShaderNodeVectorMath")
        dp.operation = "DOT_PRODUCT"
        Lk(g.outputs["Normal"], dp.inputs[0])
        dp.inputs[1].default_value = L
        Lk(dp.outputs["Value"], ramp.inputs["Fac"])
        e1.position = 0.12
    e1.color = (*base, 1)
    Lk(ramp.outputs["Color"], em.inputs["Color"])
    Lk(em.outputs[0], out.inputs["Surface"])
    MATS[name] = m
    return m


CHAR = []


def finish(o, mat, smooth=True, char=True):
    o.data.materials.append(mat)
    if smooth:
        for p in o.data.polygons:
            p.use_smooth = True
    if char:
        CHAR.append(o)
    return o


def sphere(loc, r, mat, scale=(1, 1, 1), seg=48):
    bpy.ops.mesh.primitive_uv_sphere_add(segments=seg, ring_count=seg // 2, radius=r, location=loc)
    o = bpy.context.active_object
    o.scale = scale
    return finish(o, mat)


def cone(p0, p1, r0, r1, mat, verts=32, smooth=True):
    p0, p1 = Vector(p0), Vector(p1)
    d = p1 - p0
    rot = Vector((0, 0, 1)).rotation_difference(d.normalized()).to_euler()
    bpy.ops.mesh.primitive_cone_add(vertices=verts, radius1=r0, radius2=r1, depth=d.length,
                                    location=(p0 + p1) / 2, rotation=rot)
    return finish(bpy.context.active_object, mat, smooth)


def disc(loc, r, yaw, mat, sy=1.0):
    bpy.ops.mesh.primitive_cylinder_add(vertices=48, radius=r, depth=0.006, location=loc,
                                        rotation=(R(90), 0, R(yaw)))
    o = bpy.context.active_object
    o.scale = (1, sy, 1)
    return finish(o, mat, smooth=False)


SKIN, HAIR, SHIRT = toon("skin", "FFD9C2"), toon("hair", "3A5BD9"), toon("shirt", "E84A5F")
PANTS, SHOE, IRIS = toon("pants", "2B2D42"), toon("shoe", "5C3D2E"), toon("iris", "1E2A78")
IRIS2, WHITE, MOUTH = toon("iris2", "4F7BE8"), toon("white", "FFFFFF"), toon("mouth", "9B2C3A")

# ---------- character (Z up, faces -Y) ----------
sphere((0, 0, 1.55), 0.32, SKIN)                                   # رأس كبير
cone((0, 0, 1.16), (0, 0, 1.30), 0.06, 0.055, SKIN)                 # رقبة
cone((0, 0, 0.76), (0, 0, 1.22), 0.17, 0.19, SHIRT)                 # جذع
cone((0, 0, 0.60), (0, 0, 0.80), 0.22, 0.165, PANTS)                # حوض/شورت
for s in (1, -1):
    cone((0.09 * s, 0, 0.66), (0.10 * s, 0, 0.08), 0.075, 0.05, PANTS)   # ساق مستدقة
    sphere((0.10 * s, -0.03, 0.05), 1.0, SHOE, scale=(0.07, 0.12, 0.05))
# شعر: قبعة + غرة + خصلات جانبية + أشواك خلفية + ahoge
sphere((0, 0.05, 1.60), 0.335, HAIR, scale=(1, 1, 0.97))
for x in (-0.18, -0.06, 0.06, 0.18):
    cone((x * 0.8, -0.18, 1.85), (x * 1.1, -0.315, 1.66), 0.085, 0.0, HAIR, smooth=False)
for s in (1, -1):
    cone((0.27 * s, -0.04, 1.65), (0.33 * s, -0.13, 1.24), 0.075, 0.01, HAIR, smooth=False)
for a in (-70, -35, 0, 35, 70):
    sa, ca = math.sin(R(a)), math.cos(R(a))
    cone((0.22 * sa, 0.05 + 0.22 * ca, 1.66), (0.45 * sa, 0.05 + 0.47 * ca, 1.25), 0.12, 0.0, HAIR, smooth=False)
cone((0, -0.02, 1.90), (0.06, -0.12, 2.08), 0.03, 0.0, HAIR, smooth=False)
# عينان مسطحتان كبيرتان + فم
for s in (1, -1):
    disc((0.11 * s, -0.302, 1.52), 0.07, 20 * s, IRIS, sy=1.35)
    disc((0.11 * s, -0.306, 1.50), 0.042, 20 * s, IRIS2, sy=1.3)
    disc((0.11 * s - 0.02, -0.311, 1.56), 0.02, 20 * s, WHITE)
sphere((0, -0.287, 1.40), 1.0, MOUTH, scale=(0.035, 0.01, 0.012), seg=24)
# أذرع: اليسرى ثابتة، اليمنى على محور كتف متحرك
cone((-0.23, 0, 1.16), (-0.30, 0, 0.68), 0.055, 0.04, SKIN)
sphere((-0.31, 0, 0.64), 0.052, SKIN)
SH = Vector((0.23, 0, 1.16))
bpy.ops.object.empty_add(type="PLAIN_AXES", location=SH)
pivot = bpy.context.active_object
for o in (cone(SH, SH + Vector((0, 0, -0.50)), 0.055, 0.04, SKIN), sphere(SH + Vector((0, 0, -0.54)), 0.052, SKIN)):
    o.parent = pivot
    o.matrix_parent_inverse = Matrix.Translation(-SH)

# ---------- ground ----------
gcol = bpy.data.collections.new("Ground")
sc.collection.children.link(gcol)


def to_ground(o):
    for c in list(o.users_collection):
        c.objects.unlink(o)
    gcol.objects.link(o)


bpy.ops.mesh.primitive_plane_add(size=60, location=(0, 0, 0))
to_ground(finish(bpy.context.active_object, toon("ground", "A8D5A2"), smooth=False, char=False))
bpy.ops.mesh.primitive_cylinder_add(vertices=64, radius=0.42, depth=0.002, location=(0, 0, 0.002))
blob = bpy.context.active_object
blob.scale = (1, 0.8, 1)
to_ground(finish(blob, toon("blob", "6E9C6A"), smooth=False, char=False))

# ---------- animation ----------
sc.frame_start, sc.frame_end = 1, NF
sc.render.fps = A.fps


def key(obj, f, rot):
    obj.rotation_euler = rot
    obj.keyframe_insert("rotation_euler", frame=f)


key(pivot, 1, (0, R(-8), 0))
up = max(2, round(NF * 0.25))
key(pivot, up, (0, R(-145), 0))
f, k = up, 0
step = max(2, round(A.fps * 0.22))
while f + step <= NF:
    f += step
    k += 1
    key(pivot, f, (0, R(-125 if k % 2 else -150), R(10 if k % 2 else -10)))

# كاميرا تدور حول الشخصية
bpy.ops.object.empty_add(type="PLAIN_AXES", location=(0, 0, 0))
rig = bpy.context.active_object
bpy.ops.object.empty_add(type="PLAIN_AXES", location=(0, 0, 0.98))
tgt = bpy.context.active_object
cam_d = bpy.data.cameras.new("Cam")
cam_d.lens = 35
cam = bpy.data.objects.new("Cam", cam_d)
sc.collection.objects.link(cam)
cam.location = (0, -4.3, 1.35)
cam.parent = rig
con = cam.constraints.new("TRACK_TO")
con.target, con.track_axis, con.up_axis = tgt, "TRACK_NEGATIVE_Z", "UP_Y"
sc.camera = cam
key(rig, 1, (0, 0, R(-A.orbit / 2)))
key(rig, NF, (0, 0, R(A.orbit / 2)))

# ---------- render settings ----------
r = sc.render
r.resolution_x, r.resolution_y, r.resolution_percentage = W, H, 100
r.film_transparent = True
r.image_settings.file_format = "PNG"
r.image_settings.color_mode = "RGBA"
try:
    sc.view_settings.view_transform = "Standard"
except Exception:
    pass
if ENGINE == "eevee":
    for eid in ("BLENDER_EEVEE", "BLENDER_EEVEE_NEXT"):
        try:
            r.engine = eid
            break
        except TypeError:
            continue
    sc.eevee.taa_render_samples = A.samples
elif ENGINE == "workbench":
    r.engine = "BLENDER_WORKBENCH"
    sh = sc.display.shading
    sh.light, sh.color_type = "FLAT", "MATERIAL"
    sh.show_object_outline = True
    sh.object_outline_color = (0, 0, 0)
else:
    r.engine = "CYCLES"
    sc.cycles.device = "CPU"
    sc.cycles.samples = A.samples
    try:
        sc.cycles.use_adaptive_sampling = False
        sc.cycles.use_denoising = False
    except Exception:
        pass

OUTLINE = None
if A.outline in ("auto", "freestyle"):
    try:
        r.use_freestyle = True
        r.line_thickness_mode = "ABSOLUTE"
        vl.use_freestyle = True
        fs = vl.freestyle_settings
        fs.crease_angle = R(140)
        ls = fs.linesets[0] if len(fs.linesets) else fs.linesets.new("Lines")
        ls.select_silhouette = ls.select_border = ls.select_crease = True
        ls.select_by_collection = True
        ls.collection = gcol
        ls.collection_negation = "EXCLUSIVE"
        if ls.linestyle is None:
            ls.linestyle = bpy.data.linestyles.new("Ink")
        ls.linestyle.color = (0, 0, 0)
        ls.linestyle.thickness = 2.0 * H / 720
        OUTLINE = "freestyle"
    except Exception as e:  # Freestyle غير متاح
        print("[freestyle] unavailable:", e, flush=True)
if OUTLINE is None and ENGINE != "workbench":
    hull = bpy.data.materials.new("hull")
    try:
        hull.use_nodes = True
    except Exception:
        pass
    hull.use_backface_culling = True
    N, Lk = hull.node_tree.nodes, hull.node_tree.links.new
    N.clear()
    g, mx = N.new("ShaderNodeNewGeometry"), N.new("ShaderNodeMixShader")
    blk, tr, out = N.new("ShaderNodeEmission"), N.new("ShaderNodeBsdfTransparent"), N.new("ShaderNodeOutputMaterial")
    blk.inputs["Color"].default_value = (0, 0, 0, 1)
    Lk(g.outputs["Backfacing"], mx.inputs[0])
    Lk(blk.outputs[0], mx.inputs[1])
    Lk(tr.outputs[0], mx.inputs[2])
    Lk(mx.outputs[0], out.inputs["Surface"])
    for o in CHAR:
        o.data.materials.append(hull)
        m = o.modifiers.new("outline", "SOLIDIFY")
        m.thickness, m.offset, m.use_flip_normals = 0.008, 1.0, True
        m.material_offset = len(o.data.materials) - 1
    OUTLINE = "hull"


def render_frame(f, path):
    sc.frame_set(f)
    r.filepath = path
    t = time.perf_counter()
    bpy.ops.render.render(write_still=True)
    return time.perf_counter() - t


def img_mean(path):
    try:
        from PIL import Image, ImageStat
        im = Image.open(path).convert("RGBA")
        bgc = Image.new("RGBA", im.size, (0, 0, 0, 255))
        return ImageStat.Stat(Image.alpha_composite(bgc, im).convert("L")).mean[0]
    except Exception:
        return 50.0 if os.path.getsize(path) > 2000 else 0.0


if A.probe:
    tmp = tempfile.mkdtemp()
    p = os.path.join(tmp, "probe.png")
    t = render_frame(max(1, round(NF * 0.6)), p)
    print(f"PROBE {t:.3f} {img_mean(p):.1f}", flush=True)
    shutil.rmtree(tmp, ignore_errors=True)
    sys.exit(0)

out = os.path.abspath(A.out)
os.makedirs(os.path.dirname(out), exist_ok=True)
fdir = tempfile.mkdtemp(prefix="toon3d_")
times = []
T0 = time.perf_counter()
for f in range(1, NF + 1):
    times.append(render_frame(f, os.path.join(fdir, f"{f:04d}.png")))
    if f == 1 or f % 12 == 0:
        print(f"[render] {f}/{NF} {times[-1]:.2f}s", flush=True)
total = time.perf_counter() - T0
cmd = ["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", f"color=c=0x{A.sky}:s={W}x{H}:r={A.fps}",
       "-framerate", str(A.fps), "-i", os.path.join(fdir, "%04d.png"),
       "-filter_complex", "[0][1]overlay=shortest=1,format=yuv420p", "-r", str(A.fps),
       "-c:v", "libx264", "-preset", "medium", "-crf", "18", "-movflags", "+faststart", out]
subprocess.run(cmd, check=True)
info = {"engine": ENGINE, "outline": OUTLINE, "size": f"{W}x{H}", "fps": A.fps, "frames": NF,
        "first_frame_s": round(times[0], 3), "mean_s": round(statistics.mean(times[1:] or times), 3),
        "median_s": round(statistics.median(times), 3), "max_s": round(max(times), 3),
        "total_render_s": round(total, 1), "probes": PROBES, "per_frame_s": [round(t, 3) for t in times]}
with open(os.path.splitext(out)[0] + ".timing.json", "w") as fh:
    json.dump(info, fh, indent=1)
if A.keep_frames:
    print("[frames]", fdir)
else:
    shutil.rmtree(fdir, ignore_errors=True)
print(json.dumps({k: v for k, v in info.items() if k != "per_frame_s"}), flush=True)
print("[out]", out)
