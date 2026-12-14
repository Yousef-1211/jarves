#!/usr/bin/env python3
"""anim.py - generic cut-out (skeletal) animation renderer for the video team.

Reads a shot JSON (media/shots/shNN.json), each character's rig.json and the
parallax background layers, composes every frame with Pillow using parent->child
3x3 affine matrices, and pipes raw RGB frames to ffmpeg (libx264, yuv420p).
No intermediate PNG files.

  python3 anim.py media/shots/sh03.json -o media/sh03.mp4
  python3 anim.py media/shots/sh03.json --png 4.8 -o still.png
  options: --root (default: shot ../../)  --chars DIR  --bg DIR  --crf 18

Shot format (brief.md) + extensions:
  camera keys : t, x (= cx-960, frame left edge at zoom 1), y (frame-center y, default 540), zoom, ease
  actor       : char, flip, z, hide[], keys[{t, ease, x, y, rot, pose{part:deg}, hide[]}],
                osc[{ch, amp, period, t0, t1, phase}]   additive sine (0.12 s soft edges), ch = x|y|rot|<part>
  prop actor  : {"prop_part":["aoi","sword"]} or {"image":"path.png","pivot":[x,y]},
                origin pivot|center|tip, t0, t1, z, flip, keys[{t,x,y,rot}]
  fx          : fade_in, fade_out, flash, shake, spark, speedlines, slowmo, text
                spark position x,y (world) or "at": [[actor_index, part, frac], ...] (averaged, evaluated at fx t)
  key "ease"  : io (default cubic in-out) | in | out | linear | step  - applies to the segment ENDING at that key
Coordinates are 1080p world units (background 2880x1080); the engine scales to "size".
Angles in degrees, positive = clockwise (script convention; rig art drawn at rest: limbs down, sword forward);
flip mirrors the whole actor. Shot field world_dy shifts the script's y frame onto the art's ground line.
"""
import argparse, json, math, subprocess, sys, time
from pathlib import Path
import numpy as np
from PIL import Image, ImageColor, ImageDraw, ImageEnhance, ImageFont

HERE = Path(__file__).resolve().parent
LAYERS = [("sky", 0.1), ("mountains", 0.4), ("ground", 1.0)]


def ease(p, kind="io"):
    p = 0.0 if p < 0 else 1.0 if p > 1 else p
    if kind == "linear": return p
    if kind == "in": return p * p * p
    if kind == "out": return 1 - (1 - p) ** 3
    if kind == "step": return 1.0 if p >= 1 else 0.0
    return 4 * p * p * p if p < 0.5 else 1 - (-2 * p + 2) ** 3 / 2


class Track:
    def __init__(s): s.k = []
    def add(s, t, v, e): s.k.append((float(t), float(v), e))
    def done(s): s.k.sort(key=lambda a: a[0])
    def __call__(s, t):
        k = s.k
        if t <= k[0][0]: return k[0][1]
        if t >= k[-1][0]: return k[-1][1]
        for i in range(1, len(k)):
            if t < k[i][0]:
                t0, v0, _ = k[i - 1]; t1, v1, e = k[i]
                return v1 if t1 - t0 < 1e-9 else v0 + (v1 - v0) * ease((t - t0) / (t1 - t0), e)
        return k[-1][1]


def tracks(keys, top=("x", "y", "rot", "zoom")):
    tr = {}
    for kk in keys:
        e = kk.get("ease", "io")
        for c in top:
            if c in kk: tr.setdefault(c, Track()).add(kk["t"], kk[c], e)
        for c, v in kk.get("pose", {}).items():
            tr.setdefault(c, Track()).add(kk["t"], v, e)
    for v in tr.values(): v.done()
    return tr


def T(x, y): return np.array([[1, 0, x], [0, 1, y], [0, 0, 1.0]])
def S(a, b=None): return np.array([[a, 0, 0], [0, a if b is None else b, 0], [0, 0, 1.0]])
def R(d):
    r = math.radians(d); c, s = math.cos(r), math.sin(r)
    return np.array([[c, -s, 0], [s, c, 0], [0, 0, 1.0]])
I3, FLIP = np.eye(3), S(-1, 1)


class Sprite:
    """RGBA image kept premultiplied (RGBa) at full size and at the output scale k."""
    def __init__(s, path, k):
        im = Image.open(path).convert("RGBA")
        s.size = im.size
        s.alpha = np.asarray(im)[:, :, 3]
        s.full = im.convert("RGBa")
        s.k = k
        if k < 0.95:
            sm = im.resize((max(1, round(im.width * k)), max(1, round(im.height * k))), Image.LANCZOS)
            s.small, s.ks = sm.convert("RGBa"), sm.width / im.width
        else:
            s.small, s.ks = s.full, 1.0

    def tip(s, pivot):
        ys, xs = np.nonzero(s.alpha > 40)
        if not len(xs): return list(pivot)
        d = (xs - pivot[0]) ** 2 + (ys - pivot[1]) ** 2
        i = int(np.argmax(d)); return [float(xs[i]), float(ys[i])]


def blit(fr, sp, M):
    """Draw sprite sp onto RGBA frame fr; M maps original image px -> screen px."""
    W, H = fr.size
    sc = math.sqrt(abs(np.linalg.det(M[:2, :2])))
    if sp.ks < 1 and sc <= sp.ks * 1.25: im, ks = sp.small, sp.ks
    else: im, ks = sp.full, 1.0
    Mi = M @ S(1 / ks)
    w, h = im.size
    C = Mi @ np.array([[0, w, 0, w], [0, 0, h, h], [1, 1, 1, 1.0]])
    x0, x1 = max(0, int(math.floor(C[0].min()))), min(W, int(math.ceil(C[0].max())))
    y0, y1 = max(0, int(math.floor(C[1].min()))), min(H, int(math.ceil(C[1].max())))
    if x1 <= x0 or y1 <= y0: return
    A = np.linalg.inv(Mi) @ T(x0, y0)
    out = im.transform((x1 - x0, y1 - y0), Image.AFFINE, tuple(A[:2].ravel()), resample=Image.BILINEAR)
    fr.alpha_composite(out.convert("RGBA"), (x0, y0))


class Char:
    def __init__(s, d, k):
        rig = json.loads((d / "rig.json").read_text())
        s.parts = {}
        for n, p in rig["parts"].items():
            p = dict(p); p["sp"] = Sprite(d / p["file"], k)
            p["tip"] = p["sp"].tip(p["pivot"]); s.parts[n] = p
        s.order = sorted(s.parts, key=lambda n: s.parts[n].get("z", 0))
        s.root = next(n for n, p in s.parts.items() if not p.get("parent"))
        # legs hang from the torso: keep leg angles absolute (0 = vertical) whatever the torso lean
        s.counter = {n for n, p in s.parts.items() if p.get("parent") == s.root and n.startswith("leg")}

    def world(s, ang, x, y, rot, flip):
        Ms = {}
        def get(n):
            if n in Ms: return Ms[n]
            p = s.parts[n]; px, py = p["pivot"]
            if not p.get("parent"):
                M = T(x, y) @ (FLIP if flip else I3) @ R(rot + ang(n)) @ T(-px, -py)
            else:
                ax, ay = p["attach"]
                M = get(p["parent"]) @ T(ax, ay) @ R(ang(n) - (ang(s.root) if n in s.counter else 0)) @ T(-px, -py)
            Ms[n] = M; return M
        for n in s.parts: get(n)
        return Ms


class Actor:
    def __init__(s, a, chars, root, k):
        keys = a.get("keys", [])
        s.z, s.flip = a.get("z", 0), a.get("flip", False)
        s.tr, s.osc = tracks(keys), a.get("osc", [])
        s.hide0 = set(a.get("hide", []))
        s.hk = sorted([(kk["t"], set(kk["hide"])) for kk in keys if "hide" in kk], key=lambda q: q[0])
        s.t0, s.t1 = a.get("t0", -1e9), a.get("t1", 1e9)
        s.dy = 0.0
        if "char" in a:
            s.char = chars[a["char"]]
        else:
            s.char = None
            if "prop_part" in a:
                p = chars[a["prop_part"][0]].parts[a["prop_part"][1]]
                s.sp, piv, tip = p["sp"], p["pivot"], p["tip"]
            else:
                s.sp = Sprite(root / a["image"], k); piv = a.get("pivot", [s.sp.size[0] / 2, s.sp.size[1] / 2]); tip = s.sp.tip(piv)
            o = a.get("origin", "pivot")
            s.org = tip if o == "tip" else [(piv[0] + tip[0]) / 2, (piv[1] + tip[1]) / 2] if o == "center" else piv

    def val(s, c, t, dflt=0.0):
        v = s.tr[c](t) if c in s.tr else dflt
        for o in s.osc:
            if o["ch"] == c:
                t0, t1 = o.get("t0", 0), o.get("t1", 1e9)
                if t0 <= t <= t1:
                    env = max(0.0, min(1.0, (t - t0) / 0.12, (t1 - t) / 0.12))
                    v += o["amp"] * env * math.sin(2 * math.pi * ((t - t0) / o["period"] + o.get("phase", 0)))
        return v

    def hidden(s, t):
        h = set(s.hide0)
        for tk, hs in s.hk:
            if t >= tk - 1e-9: h = set(s.hide0) | hs
        return h

    def world(s, t):
        x, y, rot = s.val("x", t), s.val("y", t, 650.0) + s.dy, s.val("rot", t)
        if s.char is None:
            return {"prop": T(x, y) @ (FLIP if s.flip else I3) @ R(rot) @ T(-s.org[0], -s.org[1])}
        return s.char.world(lambda n: s.val(n, t), x, y, rot, s.flip)

    def draw(s, fr, t, scr):
        if not (s.t0 - 1e-9 <= t < s.t1): return
        Ms = s.world(t)
        if s.char is None:
            blit(fr, s.sp, scr @ Ms["prop"]); return
        hid = s.hidden(t)
        for n in s.char.order:
            if n not in hid: blit(fr, s.char.parts[n]["sp"], scr @ Ms[n])

    def point(s, t, part, frac):
        Ms = s.world(t)
        if s.char is None: M, piv, tip = Ms["prop"], s.org, s.org
        else:
            p = s.char.parts[part]; M, piv, tip = Ms[part], p["pivot"], p["tip"]
        q = M @ np.array([piv[0] + frac * (tip[0] - piv[0]), piv[1] + frac * (tip[1] - piv[1]), 1.0])
        return float(q[0]), float(q[1])


def get_font(px):
    try:
        sys.path.insert(0, str(HERE)); import motion
        return motion.font("Bold", px)
    except Exception:
        for p in sorted(Path("/").glob("usr/share/fonts/**/*Tajawal*Bold*.ttf")) + sorted(HERE.parent.glob("**/*Tajawal*Bold*.ttf")):
            return ImageFont.truetype(str(p), px, layout_engine=ImageFont.Layout.RAQM)
        raise


def text_layer(txt, px, color, stroke, sw):
    f = get_font(px)
    kw = dict(font=f, stroke_width=sw, direction="rtl", language="ar")
    d0 = ImageDraw.Draw(Image.new("RGBA", (8, 8)))
    bb = d0.textbbox((0, 0), txt, **kw)
    w, h = bb[2] - bb[0] + 2 * sw + 12, bb[3] - bb[1] + 2 * sw + 12
    im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    ImageDraw.Draw(im).text((-bb[0] + sw + 6, -bb[1] + sw + 6), txt, fill=color, stroke_fill=stroke, **kw)
    return im


class Shot:
    def __init__(s, spec, root, chars_dir, bg_dir):
        s.S = spec
        s.W, s.H = spec.get("size", [1280, 720]); s.fps = spec.get("fps", 30); s.dur = spec["duration"]
        s.k = s.W / 1920
        names = {a["char"] for a in spec["actors"] if "char" in a} | {a["prop_part"][0] for a in spec["actors"] if "prop_part" in a}
        chars = {n: Char(chars_dir / n, s.k) for n in names}
        s.actors = [Actor(a, chars, root, s.k) for a in spec["actors"]]
        s.dy = float(spec.get("world_dy", 0))   # script y (hip 650) -> art y (hip 782): shifts actors, props, fx, camera y
        for a in s.actors: a.dy = s.dy
        s.draw_order = sorted(range(len(s.actors)), key=lambda i: s.actors[i].z)
        s.layers = [(Sprite(bg_dir / f"{n}.png", s.k), f) for n, f in LAYERS if (bg_dir / f"{n}.png").exists()]
        s.cam = tracks(spec.get("camera", [{"t": 0, "x": 0, "zoom": 1.0}]))
        s.fx = spec.get("fx", [])
        for i, f in enumerate(s.fx):
            f["_i"] = i
            if f["type"] == "spark": s.prep_spark(f)
            if f["type"] == "text":
                f["_lay"] = text_layer(f["text"], max(8, round(f.get("size", 100) * s.k)), f.get("color", "#FFFFFF"),
                                       f.get("stroke", "#000000"), max(1, round(f.get("stroke_w", 6) * s.k)))
        yy, xx = np.mgrid[0:s.H, 0:s.W]
        r = np.sqrt(((xx - s.W / 2) / (s.W / 2)) ** 2 + ((yy - s.H / 2) / (s.H / 2)) ** 2) / math.sqrt(2)
        s.vig = np.clip((r - 0.45) / 0.55, 0, 1) ** 1.6

    def prep_spark(s, f):
        rng = np.random.default_rng(f.get("seed", 7 + 13 * f["_i"]))
        n, sz, sp = int(f.get("n", 12)), f.get("size", 1.0), f.get("speed", 1.0)
        P = []
        for _ in range(n):
            a = rng.uniform(-math.pi, 0) if f.get("up") else rng.uniform(0, 2 * math.pi)
            P.append((math.cos(a), math.sin(a), rng.uniform(250, 800) * sz * sp, rng.uniform(0.2, 0.45) / sp, rng.uniform(2, 4.5) * sz))
        f["_P"] = P
        if "at" in f:
            pts = [s.actors[ai].point(f["t"], part, fr) for ai, part, fr in f["at"]]
            f["_pos"] = (sum(p[0] for p in pts) / len(pts), sum(p[1] for p in pts) / len(pts))
        else:
            f["_pos"] = (f["x"], f["y"] + s.dy)

    def camera(s, t):
        x = s.cam["x"](t) if "x" in s.cam else 0.0
        cy = s.cam["y"](t) if "y" in s.cam else 540.0
        z = s.cam["zoom"](t) if "zoom" in s.cam else 1.0
        ox = oy = 0.0
        for f in s.fx:
            if f["type"] == "shake":
                a = t - f["t"]; d = f.get("dur", 0.3)
                if 0 <= a <= d:
                    amp = f.get("amp", 10) * ((1 - a / d) if f.get("decay", True) else 1.0)
                    ph = f["_i"] * 1.7
                    ox += amp * (math.sin(2 * math.pi * 23 * a + ph) + 0.5 * math.sin(2 * math.pi * 37 * a + 1 + ph)) / 1.5
                    oy += amp * (math.cos(2 * math.pi * 19 * a + ph) + 0.5 * math.sin(2 * math.pi * 31 * a + 2 + ph)) / 1.5
        cx, cy = x + 960 + ox / z, cy + s.dy + oy / z
        if s.layers:   # never show past the 2880x1080 background
            cx = min(max(cx, 960 / z), 2880 - 960 / z); cy = min(max(cy, 540 / z), 1080 - 540 / z)
        return cx, cy, z

    def frame(s, t):
        W, H, k = s.W, s.H, s.k
        cx, cy, z = s.camera(t)
        fr = Image.new("RGBA", (W, H), (0, 0, 0, 255))
        for sp, f in s.layers:
            zl = 1 + (z - 1) * f
            blit(fr, sp, T(W / 2, H / 2) @ S(zl * k) @ T(-(960 + (cx - 960) * f), -(540 + (cy - 540) * f)))
        scr = T(W / 2, H / 2) @ S(z * k) @ T(-cx, -cy)
        for i in s.draw_order: s.actors[i].draw(fr, t, scr)
        ov, od = None, None
        def odraw():
            nonlocal ov, od
            if ov is None: ov = Image.new("RGBA", (W, H), (0, 0, 0, 0)); od = ImageDraw.Draw(ov)
            return od
        for f in s.fx:
            ty, a = f["type"], t - f.get("t", 0)
            if ty == "spark" and a >= 0:
                sp = f.get("speed", 1.0); g = f.get("gravity", 1400) * sp * sp
                col = ImageColor.getrgb(f.get("color", "#FFD27A"))
                p0 = f["_pos"]
                def P(x, y):
                    q = scr @ np.array([x, y, 1.0]); return float(q[0]), float(q[1])
                core = 0.12 / sp
                if a < core and f.get("core", True):
                    r = 55 * f.get("size", 1.0) * (1 - a / core) * k * z; cx0, cy0 = P(*p0)
                    odraw().ellipse([cx0 - r, cy0 - r, cx0 + r, cy0 + r], fill=(255, 250, 225, int(220 * (1 - a / core))))
                for ux, uy, v, life, w in f["_P"]:
                    if a > life: continue
                    fade = 1 - a / life
                    px, py = p0[0] + ux * v * a, p0[1] + uy * v * a + 0.5 * g * a * a
                    vx, vy = ux * v, uy * v + g * a
                    odraw().line([P(px - vx * 0.035, py - vy * 0.035), P(px, py)], fill=col + (int(255 * fade),), width=max(1, round(w * k * z)))
            elif ty == "speedlines" and 0 <= a <= f.get("dur", 0.4):
                d = f.get("dur", 0.4); env = min(1.0, a / 0.08, (d - a) / 0.08)
                rng = np.random.default_rng(int(t * s.fps) * 31 + f["_i"])
                for _ in range(int(f.get("n", 26))):
                    L = rng.uniform(0.15, 0.45) * (W if f.get("dir", "h") == "h" else H)
                    al = int(rng.uniform(60, 150) * env); wd = int(rng.integers(1, 4))
                    if f.get("dir", "h") == "h":
                        y, x = rng.uniform(0, H), rng.uniform(-0.2 * W, W)
                        odraw().line([(x, y), (x + L, y)], fill=(255, 255, 255, al), width=wd)
                    else:
                        x, y = rng.uniform(0, W), rng.uniform(-0.2 * H, H)
                        odraw().line([(x, y), (x, y + L)], fill=(255, 255, 255, al), width=wd)
        if ov is not None: fr.alpha_composite(ov)
        img = fr.convert("RGB")
        for f in s.fx:
            ty, a = f["type"], t - f.get("t", 0)
            d = f.get("dur", 0.3)
            if ty == "slowmo" and 0 <= a <= d:
                env = max(0.0, min(1.0, a / 0.25, (d - a) / 0.25))
                img = ImageEnhance.Color(img).enhance(1 - 0.45 * env)
                m = Image.fromarray((s.vig * 0.65 * env * 255).astype(np.uint8), "L")
                img = Image.composite(Image.new("RGB", (W, H), (10, 6, 14)), img, m)
                dd = ImageDraw.Draw(img, "RGBA"); rng = np.random.default_rng(int(t * 10) + 99)
                for _ in range(18):
                    th = rng.uniform(0, 2 * math.pi); r0 = rng.uniform(0.40, 0.48) * W
                    c, sn = math.cos(th), math.sin(th)
                    dd.line([(W / 2 + c * r0, H / 2 + sn * r0 * H / W * 1.3), (W / 2 + c * W, H / 2 + sn * W * H / W * 1.3)],
                            fill=(255, 240, 220, int(70 * env)), width=2)
            elif ty == "flash" and 0 <= a <= d:
                img = Image.blend(img, Image.new("RGB", (W, H), (255, 255, 255)), f.get("amp", 0.35) * (1 - a / d))
        for f in s.fx:
            if f["type"] == "text":
                a = t - f["t"]; fd = f.get("fade", 0.5)
                al = ease(a / fd, "out") if a >= 0 else 0.0
                if "out" in f: al *= 1 - ease((t - f["out"]) / fd, "in")
                if al > 0.004:
                    lay = f["_lay"].copy()
                    lay.putalpha(lay.getchannel("A").point(lambda v: int(v * al)))
                    rise = (1 - ease(a / fd, "out")) * 18 * k
                    img.paste(lay, (round(f.get("x", 960) * k - lay.width / 2), round(f.get("y", 540) * k - lay.height / 2 + rise)), lay)
        for f in s.fx:
            ty, a, d = f["type"], t - f.get("t", 0), f.get("dur", 0.6)
            blk = None
            if ty == "fade_in" and a < d: blk = 1 - ease(max(a, 0) / d, "linear")
            if ty == "fade_out" and a > 0: blk = ease(min(a / d, 1), "linear")
            if blk: img = Image.blend(img, Image.new("RGB", (W, H), (0, 0, 0)), blk)
        return img


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("shot"); ap.add_argument("-o", "--out", required=True)
    ap.add_argument("--root"); ap.add_argument("--chars"); ap.add_argument("--bg")
    ap.add_argument("--png", type=float); ap.add_argument("--crf", type=int, default=18)
    ap.add_argument("--preset", default="medium")
    a = ap.parse_args()
    sp = Path(a.shot).resolve()
    root = Path(a.root).resolve() if a.root else sp.parents[2]
    shot = Shot(json.loads(sp.read_text()), root, Path(a.chars) if a.chars else root / "media/chars",
                Path(a.bg) if a.bg else root / "media/bg")
    if a.png is not None:
        shot.frame(a.png).save(a.out); return
    n = round(shot.dur * shot.fps); t0 = time.time()
    cmd = ["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{shot.W}x{shot.H}",
           "-r", str(shot.fps), "-i", "-", "-c:v", "libx264", "-preset", a.preset, "-crf", str(a.crf),
           "-pix_fmt", "yuv420p", "-movflags", "+faststart", a.out]
    ff = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    try:
        for i in range(n): ff.stdin.write(shot.frame(i / shot.fps).tobytes())
    finally:
        ff.stdin.close()
    if ff.wait() != 0: sys.exit("ffmpeg failed")
    print(f"{a.out}: {n} frames in {time.time() - t0:.1f}s")


if __name__ == "__main__":
    main()
