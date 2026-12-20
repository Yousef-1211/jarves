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
  day05 ext.  : key "face":"fierce" (head -> head_<face>.png), key "swap":{part:file}; prop channels sx, sy;
                shot "twos": true (characters update every 2nd frame; camera/fx/props stay 30fps), shot "bg_image" (closeup = only layer);
                fx rain{density,speed: number|[[t,v],..], back, front, ground}, speedbg{t,dur,mode horizontal|radial,cx,cy},
                impact{t,line[x0,y0,x1,y1]} (frame 1 inverted, frame 2 black/white + red slash), glint{t,x,y|at|local,size,dur},
                camera key "rot" (dutch tilt, deg, auto-zoom to cover corners); actor key "scale" (depth, about the hip)
                glow{t,x,y,rx,ry,color,rise}, bright{layer,keys[[t,v]]}; text: fade_in, reveal[t0,t1] (brush wipe right->left)
  day06 ext.  : actor "view":"side|q34|front" (rig = chars/<char>/<view>/), key {"t","view","flip"} switches rig (hide it behind a smear);
                actor "talk":[[t0,t1],..] mouth talk/calm every 0.12 s (starts open); actor "blur" px; channels sx/sy (squash about the feet),
                pose channel "s:<part>" (part scale, e.g. foreshortened hand); shot "layers":[[name,parallax],..] (back),
                "fg":[[name,parallax]] (drawn over the actors, e.g. desks), "bg_blur" px (set + board fx, not actors);
                fx chart{base,charts[{title,tx,ty,x0,x1,axis_top,bars[{cx,v,h,col,t0,t1,ease back|out,label,dec}]}],source{text,x,y,size},
                dashed[{t,y,x0,x1}]} in art/world px, values counted up in Arabic-Indic digits, bars grow (back = 3% overshoot);
                smear{t,actor,parts|null,stretch 1.4,blur 12,dir} = one frame; leaves{clip[[x0,y0,x1,y1]],n}; speedlines dir "radial".
  key "ease"  : io (default cubic in-out) | in | out | linear | step  - applies to the segment ENDING at that key
  day07 ext.  : action library act()/act_windows()/DES() (block above main): walk cycle, idle, talk, point, wave, bow,
                laugh, shock, look_up, turn_to:<view>, sit, give/take/hold:<prop>, umbrella_open, walk_in/out_l/r, walk_place;
                face "blink" = head_blink.png (made by day07 make_shots.py)
Coordinates are 1080p world units (background 2880x1080); the engine scales to "size".
Angles in degrees, positive = clockwise (script convention; rig art drawn at rest: limbs down, sword forward);
flip mirrors the whole actor. Shot field world_dy shifts the script's y frame onto the art's ground line.
"""
import argparse, json, math, subprocess, sys, time
from pathlib import Path
import numpy as np
from PIL import Image, ImageChops, ImageColor, ImageDraw, ImageEnhance, ImageFilter, ImageFont, ImageOps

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


def tracks(keys, top=("x", "y", "rot", "zoom", "sx", "sy", "scale")):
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
        s.dir, s.k, s.alt = d, k, {}
        s.hip_to_feet = rig.get("meta", {}).get("hip_to_feet", 376)
        s.sec = [n for n, p in s.parts.items() if p.get("secondary")]   # day09: hair with secondary motion

    def sprite(s, n, face=None, swap=None):
        """part sprite with face (head_<face>.png) / swap {part: file} overrides, loaded lazily"""
        f = swap.get(n) if swap else None
        if not f and face and n == "head": f = f"head_{face}.png"
        if not f: return s.parts[n]["sp"]
        if f not in s.alt: s.alt[f] = Sprite(s.dir / f, s.k) if (s.dir / f).exists() else s.parts[n]["sp"]
        return s.alt[f]

    def world(s, ang, x, y, rot, flip, sc=lambda n: 1.0):
        Ms = {}
        def get(n):
            if n in Ms: return Ms[n]
            p = s.parts[n]; px, py = p["pivot"]
            if not p.get("parent"):
                M = T(x, y) @ (FLIP if flip else I3) @ R(rot + ang(n)) @ S(sc(n)) @ T(-px, -py)
            else:
                ax, ay = p["attach"]
                M = get(p["parent"]) @ T(ax, ay) @ R(ang(n) - (ang(s.root) if n in s.counter else 0)) @ S(sc(n)) @ T(-px, -py)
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
        s.fk = sorted([(kk["t"], kk["face"]) for kk in keys if "face" in kk], key=lambda q: q[0])
        s.sk = sorted([(kk["t"], kk["swap"]) for kk in keys if "swap" in kk], key=lambda q: q[0])
        s.twos = 0
        s.t0, s.t1 = a.get("t0", -1e9), a.get("t1", 1e9)
        s.dy = 0.0
        s.talk, s.blur = a.get("talk", []), a.get("blur", 0)
        s.vk, s._ch = [], {}
        if "char" in a and a.get("view"):   # day06: one rig folder per view, switchable by key
            s.vk = sorted([(kk["t"], kk.get("view"), kk.get("flip")) for kk in keys if "view" in kk or "flip" in kk], key=lambda q: q[0])
            for v in [a["view"]] + [q[1] for q in s.vk if q[1]]: s._ch[v] = chars[f'{a["char"]}/{v}']
            s.char, s.view0 = s._ch[a["view"]], a["view"]
        elif "char" in a:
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
        if s.char is not None:   # day09: optional parts (apron) stay hidden unless the actor lists them in "show"
            shw = set(a.get("show", [])); chs_ = list(s._ch.values()) or [s.char]   # day10: "default": "hidden" parts (helmet, pack)
            s.hide0 |= {n for ch in chs_ for n, p in ch.parts.items() if p.get("optional") or p.get("default") == "hidden"} - shw
            s.hmap = {n: set(p["hides"]) for ch in chs_ for n, p in ch.parts.items() if n in shw and p.get("hides")}
        s._secc = (None, {})

    def val(s, c, t, dflt=0.0):
        v = s.tr[c](t) if c in s.tr else dflt
        for o in s.osc:
            if o["ch"] == c:
                t0, t1 = o.get("t0", 0), o.get("t1", 1e9)
                if t0 <= t <= t1:
                    env = max(0.0, min(1.0, (t - t0) / 0.12, (t1 - t) / 0.12))
                    v += o["amp"] * env * math.sin(2 * math.pi * ((t - t0) / o["period"] + o.get("phase", 0)))
        return v

    def cur(s, t):
        """(rig, flip) at time t (day06 views)"""
        if not s._ch: return s.char, s.flip
        v, fl = s.view0, s.flip
        for tk, vv, ff in s.vk:
            if t >= tk - 1e-9:
                if vv: v = vv
                if ff is not None: fl = ff
        return s._ch[v], fl

    def hidden(s, t):
        h = set(s.hide0)
        for tk, hs in s.hk:
            if t >= tk - 1e-9: h = set(s.hide0) | hs
        for n, hs in getattr(s, "hmap", {}).items():   # day10: a shown helmet hides the ponytail / nape hair
            if n not in h: h |= hs
        return h

    def world(s, t):
        x, y, rot = s.val("x", t), s.val("y", t, 650.0) + s.dy, s.val("rot", t)
        if s.char is None:
            return {"prop": T(x, y) @ (FLIP if s.flip else I3) @ R(rot) @ S(s.val("sx", t, 1.0), s.val("sy", t, 1.0)) @ T(-s.org[0], -s.org[1])}
        ch, fl = s.cur(t); sec = s.secondary(t, ch, fl)
        Ms = ch.world(lambda n: s.val(n, t) + sec.get(n, 0.0), x, y, rot, fl, lambda n: s.val("s:" + n, t, 1.0))
        sc = s.val("scale", t, 1.0)
        if abs(sc - 1) > 1e-6:   # depth scale about the hip pivot (near = bigger)
            Ss = T(x, y) @ S(sc) @ T(-x, -y); Ms = {n: Ss @ M for n, M in Ms.items()}
        qx, qy = s.val("sx", t, 1.0), s.val("sy", t, 1.0)
        if abs(qx - 1) > 1e-6 or abs(qy - 1) > 1e-6:   # squash/stretch about the feet
            fy = y + ch.hip_to_feet * sc; Q = T(x, fy) @ S(qx, qy) @ T(-x, -fy); Ms = {n: Q @ M for n, M in Ms.items()}
        return Ms

    def secondary(s, t, ch, fl):
        """day09: parts flagged "secondary" (hair_back / ponytail) follow the head through a damped spring:
        they lag 2-3 frames behind head turns and body moves, then overshoot and settle"""
        if not getattr(ch, "sec", None): return {}
        if s._secc[0] == (t, id(ch)): return s._secc[1]
        dt, n = 1.0 / 60, 45; sg = -1.0 if fl else 1.0; t0 = t - n * dt
        X = [s.val("x", t0 + j * dt) for j in range(n + 2)]; Y = [s.val("y", t0 + j * dt, 650.0) for j in range(n + 2)]
        U = []
        for j in range(n + 2):
            tt, jj = t0 + j * dt, min(max(j, 1), n)
            vx, vy = (X[jj + 1] - X[jj - 1]) / (2 * dt), (Y[jj + 1] - Y[jj - 1]) / (2 * dt)
            U.append(s.val("rot", tt) + s.val(ch.root, tt) + s.val("head", tt) + 0.012 * sg * vx + 0.01 * vy)
        w, zt, x, v = 2 * math.pi * 2.1, 0.32, 0.0, 0.0
        for j in range(1, n + 1):
            acc = (U[j + 1] - 2 * U[j] + U[j - 1]) / (dt * dt); v += (-w * w * x - 2 * zt * w * v - acc) * dt; x += v * dt
        x -= 0.01 * sg * (X[n + 1] - X[n - 1]) / (2 * dt)
        out = {nm: max(-30.0, min(30.0, x)) for nm in ch.sec}; s._secc = ((t, id(ch)), out); return out

    def draw(s, fr, t, scr, sel=None):
        if not (s.t0 - 1e-9 <= t < s.t1): return
        if s.twos and s.char is not None: t = math.floor(t * s.twos + 1e-6) / s.twos   # animate on twos
        Ms = s.world(t)
        if s.char is None:
            blit(fr, s.sp, scr @ Ms["prop"]); return
        hid = s.hidden(t); fc, sw = s.look(t); ch = s.cur(t)[0]
        for n in ch.order:
            if n not in hid and (sel is None or sel(n)): blit(fr, ch.sprite(n, fc, sw), scr @ Ms[n])

    def look(s, t):
        fc, sw = None, {}
        for tk, v in s.fk:
            if t >= tk - 1e-9: fc = v
        for tk, v in s.sk:
            if t >= tk - 1e-9: sw = dict(sw, **v)
        for t0, t1 in s.talk:   # day06: mouth flap every 0.12 s, starts open
            if t0 - 1e-9 <= t < t1: fc = "talk" if int((t - t0) / 0.12 + 1e-6) % 2 == 0 else "calm"
        return fc, sw

    def point(s, t, part, frac):
        Ms = s.world(t)
        if s.char is None: M, piv, tip = Ms["prop"], s.org, s.org
        else:
            p = s.cur(t)[0].parts[part]; M, piv, tip = Ms[part], p["pivot"], p["tip"]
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


AR_DIG = str.maketrans("0123456789.", "٠١٢٣٤٥٦٧٨٩.")
def ar(x): return str(x).translate(AR_DIG)


def _premul(im):
    a = np.asarray(im, np.float32).copy(); a[..., :3] *= a[..., 3:4] / 255.0; return a


def _unpremul(a):
    o = a.copy(); al = np.maximum(a[..., 3:4], 1e-3); o[..., :3] = a[..., :3] * 255.0 / al
    return Image.fromarray(np.clip(o, 0, 255).astype(np.uint8), "RGBA")


def _shift(a, dx, dy):
    o = np.zeros_like(a); H, W = a.shape[:2]
    xs0, xs1, ys0, ys1 = max(0, -dx), min(W, W - dx), max(0, -dy), min(H, H - dy)
    if xs1 > xs0 and ys1 > ys0: o[ys0 + dy:ys1 + dy, xs0 + dx:xs1 + dx] = a[ys0:ys1, xs0:xs1]
    return o


def _chan(pm, fn):
    """apply an L-image op to each premultiplied channel (no dark fringes)"""
    return np.stack([np.asarray(fn(Image.fromarray(np.clip(pm[..., c], 0, 255).astype(np.uint8), "L")), np.float32) for c in range(4)], -1)


def _blur(im, r): return _unpremul(_chan(_premul(im), lambda c: c.filter(ImageFilter.GaussianBlur(r))))


class Shot:
    def __init__(s, spec, root, chars_dir, bg_dir):
        s.S = spec
        s.W, s.H = spec.get("size", [1280, 720]); s.fps = spec.get("fps", 30); s.dur = spec["duration"]
        s.k = s.W / 1920
        names = {a["char"] for a in spec["actors"] if "char" in a} | {a["prop_part"][0] for a in spec["actors"] if "prop_part" in a}
        for a in spec["actors"]:
            if "char" in a and a.get("view"):
                names.discard(a["char"])
                names |= {f'{a["char"]}/{v}' for v in [a["view"]] + [kk["view"] for kk in a.get("keys", []) if "view" in kk]}
        chars = {n: Char(chars_dir / n, s.k) for n in names}
        s.actors = [Actor(a, chars, root, s.k) for a in spec["actors"]]
        s.dy = float(spec.get("world_dy", 0))   # script y (hip 650) -> art y (hip 782): shifts actors, props, fx, camera y
        for a in s.actors: a.dy = s.dy
        if spec.get("twos"):
            for a in s.actors: a.twos = s.fps / 2
        s.draw_order = sorted(range(len(s.actors)), key=lambda i: s.actors[i].z)
        s.fg = [(Sprite(bg_dir / f"{n}.png", s.k), f) for n, f in spec.get("fg", []) if not spec.get("bg_image")]
        s.bg_image = spec.get("bg_image")
        if s.bg_image:   # full closeup drawing as the only layer (world coords = its pixels)
            s.layers = [(Sprite(root / s.bg_image, s.k), 1.0)]; s.bgw, s.bgh = s.layers[0][0].size
        else:
            s.layers = [(Sprite(bg_dir / f"{n}.png", s.k), f) for n, f in spec.get("layers", LAYERS) if (bg_dir / f"{n}.png").exists()]
            s.bgw, s.bgh = 2880, 1080
        s.cam = tracks(spec.get("camera", [{"t": 0, "x": 0, "zoom": 1.0}]))
        s.fx = spec.get("fx", [])
        for i, f in enumerate(s.fx):
            f["_i"] = i
            if f["type"] == "spark": s.prep_spark(f)
            if f["type"] == "rain": s.prep_rain(f)
            if f["type"] == "bright": f["_tr"] = s.ktrack(f.get("keys", [[0, 1.0]]))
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
        s._crot = s.cam["rot"](t) if "rot" in s.cam else 0.0
        if s._crot:   # dutch tilt: zoom just enough to keep the frame corners covered
            r = math.radians(abs(s._crot)); z *= math.cos(r) + s.W / s.H * math.sin(r)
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
            cx = min(max(cx, 960 / z), s.bgw - 960 / z); cy = min(max(cy, 540 / z), s.bgh - 540 / z)
        return cx, cy, z

    def frame(s, t):
        W, H, k = s.W, s.H, s.k
        cx, cy, z = s.camera(t)
        fr = Image.new("RGBA", (W, H), (0, 0, 0, 255))
        Rs = T(W / 2, H / 2) @ R(s._crot) @ T(-W / 2, -H / 2)
        scr = Rs @ T(W / 2, H / 2) @ S(z * k) @ T(-cx, -cy)
        fi, imp = round(t * s.fps), None
        for f in s.fx:
            if f["type"] == "impact" and 0 <= fi - round(f["t"] * s.fps) <= 1: imp, fimp = fi - round(f["t"] * s.fps), f
        if imp == 1: return s.duo(t, scr, z, fimp)
        sb = next((f for f in s.fx if f["type"] == "speedbg" and 0 <= t - f["t"] < f.get("dur", 1.0)), None)
        if sb: s.speedbg(fr, sb, t)
        else:
            for li, (sp, f) in enumerate(s.layers):
                zl = 1 + (z - 1) * f
                blit(fr, sp, Rs @ T(W / 2, H / 2) @ S(zl * k) @ T(-(960 + (cx - 960) * f), -(540 + (cy - 540) * f)))
                for g in s.fx:
                    if g["type"] == "bright" and g.get("layer", 0) == li and g["_tr"](t) < 0.999:
                        fr.alpha_composite(Image.new("RGBA", (W, H), (0, 0, 0, int(255 * min(1.0, 1 - g["_tr"](t))))))
            for g in s.fx:
                if g["type"] == "rain" and g.get("back", True):
                    ovr = Image.new("RGBA", (W, H), (0, 0, 0, 0)); s.rain(ImageDraw.Draw(ovr), g, t, "back", scr, z, cx); fr.alpha_composite(ovr)
        if not sb: s.back_fx(fr, t, scr, z)
        if s.S.get("bg_blur") and not sb: fr = fr.filter(ImageFilter.GaussianBlur(s.S["bg_blur"] * k))
        s.draw_actors(fr, t, scr, z)
        for sp, f in s.fg:   # foreground layers (desks) over the actors
            zl = 1 + (z - 1) * f
            blit(fr, sp, Rs @ T(W / 2, H / 2) @ S(zl * k) @ T(-(960 + (cx - 960) * f), -(540 + (cy - 540) * f)))
        def P(x, y):
            q = scr @ np.array([x, y, 1.0]); return float(q[0]), float(q[1])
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
            elif ty == "speedlines" and f.get("dir") == "radial" and 0 <= a <= f.get("dur", 0.4):
                d = f.get("dur", 0.4); env = max(0.0, min(1.0, (a + 1 / s.fps) / 0.06, (d - a) / 0.15))
                rng = np.random.default_rng(int(t * s.fps) * 31 + f["_i"]); Rr = math.hypot(W, H) / 2
                for _ in range(int(f.get("n", 40))):
                    th = rng.uniform(0, 2 * math.pi); r0 = rng.uniform(0.55, 0.85) * Rr; wd = rng.uniform(1.5, 5) * k
                    c_, s_ = math.cos(th), math.sin(th); R1 = Rr * 1.1
                    odraw().polygon([(W / 2 + c_ * r0, H / 2 + s_ * r0), (W / 2 + c_ * R1 - s_ * wd, H / 2 + s_ * R1 + c_ * wd),
                                     (W / 2 + c_ * R1 + s_ * wd, H / 2 + s_ * R1 - c_ * wd)], fill=(255, 255, 255, int(rng.uniform(120, 230) * env)))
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
            elif ty == "glint" and 0 <= a <= f.get("dur", 0.25): s.glint(odraw(), f, t, a, P, z)
            elif ty == "glow" and a >= 0: s.glow(odraw(), f, a, P, z)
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
                a = t - f["t"]; fd = f.get("fade", 0.5); fdi = f.get("fade_in", fd)
                al = ease(a / fdi, "out") if a >= 0 else 0.0
                if "out" in f: al *= 1 - ease((t - f["out"]) / fd, "in")
                if al > 0.004:
                    lay = f["_lay"].copy()
                    lay.putalpha(lay.getchannel("A").point(lambda v: int(v * al)))
                    if "reveal" in f:   # brush wipe from right to left (soft 8% edge)
                        r0, r1 = f["reveal"]; p = ease((t - r0) / max(1e-6, r1 - r0), "out"); w = lay.width
                        m = np.clip((np.arange(w) - (w * (1 - p) - 0.08 * w * p)) / (0.08 * w), 0, 1)
                        lay.putalpha(Image.fromarray((np.asarray(lay.getchannel("A"), np.float32) * m[None, :]).astype(np.uint8)))
                    rise = 0 if "reveal" in f else (1 - ease(a / fdi, "out")) * 18 * k
                    img.paste(lay, (round(f.get("x", 960) * k - lay.width / 2), round(f.get("y", 540) * k - lay.height / 2 + rise)), lay)
        for g in s.fx:
            if g["type"] == "rain" and g.get("front", True): s.rain(ImageDraw.Draw(img, "RGBA"), g, t, "front", scr, z, cx)
        if imp == 0: img = ImageOps.invert(img)
        for f in s.fx:
            ty, a, d = f["type"], t - f.get("t", 0), f.get("dur", 0.6)
            blk = None
            if ty == "fade_in" and a < d: blk = 1 - ease(max(a, 0) / d, "linear")
            if ty == "fade_out" and a > 0: blk = ease(min(a / d, 1), "linear")
            if blk: img = Image.blend(img, Image.new("RGB", (W, H), (0, 0, 0)), blk)
        return img

    # ---- day06 effects -------------------------------------------------
    def font(s, px):
        px = max(6, int(round(px))); fc = s.__dict__.setdefault("_fonts", {})
        if px not in fc: fc[px] = get_font(px)
        return fc[px]

    def back_fx(s, fr, t, scr, z):
        """world-space fx drawn on the set under the actors (chart on the board, leaves outside the window)"""
        for f in s.fx:
            if f["type"] == "chart": s.chart(fr, f, t, scr, z)
            elif f["type"] == "leaves": s.leaves(fr, f, t, scr, z)

    def chart(s, fr, f, t, scr, z):
        """chalk bar charts, RTL (first bar on the right); bars grow t0->t1, numbers count up from 0"""
        W, H, m = s.W, s.H, s.k * z
        ov = Image.new("RGBA", (W, H), (0, 0, 0, 0)); d = ImageDraw.Draw(ov)
        def P(x, y):
            q = scr @ np.array([x, y, 1.0]); return float(q[0]), float(q[1])
        ink = ImageColor.getrgb(f.get("ink", "#F2F2EA")); base = f.get("base", 500); lw = max(1, round(3 * m))
        tx = dict(direction="rtl", language="ar", anchor="mm")
        for c in f["charts"]:
            d.line([P(c["x0"], base), P(c["x1"], base)], fill=ink + (235,), width=lw)
            d.line([P(c["x1"], base), P(c["x1"], c.get("axis_top", 250))], fill=ink + (235,), width=lw)
            d.text(P(c["tx"], c["ty"]), c["title"], font=s.font(c.get("size", 26) * m), fill=ink + (255,), **tx)
            for b in c["bars"]:
                d.text(P(b["cx"], base + 22), b["label"], font=s.font(20 * m), fill=ink + (230,), **tx)
                if t < b["t0"]: continue
                p = min(1.0, max(0.0, (t - b["t0"]) / max(1e-6, b["t1"] - b["t0"])))
                g = ease(p, "out") if b.get("ease") == "out" else 1 + 1.9 * (p - 1) ** 3 + 0.9 * (p - 1) ** 2   # back, c1=0.9 -> 3% overshoot
                hn = b["h"] * g
                if hn < 0.5: continue
                col = ImageColor.getrgb(b["col"]); (ax, ay), (bx, by) = P(b["cx"] - 28, base - hn), P(b["cx"] + 28, base)
                d.rectangle([ax, ay, bx, by], fill=col + (235,), outline=tuple(min(255, v + 70) for v in col) + (255,), width=max(1, round(2 * m)))
                val = b["v"] * min(1.0, ease(p, "out"))
                d.text(P(b["cx"], base - hn - 24), ar(f"{val:.{b.get('dec', 1)}f}"), font=s.font(24 * m), fill=ink + (255,), **tx)
        for dl in f.get("dashed", []):
            al = ease((t - dl["t"]) / 0.2, "out") if t >= dl["t"] else 0.0
            x = dl["x0"]
            while al > 0 and x < dl["x1"]:
                d.line([P(x, dl["y"]), P(min(x + 14, dl["x1"]), dl["y"])], fill=ink + (int(230 * al),), width=lw); x += 24
        if "source" in f:
            so = f["source"]; d.text(P(so["x"], so["y"]), so["text"], font=s.font(so.get("size", 16) * m), fill=ink + (205,), **tx)
        fr.alpha_composite(ov)

    def leaves(s, fr, f, t, scr, z):
        """small leaves drifting down-right, clipped to the window rects (world px)"""
        W, H = s.W, s.H
        ov = Image.new("RGBA", (W, H), (0, 0, 0, 0)); d = ImageDraw.Draw(ov)
        mk = Image.new("L", (W, H), 0); dm = ImageDraw.Draw(mk)
        rng = np.random.default_rng(f.get("seed", 4)); base = np.array(ImageColor.getrgb(f.get("color", "#6E9C4A")), float)
        def P(x, y):
            q = scr @ np.array([x, y, 1.0]); return float(q[0]), float(q[1])
        for x0, y0, x1, y1 in f["clip"]:
            dm.rectangle([*P(x0, y0), *P(x1, y1)], fill=255); w, h = x1 - x0, y1 - y0
            for _ in range(int(f.get("n", 12))):
                u, v, sp, ph, sz, sh = rng.uniform(), rng.uniform(), rng.uniform(0.6, 1.3), rng.uniform(), rng.uniform(8, 15), rng.uniform(0.7, 1.2)
                x = x0 - 60 + (u * (w + 120) + 70 * sp * t + 18 * math.sin(2 * math.pi * (0.8 * t + ph))) % (w + 120)
                y = y0 - 30 + (v * (h + 60) + 110 * sp * t) % (h + 60)
                an = 2 * math.pi * (0.6 * sp * t + ph); ca, sa = math.cos(an), math.sin(an)
                pts = [P(x + sz * math.cos(th) * ca - 0.4 * sz * math.sin(th) * sa, y + sz * math.cos(th) * sa + 0.4 * sz * math.sin(th) * ca)
                       for th in np.linspace(0, 2 * math.pi, 9)[:-1]]
                d.polygon(pts, fill=tuple(int(c) for c in np.clip(base * sh, 0, 255)) + (235,))
        ov.putalpha(ImageChops.multiply(ov.getchannel("A"), mk)); fr.alpha_composite(ov)

    def draw_actors(s, fr, t, scr, z):
        fi = round(t * s.fps)
        for i in s.draw_order:
            a = s.actors[i]
            sm = next((f for f in s.fx if f["type"] == "smear" and f.get("actor", 0) == i and fi == round(f["t"] * s.fps)), None)
            if sm is not None and a.char is not None: s.smear(fr, a, sm, t, scr, z)
            elif a.blur and a.char is not None:
                lay = Image.new("RGBA", (s.W, s.H), (0, 0, 0, 0)); a.draw(lay, t, scr); fr.alpha_composite(_blur(lay, a.blur * s.k))
            else: a.draw(fr, t, scr)

    def smear(s, fr, a, f, t, scr, z):
        """one-frame smear: parts (null = whole actor) stretched x1.4 along their screen motion about the first part's pivot
        + 12 px directional blur; z-order kept (parts below/above the smeared ones drawn around it)"""
        ta = math.floor(t * a.twos + 1e-6) / a.twos if a.twos else t
        ch = a.cur(ta)[0]; parts = f.get("parts")
        sel = (lambda n: True) if not parts else (lambda n: n in parts)
        first = next((j for j, n in enumerate(ch.order) if sel(n)), 0); below = set(ch.order[:first])
        a.draw(fr, t, scr, lambda n: not sel(n) and n in below)
        lay = Image.new("RGBA", (s.W, s.H), (0, 0, 0, 0)); a.draw(lay, t, scr, sel)
        part, dt = f.get("part") or (parts[-1] if parts else ch.root), 1.0 / s.fps
        v = scr[:2, :2] @ (np.array(a.point(t + dt, part, 1.0)) - np.array(a.point(t - dt, part, 1.0)))
        if math.hypot(*v) < 2: v = np.array(f.get("dir", [1.0, 0.0]), float)
        u = v / math.hypot(*v)
        q = scr @ np.array([*a.point(ta, f.get("anchor") or (parts[0] if parts else ch.root), 0.0), 1.0])
        st = f.get("stretch", 1.4) - 1
        Mst = T(q[0], q[1]) @ np.array([[1 + st * u[0] * u[0], st * u[0] * u[1], 0], [st * u[0] * u[1], 1 + st * u[1] * u[1], 0], [0, 0, 1.0]]) @ T(-q[0], -q[1])
        Ai = tuple(np.linalg.inv(Mst)[:2].ravel())
        arr = _chan(_premul(lay), lambda c: c.transform(lay.size, Image.AFFINE, Ai, resample=Image.BILINEAR))
        L = f.get("blur", 12) * s.k * z; n = max(3, int(L / 1.5)); acc = np.zeros_like(arr)
        for j in range(n):
            dd = (j / (n - 1) - 0.5) * L; acc += _shift(arr, int(round(u[0] * dd)), int(round(u[1] * dd)))
        fr.alpha_composite(_unpremul(acc / n))
        a.draw(fr, t, scr, lambda n: not sel(n) and n not in below)

    # ---- day05 effects -------------------------------------------------
    @staticmethod
    def ktrack(v, e="linear"):
        tk = Track()
        for t, x in (v if isinstance(v, list) else [[0, v]]): tk.add(t, x, e)
        tk.done(); return tk

    def prep_rain(s, f):
        rng = np.random.default_rng(f.get("seed", 5))
        f["_dens"], f["_spd"] = s.ktrack(f.get("density", 1.0)), s.ktrack(f.get("speed", 1.0))
        f["_L"] = {nm: (rng.uniform(0, 1, n), rng.uniform(0, 1, n), rng.uniform(0.6, 1.0, n))
                   for nm, n in (("back", f.get("n_back", 220)), ("front", f.get("n_front", 60)))}
        dt = 1 / (4 * s.fps); ts = np.arange(0, s.dur + 1, dt)      # phase = integral of speed: slow-mo never jumps
        f["_ph"] = (ts, np.concatenate([[0.0], np.cumsum([f["_spd"](x) * dt for x in ts[:-1]])]))

    def rain(s, d, f, t, layer, scr, z, cx):
        """slanted streaks (15 deg, top-left -> bottom-right) in screen space; back layer adds ground splashes"""
        k = s.k
        dens = max(0.0, min(1.0, f["_dens"](t))); p = float(np.interp(t, *f["_ph"]))
        V, L, wd, al = (1400, 40, 1.0, 0.35) if layer == "back" else (2200, 95, 3.0, 0.6)
        u, v, c = f["_L"][layer]; n = int(len(u) * dens)
        tn, sx, sy = math.tan(math.radians(15)), math.sin(math.radians(15)), math.cos(math.radians(15))
        span = 1080 + L + 120; col = (205, 222, 255)
        for i in range(n):
            y = (v[i] * span + V * (0.8 + 0.2 * c[i]) * p) % span - L - 60
            x = u[i] * (1920 + span * tn) - span * tn + (y + L + 60) * tn
            d.line([(x * k, y * k), ((x + L * sx) * k, (y + L * sy) * k)], fill=col + (int(255 * al * c[i]),),
                   width=max(1, round(wd * k * (1 if layer == "back" else c[i]))))
        if layer == "back" and f.get("ground", True) and not s.bg_image:
            fi = round(t * s.fps); g, age = fi // 3, fi % 3
            rng = np.random.default_rng(g * 7919 + 13)
            for _ in range(int(18 * dens)):
                q = scr @ np.array([cx + rng.uniform(-1, 1) * 960 / z, rng.uniform(925, 990) + s.dy, 1.0])
                r = (3 + 5 * age) * k * z
                d.ellipse([q[0] - r, q[1] - r * 0.3, q[0] + r, q[1] + r * 0.3], outline=col + (int(170 * (1 - age / 3)),), width=1)

    def speedbg(s, fr, f, t):
        """replaces the background: #0E1430 base, #9FB8FF + white streaks, horizontal (3000 px/s) or radial"""
        W, H, k = s.W, s.H, s.k; a = t - f["t"]
        d = ImageDraw.Draw(fr); d.rectangle([0, 0, W, H], fill=(14, 20, 48, 255))
        rng = np.random.default_rng(f.get("seed", 3)); base = np.array([14, 20, 48])
        def col(i):
            if i % 5 == 0: return (255, 255, 255, 255)
            m = base + (np.array([159, 184, 255]) - base) * rng.uniform(0.35, 0.9); return tuple(int(q) for q in m) + (255,)
        if f.get("mode", "horizontal") == "horizontal":
            for i in range(90):
                y = rng.uniform(0, H); L = rng.uniform(0.15, 0.6) * W; x0 = rng.uniform(0, W + L)
                x = (x0 - 3000 * k * rng.uniform(0.7, 1.3) * a) % (W + L) - L; c = col(i)
                d.line([(x, y), (x + L, y)], fill=c, width=max(1, round(rng.uniform(1, 5) * k)))
        else:
            ox, oy = f.get("cx", 960) * k, f.get("cy", 540) * k; Rr = math.hypot(W, H)
            for i in range(120):
                th = rng.uniform(0, 2 * math.pi); L = rng.uniform(0.1, 0.35) * Rr; r0 = rng.uniform(0, Rr)
                r = (r0 + rng.uniform(1500, 3000) * k * a) % Rr + 0.08 * Rr; c = col(i)
                cs, sn = math.cos(th), math.sin(th)
                d.line([(ox + cs * r, oy + sn * r), (ox + cs * (r + L), oy + sn * (r + L))], fill=c,
                       width=max(1, round(rng.uniform(1, 6) * k * (r / Rr + 0.3))))

    def duo(s, t, scr, z, f):
        """impact frame 2: characters/props solid black on white + red slash line"""
        W, H, k = s.W, s.H, s.k
        lay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        for i in s.draw_order: s.actors[i].draw(lay, t, scr)
        img = Image.new("RGB", (W, H), (255, 255, 255))
        img.paste((10, 10, 14), (0, 0, W, H), lay.getchannel("A").point(lambda v: 255 if v > 60 else 0))
        if "line" in f:
            x0, y0, x1, y1 = f["line"]; p0 = scr @ np.array([x0, y0 + s.dy, 1.0]); p1 = scr @ np.array([x1, y1 + s.dy, 1.0])
            ImageDraw.Draw(img).line([(p0[0], p0[1]), (p1[0], p1[1])], fill=ImageColor.getrgb(f.get("color", "#E0303A")),
                                     width=max(2, round(f.get("width", 14) * k * z)))
        return img

    def glint(s, d, f, t, a, P, z):
        """white 4-point star that grows then vanishes"""
        p = a / f.get("dur", 0.25)
        if "local" in f:
            ai, part, lx, ly = f["local"]; q = s.actors[ai].world(t)[part] @ np.array([lx, ly, 1.0]); x, y = q[0], q[1]
        elif "at" in f:
            ai, part, fr_ = f["at"][0]; x, y = s.actors[ai].point(t, part, fr_)
        else: x, y = f["x"], f["y"] + s.dy
        c0, c1 = P(x, y)
        r = f.get("size", 60) * s.k * z * math.sin(math.pi * min(1.0, p)) ** 0.6
        if r < 0.5: return
        w = r * 0.13; al = int(255 * (1 - max(0.0, p - 0.6) / 0.4))
        d.polygon([(c0, c1 - r), (c0 + w, c1 - w), (c0 + r, c1), (c0 + w, c1 + w), (c0, c1 + r), (c0 - w, c1 + w), (c0 - r, c1), (c0 - w, c1 - w)],
                  fill=(255, 255, 255, al))
        e = r * 0.22; d.ellipse([c0 - e, c1 - e, c0 + e, c1 + e], fill=(255, 255, 255, al))

    def glow(s, d, f, a, P, z):
        """soft coloured glow that rises in f.rise seconds and stays"""
        al = ease(a / f.get("rise", 0.15), "out"); c0, c1 = P(f["x"], f["y"] + s.dy)
        col = ImageColor.getrgb(f.get("color", "#E0303A")); rx, ry = f.get("rx", 40) * s.k * z, f.get("ry", 14) * s.k * z
        for j in range(6, 0, -1):
            m = 1 + j * 0.5
            d.ellipse([c0 - rx * m, c1 - ry * m, c0 + rx * m, c1 + ry * m], fill=col + (int(al * (25 + (6 - j) * 28)),))
        d.ellipse([c0 - rx * .7, c1 - ry * .45, c0 + rx * .7, c1 + ry * .45], fill=(255, 200, 200, int(al * 235)))


# ===================================================================== day07: action library
# Reusable motion vocabulary for multi-view cut-out rigs (day07 onward):
#   idle, walk_in_l, walk_in_r, walk_out_l, walk_out_r, walk_place, talk, point, wave, bow, laugh, shock, look_up,
#   turn_to:<view>, sit, give:<prop>, take:<prop>, hold:<prop>, umbrella_open        ("a+b" = one after the other)
# Poses are written in the DESIGNER convention (degrees, positive = counter-clockwise on screen: a hanging limb swings
# to the right) for a figure facing screen-right (side/q34: _f near, _b far) or the camera (front/back: _l/_r = screen
# sides, the gesture arm is the one on the partner's side). DES() maps designer angles to the engine convention.
# act() samples the chained actions at kfps into linear keys and returns
#   {"actor": actor dict, "attach": [{prop, t0, t1, hand, rot, pop|pickup}], "sit": seat info|None, "windows": [(a, t0, t1)]}
# A prop follows its hand by putting the prop's grip point on Actor.point(t, hand_<side>, 0.45) (see day07 make_shots.py).
_DSG = []
def DES(d):
    """designer angle (counter-clockwise on screen = positive) -> engine angle"""
    if not _DSG:
        v = R(10.0) @ np.array([0.0, 1.0, 0.0]); _DSG.append(1.0 if v[0] > 0 else -1.0)
    return _DSG[0] * d


SIDE_VIEWS = ("side", "q34")
ACT_W = {"shock": 0.5, "turn_to": 0.45, "look_up": 0.8, "bow": 0.8, "jump": 0.7, "recoil": 0.5, "facepalm": 0.7,
         "shake_head": 0.6, "slip": 0.8, "sit": 0.6}
# day09 comic verbs: default anticipation (s) and its cap as a fraction of the action window
ANT = dict(jump=0.4, run=0.4, fall=0.5, slip=0.25, recoil=0.1, facepalm=0.25, shake_head=0.2, sneak=0.3, stir=0.2)
ANT_F = dict(jump=0.3, run=0.25, fall=0.3, slip=0.2, recoil=0.2, facepalm=0.2, shake_head=0.15, sneak=0.2, stir=0.15)
ANT.update(moon_jump=0.45, trip=0.15, kneel=0.3); ANT_F.update(moon_jump=0.25, trip=0.15, kneel=0.35)   # day10
COMIC_FACES = {"wide_shock", "angry", "cry", "big_laugh", "embarrassed"}
HOLD_POSE = {"bread_bag": (20, 95, "fist", 0.0), "umbrella_open": (165, -15, "fist", 0.0),   # (upper, lower, hand, prop rot)
             "umbrella_closed": (8, 5, "fist", 180.0), "coffee_cup": (15, 100, "fist", 0.0)}
REACH = (80, 12)
HOLD_POSE.update({"flour_bag": (20, 95, "fist", 0.0), "bowl": (10, 100, "fist", 0.0), "mixer": (25, 80, "fist", 0.0),
                  "whisk": (25, 95, "fist", 160.0), "cake_tray": (20, 90, "fist", 0.0), "cake_flat": (20, 95, "open", 0.0),
                  "oven_mitt": (15, 90, "open", 0.0), "gift_box": (20, 95, "open", 0.0), "candle": (20, 95, "fist", 0.0)})
TWO_HANDS = ("coffee_cup", "bread_bag", "bowl", "cake_flat", "cake_tray", "gift_box", "flour_bag")


def _bump(p, c, w):
    d = (p - c + 0.5) % 1.0 - 0.5
    return math.exp(-(d / w) ** 2)


def _rp(t, a, b):
    if b <= a: return 1.0 if t >= a else 0.0
    return ease((t - a) / (b - a))


def act_windows(seq, dur, anchors=None):
    """[(action, t0, t1)]: chained actions share the shot by weight (shock / turn are short).
    day09: anchors {index: start s} pin an action's start to the note timing; the others share the gaps by weight"""
    w = [ACT_W.get(a.split(":")[0], 1.0) for a in seq]; fix = {0: 0.0}
    for i in sorted(anchors or {}):
        if 0 < i < len(seq):
            k = max(fix); fix[i] = max(fix[k] + 0.15 * (i - k), min(dur - 0.2, float(anchors[i])))
    ks = sorted(fix) + [len(seq)]; st = dict(fix); st[len(seq)] = dur; out = []
    for i0, i1 in zip(ks[:-1], ks[1:]):
        tot, t, span = sum(w[i0:i1]) or 1.0, st[i0], max(0.0, st[i1] - st[i0])
        for j in range(i0, i1):
            d = span * w[j] / tot; out.append((seq[j], t, t + d)); t += d
    return out


def _ctx(view, ps, **kw):
    if view in SIDE_VIEWS: c = dict(A="f", B="b", oA=1.0, oB=1.0)
    elif ps < 0: c = dict(A="l", B="r", oA=-1.0, oB=1.0)
    else: c = dict(A="r", B="l", oA=1.0, oB=-1.0)
    c.update(view=view, sv=view in SIDE_VIEWS, **kw); return c


def _arms(c, ua, la, ub, lb):
    """gesture arm A / other arm B; in front/back the sign makes positive = outward"""
    return {"arm_upper_" + c["A"]: c["oA"] * ua, "arm_lower_" + c["A"]: c["oA"] * la,
            "arm_upper_" + c["B"]: c["oB"] * ub, "arm_lower_" + c["B"]: c["oB"] * lb}


def _num(v): return type(v) in (int, float)
def _dflt(k): return 1.0 if k in ("sx", "sy") or k.startswith("s:") else 0.0


def _mix(a, b, u):
    o = {}
    for k in set(a) | set(b):
        va, vb = a.get(k), b.get(k)
        if k == "x": o[k] = vb if vb is not None else va
        elif _num(va) or _num(vb):
            va = _dflt(k) if va is None else va; vb = _dflt(k) if vb is None else vb
            o[k] = va + (vb - va) * u
        else: o[k] = (vb if vb is not None else va) if u >= 0.5 else (va if va is not None else vb)
    return o


def p_idle(c, t, T, arg=None):
    """breathing (squash), slow weight shift, head drifting a little behind the torso; blinks are added by act()"""
    w = math.sin(2 * math.pi * t / 4.6)
    p = _arms(c, 3 + 1.5 * w, 6 + 2 * w, 3 - 1.5 * w, 6)
    p.update(torso=0.7 * w, head=-0.5 * math.sin(2 * math.pi * (t - 0.07) / 4.6) + 0.7 * math.sin(2 * math.pi * t / 6.1),
             sy=1 + 0.006 * math.sin(2 * math.pi * t / 3.4), dx=3 * w, blink=True)
    if c["sv"]: p["leg_upper_" + c["B"]] = 7.0; p["leg_lower_" + c["B"]] = -13.0   # day10: weight on one leg, the other knee relaxed
    else: p["leg_upper_" + c["B"]] = c["oB"] * 4.0; p["s:leg_upper_" + c["B"]] = 0.97; p["torso"] = p["torso"] + 1.2 * c["oA"]
    return p


def _walk_pose(c, ph, A, run, lagp):
    """ph = cycle phase (near/right leg in contact at 0). Hip/knee opposite per leg, arms opposite to legs,
    torso sway + pelvis bob twice per cycle, hands and head trail by ~2 frames (lagp)."""
    p = {}
    if c["sv"]:
        k = 1.25 if run else 0.8
        sw = lambda qq: -k * A * math.cos(2 * math.pi * qq)
        for s_, off in (("f", 0.0), ("b", 0.5)):
            q = (ph + off) % 1.0
            p["leg_upper_" + s_] = A * math.cos(2 * math.pi * q)
            p["leg_lower_" + s_] = -(0.4 * A * _bump(q, 0.08, 0.1) + (3.0 if run else 2.4) * A * _bump(q, 0.68, 0.15))
            p["arm_upper_" + s_] = sw(q)
            p["arm_lower_" + s_] = (80 if run else 10) + 0.45 * max(0.0, sw(q))
            p["hand_" + s_] = 0.7 * (sw(q - lagp) - sw(q))
        p["torso"] = -(9 if run else 3) + 1.2 * math.sin(4 * math.pi * ph)
        p["head"] = (7 if run else 2.5) - 1.0 * math.sin(4 * math.pi * (ph - lagp))
        bob = 1.0
    else:   # front/back: the lifted leg is foreshortened (part scale), weight shifts side to side
        for s_, off, o in (("r", 0.0, 1.0), ("l", 0.5, -1.0)):
            q = (ph + off) % 1.0; lift = _bump(q, 0.72, 0.14)
            sw, swl = math.cos(2 * math.pi * (q + 0.5)), math.cos(2 * math.pi * (q + 0.5 - lagp))
            p["s:leg_lower_" + s_] = 1 - 0.14 * lift; p["s:leg_upper_" + s_] = 1 - 0.05 * lift
            p["leg_upper_" + s_] = o * 1.5 * lift
            p["arm_upper_" + s_] = o * (4 + 2.5 * sw); p["arm_lower_" + s_] = o * (4 + 3 * sw)
            p["hand_" + s_] = o * 3 * (swl - sw)
        p["torso"] = 1.6 * math.sin(2 * math.pi * ph); p["dx"] = 5 * math.sin(2 * math.pi * ph)
        p["head"] = -1.4 * math.sin(2 * math.pi * (ph - lagp))
        bob = 0.5
    p["dy"] = bob * c["L"] * (1 - math.cos(math.radians(A))) / 2 * (1 + math.cos(4 * math.pi * ph))
    return p


def p_walk(c, t, T, w):
    lagp, tw = (2.0 / 30) / w["P"], w["tw"]
    def at(tt):
        p = _walk_pose(c, tt / w["P"], w["A"], w["run"], lagp)
        p["x"] = w["x0"] + (w["x1"] - w["x0"]) * min(1.0, tt / max(tw, 1e-6)); return p
    if t <= tw: return at(t)
    p = _mix(at(tw), p_idle(c, t, T), _rp(t, tw, tw + 0.4)); p["x"] = w["x1"]; return p


def p_talk(c, t, T, arg=None):
    p = p_idle(c, t, T); g = _rp(t, 0, 0.35) * (1 - _rp(t, T - 0.35, T)); w = 2 * math.pi * t / 1.25
    p.update(_arms(c, g * (20 + 7 * math.sin(w)), g * (58 + 16 * math.sin(w + 1.0)), 3, 6))
    p["head"] += 2.5 * g * math.sin(2 * math.pi * t / 0.8); p["talk"] = True; p["blink"] = False
    return p


def p_point(c, t, T, arg=None):
    p = p_idle(c, t, T); e = _rp(t, 0.05, 0.5)
    p.update(_arms(c, (95 if c["sv"] else 100) * e, (10 if c["sv"] else 8) * e, 3, 6))
    if c["sv"]: p["head"] += 4 * e
    p["hands"] = {c["A"]: "point" if t > 0.25 else "open"}; return p


def p_wave(c, t, T, arg=None):
    p = p_idle(c, t, T); e = _rp(t, 0, 0.4) * (1 - _rp(t, T - 0.4, T))
    p.update(_arms(c, 150 * e, e * (15 + 28 * math.sin(2 * math.pi * t / 0.55)), 3, 6)); p["hands"] = {c["A"]: "open"}
    return p


def p_bow(c, t, T, arg=None):
    p = p_idle(c, t, T); d = min(T, 2.2); e = _rp(t, 0.1, 0.4 * d) * (1 - _rp(t, 0.7 * d, d))
    if c["sv"]:
        p["torso"] -= 30 * e; p["head"] -= 6 * e; p.update(_arms(c, 3 + 27 * e, 6, 3 + 27 * e, 6))
    else: p["sy"] -= 0.05 * e
    return p


def p_laugh(c, t, T, arg=None):
    p = p_idle(c, t, T); env = _rp(t, 0, 0.2) * (1 - _rp(t, T - 0.25, T)); sh = math.sin(2 * math.pi * t / 0.19)
    p["torso"] += 1.6 * sh * env; p["dy"] = 3.0 * abs(sh) * env
    if c["sv"]: p["head"] += 7 * env + 2 * sh * env; p.update(_arms(c, 18 * env, 95 * env, 4, 8))
    else: p["head"] += 2 * sh * env; p.update(_arms(c, -12 * env, -115 * env, 4, 6))
    p.update(face="laugh", blink=False, hands={c["A"]: c["hand"]}); return p


def p_shock(c, t, T, arg=None):
    p = p_idle(c, t, T)
    p["dy"] = -28 * math.sin(math.pi * (t - 0.12) / 0.3) if 0.12 <= t <= 0.42 else 0.0
    p["sy"] = 1 - 0.06 * math.exp(-((t - 0.08) / 0.05) ** 2) - 0.07 * math.exp(-((t - 0.47) / 0.05) ** 2)
    e = _rp(t, 0.08, 0.35)
    if c["sv"]: p.update(_arms(c, 140 * e, 25 * e, 120 * e, 25 * e)); p["head"] += 5 * e
    else: p.update(_arms(c, 140 * e, 20 * e, 140 * e, 20 * e))
    hs = "fist" if t < 0.2 else "open"
    p.update(face="shock", blink=False, hands={c["A"]: hs, c["B"]: hs}); return p


def p_look_up(c, t, T, arg=None):
    p = p_idle(c, t, T); e = _rp(t, 0.1, 0.8)
    if c["sv"]: p["head"] += 18 * e; p["torso"] += 4 * e
    else: p["head"] += 3 * e
    return p


def p_turn(c, t, T, arg=None):
    p = p_idle(c, t, T); p["sx"] = 1 - 0.22 * math.exp(-((t - T / 2) / 0.07) ** 2); return p   # view swaps at T/2


def _seat(c, p, kind, e):
    """seated legs/hips blended by e: 'chair' (sofa/bench height) or 'floor' (cross-legged / kneeling on the floor)"""
    p.pop("dx", None)
    for s_, o in ((c["A"], c["oA"]), (c["B"], c["oB"])):
        if kind == "floor":
            if c["sv"]: p["leg_upper_" + s_] = 82 * e; p["leg_lower_" + s_] = -15 * e
            else:
                p["leg_upper_" + s_] = o * 4 * e; p["s:leg_upper_" + s_] = 1 - 0.55 * e; p["s:leg_lower_" + s_] = 1 - 0.85 * e   # kneel (seiza) seen from the front
        elif c["sv"]: p["leg_upper_" + s_] = 85 * e; p["leg_lower_" + s_] = -85 * e
        else: p["s:leg_upper_" + s_] = 1 - 0.6 * e
    drop = ((c["L"] - 45) if c["sv"] else 0.68 * c["L"]) if kind == "floor" else c["thigh"] * (1.0 if c["sv"] else 0.6)
    if kind == "chair" and c.get("seat_drop") is not None: drop = c["seat_drop"]   # day10: hip lands on the layout seat
    p["dy"] = p.get("dy", 0.0) * (1 - e) + drop * e; p["torso"] = p.get("torso", 0.0) - 4 * e
    return p


def p_sit(c, t, T, arg=None):
    """sit down over >= 12 frames (0.4 s; note timing via sit_dur), then a small settle bounce"""
    p = p_idle(c, t, T); d = max(0.4, c.get("sit_dur") or min(1.2, 0.5 * T)); e = _rp(t, 0, d)
    p = _seat(c, p, c.get("seat", "chair"), e); f = 1 - e
    if t > d: p["dy"] += 6 * math.exp(-(t - d) / 0.15) * math.sin(2 * math.pi * (t - d) / 0.3)
    p.update(_arms(c, 25 * e + 3 * f, 55 * e + 6 * f, 20 * e + 3 * f, 50 * e + 6 * f)); return p


# ---- day09 comic verbs: anticipation -> action -> follow-through -------------------------------
def _a0(c, nm, T): return c.get("ant") or min(ANT[nm], ANT_F[nm] * T)
def _spr(tau, per, dec): return math.exp(-max(0.0, tau) / dec) * math.cos(2 * math.pi * max(0.0, tau) / per)


def _bend(c, p, e):
    """knee bend by e (0..1); hips drop with it"""
    if c["sv"]:
        for s_ in ("f", "b"):
            p["leg_upper_" + s_] = p.get("leg_upper_" + s_, 0.0) + 40 * e; p["leg_lower_" + s_] = p.get("leg_lower_" + s_, 0.0) - 75 * e
        p["dy"] = p.get("dy", 0.0) + 0.2 * c["L"] * e
    else:
        for s_ in ("l", "r"):
            p["s:leg_upper_" + s_] = p.get("s:leg_upper_" + s_, 1.0) * (1 - 0.12 * e); p["s:leg_lower_" + s_] = p.get("s:leg_lower_" + s_, 1.0) * (1 - 0.08 * e)
        p["dy"] = p.get("dy", 0.0) + 0.1 * c["L"] * e


def p_jump(c, t, T, arg=None):
    p = p_idle(c, t, T); p.pop("dx", None); a0 = _a0(c, "jump", T); air = min(0.5, 0.35 * T); t1 = a0 + air; sv = c["sv"]
    if t < a0:   # crouch, squash, arms swing back
        e = _rp(t, 0, a0); _bend(c, p, 0.9 * e); p["sy"] = 1 - 0.08 * e; p["sx"] = 1 + 0.04 * e
        p.update(_arms(c, (-35 if sv else 12) * e, 30 * e, (-35 if sv else 12) * e, 30 * e)); p["torso"] -= (6 if sv else 0) * e
    elif t < t1:   # airborne parabola, stretch at take-off, arms up
        u = (t - a0) / air; p["dy"] = -0.38 * c["L"] * 4 * u * (1 - u); st = math.exp(-((u - 0.12) / 0.18) ** 2)
        p["sy"] = 1 + 0.12 * st; p["sx"] = 1 - 0.06 * st; p.update(_arms(c, 155, 15, 150, 15)); _bend(c, p, 0.5 * math.sin(math.pi * u) ** 2)
    else:   # landing squash, knees give, arms and head settle late
        tau = t - t1; e = max(0.0, _spr(tau, 0.5, 0.18)); _bend(c, p, 0.8 * e); p["sy"] = 1 - 0.1 * e; p["sx"] = 1 + 0.05 * e
        r = _rp(tau, 0.05, 0.45); p.update(_arms(c, 155 * (1 - r) + 3 * r, 15 * (1 - r) + 6 * r, 150 * (1 - r) + 3 * r, 15 * (1 - r) + 6 * r))
        p["head"] = p.get("head", 0.0) - 5 * _spr(tau - 0.07, 0.5, 0.2)
    p["blink"] = False; return p


def p_run(c, t, T, arg=None):
    """lean back (anticipation), run cycle that arrives at the csv x, brake with a 40 px slide + forward lean that springs back"""
    fd, sv = c.get("fd", 1), c["sv"]; k = 1.0 if sv else 0.3; a0 = _a0(c, "run", T)
    rd = max(0.4, min(2.0, T - a0 - 1.0)); D = 220.0 * rd
    if t < a0:
        e = _rp(t, 0, a0); p = p_idle(c, t, T); p["torso"] = p.get("torso", 0.0) + 10 * k * e; p["sy"] = 1 - 0.07 * e
        p.update(_arms(c, -30 * e, 60 * e, 30 * e, 60 * e)); _bend(c, p, 0.6 * e); p["dx"] = -fd * (D + 18 * e)
    elif t < a0 + rd:
        tau = t - a0; P = 0.4; p = _walk_pose(c, tau / P, 30.0, True, (2.0 / 30) / P); p["dx"] = -fd * D * (1 - tau / rd)
    else:
        tau = t - a0 - rd; p = p_idle(c, t, T); sp = _spr(tau, 0.7, 0.3)
        p["torso"] = p.get("torso", 0.0) - 15 * k * sp; p["head"] = p.get("head", 0.0) - 8 * k * _spr(tau - 0.07, 0.7, 0.3)
        p["dx"] = fd * (40.0 / max(c["S"], 1e-3)) * ease(min(1.0, tau / 0.25), "out")
        p["sy"] = 1 + 0.012 * math.sin(2 * math.pi * tau / 0.6) * min(1.0, tau); _bend(c, p, 0.4 * max(0.0, sp))
    p["blink"] = False; return p


def _fallen(c, p, u):
    if c["sv"]:
        p["rot"] = 72 * u; p["dy"] = (c["L"] - 20) * u; p["leg_upper_f"] = p.get("leg_upper_f", 0.0) + 20 * u
    else:
        p["dy"] = (c["L"] - 45) * u; p["rot"] = 8 * u
        for s_, o in ((c["A"], c["oA"]), (c["B"], c["oB"])):
            p["leg_upper_" + s_] = o * 55 * u; p["s:leg_upper_" + s_] = 1 - 0.35 * u; p["s:leg_lower_" + s_] = 1 - 0.2 * u
    return p


def p_fall(c, t, T, arg=None):
    p = p_idle(c, t, T); p.pop("dx", None); a0 = _a0(c, "fall", T); fdur = min(0.35, 0.25 * T); t1 = a0 + fdur
    if t < a0:   # windmill arms, teeter on the heels
        e = _rp(t, 0, a0); w = 2 * math.pi * t / 0.3
        p.update(_arms(c, (120 + 50 * math.sin(w)) * e, 20 * e, (120 + 50 * math.sin(w + 2)) * e, 20 * e))
        p["torso"] += (8 if c["sv"] else 3) * e; p["rot"] = 6 * e * math.sin(2 * math.pi * t / 0.25)
    elif t < t1:
        _fallen(c, p, ease((t - a0) / fdur, "in")); p.update(_arms(c, 150, 30, 150, 30))
    else:   # bounce on the floor, arms flop down late
        tau = t - t1; sp = _spr(tau, 0.35, 0.15); _fallen(c, p, 1.0); p["dy"] -= 18 * max(0.0, sp); p["rot"] += 6 * sp
        r = _rp(tau, 0.1, 0.6); p.update(_arms(c, 150 * (1 - r) + 60 * r, 30 * (1 - r) + 20 * r, 150 * (1 - r) + 60 * r, 30 * (1 - r) + 20 * r))
    p["blink"] = False; return p


def p_slip(c, t, T, arg=None):
    p = p_idle(c, t, T); p.pop("dx", None); a0 = _a0(c, "slip", T); air = min(0.4, 0.3 * T); t1 = a0 + air; sv = c["sv"]
    if t < a0:   # the front foot shoots forward, arms fly up
        e = _rp(t, 0, a0); p["leg_upper_" + c["A"]] = (35 if sv else c["oA"] * 18) * e
        p["torso"] += (10 if sv else 4) * e; p.update(_arms(c, 90 * e, 20 * e, 70 * e, 20 * e))
    elif t < t1:   # legs up, body tips back, lands sitting
        u = (t - a0) / air; h = math.sin(math.pi * u)
        if sv:
            p["rot"] = 50 * h
            for s_ in ("f", "b"): p["leg_upper_" + s_] = 70 * h
        else:
            for s_, o in ((c["A"], c["oA"]), (c["B"], c["oB"])): p["leg_upper_" + s_] = o * 35 * h
        p["dy"] = -0.18 * c["L"] * h; p.update(_arms(c, 160, 30, 150, 30)); q = ease(max(0.0, (u - 0.45) / 0.55), "in")
        if q > 0: p = _mix(p, _seat(c, dict(p), "floor", 1.0), q)
    else:
        tau = t - t1; sp = _spr(tau, 0.35, 0.15); p = _seat(c, p, "floor", 1.0); p["dy"] -= 15 * max(0.0, sp); p["rot"] = 6 * sp
        r = _rp(tau, 0.1, 0.7); p.update(_arms(c, 160 * (1 - r) + 20 * r, 30 * (1 - r) + 40 * r, 150 * (1 - r) + 20 * r, 30 * (1 - r) + 40 * r))
    p["blink"] = False; return p


def p_recoil(c, t, T, arg=None):
    p = p_idle(c, t, T); a0 = _a0(c, "recoil", T); fd = c.get("fd", 1); k = 1.0 if c["sv"] else 0.35
    if t < a0:
        e = _rp(t, 0, a0); p["torso"] -= 3 * k * e; p["sy"] = 1 - 0.03 * e
    else:   # snap back, arms up as a shield, head lags 2 frames, settles with overshoot
        tau = t - a0; m = (1 - math.exp(-tau / 0.04)) * (0.45 + 0.55 * _spr(tau, 0.6, 0.25))
        mh = (1 - math.exp(-max(0.0, tau - 0.07) / 0.04)) * (0.45 + 0.55 * _spr(tau - 0.07, 0.6, 0.25))
        p["torso"] += 16 * k * m; p["head"] = p.get("head", 0.0) + 12 * k * mh; p["dx"] = -fd * 14 * m; p["sy"] = 1 - 0.05 * m
        p.update(_arms(c, 110 * m, 70 * m, 95 * m, 80 * m)); _bend(c, p, 0.3 * m); p["hands"] = {c["A"]: "open", c["B"]: "open"}
    p["blink"] = False; return p


def p_facepalm(c, t, T, arg=None):
    p = p_idle(c, t, T); a0 = _a0(c, "facepalm", T); a1 = a0 + 0.3
    if t < a0: p["head"] += (4 if c["sv"] else 1.5) * _rp(t, 0, a0); return p
    e = _rp(t, a0, a1); tau = t - a1; sl = 0.0 if tau < 0 else min(1.0, tau / 1.5); hit = _spr(tau, 0.4, 0.15) if tau >= 0 else 0.0
    if c["sv"]: p.update(_arms(c, 40 * e, 125 * e - 15 * sl, 3, 6)); p["head"] -= 10 * e + 4 * hit
    else: p.update(_arms(c, -30 * e, -150 * e + 12 * sl, 3, 6)); p["sy"] -= 0.015 * e; p["head"] += 2 * hit
    p["hands"] = {c["A"]: "open"}; return p


def p_shake_head(c, t, T, arg=None):
    p = p_idle(c, t, T); a0 = _a0(c, "shake_head", T); amp = 7 if c["sv"] else 9
    if t < a0: p["head"] -= 4 * _rp(t, 0, a0); return p
    tau = t - a0; env = min(1.0, tau / 0.08) * math.exp(-max(0.0, tau - 0.9) / 0.35)
    p["head"] += amp * env * math.sin(2 * math.pi * tau / 0.32); p["torso"] -= 1.5 * env * math.sin(2 * math.pi * (tau - 0.07) / 0.32)
    return p


def p_sneak(c, t, T, arg=None):
    """tiptoe: crouched, hands up in front, slow small steps that arrive at the csv x"""
    fd = c.get("fd", 1); a0 = _a0(c, "sneak", T); P = 0.9; e = _rp(t, 0, a0); tau = max(0.0, t - a0); span = max(1e-6, T - a0)
    p = _walk_pose(c, tau / P, 14.0, False, (2.0 / 30) / P) if t >= a0 else p_idle(c, t, T)
    if c["sv"]: p["torso"] = p.get("torso", 0.0) - 12 * e; p.update(_arms(c, 55 * e, 85 * e, 40 * e, 95 * e))
    else: p.update(_arms(c, 20 * e, -100 * e, 20 * e, -100 * e))
    _bend(c, p, 0.35 * e); p["dx"] = -fd * 60.0 * span * (1 - tau / span); p["hands"] = {c["A"]: "open", c["B"]: "open"}
    return p


def p_stir(c, t, T, arg=None):
    """whisk in hand A beating on the music pulse (0.54 s, 0.27 s in short windows), other arm hugs the bowl"""
    p = p_idle(c, t, T); a0 = _a0(c, "stir", T); P = 0.54 if T >= 4 else 0.27
    env = _rp(t, 0, a0) * (1 - _rp(t, T - 0.3, T)); tau = max(0.0, t - a0); w = math.sin(2 * math.pi * tau / P)
    if c["sv"]: p.update(_arms(c, (25 + 8 * w) * env + 3 * (1 - env), (95 + 28 * w) * env + 6 * (1 - env), 15 * env + 3, 90 * env + 6))
    else: p.update(_arms(c, (-15 + 6 * w) * env, (-100 + 30 * w) * env, -10 * env, -60 * env))
    p["head"] += 2 * env * math.sin(2 * math.pi * (tau - 0.07) / P); p["hands"] = {c["A"]: "fist", c["B"]: "fist"}; return p


def p_give(c, t, T, prop):
    p = p_idle(c, t, T); m = 0.5 * T; h = HOLD_POSE.get(prop, (20, 95, "fist", 0.0))
    if t < m:
        u = _rp(t, 0.1 * T, m - 0.03 * T); ua, la, hs = h[0] + (REACH[0] - h[0]) * u, h[1] + (REACH[1] - h[1]) * u, h[2]
    else:
        u = _rp(t, m + 0.1 * T, 0.85 * T); ua, la, hs = REACH[0] * (1 - u) + 3 * u, REACH[1] * (1 - u) + 6 * u, "open"
    p.update(_arms(c, ua, la, 3, 6)); p["hands"] = {c["A"]: hs}; return p


def p_take(c, t, T, prop):
    p = p_idle(c, t, T); m = 0.5 * T; h = HOLD_POSE.get(prop, (20, 95, "fist", 0.0))
    if t < m:
        u = _rp(t, 0.15 * T, m - 0.02 * T); ua, la, hs = 3 + (REACH[0] - 3) * u, 6 + (REACH[1] - 6) * u, "open"
    else:
        u = _rp(t, m + 0.05 * T, 0.85 * T); ua, la, hs = REACH[0] + (h[0] - REACH[0]) * u, REACH[1] + (h[1] - REACH[1]) * u, h[2]
    p.update(_arms(c, ua, la, 3, 6)); p["hands"] = {c["A"]: hs}; return p


def p_umb(c, t, T, arg=None):
    """closed umbrella to the chest, then raised; the open umbrella replaces it at 0.55 T (pop)"""
    p = p_idle(c, t, T); u1, u2 = _rp(t, 0, 0.3 * T), _rp(t, 0.35 * T, 0.6 * T)
    p.update(_arms(c, 3 + 17 * u1 + 145 * u2, 6 + 84 * u1 - 105 * u2, 3, 6)); p["hands"] = {c["A"]: "fist"}; return p


_POSES = dict(idle=p_idle, talk=p_talk, point=p_point, wave=p_wave, bow=p_bow, laugh=p_laugh, shock=p_shock,
              look_up=p_look_up, turn_to=p_turn, sit=p_sit, give=p_give, take=p_take, umbrella_open=p_umb)


_POSES.update(jump=p_jump, run=p_run, fall=p_fall, slip=p_slip, recoil=p_recoil, facepalm=p_facepalm,
              shake_head=p_shake_head, sneak=p_sneak, stir=p_stir)


# ---- day10: low-gravity jump, kneel (one knee up), carry (arm hanging, props.json rot), trip and get up ----
def _mj_air(T): return max(0.9, min(1.5, 0.6 * T))
def _trip_ph(T):
    a = min(0.25, 0.15 * T); b = a + min(0.35, 0.18 * T); r0 = b + min(0.6, 0.22 * T); return a, b, r0, r0 + min(0.8, 0.3 * T)


def _knees(c, p, e, front_up=False):
    if not c["sv"]: return _seat(c, p, "floor", e)
    L, th = c["L"], c["thigh"]
    def bl(k, v): p[k] = p.get(k, 0.0) * (1 - e) + v * e
    if front_up: bl("leg_upper_f", 87); bl("leg_lower_f", -87)   # thigh ~horizontal, shin vertical: thigh and knee read from q34
    else: bl("leg_upper_f", -4); bl("leg_lower_f", -90)
    bl("leg_upper_b", -8); bl("leg_lower_b", -88)                  # back knee on the floor, shin flat behind
    p.pop("dx", None); p["dy"] = p.get("dy", 0.0) * (1 - e) + (L - th - 12) * e
    return p


def p_kneel(c, t, T, arg=None):
    p = p_idle(c, t, T); p.pop("dx", None); d = max(0.35, c.get("ant") or min(0.6, 0.35 * T)); e = _rp(t, 0, d)
    p = _knees(c, p, e, front_up=True)
    if t > d: p["dy"] += 4 * math.exp(-(t - d) / 0.15) * math.sin(2 * math.pi * (t - d) / 0.3)
    p["torso"] = p.get("torso", 0.0) - 9 * e; p["head"] = p.get("head", 0.0) - 6 * e
    f = 1 - e; p.update(_arms(c, 40 * e + 3 * f, 30 * e + 6 * f, 18 * e + 3 * f, 25 * e + 6 * f)); return p


def p_moon_jump(c, t, T, arg=None):
    """crouch, then a long slow arc (2-3x the normal air time) drifting forward, swimming arms, soft landing"""
    p = p_idle(c, t, T); p.pop("dx", None); a0 = _a0(c, "moon_jump", T); air = _mj_air(T); t1 = a0 + air; sv = c["sv"]; fd = c.get("fd", 1)
    D = 300.0 if sv else 0.0
    if t < a0:
        e = _rp(t, 0, a0); _bend(c, p, 0.8 * e); p["sy"] = 1 - 0.07 * e; p["sx"] = 1 + 0.035 * e; p["dx"] = -fd * D / 2
        p.update(_arms(c, (-30 if sv else 15) * e, 25 * e, (-30 if sv else 15) * e, 25 * e)); p["torso"] -= (5 if sv else 0) * e
    elif t < t1:
        u = (t - a0) / air; p["dy"] = -0.95 * c["L"] * 4 * u * (1 - u); p["dx"] = -fd * D / 2 + fd * D * u
        st = math.exp(-((u - 0.08) / 0.12) ** 2); p["sy"] = 1 + 0.08 * st; p["sx"] = 1 - 0.04 * st; sw = math.sin(2 * math.pi * u)
        p.update(_arms(c, 110 + 25 * sw, 20 + 15 * sw, 95 - 25 * sw, 25)); _bend(c, p, 0.35 + 0.25 * math.sin(math.pi * u))
        if sv: p["leg_upper_f"] = p.get("leg_upper_f", 0.0) + 18 * math.sin(math.pi * u); p["leg_upper_b"] = p.get("leg_upper_b", 0.0) - 14 * math.sin(math.pi * u)
        p["torso"] = p.get("torso", 0.0) + 4 * math.sin(math.pi * u)
    else:
        tau = t - t1; e = max(0.0, _spr(tau, 0.9, 0.35)); _bend(c, p, 0.6 * e); p["sy"] = 1 - 0.06 * e; p["sx"] = 1 + 0.03 * e; p["dx"] = fd * D / 2
        r = _rp(tau, 0.05, 0.8); p.update(_arms(c, 95 * (1 - r) + 3 * r, 25 * (1 - r) + 6 * r, 95 * (1 - r) + 3 * r, 25 * (1 - r) + 6 * r))
        p["head"] = p.get("head", 0.0) - 4 * _spr(tau - 0.1, 0.9, 0.35)
    p["blink"] = False; return p


def p_carry(c, t, T, arg=None):
    p = p_idle(c, t, T); p.update(_arms(c, 8, 4, 4, 8) if c["sv"] else _arms(c, 6, -4, 3, 6))
    p["hands"] = {c["A"]: "fist"}; return p


def p_trip(c, t, T, arg=None):
    p = p_idle(c, t, T); p.pop("dx", None); a, b, r0, r1 = _trip_ph(T); sv = c["sv"]; fd = c.get("fd", 1); k = 1.0 if sv else 0.0
    if t < a:   # the toe catches: pitch forward, arms fly up
        u = _rp(t, 0, a); p["rot"] = -16 * u * k
        if sv: p["leg_upper_b"] = -25 * u; p["leg_lower_b"] = -45 * u; p["leg_upper_f"] = 30 * u
        p.update(_arms(c, 120 * u, 25 * u, 100 * u, 30 * u)); p["face"] = "shock"
    elif t < r1:   # down on the knees (hands forward), a beat, then up again
        uf = _rp(t, a, b); u = uf if t < r0 else 1 - _rp(t, r0, r1); p = _knees(c, p, u)
        p["rot"] = (-16 * (1 - uf) - 22 * uf if t < r0 else -22 * u) * k; p["dx"] = fd * 40 * uf
        p.update(_arms(c, 70 * u + 3 * (1 - u), 10 * u + 6 * (1 - u), 60 * u + 3 * (1 - u), 10 * u + 6 * (1 - u)))
        if t < r0: p["face"] = "shock"
    else:
        tau = t - r1; p["torso"] = p.get("torso", 0.0) - 6 * _spr(tau, 0.6, 0.25); p["dx"] = fd * 40
    p["blink"] = False; return p


_POSES.update(moon_jump=p_moon_jump, kneel=p_kneel, carry=p_carry, trip=p_trip)


def _pose(nm, arg, c, tau, T, plan):
    if nm.startswith("walk_"): return p_walk(c, tau, T, plan)
    return _POSES.get(nm, p_idle)(c, tau, T, arg)


def _hold(c, p, prop):
    h = HOLD_POSE.get(prop)
    if not h: return p
    if not c["sv"] and prop in TWO_HANDS:   # front/back: both hands in front of the waist
        p.update(_arms(c, -10, -55, -10, -55)); p["hands"] = dict(p.get("hands") or {}, **{c["A"]: h[2], c["B"]: h[2]})
    else:
        p["arm_upper_" + c["A"]] = c["oA"] * h[0]; p["arm_lower_" + c["A"]] = c["oA"] * h[1]
        p["hands"] = dict(p.get("hands") or {}, **{c["A"]: h[2]})
    p.pop("hand_" + c["A"], None); return p


def act(actions, dur, *, char, x, floor_y, S, h2f, view="side", thigh=175.0, stage=(0.0, 1920.0), partner_x=None,
        base_face="calm", hand="open", gait=1.0, z=0, kfps=15, views=("side", "q34", "front", "back"),
        place_dir=-1, flip=None, anchors=None, seated=None, seat="chair", face_t0=0.0, sit_dur=None, seat_drop=None):
    """actions 'a+b' (hold:<prop> = held for the whole shot). x = csv x (arrival for walk_in, start for walk_out),
    feet on floor_y, S = absolute scale, h2f = hip pivot -> sole at scale 1, stage = visible world x range."""
    toks = [a.strip() for a in (actions.split("+") if isinstance(actions, str) else actions) if a and a.strip()]
    holds = [a.split(":", 1)[1] for a in toks if a.startswith("hold:")]
    seq = [a for a in toks if not a.startswith("hold:")] or ["idle"]
    anchors = dict(anchors or {})   # day09: {index: (start, anticipation s or None)} from the note
    if 0 in anchors and anchors[0][0] > 0.25: seq = ["idle"] + seq; anchors = {i + 1: v for i, v in anchors.items()}
    W = act_windows(seq, dur, {i: v[0] for i, v in anchors.items()}); L = h2f - 26.0
    antd = [anchors.get(i, (0, None))[1] for i in range(len(seq))]
    seat_at, cur_seat = [], seated
    for a_, _, _ in W:
        nm_ = a_.split(":")[0]
        if nm_ in ("jump", "run", "sneak", "moon_jump", "trip") or nm_.startswith("walk_"): cur_seat = None
        seat_at.append(None if nm_ in ("sit", "fall", "slip", "jump", "run", "sneak", "kneel", "moon_jump", "trip") else cur_seat)
        if nm_ == "sit": cur_seat = seat
        if nm_ in ("fall", "slip"): cur_seat = "floor"
    ps = 0 if partner_x is None else (1 if partner_x > x else -1)
    fixv = lambda v: v if v in views else ("q34" if "q34" in views else views[0])
    view = fixv(view)
    if flip is None: flip = (ps < 0) if ps else (x > 960)
    # walk plans: stride = 4 L S sin(A) per cycle, so cadence/amplitude follow the ground speed (no foot slide)
    margin = 230 * S + 40; plans, xs, xc = [], [], x
    for a, t0, t1 in W:
        nm, T = a.split(":")[0], t1 - t0
        if not nm.startswith("walk_"): plans.append(None); xs.append(xc); continue
        run = gait > 1.4
        if nm == "walk_in_r": x0, x1, d, tw = stage[1] + margin, x, -1, 0.85 * T
        elif nm == "walk_in_l": x0, x1, d, tw = stage[0] - margin, x, 1, 0.85 * T
        elif nm == "walk_out_l": x0, x1, d, tw = xc, stage[0] - margin, -1, T
        elif nm == "walk_out_r": x0, x1, d, tw = xc, stage[1] + margin, 1, T
        else: x0, x1, d, tw = xc, xc, place_dir, T
        v, Lw, P = abs(x1 - x0) / max(tw, 1e-6), L * S, 1.05 / gait
        if v < 1e-6: A = min(34.0, 22.0 * gait ** 0.5)
        else:
            s = v * P / (4 * Lw)
            if s > 0.5: P = max(0.5 if run else 0.7, 2 * Lw / v); s = v * P / (4 * Lw)
            if s < 0.2: P = min(1.4, 0.8 * Lw / v); s = v * P / (4 * Lw)
            A = max(8.0, min(34.0, math.degrees(math.asin(min(1.0, s)))))
        plans.append(dict(x0=x0, x1=x1, tw=tw, P=P, A=A, run=run, d=d)); xs.append(x0); xc = x1
    # view / facing events
    view0, flip0 = view, flip
    if plans[0]: flip0 = plans[0]["d"] < 0
    if seq[0].startswith("turn_to:"):
        tv = fixv(seq[0].split(":", 1)[1])
        if tv == view0: view0 = "q34" if tv != "q34" and "q34" in views else "side"
        if ps: flip0 = ps > 0          # starts facing away from the partner
    if view0 not in SIDE_VIEWS: flip0 = False
    ev, cv, cf = [(0.0, view0, flip0)], view0, flip0
    for i, (a, t0, t1) in enumerate(W):
        nm, _, arg = a.partition(":")
        if plans[i] and cv in SIDE_VIEWS and (plans[i]["d"] < 0) != cf:
            cf = plans[i]["d"] < 0; ev.append((t0, cv, cf))
        if nm == "turn_to":
            tv = fixv(arg); nf = ((ps < 0) if ps else (not cf)) if tv in SIDE_VIEWS else False
            cv, cf = tv, nf; ev.append((t0 + 0.5 * (t1 - t0), cv, cf))
    state = lambda t: [(v, f) for tt, v, f in ev if tt <= t + 1e-9][-1]
    hev = [(0.0, holds[0] if holds else None)]
    for a, t0, t1 in W:
        nm, _, arg = a.partition(":"); T = t1 - t0
        if nm == "give": hev += [(t0, arg), (t0 + 0.5 * T, None)]
        elif nm == "take": hev += [(t0 + 0.5 * T, arg)]
        elif nm == "umbrella_open": hev += [(t0, "umbrella_closed"), (t0 + 0.55 * T, "umbrella_open")]
        elif nm == "stir": hev += [(t0, "whisk"), (t1, holds[0] if holds else None)]
        elif nm == "carry": hev += [(t0, arg)]
    hold_at = lambda t: [h for tt, h in hev if tt <= t + 1e-9][-1]
    def ctx_at(t):
        v, f = state(t); return _ctx(v, ps, L=L, S=S, thigh=thigh, hand=hand, gait=gait, fd=-1 if f else 1, seat=seat, sit_dur=sit_dur, seat_drop=seat_drop)
    def posef(j, c, tau, T):
        nm_, _, arg_ = W[j][0].partition(":")
        if antd[j]: c = dict(c, ant=antd[j])
        p_ = _pose(nm_, arg_, c, tau, T, plans[j])
        return _seat(c, p_, seat_at[j], 1.0) if seat_at[j] else p_
    keys, tk, talk, last_face, last_sw, ton = [], [], [], None, None, None
    blinks = [1.2 + 3.3 * i + 0.6 * math.sin(2.1 * i) for i in range(int(dur / 3.3) + 2)]
    N = max(1, int(round(dur * kfps)))
    for k in range(N + 1):
        t = min(dur, k / kfps)
        i = next((j for j, w in enumerate(W) if t < w[2]), len(W) - 1)
        a, t0, t1 = W[i]; nm, _, arg = a.partition(":"); T, tau = t1 - t0, t - t0
        c = ctx_at(t); p = posef(i, c, tau, T)
        if i > 0 and tau < 0.35:   # cross-fade from the previous action's last pose
            a2, s0, s1 = W[i - 1]; c2 = ctx_at(max(0.0, t0 - 1e-4))
            if c2["view"] == c["view"]:
                xx = p.get("x"); p = _mix(posef(i - 1, c2, s1 - s0, s1 - s0), p, _rp(tau, 0, 0.35))
                if xx is None: p.pop("x", None)
        hp = hold_at(t)
        if hp and nm not in ("give", "take", "umbrella_open", "stir", "carry"): p = _hold(c, p, hp)
        xa = p["x"] if "x" in p else xs[i]
        parts = ["torso", "head"] + [f"{n}_{s}" for n in ("arm_upper", "arm_lower", "hand", "leg_upper", "leg_lower") for s in (c["A"], c["B"])]
        pose = {n: round(DES(p.get(n, 0.0)), 2) for n in parts}
        for n in parts[2:]:
            if not n.startswith("hand"): pose["s:" + n] = round(p.get("s:" + n, 1.0), 4)
        keys.append({"t": round(t, 4), "ease": "linear", "x": round(xa + p.get("dx", 0.0) * S, 2),
                     "y": round(floor_y - h2f * S + p.get("dy", 0.0) * S, 2), "scale": round(S, 5),
                     "sx": round(p.get("sx", 1.0), 4), "sy": round(p.get("sy", 1.0), 4), "rot": round(p.get("rot", 0.0), 3), "pose": pose})
        comic = base_face in COMIC_FACES   # day09: a comic face from the csv wins over pose faces from face_t0 on
        if t >= face_t0 - 1e-9: fc = base_face if comic else (p.get("face") or base_face or "calm")
        else: fc = "calm" if comic and p.get("face") == "shock" else (p.get("face") or "calm")
        if p.get("blink") and fc in ("calm", "smile") and any(0 <= t - b < 0.1 for b in blinks): fc = "blink"
        if fc != last_face: tk.append({"t": round(t, 4), "face": fc}); last_face = fc
        hs = p.get("hands") or {}
        sw = {f"hand_{s}": f"hand_{s}_{hs.get(s, 'open')}.png" for s in (c["A"], c["B"])}
        if sw != last_sw: tk.append({"t": round(t, 4), "swap": sw}); last_sw = sw
        if p.get("talk") and ton is None: ton = t
        if not p.get("talk") and ton is not None: talk.append([round(ton, 3), round(t, 3)]); ton = None
    if ton is not None: talk.append([round(ton, 3), dur + 1])
    tk += [{"t": round(tt, 4), "view": v, "flip": f} for tt, v, f in ev[1:]]
    att = []
    for j, (tt, h) in enumerate(hev):
        end = hev[j + 1][0] if j + 1 < len(hev) else dur
        if h and end - tt > 1e-6:
            c = ctx_at(tt + 1e-3)
            att.append({"prop": h, "t0": round(tt, 4), "t1": round(end, 4), "hand": "hand_" + c["A"],
                        "rot": HOLD_POSE.get(h, (0, 0, "fist", 0.0))[3], "pop": h == "umbrella_open" and tt > 0})
    sit = None
    for i, (a, t0, t1) in enumerate(W):
        nm, _, arg = a.partition(":")
        if nm == "take":
            m = t0 + 0.5 * (t1 - t0); c = ctx_at(m)
            att.append({"prop": arg, "t0": 0.0, "t1": round(m, 4), "hand": "hand_" + c["A"],
                        "rot": HOLD_POSE.get(arg, (0, 0, "fist", 0.0))[3], "pickup": round(m, 4)})
        if nm == "sit":
            v, f = state(t0); sit = {"t": t0, "x": xs[i], "flip": f, "view": v}
    actor = {"char": char, "view": view0, "flip": flip0, "z": z, "keys": keys + tk}
    if talk: actor["talk"] = talk
    beats, hits = [], []   # take-off / impact moments of comic verbs (for smear, speedlines, impact fx)
    for j, (a_, t0, t1) in enumerate(W):
        nm_ = a_.split(":")[0]; T_ = t1 - t0
        if nm_ not in ANT: continue
        a0 = antd[j] or min(ANT[nm_], ANT_F[nm_] * T_); beats.append((nm_, round(t0 + a0, 3)))
        if nm_ == "jump": hits.append(round(t0 + a0 + min(0.5, 0.35 * T_), 3))
        elif nm_ == "fall": hits.append(round(t0 + a0 + min(0.35, 0.25 * T_), 3))
        elif nm_ == "slip": hits.append(round(t0 + a0 + min(0.4, 0.3 * T_), 3))
        elif nm_ == "recoil": hits.append(round(t0 + a0, 3))
        elif nm_ == "moon_jump": hits.append(round(t0 + a0 + _mj_air(T_), 3))
        elif nm_ == "trip": hits += [round(t0 + _trip_ph(T_)[0], 3), round(t0 + _trip_ph(T_)[1], 3)]
    return {"actor": actor, "attach": att, "sit": sit, "windows": W, "beats": beats, "hits": hits}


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
