#!/usr/bin/env python3
"""make_shots.py - day07 motion: shots.csv + plates/layout.json + props/props.json -> shNN.json -> media/shNN.mp4
(1920x1080, 30 fps, frames = round(dur*30)). Renderer + action library: video-team/pipeline/anim.py (act()).
  python3 make_shots.py                      # build + render every shot on 4 cores
  python3 make_shots.py --only sh05,sh29     # some shots
  python3 make_shots.py --still DIR          # mid-frame stills + DIR/sheet.png (quick check, no video)
  python3 make_shots.py --sheet OUT.png      # contact sheet from the rendered mp4 files (mid frame of each)
Rules: actor scale = char_h(plate) / height(char) * csv scale, feet on floor_y; camera zoom;pan;rot(dutch) + slow
push-in; street_dolly = animated plate sequence; closeup:<name> = full image (variant by face/action), no actor,
ken-burns + shake (shock) / zoom pulse (laugh); post fx: rain, steam, glow, petals, speedlines, flash, fade_in/out, text.
"""
import argparse, csv, io, json, math, subprocess, sys, time, traceback
from multiprocessing import Pool
from pathlib import Path
import numpy as np
from PIL import Image, ImageDraw, ImageEnhance, ImageFilter

HERE = Path(__file__).resolve().parent
DAY = HERE.parents[1]
sys.path.insert(0, str(DAY.parents[1] / "pipeline"))
import anim

DES = getattr(anim, "DES7", anim.DES)
MED, FPS, W, H = DAY / "media", 30, 1920, 1080
CH = MED / "chars"
H_CHAR = {"hana": 696, "kaito": 721}; H2F = {"hana": 379, "kaito": 407}; THIGH = {"hana": 175, "kaito": 190}
LAYOUT = json.loads((MED / "plates/layout.json").read_text())
PROPS = json.loads((MED / "props/props.json").read_text())
ROWS = {r["id"]: r for r in csv.DictReader(open(DAY / "shots.csv", encoding="utf-8"))}
DOLLY = sorted((MED / "plates/street_dolly").glob("*.png"))
RAIN = {"sh25": [[0, 0.15], [6, 0.5]], "sh26": [[0, 1.0], [5.5, 1.4]], "sh35": [[0, 1.0], [5.0, 0.3], [6.0, 0.0]]}
TEXT_T = {"sh01": (2.0, 7.0), "sh44": (4.0, 1e9)}
MIN_PX = 80.0   # minimum on-screen height (px) of a character
ORDER = {"grade": 0, "shadow": 1, "glow": 2, "steam": 3, "petals": 4, "rain": 5, "speedlines": 6, "text": 7, "flash": 8, "fade_in": 9, "fade_out": 9}


def _cl(v): return max(0.0, min(1.0, v))


def parse_cam(s):
    d = {"zoom": 1.0, "pan": 0.0, "rot": 0.0}
    for kv in (s or "").split(";"):
        if "=" in kv: k, v = kv.split("=", 1); d[k.strip()] = float(v)
    return d


def parse_actor(s):
    head, *kv = s.strip().split(":"); name, _, view = head.partition("@")
    d = {"char": name.strip(), "view": view.strip() or "side", "x": 960.0, "scale": 1.0}
    for q in kv:
        if "=" in q: k, v = q.split("=", 1); d[k.strip()] = float(v)
    return d


def plate_cam(cam, dur, focus_x, aim_y):
    z0 = max(cam["zoom"], 1.0); pan = cam["pan"]
    if pan: z0 = max(z0, W / (W - abs(pan)))
    z1 = z0 * (1.06 if dur >= 6.5 else 1.035 if dur >= 5 else 1.015)      # slow push-in: long shots never sit still
    c0 = 960.0 if focus_x is None or z0 < 1.15 else 0.4 * 960 + 0.6 * focus_x
    lo, hi = 960 / z0 + abs(pan) / 2, W - 960 / z0 - abs(pan) / 2
    c0 = min(max(c0, lo), hi) if lo <= hi else 960.0
    cy = 540.0 if aim_y is None else aim_y
    k0 = {"t": 0, "x": round(c0 - pan / 2 - 960, 2), "y": round(cy, 2), "zoom": round(z0, 4)}
    k1 = {"t": dur, "x": round(c0 + pan / 2 - 960, 2), "y": round(cy, 2), "zoom": round(z1, 4), "ease": "io"}
    if cam["rot"]: k0["rot"] = k1["rot"] = cam["rot"]
    return [k0, k1]


def visible(cam):
    xs = []
    for k in cam:
        z = k.get("zoom", 1.0); cx = min(max(k["x"] + 960, 960 / z), W - 960 / z); xs += [cx - 960 / z, cx + 960 / z]
    return (min(xs), max(xs))


def close_cam(wh, cam, dur, pulse):
    w, h = wh; zc = max(W / w, H / h) * max(1.0, cam["zoom"]); keys = []
    for k in range(int(round(dur * 30)) + 1):
        t = k / 30; u = anim.ease(t / dur)
        kk = {"t": round(t, 4), "ease": "linear", "x": round(w / 2 - 960 + 16 * (u - 0.5), 2), "y": round(h / 2 - 8 * (u - 0.5), 2),
              "zoom": round(zc * (1 + 0.05 * u + pulse(t)), 5)}
        if cam["rot"]: kk["rot"] = cam["rot"]
        keys.append(kk)
    return keys


def close_img(name, face, act, note):
    cand = []
    if name.startswith("kaito_face"):
        if act in ("laugh", "shock", "talk", "smile"): cand.append(f"kaito_face_{act}")
        if face and face != "calm": cand.append(f"kaito_face_{face}")
    if name == "hana_hand":
        if act == "point": cand.append("hana_hand_point")
        if "fist" in note: cand.append("hana_hand_fist")
    for c in cand + [name]:
        if (MED / "closeups" / f"{c}.png").exists(): return f"media/closeups/{c}.png"
    raise FileNotFoundError(name)


def dolly_dir():
    """facing for walk_place on the dolly plate: content moving right = camera going left = walk left (-1)"""
    if len(DOLLY) < 21: return -1
    g = lambda p: np.asarray(Image.open(p).convert("L").resize((480, 270)), np.float32)
    a, b = g(DOLLY[0]), g(DOLLY[20]); ra, rb = a.mean(0) - a.mean(), b.mean(0) - b.mean()
    best = max(range(-80, 81), key=lambda s: float(np.dot(np.roll(ra, s)[90:-90], rb[90:-90])))
    return -1 if best >= 0 else 1


def make_blinks():
    """head_blink.png = calm face with the closed eyes of head_laugh (upper diff cluster only, mouth stays calm)"""
    for d in sorted(CH.glob("*/*")):
        c, l, o = d / "head_calm.png", d / "head_laugh.png", d / "head_blink.png"
        if o.exists() or not (c.exists() and l.exists()): continue
        A = np.asarray(Image.open(c).convert("RGBA")).astype(int); B = np.asarray(Image.open(l).convert("RGBA")).astype(int)
        if A.shape != B.shape: continue
        diff = np.abs(A - B).sum(2) > 60; rows = np.nonzero(diff.any(1))[0]
        if len(rows) < 4: continue
        gaps = np.diff(rows); i = int(np.argmax(gaps))
        if gaps[i] < 3: continue
        ys = (rows[i] + rows[i + 1]) // 2; C = A.copy()
        C[:ys] = np.where(diff[:ys, :, None], B[:ys], A[:ys])
        Image.fromarray(C.astype(np.uint8)).save(o); print("blink", o.relative_to(MED), "split y", ys)


def make_chair():
    p = HERE / "chair.png"
    if p.exists(): return
    im = Image.new("RGBA", (280, 430), (0, 0, 0, 0)); d = ImageDraw.Draw(im)
    wood, dark, seat = (128, 86, 52, 255), (86, 56, 34, 255), 430 - 163
    d.rounded_rectangle([18, 30, 44, seat + 12], 7, fill=dark); d.rounded_rectangle([12, 30, 50, 120], 9, fill=wood)
    d.rounded_rectangle([30, seat + 14, 46, 430], 4, fill=dark); d.rounded_rectangle([236, seat + 14, 252, 430], 4, fill=dark)
    d.rounded_rectangle([14, seat, 266, seat + 20], 6, fill=wood); im.save(p)


def hand_xy(actor, at, t):
    ch = actor.cur(t)[0]
    part = at["hand"] if at["hand"] in ch.parts else next(n for n in ch.parts if n.startswith("hand"))
    return actor.point(t, part, 0.45)


def prop_actor(shot, i, at, S_, z, dur, floor, frm=None):
    act = shot.actors[i]; pr = PROPS[at["prop"]]; rot = DES(at["rot"])
    if "pickup" in at:   # waits on the ground where the hand will grab it
        x, _ = hand_xy(act, at, at["pickup"]); gy = pr["grip"][1]
        below = gy if abs(at["rot"]) > 90 else pr["size"][1] - gy
        keys = [{"t": 0, "x": round(x, 2), "y": round(floor - below * S_, 2), "rot": rot, "sx": S_, "sy": S_}]
    else:
        keys, n = [], max(1, int(round((at["t1"] - at["t0"]) * 15)))
        for k in range(n + 1):
            t = min(at["t1"] - 1e-3, at["t0"] + k / 15); x, y = hand_xy(act, at, t); m = 1.0
            if at.get("pop"): m = 0.5 + 0.5 * anim.ease(min(1.0, (t - at["t0"]) / 0.25), "out")
            if frm is not None:
                u = anim.ease(min(1.0, (t - at["t0"]) / 0.35)); x, y = frm[0] + (x - frm[0]) * u, frm[1] + (y - frm[1]) * u
            keys.append({"t": round(t, 4), "ease": "linear", "x": round(x, 2), "y": round(y, 2), "rot": rot,
                         "sx": round(S_ * m, 4), "sy": round(S_ * m, 4)})
    return {"image": f"media/props/{pr['file']}", "pivot": pr["grip"], "origin": "pivot", "z": z + 5, "prop": at["prop"],
            "t0": at["t0"], "t1": at["t1"] if at["t1"] < dur - 1e-6 else 1e9, "flip": bool(act.cur(at["t0"] + 1e-3)[1]), "keys": keys}


def glow_fx(plate, close):
    if close: return {"type": "glow", "c": [0.5, -0.1], "rad": 1.0, "col": [255, 236, 200], "strength": 0.32}
    if plate == "cafe": return {"type": "glow", "c": [0.88, 0.18], "rad": 1.1, "col": [255, 150, 70], "strength": 0.32}
    return {"type": "glow", "c": [0.72, 0.12], "rad": 1.0, "col": [255, 190, 120], "strength": 0.26}


def steam_fx(spec, close, wh):
    w, h = wh
    if close:
        pts = [[0.3 * w, 0.62 * h], [0.55 * w, 0.58 * h], [0.78 * w, 0.63 * h]] if "bakery" in spec["bg_image"] else [[0.5 * w, 0.45 * h]]
        return {"type": "steam", "origins": pts, "sc": 2.4}
    for a in spec["actors"]:
        if a.get("prop") == "coffee_cup":
            s_ = a["keys"][0]["sx"]; o = -1 if a.get("flip") else 1
            return {"type": "steam", "track": [[k["t"], k["x"] - o * 40 * s_, k["y"] - 40 * s_] for k in a["keys"]], "sc": s_ * 1.4}
    return None


def build(row):
    sid, dur, note = row["id"], float(row["dur"]), row.get("note") or ""
    plate, cam = row["plate"], parse_cam(row["camera"])
    acts = [parse_actor(a) for a in (row["actors"] or "").split("|") if a.strip()]
    actions = (row["action"] or "").split("|"); faces = (row["face"] or "").split("|")
    fxs = [f.strip() for f in (row["fx"] or "").split("+") if f.strip()]
    spec = {"size": [W, H], "fps": FPS, "duration": dur, "actors": [], "fx": [], "post_fx": []}
    post, close = spec["post_fx"], plate.startswith("closeup:")
    Ss, results, img_wh, floor = [], [], (W, H), H
    if close:
        name = plate.split(":", 1)[1]
        seq = [q for q in (actions[0] if actions else "").split("+") if q and not q.startswith("hold:")] or ["idle"]
        win = anim.act_windows(seq, dur); face = faces[0].strip() if faces else ""
        sw = [[round(t0, 4), close_img(name, face, q.split(":")[0], note)] for q, t0, t1 in win]
        spec["bg_image"] = sw[0][1]
        if len({p for _, p in sw}) > 1: spec["bg_switch"] = sw
        img_wh = Image.open(DAY / sw[0][1]).size
        def pulse(t):
            v = 0.0
            for q, t0, t1 in win:
                tau = t - t0
                if q.startswith("laugh") and 0 <= tau <= t1 - t0: v += 0.012 * abs(math.sin(2 * math.pi * tau / 0.38))
                if q.startswith("shock") and tau >= 0: v += 0.05 * math.exp(-tau / 0.18)
            return v
        spec["camera"] = close_cam(img_wh, cam, dur, pulse)
        for q, t0, t1 in win:
            if q.startswith("shock"): spec["fx"].append({"type": "shake", "t": round(t0 + 0.03, 3), "dur": 0.5, "amp": 16})
    else:
        lay = LAYOUT.get(plate) or LAYOUT["street_eye"]
        if plate == "street_dolly":
            fr = [str(p.relative_to(DAY)) for p in DOLLY]; spec["bg_image"] = fr[0]; spec["bg_seq"] = {"frames": fr}
        else: spec["bg_image"] = f"media/plates/{plate}.png"
        floor, chh = lay["floor_y"], lay["char_h"]
        Ss = [max(chh * a["scale"], MIN_PX) / H_CHAR[a["char"]] for a in acts]   # floor: street_high figures stay readable
        focus = float(np.mean([a["x"] for a in acts])) if acts else None
        aim = floor - 0.55 * max(H_CHAR[a["char"]] * s_ for a, s_ in zip(acts, Ss)) if acts and cam["zoom"] >= 1.15 else None
        spec["camera"] = plate_cam(cam, dur, focus, aim); stage = visible(spec["camera"])
        pdir = dolly_dir() if plate == "street_dolly" else -1
        for i, a in enumerate(acts):
            nm = a["char"]; views = tuple(v for v in ("side", "q34", "front", "back") if (CH / nm / v / "rig.json").exists())
            other = [b["x"] for j, b in enumerate(acts) if j != i]
            act_s = actions[i].strip() if i < len(actions) and actions[i].strip() else "idle"
            if "تحت المظلة" in note and nm == "hana" and "umbrella" not in act_s: act_s += "+hold:umbrella_open"
            hand = "fist" if "fist" in note and ("laugh" in act_s or len(acts) == 1) else "open"
            bf = faces[i].strip() if i < len(faces) and faces[i].strip() else "calm"
            r = anim.act(act_s, dur, char=nm, view=a["view"], x=a["x"], floor_y=floor, S=Ss[i], h2f=H2F[nm], thigh=THIGH[nm],
                         stage=stage, partner_x=other[0] if other else None, base_face=bf, hand=hand,
                         gait=1.9 if "يركض" in note else 1.0, z=round(10 + 10 * Ss[i] + i, 3), views=views, place_dir=pdir)
            if a["view"] not in views: print(f"{sid}: {nm} has no {a['view']} view -> {r['actor']['view']}")
            results.append(r); spec["actors"].append(r["actor"])
            for q, t0, t1 in r["windows"]:
                if q.startswith("shock"): spec["fx"].append({"type": "shake", "t": round(t0 + 0.4, 3), "dur": 0.35, "amp": 6})
    att = [(i, q) for i, r in enumerate(results) for q in r["attach"]]
    sits = [(i, r["sit"]) for i, r in enumerate(results) if r["sit"]]
    if att or sits:   # props in hands + chairs: forward kinematics through a throw-away Shot
        tmp = Shot7(dict(spec, post_fx=[], bg_seq=None))
        for i, q in att:
            if "pickup" in q and any(b["prop"] == q["prop"] and j != i and "pickup" not in b for j, b in att): continue
            frm = None
            for j, b in att:
                if j != i and b["prop"] == q["prop"] and "pickup" not in b and q["t0"] > 0 and abs(b["t1"] - q["t0"]) < 1e-3:
                    frm = hand_xy(tmp.actors[j], b, b["t1"] - 1e-3)
            if frm is None and q["t0"] > 0 and any(b is not q and b["prop"] == q["prop"] and "pickup" in b for j, b in att if j == i):
                pa = prop_actor(tmp, i, next(b for j, b in att if j == i and b["prop"] == q["prop"] and "pickup" in b), Ss[i], 0, dur, floor)
                frm = (pa["keys"][0]["x"], pa["keys"][0]["y"])
            spec["actors"].append(prop_actor(tmp, i, q, Ss[i], results[i]["actor"]["z"], dur, floor, frm))
        for i, st in sits:
            nm = acts[i]["char"]; ratio = (H2F[nm] - 26 - THIGH[nm] - 15) / 163.0
            spec["actors"].append({"image": "media/shots/chair.png", "pivot": [80, 430], "origin": "pivot", "z": results[i]["actor"]["z"] - 5,
                                   "flip": bool(st["flip"]), "keys": [{"t": 0, "x": round(st["x"], 2), "y": floor, "sx": round(Ss[i], 4), "sy": round(Ss[i] * ratio, 4)}]})
    for f in fxs:
        if f == "rain":
            dn = RAIN.get(sid, [[0, 1.0]])
            post += [{"type": "grade", "mul": [0.82, 0.87, 0.97], "dens": dn}, {"type": "rain", "dens": dn, "n": 520, "seed": 3}]
        elif f == "glow": post.append(glow_fx(plate, close))
        elif f == "steam":
            st = steam_fx(spec, close, img_wh)
            if st: post.append(st)
            else: print(f"{sid}: steam skipped (no cup in shot)")
        elif f == "petals": post.append({"type": "petals", "n": 22 if close else 60, "sc": 3.0 if close else 1.0, "seed": 5})
        elif f == "speedlines": post.append({"type": "speedlines", "n": 34, "seed": 9})
        elif f in ("fade_in", "fade_out"): post.append({"type": f, "dur": 1.2 if f == "fade_in" else 2.2})
        elif f == "flash": post.append({"type": "flash", "t": 0.0})
        elif f == "shake": spec["fx"].append({"type": "shake", "t": 0.2, "dur": 0.6, "amp": 12})
        else: print(f"{sid}: unknown fx {f}")
    if "ظل سحابة" in note: post.append({"type": "shadow"})
    if (row.get("text") or "").strip():
        t0, t1 = TEXT_T.get(sid, (0.8, dur - 0.8))
        post.append({"type": "text", "text": row["text"].strip(), "t0": t0, "t1": t1, "y": 250 if sid == "sh01" else 540, "size": 120})
    post.sort(key=lambda f: ORDER.get(f["type"], 5))
    return spec


def text_img(txt, px):
    lay = anim.text_layer(txt, px, "#FFF6E8", "#3A2414", 7)
    if isinstance(lay, tuple): lay = lay[0]
    if isinstance(lay, np.ndarray): lay = Image.fromarray(lay)
    return lay.convert("RGBA")


class Shot7(anim.Shot):
    def __init__(s, spec):
        super().__init__(spec, DAY, CH, MED / "plates")
        s.seq = (spec.get("bg_seq") or {}).get("frames"); s.sw = spec.get("bg_switch") or []
        s._cur = spec.get("bg_image"); s.post = [dict(f) for f in spec.get("post_fx", [])]
        for f in s.post: s._prep(f)

    def _prep(s, f):
        ty, rng = f["type"], np.random.default_rng(f.get("seed", 7))
        if ty == "glow":
            yy, xx = np.mgrid[0:s.H, 0:s.W].astype(np.float32)
            r = np.hypot(xx - f["c"][0] * s.W, yy - f["c"][1] * s.H) / (f["rad"] * s.W)
            f["_m"] = (np.clip(1 - r, 0, 1) ** 2).astype(np.float32); f["_c"] = np.array(f["col"], np.float32) / 255
        elif ty == "petals":
            n = f["n"]; f.update(_x=rng.uniform(0, s.W + 120, n), _y=rng.uniform(0, s.H + 120, n), _v=rng.uniform(50, 120, n) * f["sc"] ** 0.5,
                                 _p=rng.uniform(0, 6.28, n), _s=rng.uniform(5, 10, n),
                                 _c=[(255, int(rng.uniform(170, 205)), int(rng.uniform(190, 215)), 230) for _ in range(n)])
        elif ty == "rain":
            n = f["n"]; f.update(_x=rng.uniform(0, s.W + 300, n), _y=rng.uniform(0, s.H + 200, n), _v=rng.uniform(1500, 2100, n), _l=rng.uniform(25, 55, n))
        elif ty == "speedlines":
            n = f["n"]; f.update(_y=rng.uniform(0, s.H, n), _x=rng.uniform(0, s.W + 900, n), _l=rng.uniform(250, 650, n), _v=rng.uniform(2200, 3400, n))
        elif ty == "text":
            f["_im"] = text_img(f["text"], f["size"])

    def _bg(s, rel):
        if rel != s._cur: s.layers[0] = (anim.Sprite(DAY / rel, s.k), 1.0); s._cur = rel

    def _scr(s, t):
        cx, cy, z = s.camera(t)
        Rs = anim.T(s.W / 2, s.H / 2) @ anim.R(s._crot) @ anim.T(-s.W / 2, -s.H / 2)
        return Rs @ anim.T(s.W / 2, s.H / 2) @ anim.S(z * s.k) @ anim.T(-cx, -cy), z

    @staticmethod
    def _dens(f, t): return float(np.interp(t, [p[0] for p in f["dens"]], [p[1] for p in f["dens"]]))

    def frame(s, t):
        if s.seq: s._bg(s.seq[min(len(s.seq) - 1, int(t * FPS + 1e-6))])
        elif s.sw: s._bg([p for tt, p in s.sw if tt <= t + 1e-9][-1])
        return s._post(super().frame(t).convert("RGB"), t)

    def _post(s, im, t):
        if not s.post: return im
        scr, z = s._scr(t)
        def P(x, y):
            q = scr @ np.array([x, y, 1.0]); return float(q[0]), float(q[1])
        arr = None
        for f in s.post:
            ty = f["type"]
            if ty not in ("grade", "shadow", "glow"): continue
            if arr is None: arr = np.asarray(im, dtype=np.float32).copy()
            if ty == "grade":
                a = min(1.0, s._dens(f, t)); arr *= (1 - a) + a * np.array(f["mul"], np.float32)
            elif ty == "shadow":
                u = t / s.dur; gw, gh = s.W // 8, s.H // 8
                yy, xx = np.mgrid[0:gh, 0:gw].astype(np.float32); xc = (1.3 - 1.6 * u) * gw
                m = np.clip(1 - ((xx - xc) / (0.32 * gw)) ** 2 - ((yy - 0.8 * gh) / (0.22 * gh)) ** 2, 0, 1) ** 0.6
                M = np.asarray(Image.fromarray((m * 255).astype(np.uint8)).resize((s.W, s.H), Image.BILINEAR), np.float32) / 255
                arr *= (1 - 0.33 * M)[..., None]
            elif ty == "glow":
                a = f["strength"] * anim.ease(min(1.0, t / 0.8 + 0.3)) * (1 + 0.08 * math.sin(2 * math.pi * t / 3.1))
                g = f["_m"][..., None] * (a * f["_c"]); arr[:] = 255 - (255 - arr) * (1 - g)
        if arr is not None: im = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8))
        ov = Image.new("RGBA", (s.W, s.H), (0, 0, 0, 0)); used = False; d = ImageDraw.Draw(ov)
        for f in s.post:
            ty = f["type"]
            if ty == "steam":
                sm = Image.new("L", (s.W // 4, s.H // 4), 0); ds = ImageDraw.Draw(sm)
                if "track" in f:
                    tr = f["track"]; org = [(float(np.interp(t, [q[0] for q in tr], [q[1] for q in tr])), float(np.interp(t, [q[0] for q in tr], [q[2] for q in tr])))]
                else: org = f["origins"]
                for oi, (ox, oy) in enumerate(org):
                    sx_, sy_ = P(ox, oy); sc = f["sc"] * z * s.k
                    for j in range(14):
                        u = (t / 2.6 + j / 14 + 0.37 * oi) % 1.0
                        px = sx_ + math.sin(5.0 * u + 1.7 * j) * 24 * u * sc; py = sy_ - 200 * u * sc
                        r = (8 + 32 * u) * sc; al = int(75 * math.sin(math.pi * u) ** 1.5)
                        ds.ellipse([(px - r) / 4, (py - r) / 4, (px + r) / 4, (py + r) / 4], fill=al)
                sm = sm.filter(ImageFilter.GaussianBlur(4)).resize((s.W, s.H), Image.BILINEAR)
                wh = Image.new("RGBA", (s.W, s.H), (255, 255, 255, 0)); wh.putalpha(sm); ov.alpha_composite(wh); used = True
            elif ty == "petals":
                sc = f["sc"]
                for j in range(len(f["_x"])):
                    y = (f["_y"][j] + f["_v"][j] * t) % (s.H + 120) - 60
                    x = (f["_x"][j] - 40 * sc * t + 45 * sc * math.sin(1.3 * t + f["_p"][j])) % (s.W + 120) - 60
                    ww = f["_s"][j] * sc * (0.25 + 0.75 * abs(math.cos(2.3 * t + f["_p"][j]))); hh = f["_s"][j] * sc * 0.6
                    d.ellipse([x - ww, y - hh, x + ww, y + hh], fill=f["_c"][j])
                used = True
            elif ty == "rain":
                n = int(len(f["_x"]) * min(1.4, s._dens(f, t)) / 1.4)
                for j in range(n):
                    L_ = f["_l"][j]; yy = f["_y"][j] + f["_v"][j] * t; y = yy % (s.H + 200) - 100
                    x = (f["_x"][j] - 0.22 * yy) % (s.W + 300) - 150
                    d.line([x, y, x - 0.22 * L_, y + L_], fill=(210, 220, 240, 120), width=2)
                used = used or n > 0
            elif ty == "speedlines":
                for j in range(len(f["_y"])):
                    x = (f["_x"][j] - f["_v"][j] * t) % (s.W + 900) - 450
                    d.line([x, f["_y"][j], x + f["_l"][j], f["_y"][j]], fill=(255, 255, 255, 80), width=3)
                used = True
            elif ty == "text":
                a = min(_cl((t - f["t0"]) / 0.6), _cl((f["t1"] - t) / 0.6))
                if a > 0:
                    lay = f["_im"]; L2 = lay.copy(); L2.putalpha(lay.getchannel("A").point(lambda v: int(v * a)))
                    ov.alpha_composite(L2, (int(s.W / 2 - lay.width / 2), int(f["y"] - lay.height / 2))); used = True
            elif ty == "flash":
                a = 1 - (t - f.get("t", 0)) / 0.25
                if 0 < a <= 1: ov.alpha_composite(Image.new("RGBA", (s.W, s.H), (255, 255, 255, int(220 * a)))); used = True
        if used: im = Image.alpha_composite(im.convert("RGBA"), ov).convert("RGB")
        fade = 1.0
        for f in s.post:
            if f["type"] == "fade_in": fade *= anim.ease(min(1.0, t / f["dur"]))
            if f["type"] == "fade_out": fade *= anim.ease(_cl((s.dur - t) / f["dur"]))
        if fade < 0.999: im = ImageEnhance.Brightness(im).enhance(fade)
        return im


def job(a):
    sid, mode, outdir = a
    try:
        t0 = time.time(); spec = build(ROWS[sid])
        (HERE / f"{sid}.json").write_text(json.dumps(spec, ensure_ascii=False, separators=(",", ":")))
        shot = Shot7(spec)
        if mode == "still":
            shot.frame(spec["duration"] / 2).resize((480, 270), Image.LANCZOS).save(Path(outdir) / f"{sid}.png"); return sid, time.time() - t0
        if mode == "bench":
            t1 = time.time()
            for i in range(8): shot.frame(i * spec["duration"] / 8)
            return sid, (time.time() - t1) / 8
        n = round(spec["duration"] * FPS); out = MED / f"{sid}.mp4"
        ff = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS),
                               "-i", "-", "-c:v", "libx264", "-preset", "fast", "-crf", "19", "-pix_fmt", "yuv420p",
                               "-movflags", "+faststart", str(out)], stdin=subprocess.PIPE)
        try:
            for i in range(n): ff.stdin.write(shot.frame(i / FPS).tobytes())
        finally: ff.stdin.close()
        if ff.wait(): raise RuntimeError("ffmpeg failed")
        return sid, time.time() - t0
    except Exception:
        return sid, "ERR " + traceback.format_exc()[-1800:]


def sheet(items, out, tw=320, th=180, cols=8):
    rows = math.ceil(len(items) / cols); S_ = Image.new("RGB", (cols * tw, rows * th), (20, 20, 20)); d = ImageDraw.Draw(S_)
    for j, (sid, im) in enumerate(items):
        x, y = (j % cols) * tw, (j // cols) * th; S_.paste(im.convert("RGB").resize((tw, th)), (x, y))
        d.rectangle([x, y, x + 40, y + 14], fill=(0, 0, 0)); d.text((x + 3, y + 2), sid, fill=(255, 255, 0))
    S_.save(out); print("sheet", out)


def sheet_from_video(ids, out):
    items = []
    for sid in ids:
        mid = float(ROWS[sid]["dur"]) / 2
        png = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{mid:.3f}", "-i", str(MED / f"{sid}.mp4"), "-frames:v", "1",
                              "-vf", "scale=320:180", "-f", "image2pipe", "-vcodec", "png", "-"], capture_output=True).stdout
        if png: items.append((sid, Image.open(io.BytesIO(png))))
    sheet(items, out)


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--only"); ap.add_argument("--jobs", type=int, default=4)
    ap.add_argument("--still"); ap.add_argument("--bench", action="store_true"); ap.add_argument("--sheet")
    a = ap.parse_args()
    ids = a.only.split(",") if a.only else list(ROWS)
    if a.sheet: return sheet_from_video(ids, a.sheet)
    make_blinks(); make_chair()
    mode = "still" if a.still else "bench" if a.bench else "video"
    if a.still: Path(a.still).mkdir(parents=True, exist_ok=True)
    T0, errs = time.time(), 0
    with Pool(a.jobs) as pool:
        for sid, r in pool.imap_unordered(job, [(i, mode, a.still) for i in sorted(ids, key=lambda i: -float(ROWS[i]["dur"]))]):
            print(sid, r if isinstance(r, str) else f"{r:.2f}s", flush=True); errs += isinstance(r, str)
    print(f"total {time.time() - T0:.1f}s errors {errs}")
    if a.still: sheet([(i, Image.open(Path(a.still) / f"{i}.png")) for i in ids if (Path(a.still) / f"{i}.png").exists()], Path(a.still) / "sheet.png")


if __name__ == "__main__":
    main()
